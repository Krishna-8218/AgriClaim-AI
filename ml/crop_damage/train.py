"""Training pipeline for AgriClaim AI Model B (Crop Damage Category & Ordinal Extent).

Trains EfficientNet-B0 with two task-specific heads on farmer-grouped splits:
  - Arm A (baseline): includes all 15,046 training pairs in both losses.
  - Arm B (masked_inconsistent): keeps all 15,046 rows for damage classification
    but masks out the 129 semantically inconsistent (G, extent>0) / (damaged, extent=0)
    training pairs from the ordinal extent loss.

Compares Arm A vs Arm B strictly on validation (never touching locked test),
documents the experiment, and saves the winning checkpoint as best_model.pt.
"""

from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import argparse
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch.utils.data import DataLoader
from tqdm import tqdm

from config import ModelBConfig, get_model_b_config
from dataset import (
    CropDamageDataset,
    build_damage_balanced_sampler,
    get_damage_transforms,
    load_crop_damage_split,
)
from model import CropDamageAssessmentModel, CropDamageMultiTaskLoss
from utils import (
    compute_damage_metrics,
    compute_extent_metrics,
    get_device,
    load_checkpoint,
    save_checkpoint,
    save_json,
    set_seed,
    setup_logger,
)


@torch.no_grad()
def evaluate_validation(
    model: CropDamageAssessmentModel,
    val_loader: DataLoader,
    val_df: Any,
    loss_fn: CropDamageMultiTaskLoss,
    cfg: ModelBConfig,
    device: torch.device,
) -> dict[str, Any]:
    """Evaluate validation split overall, damaged-only, and consistent-subset metrics."""
    model.eval()
    total_loss, dmg_loss_sum, ext_loss_sum, total_n = 0.0, 0.0, 0.0, 0
    y_dmg_true, y_dmg_pred = [], []
    y_ext_true, y_ext_pred = [], []
    y_ord_true, y_ord_prob = [], []

    for batch in val_loader:
        imgs = batch["image"].to(device)
        d_lbl = batch["damage_label"].to(device)
        d_val = batch["damage_valid"].to(device)
        e_ord = batch["extent_ordinal"].to(device)
        e_val_f = batch["extent_value"].to(device)
        e_mask = batch["extent_valid"].to(device)

        out = model(imgs)
        losses = loss_fn(out, d_lbl, d_val, e_ord, e_val_f, e_mask)
        bs = imgs.size(0)
        total_loss += float(losses["loss"].item()) * bs
        dmg_loss_sum += float(losses["damage_loss"].item()) * bs
        ext_loss_sum += float(losses["extent_loss"].item()) * bs
        total_n += bs

        y_dmg_true.extend(d_lbl.cpu().tolist())
        y_dmg_pred.extend(torch.argmax(out["damage_logits"], dim=1).cpu().tolist())
        y_ext_true.extend((e_val_f.cpu().numpy() * 100.0).tolist())
        y_ext_pred.extend(out["predicted_extent"].cpu().tolist())
        y_ord_true.append(e_ord.cpu().numpy())
        y_ord_prob.append(out["extent_threshold_probs"].cpu().numpy())

    y_dt = np.array(y_dmg_true)
    y_dp = np.array(y_dmg_pred)
    y_et = np.array(y_ext_true)
    y_ep = np.array(y_ext_pred)
    y_ot = np.vstack(y_ord_true)
    y_op = np.vstack(y_ord_prob)

    dmg_m = compute_damage_metrics(y_dt, y_dp, list(cfg.primary_classes))
    ext_all = compute_extent_metrics(y_et, y_ep, y_ot, y_op)

    g_idx = cfg.primary_classes.index("G")
    damaged_mask = y_dt != g_idx
    ext_damaged = compute_extent_metrics(
        y_et[damaged_mask], y_ep[damaged_mask], y_ot[damaged_mask], y_op[damaged_mask]
    )

    cons_mask = ~val_df["is_inconsistent_pair"].to_numpy(dtype=bool)
    ext_consistent = compute_extent_metrics(
        y_et[cons_mask], y_ep[cons_mask], y_ot[cons_mask], y_op[cons_mask]
    )

    # Composite validation selection score balancing Macro-F1 and damaged-only MAE
    val_score = 0.70 * dmg_m["macro_f1"] + 0.30 * max(0.0, 1.0 - ext_damaged["mae"] / 50.0)

    return {
        "val_loss": round(total_loss / max(total_n, 1), 4),
        "val_damage_loss": round(dmg_loss_sum / max(total_n, 1), 4),
        "val_extent_loss": round(ext_loss_sum / max(total_n, 1), 4),
        "damage_acc": dmg_m["accuracy"],
        "damage_bal_acc": dmg_m["balanced_accuracy"],
        "damage_macro_f1": dmg_m["macro_f1"],
        "binary_any_damage_f1": dmg_m["binary_any_damage"]["f1"],
        "extent_mae_all": ext_all["mae"],
        "extent_within10_all": ext_all["within_10_pct_acc"],
        "extent_mae_damaged": ext_damaged["mae"],
        "extent_within10_damaged": ext_damaged["within_10_pct_acc"],
        "extent_mae_consistent": ext_consistent["mae"],
        "extent_within10_consistent": ext_consistent["within_10_pct_acc"],
        "val_score": round(val_score, 4),
    }


