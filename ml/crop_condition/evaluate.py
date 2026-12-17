"""Locked test set evaluation for AgriClaim AI Model C (Crop Condition Assessment).

Evaluates all three prediction groups on processed/crop_condition/manual_ground_truth/test.csv:
  1. 4-class growth-stage classification (S, V, F, M).
  2. Binary drought detection (DR vs non-DR) + conditional severity estimation strictly on eligible
     manually labeled drought plots (damage == 'DR' & extent > 0, plus all DR).
  3. 4-target multi-label disturbance prediction.

Also reports maize vs. non-maize splits separately, per-class metrics, confusion matrices,
precision-recall curves, and drought extent plots.
"""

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

from config import DISTURBANCE_LABELS, GROWTH_STAGE_LABELS, ModelCConfig, get_model_c_config
from dataset import CropConditionDataset, get_condition_transforms, load_crop_condition_split
from model import CropConditionModel
from utils import (
    compute_disturbance_metrics,
    compute_drought_detection_metrics,
    compute_drought_severity_metrics,
    compute_growth_metrics,
    get_device,
    load_checkpoint,
    save_json,
    setup_logger,
)

sns.set_theme(style="whitegrid", context="notebook")


@torch.no_grad()
def run_inference_on_split(
    model: CropConditionModel,
    df: pd.DataFrame,
    cfg: ModelCConfig,
    device: torch.device,
) -> dict[str, np.ndarray]:
    ds = CropConditionDataset(df, cfg, get_condition_transforms(cfg.image_size, is_train=False))
    loader = DataLoader(ds, batch_size=cfg.batch_size, shuffle=False, num_workers=0, pin_memory=False)
    model.eval()

    g_true, g_pred, g_probs = [], [], []
    dr_true, dr_prob = [], []
    sev_true, sev_pred, sev_ord_t, sev_ord_p, sev_valid = [], [], [], [], []
    dist_true, dist_prob = [], []

    for batch in loader:
        imgs = batch["image"].to(device)
        out = model(imgs)
        gp = torch.softmax(out["growth_logits"], dim=1).cpu().numpy()

        g_true.extend(batch["growth_label"].tolist())
        g_pred.extend(np.argmax(gp, axis=1).tolist())
        g_probs.append(gp)

        dr_true.extend(batch["drought_label"].tolist())
        dr_prob.extend(out["drought_prob"].cpu().tolist())

        sev_true.extend((batch["drought_severity_value"].numpy() * 100.0).tolist())
        sev_pred.extend(out["predicted_drought_extent"].cpu().tolist())
        sev_ord_t.append(batch["drought_severity_ordinal"].numpy())
        sev_ord_p.append(out["drought_severity_threshold_probs"].cpu().numpy())
        sev_valid.extend(batch["drought_severity_valid"].bool().tolist())

        dist_true.append(batch["disturbance_targets"].numpy())
        dist_prob.append(out["disturbance_probs"].cpu().numpy())

    return {
        "g_true": np.array(g_true),
        "g_pred": np.array(g_pred),
        "g_probs": np.vstack(g_probs),
        "dr_true": np.array(dr_true),
        "dr_prob": np.array(dr_prob),
        "sev_true": np.array(sev_true),
        "sev_pred": np.array(sev_pred),
        "sev_ord_true": np.vstack(sev_ord_t),
        "sev_ord_probs": np.vstack(sev_ord_p),
        "sev_valid": np.array(sev_valid, dtype=bool),
        "dist_true": np.vstack(dist_true),
        "dist_prob": np.vstack(dist_prob),
    }


