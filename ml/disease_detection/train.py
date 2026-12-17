"""Two-stage domain-adaptive training pipeline for AgriClaim AI Model A.

Stage 1: Pretrain EfficientNet-B0 crop-conditioned model on PlantVillage
         with domain-randomization augmentations.
Stage 2: Run 5-fold grouped stratified CV on Rice & Maize (train+val pool,
         locked test untouched), then fine-tune the final Model A checkpoint
         on clean PlantDoc + Rice & Maize + controlled PlantVillage replay.
"""

from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import argparse
import math
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.nn.functional as F
from sklearn.metrics import f1_score
from torch.utils.data import DataLoader
from tqdm import tqdm

from config import TrainConfig, get_config
from dataset import (
    DiseaseImageDataset,
    TaxonomyRegistry,
    add_rice_maize_cv_folds,
    build_domain_balanced_sampler,
    get_transforms,
    load_domain_dataframes,
    load_taxonomy_registry,
)
from model import CropConditionedDiseaseModel
from utils import (
    get_device,
    load_checkpoint,
    save_checkpoint,
    save_json,
    set_seed,
    setup_logger,
)


def masked_label_smoothed_ce(
    raw_logits: torch.Tensor,
    targets: torch.Tensor,
    valid_mask: torch.Tensor,
    smoothing: float = 0.05,
) -> torch.Tensor:
    """Compute label-smoothed cross-entropy strictly over valid_mask classes (zero mass on masked classes)."""
    logits = raw_logits.float().masked_fill(~valid_mask, -30.0)
    log_probs = F.log_softmax(logits, dim=1)
    n_valid = valid_mask.sum(dim=1, keepdim=True).clamp(min=1).float()

    # Smooth only across valid classes for each sample's crop
    target_dist = torch.zeros_like(log_probs)
    target_dist.scatter_(1, targets.unsqueeze(1), 1.0 - smoothing)
    smooth_mass = (smoothing / n_valid) * valid_mask.float()
    target_dist = target_dist + smooth_mass
    loss = -(target_dist * log_probs).sum(dim=1)
    return loss.mean()


def compute_multitask_loss(
    outputs: dict[str, torch.Tensor],
    crop_ids: torch.Tensor,
    cond_ids: torch.Tensor,
    criterion: nn.Module,
    cfg: TrainConfig,
    use_true_crop_mask: bool = True,
) -> torch.Tensor:
    """Compute weighted crop + crop-masked condition + full condition loss."""
    loss_crop = criterion(outputs["crop_logits"].float(), crop_ids)
    loss_full = criterion(outputs["condition_logits"].float(), cond_ids)
    if use_true_crop_mask:
        loss_masked = masked_label_smoothed_ce(
            outputs["condition_logits"], cond_ids, outputs["valid_mask"], smoothing=cfg.label_smoothing
        )
    else:
        loss_masked = F.cross_entropy(outputs["masked_condition_logits"].float(), cond_ids)
    return (
        cfg.crop_loss_weight * loss_crop
        + cfg.masked_cond_loss_weight * loss_masked
        + cfg.full_cond_loss_weight * loss_full
    )


@torch.no_grad()
def evaluate_loader(
    model: CropConditionedDiseaseModel,
    loader: DataLoader,
    criterion: nn.Module,
    cfg: TrainConfig,
    device: torch.device,
) -> dict[str, Any]:
    """Evaluate loss, crop accuracy, condition accuracy, and Macro-F1 on a DataLoader."""
    model.eval()
    total_loss = 0.0
    total_n = 0
    all_crop_true: list[int] = []
    all_crop_pred: list[int] = []
    all_cond_true: list[int] = []
    all_cond_pred: list[int] = []

    for images, crop_ids, cond_ids, _ in loader:
        images = images.to(device, non_blocking=True)
        crop_ids = crop_ids.to(device, non_blocking=True)
        cond_ids = cond_ids.to(device, non_blocking=True)

        outputs = model(images, crop_ids=None)
        loss = compute_multitask_loss(outputs, crop_ids, cond_ids, criterion, cfg, use_true_crop_mask=False)

        bs = images.size(0)
        total_loss += float(loss.item()) * bs
        total_n += bs

        all_crop_true.extend(crop_ids.cpu().tolist())
        all_crop_pred.extend(torch.argmax(outputs["crop_logits"], dim=1).cpu().tolist())
        all_cond_true.extend(cond_ids.cpu().tolist())
        all_cond_pred.extend(torch.argmax(outputs["masked_condition_logits"], dim=1).cpu().tolist())

    if total_n == 0:
        return {"loss": 0.0, "crop_acc": 0.0, "cond_acc": 0.0, "cond_macro_f1": 0.0}

    y_ct = np.array(all_crop_true)
    y_cp = np.array(all_crop_pred)
    y_kt = np.array(all_cond_true)
    y_kp = np.array(all_cond_pred)

    present = sorted(set(y_kt.tolist()))
    macro_f1 = float(f1_score(y_kt, y_kp, labels=present, average="macro", zero_division=0))
    return {
        "loss": round(total_loss / total_n, 4),
        "crop_acc": round(float((y_ct == y_cp).mean()), 4),
        "cond_acc": round(float((y_kt == y_kp).mean()), 4),
        "cond_macro_f1": round(macro_f1, 4),
    }


