"""Locked test-set evaluation and visualization for AgriClaim AI Model B."""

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

from config import ALL_MANUAL_DAMAGE_CODES, ModelBConfig, get_model_b_config
from dataset import CropDamageDataset, get_damage_transforms, load_crop_damage_split
from model import CropDamageAssessmentModel
from utils import (
    compute_damage_metrics,
    compute_extent_metrics,
    get_device,
    load_checkpoint,
    save_json,
    setup_logger,
)

sns.set_theme(style="whitegrid", context="notebook")


@torch.no_grad()
def run_inference_on_split(
    model: CropDamageAssessmentModel,
    df: pd.DataFrame,
    cfg: ModelBConfig,
    device: torch.device,
) -> dict[str, np.ndarray]:
    ds = CropDamageDataset(df, cfg, get_damage_transforms(cfg.image_size, is_train=False))
    loader = DataLoader(ds, batch_size=cfg.batch_size, shuffle=False, num_workers=0)
    model.eval()

    dmg_true, dmg_pred, dmg_probs = [], [], []
    ext_true, ext_pred = [], []
    ord_true, ord_probs = [], []

    for batch in loader:
        imgs = batch["image"].to(device)
        out = model(imgs)
        probs = torch.softmax(out["damage_logits"], dim=1).cpu().numpy()

        dmg_true.extend(batch["damage_label"].tolist())
        dmg_pred.extend(np.argmax(probs, axis=1).tolist())
        dmg_probs.append(probs)
        ext_true.extend((batch["extent_value"].numpy() * 100.0).tolist())
        ext_pred.extend(out["predicted_extent"].cpu().tolist())
        ord_true.append(batch["extent_ordinal"].numpy())
        ord_probs.append(out["extent_threshold_probs"].cpu().numpy())

    return {
        "dmg_true": np.array(dmg_true),
        "dmg_pred": np.array(dmg_pred),
        "dmg_probs": np.vstack(dmg_probs),
        "ext_true": np.array(ext_true),
        "ext_pred": np.array(ext_pred),
        "ord_true": np.vstack(ord_true),
        "ord_probs": np.vstack(ord_probs),
    }