def _evaluate_subset(
    preds: dict[str, np.ndarray],
    mask: np.ndarray,
    cfg: ModelCConfig,
) -> dict[str, Any]:
    g_m = compute_growth_metrics(preds["g_true"][mask], preds["g_pred"][mask], list(cfg.growth_stage_classes))
    dr_m = compute_drought_detection_metrics(
        preds["dr_true"][mask], preds["dr_prob"][mask], threshold=cfg.drought_prob_threshold
    )
    dr_pos_mask = mask & (preds["dr_true"] == 1)
    dr_elig_mask = mask & preds["sev_valid"]
    sev_elig = compute_drought_severity_metrics(
        preds["sev_true"][dr_elig_mask],
        preds["sev_pred"][dr_elig_mask],
        preds["sev_ord_true"][dr_elig_mask],
        preds["sev_ord_probs"][dr_elig_mask],
    )
    sev_all_dr = compute_drought_severity_metrics(
        preds["sev_true"][dr_pos_mask],
        preds["sev_pred"][dr_pos_mask],
        preds["sev_ord_true"][dr_pos_mask],
        preds["sev_ord_probs"][dr_pos_mask],
    )
    dist_m = compute_disturbance_metrics(
        preds["dist_true"][mask],
        preds["dist_prob"][mask],
        list(cfg.disturbance_targets),
        threshold=cfg.disturbance_threshold,
    )
    return {
        "num_samples": int(mask.sum()),
        "growth_stage": g_m,
        "drought_detection": dr_m,
        "drought_severity_eligible_dr_pos_extent": sev_elig,
        "drought_severity_all_dr": sev_all_dr,
        "disturbance_multilabel": dist_m,
    }


