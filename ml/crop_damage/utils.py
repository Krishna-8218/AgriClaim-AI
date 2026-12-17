"""Utility helpers for AgriClaim AI Model B: seeding, checkpoints, and metrics."""

from __future__ import annotations

import json
import logging
import random
from pathlib import Path
from typing import Any

import numpy as np
import torch
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)


def setup_logger(name: str, log_file: Path | None = None) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    return logger


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def get_device() -> torch.device:
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def save_json(data: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def save_checkpoint(state: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(state, path)


def load_checkpoint(path: Path, map_location: torch.device | str = "cpu") -> dict[str, Any]:
    return torch.load(path, map_location=map_location, weights_only=False)


def compute_damage_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    class_names: list[str],
) -> dict[str, Any]:
    """Compute multi-class and binary healthy-vs-damaged classification metrics."""
    labels = list(range(len(class_names)))
    acc = float(accuracy_score(y_true, y_pred))
    bal_acc = float(balanced_accuracy_score(y_true, y_pred))
    prec_m, rec_m, f1_m, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average="macro", zero_division=0
    )
    rep = classification_report(
        y_true, y_pred, labels=labels, target_names=class_names, output_dict=True, zero_division=0
    )
    cm = confusion_matrix(y_true, y_pred, labels=labels)

    # Binary healthy (G = idx 0) vs any active damage (idx > 0)
    g_idx = class_names.index("G") if "G" in class_names else 0
    true_dmg_bin = (y_true != g_idx).astype(int)
    pred_dmg_bin = (y_pred != g_idx).astype(int)
    b_prec, b_rec, b_f1, _ = precision_recall_fscore_support(
        true_dmg_bin, pred_dmg_bin, average="binary", zero_division=0
    )

    return {
        "num_samples": int(len(y_true)),
        "accuracy": round(acc, 4),
        "balanced_accuracy": round(bal_acc, 4),
        "macro_precision": round(float(prec_m), 4),
        "macro_recall": round(float(rec_m), 4),
        "macro_f1": round(float(f1_m), 4),
        "binary_any_damage": {
            "accuracy": round(float((true_dmg_bin == pred_dmg_bin).mean()), 4),
            "precision": round(float(b_prec), 4),
            "recall": round(float(b_rec), 4),
            "f1": round(float(b_f1), 4),
        },
        "per_class": {
            cname: {
                "precision": round(float(rep[cname]["precision"]), 4),
                "recall": round(float(rep[cname]["recall"]), 4),
                "f1_score": round(float(rep[cname]["f1-score"]), 4),
                "support": int(rep[cname]["support"]),
            }
            for cname in class_names
        },
        "confusion_matrix": cm.tolist(),
        "confusion_labels": class_names,
    }


def compute_extent_metrics(
    true_extent: np.ndarray,
    pred_extent: np.ndarray,
    true_ordinal: np.ndarray | None = None,
    pred_ordinal_probs: np.ndarray | None = None,
) -> dict[str, Any]:
    """Compute MAE, RMSE, decile tolerances, and ordinal threshold accuracies."""
    if len(true_extent) == 0:
        return {"num_samples": 0}

    err = pred_extent - true_extent
    abs_err = np.abs(err)
    mae = float(abs_err.mean())
    rmse = float(np.sqrt((err ** 2).mean()))
    pred_rounded = np.clip(np.round(pred_extent / 10.0) * 10.0, 0.0, 100.0)
    exact_decile = float((pred_rounded == true_extent).mean())
    within_10 = float((abs_err <= 10.0).mean())
    within_20 = float((abs_err <= 20.0).mean())

    out: dict[str, Any] = {
        "num_samples": int(len(true_extent)),
        "mae": round(mae, 3),
        "rmse": round(rmse, 3),
        "exact_decile_acc": round(exact_decile, 4),
        "within_10_pct_acc": round(within_10, 4),
        "within_20_pct_acc": round(within_20, 4),
        "mean_true": round(float(true_extent.mean()), 2),
        "mean_pred": round(float(pred_extent.mean()), 2),
    }

    if true_ordinal is not None and pred_ordinal_probs is not None:
        ord_pred_bin = (pred_ordinal_probs >= 0.5).astype(np.float32)
        per_thresh_acc = (ord_pred_bin == true_ordinal).mean(axis=0)
        out["mean_ordinal_threshold_acc"] = round(float(per_thresh_acc.mean()), 4)
        out["per_threshold_acc"] = {
            f">={10 * (k + 1)}%": round(float(per_thresh_acc[k]), 4)
            for k in range(true_ordinal.shape[1])
        }
    return out
