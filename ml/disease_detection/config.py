"""Configuration for AgriClaim AI Model A (Crop Disease Classification)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

RANDOM_SEED = 42

DEFAULT_AGRICLAIM_ROOT = Path(r"D:\main\all_projects\Resume_Project1\AgriClaim-AI")

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


@dataclass
class TrainConfig:
    """Configurable paths and hyperparameters for Model A training and inference."""

    agriclaim_root: Path = DEFAULT_AGRICLAIM_ROOT
    image_size: int = 224
    stage2_image_size: int = 256

    # Stage 1 (PlantVillage representation pretraining)
    stage1_epochs: int = 8
    stage1_batch_size: int = 64
    stage1_lr: float = 3e-4
    stage1_weight_decay: float = 1e-4

    # Stage 2 (Field adaptation: clean PlantDoc + Rice & Maize + PlantVillage replay)
    stage2_epochs: int = 12
    stage2_cv_epochs: int = 8
    stage2_cv_folds: int = 5
    stage2_batch_size: int = 32
    stage2_backbone_lr: float = 5e-5
    stage2_head_lr: float = 3e-4
    stage2_weight_decay: float = 1e-4
    stage2_pv_replay_per_epoch: int = 1200

    # Sampling & loss settings
    sampling_alpha: float = 0.5  # square-root class balancing
    field_domain_boost: float = 1.0
    label_smoothing: float = 0.05
    crop_loss_weight: float = 0.30
    masked_cond_loss_weight: float = 0.55
    full_cond_loss_weight: float = 0.15
    dropout: float = 0.30

    # Inference thresholds
    low_confidence_threshold: float = 0.55
    crop_disagreement_threshold: float = 0.45

    # Runtime settings
    num_workers: int = 2
    seed: int = RANDOM_SEED
    use_amp: bool = True

    processed_disease_dir: Path = field(init=False)
    reports_dir: Path = field(init=False)
    mapping_csv_path: Path = field(init=False)
    artifacts_dir: Path = field(init=False)
    checkpoints_dir: Path = field(init=False)
    eval_dir: Path = field(init=False)

    def __post_init__(self) -> None:
        self.agriclaim_root = Path(self.agriclaim_root)
        self.processed_disease_dir = self.agriclaim_root / "Datasets" / "processed" / "crop_disease"
        self.reports_dir = self.agriclaim_root / "Datasets" / "reports"
        self.mapping_csv_path = self.reports_dir / "final_disease_class_mapping.csv"
        self.artifacts_dir = self.agriclaim_root / "ml" / "disease_detection" / "artifacts"
        self.checkpoints_dir = self.artifacts_dir / "checkpoints"
        self.eval_dir = self.artifacts_dir / "evaluation"

    def ensure_dirs(self) -> None:
        for d in (self.artifacts_dir, self.checkpoints_dir, self.eval_dir):
            d.mkdir(parents=True, exist_ok=True)


def get_config(agriclaim_root: str | Path | None = None) -> TrainConfig:
    root = agriclaim_root or os.environ.get("AGRICLAIM_ROOT", str(DEFAULT_AGRICLAIM_ROOT))
    cfg = TrainConfig(agriclaim_root=Path(root))
    cfg.ensure_dirs()
    return cfg