def _plot_confusion_matrix(
    cm: np.ndarray,
    labels: list[str],
    title: str,
    out_path: Path,
) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 6))
    cm_norm = cm / np.maximum(cm.sum(axis=1, keepdims=True), 1)
    sns.heatmap(
        cm_norm,
        annot=cm,
        fmt="d",
        cmap="Blues",
        xticklabels=labels,
        yticklabels=labels,
        cbar_kws={"label": "Row-Normalized Recall"},
        ax=ax,
    )
    ax.set_xlabel("Predicted Label")
    ax.set_ylabel("True Label")
    ax.set_title(title)
    plt.tight_layout()
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def _plot_pr_curves(
    dr_metrics: dict[str, Any],
    dist_metrics: dict[str, Any],
    out_path: Path,
) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.8))
    fig.suptitle("AgriClaim AI Model C – Locked Test Precision-Recall Curves", fontsize=13, fontweight="bold")

    ax0 = axes[0]
    r_dr, p_dr = dr_metrics["_pr_curve"]
    ax0.plot(r_dr, p_dr, lw=2.2, color="#c53030", label=f"Manual DR (PR-AUC={dr_metrics['pr_auc']:.4f})")
    baseline_dr = dr_metrics["positive_support"] / max(dr_metrics["num_samples"], 1)
    ax0.axhline(baseline_dr, ls="--", color="gray", alpha=0.8, label=f"No-Skill ({baseline_dr:.3f})")
    ax0.set_xlabel("Recall")
    ax0.set_ylabel("Precision")
    ax0.set_title("Task 2: Binary Drought Detection (damage == 'DR')")
    ax0.legend(loc="lower left")
    ax0.set_xlim(0, 1.0)
    ax0.set_ylim(0, 1.02)

    ax1 = axes[1]
    colors = ["#2f855a", "#d69e2e", "#c53030", "#805ad5"]
    for idx, (col, (rc, pc)) in enumerate(dist_metrics["_pr_curves"].items()):
        ap = dist_metrics["per_label"][col]["pr_auc"]
        ax1.plot(rc, pc, lw=2.0, color=colors[idx % len(colors)], label=f"{DISTURBANCE_LABELS.get(col, col)} (AP={ap:.3f})")
    ax1.set_xlabel("Recall")
    ax1.set_ylabel("Precision")
    ax1.set_title(f"Task 3: 4-Target Disturbance PR Curves (Macro PR-AUC={dist_metrics['macro_pr_auc']:.4f})")
    ax1.legend(loc="lower left", fontsize=8.5)
    ax1.set_xlim(0, 1.0)
    ax1.set_ylim(0, 1.02)

    plt.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def _plot_drought_extent(
    ext_true: np.ndarray,
    ext_pred: np.ndarray,
    sev_metrics: dict[str, Any],
    out_path: Path,
) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.5))
    fig.suptitle(
        f"AgriClaim AI Model C – Drought Severity on Eligible Test DR Plots (n={len(ext_true):,})",
        fontsize=13,
        fontweight="bold",
    )

    deciles = sorted(np.unique(ext_true).tolist())
    data_by_decile = [ext_pred[ext_true == d] for d in deciles]
    axes[0].boxplot(
        data_by_decile,
        positions=deciles,
        widths=5.5,
        patch_artist=True,
        boxprops={"facecolor": "#e53e3e", "alpha": 0.65},
        medianprops={"color": "#1a202c", "linewidth": 1.5},
        showfliers=False,
    )
    axes[0].plot([0, 100], [0, 100], "k--", lw=1.4, label="Ideal y = x")
    axes[0].set_xticks(deciles)
    axes[0].set_xticklabels([str(int(d)) for d in deciles])
    axes[0].set_xlabel("True Manual Drought Extent (%)")
    axes[0].set_ylabel("Predicted Drought Extent (%)")
    axes[0].set_title(f"Predicted vs. True DR Decile (MAE={sev_metrics['mae']:.2f}%, Within±10%={sev_metrics['within_10_pct_acc']:.3f})")
    axes[0].legend()

    thresholds = sorted(sev_metrics.get("per_threshold_acc", {}).keys(), key=lambda x: int(x.strip(">=%")))
    vals = [sev_metrics["per_threshold_acc"][t] for t in thresholds]
    bars = axes[1].bar(thresholds, vals, color="#2b6cb0", alpha=0.88)
    for b, v in zip(bars, vals):
        axes[1].text(b.get_x() + b.get_width() / 2, v + 0.015, f"{v:.2f}", ha="center", fontsize=8)
    axes[1].set_ylim(0, 1.08)
    axes[1].set_xlabel("Ordinal Extent Threshold")
    axes[1].set_ylabel("Binary Threshold Accuracy")
    axes[1].set_title(f"Ordinal Threshold Accuracy on Test DR (Mean={sev_metrics.get('mean_ordinal_threshold_acc', 0.0):.4f})")

    plt.tight_layout(rect=[0, 0, 1, 0.93])
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def _strip_private(d: dict[str, Any]) -> dict[str, Any]:
    cleaned = {}
    for k, v in d.items():
        if str(k).startswith("_"):
            continue
        if isinstance(v, dict):
            cleaned[k] = _strip_private(v)
        else:
            cleaned[k] = v
    return cleaned


