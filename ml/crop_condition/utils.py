"""Utility helpers for AgriClaim AI Model C: seeding, telemetry, checkpoints, and metrics."""

from __future__ import annotations

import json
import logging
import random
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import torch
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
    hamming_loss,
    precision_recall_curve,
    precision_recall_fscore_support,
    roc_auc_score,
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


def get_device(require_cuda: bool = False) -> torch.device:
    if require_cuda and not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable while CUDA execution is required; refusing CPU fallback.")
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def query_gpu_telemetry(device: torch.device) -> dict[str, Any]:
    """Query PyTorch CUDA VRAM and nvidia-smi GPU temperature/power telemetry."""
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


def save_json(data: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def save_checkpoint(state: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(state, path)


def load_checkpoint(path: Path, map_location: torch.device | str = "cpu") -> dict[str, Any]:
    return torch.load(path, map_location=map_location, weights_only=False)


def compute_growth_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    class_names: list[str],
) -> dict[str, Any]:
    """Task 1 metrics: 4-class accuracy, macro F1, balanced accuracy, adjacent-stage accuracy."""
    labels = list(range(len(class_names)))
    acc = float(accuracy_score(y_true, y_pred))
    bal_acc = float(balanced_accuracy_score(y_true, y_pred))
    prec_m, rec_m, f1_m, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average="macro", zero_division=0
    )
    adj_acc = float(np.mean(np.abs(y_true - y_pred) <= 1)) if len(y_true) > 0 else 0.0
    rep = classification_report(
        y_true, y_pred, labels=labels, target_names=class_names, output_dict=True, zero_division=0
    )
    cm = confusion_matrix(y_true, y_pred, labels=labels)

    per_class = {}
    for c in class_names:
        r = rep.get(c, {})
        per_class[c] = {
            "precision": round(float(r.get("precision", 0.0)), 4),
            "recall": round(float(r.get("recall", 0.0)), 4),
            "f1_score": round(float(r.get("f1-score", 0.0)), 4),
            "support": int(r.get("support", 0)),
        }

    return {
        "num_samples": int(len(y_true)),
        "accuracy": round(acc, 4),
        "balanced_accuracy": round(bal_acc, 4),
        "macro_precision": round(float(prec_m), 4),
        "macro_recall": round(float(rec_m), 4),
        "macro_f1": round(float(f1_m), 4),
        "adjacent_stage_accuracy": round(adj_acc, 4),
        "per_class": per_class,
        "confusion_matrix": cm.tolist(),
    }


def compute_drought_detection_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float = 0.5,
) -> dict[str, Any]:
    """Task 2a metrics: binary drought classification, ROC-AUC, PR-AUC."""
    y_pred = (y_prob >= threshold).astype(int)
    acc = float(accuracy_score(y_true, y_pred))
    bal_acc = float(balanced_accuracy_score(y_true, y_pred)) if len(np.unique(y_true)) > 1 else acc
    prec, rec, f1, _ = precision_recall_fscore_support(y_true, y_pred, average="binary", zero_division=0)
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])

    roc_auc = float(roc_auc_score(y_true, y_prob)) if len(np.unique(y_true)) > 1 else 0.0
    pr_auc = float(average_precision_score(y_true, y_prob)) if y_true.sum() > 0 else 0.0
    p_curve, r_curve, _ = precision_recall_curve(y_true, y_prob) if y_true.sum() > 0 else (np.array([1.0]), np.array([0.0]), np.array([]))

    return {
        "num_samples": int(len(y_true)),
        "positive_support": int(y_true.sum()),
        "threshold": threshold,
        "accuracy": round(acc, 4),
        "balanced_accuracy": round(bal_acc, 4),
        "precision": round(float(prec), 4),
        "recall": round(float(rec), 4),
        "f1": round(float(f1), 4),
        "roc_auc": round(roc_auc, 4),
        "pr_auc": round(pr_auc, 4),
        "confusion_matrix": cm.tolist(),
        "_pr_curve": (r_curve, p_curve),
    }