def train_one_epoch(
    model: CropConditionedDiseaseModel,
    loader: DataLoader,
    optimizer: torch.optim.Optimizer,
    scaler: torch.amp.GradScaler | None,
    criterion: nn.Module,
    cfg: TrainConfig,
    device: torch.device,
    use_amp: bool,
    desc: str,
) -> dict[str, float]:
    """Train one epoch using true crop conditioning during loss computation."""
    model.train()
    total_loss = 0.0
    total_n = 0
    all_cond_true: list[int] = []
    all_cond_pred: list[int] = []

    for images, crop_ids, cond_ids, _ in tqdm(loader, desc=desc, leave=False):
        images = images.to(device, non_blocking=True)
        crop_ids = crop_ids.to(device, non_blocking=True)
        cond_ids = cond_ids.to(device, non_blocking=True)

        optimizer.zero_grad(set_to_none=True)
        with torch.amp.autocast(device_type=device.type, enabled=use_amp):
            outputs = model(images, crop_ids=crop_ids)
            loss = compute_multitask_loss(outputs, crop_ids, cond_ids, criterion, cfg)

        if scaler is not None and use_amp:
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
        else:
            loss.backward()
            optimizer.step()

        bs = images.size(0)
        total_loss += float(loss.item()) * bs
        total_n += bs
        all_cond_true.extend(cond_ids.cpu().tolist())
        all_cond_pred.extend(torch.argmax(outputs["masked_condition_logits"], dim=1).cpu().tolist())

    present = sorted(set(all_cond_true))
    macro_f1 = float(f1_score(all_cond_true, all_cond_pred, labels=present, average="macro", zero_division=0))
    acc = float((np.array(all_cond_true) == np.array(all_cond_pred)).mean())
    return {
        "loss": round(total_loss / max(total_n, 1), 4),
        "cond_acc": round(acc, 4),
        "cond_macro_f1": round(macro_f1, 4),
    }


