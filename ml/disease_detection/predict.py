"""Reusable inference API for AgriClaim AI Model A (Crop Disease Classification)."""

from __future__ import annotations

import argparse
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import torch
from PIL import Image

from config import TrainConfig, get_config
from dataset import TaxonomyRegistry, get_transforms, load_taxonomy_registry
from model import CropConditionedDiseaseModel
from utils import get_device, load_checkpoint

CROP_ALIASES = {
    "corn": "maize",
    "corn (maize)": "maize",
    "bell pepper": "bell_pepper",
    "pepper, bell": "bell_pepper",
    "pepper": "bell_pepper",
    "soyabean": "soybean",
    "paddy": "rice",
}


def normalize_crop_input(crop_name: str) -> str:
    """Normalize user-declared crop names onto supported taxonomy keys."""
    s = crop_name.strip().lower().replace("-", " ")
    if s in CROP_ALIASES:
        return CROP_ALIASES[s]
    return s.replace(" ", "_")


@lru_cache(maxsize=2)
def _load_inference_bundle(
    agriclaim_root_str: str,
    checkpoint_str: str,
) -> tuple[CropConditionedDiseaseModel, TaxonomyRegistry, TrainConfig, torch.device, int]:
    cfg = get_config(agriclaim_root_str)
    device = get_device()
    registry = load_taxonomy_registry(cfg.mapping_csv_path)
    ckpt_path = Path(checkpoint_str)
    if not ckpt_path.exists():
        raise FileNotFoundError(f"Model checkpoint not found: {ckpt_path}")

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
    model.eval()
    return model, registry, cfg, device, image_size


def predict_crop_disease(
    image_path: str | Path,
    crop_name: str | None = None,
    checkpoint_path: str | Path | None = None,
    agriclaim_root: str | Path | None = None,
) -> dict[str, Any]:
    """Predict crop, condition, category, and top-3 candidates for an image.

    If `crop_name` is supplied and supported, conditions are masked to that crop
    and any disagreement with the vision crop prediction is flagged as a warning.
    Confidence reflects classification probability only, NOT disease severity.
    """
    cfg_init = get_config(agriclaim_root)
    ckpt_path = Path(checkpoint_path) if checkpoint_path else (cfg_init.checkpoints_dir / "best_model.pt")
    model, registry, cfg, device, image_size = _load_inference_bundle(
        str(cfg_init.agriclaim_root), str(ckpt_path)
    )

    img_path = Path(image_path)
    if not img_path.exists():
        raise FileNotFoundError(f"Image file not found: {img_path}")

    with Image.open(img_path) as img:
        rgb = img.convert("RGB")
        tensor = get_transforms(image_size, is_train=False, stage=2)(rgb).unsqueeze(0).to(device)

    warnings: list[str] = []
    declared_crop_norm: str | None = None
    crop_idx_override: torch.Tensor | None = None
    crop_disagreement = False

    if crop_name is not None and crop_name.strip() != "":
        declared_crop_norm = normalize_crop_input(crop_name)
        if declared_crop_norm in registry.crop_to_idx:
            c_idx = registry.crop_to_idx[declared_crop_norm]
            crop_idx_override = torch.tensor([c_idx], dtype=torch.long, device=device)
        else:
            warnings.append(
                f"Declared crop '{crop_name}' is outside the 15 supported crops {registry.crops}; "
                "falling back to vision-predicted crop."
            )

    with torch.no_grad():
        out = model(tensor, crop_ids=crop_idx_override)
        crop_probs = torch.softmax(out["crop_logits"], dim=1)[0]
        pred_crop_idx = int(torch.argmax(crop_probs).item())
        pred_crop = registry.crops[pred_crop_idx]
        pred_crop_conf = float(crop_probs[pred_crop_idx].item())

        masked_probs = torch.softmax(out["masked_condition_logits"], dim=1)[0]
        active_crop_idx = int(out["active_crop_ids"][0].item())
        active_crop = registry.crops[active_crop_idx]

    # Check disagreement between farmer-declared crop and vision-predicted crop
    if declared_crop_norm is not None and declared_crop_norm in registry.crop_to_idx:
        if declared_crop_norm != pred_crop and pred_crop_conf >= cfg.crop_disagreement_threshold:
            crop_disagreement = True
            warnings.append(
                f"Crop disagreement: farmer declared '{declared_crop_norm}' (used to constrain conditions), "
                f"but image resembles '{pred_crop}' (confidence={pred_crop_conf:.3f})."
            )

    # Top-k restricted to valid conditions for active crop (or top-3 overall if crop has <3 conditions)
    valid_mask = registry.crop_condition_mask[active_crop_idx]
    valid_indices = torch.nonzero(valid_mask, as_tuple=False).squeeze(1).tolist()
    valid_sorted = sorted(valid_indices, key=lambda idx: float(masked_probs[idx].item()), reverse=True)
    top_k = valid_sorted[:3]

    top_3_predictions = []
    for k_idx in top_k:
        cond_name = registry.conditions[k_idx]
        meta = registry.condition_meta[cond_name]
        raw_agent = meta.get("pathogen_or_agent", "None")
        agent_str = "None" if raw_agent in (None, "", "nan", "NaN") else str(raw_agent)
        top_3_predictions.append(
            {
                "condition": cond_name,
                "category": meta["category"],
                "pathogen_or_agent": agent_str,
                "confidence": round(float(masked_probs[k_idx].item()), 4),
            }
        )

    top1 = top_3_predictions[0]
    if top1["confidence"] < cfg.low_confidence_threshold:
        warnings.append(
            f"Low prediction confidence ({top1['confidence']:.3f} < {cfg.low_confidence_threshold:.2f}); "
            "image may be out-of-distribution, blurry, or an unsupported condition."
        )
    if pred_crop_conf < cfg.low_confidence_threshold and crop_idx_override is None:
        warnings.append(
            f"Low crop identification confidence ({pred_crop_conf:.3f}); "
            "image may lie outside supported crop categories."
        )

    return {
        "image_path": str(img_path),
        "predicted_crop": pred_crop,
        "predicted_crop_confidence": round(pred_crop_conf, 4),
        "declared_crop": declared_crop_norm,
        "conditioning_crop_used": active_crop,
        "crop_disagreement": crop_disagreement,
        "predicted_condition": top1["condition"],
        "confidence": top1["confidence"],
        "category": top1["category"],
        "pathogen_or_agent": top1["pathogen_or_agent"],
        "top_3_predictions": top_3_predictions,
        "warnings": warnings,
        "note": "Confidence reflects model classification probability only, not disease severity.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run inference with AgriClaim AI Model A.")
    parser.add_argument("image_path", type=str, help="Path to leaf/crop image")
    parser.add_argument("--crop-name", type=str, default=None, help="Optional farmer-declared crop name")
    parser.add_argument("--checkpoint", type=str, default=None, help="Optional checkpoint override")
    parser.add_argument("--agriclaim-root", type=str, default=None, help="Optional AgriClaim-AI root")
    args = parser.parse_args()

    res = predict_crop_disease(
        image_path=args.image_path,
        crop_name=args.crop_name,
        checkpoint_path=args.checkpoint,
        agriclaim_root=args.agriclaim_root,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