def compute_drought_severity_metrics(
    ext_true: np.ndarray,
    ext_pred: np.ndarray,
    ord_true: np.ndarray | None = None,
    ord_probs: np.ndarray | None = None,
) -> dict[str, Any]:
    """Task 2b metrics on eligible manually labeled drought samples (damage == 'DR')."""
    if len(ext_true) == 0:
        return {"num_samples": 0, "mae": 0.0, "rmse": 0.0, "exact_decile_acc": 0.0, "within_10_pct_acc": 0.0, "within_20_pct_acc": 0.0, "mean_ordinal_threshold_acc": 0.0}

    diff = np.abs(ext_pred - ext_true)
    pred_round = np.clip(np.round(ext_pred / 10.0) * 10.0, 0.0, 100.0)
    out: dict[str, Any] = {
        "num_samples": int(len(ext_true)),
        "mae": round(float(np.mean(diff)), 3),
        "rmse": round(float(np.sqrt(np.mean((ext_pred - ext_true) ** 2))), 3),
        "exact_decile_acc": round(float(np.mean(pred_round == ext_true)), 4),
        "within_10_pct_acc": round(float(np.mean(diff <= 10.0)), 4),
        "within_20_pct_acc": round(float(np.mean(diff <= 20.0)), 4),
        "mean_true": round(float(np.mean(ext_true)), 2),
        "mean_pred": round(float(np.mean(ext_pred)), 2),
    }
    if ord_true is not None and ord_probs is not None:
        thresh_acc = ((ord_probs >= 0.5).astype(int) == ord_true.astype(int)).mean(axis=0)
        out["mean_ordinal_threshold_acc"] = round(float(np.mean(thresh_acc)), 4)
        out["per_threshold_acc"] = {f">={(i + 1) * 10}%": round(float(v), 4) for i, v in enumerate(thresh_acc)}
    return out


def compute_disturbance_metrics(
    y_true: np.ndarray,
    y_probs: np.ndarray,
    target_names: list[str],
    threshold: float = 0.5,
) -> dict[str, Any]:
    """Task 3 metrics: per-label PR-AUC/F1/ROC-AUC, macro-F1, Hamming acc, exact-match acc."""
    y_pred = (y_probs >= threshold).astype(int)
    exact_match = float(np.mean(np.all(y_true == y_pred, axis=1))) if len(y_true) > 0 else 0.0
    hamming_acc = float(1.0 - hamming_loss(y_true, y_pred)) if len(y_true) > 0 else 0.0

    # Zero-flag samples ([0,0,0,0], e.g. PS/DS/WN/FD) handled accurately check
    zero_mask = y_true.sum(axis=1) == 0
    zero_exact_acc = float(np.mean(y_pred[zero_mask].sum(axis=1) == 0)) if zero_mask.any() else 0.0
    multi_pred_rate = float(np.mean(y_pred.sum(axis=1) >= 2)) if len(y_pred) > 0 else 0.0

    per_label: dict[str, Any] = {}
    pr_curves: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    precs, recs, f1s, pr_aucs = [], [], [], []
    for i, col in enumerate(target_names):
        yt = y_true[:, i].astype(int)
        yp = y_pred[:, i]
        ys = y_probs[:, i]
        p, r, f1, _ = precision_recall_fscore_support(yt, yp, average="binary", zero_division=0)
        pr_auc = float(average_precision_score(yt, ys)) if yt.sum() > 0 else 0.0
        roc_auc = float(roc_auc_score(yt, ys)) if len(np.unique(yt)) > 1 else 0.0
        precs.append(float(p))
        recs.append(float(r))
        f1s.append(float(f1))
        pr_aucs.append(pr_auc)
        per_label[col] = {
            "support": int(yt.sum()),
            "precision": round(float(p), 4),
            "recall": round(float(r), 4),
            "f1_score": round(float(f1), 4),
            "pr_auc": round(pr_auc, 4),
            "roc_auc": round(roc_auc, 4),
        }
        if yt.sum() > 0:
            pc, rc, _ = precision_recall_curve(yt, ys)
            pr_curves[col] = (rc, pc)

    return {
        "num_samples": int(len(y_true)),
        "threshold": threshold,
        "macro_precision": round(float(np.mean(precs)), 4),
        "macro_recall": round(float(np.mean(recs)), 4),
        "macro_f1": round(float(np.mean(f1s)), 4),
        "macro_pr_auc": round(float(np.mean(pr_aucs)), 4),
        "hamming_accuracy": round(hamming_acc, 4),
        "exact_subset_match_accuracy": round(exact_match, 4),
        "other_damage_all_zero_exact_acc": round(zero_exact_acc, 4),
        "other_damage_all_zero_support": int(zero_mask.sum()),
        "multi_positive_prediction_rate": round(multi_pred_rate, 4),
        "per_label": per_label,
        "_pr_curves": pr_curves,
    }