def run_stage1(
    cfg: TrainConfig,
    registry: TaxonomyRegistry,
    dfs: dict[str, pd.DataFrame],
    device: torch.device,
    logger: Any,
    resume: bool = False,
) -> Path:
    """Stage 1: Pretrain on PlantVillage train/val with domain-randomization augmentations."""
    logger.info("=== STAGE 1: PlantVillage Pretraining ===")
    pv_df = dfs["plantvillage"]
    pv_train = pv_df[pv_df["split"] == "train"].reset_index(drop=True)
    pv_val = pv_df[pv_df["split"] == "val"].reset_index(drop=True)
    logger.info("PlantVillage Stage 1 | train=%d, val=%d", len(pv_train), len(pv_val))

    train_ds = DiseaseImageDataset(pv_train, get_transforms(cfg.image_size, is_train=True, stage=1))
    val_ds = DiseaseImageDataset(pv_val, get_transforms(cfg.image_size, is_train=False, stage=1))

    sampler = build_domain_balanced_sampler(
        pv_train, alpha=cfg.sampling_alpha, num_samples=len(pv_train), seed=cfg.seed
    )
    pin = device.type == "cuda"
    train_loader = DataLoader(
        train_ds,
        batch_size=cfg.stage1_batch_size,
        sampler=sampler,
        num_workers=cfg.num_workers,
        pin_memory=pin,
        persistent_workers=(cfg.num_workers > 0),
    )
    val_loader = DataLoader(
        val_ds,
        batch_size=cfg.stage1_batch_size,
        shuffle=False,
        num_workers=0,
        pin_memory=pin,
    )

    model = CropConditionedDiseaseModel(
        num_crops=len(registry.crops),
        num_conditions=len(registry.conditions),
        crop_condition_mask=registry.crop_condition_mask,
        pretrained=True,
        dropout=cfg.dropout,
    ).to(device)

    criterion = nn.CrossEntropyLoss(label_smoothing=cfg.label_smoothing)
    optimizer = torch.optim.AdamW(model.parameters(), lr=cfg.stage1_lr, weight_decay=cfg.stage1_weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=cfg.stage1_epochs, eta_min=1e-6)
    use_amp = cfg.use_amp and device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda") if use_amp else None

    last_ckpt = cfg.checkpoints_dir / "stage1_last.pt"
    best_ckpt = cfg.checkpoints_dir / "stage1_best.pt"

    start_epoch = 1
    best_val_f1 = -1.0
    history: list[dict[str, Any]] = []

    if resume and last_ckpt.exists():
        state = load_checkpoint(last_ckpt, map_location=device)
        model.load_state_dict(state["model_state_dict"])
        optimizer.load_state_dict(state["optimizer_state_dict"])
        scheduler.load_state_dict(state["scheduler_state_dict"])
        start_epoch = int(state["epoch"]) + 1
        best_val_f1 = float(state["best_val_f1"])
        history = list(state.get("history", []))
        logger.info("Resuming Stage 1 from epoch %d (best_val_f1=%.4f)", start_epoch, best_val_f1)

    for epoch in range(start_epoch, cfg.stage1_epochs + 1):
        tr = train_one_epoch(
            model, train_loader, optimizer, scaler, criterion, cfg, device, use_amp, desc=f"S1 E{epoch}/{cfg.stage1_epochs}"
        )
        va = evaluate_loader(model, val_loader, criterion, cfg, device)
        scheduler.step()

        row = {
            "epoch": epoch,
            "lr": round(optimizer.param_groups[0]["lr"], 7),
            "train_loss": tr["loss"],
            "train_acc": tr["cond_acc"],
            "train_macro_f1": tr["cond_macro_f1"],
            "val_loss": va["loss"],
            "val_crop_acc": va["crop_acc"],
            "val_acc": va["cond_acc"],
            "val_macro_f1": va["cond_macro_f1"],
        }
        history.append(row)
        logger.info(
            "Stage 1 Epoch %d/%d | tr_loss=%.4f tr_acc=%.4f tr_f1=%.4f | val_loss=%.4f val_acc=%.4f val_f1=%.4f",
            epoch, cfg.stage1_epochs, tr["loss"], tr["cond_acc"], tr["cond_macro_f1"],
            va["loss"], va["cond_acc"], va["cond_macro_f1"],
        )

        ckpt_state = {
            "stage": 1,
            "epoch": epoch,
            "model_state_dict": model.state_dict(),
            "optimizer_state_dict": optimizer.state_dict(),
            "scheduler_state_dict": scheduler.state_dict(),
            "best_val_f1": max(best_val_f1, va["cond_macro_f1"]),
            "history": history,
        }
        save_checkpoint(ckpt_state, last_ckpt)
        if va["cond_macro_f1"] > best_val_f1:
            best_val_f1 = va["cond_macro_f1"]
            save_checkpoint(ckpt_state, best_ckpt)
            logger.info("  -> New Stage 1 best checkpoint (val_macro_f1=%.4f)", best_val_f1)

    save_json(history, cfg.artifacts_dir / "stage1_history.json")
    return best_ckpt


def _sample_pv_replay(pv_train: pd.DataFrame, target_n: int, seed: int) -> pd.DataFrame:
    """Stratified PlantVillage replay sample to prevent catastrophic forgetting in Stage 2."""
    n_classes = pv_train["cond_idx"].nunique()
    per_cls = max(1, math.ceil(target_n / n_classes))
    parts = [
        grp.sample(n=min(len(grp), per_cls), random_state=seed + int(cidx))
        for cidx, grp in pv_train.groupby("cond_idx")
    ]
    return pd.concat(parts, ignore_index=True)


