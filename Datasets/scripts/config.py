"""Shared configuration and path defaults for AgriClaim AI dataset pipelines."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

RANDOM_SEED = 42

DEFAULT_PROJECT_ROOT = Path(r"D:\main\all_projects\Resume_Project1")
DEFAULT_ORIGINAL_DATASETS_DIR = DEFAULT_PROJECT_ROOT / "Datasets"
DEFAULT_AGRICLAIM_ROOT = DEFAULT_PROJECT_ROOT / "AgriClaim-AI"

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp", ".gif"}


@dataclass
class DatasetPaths:
    """Configurable paths for original datasets, reports, and processed outputs."""

    original_root: Path = DEFAULT_ORIGINAL_DATASETS_DIR
    agriclaim_root: Path = DEFAULT_AGRICLAIM_ROOT

    plantvillage_dir: Path = field(init=False)
    plantdoc_dir: Path = field(init=False)
    eotg_dir: Path = field(init=False)
    rice_maize_dir: Path = field(init=False)

    datasets_root: Path = field(init=False)
    original_ref_dir: Path = field(init=False)
    processed_dir: Path = field(init=False)
    reports_dir: Path = field(init=False)
    class_dist_dir: Path = field(init=False)
    image_quality_dir: Path = field(init=False)
    scripts_dir: Path = field(init=False)

    def __post_init__(self) -> None:
        self.original_root = Path(self.original_root)
        self.agriclaim_root = Path(self.agriclaim_root)

        self.plantvillage_dir = self.original_root / "data"
        self.plantdoc_dir = self.original_root / "PlantDoc"
        eotg_base = self.original_root / "EotG_data_final"
        nested_eotg = eotg_base / "EotG_data_final_no_git"
        self.eotg_dir = nested_eotg if nested_eotg.exists() else eotg_base
        self.rice_maize_dir = self.original_root / "Rice_and_Maize_Dataset"

        self.datasets_root = self.agriclaim_root / "Datasets"
        self.original_ref_dir = self.datasets_root / "original"
        self.processed_dir = self.datasets_root / "processed"
        self.reports_dir = self.datasets_root / "reports"
        self.class_dist_dir = self.reports_dir / "class_distribution"
        self.image_quality_dir = self.reports_dir / "image_quality"
        self.scripts_dir = self.datasets_root / "scripts"

    def ensure_output_dirs(self) -> None:
        """Create required output directories without touching original datasets."""
        for d in (
            self.original_ref_dir,
            self.processed_dir / "crop_disease",
            self.processed_dir / "crop_damage",
            self.processed_dir / "crop_condition",
            self.reports_dir,
            self.class_dist_dir,
            self.image_quality_dir,
            self.scripts_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


def get_paths(original_root: str | Path | None = None, agriclaim_root: str | Path | None = None) -> DatasetPaths:
    """Build DatasetPaths with optional explicit or environment overrides."""
    orig = original_root or os.environ.get("AGRICLAIM_ORIGINAL_DATASETS_DIR", str(DEFAULT_ORIGINAL_DATASETS_DIR))
    root = agriclaim_root or os.environ.get("AGRICLAIM_ROOT", str(DEFAULT_AGRICLAIM_ROOT))
    paths = DatasetPaths(original_root=Path(orig), agriclaim_root=Path(root))
    paths.ensure_output_dirs()
    return paths
