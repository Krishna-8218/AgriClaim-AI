"""Dataset, sampler, and target formulation for AgriClaim AI Model C (Crop Condition Assessment).

Strictly keeps manual ground-truth labels (processed/crop_condition/manual_ground_truth/)
isolated from machine-generated EotG proxy fields (ml_generated_proxy/). Any optional
proxy experiment must opt in explicitly via allow_ml_proxy_experiment=True and is
restricted to train / unassigned farmers so zero validation or test leakage occurs.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
from PIL import Image
from torch.utils.data import Dataset, WeightedRandomSampler
from torchvision import transforms

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (  # noqa: E402
    DISTURBANCE_TARGETS,
    GROWTH_STAGE_CLASSES,
    IMAGENET_MEAN,
    IMAGENET_STD,
    ML_PROXY_DISTURBANCE_COLS,
    ML_PROXY_GROWTH_COLS,
    ModelCConfig,
)


def get_condition_transforms(image_size: int = 256, is_train: bool = True) -> transforms.Compose:
    """Image transforms tailored for smallholder field canopy/ground photography."""
    if is_train:
        return transforms.Compose(
            [
                transforms.RandomResizedCrop(image_size, scale=(0.75, 1.0), ratio=(0.85, 1.18)),
                transforms.RandomHorizontalFlip(p=0.5),
                transforms.ColorJitter(brightness=0.20, contrast=0.20, saturation=0.15, hue=0.04),
                transforms.ToTensor(),
                transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
            ]
        )
    return transforms.Compose(
        [
            transforms.Resize(int(image_size * 1.12)),
            transforms.CenterCrop(image_size),
            transforms.ToTensor(),
            transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
        ]
    )


def load_crop_condition_split(cfg: ModelCConfig, split: str) -> pd.DataFrame:
    """Load audited farmer-grouped manual ground-truth split (train/val/test)."""
    if split not in {"train", "val", "test"}:
        raise ValueError(f"Unsupported split '{split}'. Expected 'train', 'val', or 'test'.")
    split_csv = cfg.manual_dir / f"{split}.csv"
    if not split_csv.exists():
        raise FileNotFoundError(f"Missing split CSV: {split_csv}")

    df = pd.read_csv(split_csv, low_memory=False)
    valid_stages = set(cfg.growth_stage_classes)
    df = df[df["growth_stage"].isin(valid_stages)].copy().reset_index(drop=True)
    df["drought_binary"] = (df["damage"] == "DR").astype(np.float32)
    df["drought_severity_valid"] = (df["damage"] == "DR") & (df["extent"].astype(float) > 0.0)
    return df


def load_separated_ml_proxy_pool(cfg: ModelCConfig) -> pd.DataFrame:
    """Load leak-free machine-generated proxy training pool (experiment-only, disabled by default).

    Filters strictly to farmers NOT present in manual val or test splits.
    """
    if not cfg.allow_ml_proxy_experiment:
        raise RuntimeError(
            "ML proxy data access is disabled by default. Set cfg.allow_ml_proxy_experiment=True "
            "explicitly to run a separated proxy-label experiment."
        )

    proxy_csv = cfg.proxy_dir / "ml_proxy_annotations.csv"
    mp = pd.read_csv(proxy_csv, low_memory=False)

    # Guardrail: cross-check farmer IDs against manual val/test splits
    val_farmers = set(pd.read_csv(cfg.manual_dir / "val.csv", usecols=["farmer_unique_id"])["farmer_unique_id"].astype(str))
    test_farmers = set(pd.read_csv(cfg.manual_dir / "test.csv", usecols=["farmer_unique_id"])["farmer_unique_id"].astype(str))
    forbidden_farmers = val_farmers | test_farmers

    safe = mp[mp["manual_split_if_farmer_present"].isin(cfg.proxy_safe_splits)].copy()
    leak_hits = set(safe["farmer_unique_id"].astype(str)) & forbidden_farmers
    if leak_hits:
        raise RuntimeError(f"Farmer leakage detected in proxy pool: {len(leak_hits)} val/test farmers found.")

    safe["clipped_drought_extent"] = safe["drought_extent"].astype(float).clip(0.0, 100.0)
    return safe.reset_index(drop=True)


def compute_growth_stage_class_weights(df: pd.DataFrame, classes: tuple[str, ...] = tuple(GROWTH_STAGE_CLASSES)) -> torch.Tensor:
    """Inverse-square-root class weights normalized to mean 1.0 for 4 growth stages."""
    counts = np.array([max(int((df["growth_stage"] == c).sum()), 1) for c in classes], dtype=np.float64)
    w = 1.0 / np.sqrt(counts)
    w = w / w.mean()
    return torch.tensor(w, dtype=torch.float32)


def compute_disturbance_pos_weights(
    df: pd.DataFrame,
    targets: tuple[str, ...] = tuple(DISTURBANCE_TARGETS),
    max_pos_weight: float = 15.0,
) -> torch.Tensor:
    """Clamped neg/pos weights for multi-label disturbance BCEWithLogitsLoss."""
    n = len(df)
    weights = []
    for col in targets:
        pos = max(int(df[col].astype(bool).sum()), 1)
        neg = max(n - pos, 1)
        weights.append(min(float(neg) / float(pos), float(max_pos_weight)))
    return torch.tensor(weights, dtype=torch.float32)


def compute_drought_pos_weight(df: pd.DataFrame, max_pos_weight: float = 10.0) -> torch.Tensor:
    """Binary positive weight for manual damage == 'DR' detection."""
    pos = max(int((df["damage"] == "DR").sum()), 1)
    neg = max(len(df) - pos, 1)
    return torch.tensor([min(float(neg) / float(pos), float(max_pos_weight))], dtype=torch.float32)


def build_condition_balanced_sampler(
    df: pd.DataFrame,
    alpha: float = 0.5,
    seed: int = 42,
) -> WeightedRandomSampler:
    """Power-law sampler balancing across joint (growth_stage, is_drought/is_nutrient) strata."""
    strata = df["growth_stage"].astype(str) + "__" + df["damage"].isin(["DR", "ND"]).map({True: "stress_rare", False: "other"})
    counts = strata.value_counts().to_dict()
    weights = np.array([(1.0 / max(counts[s], 1)) ** alpha for s in strata], dtype=np.float64)
    gen = torch.Generator()
    gen.manual_seed(seed)
    return WeightedRandomSampler(weights=torch.from_numpy(weights), num_samples=len(df), replacement=True, generator=gen)


class CropConditionDataset(Dataset):
    """Manual ground-truth multi-task dataset for Model C (growth stage, drought, disturbances)."""

    def __init__(
        self,
        df: pd.DataFrame,
        cfg: ModelCConfig,
        transform: transforms.Compose | None = None,
    ) -> None:
        self.df = df.reset_index(drop=True)
        self.cfg = cfg
        self.transform = transform

        self.stage_to_idx = {c: i for i, c in enumerate(cfg.growth_stage_classes)}
        self.thresholds = np.array(cfg.drought_extent_thresholds, dtype=np.float32)

        self.filepaths = self.df["clean_filepath"].astype(str).tolist()
        self.growth_labels = np.array([self.stage_to_idx[s] for s in self.df["growth_stage"]], dtype=np.int64)
        self.drought_binary = (self.df["damage"] == "DR").to_numpy(dtype=np.float32)
        self.extents = self.df["extent"].to_numpy(dtype=np.float32)
        self.drought_sev_valid = ((self.df["damage"] == "DR") & (self.df["extent"].astype(float) > 0.0)).to_numpy(dtype=bool)
        self.disturbance_matrix = self.df[list(cfg.disturbance_targets)].astype(np.float32).to_numpy()

    def __len__(self) -> int:
        return len(self.df)

    def __getitem__(self, idx: int) -> dict[str, Any]:
        path = Path(self.filepaths[idx])
        with Image.open(path) as img:
            rgb = img.convert("RGB")
        if self.transform is not None:
            tensor = self.transform(rgb)
        else:
            tensor = transforms.ToTensor()(rgb)

        ext = float(self.extents[idx])
        sev_ordinal = (ext >= self.thresholds).astype(np.float32)

        return {
            "image": tensor,
            "growth_label": torch.tensor(self.growth_labels[idx], dtype=torch.long),
            "growth_valid": torch.tensor(True, dtype=torch.bool),
            "drought_label": torch.tensor(self.drought_binary[idx], dtype=torch.float32),
            "drought_valid": torch.tensor(True, dtype=torch.bool),
            "drought_severity_ordinal": torch.from_numpy(sev_ordinal),
            "drought_severity_value": torch.tensor(ext / 100.0, dtype=torch.float32),
            "drought_severity_valid": torch.tensor(bool(self.drought_sev_valid[idx]), dtype=torch.bool),
            "disturbance_targets": torch.from_numpy(self.disturbance_matrix[idx].copy()),
            "disturbance_valid": torch.tensor(True, dtype=torch.bool),
            "filepath": str(path),
        }


class CropConditionProxyDataset(Dataset):
    """Strictly separated dataset wrapper for optional ML-proxy distillation experiments."""

    def __init__(
        self,
        df: pd.DataFrame,
        cfg: ModelCConfig,
        transform: transforms.Compose | None = None,
    ) -> None:
        if not cfg.allow_ml_proxy_experiment:
            raise RuntimeError("CropConditionProxyDataset requires cfg.allow_ml_proxy_experiment=True.")
        self.df = df.reset_index(drop=True)
        self.cfg = cfg
        self.transform = transform

        self.filepaths = self.df["filepath"].astype(str).tolist()
        self.growth_probs = self.df[ML_PROXY_GROWTH_COLS].to_numpy(dtype=np.float32)
        self.disturbance_probs = self.df[ML_PROXY_DISTURBANCE_COLS].to_numpy(dtype=np.float32)
        self.drought_prob = self.df["drought_probability"].to_numpy(dtype=np.float32)
        self.drought_extent = self.df["drought_extent"].astype(float).clip(0.0, 100.0).to_numpy(dtype=np.float32)

    def __len__(self) -> int:
        return len(self.df)

    def __getitem__(self, idx: int) -> dict[str, Any]:
        path = Path(self.filepaths[idx])
        with Image.open(path) as img:
            rgb = img.convert("RGB")
        tensor = self.transform(rgb) if self.transform is not None else transforms.ToTensor()(rgb)

        return {
            "image": tensor,
            "proxy_growth_probs": torch.from_numpy(self.growth_probs[idx].copy()),
            "proxy_drought_prob": torch.tensor(self.drought_prob[idx], dtype=torch.float32),
            "proxy_drought_extent": torch.tensor(self.drought_extent[idx] / 100.0, dtype=torch.float32),
            "proxy_disturbance_probs": torch.from_numpy(self.disturbance_probs[idx].copy()),
            "filepath": str(path),
        }
