"""Training pipeline for AgriClaim AI Model C (Crop Condition Assessment).

Uses ONLY manually annotated EotG ground-truth labels (processed/crop_condition/manual_ground_truth/)
on audited farmer-grouped train/val splits:
  1. 4-class growth-stage classification (S, V, F, M) via weighted CrossEntropyLoss.
  2. Binary drought detection (damage == 'DR') via weighted BCEWithLogitsLoss +
     conditional ordinal drought severity (10 deciles) masked to manual DR & extent > 0.
  3. 4-target multi-label disturbance prediction via clamped pos_weight BCEWithLogitsLoss.

Keeps ML-generated proxy annotations disabled and saves per-epoch checkpoints + GPU telemetry.
"""

from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import argparse
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch.utils.data import DataLoader
from tqdm import tqdm

from config import ModelCConfig, get_model_c_config
from dataset import (
    CropConditionDataset,
    build_condition_balanced_sampler,
    compute_disturbance_pos_weights,
    compute_drought_pos_weight,
    compute_growth_stage_class_weights,
    get_condition_transforms,
    load_crop_condition_split,
)
from model import CropConditionModel, CropConditionMultiTaskLoss
from utils import (
    compute_disturbance_metrics,
    compute_drought_detection_metrics,
    compute_drought_severity_metrics,
    compute_growth_metrics,
    get_device,
    load_checkpoint,
    query_gpu_telemetry,
    save_checkpoint,
    save_json,
    set_seed,
    setup_logger,
)


@torch.no_grad()
def evaluate_validation(
    model: CropConditionModel,
    val_loader: DataLoader,
    loss_fn: CropConditionMultiTaskLoss,
    cfg: ModelCConfig,
    device: torch.device,
) -> dict[str, Any]:
    """Evaluate all three Model C heads on the validation split."""
    model.eval()
    loss_sum, g_loss_sum, dr_loss_sum, sev_loss_sum, dist_loss_sum, total_n = 0.0, 0.0, 0.0, 0.0, 0.0, 0

    g_true, g_pred = [], []
    dr_true, dr_prob = [], []
    sev_true, sev_pred, sev_ord_t, sev_ord_p, sev_mask_all = [], [], [], [], []
    dist_true, dist_prob = [], []

    for batch in val_loader:
        imgs = batch["image"].to(device)
        out = model(imgs)
        losses = loss_fn(
            out,
            batch["growth_label"].to(device),
            batch["growth_valid"].to(device),
            batch["drought_label"].to(device),
            batch["drought_valid"].to(device),
            batch["drought_severity_ordinal"].to(device),
            batch["drought_severity_valid"].to(device),
            batch["disturbance_targets"].to(device),
            batch["disturbance_valid"].to(device),
        )

        bs = imgs.size(0)
        loss_sum += float(losses["loss"].item()) * bs
        g_loss_sum += float(losses["growth_loss"].item()) * bs
        dr_loss_sum += float(losses["drought_loss"].item()) * bs
        sev_loss_sum += float(losses["drought_severity_loss"].item()) * bs
        dist_loss_sum += float(losses["disturbance_loss"].item()) * bs
        total_n += bs

        g_true.extend(batch["growth_label"].tolist())
        g_pred.extend(torch.argmax(out["growth_logits"], dim=1).cpu().tolist())

        dr_true.extend(batch["drought_label"].tolist())
        dr_prob.extend(out["drought_prob"].cpu().tolist())

        sev_true.extend((batch["drought_severity_value"].numpy() * 100.0).tolist())
        sev_pred.extend(out["predicted_drought_extent"].cpu().tolist())
        sev_ord_t.append(batch["drought_severity_ordinal"].numpy())
        sev_ord_p.append(out["drought_severity_threshold_probs"].cpu().numpy())
        sev_mask_all.extend(batch["drought_severity_valid"].bool().tolist())

        dist_true.append(batch["disturbance_targets"].numpy())
        dist_prob.append(out["disturbance_probs"].cpu().numpy())

    g_m = compute_growth_metrics(np.array(g_true), np.array(g_pred), list(cfg.growth_stage_classes))
    dr_m = compute_drought_detection_metrics(
        np.array(dr_true), np.array(dr_prob), threshold=cfg.drought_prob_threshold
    )

    sm = np.array(sev_mask_all, dtype=bool)
    sev_m = compute_drought_severity_metrics(
        np.array(sev_true)[sm],
        np.array(sev_pred)[sm],
        np.vstack(sev_ord_t)[sm],
        np.vstack(sev_ord_p)[sm],
    )
    dist_m = compute_disturbance_metrics(
        np.vstack(dist_true),
        np.vstack(dist_prob),
        list(cfg.disturbance_targets),
        threshold=cfg.disturbance_threshold,
    )

    sev_score = max(0.0, 1.0 - sev_m["mae"] / 50.0)
    val_score = (
        0.35 * g_m["macro_f1"]
        + 0.25 * dr_m["f1"]
        + 0.10 * sev_score
        + 0.30 * dist_m["macro_f1"]
    )

    return {
        "val_loss": round(loss_sum / max(total_n, 1), 4),
        "val_growth_loss": round(g_loss_sum / max(total_n, 1), 4),
        "val_drought_loss": round(dr_loss_sum / max(total_n, 1), 4),
        "val_drought_sev_loss": round(sev_loss_sum / max(total_n, 1), 4),
        "val_disturbance_loss": round(dist_loss_sum / max(total_n, 1), 4),
        "growth_acc": g_m["accuracy"],
        "growth_macro_f1": g_m["macro_f1"],
        "growth_adj_acc": g_m["adjacent_stage_accuracy"],
        "drought_f1": dr_m["f1"],
        "drought_pr_auc": dr_m["pr_auc"],
        "drought_roc_auc": dr_m["roc_auc"],
        "drought_sev_mae": sev_m["mae"],
        "drought_sev_within10": sev_m["within_10_pct_acc"],
        "disturbance_macro_f1": dist_m["macro_f1"],
        "disturbance_macro_pr_auc": dist_m["macro_pr_auc"],
        "disturbance_exact_acc": dist_m["exact_subset_match_accuracy"],
        "val_score": round(val_score, 4),
    }


