"""Reusable inference interface for AgriClaim AI Model C (Crop Condition Assessment)."""

from __future__ import annotations

import argparse
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import torch
from PIL import Image

from config import DISTURBANCE_LABELS, GROWTH_STAGE_LABELS, ModelCConfig, get_model_c_config
from dataset import get_condition_transforms
from model import CropConditionModel
from utils import get_device, load_checkpoint


def _severity_tier(val: float) -> str:
    if val < 5.0:
        return "minimal_0"
    if val <= 25.0:
        return "mild_10_20"
    if val <= 55.0:
        return "moderate_30_50"
    return "severe_60_100"


@lru_cache(maxsize=2)
def _load_bundle(
    agriclaim_root_str: str,
    checkpoint_str: str,
) -> tuple[CropConditionModel, ModelCConfig, torch.device, int]:
    cfg = get_model_c_config(agriclaim_root_str)
    device = get_device()
    ckpt_path = Path(checkpoint_str)
    if not ckpt_path.exists():
        raise FileNotFoundError(f"Model C checkpoint not found: {ckpt_path}")

    ckpt = load_checkpoint(ckpt_path, map_location=device)
    image_size = int(ckpt.get("image_size", cfg.image_size))
    cfg.growth_stage_classes = tuple(ckpt.get("growth_stage_classes", cfg.growth_stage_classes))
    cfg.disturbance_targets = tuple(ckpt.get("disturbance_targets", cfg.disturbance_targets))
    cfg.drought_extent_thresholds = tuple(ckpt.get("drought_extent_thresholds", cfg.drought_extent_thresholds))
    cfg.drought_prob_threshold = float(ckpt.get("drought_prob_threshold", cfg.drought_prob_threshold))
    cfg.disturbance_threshold = float(ckpt.get("disturbance_threshold", cfg.disturbance_threshold))

    model = CropConditionModel(
        num_growth_classes=len(cfg.growth_stage_classes),
        num_disturbance_targets=len(cfg.disturbance_targets),
        num_drought_thresholds=len(cfg.drought_extent_thresholds),
        pretrained=False,
        dropout=cfg.dropout,
    ).to(device)
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()
    return model, cfg, device, image_size


