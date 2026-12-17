"""Reusable inference interface for AgriClaim AI Model B (Crop Damage & Extent)."""

from __future__ import annotations

import argparse
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import torch
from PIL import Image

from config import ALL_MANUAL_DAMAGE_CODES, ModelBConfig, get_model_b_config
from dataset import get_damage_transforms
from model import CropDamageAssessmentModel
from utils import get_device, load_checkpoint


def _extent_tier(val: float) -> str:
    if val < 5.0:
        return "none_0"
    if val <= 25.0:
        return "low_10_20"
    if val <= 55.0:
        return "moderate_30_50"
    return "severe_60_100"


@lru_cache(maxsize=2)
def _load_bundle(
    agriclaim_root_str: str,
    checkpoint_str: str,
) -> tuple[CropDamageAssessmentModel, ModelBConfig, torch.device, int]:
    cfg = get_model_b_config(agriclaim_root_str)
    device = get_device()
    ckpt_path = Path(checkpoint_str)
    if not ckpt_path.exists():
        raise FileNotFoundError(f"Model B checkpoint not found: {ckpt_path}")

    ckpt = load_checkpoint(ckpt_path, map_location=device)
    image_size = int(ckpt.get("image_size", cfg.image_size))
    extent_mode = str(ckpt.get("extent_mode", cfg.extent_mode))
    primary_classes = tuple(ckpt.get("primary_classes", cfg.primary_classes))
    thresholds = tuple(ckpt.get("extent_thresholds", cfg.extent_thresholds))
    cfg.primary_classes = primary_classes
    cfg.extent_thresholds = thresholds
    cfg.extent_mode = extent_mode

    model = CropDamageAssessmentModel(
        num_damage_classes=len(primary_classes),
        num_extent_thresholds=len(thresholds),
        extent_mode=extent_mode,
        pretrained=False,
        dropout=cfg.dropout,
    ).to(device)
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()
    return model, cfg, device, image_size


def predict_crop_damage(
    image_path: str | Path,
    checkpoint_path: str | Path | None = None,
    agriclaim_root: str | Path | None = None,
) -> dict[str, Any]:
    """Predict crop damage category (or G=Good) and visual extent decile estimate for an image."""
    cfg_init = get_model_b_config(agriclaim_root)
    ckpt_path = Path(checkpoint_path) if checkpoint_path else (cfg_init.checkpoints_dir / "best_model.pt")
    model, cfg, device, image_size = _load_bundle(str(cfg_init.agriclaim_root), str(ckpt_path))

    img_path = Path(image_path)
    if not img_path.exists():
        raise FileNotFoundError(f"Image file not found: {img_path}")

    with Image.open(img_path) as img:
        tensor = get_damage_transforms(image_size, is_train=False)(img.convert("RGB")).unsqueeze(0).to(device)

    with torch.no_grad():
        out = model(tensor)
        probs = torch.softmax(out["damage_logits"], dim=1)[0]
        est_extent = float(out["predicted_extent"][0].item())
        thresh_probs = (
            out["extent_threshold_probs"][0].cpu().tolist()
            if "extent_threshold_probs" in out
            else None
        )

    sorted_indices = torch.argsort(probs, descending=True).tolist()
    top_3 = []
    for idx in sorted_indices[:3]:
        code = cfg.primary_classes[idx]
        info = ALL_MANUAL_DAMAGE_CODES[code]
        top_3.append(
            {
                "code": code,
                "label": info["name"],
                "is_damage": info["is_damage"],
                "confidence": round(float(probs[idx].item()), 4),
            }
        )

    top1 = top_3[0]
    top2_conf = top_3[1]["confidence"] if len(top_3) > 1 else 0.0
    rounded_decile = int(min(100, max(0, round(est_extent / 10.0) * 10)))

    warnings: list[str] = []
    if top1["confidence"] < cfg.low_confidence_threshold:
        warnings.append(
            f"Low classification confidence ({top1['confidence']:.3f} < {cfg.low_confidence_threshold:.2f}); "
            "image may reflect an unsupported/rare damage class (such as Wind [WN] or Flood [FD]) or ambiguous field stress. Route to human adjuster review."
        )
    elif (top1["confidence"] - top2_conf) < 0.15:
        warnings.append(
            f"Narrow margin between top-1 '{top1['code']}' ({top1['confidence']:.3f}) and top-2 '{top_3[1]['code']}' ({top2_conf:.3f}); verify visually."
        )

    if top1["code"] == "G" and est_extent >= 15.0:
        warnings.append(
            f"Healthy ('G') predicted alongside elevated extent estimate ({est_extent:.1f}%); inspect image for early/subtle damage."
        )
    elif top1["is_damage"] and est_extent < 5.0:
        warnings.append(
            f"Damage class '{top1['code']}' predicted with very low extent ({est_extent:.1f}%); verify claim severity manually."
        )

    # Explicit permanent coverage boundary for rare/excluded classes
    unsupported_notice = (
        "Model covers 6 primary classes (G, WD, DR, ND, PS, DS). "
        "Wind (WN) and Flood (FD) are excluded due to insufficient training samples (n=17, n=3); "
        "suspected wind or flood damage requires manual adjuster assessment."
    )

    result: dict[str, Any] = {
        "image_path": str(img_path),
        "predicted_class": top1["code"],
        "damage_label": top1["label"],
        "is_damage": top1["is_damage"],
        "confidence": top1["confidence"],
        "estimated_extent_pct": round(est_extent, 2),
        "rounded_decile_extent_pct": rounded_decile,
        "extent_severity_tier": _extent_tier(est_extent),
        "top_3_predictions": top_3,
        "warnings": warnings,
        "unsupported_classes_notice": unsupported_notice,
        "note": "Classification confidence reflects class probability only, while estimated_extent_pct estimates affected plot area (10% decile scale).",
    }
    if thresh_probs is not None:
        result["ordinal_threshold_probabilities"] = {
            f">={t}%": round(float(p), 4) for t, p in zip(cfg.extent_thresholds, thresh_probs)
        }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Model B inference on a crop field image.")
    parser.add_argument("image_path", type=str)
    parser.add_argument("--checkpoint", type=str, default=None)
    parser.add_argument("--agriclaim-root", type=str, default=None)
    args = parser.parse_args()

    out = predict_crop_damage(args.image_path, checkpoint_path=args.checkpoint, agriclaim_root=args.agriclaim_root)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
