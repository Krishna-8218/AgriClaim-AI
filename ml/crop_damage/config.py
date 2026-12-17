"""Configuration for AgriClaim AI Model B (Crop Damage Assessment)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

RANDOM_SEED = 42

DEFAULT_AGRICLAIM_ROOT = Path(r"D:\main\all_projects\Resume_Project1\AgriClaim-AI")
DEFAULT_ORIGINAL_EOTG_DIR = Path(
    r"D:\main\all_projects\Resume_Project1\Datasets\EotG_data_final\EotG_data_final_no_git"
)

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)

# Verified EotG manual damage codes (from CGIAR EotG / Zindi PBI documentation)
ALL_MANUAL_DAMAGE_CODES = {
    "G": {"name": "Good (Healthy / No Damage)", "is_damage": False},
    "WD": {"name": "Weed Disturbance", "is_damage": True},
    "DR": {"name": "Drought Stress", "is_damage": True},
    "ND": {"name": "Nutrient Deficient", "is_damage": True},
    "PS": {"name": "Pest Damage", "is_damage": True},
    "DS": {"name": "Disease Damage", "is_damage": True},
    "WN": {"name": "Wind Damage", "is_damage": True},
    "FD": {"name": "Flood Damage", "is_damage": True},
}

# Recommended primary 6-class taxonomy (G=healthy + 5 adequately represented damage types).
# Rare tail classes WN (n=17) and FD (n=3) are excluded from primary supervised classes.
PRIMARY_DAMAGE_CLASSES = ["G", "WD", "DR", "ND", "PS", "DS"]
RARE_TAIL_CLASSES = ["WN", "FD"]

# Discrete decile extent thresholds (10 ordinal levels: >=10, >=20, ..., >=100)
EXTENT_THRESHOLDS = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]

# Machine-generated EotG fields that MUST NOT be used as ground truth
ML_GENERATED_PREFIX = "ml_ref_"
ML_GENERATED_FIELDS = [
    "drought_probability",
    "drought_extent",
    "growth_sowing",
    "growth_vegetative",
    "growth_flowering",
    "growth_maturity",
    "disturbance_none",
    "disturbance_weeds",
    "disturbance_drought",
    "disturbance_nutrient_deficit",
]


@dataclass
class ModelBConfig:
    """Configurable paths and design hyperparameters for Model B."""

    agriclaim_root: Path = DEFAULT_AGRICLAIM_ROOT
    original_eotg_dir: Path = DEFAULT_ORIGINAL_EOTG_DIR
    image_size: int = 256
    seed: int = RANDOM_SEED

    # Primary class filtering & extent formulation
    primary_classes: tuple[str, ...] = tuple(PRIMARY_DAMAGE_CLASSES)
    exclude_rare_tail: bool = True
    exclude_inconsistent_pairs: bool = False  # drops inconsistent rows completely
    mask_inconsistent_extent: bool = False  # keeps rows for damage head, masks extent loss
    extent_mode: str = "ordinal"  # "ordinal" (recommended) or "regression"
    extent_thresholds: tuple[int, ...] = tuple(EXTENT_THRESHOLDS)

    # Training & inference parameters
    epochs: int = 8
    batch_size: int = 64
    lr: float = 3e-4
    weight_decay: float = 1e-4
    num_workers: int = 2
    use_amp: bool = True
    dropout: float = 0.30
    damage_loss_weight: float = 1.0
    extent_loss_weight: float = 1.0
    label_smoothing: float = 0.05
    sampling_alpha: float = 0.5
    low_confidence_threshold: float = 0.55

    crop_damage_dir: Path = field(init=False)
    reports_dir: Path = field(init=False)
    artifacts_dir: Path = field(init=False)
    checkpoints_dir: Path = field(init=False)
    eval_dir: Path = field(init=False)
    audit_json_path: Path = field(init=False)
    audit_md_path: Path = field(init=False)
    audit_chart_path: Path = field(init=False)

    def __post_init__(self) -> None:
        self.agriclaim_root = Path(self.agriclaim_root)
        self.original_eotg_dir = Path(self.original_eotg_dir)
        self.crop_damage_dir = self.agriclaim_root / "Datasets" / "processed" / "crop_damage"
        self.reports_dir = self.agriclaim_root / "reports"
        self.artifacts_dir = self.agriclaim_root / "ml" / "crop_damage" / "artifacts"
        self.checkpoints_dir = self.artifacts_dir / "checkpoints"
        self.eval_dir = self.artifacts_dir / "evaluation"
        self.audit_json_path = self.reports_dir / "model_b_annotation_summary.json"
        self.audit_md_path = self.reports_dir / "model_b_dataset_audit.md"
        self.audit_chart_path = self.reports_dir / "model_b_class_distribution.png"

    def ensure_report_dir(self) -> None:
        for d in (self.reports_dir, self.artifacts_dir, self.checkpoints_dir, self.eval_dir):
            d.mkdir(parents=True, exist_ok=True)


def get_model_b_config(
    agriclaim_root: str | Path | None = None,
    original_eotg_dir: str | Path | None = None,
) -> ModelBConfig:
    root = agriclaim_root or os.environ.get("AGRICLAIM_ROOT", str(DEFAULT_AGRICLAIM_ROOT))
    eotg = original_eotg_dir or os.environ.get("AGRICLAIM_ORIGINAL_EOTG_DIR", str(DEFAULT_ORIGINAL_EOTG_DIR))
    cfg = ModelBConfig(agriclaim_root=Path(root), original_eotg_dir=Path(eotg))
    cfg.ensure_report_dir()
    return cfg