def train_model_c(cfg: ModelCConfig, device: torch.device, logger: Any, resume: bool = False) -> dict[str, Any]:
    """Train Model C on manual ground-truth labels with checkpointing and GPU telemetry."""
    if cfg.allow_ml_proxy_experiment:
        raise RuntimeError("Primary Model C training requires allow_ml_proxy_experiment=False.")

    set_seed(cfg.seed)
    train_df = load_crop_condition_split(cfg, "train")
    val_df = load_crop_condition_split(cfg, "val")

    train_ds = CropConditionDataset(train_df, cfg, get_condition_transforms(cfg.image_size, is_train=True))
    val_ds = CropConditionDataset(val_df, cfg, get_condition_transforms(cfg.image_size, is_train=False))

    sampler = build_condition_balanced_sampler(train_df, alpha=cfg.sampling_alpha, seed=cfg.seed)
    # pin_memory=False avoids Windows WDDM CUDA page-locked memory instability
    train_loader = DataLoader(
        train_ds,
        batch_size=cfg.batch_size,
        sampler=sampler,
        num_workers=cfg.num_workers,
        pin_memory=False,
        persistent_workers=(cfg.num_workers > 0),
    )
    val_loader = DataLoader(
        val_ds,
        batch_size=cfg.batch_size,
        shuffle=False,
        num_workers=0,
        pin_memory=False,
    )

    growth_w = compute_growth_stage_class_weights(train_df, cfg.growth_stage_classes).to(device)
    drought_w = compute_drought_pos_weight(train_df).to(device)
    dist_w = compute_disturbance_pos_weights(train_df, cfg.disturbance_targets, max_pos_weight=cfg.max_pos_weight).to(device)

    model = CropConditionModel(
        num_growth_classes=len(cfg.growth_stage_classes),
        num_disturbance_targets=len(cfg.disturbance_targets),
        num_drought_thresholds=len(cfg.drought_extent_thresholds),
        pretrained=True,
        dropout=cfg.dropout,
    ).to(device)

    loss_fn = CropConditionMultiTaskLoss(
        growth_class_weights=growth_w,
        drought_pos_weight=drought_w,
        disturbance_pos_weights=dist_w,
        growth_loss_weight=cfg.growth_loss_weight,
        drought_loss_weight=cfg.drought_loss_weight,
        drought_severity_loss_weight=cfg.drought_severity_loss_weight,
        disturbance_loss_weight=cfg.disturbance_loss_weight,
        label_smoothing=cfg.label_smoothing,
    ).to(device)

    optimizer = torch.optim.AdamW(model.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=cfg.epochs, eta_min=1e-6)
    use_amp = cfg.use_amp and device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda") if use_amp else None

    last_ckpt = cfg.checkpoints_dir / "last_model.pt"
    best_ckpt = cfg.checkpoints_dir / "best_model.pt"

    start_epoch = 1
    best_val_score = -1.0
    best_val_metrics: dict[str, Any] = {}
    history: list[dict[str, Any]] = []

    if resume and last_ckpt.exists():
        st = load_checkpoint(last_ckpt, map_location=device)
        model.load_state_dict(st["model_state_dict"])
        optimizer.load_state_dict(st["optimizer_state_dict"])
        scheduler.load_state_dict(st["scheduler_state_dict"])
        if scaler is not None and st.get("scaler_state_dict") is not None:
            scaler.load_state_dict(st["scaler_state_dict"])
        start_epoch = int(st["epoch"]) + 1
        best_val_score = float(st["best_val_score"])
        best_val_metrics = dict(st.get("best_val_metrics", {}))
        history = list(st.get("history", []))
        logger.info("Resuming Model C from epoch %d (best_val_score=%.4f)", start_epoch, best_val_score)

    logger.info(
        "Manual GT splits: train=%d (DR severity eligible=%d) | val=%d | growth_w=%s | drought_pos_w=%.2f | dist_pos_w=%s",
        len(train_ds),
        int(train_ds.drought_sev_valid.sum()),
        len(val_ds),
        [round(float(x), 3) for x in growth_w.cpu().tolist()],
        float(drought_w.cpu().item()),
        [round(float(x), 2) for x in dist_w.cpu().tolist()],
    )

    for epoch in range(start_epoch, cfg.epochs + 1):
        if device.type == "cuda":
            torch.cuda.reset_peak_memory_stats(device)
        model.train()
        tr_loss_sum, tr_n = 0.0, 0

        for batch in tqdm(train_loader, desc=f"Model C E{epoch}/{cfg.epochs}", leave=False):
            imgs = batch["image"].to(device)
            g_lbl = batch["growth_label"].to(device)
            g_val = batch["growth_valid"].to(device)
            dr_lbl = batch["drought_label"].to(device)
            dr_val = batch["drought_valid"].to(device)
            sev_ord = batch["drought_severity_ordinal"].to(device)
            sev_val = batch["drought_severity_valid"].to(device)
            dist_t = batch["disturbance_targets"].to(device)
            dist_v = batch["disturbance_valid"].to(device)

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast(device_type=device.type, enabled=use_amp):
                out = model(imgs)
                losses = loss_fn(out, g_lbl, g_val, dr_lbl, dr_val, sev_ord, sev_val, dist_t, dist_v)
                loss = losses["loss"]

            if scaler is not None and use_amp:
                scaler.scale(loss).backward()
                scaler.step(optimizer)
                scaler.update()
            else:
                loss.backward()
                optimizer.step()

            bs = imgs.size(0)
            tr_loss_sum += float(loss.item()) * bs
            tr_n += bs

        scheduler.step()
        val_m = evaluate_validation(model, val_loader, loss_fn, cfg, device)
        gpu_tel = query_gpu_telemetry(device)

        row = {
            "epoch": epoch,
            "lr": round(optimizer.param_groups[0]["lr"], 7),
            "train_loss": round(tr_loss_sum / max(tr_n, 1), 4),
            **val_m,
            **{f"gpu_{k}": v for k, v in gpu_tel.items() if k in ("temp_c", "torch_peak_mib", "cuda_used_mib")},
        }
        history.append(row)
        logger.info(
            "E%d/%d | tr_loss=%.4f | val_loss=%.4f | growth_f1=%.4f (acc=%.4f) | drought_f1=%.4f (pr_auc=%.4f sev_mae=%.2f) | dist_f1=%.4f (pr_auc=%.4f) | score=%.4f | GPU temp=%sC peak_vram=%sMiB used=%s/%sMiB",
            epoch,
            cfg.epochs,
            row["train_loss"],
            val_m["val_loss"],
            val_m["growth_macro_f1"],
            val_m["growth_acc"],
            val_m["drought_f1"],
            val_m["drought_pr_auc"],
            val_m["drought_sev_mae"],
            val_m["disturbance_macro_f1"],
            val_m["disturbance_macro_pr_auc"],
            val_m["val_score"],
            gpu_tel.get("temp_c", "n/a"),
            gpu_tel.get("torch_peak_mib", "n/a"),
            gpu_tel.get("cuda_used_mib", "n/a"),
            gpu_tel.get("cuda_total_mib", "n/a"),
        )

        is_best = val_m["val_score"] > best_val_score
        if is_best:
            best_val_score = val_m["val_score"]
            best_val_metrics = val_m

        ckpt_state = {
            "epoch": epoch,
            "model_state_dict": model.state_dict(),
            "optimizer_state_dict": optimizer.state_dict(),
            "scheduler_state_dict": scheduler.state_dict(),
            "scaler_state_dict": scaler.state_dict() if scaler is not None else None,
            "best_val_score": best_val_score,
            "best_val_metrics": best_val_metrics,
            "history": history,
            "growth_stage_classes": list(cfg.growth_stage_classes),
            "disturbance_targets": list(cfg.disturbance_targets),
            "drought_extent_thresholds": list(cfg.drought_extent_thresholds),
            "image_size": cfg.image_size,
            "drought_prob_threshold": cfg.drought_prob_threshold,
            "disturbance_threshold": cfg.disturbance_threshold,
            "label_provenance": "manual_ground_truth_only",
        }
        save_checkpoint(ckpt_state, cfg.checkpoints_dir / f"epoch_{epoch:02d}.pt")
        save_checkpoint(ckpt_state, last_ckpt)
        if is_best:
            save_checkpoint(ckpt_state, best_ckpt)
            logger.info("  -> New best Model C checkpoint saved (val_score=%.4f)", best_val_score)

    save_json(history, cfg.artifacts_dir / "training_history.json")
    del train_loader, val_loader, model, optimizer, scheduler, scaler
    if device.type == "cuda":
        torch.cuda.empty_cache()

    return {
        "best_val_score": best_val_score,
        "best_val_metrics": best_val_metrics,
        "best_checkpoint": str(best_ckpt),
        "last_checkpoint": str(last_ckpt),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Train AgriClaim AI Model C (Manual GT Only).")
    parser.add_argument("--agriclaim-root", type=str, default=None)
    parser.add_argument("--epochs", type=int, default=None)
    parser.add_argument("--batch-size", type=int, default=None)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--require-cuda", action="store_true", help="Fail safely if CUDA is unavailable.")
    args = parser.parse_args()

    cfg = get_model_c_config(args.agriclaim_root)
    if args.epochs is not None:
        cfg.epochs = args.epochs
    if args.batch_size is not None:
        cfg.batch_size = args.batch_size
    cfg.allow_ml_proxy_experiment = False

    logger = setup_logger("model_c_train", cfg.artifacts_dir / "training.log")
    try:
        device = get_device(require_cuda=args.require_cuda)
    except Exception as exc:
        logger.error("Aborting safely before training: %s", exc)
        raise

    init_tel = query_gpu_telemetry(device)
    logger.info(
        "Model C Device: %s | AMP: %s | Epochs: %d | Batch: %d | ML-Proxy: %s | GPU telemetry: %s",
        device,
        cfg.use_amp and device.type == "cuda",
        cfg.epochs,
        cfg.batch_size,
        cfg.allow_ml_proxy_experiment,
        init_tel,
    )
    save_json(
        {k: str(v) if isinstance(v, Path) else v for k, v in cfg.__dict__.items()},
        cfg.artifacts_dir / "training_config.json",
    )

    try:
        res = train_model_c(cfg, device, logger, resume=args.resume)
        logger.info(
            "Model C training complete. Best val_score=%.4f | best=%s | last=%s",
            res["best_val_score"],
            res["best_checkpoint"],
            res["last_checkpoint"],
        )
    except Exception as exc:
        logger.exception(
            "Model C training aborted safely (%s): %s | GPU telemetry: %s",
            type(exc).__name__,
            exc,
            query_gpu_telemetry(device),
        )
        raise


if __name__ == "__main__":
    main()
