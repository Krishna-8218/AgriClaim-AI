"""PyTorch dataset and balanced sampler for Model B (Crop Damage Assessment)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import torch
from PIL import Image
from torch.utils.data import Dataset, WeightedRandomSampler
from torchvision import transforms

from config import IMAGENET_MEAN, IMAGENET_STD, ModelBConfig


def get_damage_transforms(image_size: int, is_train: bool) -> transforms.Compose:
    """Return field-appropriate transforms preserving canopy/soil color cues."""
    if not is_train:
        resize_dim = int(round(image_size * 1.12))
        return transforms.Compose(
            [
                transforms.Resize(resize_dim),
                transforms.CenterCrop(image_size),
                transforms.ToTensor(),
                transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
            ]
        )

    return transforms.Compose(
        [
            transforms.RandomResizedCrop(image_size, scale=(0.70, 1.0), ratio=(0.8, 1.25)),
            transforms.RandomHorizontalFlip(p=0.5),
            transforms.RandomRotation(degrees=15),
            # Mild color jitter only — avoid distorting drought/nutrient chlorosis cues
            transforms.ColorJitter(brightness=0.15, contrast=0.15, saturation=0.12, hue=0.02),
            transforms.ToTensor(),
            transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
        ]
    )


def load_crop_damage_split(cfg: ModelBConfig, split: str) -> pd.DataFrame:
    """Load pre-grouped split CSV using strictly manual ground-truth labels."""
    csv_path = cfg.crop_damage_dir / f"{split}.csv"
    if not csv_path.exists():
        raise FileNotFoundError(f"Split CSV not found: {csv_path}")

    df = pd.read_csv(csv_path, low_memory=False)
    if cfg.exclude_rare_tail:
        df = df[df["damage"].isin(cfg.primary_classes)].copy()

    ext = pd.to_numeric(df["extent"], errors="coerce")
    df["extent_num"] = ext
    df["is_inconsistent_pair"] = ((df["damage"] == "G") & (ext > 0)) | ((df["damage"] != "G") & (ext == 0))
    if cfg.exclude_inconsistent_pairs:
        df = df[~df["is_inconsistent_pair"]].copy()

    return df.reset_index(drop=True)


class CropDamageDataset(Dataset):
    """Dataset returning image tensors with explicit missing-label masks for damage & extent."""

    def __init__(
        self,
        df: pd.DataFrame,
        cfg: ModelBConfig,
        transform: transforms.Compose,
    ) -> None:
        self.paths = df["clean_filepath"].astype(str).tolist()
        self.class_to_idx = {c: i for i, c in enumerate(cfg.primary_classes)}
        self.thresholds = np.array(cfg.extent_thresholds, dtype=np.float32)

        dmg_labels: list[int] = []
        dmg_valid: list[bool] = []
        for raw_d in df["damage"]:
            if pd.isna(raw_d) or str(raw_d).strip() not in self.class_to_idx:
                dmg_labels.append(-1)
                dmg_valid.append(False)
            else:
                dmg_labels.append(self.class_to_idx[str(raw_d).strip()])
                dmg_valid.append(True)

        ext_series = pd.to_numeric(df["extent"], errors="coerce")
        ext_vals: list[float] = []
        ext_valid: list[bool] = []
        ext_ordinals: list[np.ndarray] = []
        for val in ext_series:
            if pd.isna(val) or val < 0.0 or val > 100.0:
                ext_vals.append(-1.0)
                ext_valid.append(False)
                ext_ordinals.append(np.zeros(len(self.thresholds), dtype=np.float32))
            else:
                v = float(val)
                ext_vals.append(v / 100.0)
                ext_valid.append(True)
                ext_ordinals.append((v >= self.thresholds).astype(np.float32))

        self.dmg_labels = np.array(dmg_labels, dtype=np.int64)
        self.dmg_valid = np.array(dmg_valid, dtype=bool)
        self.ext_vals = np.array(ext_vals, dtype=np.float32)
        ext_valid_arr = np.array(ext_valid, dtype=bool)
        if cfg.mask_inconsistent_extent and "is_inconsistent_pair" in df.columns:
            ext_valid_arr = ext_valid_arr & (~df["is_inconsistent_pair"].to_numpy(dtype=bool))
        self.ext_valid = ext_valid_arr
        self.ext_ordinals = np.stack(ext_ordinals, axis=0)
        self.transform = transform

    def __len__(self) -> int:
        return len(self.paths)

    def __getitem__(self, idx: int) -> dict[str, torch.Tensor]:
        p = self.paths[idx]
        try:
            with Image.open(p) as img:
                tensor = self.transform(img.convert("RGB"))
        except Exception as exc:
            raise RuntimeError(f"Failed to load crop damage image '{p}': {exc}") from exc

        return {
            "image": tensor,
            "damage_label": torch.tensor(self.dmg_labels[idx], dtype=torch.long),
            "damage_valid": torch.tensor(self.dmg_valid[idx], dtype=torch.bool),
            "extent_ordinal": torch.from_numpy(self.ext_ordinals[idx]),
            "extent_value": torch.tensor(self.ext_vals[idx], dtype=torch.float32),
            "extent_valid": torch.tensor(self.ext_valid[idx], dtype=torch.bool),
        }


def build_damage_balanced_sampler(
    df: pd.DataFrame,
    alpha: float = 0.5,
    seed: int = 42,
) -> WeightedRandomSampler:
    """Square-root class-balanced sampler preventing severe minority collapse without overfitting."""
    counts = df["damage"].value_counts().to_dict()
    weights = np.array([counts[str(d)] ** (alpha - 1.0) for d in df["damage"]], dtype=np.float64)
    weights = weights / weights.mean()
    gen = torch.Generator()
    gen.manual_seed(seed)
    return WeightedRandomSampler(
        weights=torch.as_tensor(weights, dtype=torch.double),
        num_samples=len(df),
        replacement=True,
        generator=gen,
    )
