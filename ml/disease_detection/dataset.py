"""Audited dataset loader, taxonomy registry, and Rice & Maize 5-fold CV splitter."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
from PIL import Image
from sklearn.model_selection import StratifiedGroupKFold
from torch.utils.data import Dataset, WeightedRandomSampler
from torchvision import transforms

from config import IMAGENET_MEAN, IMAGENET_STD, TrainConfig


@dataclass
class TaxonomyRegistry:
    """Audited 15-crop / 53-condition taxonomy built from final_disease_class_mapping.csv."""

    crops: list[str]
    crop_to_idx: dict[str, int]
    conditions: list[str]
    cond_to_idx: dict[str, int]
    condition_meta: dict[str, dict[str, Any]]
    source_lookup: dict[tuple[str, str], dict[str, Any]]
    crop_condition_mask: torch.Tensor
    quarantined_classes: list[tuple[str, str, str]]

    def to_serializable(self) -> dict[str, Any]:
        return {
            "crops": self.crops,
            "crop_to_idx": self.crop_to_idx,
            "conditions": self.conditions,
            "cond_to_idx": self.cond_to_idx,
            "condition_meta": self.condition_meta,
            "quarantined_classes": [
                {"source_dataset": s, "original_class": o, "audit_status": st}
                for s, o, st in self.quarantined_classes
            ],
        }


def _derive_category(disease_or_condition: str) -> str:
    if disease_or_condition == "healthy":
        return "healthy"
    if disease_or_condition.startswith("pest_"):
        return "insect_pest"
    return "disease"


def load_taxonomy_registry(mapping_csv_path: Path) -> TaxonomyRegistry:
    """Load audited taxonomy strictly from final_disease_class_mapping.csv."""
    df = pd.read_csv(mapping_csv_path)
    clean_df = df[df["audit_status"].isin(["confirmed_merge", "dataset_specific"])].copy()
    quarantined_df = df[~df["audit_status"].isin(["confirmed_merge", "dataset_specific"])].copy()

    crops = sorted(clean_df["crop"].unique().tolist())
    crop_to_idx = {c: i for i, c in enumerate(crops)}

    conditions = sorted(clean_df["final_taxonomy_id"].unique().tolist())
    cond_to_idx = {c: i for i, c in enumerate(conditions)}

    condition_meta: dict[str, dict[str, Any]] = {}
    source_lookup: dict[tuple[str, str], dict[str, Any]] = {}
    mask = torch.zeros((len(crops), len(conditions)), dtype=torch.bool)

    for cond_id, grp in clean_df.groupby("final_taxonomy_id"):
        crop = grp["crop"].iloc[0]
        dis = grp["disease_or_condition"].iloc[0]
        raw_agent = grp["pathogen_or_agent"].iloc[0]
        agent = "None" if pd.isna(raw_agent) else str(raw_agent)
        cat = _derive_category(dis)
        c_idx = crop_to_idx[crop]
        k_idx = cond_to_idx[cond_id]
        mask[c_idx, k_idx] = True

        condition_meta[cond_id] = {
            "cond_idx": k_idx,
            "crop": crop,
            "crop_idx": c_idx,
            "disease_or_condition": dis,
            "pathogen_or_agent": agent,
            "category": cat,
            "sources": grp["source_dataset"].tolist(),
        }

    for _, row in clean_df.iterrows():
        cond_id = row["final_taxonomy_id"]
        meta = condition_meta[cond_id]
        source_lookup[(row["source_dataset"], row["original_class"])] = {
            "crop": meta["crop"],
            "crop_idx": meta["crop_idx"],
            "condition": cond_id,
            "cond_idx": meta["cond_idx"],
            "category": meta["category"],
            "domain_type": row["domain_type"],
        }

    quarantined = [
        (r["source_dataset"], r["original_class"], r["audit_status"])
        for _, r in quarantined_df.iterrows()
    ]
    return TaxonomyRegistry(
        crops=crops,
        crop_to_idx=crop_to_idx,
        conditions=conditions,
        cond_to_idx=cond_to_idx,
        condition_meta=condition_meta,
        source_lookup=source_lookup,
        crop_condition_mask=mask,
        quarantined_classes=quarantined,
    )


def load_domain_dataframes(
    cfg: TrainConfig,
    registry: TaxonomyRegistry,
) -> dict[str, pd.DataFrame]:
    """Load PlantVillage, clean PlantDoc, and Rice & Maize metadata DataFrames."""
    proc = cfg.processed_disease_dir

    def _attach_targets(df: pd.DataFrame, source_name: str, orig_col: str) -> pd.DataFrame:
        keys = [(source_name, str(c)) for c in df[orig_col]]
        keep_mask = [k in registry.source_lookup for k in keys]
        sub = df[keep_mask].copy().reset_index(drop=True)
        mapped = [registry.source_lookup[(source_name, str(c))] for c in sub[orig_col]]
        sub["source_dataset"] = source_name
        sub["original_class"] = sub[orig_col].astype(str)
        sub["crop_label"] = [m["crop"] for m in mapped]
        sub["crop_idx"] = [m["crop_idx"] for m in mapped]
        sub["cond_label"] = [m["condition"] for m in mapped]
        sub["cond_idx"] = [m["cond_idx"] for m in mapped]
        sub["category"] = [m["category"] for m in mapped]
        return sub

    pv_raw = pd.read_csv(proc / "plantvillage_color" / "metadata.csv")
    pv_df = _attach_targets(pv_raw, "PlantVillage", "class_name")

    pd_raw = pd.read_csv(proc / "plantdoc" / "metadata.csv")
    pd_df = _attach_targets(pd_raw, "PlantDoc", "class_label")

    rm_raw = pd.read_csv(proc / "rice_and_maize" / "metadata.csv")
    rm_df = _attach_targets(rm_raw, "Rice_and_Maize", "class_name")

    return {"plantvillage": pv_df, "plantdoc": pd_df, "rice_and_maize": rm_df}


def add_rice_maize_cv_folds(
    rm_df: pd.DataFrame,
    n_splits: int = 5,
    seed: int = 42,
) -> pd.DataFrame:
    """Assign grouped stratified 5-fold CV indices on Rice & Maize train+val pool only (test locked=-1)."""
    out = rm_df.copy()
    out["cv_fold"] = -1
    pool_mask = out["split"].isin(["train", "val"])
    pool = out[pool_mask].copy()

    sgkf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    folds = np.full(len(pool), -1, dtype=int)
    for fold_idx, (_, val_idx) in enumerate(
        sgkf.split(pool, pool["cond_idx"].values, groups=pool["leak_group_id"].values)
    ):
        folds[val_idx] = fold_idx
    out.loc[pool_mask, "cv_fold"] = folds
    return out


def get_transforms(image_size: int, is_train: bool, stage: int = 1) -> transforms.Compose:
    """Return domain-appropriate PyTorch image transforms."""
    if not is_train:
        resize_dim = int(round(image_size * 1.14))
        return transforms.Compose(
            [
                transforms.Resize(resize_dim),
                transforms.CenterCrop(image_size),
                transforms.ToTensor(),
                transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
            ]
        )

    if stage == 1:
        # Heavy domain randomization on PlantVillage to suppress lab-background memorization
        return transforms.Compose(
            [
                transforms.RandomResizedCrop(image_size, scale=(0.55, 1.0), ratio=(0.8, 1.25)),
                transforms.RandomHorizontalFlip(p=0.5),
                transforms.RandomVerticalFlip(p=0.3),
                transforms.RandomRotation(degrees=35),
                transforms.ColorJitter(brightness=0.35, contrast=0.35, saturation=0.35, hue=0.08),
                transforms.RandomAffine(degrees=0, translate=(0.08, 0.08), shear=10),
                transforms.ToTensor(),
                transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
                transforms.RandomErasing(p=0.25, scale=(0.02, 0.15)),
            ]
        )

    # Stage 2: field-preserving augmentations for PlantDoc + Rice & Maize + PV replay
    return transforms.Compose(
        [
            transforms.RandomResizedCrop(image_size, scale=(0.65, 1.0), ratio=(0.8, 1.25)),
            transforms.RandomHorizontalFlip(p=0.5),
            transforms.RandomRotation(degrees=20),
            transforms.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.25, hue=0.04),
            transforms.ToTensor(),
            transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
            transforms.RandomErasing(p=0.15, scale=(0.02, 0.10)),
        ]
    )


class DiseaseImageDataset(Dataset):
    """Strict image dataset that raises on missing/corrupted samples (never silently skips)."""

    def __init__(self, df: pd.DataFrame, transform: transforms.Compose) -> None:
        self.paths = df["clean_filepath"].astype(str).tolist()
        self.crop_ids = df["crop_idx"].astype(int).tolist()
        self.cond_ids = df["cond_idx"].astype(int).tolist()
        self.domains = df["source_dataset"].astype(str).tolist()
        self.transform = transform

    def __len__(self) -> int:
        return len(self.paths)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, int, int, str]:
        p = self.paths[idx]
        try:
            with Image.open(p) as img:
                rgb = img.convert("RGB")
                tensor = self.transform(rgb)
        except Exception as exc:
            raise RuntimeError(f"Failed to load dataset image at '{p}': {exc}") from exc
        return tensor, self.crop_ids[idx], self.cond_ids[idx], self.domains[idx]


def build_domain_balanced_sampler(
    df: pd.DataFrame,
    alpha: float = 0.5,
    domain_weights: dict[str, float] | None = None,
    num_samples: int | None = None,
    seed: int = 42,
) -> WeightedRandomSampler:
    """Create WeightedRandomSampler with square-root class balancing and domain weighting."""
    if domain_weights is None:
        domain_weights = {"PlantVillage": 1.0, "PlantDoc": 1.0, "Rice_and_Maize": 1.0}

    counts = df.groupby(["source_dataset", "cond_idx"]).size().to_dict()
    weights = np.zeros(len(df), dtype=np.float64)
    for i, (dom, cidx) in enumerate(zip(df["source_dataset"], df["cond_idx"])):
        n_dc = counts[(dom, int(cidx))]
        w_dom = domain_weights.get(str(dom), 1.0)
        weights[i] = w_dom * (n_dc ** (alpha - 1.0))

    # Normalize so mean weight is 1.0
    weights = weights / weights.mean()
    gen = torch.Generator()
    gen.manual_seed(seed)
    return WeightedRandomSampler(
        weights=torch.as_tensor(weights, dtype=torch.double),
        num_samples=num_samples or len(df),
        replacement=True,
        generator=gen,
    )