def predict_crop_condition(
    image_path: str | Path,
    checkpoint_path: str | Path | None = None,
    agriclaim_root: str | Path | None = None,
) -> dict[str, Any]:
    """Predict crop growth stage, drought presence/severity, and multi-label disturbances."""
    cfg_init = get_model_c_config(agriclaim_root)
    ckpt_path = Path(checkpoint_path) if checkpoint_path else (cfg_init.checkpoints_dir / "best_model.pt")
    model, cfg, device, image_size = _load_bundle(str(cfg_init.agriclaim_root), str(ckpt_path))

    img_path = Path(image_path)
    if not img_path.exists():
        raise FileNotFoundError(f"Image file not found: {img_path}")

    with Image.open(img_path) as img:
        tensor = get_condition_transforms(image_size, is_train=False)(img.convert("RGB")).unsqueeze(0).to(device)

    with torch.no_grad():
        out = model(tensor)
        g_probs = torch.softmax(out["growth_logits"], dim=1)[0]
        dr_prob = float(out["drought_prob"][0].item())
        sev_est = float(out["predicted_drought_extent"][0].item())
        sev_thresh_probs = out["drought_severity_threshold_probs"][0].cpu().tolist()
        dist_probs = out["disturbance_probs"][0].cpu().tolist()

    # 1. Growth stage ranking
    sorted_g = torch.argsort(g_probs, descending=True).tolist()
    top_stages = [
        {
            "code": cfg.growth_stage_classes[idx],
            "label": GROWTH_STAGE_LABELS[cfg.growth_stage_classes[idx]],
            "confidence": round(float(g_probs[idx].item()), 4),
        }
        for idx in sorted_g
    ]
    top1_stage = top_stages[0]
    top2_stage_conf = top_stages[1]["confidence"] if len(top_stages) > 1 else 0.0

    # 2. Drought prediction + conditional severity when applicable
    predicted_drought = dr_prob >= cfg.drought_prob_threshold
    rounded_decile = int(min(100, max(0, round(sev_est / 10.0) * 10)))

    # 3. Multi-label disturbance flags
    dist_details = []
    predicted_flags = []
    for col, score in zip(cfg.disturbance_targets, dist_probs):
        active = score >= cfg.disturbance_threshold
        label = DISTURBANCE_LABELS[col]
        if active:
            predicted_flags.append(label)
        dist_details.append(
            {
                "target": col,
                "label": label,
                "predicted": active,
                "confidence": round(float(score), 4),
            }
        )

    # 4. Operational warnings & domain scope notices
    warnings: list[str] = []
    if top1_stage["confidence"] < cfg.low_confidence_threshold:
        warnings.append(
            f"Low growth-stage confidence ({top1_stage['confidence']:.3f} < {cfg.low_confidence_threshold:.2f}); verify phenology manually."
        )
    elif (top1_stage["confidence"] - top2_stage_conf) < 0.15:
        warnings.append(
            f"Ambiguous transition between '{top1_stage['code']}' ({top1_stage['confidence']:.3f}) and '{top_stages[1]['code']}' ({top2_stage_conf:.3f})."
        )

    if 0.35 <= dr_prob <= 0.65:
        warnings.append(
            f"Borderline drought probability ({dr_prob:.3f}); route to agronomist/adjuster review."
        )

    dist_drought_flag = any(d["target"] == "is_drought_disturbance" and d["predicted"] for d in dist_details)
    if predicted_drought != dist_drought_flag:
        warnings.append(
            f"Head divergence: binary drought_prob={dr_prob:.3f} vs disturbance drought_score={dist_probs[cfg.disturbance_targets.index('is_drought_disturbance')]:.3f}."
        )

    if len(predicted_flags) == 0:
        warnings.append(
            "No primary disturbance flag >= 0.50 (matches non-listed damage such as Pest/Disease/Wind/Flood or uncertain scene)."
        )
    elif len(predicted_flags) >= 2:
        warnings.append(
            f"Multiple disturbance flags predicted simultaneously ({', '.join(predicted_flags)}); verify field condition manually."
        )

    domain_notice = (
        "Model C was trained exclusively on Eyes on the Ground (Kenya, 2020-2021) where 97.07% of images are maize; "
        "non-maize crops (sorghum/green gram/soybean/unseen crops) and out-of-region scenes carry higher uncertainty."
    )

    return {
        "image_path": str(img_path),
        "growth_stage": {
            "predicted_code": top1_stage["code"],
            "label": top1_stage["label"],
            "confidence": top1_stage["confidence"],
            "top_3_stages": top_stages[:3],
        },
        "drought": {
            "predicted_drought": predicted_drought,
            "probability": round(dr_prob, 4),
            "severity_applicable": predicted_drought,
            "estimated_drought_extent_pct": round(sev_est, 2) if predicted_drought else None,
            "rounded_decile_extent_pct": rounded_decile if predicted_drought else None,
            "severity_tier": _severity_tier(sev_est) if predicted_drought else None,
            "ordinal_threshold_probabilities": (
                {f">={t}%": round(float(p), 4) for t, p in zip(cfg.drought_extent_thresholds, sev_thresh_probs)}
                if predicted_drought
                else None
            ),
        },
        "disturbances": {
            "predicted_flags": predicted_flags,
            "scores": {d["target"]: d["confidence"] for d in dist_details},
            "details": dist_details,
            "all_four_negative_other_pattern": len(predicted_flags) == 0,
        },
        "warnings": warnings,
        "unsupported_domain_notice": domain_notice,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Model C crop condition inference on an image.")
    parser.add_argument("image_path", type=str)
    parser.add_argument("--checkpoint", type=str, default=None)
    parser.add_argument("--agriclaim-root", type=str, default=None)
    args = parser.parse_args()

    out = predict_crop_condition(args.image_path, checkpoint_path=args.checkpoint, agriclaim_root=args.agriclaim_root)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