def _build_stage2_model_from_stage1(
    cfg: TrainConfig,
    registry: TaxonomyRegistry,
    stage1_ckpt_path: Path,
    device: torch.device,
) -> CropConditionedDiseaseModel:
    model = CropConditionedDiseaseModel(
        num_crops=len(registry.crops),
        num_conditions=len(registry.conditions),
        crop_condition_mask=registry.crop_condition_mask,
        pretrained=False,
        dropout=cfg.dropout,
    ).to(device)
    s1_state = load_checkpoint(stage1_ckpt_path, map_location=device)
    model.load_state_dict(s1_state["model_state_dict"])
    return model


def run_stage2_rice_maize_cv(
    cfg: TrainConfig,
    registry: TaxonomyRegistry,
    dfs: dict[str, pd.DataFrame],
    stage1_ckpt_path: Path,
    device: torch.device,
    logger: Any,
) -> dict[str, Any]:
    """Run 5-fold grouped stratified CV on Rice & Maize train+val pool (test locked)."""
    logger.info("=== STAGE 2A: Rice & Maize 5-Fold Grouped Stratified CV ===")
    pv_train = dfs["plantvillage"][dfs["plantvillage"]["split"] == "train"].reset_index(drop=True)
    pd_train = dfs["plantdoc"][dfs["plantdoc"]["split"] == "train"].reset_index(drop=True)
    rm_df = add_rice_maize_cv_folds(dfs["rice_and_maize"], n_splits=cfg.stage2_cv_folds, seed=cfg.seed)
    rm_pool = rm_df[rm_df["cv_fold"] >= 0].reset_index(drop=True)

    criterion = nn.CrossEntropyLoss(label_smoothing=cfg.label_smoothing)
    use_amp = cfg.use_amp and device.type == "cuda"
    pin = device.type == "cuda"

    fold_results: list[dict[str, Any]] = []
    for fold in range(cfg.stage2_cv_folds):
        rm_fold_tr = rm_pool[rm_pool["cv_fold"] != fold].reset_index(drop=True)
        rm_fold_va = rm_pool[rm_pool["cv_fold"] == fold].reset_index(drop=True)
        pv_replay = _sample_pv_replay(pv_train, cfg.stage2_pv_replay_per_epoch, seed=cfg.seed + fold)

        combined_tr = pd.concat([pd_train, rm_fold_tr, pv_replay], ignore_index=True)
        train_ds = DiseaseImageDataset(combined_tr, get_transforms(cfg.stage2_image_size, is_train=True, stage=2))
        val_ds = DiseaseImageDataset(rm_fold_va, get_transforms(cfg.stage2_image_size, is_train=False, stage=2))

        sampler = build_domain_balanced_sampler(
            combined_tr,
            alpha=cfg.sampling_alpha,
            domain_weights={"PlantDoc": 1.8, "Rice_and_Maize": 2.4, "PlantVillage": 0.45},
            num_samples=len(combined_tr),
            seed=cfg.seed + fold,
        )
        train_loader = DataLoader(train_ds, batch_size=cfg.stage2_batch_size, sampler=sampler, num_workers=cfg.num_workers, pin_memory=pin)
        val_loader = DataLoader(val_ds, batch_size=cfg.stage2_batch_size, shuffle=False, num_workers=0, pin_memory=pin)

        model = _build_stage2_model_from_stage1(cfg, registry, stage1_ckpt_path, device)
        optimizer = torch.optim.AdamW(
            [
                {"params": model.features.parameters(), "lr": cfg.stage2_backbone_lr},
                {"params": model.crop_head.parameters(), "lr": cfg.stage2_head_lr},
                {"params": model.condition_head.parameters(), "lr": cfg.stage2_head_lr},
            ],
            weight_decay=cfg.stage2_weight_decay,
        )
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=cfg.stage2_cv_epochs, eta_min=1e-6)
        scaler = torch.amp.GradScaler("cuda") if use_amp else None

        best_rm_f1 = -1.0
        best_rm_metrics: dict[str, Any] = {}
        fold_ckpt = cfg.checkpoints_dir / f"stage2_rm_cv_fold{fold}.pt"

        for ep in range(1, cfg.stage2_cv_epochs + 1):
            train_one_epoch(
                model, train_loader, optimizer, scaler, criterion, cfg, device, use_amp,
                desc=f"CV F{fold} E{ep}/{cfg.stage2_cv_epochs}",
            )
            va = evaluate_loader(model, val_loader, criterion, cfg, device)
            scheduler.step()
            if va["cond_macro_f1"] > best_rm_f1:
                best_rm_f1 = va["cond_macro_f1"]
                best_rm_metrics = va
                save_checkpoint(
                    {"fold": fold, "epoch": ep, "model_state_dict": model.state_dict(), "val_metrics": va},
                    fold_ckpt,
                )

        logger.info(
            "CV Fold %d/%d | rm_val_n=%d | acc=%.4f | macro_f1=%.4f",
            fold + 1, cfg.stage2_cv_folds, len(rm_fold_va), best_rm_metrics["cond_acc"], best_rm_f1,
        )
        fold_results.append(
            {
                "fold": fold,
                "train_n": int(len(rm_fold_tr)),
                "val_n": int(len(rm_fold_va)),
                "best_val_acc": best_rm_metrics["cond_acc"],
                "best_val_macro_f1": best_rm_metrics["cond_macro_f1"],
                "best_val_crop_acc": best_rm_metrics["crop_acc"],
                "checkpoint": str(fold_ckpt),
            }
        )

    f1s = [r["best_val_macro_f1"] for r in fold_results]
    accs = [r["best_val_acc"] for r in fold_results]
    cv_summary = {
        "n_folds": cfg.stage2_cv_folds,
        "rm_pool_size": int(len(rm_pool)),
        "mean_val_acc": round(float(np.mean(accs)), 4),
        "std_val_acc": round(float(np.std(accs)), 4),
        "mean_val_macro_f1": round(float(np.mean(f1s)), 4),
        "std_val_macro_f1": round(float(np.std(f1s)), 4),
        "folds": fold_results,
    }
    save_json(cv_summary, cfg.artifacts_dir / "rice_maize_5fold_cv_results.json")
    logger.info(
        "Rice & Maize 5-Fold CV Summary | mean_acc=%.4f +/- %.4f | mean_macro_f1=%.4f +/- %.4f",
        cv_summary["mean_val_acc"], cv_summary["std_val_acc"],
        cv_summary["mean_val_macro_f1"], cv_summary["std_val_macro_f1"],
    )
    return cv_summary


