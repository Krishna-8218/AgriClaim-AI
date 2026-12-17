"""Per-domain evaluation and confusion matrix generation for AgriClaim AI Model A."""

from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import argparse
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import torch
from torch.utils.data import DataLoader

from config import TrainConfig, get_config
from dataset import (
    DiseaseImageDataset,
    TaxonomyRegistry,
    get_transforms,
    load_domain_dataframes,
    load_taxonomy_registry,
)
from model import CropConditionedDiseaseModel
from utils import compute_classification_metrics, get_device, load_checkpoint, save_json, setup_logger


def plot_confusion_matrix_png(
    cm: np.ndarray,
    labels: list[str],
    title: str,
    out_path: Path,
) -> None:
    """Save normalized + raw count confusion matrix heatmap as PNG."""
    n = len(labels)
    figsize = (max(8, n * 0.45), max(7, n * 0.42))
    fig, ax = plt.subplots(figsize=figsize)
    row_sums = np.maximum(cm.sum(axis=1, keepdims=True), 1)
    cm_norm = cm / row_sums
    annot = n <= 25
    sns.heatmap(
        cm_norm,
        xticklabels=labels,
        yticklabels=labels,
        cmap="Blues",
        annot=cm if annot else False,
        fmt="d" if annot else "",
        cbar_kws={"label": "Row-Normalized Recall"},
        ax=ax,
    )
    ax.set_title(title, fontsize=12, fontweight="bold")
    ax.set_xlabel("Predicted Class")
    ax.set_ylabel("True Class")
    ax.tick_params(axis="x", rotation=75, labelsize=8)
    ax.tick_params(axis="y", rotation=0, labelsize=8)
    plt.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


@torch.no_grad()
def predict_loader(
    model: CropConditionedDiseaseModel,
    loader: DataLoader,
    device: torch.device,
) -> dict[str, np.ndarray]:
    """Collect true labels, predicted crops, and both predicted-crop-masked and oracle-crop-masked predictions."""
    model.eval()
    crop_true, crop_pred = [], []
    cond_true, cond_pred_auto, cond_pred_oracle = [], [], []
    cond_probs_list = []

    for images, c_ids, k_ids, _ in loader:
        images = images.to(device, non_blocking=True)
        c_ids_dev = c_ids.to(device, non_blocking=True)

        out_auto = model(images, crop_ids=None)
        out_oracle = model(images, crop_ids=c_ids_dev)

        crop_true.extend(c_ids.tolist())
        crop_pred.extend(torch.argmax(out_auto["crop_logits"], dim=1).cpu().tolist())
        cond_true.extend(k_ids.tolist())
        cond_pred_auto.extend(torch.argmax(out_auto["masked_condition_logits"], dim=1).cpu().tolist())
        cond_pred_oracle.extend(torch.argmax(out_oracle["masked_condition_logits"], dim=1).cpu().tolist())
        cond_probs_list.append(torch.softmax(out_auto["masked_condition_logits"], dim=1).cpu().numpy())

    return {
        "crop_true": np.array(crop_true),
        "crop_pred": np.array(crop_pred),
        "cond_true": np.array(cond_true),
        "cond_pred_auto": np.array(cond_pred_auto),
        "cond_pred_oracle": np.array(cond_pred_oracle),
        "cond_probs_auto": np.vstack(cond_probs_list),
    }