def _plot_confusion_matrix(cm: np.ndarray, labels: list[str], out_path: Path, n_samples: int) -> None:
    fig, ax = plt.subplots(figsize=(8.5, 7))
    cm_norm = cm / np.maximum(cm.sum(axis=1, keepdims=True), 1)
    sns.heatmap(
        cm_norm,
        xticklabels=labels,
        yticklabels=labels,
        cmap="Blues",
        annot=cm,
        fmt="d",
        cbar_kws={"label": "Row-Normalized Recall"},
        ax=ax,
    )
    ax.set_title(f"Model B Locked Test Confusion Matrix (6 Classes, n={n_samples:,})", fontweight="bold")
    ax.set_xlabel("Predicted Damage Class")
    ax.set_ylabel("True Damage Class")
    plt.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def _plot_extent_analysis(
    preds: dict[str, np.ndarray],
    class_names: list[str],
    out_path: Path,
) -> None:
    y_et = np.round(preds["ext_true"]).astype(int)
    y_ep = preds["ext_pred"]
    y_dt = preds["dmg_true"]
    g_idx = class_names.index("G")
    dmg_mask = y_dt != g_idx

    fig, axes = plt.subplots(2, 2, figsize=(14, 10))

    # 1. Predicted extent boxplot across true deciles (Overall)
    df_all = pd.DataFrame({"True Extent (%)": y_et, "Predicted Extent (%)": y_ep})
    order = sorted(df_all["True Extent (%)"].unique().tolist())
    sns.boxplot(data=df_all, x="True Extent (%)", y="Predicted Extent (%)", order=order, ax=axes[0, 0], showfliers=False, color="#3498db")
    axes[0, 0].plot(range(len(order)), order, "r--", linewidth=1.5, label="Ideal y = x")
    axes[0, 0].set_title("Overall Test: Predicted vs. True Extent Deciles", fontweight="bold")
    axes[0, 0].legend()

    # 2. Damaged-only residual distribution & scatter mean
    df_dmg = pd.DataFrame({"True": y_et[dmg_mask], "Pred": y_ep[dmg_mask]})
    grp = df_dmg.groupby("True")["Pred"].agg(["mean", "std", "count"]).reset_index()
    axes[0, 1].errorbar(grp["True"], grp["mean"], yerr=grp["std"], fmt="o-", color="#e67e22", capsize=4, label="Mean ± 1 SD")
    axes[0, 1].plot([0, 100], [0, 100], "k--", linewidth=1.2, label="Ideal y = x")
    axes[0, 1].fill_between([0, 100], [-10, 90], [10, 110], color="gray", alpha=0.15, label="±10% Decile Band")
    axes[0, 1].set_xlim(-5, 105)
    axes[0, 1].set_ylim(-5, 105)
    axes[0, 1].set_title("Damaged-Only (damage != G): Mean Predicted vs. True Extent", fontweight="bold")
    axes[0, 1].set_xlabel("True Extent (%)")
    axes[0, 1].set_ylabel("Predicted Extent (%)")
    axes[0, 1].legend()

    # 3. Per-class MAE
    cls_maes = []
    for idx, cname in enumerate(class_names):
        m = y_dt == idx
        if m.any():
            cls_maes.append({"Class": cname, "MAE": float(np.abs(y_ep[m] - y_et[m]).mean())})
    mae_df = pd.DataFrame(cls_maes)
    sns.barplot(data=mae_df, x="Class", y="MAE", ax=axes[1, 0], palette="viridis", hue="Class", legend=False)
    axes[1, 0].set_title("Test Extent MAE by True Damage Class", fontweight="bold")
    axes[1, 0].set_ylabel("MAE (Percentage Points)")
    for i, v in enumerate(mae_df["MAE"]):
        axes[1, 0].text(i, v + 0.3, f"{v:.2f}", ha="center", fontsize=9)

    # 4. Ordinal threshold accuracy & empirical calibration
    thresh_vals = [10 * (k + 1) for k in range(preds["ord_true"].shape[1])]
    emp_pos = preds["ord_true"].mean(axis=0)
    pred_pos = preds["ord_probs"].mean(axis=0)
    axes[1, 1].plot(thresh_vals, emp_pos, "o-", label="Empirical P(extent >= k)", color="#27ae60")
    axes[1, 1].plot(thresh_vals, pred_pos, "s--", label="Mean Predicted P(extent >= k)", color="#8e44ad")
    axes[1, 1].set_title("Ordinal Cumulative Threshold Calibration (Test)", fontweight="bold")
    axes[1, 1].set_xlabel("Extent Threshold (%)")
    axes[1, 1].set_ylabel("Probability")
    axes[1, 1].set_xticks(thresh_vals)
    axes[1, 1].legend()

    plt.suptitle("AgriClaim AI Model B – Locked Test Extent Prediction Analysis", fontsize=14, fontweight="bold")
    plt.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def run_evaluation(cfg: ModelBConfig, checkpoint_path: Path | None = None) -> dict[str, Any]:
    logger = setup_logger("model_b_eval", cfg.eval_dir / "evaluation.log")
    device = get_device()
    ckpt_path = checkpoint_path or (cfg.checkpoints_dir / "best_model.pt")
    if not ckpt_path.exists():
        raise FileNotFoundError(f"Model B checkpoint not found: {ckpt_path}")

    ckpt = load_checkpoint(ckpt_path, map_location=device)
    cfg.image_size = int(ckpt.get("image_size", cfg.image_size))
    cfg.extent_mode = str(ckpt.get("extent_mode", cfg.extent_mode))
    cfg.mask_inconsistent_extent = False  # Never mask test labels during evaluation

    model = CropDamageAssessmentModel(
        num_damage_classes=len(cfg.primary_classes),
        num_extent_thresholds=len(cfg.extent_thresholds),
        extent_mode=cfg.extent_mode,
        pretrained=False,
        dropout=cfg.dropout,
    ).to(device)
    model.load_state_dict(ckpt["model_state_dict"])

    test_df = load_crop_damage_split(cfg, "test")
    logger.info("Evaluating %s on locked test set (n=%d)...", ckpt_path.name, len(test_df))

    preds = run_inference_on_split(model, test_df, cfg, device)
    class_names = list(cfg.primary_classes)
    g_idx = class_names.index("G")

    dmg_metrics = compute_damage_metrics(preds["dmg_true"], preds["dmg_pred"], class_names)
    ext_overall = compute_extent_metrics(preds["ext_true"], preds["ext_pred"], preds["ord_true"], preds["ord_probs"])

    damaged_mask = preds["dmg_true"] != g_idx
    ext_damaged = compute_extent_metrics(
        preds["ext_true"][damaged_mask],
        preds["ext_pred"][damaged_mask],
        preds["ord_true"][damaged_mask],
        preds["ord_probs"][damaged_mask],
    )

    cons_mask = ~test_df["is_inconsistent_pair"].to_numpy(dtype=bool)
    ext_consistent = compute_extent_metrics(
        preds["ext_true"][cons_mask],
        preds["ext_pred"][cons_mask],
        preds["ord_true"][cons_mask],
        preds["ord_probs"][cons_mask],
    )

    # Per-class extent metrics
    per_class_extent: dict[str, Any] = {}
    per_class_rows = []
    for idx, cname in enumerate(class_names):
        m = preds["dmg_true"] == idx
        em = compute_extent_metrics(preds["ext_true"][m], preds["ext_pred"][m], preds["ord_true"][m], preds["ord_probs"][m])
        per_class_extent[cname] = em
        dc = dmg_metrics["per_class"][cname]
        per_class_rows.append(
            {
                "class_code": cname,
                "meaning": ALL_MANUAL_DAMAGE_CODES[cname]["name"],
                "support": dc["support"],
                "precision": dc["precision"],
                "recall": dc["recall"],
                "f1_score": dc["f1_score"],
                "extent_mae": em["mae"],
                "extent_rmse": em["rmse"],
                "extent_within_10_pct_acc": em["within_10_pct_acc"],
            }
        )
    pd.DataFrame(per_class_rows).to_csv(cfg.eval_dir / "per_class_metrics.csv", index=False)

    # Save confusion matrix & plots
    cm_arr = np.array(dmg_metrics["confusion_matrix"])
    pd.DataFrame(cm_arr, index=class_names, columns=class_names).to_csv(cfg.eval_dir / "confusion_matrix_damage.csv")
    _plot_confusion_matrix(cm_arr, class_names, cfg.eval_dir / "confusion_matrix_damage.png", len(test_df))
    _plot_extent_analysis(preds, class_names, cfg.eval_dir / "extent_predictions_analysis.png")

    # Per-crop damage accuracy breakdown (maize vs non-maize transparency)
    per_crop_breakdown: dict[str, Any] = {}
    for crop_val, grp_idx in test_df.groupby("crop_name").groups.items():
        idx_arr = np.array(list(grp_idx), dtype=int)
        per_crop_breakdown[str(crop_val)] = {
            "count": int(len(idx_arr)),
            "damage_acc": round(float((preds["dmg_true"][idx_arr] == preds["dmg_pred"][idx_arr]).mean()), 4),
            "extent_mae": round(float(np.abs(preds["ext_true"][idx_arr] - preds["ext_pred"][idx_arr]).mean()), 3),
        }

    report = {
        "checkpoint": str(ckpt_path),
        "selected_arm": ckpt.get("arm_name", "unknown"),
        "mask_inconsistent_extent_during_training": bool(ckpt.get("mask_inconsistent_extent", False)),
        "test_samples": int(len(test_df)),
        "damage_classification": {k: v for k, v in dmg_metrics.items() if k not in ("confusion_matrix", "confusion_labels")},
        "extent_overall": ext_overall,
        "extent_damaged_only": ext_damaged,
        "extent_consistent_only": ext_consistent,
        "extent_per_class": per_class_extent,
        "per_crop_test_breakdown": per_crop_breakdown,
    }
    save_json(report, cfg.eval_dir / "evaluation_report.json")
    _write_markdown_eval_report(report, per_class_rows, cfg)
    logger.info("Saved evaluation report to %s and %s", cfg.eval_dir / "evaluation_report.json", cfg.reports_dir / "model_b_evaluation_report.md")
    return report