def run_stage2_final(
    cfg: TrainConfig,
    registry: TaxonomyRegistry,
    dfs: dict[str, pd.DataFrame],
    stage1_ckpt_path: Path,
    device: torch.device,
    logger: Any,
    resume: bool = False,
) -> Path:
    """Stage 2B: Fine-tune unified Model A on clean PlantDoc + Rice & Maize + PlantVillage replay."""
    logger.info("=== STAGE 2B: Field Adaptation (PlantDoc + Rice & Maize + PV Replay) ===")
    pv_df = dfs["plantvillage"]
    pd_df = dfs["plantdoc"]
    rm_df = dfs["rice_and_maize"]

    pv_train = pv_df[pv_df["split"] == "train"].reset_index(drop=True)
    pv_val = pv_df[pv_df["split"] == "val"].reset_index(drop=True)
    pd_train = pd_df[pd_df["split"] == "train"].reset_index(drop=True)
    pd_val = pd_df[pd_df["split"] == "val"].reset_index(drop=True)
    rm_train = rm_df[rm_df["split"] == "train"].reset_index(drop=True)
    rm_val = rm_df[rm_df["split"] == "val"].reset_index(drop=True)

    logger.info(
        "Stage 2 splits | PD(tr=%d, val=%d) | RM(tr=%d, val=%d) | PV_replay=%d/epoch",
        len(pd_train), len(pd_val), len(rm_train), len(rm_val), cfg.stage2_pv_replay_per_epoch,
    )

    val_tf = get_transforms(cfg.stage2_image_size, is_train=False, stage=2)
    pin = device.type == "cuda"
    pd_val_loader = DataLoader(DiseaseImageDataset(pd_val, val_tf), batch_size=cfg.stage2_batch_size, shuffle=False, num_workers=0, pin_memory=pin)
    rm_val_loader = DataLoader(DiseaseImageDataset(rm_val, val_tf), batch_size=cfg.stage2_batch_size, shuffle=False, num_workers=0, pin_memory=pin)
    pv_val_loader = DataLoader(DiseaseImageDataset(pv_val, val_tf), batch_size=cfg.stage1_batch_size, shuffle=False, num_workers=0, pin_memory=pin)

    model = _build_stage2_model_from_stage1(cfg, registry, stage1_ckpt_path, device)
    criterion = nn.CrossEntropyLoss(label_smoothing=cfg.label_smoothing)
    optimizer = torch.optim.AdamW(
        [
            {"params": model.features.parameters(), "lr": cfg.stage2_backbone_lr},
            {"params": model.crop_head.parameters(), "lr": cfg.stage2_head_lr},
            {"params": model.condition_head.parameters(), "lr": cfg.stage2_head_lr},
        ],
        weight_decay=cfg.stage2_weight_decay,
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=cfg.stage2_epochs, eta_min=1e-6)
    use_amp = cfg.use_amp and device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda") if use_amp else None

    last_ckpt = cfg.checkpoints_dir / "stage2_last.pt"
    best_ckpt = cfg.checkpoints_dir / "stage2_best.pt"
    final_best_ckpt = cfg.checkpoints_dir / "best_model.pt"

    start_epoch = 1
    best_score = -1.0
    history: list[dict[str, Any]] = []

    if resume and last_ckpt.exists():
        state = load_checkpoint(last_ckpt, map_location=device)
        model.load_state_dict(state["model_state_dict"])
        optimizer.load_state_dict(state["optimizer_state_dict"])
        scheduler.load_state_dict(state["scheduler_state_dict"])
        start_epoch = int(state["epoch"]) + 1
        best_score = float(state["best_score"])
        history = list(state.get("history", []))
        logger.info("Resuming Stage 2 from epoch %d (best_score=%.4f)", start_epoch, best_score)

    train_tf = get_transforms(cfg.stage2_image_size, is_train=True, stage=2)

    for epoch in range(start_epoch, cfg.stage2_epochs + 1):
        pv_replay = _sample_pv_replay(pv_train, cfg.stage2_pv_replay_per_epoch, seed=cfg.seed + epoch * 17)
        combined_tr = pd.concat([pd_train, rm_train, pv_replay], ignore_index=True)
        train_ds = DiseaseImageDataset(combined_tr, train_tf)
        sampler = build_domain_balanced_sampler(
            combined_tr,
            alpha=cfg.sampling_alpha,
            domain_weights={"PlantDoc": 1.8, "Rice_and_Maize": 2.4, "PlantVillage": 0.55},
            num_samples=len(combined_tr),
            seed=cfg.seed + epoch,
        )
        train_loader = DataLoader(train_ds, batch_size=cfg.stage2_batch_size, sampler=sampler, num_workers=cfg.num_workers, pin_memory=pin)

        tr = train_one_epoch(
            model, train_loader, optimizer, scaler, criterion, cfg, device, use_amp,
            desc=f"S2 E{epoch}/{cfg.stage2_epochs}",
        )
        pd_va = evaluate_loader(model, pd_val_loader, criterion, cfg, device)
        rm_va = evaluate_loader(model, rm_val_loader, criterion, cfg, device)
        pv_va = evaluate_loader(model, pv_val_loader, criterion, cfg, device)
        scheduler.step()

        # Model selection score balances PlantDoc, Rice & Maize, and PlantVillage retention
        composite_score = 0.40 * pd_va["cond_macro_f1"] + 0.40 * rm_va["cond_macro_f1"] + 0.20 * pv_va["cond_macro_f1"]

        row = {
            "epoch": epoch,
            "train_loss": tr["loss"],
            "train_acc": tr["cond_acc"],
            "train_macro_f1": tr["cond_macro_f1"],
            "pd_val_loss": pd_va["loss"],
            "pd_val_acc": pd_va["cond_acc"],
            "pd_val_macro_f1": pd_va["cond_macro_f1"],
            "rm_val_loss": rm_va["loss"],
            "rm_val_acc": rm_va["cond_acc"],
            "rm_val_macro_f1": rm_va["cond_macro_f1"],
            "pv_val_loss": pv_va["loss"],
            "pv_val_acc": pv_va["cond_acc"],
            "pv_val_macro_f1": pv_va["cond_macro_f1"],
            "composite_val_score": round(composite_score, 4),
        }
        history.append(row)
        logger.info(
            "Stage 2 Epoch %d/%d | tr_loss=%.4f | PD_f1=%.4f (acc=%.4f) | RM_f1=%.4f (acc=%.4f) | PV_f1=%.4f (acc=%.4f)",
            epoch, cfg.stage2_epochs, tr["loss"],
            pd_va["cond_macro_f1"], pd_va["cond_acc"],
            rm_va["cond_macro_f1"], rm_va["cond_acc"],
            pv_va["cond_macro_f1"], pv_va["cond_acc"],
        )

        ckpt_state = {
            "stage": 2,
            "epoch": epoch,
            "model_state_dict": model.state_dict(),
            "optimizer_state_dict": optimizer.state_dict(),
            "scheduler_state_dict": scheduler.state_dict(),
            "best_score": max(best_score, composite_score),
            "history": history,
            "taxonomy": registry.to_serializable(),
            "image_size": cfg.stage2_image_size,
        }
        save_checkpoint(ckpt_state, last_ckpt)
        if composite_score > best_score:
            best_score = composite_score
            save_checkpoint(ckpt_state, best_ckpt)
            shutil.copy2(best_ckpt, final_best_ckpt)
            logger.info("  -> New Stage 2 best checkpoint (composite_score=%.4f)", best_score)

    save_json(history, cfg.artifacts_dir / "stage2_history.json")
    return final_best_ckpt