def run_evaluation(cfg: ModelCConfig, checkpoint_path: Path | None = None, require_cuda: bool = False) -> dict[str, Any]:
    cfg.eval_dir.mkdir(parents=True, exist_ok=True)
    logger = setup_logger("model_c_eval", cfg.eval_dir / "evaluation.log")
    device = get_device(require_cuda=require_cuda)

    ckpt_path = checkpoint_path or (cfg.checkpoints_dir / "best_model.pt")
    if not ckpt_path.exists():
        raise FileNotFoundError(f"Checkpoint not found: {ckpt_path}")

    ckpt = load_checkpoint(ckpt_path, map_location=device)
    cfg.growth_stage_classes = tuple(ckpt.get("growth_stage_classes", cfg.growth_stage_classes))
    cfg.disturbance_targets = tuple(ckpt.get("disturbance_targets", cfg.disturbance_targets))
    cfg.drought_extent_thresholds = tuple(ckpt.get("drought_extent_thresholds", cfg.drought_extent_thresholds))
    cfg.image_size = int(ckpt.get("image_size", cfg.image_size))

    model = CropConditionModel(
        num_growth_classes=len(cfg.growth_stage_classes),
        num_disturbance_targets=len(cfg.disturbance_targets),
        num_drought_thresholds=len(cfg.drought_extent_thresholds),
        pretrained=False,
        dropout=cfg.dropout,
    ).to(device)
    model.load_state_dict(ckpt["model_state_dict"])

    test_df = load_crop_condition_split(cfg, "test")
    logger.info("Evaluating Model C checkpoint %s on locked test set (n=%d)...", ckpt_path.name, len(test_df))
    preds = run_inference_on_split(model, test_df, cfg, device)

    all_mask = np.ones(len(test_df), dtype=bool)
    maize_mask = (test_df["crop_name"].astype(str) == "maize").to_numpy(dtype=bool)
    non_maize_mask = ~maize_mask

    res_all = _evaluate_subset(preds, all_mask, cfg)
    res_maize = _evaluate_subset(preds, maize_mask, cfg)
    res_non_maize = _evaluate_subset(preds, non_maize_mask, cfg)

    # Plots on full locked test set
    cm_growth = np.array(res_all["growth_stage"]["confusion_matrix"])
    cm_growth_df = pd.DataFrame(cm_growth, index=list(cfg.growth_stage_classes), columns=list(cfg.growth_stage_classes))
    cm_growth_df.to_csv(cfg.eval_dir / "confusion_matrix_growth_stage.csv")
    _plot_confusion_matrix(
        cm_growth,
        [f"{c}\n({GROWTH_STAGE_LABELS[c]})" for c in cfg.growth_stage_classes],
        f"Model C Locked Test Growth-Stage Confusion Matrix (n={len(test_df):,})",
        cfg.eval_dir / "confusion_matrix_growth_stage.png",
    )

    cm_drought = np.array(res_all["drought_detection"]["confusion_matrix"])
    _plot_confusion_matrix(
        cm_drought,
        ["Non-Drought", "Manual Drought (DR)"],
        f"Model C Locked Test Binary Drought Confusion Matrix (n={len(test_df):,})",
        cfg.eval_dir / "confusion_matrix_drought.png",
    )

    _plot_pr_curves(
        res_all["drought_detection"],
        res_all["disturbance_multilabel"],
        cfg.eval_dir / "drought_and_disturbance_pr_curves.png",
    )

    elig_mask = preds["sev_valid"]
    _plot_drought_extent(
        preds["sev_true"][elig_mask],
        preds["sev_pred"][elig_mask],
        res_all["drought_severity_eligible_dr_pos_extent"],
        cfg.eval_dir / "drought_extent_analysis.png",
    )

    # Save flat per-class/per-target CSV table
    per_class_rows = []
    for code, st in res_all["growth_stage"]["per_class"].items():
        per_class_rows.append({"task": "growth_stage", "class": code, "label": GROWTH_STAGE_LABELS[code], **st})
    for col, st in res_all["disturbance_multilabel"]["per_label"].items():
        per_class_rows.append({"task": "disturbance_multilabel", "class": col, "label": DISTURBANCE_LABELS[col], **st})
    per_class_rows.append(
        {
            "task": "drought_detection_binary",
            "class": "DR",
            "label": "Manual Drought (DR)",
            "precision": res_all["drought_detection"]["precision"],
            "recall": res_all["drought_detection"]["recall"],
            "f1_score": res_all["drought_detection"]["f1"],
            "pr_auc": res_all["drought_detection"]["pr_auc"],
            "roc_auc": res_all["drought_detection"]["roc_auc"],
            "support": res_all["drought_detection"]["positive_support"],
        }
    )
    pd.DataFrame(per_class_rows).to_csv(cfg.eval_dir / "per_class_metrics.csv", index=False)

    non_maize_counts = {str(k): int(v) for k, v in test_df.loc[non_maize_mask, "crop_name"].value_counts().items()}
    report = {
        "checkpoint": str(ckpt_path),
        "best_epoch": int(ckpt.get("epoch", -1)),
        "label_provenance": ckpt.get("label_provenance", "manual_ground_truth_only"),
        "test_samples": int(len(test_df)),
        "maize_samples": int(maize_mask.sum()),
        "non_maize_samples": int(non_maize_mask.sum()),
        "non_maize_crop_breakdown": non_maize_counts,
        "overall": _strip_private(res_all),
        "maize_only": _strip_private(res_maize),
        "non_maize_only": _strip_private(res_non_maize),
    }
    save_json(report, cfg.eval_dir / "evaluation_report.json")
    _write_markdown_report(report, cfg)
    logger.info("Saved evaluation report to %s and %s", cfg.eval_dir / "evaluation_report.json", cfg.reports_dir / "model_c_evaluation_report.md")
    return report