def query_gpu_telemetry(device: torch.device) -> dict[str, Any]:
    """Query PyTorch CUDA VRAM usage and nvidia-smi temperature/memory telemetry."""
    if device.type != "cuda" or not torch.cuda.is_available():
        return {"device": str(device)}
    free_b, total_b = torch.cuda.mem_get_info(device)
    info: dict[str, Any] = {
        "torch_alloc_mib": round(torch.cuda.memory_allocated(device) / (1024**2), 1),
        "torch_peak_mib": round(torch.cuda.max_memory_allocated(device) / (1024**2), 1),
        "cuda_used_mib": round((total_b - free_b) / (1024**2), 1),
        "cuda_total_mib": round(total_b / (1024**2), 1),
    }
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=temperature.gpu,memory.used,memory.total,utilization.gpu,power.draw",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip().splitlines()[0]
        parts = [p.strip() for p in out.split(",")]
        if len(parts) >= 5:
            info["temp_c"] = float(parts[0])
            info["smi_mem_used_mib"] = float(parts[1])
            info["smi_mem_total_mib"] = float(parts[2])
            info["gpu_util_pct"] = float(parts[3])
            info["power_w"] = float(parts[4])
    except Exception:
        pass
    return info


def train_arm(
    arm_name: str,
    mask_inconsistent_extent: bool,
    cfg: ModelBConfig,
    device: torch.device,
    logger: Any,
    resume: bool = False,
) -> dict[str, Any]:
    """Train one Model B configuration arm and return best validation results."""
    set_seed(cfg.seed)
    cfg_arm = ModelBConfig(
        agriclaim_root=cfg.agriclaim_root,
        original_eotg_dir=cfg.original_eotg_dir,
        image_size=cfg.image_size,
        seed=cfg.seed,
        mask_inconsistent_extent=mask_inconsistent_extent,
        epochs=cfg.epochs,
        batch_size=cfg.batch_size,
        lr=cfg.lr,
        weight_decay=cfg.weight_decay,
        num_workers=cfg.num_workers,
        use_amp=cfg.use_amp,
    )

    train_df = load_crop_damage_split(cfg_arm, "train")
    val_df = load_crop_damage_split(cfg_arm, "val")

    train_ds = CropDamageDataset(train_df, cfg_arm, get_damage_transforms(cfg_arm.image_size, is_train=True))
    # Evaluate validation against unmodified ground-truth extent (never mask val)
    cfg_val_clean = ModelBConfig(
        agriclaim_root=cfg.agriclaim_root,
        original_eotg_dir=cfg.original_eotg_dir,
        image_size=cfg.image_size,
        mask_inconsistent_extent=False,
    )
    val_ds = CropDamageDataset(val_df, cfg_val_clean, get_damage_transforms(cfg_arm.image_size, is_train=False))

    logger.info(
        "[%s] mask_inconsistent_extent=%s | train=%d (extent_valid=%d) | val=%d",
        arm_name,
        mask_inconsistent_extent,
        len(train_ds),
        int(train_ds.ext_valid.sum()),
        len(val_ds),
    )

    sampler = build_damage_balanced_sampler(train_df, alpha=cfg_arm.sampling_alpha, seed=cfg_arm.seed)
    # pin_memory=False avoids Windows WDDM CUDA page-locked allocation instability
    train_loader = DataLoader(
        train_ds,
        batch_size=cfg_arm.batch_size,
        sampler=sampler,
        num_workers=cfg_arm.num_workers,
        pin_memory=False,
        persistent_workers=(cfg_arm.num_workers > 0),
    )
    val_loader = DataLoader(
        val_ds,
        batch_size=cfg_arm.batch_size,
        shuffle=False,
        num_workers=0,
        pin_memory=False,
    )

    model = CropDamageAssessmentModel(
        num_damage_classes=len(cfg_arm.primary_classes),
        num_extent_thresholds=len(cfg_arm.extent_thresholds),
        extent_mode=cfg_arm.extent_mode,
        pretrained=True,
        dropout=cfg_arm.dropout,
    ).to(device)

    loss_fn = CropDamageMultiTaskLoss(
        extent_mode=cfg_arm.extent_mode,
        damage_loss_weight=cfg_arm.damage_loss_weight,
        extent_loss_weight=cfg_arm.extent_loss_weight,
        label_smoothing=cfg_arm.label_smoothing,
    ).to(device)

    optimizer = torch.optim.AdamW(model.parameters(), lr=cfg_arm.lr, weight_decay=cfg_arm.weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=cfg_arm.epochs, eta_min=1e-6)
    use_amp = cfg_arm.use_amp and device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda") if use_amp else None

    last_ckpt = cfg.checkpoints_dir / f"{arm_name}_last.pt"
    best_ckpt = cfg.checkpoints_dir / f"{arm_name}_best.pt"

    start_epoch = 1
    best_val_score = -1.0
    best_val_metrics: dict[str, Any] = {}
    history: list[dict[str, Any]] = []

    if resume and last_ckpt.exists():
        st = load_checkpoint(last_ckpt, map_location=device)
        model.load_state_dict(st["model_state_dict"])
        optimizer.load_state_dict(st["optimizer_state_dict"])
        scheduler.load_state_dict(st["scheduler_state_dict"])
        start_epoch = int(st["epoch"]) + 1
        best_val_score = float(st["best_val_score"])
        best_val_metrics = dict(st.get("best_val_metrics", {}))
        history = list(st.get("history", []))
        logger.info("[%s] Resuming from epoch %d (best_val_score=%.4f)", arm_name, start_epoch, best_val_score)

    for epoch in range(start_epoch, cfg_arm.epochs + 1):
        if device.type == "cuda":
            torch.cuda.reset_peak_memory_stats(device)
        model.train()
        tr_loss_sum, tr_dmg_sum, tr_ext_sum, tr_n = 0.0, 0.0, 0.0, 0

        for batch in tqdm(train_loader, desc=f"{arm_name} E{epoch}/{cfg_arm.epochs}", leave=False):
            imgs = batch["image"].to(device)
            d_lbl = batch["damage_label"].to(device)
            d_val = batch["damage_valid"].to(device)
            e_ord = batch["extent_ordinal"].to(device)
            e_val_f = batch["extent_value"].to(device)
            e_mask = batch["extent_valid"].to(device)

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast(device_type=device.type, enabled=use_amp):
                out = model(imgs)
                losses = loss_fn(out, d_lbl, d_val, e_ord, e_val_f, e_mask)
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
            tr_dmg_sum += float(losses["damage_loss"].item()) * bs
            tr_ext_sum += float(losses["extent_loss"].item()) * bs
            tr_n += bs

        scheduler.step()
        val_m = evaluate_validation(model, val_loader, val_df, loss_fn, cfg_arm, device)
        gpu_tel = query_gpu_telemetry(device)

        row = {
            "epoch": epoch,
            "lr": round(optimizer.param_groups[0]["lr"], 7),
            "train_loss": round(tr_loss_sum / max(tr_n, 1), 4),
            "train_damage_loss": round(tr_dmg_sum / max(tr_n, 1), 4),
            "train_extent_loss": round(tr_ext_sum / max(tr_n, 1), 4),
            **val_m,
            **{f"gpu_{k}": v for k, v in gpu_tel.items() if k in ("temp_c", "torch_peak_mib", "cuda_used_mib")},
        }
        history.append(row)
        logger.info(
            "[%s] E%d/%d | tr_loss=%.4f | val_loss=%.4f | dmg_acc=%.4f dmg_f1=%.4f | mae_all=%.2f mae_dmg=%.2f w10_dmg=%.4f | score=%.4f | GPU temp=%sC peak_vram=%sMiB used=%s/%sMiB",
            arm_name, epoch, cfg_arm.epochs, row["train_loss"], val_m["val_loss"],
            val_m["damage_acc"], val_m["damage_macro_f1"],
            val_m["extent_mae_all"], val_m["extent_mae_damaged"],
            val_m["extent_within10_damaged"], val_m["val_score"],
            gpu_tel.get("temp_c", "n/a"), gpu_tel.get("torch_peak_mib", "n/a"),
            gpu_tel.get("cuda_used_mib", "n/a"), gpu_tel.get("cuda_total_mib", "n/a"),
        )

        is_best = val_m["val_score"] > best_val_score
        if is_best:
            best_val_score = val_m["val_score"]
            best_val_metrics = val_m

        ckpt_state = {
            "arm_name": arm_name,
            "mask_inconsistent_extent": mask_inconsistent_extent,
            "epoch": epoch,
            "model_state_dict": model.state_dict(),
            "optimizer_state_dict": optimizer.state_dict(),
            "scheduler_state_dict": scheduler.state_dict(),
            "best_val_score": best_val_score,
            "best_val_metrics": best_val_metrics,
            "history": history,
            "primary_classes": list(cfg_arm.primary_classes),
            "extent_thresholds": list(cfg_arm.extent_thresholds),
            "extent_mode": cfg_arm.extent_mode,
            "image_size": cfg_arm.image_size,
        }
        save_checkpoint(ckpt_state, last_ckpt)
        if is_best:
            save_checkpoint(ckpt_state, best_ckpt)
            logger.info("  -> New best [%s] checkpoint (val_score=%.4f)", arm_name, best_val_score)

    save_json(history, cfg.artifacts_dir / f"{arm_name}_history.json")
    del train_loader, val_loader, model, optimizer, scheduler, scaler
    if device.type == "cuda":
        torch.cuda.empty_cache()
    return {
        "arm_name": arm_name,
        "mask_inconsistent_extent": mask_inconsistent_extent,
        "train_samples": int(len(train_ds)),
        "train_extent_valid_samples": int(train_ds.ext_valid.sum()),
        "best_val_score": best_val_score,
        "best_val_metrics": best_val_metrics,
        "best_checkpoint": str(best_ckpt),
    }