def _write_markdown_eval_report(
    report: dict[str, Any],
    per_class_rows: list[dict[str, Any]],
    cfg: ModelBConfig,
) -> None:
    dc = report["damage_classification"]
    eo = report["extent_overall"]
    ed = report["extent_damaged_only"]
    ec = report["extent_consistent_only"]

    lines = [
        "# AgriClaim AI – Model B (Crop Damage Assessment) Evaluation Report",
        "",
        f"**Evaluated Checkpoint:** `{report['checkpoint']}`  ",
        f"**Selected Training Arm:** `{report['selected_arm']}` (`mask_inconsistent_extent={report['mask_inconsistent_extent_during_training']}`)  ",
        f"**Locked Test Split Size:** `{report['test_samples']:,}` (6-class primary taxonomy; farmer-grouped, `0` leakage)",
        "",
        "## 1. Damage Classification Results (Locked Test Set)",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| 6-Class Accuracy | {dc['accuracy']:.4f} |",
        f"| Balanced Accuracy | {dc['balanced_accuracy']:.4f} |",
        f"| Macro Precision | {dc['macro_precision']:.4f} |",
        f"| Macro Recall | {dc['macro_recall']:.4f} |",
        f"| Macro F1-Score | {dc['macro_f1']:.4f} |",
        f"| Binary Healthy (`G`) vs. Any Damage F1 | {dc['binary_any_damage']['f1']:.4f} (Acc={dc['binary_any_damage']['accuracy']:.4f}) |",
        "",
        "### Per-Class Damage & Extent Performance",
        "",
        "| Code | Meaning | Support | Precision | Recall | F1 | Extent MAE | Extent RMSE | Within ±10% |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in per_class_rows:
        lines.append(
            f"| `{r['class_code']}` | {r['meaning']} | {r['support']:,} | {r['precision']:.4f} | "
            f"{r['recall']:.4f} | {r['f1_score']:.4f} | {r['extent_mae']:.2f} | {r['extent_rmse']:.2f} | {r['extent_within_10_pct_acc']:.4f} |"
        )
    lines.extend(
        [
            "",
            "## 2. Extent Estimation Results (10% Decile Ordinal Head)",
            "",
            "| Evaluation Subset | Samples | MAE (% pts) | RMSE (% pts) | Exact Decile Acc | Within ±10% Acc | Within ±20% Acc | Mean Ordinal Thresh Acc |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
            f"| **Overall Test** | {eo['num_samples']:,} | {eo['mae']:.3f} | {eo['rmse']:.3f} | {eo['exact_decile_acc']:.4f} | {eo['within_10_pct_acc']:.4f} | {eo['within_20_pct_acc']:.4f} | {eo.get('mean_ordinal_threshold_acc', 0.0):.4f} |",
            f"| **Damaged-Only (`damage != 'G'`)** | {ed['num_samples']:,} | {ed['mae']:.3f} | {ed['rmse']:.3f} | {ed['exact_decile_acc']:.4f} | {ed['within_10_pct_acc']:.4f} | {ed['within_20_pct_acc']:.4f} | {ed.get('mean_ordinal_threshold_acc', 0.0):.4f} |",
            f"| **Consistent Pairs Only** | {ec['num_samples']:,} | {ec['mae']:.3f} | {ec['rmse']:.3f} | {ec['exact_decile_acc']:.4f} | {ec['within_10_pct_acc']:.4f} | {ec['within_20_pct_acc']:.4f} | {ec.get('mean_ordinal_threshold_acc', 0.0):.4f} |",
            "",
            "## 3. Per-Crop Test Breakdown",
            "",
            "| Crop | Test Samples | Damage Acc | Extent MAE |",
            "|---|---:|---:|---:|",
        ]
    )
    for crop_val, st in sorted(report["per_crop_test_breakdown"].items()):
        lines.append(f"| `{crop_val}` | {st['count']:,} | {st['damage_acc']:.4f} | {st['extent_mae']:.3f} |")
    lines.extend(
        [
            "",
            "## 4. Visual Artifacts",
            f"- Confusion Matrix: [confusion_matrix_damage.png](file:///{(cfg.eval_dir / 'confusion_matrix_damage.png').as_posix()})",
            f"- Extent Prediction Plots: [extent_predictions_analysis.png](file:///{(cfg.eval_dir / 'extent_predictions_analysis.png').as_posix()})",
            "",
        ]
    )
    (cfg.reports_dir / "model_b_evaluation_report.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate AgriClaim AI Model B on locked test split.")
    parser.add_argument("--agriclaim-root", type=str, default=None)
    parser.add_argument("--checkpoint", type=str, default=None)
    args = parser.parse_args()

    cfg = get_model_b_config(args.agriclaim_root)
    ckpt = Path(args.checkpoint) if args.checkpoint else None
    run_evaluation(cfg, checkpoint_path=ckpt)


if __name__ == "__main__":
    main()