def evaluate_domain(
    domain_key: str,
    display_name: str,
    test_df: pd.DataFrame,
    model: CropConditionedDiseaseModel,
    registry: TaxonomyRegistry,
    cfg: TrainConfig,
    device: torch.device,
    image_size: int,
) -> dict[str, Any]:
    """Evaluate a single domain test split and export metrics, per-class CSV, and confusion matrix."""
    tf = get_transforms(image_size, is_train=False, stage=2)
    ds = DiseaseImageDataset(test_df, tf)
    loader = DataLoader(ds, batch_size=cfg.stage2_batch_size, shuffle=False, num_workers=0)

    preds = predict_loader(model, loader, device)
    present_crops = sorted(set(preds["crop_true"].tolist()))
    present_conds = sorted(set(preds["cond_true"].tolist()))

    crop_metrics = compute_classification_metrics(
        preds["crop_true"], preds["crop_pred"], registry.crops, present_labels=present_crops
    )
    cond_metrics_auto = compute_classification_metrics(
        preds["cond_true"], preds["cond_pred_auto"], registry.conditions, present_labels=present_conds
    )
    cond_metrics_oracle = compute_classification_metrics(
        preds["cond_true"], preds["cond_pred_oracle"], registry.conditions, present_labels=present_conds
    )

    # Save confusion matrices (auto crop-masked) as CSV and PNG
    cm_arr = np.array(cond_metrics_auto["confusion_matrix"])
    cm_labels = cond_metrics_auto["confusion_labels"]
    pd.DataFrame(cm_arr, index=cm_labels, columns=cm_labels).to_csv(
        cfg.eval_dir / f"confusion_matrix_{domain_key}.csv"
    )
    plot_confusion_matrix_png(
        cm_arr,
        cm_labels,
        f"{display_name} Test Confusion Matrix (Auto Crop-Conditioned, n={len(test_df)})",
        cfg.eval_dir / f"confusion_matrix_{domain_key}.png",
    )

    # Save per-class metrics CSV
    per_cls_rows = []
    for cname, stats in cond_metrics_auto["per_class"].items():
        ora = cond_metrics_oracle["per_class"][cname]
        per_cls_rows.append(
            {
                "condition": cname,
                "category": registry.condition_meta[cname]["category"],
                "support": stats["support"],
                "precision_auto_crop": stats["precision"],
                "recall_auto_crop": stats["recall"],
                "f1_auto_crop": stats["f1_score"],
                "recall_declared_crop": ora["recall"],
                "f1_declared_crop": ora["f1_score"],
            }
        )
    pd.DataFrame(per_cls_rows).to_csv(cfg.eval_dir / f"per_class_metrics_{domain_key}.csv", index=False)

    return {
        "domain": display_name,
        "test_samples": int(len(test_df)),
        "crop_classification": {
            "accuracy": crop_metrics["accuracy"],
            "macro_f1": crop_metrics["macro_f1"],
            "balanced_accuracy": crop_metrics["balanced_accuracy"],
        },
        "condition_auto_crop_masked": {
            k: v for k, v in cond_metrics_auto.items() if k not in ("confusion_matrix", "confusion_labels")
        },
        "condition_declared_crop_masked": {
            k: v for k, v in cond_metrics_oracle.items() if k not in ("confusion_matrix", "confusion_labels")
        },
    }


@torch.no_grad()
def evaluate_rice_maize_5fold_ensemble(
    rm_test_df: pd.DataFrame,
    registry: TaxonomyRegistry,
    cfg: TrainConfig,
    device: torch.device,
    image_size: int,
) -> dict[str, Any] | None:
    """Evaluate 5-fold CV ensemble on the locked Rice & Maize test set."""
    fold_ckpts = [cfg.checkpoints_dir / f"stage2_rm_cv_fold{f}.pt" for f in range(cfg.stage2_cv_folds)]
    if not all(p.exists() for p in fold_ckpts):
        return None

    tf = get_transforms(image_size, is_train=False, stage=2)
    loader = DataLoader(DiseaseImageDataset(rm_test_df, tf), batch_size=cfg.stage2_batch_size, shuffle=False, num_workers=0)

    prob_sum = None
    crop_prob_sum = None
    y_crop_true, y_cond_true = [], []

    for f_idx, ckpt_path in enumerate(fold_ckpts):
        m = CropConditionedDiseaseModel(
            num_crops=len(registry.crops),
            num_conditions=len(registry.conditions),
            crop_condition_mask=registry.crop_condition_mask,
            pretrained=False,
            dropout=cfg.dropout,
        ).to(device)
        st = load_checkpoint(ckpt_path, map_location=device)
        m.load_state_dict(st["model_state_dict"])
        m.eval()

        fold_cond_probs = []
        fold_crop_probs = []
        for images, c_ids, k_ids, _ in loader:
            images = images.to(device, non_blocking=True)
            out = m(images, crop_ids=None)
            fold_cond_probs.append(torch.softmax(out["masked_condition_logits"], dim=1).cpu().numpy())
            fold_crop_probs.append(torch.softmax(out["crop_logits"], dim=1).cpu().numpy())
            if f_idx == 0:
                y_crop_true.extend(c_ids.tolist())
                y_cond_true.extend(k_ids.tolist())

        p_cond = np.vstack(fold_cond_probs)
        p_crop = np.vstack(fold_crop_probs)
        prob_sum = p_cond if prob_sum is None else (prob_sum + p_cond)
        crop_prob_sum = p_crop if crop_prob_sum is None else (crop_prob_sum + p_crop)

    avg_cond = prob_sum / len(fold_ckpts)
    avg_crop = crop_prob_sum / len(fold_ckpts)
    y_kt = np.array(y_cond_true)
    y_kp = np.argmax(avg_cond, axis=1)
    y_ct = np.array(y_crop_true)
    y_cp = np.argmax(avg_crop, axis=1)

    present_conds = sorted(set(y_kt.tolist()))
    cond_m = compute_classification_metrics(y_kt, y_kp, registry.conditions, present_labels=present_conds)
    crop_acc = float((y_ct == y_cp).mean())

    cm_arr = np.array(cond_m["confusion_matrix"])
    cm_labels = cond_m["confusion_labels"]
    pd.DataFrame(cm_arr, index=cm_labels, columns=cm_labels).to_csv(
        cfg.eval_dir / "confusion_matrix_rice_and_maize_5fold_ensemble.csv"
    )
    plot_confusion_matrix_png(
        cm_arr,
        cm_labels,
        f"Rice & Maize Test Confusion Matrix (5-Fold CV Ensemble, n={len(rm_test_df)})",
        cfg.eval_dir / "confusion_matrix_rice_and_maize_5fold_ensemble.png",
    )
    return {
        "crop_accuracy": round(crop_acc, 4),
        **{k: v for k, v in cond_m.items() if k not in ("confusion_matrix", "confusion_labels")},
    }