def main() -> None:
    parser = argparse.ArgumentParser(description="Train AgriClaim AI Model A (Crop Disease Classification).")
    parser.add_argument("--agriclaim-root", type=str, default=None, help="AgriClaim-AI project root")
    parser.add_argument("--stage", type=str, choices=["1", "2", "all"], default="all", help="Training stage to run")
    parser.add_argument("--resume", action="store_true", help="Resume from last checkpoint if present")
    parser.add_argument("--stage1-epochs", type=int, default=None)
    parser.add_argument("--stage2-epochs", type=int, default=None)
    parser.add_argument("--stage2-cv-epochs", type=int, default=None)
    parser.add_argument("--num-workers", type=int, default=None)
    args = parser.parse_args()

    cfg = get_config(args.agriclaim_root)
    if args.stage1_epochs is not None:
        cfg.stage1_epochs = args.stage1_epochs
    if args.stage2_epochs is not None:
        cfg.stage2_epochs = args.stage2_epochs
    if args.stage2_cv_epochs is not None:
        cfg.stage2_cv_epochs = args.stage2_cv_epochs
    if args.num_workers is not None:
        cfg.num_workers = args.num_workers

    set_seed(cfg.seed)
    device = get_device()
    logger = setup_logger("model_a_train", cfg.artifacts_dir / "training.log")
    logger.info("Using device: %s | AMP: %s", device, cfg.use_amp and device.type == "cuda")

    registry = load_taxonomy_registry(cfg.mapping_csv_path)
    logger.info(
        "Loaded taxonomy: %d crops, %d clean conditions, %d quarantined/excluded source classes",
        len(registry.crops), len(registry.conditions), len(registry.quarantined_classes),
    )

    save_json(registry.to_serializable(), cfg.artifacts_dir / "taxonomy_registry.json")
    save_json({k: str(v) if isinstance(v, Path) else v for k, v in cfg.__dict__.items()}, cfg.artifacts_dir / "training_config.json")

    dfs = load_domain_dataframes(cfg, registry)
    stage1_best = cfg.checkpoints_dir / "stage1_best.pt"

    if args.stage in ("1", "all"):
        stage1_best = run_stage1(cfg, registry, dfs, device, logger, resume=args.resume)

    if args.stage in ("2", "all"):
        if not stage1_best.exists():
            raise FileNotFoundError(f"Stage 1 checkpoint not found at {stage1_best}; run --stage 1 first.")
        run_stage2_rice_maize_cv(cfg, registry, dfs, stage1_best, device, logger)
        run_stage2_final(cfg, registry, dfs, stage1_best, device, logger, resume=args.resume)

    logger.info("Model A training pipeline complete.")


if __name__ == "__main__":
    main()
