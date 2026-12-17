"""Configuration for AgriClaim AI Model C (Crop Condition Assessment)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

RANDOM_SEED = 42

DEFAULT_AGRICLAIM_ROOT = Path(r"D:\main\all_projects\Resume_Project1\AgriClaim-AI")
DEFAULT_ORIGINAL_EOTG_DIR = Path(
    r"D:\main\all_projects\Resume_Project1\Datasets\EotG_data_final\EotG_data_final_no_git"
)

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)

# Task 1: Manual 4-class crop growth stage taxonomy
GROWTH_STAGE_CLASSES = ["S", "V", "F", "M"]
GROWTH_STAGE_LABELS = {
    "S": "Sowing",
    "V": "Vegetative",
    "F": "Flowering",
    "M": "Maturity",
}

# Task 2: Manual drought severity decile thresholds (applied when damage == 'DR')
DROUGHT_EXTENT_THRESHOLDS = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]

# Task 3: 4 manual binary condition/disturbance targets matching processed/crop_condition
DISTURBANCE_TARGETS = [
    "is_good_condition",
    "is_weed_disturbance",
    "is_drought_disturbance",
    "is_nutrient_deficient",
]
DISTURBANCE_LABELS = {
    "is_good_condition": "None / Good Condition",
    "is_weed_disturbance": "Weed Disturbance",
    "is_drought_disturbance": "Drought Disturbance",
    "is_nutrient_deficient": "Nutrient Deficit",
}

# Machine-generated EotG fields: NEVER treated as manual ground truth
ML_PROXY_GROWTH_COLS = [
    "growth_sowing",
    "growth_vegetative",
    "growth_flowering",
    "growth_maturity",
]
ML_PROXY_DISTURBANCE_COLS = [
    "disturbance_none",
    "disturbance_weeds",
    "disturbance_drought",
    "disturbance_nutrient_deficit",
]
ML_PROXY_DROUGHT_COLS = ["drought_probability", "drought_extent"]


@dataclass
class ModelCConfig:
    """Configurable paths, task taxonomy, and design settings for Model C."""

    agriclaim_root: Path = DEFAULT_AGRICLAIM_ROOT
    original_eotg_dir: Path = DEFAULT_ORIGINAL_EOTG_DIR
    image_size: int = 256
    seed: int = RANDOM_SEED

    # Task definitions
    growth_stage_classes: tuple[str, ...] = tuple(GROWTH_STAGE_CLASSES)
    disturbance_targets: tuple[str, ...] = tuple(DISTURBANCE_TARGETS)
    drought_extent_thresholds: tuple[int, ...] = tuple(DROUGHT_EXTENT_THRESHOLDS)
    drought_severity_enabled: bool = True

    # Separated proxy-experiment flag (strictly off by default for ground-truth training)
    allow_ml_proxy_experiment: bool = False
    proxy_safe_splits: tuple[str, ...] = ("train", "unassigned_unlabeled_farmer")

    # Architecture & training design defaults (manual ground truth only)
    epochs: int = 8
    batch_size: int = 48
    lr: float = 3e-4
    weight_decay: float = 1e-4
    num_workers: int = 2
    use_amp: bool = True
    dropout: float = 0.30
    growth_loss_weight: float = 1.0
    drought_loss_weight: float = 1.0
    drought_severity_loss_weight: float = 0.5
    disturbance_loss_weight: float = 1.0
    label_smoothing: float = 0.05
    sampling_alpha: float = 0.5
    max_pos_weight: float = 15.0
    drought_prob_threshold: float = 0.50
    disturbance_threshold: float = 0.50
    low_confidence_threshold: float = 0.55

    crop_condition_dir: Path = field(init=False)
    manual_dir: Path = field(init=False)
    proxy_dir: Path = field(init=False)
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
        self.crop_condition_dir = self.agriclaim_root / "Datasets" / "processed" / "crop_condition"
        self.manual_dir = self.crop_condition_dir / "manual_ground_truth"
        self.proxy_dir = self.crop_condition_dir / "ml_generated_proxy"
        self.reports_dir = self.agriclaim_root / "reports"
        self.artifacts_dir = self.agriclaim_root / "ml" / "crop_condition" / "artifacts"
        self.checkpoints_dir = self.artifacts_dir / "checkpoints"
        self.eval_dir = self.artifacts_dir / "evaluation"
        self.audit_json_path = self.reports_dir / "model_c_annotation_summary.json"
        self.audit_md_path = self.reports_dir / "model_c_dataset_audit.md"
        self.audit_chart_path = self.reports_dir / "model_c_class_distribution.png"


def get_model_c_config(agriclaim_root: str | Path | None = None) -> ModelCConfig:
    if agriclaim_root is None:
        return ModelCConfig()
    return ModelCConfig(agriclaim_root=Path(agriclaim_root))