def _write_markdown_report(report: dict[str, Any], cfg: ModelCConfig) -> None:
    ov = report["overall"]
    mz = report["maize_only"]
    nmz = report["non_maize_only"]
    gs = ov["growth_stage"]
    dr = ov["drought_detection"]
    sev = ov["drought_severity_eligible_dr_pos_extent"]
    dist = ov["disturbance_multilabel"]

    lines = [
        "# AgriClaim AI – Model C (Crop Condition Assessment) Evaluation Report",
        "",
        f"**Evaluated Checkpoint:** `{report['checkpoint']}` (Epoch `{report['best_epoch']}`, `{report['label_provenance']}`)  ",
        f"**Locked Test Set:** `{report['test_samples']:,}` total (`maize={report['maize_samples']:,}`, `non-maize={report['non_maize_samples']:,}`: `{report['non_maize_crop_breakdown']}`)",
        "",
        "## 1. Task 1: Growth-Stage Classification (`S`, `V`, `F`, `M`)",
        f"- **Accuracy:** `{gs['accuracy']:.4f}` | **Balanced Accuracy:** `{gs['balanced_accuracy']:.4f}` | **Macro F1:** `{gs['macro_f1']:.4f}` | **Adjacent-Stage Acc:** `{gs['adjacent_stage_accuracy']:.4f}`",
        "",
        "| Stage | Label | Support | Precision | Recall | F1 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for c, st in gs["per_class"].items():
        lines.append(f"| `{c}` | {GROWTH_STAGE_LABELS[c]} | {st['support']:,} | {st['precision']:.4f} | {st['recall']:.4f} | {st['f1_score']:.4f} |")

    lines.extend(
        [
            "",
            "## 2. Task 2: Drought Assessment (Detection + Conditional Severity)",
            f"- **Binary Drought Detection (`damage == 'DR'`, `pos={dr['positive_support']:,}` / `{dr['num_samples']:,}`):** Acc=`{dr['accuracy']:.4f}`, Bal Acc=`{dr['balanced_accuracy']:.4f}`, Precision=`{dr['precision']:.4f}`, Recall=`{dr['recall']:.4f}`, **F1=`{dr['f1']:.4f}`**, **ROC-AUC=`{dr['roc_auc']:.4f}`**, **PR-AUC=`{dr['pr_auc']:.4f}`**",
            f"- **Conditional Drought Severity (`damage == 'DR' & extent > 0`, `n={sev['num_samples']:,}`):** MAE=**`{sev['mae']:.3f}%`**, RMSE=`{sev['rmse']:.3f}%`, Exact Decile Acc=`{sev['exact_decile_acc']:.4f}`, Within ±10%=**`{sev['within_10_pct_acc']:.4f}`**, Within ±20%=**`{sev['within_20_pct_acc']:.4f}`**, Mean Ordinal Threshold Acc=`{sev.get('mean_ordinal_threshold_acc', 0.0):.4f}`",
            "",
            "## 3. Task 3: Crop Disturbance Multi-Label Classification",
            f"- **Macro Precision:** `{dist['macro_precision']:.4f}` | **Macro Recall:** `{dist['macro_recall']:.4f}` | **Macro F1:** `{dist['macro_f1']:.4f}` | **Macro PR-AUC:** `{dist['macro_pr_auc']:.4f}`",
            f"- **Hamming Accuracy:** `{dist['hamming_accuracy']:.4f}` | **Exact 4-Bit Subset Match:** `{dist['exact_subset_match_accuracy']:.4f}` | **Other Non-Disturbance `[0,0,0,0]` (`PS/DS/WN/FD`, `n={dist['other_damage_all_zero_support']}`) Exact-Zero Acc:** `{dist['other_damage_all_zero_exact_acc']:.4f}`",
            "",
            "| Target Column | Label | Pos Support | Precision | Recall | F1 | PR-AUC | ROC-AUC |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for col, st in dist["per_label"].items():
        lines.append(
            f"| `{col}` | {DISTURBANCE_LABELS[col]} | {st['support']:,} | {st['precision']:.4f} | {st['recall']:.4f} | {st['f1_score']:.4f} | {st['pr_auc']:.4f} | {st['roc_auc']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## 4. Maize vs. Non-Maize Domain Breakdown",
            "",
            "| Domain Subset | Samples | Growth Acc | Growth Macro-F1 | Drought F1 | Drought PR-AUC | Eligible DR Sev MAE | Disturbance Macro-F1 | Disturbance Macro PR-AUC |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
            f"| **Maize Only** | {mz['num_samples']:,} | {mz['growth_stage']['accuracy']:.4f} | {mz['growth_stage']['macro_f1']:.4f} | {mz['drought_detection']['f1']:.4f} | {mz['drought_detection']['pr_auc']:.4f} | {mz['drought_severity_eligible_dr_pos_extent']['mae']:.2f}% | {mz['disturbance_multilabel']['macro_f1']:.4f} | {mz['disturbance_multilabel']['macro_pr_auc']:.4f} |",
            f"| **Non-Maize (`sorghum`, `green gram`, `soybean`)** | {nmz['num_samples']:,} | {nmz['growth_stage']['accuracy']:.4f} | {nmz['growth_stage']['macro_f1']:.4f} | {nmz['drought_detection']['f1']:.4f} | {nmz['drought_detection']['pr_auc']:.4f} | {nmz['drought_severity_eligible_dr_pos_extent']['mae']:.2f}% | {nmz['disturbance_multilabel']['macro_f1']:.4f} | {nmz['disturbance_multilabel']['macro_pr_auc']:.4f} |",
            "",
            "## 5. Visual Artifacts",
            f"- Growth Stage Confusion Matrix: [confusion_matrix_growth_stage.png](file:///{(cfg.eval_dir / 'confusion_matrix_growth_stage.png').as_posix()})",
            f"- Drought Confusion Matrix: [confusion_matrix_drought.png](file:///{(cfg.eval_dir / 'confusion_matrix_drought.png').as_posix()})",
            f"- Drought & Disturbance PR Curves: [drought_and_disturbance_pr_curves.png](file:///{(cfg.eval_dir / 'drought_and_disturbance_pr_curves.png').as_posix()})",
            f"- Drought Severity Extent Analysis: [drought_extent_analysis.png](file:///{(cfg.eval_dir / 'drought_extent_analysis.png').as_posix()})",
        ]
    )
    (cfg.reports_dir / "model_c_evaluation_report.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate AgriClaim AI Model C on locked test set.")
    parser.add_argument("--agriclaim-root", type=str, default=None)
    parser.add_argument("--checkpoint", type=str, default=None)
    parser.add_argument("--require-cuda", action="store_true")
    args = parser.parse_args()

    cfg = get_model_c_config(args.agriclaim_root)
    ckpt = Path(args.checkpoint) if args.checkpoint else None
    run_evaluation(cfg, checkpoint_path=ckpt, require_cuda=args.require_cuda)


if __name__ == "__main__":
    main()