def _write_ablation_report(arm_a: dict[str, Any], arm_b: dict[str, Any], winner: dict[str, Any], cfg: ModelBConfig) -> None:
    report = {
        "experiment": "Inconsistent (damage, extent) pairs handling in EotG training set (129 train pairs)",
        "arm_a_include_inconsistent": arm_a,
        "arm_b_mask_inconsistent_extent": arm_b,
        "selected_winner_on_validation": winner["arm_name"],
        "selection_criterion": "0.70 * val_damage_macro_f1 + 0.30 * max(0, 1 - val_extent_mae_damaged / 50.0)",
    }
    save_json(report, cfg.reports_dir / "model_b_inconsistent_pair_ablation.json")

    ma = arm_a["best_val_metrics"]
    mb = arm_b["best_val_metrics"]
    lines = [
        "# Model B Ablation: Handling 161 Inconsistent `(damage, extent)` Pairs",
        "",
        "Original manual annotations in `processed/crop_damage/` were preserved unmodified.",
        "- **Arm A (`include_inconsistent`)**: All `15,046` training samples active in both damage and extent losses (`129` inconsistent train pairs included).",
        "- **Arm B (`mask_inconsistent_extent`)**: All `15,046` training samples active in damage loss, while `extent_valid` is masked (`False`) on the `129` inconsistent train pairs (`14,917` active extent targets).",
        "",
        "## Validation Comparison (`n = 3,239`, consistent subset `n = 3,223`)",
        "",
        "| Metric | Arm A (`include_inconsistent`) | Arm B (`mask_inconsistent_extent`) |",
        "|---|---:|---:|",
        f"| Damage Accuracy | {ma['damage_acc']:.4f} | {mb['damage_acc']:.4f} |",
        f"| Damage Balanced Acc | {ma['damage_bal_acc']:.4f} | {mb['damage_bal_acc']:.4f} |",
        f"| Damage Macro-F1 | {ma['damage_macro_f1']:.4f} | {mb['damage_macro_f1']:.4f} |",
        f"| Binary Any-Damage F1 | {ma['binary_any_damage_f1']:.4f} | {mb['binary_any_damage_f1']:.4f} |",
        f"| Extent MAE (All Val) | {ma['extent_mae_all']:.3f} | {mb['extent_mae_all']:.3f} |",
        f"| Extent Within-±10% (All Val) | {ma['extent_within10_all']:.4f} | {mb['extent_within10_all']:.4f} |",
        f"| Extent MAE (Damaged-Only Val) | {ma['extent_mae_damaged']:.3f} | {mb['extent_mae_damaged']:.3f} |",
        f"| Extent Within-±10% (Damaged-Only Val) | {ma['extent_within10_damaged']:.4f} | {mb['extent_within10_damaged']:.4f} |",
        f"| Extent MAE (Consistent Val) | {ma['extent_mae_consistent']:.3f} | {mb['extent_mae_consistent']:.3f} |",
        f"| **Composite Selection Score** | **{ma['val_score']:.4f}** | **{mb['val_score']:.4f}** |",
        "",
        f"**Selected Winner on Validation:** `{winner['arm_name']}` (`best_model.pt` copied from `{Path(winner['best_checkpoint']).name}`).",
        "",
    ]
    (cfg.reports_dir / "model_b_inconsistent_pair_ablation.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Train AgriClaim AI Model B (Crop Damage & Extent).")
    parser.add_argument("--agriclaim-root", type=str, default=None)
    parser.add_argument("--experiment", type=str, choices=["ablation", "single"], default="ablation")
    parser.add_argument("--mask-inconsistent-extent", action="store_true")
    parser.add_argument("--epochs", type=int, default=None)
    parser.add_argument("--batch-size", type=int, default=None)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--require-cuda", action="store_true", help="Fail safely if CUDA is unavailable instead of falling back to CPU.")
    args = parser.parse_args()

    cfg = get_model_b_config(args.agriclaim_root)
    if args.epochs is not None:
        cfg.epochs = args.epochs
    if args.batch_size is not None:
        cfg.batch_size = args.batch_size

    logger = setup_logger("model_b_train", cfg.artifacts_dir / "training.log")
    if args.require_cuda and not torch.cuda.is_available():
        logger.error("CUDA is unavailable while --require-cuda is set. Stopping safely without CPU fallback.")
        raise RuntimeError("CUDA is unavailable; refusing CPU fallback.")

    device = get_device()
    init_tel = query_gpu_telemetry(device)
    logger.info(
        "Model B Device: %s | AMP: %s | Epochs: %d | Batch: %d | GPU telemetry: %s",
        device, cfg.use_amp and device.type == "cuda", cfg.epochs, cfg.batch_size, init_tel,
    )
    save_json({k: str(v) if isinstance(v, Path) else v for k, v in cfg.__dict__.items()}, cfg.artifacts_dir / "training_config.json")

    best_model_path = cfg.checkpoints_dir / "best_model.pt"

    try:
        if args.experiment == "ablation":
            arm_a = train_arm("arm_a_include_inconsistent", False, cfg, device, logger, resume=args.resume)
            arm_b = train_arm("arm_b_mask_inconsistent_extent", True, cfg, device, logger, resume=args.resume)
            winner = arm_b if arm_b["best_val_score"] >= arm_a["best_val_score"] else arm_a
            shutil.copy2(winner["best_checkpoint"], best_model_path)
            _write_ablation_report(arm_a, arm_b, winner, cfg)
            logger.info("Ablation complete. Winner=%s copied to %s", winner["arm_name"], best_model_path)
        else:
            name = "arm_b_mask_inconsistent_extent" if args.mask_inconsistent_extent else "arm_a_include_inconsistent"
            res = train_arm(name, args.mask_inconsistent_extent, cfg, device, logger, resume=args.resume)
            shutil.copy2(res["best_checkpoint"], best_model_path)
            logger.info("Single arm training complete. Saved %s", best_model_path)
    except Exception as exc:
        logger.exception("Training aborted safely (%s): %s | GPU telemetry: %s", type(exc).__name__, exc, query_gpu_telemetry(device))
        raise


if __name__ == "__main__":
    main()