def run_evaluation(cfg: TrainConfig, checkpoint_path: Path | None = None) -> dict[str, Any]:
    """Run independent per-domain test evaluations and save report."""
    logger = setup_logger("model_a_eval", cfg.eval_dir / "evaluation.log")
    device = get_device()
    registry = load_taxonomy_registry(cfg.mapping_csv_path)
    dfs = load_domain_dataframes(cfg, registry)

    ckpt_path = checkpoint_path or (cfg.checkpoints_dir / "best_model.pt")
    if not ckpt_path.exists():
        raise FileNotFoundError(f"Checkpoint not found: {ckpt_path}")

    ckpt = load_checkpoint(ckpt_path, map_location=device)
    image_size = int(ckpt.get("image_size", cfg.stage2_image_size))
    model = CropConditionedDiseaseModel(
        num_crops=len(registry.crops),
        num_conditions=len(registry.conditions),
        crop_condition_mask=registry.crop_condition_mask,
        pretrained=False,
        dropout=cfg.dropout,
    ).to(device)
    model.load_state_dict(ckpt["model_state_dict"])

    logger.info("Evaluating checkpoint %s (image_size=%d) on device=%s", ckpt_path, image_size, device)

    pv_test = dfs["plantvillage"][dfs["plantvillage"]["split"] == "test"].reset_index(drop=True)
    pd_test = dfs["plantdoc"][dfs["plantdoc"]["split"] == "test"].reset_index(drop=True)
    rm_test = dfs["rice_and_maize"][dfs["rice_and_maize"]["split"] == "test"].reset_index(drop=True)

    results = {
        "checkpoint": str(ckpt_path),
        "image_size": image_size,
        "domains": {
            "plantvillage_test": evaluate_domain("plantvillage", "PlantVillage", pv_test, model, registry, cfg, device, image_size),
            "plantdoc_clean_test": evaluate_domain("plantdoc", "Clean PlantDoc", pd_test, model, registry, cfg, device, image_size),
            "rice_and_maize_test": evaluate_domain("rice_and_maize", "Rice & Maize", rm_test, model, registry, cfg, device, image_size),
        },
    }
    ens = evaluate_rice_maize_5fold_ensemble(rm_test, registry, cfg, device, image_size)
    if ens is not None:
        results["rice_and_maize_5fold_ensemble_test"] = ens

    save_json(results, cfg.eval_dir / "evaluation_report.json")

    # Write concise human-readable Markdown summary
    lines = ["# Model A Per-Domain Evaluation Summary", ""]
    lines.append(f"**Checkpoint:** `{ckpt_path}` | **Input Size:** `{image_size}x{image_size}`")
    lines.append("")
    lines.append("| Domain Test Set | Samples | Classes | Crop Acc | Cond Acc (Auto Crop) | Balanced Acc | Macro Prec | Macro Recall | Macro F1 | Cond Acc (Declared Crop) | Macro F1 (Declared Crop) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for key, dom in results["domains"].items():
        ca = dom["condition_auto_crop_masked"]
        co = dom["condition_declared_crop_masked"]
        lines.append(
            f"| {dom['domain']} | {dom['test_samples']:,} | {ca['num_classes_evaluated']} | "
            f"{dom['crop_classification']['accuracy']:.4f} | {ca['accuracy']:.4f} | {ca['balanced_accuracy']:.4f} | "
            f"{ca['macro_precision']:.4f} | {ca['macro_recall']:.4f} | {ca['macro_f1']:.4f} | "
            f"{co['accuracy']:.4f} | {co['macro_f1']:.4f} |"
        )
    if ens is not None:
        lines.append(
            f"| Rice & Maize (5-Fold CV Ensemble) | {ens['num_samples']} | {ens['num_classes_evaluated']} | "
            f"{ens['crop_accuracy']:.4f} | {ens['accuracy']:.4f} | {ens['balanced_accuracy']:.4f} | "
            f"{ens['macro_precision']:.4f} | {ens['macro_recall']:.4f} | {ens['macro_f1']:.4f} | — | — |"
        )
    (cfg.eval_dir / "evaluation_summary.md").write_text("\n".join(lines), encoding="utf-8")
    logger.info("Saved evaluation report to %s", cfg.eval_dir / "evaluation_report.json")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate AgriClaim AI Model A separately per domain.")
    parser.add_argument("--agriclaim-root", type=str, default=None)
    parser.add_argument("--checkpoint", type=str, default=None)
    args = parser.parse_args()

    cfg = get_config(args.agriclaim_root)
    ckpt = Path(args.checkpoint) if args.checkpoint else None
    run_evaluation(cfg, checkpoint_path=ckpt)


if __name__ == "__main__":
    main()
