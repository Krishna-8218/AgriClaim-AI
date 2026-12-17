"""Generate comprehensive dataset quality reports (Markdown, JSON, PNG charts) for AgriClaim AI."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from config import DatasetPaths, get_paths

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("generate_reports")

sns.set_theme(style="whitegrid", context="notebook")

DAMAGE_CODE_DOCS = {
    "G": "Good / No damage (documented in CGIAR EotG / Zindi; absent from local README.md)",
    "WD": "Weed disturbance (documented in CGIAR EotG / Zindi; absent from local README.md)",
    "DR": "Drought (documented in CGIAR EotG / Zindi; absent from local README.md)",
    "ND": "Nutrient Deficient (documented in CGIAR EotG / Zindi; absent from local README.md)",
    "PS": "Pest damage (documented in CGIAR EotG / Zindi; absent from local README.md)",
    "DS": "Disease (documented in CGIAR EotG / Zindi; absent from local README.md)",
    "WN": "Wind damage (documented in CGIAR EotG / Zindi; absent from local README.md)",
    "FD": "Flood damage (documented in CGIAR EotG / Zindi; absent from local README.md)",
}

GROWTH_STAGE_DOCS = {
    "S": "Sowing (aligns with local README.md growth_sowing)",
    "V": "Vegetative (aligns with local README.md growth_vegetative)",
    "F": "Flowering (aligns with local README.md growth_flowering)",
    "M": "Maturity (aligns with local README.md growth_maturity)",
}

# Proposed unified mapping for Model A (Crop Disease Classification)
# Each entry maps source dataset class -> (unified_label, mapping_confidence, notes)
UNIFIED_MODEL_A_MAPPING = [
    # Apple
    ("PlantVillage", "Apple___Apple_scab", "apple__apple_scab", "exact", "Lab leaf background vs PlantDoc field"),
    ("PlantDoc", "Apple Scab Leaf", "apple__apple_scab", "exact", "Real-world leaf image"),
    ("PlantVillage", "Apple___Black_rot", "apple__black_rot", "source_specific", "Present in PlantVillage only"),
    ("PlantVillage", "Apple___Cedar_apple_rust", "apple__cedar_apple_rust", "high", "PlantDoc has 'Apple rust leaf' (species not specified as cedar apple rust)"),
    ("PlantDoc", "Apple rust leaf", "apple__cedar_apple_rust", "uncertain", "PlantDoc uses generic 'Apple rust leaf'; could include other apple rusts"),
    ("PlantVillage", "Apple___healthy", "apple__healthy", "exact", ""),
    ("PlantDoc", "Apple leaf", "apple__healthy", "high", "is_healthy=True in PlantDoc metadata"),
    # Blueberry
    ("PlantVillage", "Blueberry___healthy", "blueberry__healthy", "exact", ""),
    ("PlantDoc", "Blueberry leaf", "blueberry__healthy", "high", "is_healthy=True in PlantDoc metadata"),
    # Cherry
    ("PlantVillage", "Cherry_(including_sour)___Powdery_mildew", "cherry__powdery_mildew", "source_specific", "PlantVillage only"),
    ("PlantVillage", "Cherry_(including_sour)___healthy", "cherry__healthy", "exact", ""),
    ("PlantDoc", "Cherry leaf", "cherry__healthy", "high", "is_healthy=True in PlantDoc metadata"),
    # Corn / Maize
    ("PlantVillage", "Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot", "maize__gray_leaf_spot", "exact", "Cercospora zeae-maydis = Gray leaf spot"),
    ("PlantDoc", "Corn Gray leaf spot", "maize__gray_leaf_spot", "exact", ""),
    ("PlantVillage", "Corn_(maize)___Common_rust_", "maize__common_rust", "high", "Puccinia sorghi"),
    ("PlantDoc", "Corn rust leaf", "maize__common_rust", "uncertain", "PlantDoc 'Corn rust leaf' may mix common rust and southern rust"),
    ("PlantVillage", "Corn_(maize)___Northern_Leaf_Blight", "maize__northern_leaf_blight", "high", "Exserohilum turcicum = turcicum leaf blight"),
    ("Rice_and_Maize", "Maize__Disease__02_turcicum_leaf_blight", "maize__northern_leaf_blight", "exact", "Turcicum leaf blight is Northern Corn Leaf Blight"),
    ("PlantDoc", "Corn leaf blight", "maize__northern_leaf_blight", "uncertain", "PlantDoc 'Corn leaf blight' does not distinguish Northern (turcicum) vs Southern (maydis) blight"),
    ("Rice_and_Maize", "Maize__Disease__01_maydis_leaf_blight", "maize__southern_leaf_blight", "source_specific", "Bipolaris maydis; do NOT merge with Northern leaf blight"),
    ("Rice_and_Maize", "Maize__Disease__03_curvularia_leaf_spot", "maize__curvularia_leaf_spot", "source_specific", "Rice & Maize only"),
    ("Rice_and_Maize", "Maize__Disease__04_sorghum_downy_mildew", "maize__sorghum_downy_mildew", "source_specific", "Rice & Maize only"),
    ("PlantVillage", "Corn_(maize)___healthy", "maize__healthy", "exact", ""),
    ("Rice_and_Maize", "Maize__Healthy__Healthy", "maize__healthy", "exact", ""),
    ("Rice_and_Maize", "Maize__Insect-pests__01_aphid", "maize__pest_aphid", "source_specific", "Insect-pest class (separate from foliar fungal/bacterial diseases if desired)"),
    ("Rice_and_Maize", "Maize__Insect-pests__02_fall_armyworm", "maize__pest_fall_armyworm", "source_specific", "Close-up/field pest class"),
    ("Rice_and_Maize", "Maize__Insect-pests__03_FAW_symptoms", "maize__pest_faw_symptoms", "source_specific", "Fall armyworm feeding damage symptoms"),
    # Grape
    ("PlantVillage", "Grape___Black_rot", "grape__black_rot", "exact", ""),
    ("PlantDoc", "grape leaf black rot", "grape__black_rot", "exact", ""),
    ("PlantVillage", "Grape___Esca_(Black_Measles)", "grape__esca_black_measles", "source_specific", ""),
    ("PlantVillage", "Grape___Leaf_blight_(Isariopsis_Leaf_Spot)", "grape__leaf_blight_isariopsis", "source_specific", ""),
    ("PlantVillage", "Grape___healthy", "grape__healthy", "exact", ""),
    ("PlantDoc", "grape leaf", "grape__healthy", "high", "is_healthy=True in PlantDoc"),
    # Orange / Peach / Bell Pepper
    ("PlantVillage", "Orange___Haunglongbing_(Citrus_greening)", "orange__huanglongbing_citrus_greening", "source_specific", ""),
    ("PlantVillage", "Peach___Bacterial_spot", "peach__bacterial_spot", "source_specific", ""),
    ("PlantVillage", "Peach___healthy", "peach__healthy", "exact", ""),
    ("PlantDoc", "Peach leaf", "peach__healthy", "high", "is_healthy=True in PlantDoc"),
    ("PlantVillage", "Pepper,_bell___Bacterial_spot", "bell_pepper__bacterial_spot", "high", ""),
    ("PlantDoc", "Bell_pepper leaf spot", "bell_pepper__bacterial_spot", "uncertain", "PlantDoc 'Bell_pepper leaf spot' could include Cercospora/bacterial spot"),
    ("PlantVillage", "Pepper,_bell___healthy", "bell_pepper__healthy", "exact", ""),
    ("PlantDoc", "Bell_pepper leaf", "bell_pepper__healthy", "high", "is_healthy=True in PlantDoc"),
    # Potato
    ("PlantVillage", "Potato___Early_blight", "potato__early_blight", "exact", ""),
    ("PlantDoc", "Potato leaf early blight", "potato__early_blight", "exact", ""),
    ("PlantVillage", "Potato___Late_blight", "potato__late_blight", "exact", ""),
    ("PlantDoc", "Potato leaf late blight", "potato__late_blight", "exact", ""),
    ("PlantVillage", "Potato___healthy", "potato__healthy", "source_specific", "Absent from PlantDoc"),
    # Raspberry / Soybean / Squash / Strawberry
    ("PlantVillage", "Raspberry___healthy", "raspberry__healthy", "exact", ""),
    ("PlantDoc", "Raspberry leaf", "raspberry__healthy", "high", "is_healthy=True in PlantDoc"),
    ("PlantVillage", "Soybean___healthy", "soybean__healthy", "exact", ""),
    ("PlantDoc", "Soyabean leaf", "soybean__healthy", "exact", "Spelling variant 'Soyabean'"),
    ("PlantVillage", "Squash___Powdery_mildew", "squash__powdery_mildew", "exact", ""),
    ("PlantDoc", "Squash Powdery mildew leaf", "squash__powdery_mildew", "exact", ""),
    ("PlantVillage", "Strawberry___Leaf_scorch", "strawberry__leaf_scorch", "source_specific", ""),
    ("PlantVillage", "Strawberry___healthy", "strawberry__healthy", "exact", ""),
    ("PlantDoc", "Strawberry leaf", "strawberry__healthy", "high", "is_healthy=True in PlantDoc"),
    # Tomato
    ("PlantVillage", "Tomato___Bacterial_spot", "tomato__bacterial_spot", "exact", ""),
    ("PlantDoc", "Tomato leaf bacterial spot", "tomato__bacterial_spot", "exact", ""),
    ("PlantVillage", "Tomato___Early_blight", "tomato__early_blight", "exact", ""),
    ("PlantDoc", "Tomato Early blight leaf", "tomato__early_blight", "exact", ""),
    ("PlantVillage", "Tomato___Late_blight", "tomato__late_blight", "exact", ""),
    ("PlantDoc", "Tomato leaf late blight", "tomato__late_blight", "exact", ""),
    ("PlantVillage", "Tomato___Leaf_Mold", "tomato__leaf_mold", "exact", ""),
    ("PlantDoc", "Tomato mold leaf", "tomato__leaf_mold", "exact", ""),
    ("PlantVillage", "Tomato___Septoria_leaf_spot", "tomato__septoria_leaf_spot", "exact", ""),
    ("PlantDoc", "Tomato Septoria leaf spot", "tomato__septoria_leaf_spot", "exact", ""),
    ("PlantVillage", "Tomato___Spider_mites Two-spotted_spider_mite", "tomato__two_spotted_spider_mite", "exact", "PlantDoc has only 2 samples"),
    ("PlantDoc", "Tomato two spotted spider mites leaf", "tomato__two_spotted_spider_mite", "exact", "Only 2 samples (0 in test)"),
    ("PlantVillage", "Tomato___Target_Spot", "tomato__target_spot", "source_specific", ""),
    ("PlantVillage", "Tomato___Tomato_Yellow_Leaf_Curl_Virus", "tomato__yellow_leaf_curl_virus", "exact", ""),
    ("PlantDoc", "Tomato leaf yellow virus", "tomato__yellow_leaf_curl_virus", "high", "Shortened name in PlantDoc"),
    ("PlantVillage", "Tomato___Tomato_mosaic_virus", "tomato__mosaic_virus", "exact", ""),
    ("PlantDoc", "Tomato leaf mosaic virus", "tomato__mosaic_virus", "exact", ""),
    ("PlantVillage", "Tomato___healthy", "tomato__healthy", "exact", ""),
    ("PlantDoc", "Tomato leaf", "tomato__healthy", "high", "is_healthy=True in PlantDoc"),
    # Rice
    ("Rice_and_Maize", "Rice__Disease__01_Bacterial_leaf_blight", "rice__bacterial_leaf_blight", "source_specific", ""),
    ("Rice_and_Maize", "Rice__Disease__02_Brown_spot", "rice__brown_spot", "source_specific", ""),
    ("Rice_and_Maize", "Rice__Disease__03_False_smut", "rice__false_smut", "source_specific", ""),
    ("Rice_and_Maize", "Rice__Disease__04_leaf_sheath_blight", "rice__leaf_sheath_blight", "source_specific", ""),
    ("Rice_and_Maize", "Rice__Healthy__Healthy", "rice__healthy", "source_specific", ""),
    ("Rice_and_Maize", "Rice__Insect-pests__05_Leaf_folder", "rice__pest_leaf_folder", "source_specific", ""),
    ("Rice_and_Maize", "Rice__Insect-pests__06_Rice_skipper", "rice__pest_rice_skipper", "source_specific", ""),
    ("Rice_and_Maize", "Rice__Insect-pests__07_White_stem_borer", "rice__pest_white_stem_borer", "source_specific", ""),
    ("Rice_and_Maize", "Rice__Insect-pests__08_Yellow_stem_borer", "rice__pest_yellow_stem_borer", "source_specific", ""),
]


def plot_plantvillage_classes(pv_color: dict[str, Any], out_path: Path) -> None:
    counts = pd.Series(pv_color["class_counts"]).sort_values(ascending=True)
    fig, ax = plt.subplots(figsize=(12, 11))
    colors = ["#2e8b57" if "healthy" in k.lower() else "#c0392b" for k in counts.index]
    counts.plot(kind="barh", ax=ax, color=colors)
    ax.set_title("PlantVillage (raw/color) Class Distribution (38 classes, n=54,305)", fontsize=13, fontweight="bold")
    ax.set_xlabel("Number of Images")
    for i, v in enumerate(counts.values):
        ax.text(v + 40, i, str(v), va="center", fontsize=8)
    ax.set_xlim(0, counts.max() * 1.12)
    plt.tight_layout()
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def plot_plantdoc_classes(pd_summary: dict[str, Any], out_path: Path) -> None:
    by_split = pd.DataFrame(pd_summary["class_by_split"]).T.fillna(0).astype(int)
    by_split["total"] = by_split.sum(axis=1)
    by_split = by_split.sort_values("total", ascending=True)
    fig, ax = plt.subplots(figsize=(11, 9))
    y = np.arange(len(by_split))
    train_vals = by_split.get("train", pd.Series(0, index=by_split.index)).values
    test_vals = by_split.get("test", pd.Series(0, index=by_split.index)).values
    ax.barh(y, train_vals, label="train", color="#2980b9")
    ax.barh(y, test_vals, left=train_vals, label="test", color="#e67e22")
    ax.set_yticks(y)
    ax.set_yticklabels(by_split.index, fontsize=9)
    ax.set_xlabel("Number of Images")
    ax.set_title("PlantDoc Class Distribution by Existing Split (28 classes, n=2,578)", fontsize=13, fontweight="bold")
    for i, (tr, te) in enumerate(zip(train_vals, test_vals)):
        ax.text(tr + te + 2, i, f"{tr+te} ({tr}/{te})", va="center", fontsize=8)
    ax.set_xlim(0, (train_vals + test_vals).max() * 1.18)
    ax.legend()
    plt.tight_layout()
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def plot_rice_maize_classes(rm_summary: dict[str, Any], out_path: Path) -> None:
    counts = pd.Series(rm_summary["class_counts"]).sort_values(ascending=True)
    fig, ax = plt.subplots(figsize=(10, 6.5))
    colors = [
        "#27ae60" if "Healthy" in k else ("#8e44ad" if "Insect-pests" in k else "#d35400")
        for k in counts.index
    ]
    counts.plot(kind="barh", ax=ax, color=colors)
    ax.set_title("Rice & Maize Dataset Class Distribution (17 classes, n=852)", fontsize=13, fontweight="bold")
    ax.set_xlabel("Number of Images")
    for i, v in enumerate(counts.values):
        ax.text(v + 0.8, i, str(v), va="center", fontsize=9)
    ax.set_xlim(0, counts.max() * 1.15)
    plt.tight_layout()
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def plot_eotg_distributions(eotg_ann: dict[str, Any], out_path: Path) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(13, 9))

    # 1. Crop name
    crops = pd.Series(eotg_ann["metadata_distributions"]["crop_name_counts"]).sort_values(ascending=True)
    crops.plot(kind="barh", ax=axes[0, 0], color="#16a085")
    axes[0, 0].set_title("EotG Crop Distribution (n=28,077)")
    for i, v in enumerate(crops.values):
        axes[0, 0].text(v + 200, i, str(v), va="center", fontsize=8)
    axes[0, 0].set_xlim(0, crops.max() * 1.18)

    # 2. Manual damage
    dmg = pd.Series(eotg_ann["manual_labels"]["damage_counts"]).sort_values(ascending=True)
    dmg_colors = ["#95a5a6" if k == "<MISSING>" else ("#2ecc71" if k == "G" else "#e74c3c") for k in dmg.index]
    dmg.plot(kind="barh", ax=axes[0, 1], color=dmg_colors)
    axes[0, 1].set_title("EotG Manual Damage Label Counts")
    for i, v in enumerate(dmg.values):
        axes[0, 1].text(v + 120, i, str(v), va="center", fontsize=8)
    axes[0, 1].set_xlim(0, dmg.max() * 1.18)

    # 3. Manual growth_stage
    gs = pd.Series(eotg_ann["manual_labels"]["growth_stage_counts"]).sort_values(ascending=True)
    gs_colors = ["#95a5a6" if k == "<MISSING>" else "#3498db" for k in gs.index]
    gs.plot(kind="barh", ax=axes[1, 0], color=gs_colors)
    axes[1, 0].set_title("EotG Manual Growth Stage Counts")
    for i, v in enumerate(gs.values):
        axes[1, 0].text(v + 120, i, str(v), va="center", fontsize=8)
    axes[1, 0].set_xlim(0, gs.max() * 1.18)

    # 4. Manual extent
    ext = pd.Series(eotg_ann["manual_labels"]["extent_counts"])
    order = ["0.0", "10.0", "20.0", "30.0", "40.0", "50.0", "60.0", "70.0", "80.0", "90.0", "100.0", "<MISSING>"]
    ext = ext.reindex([o for o in order if o in ext.index])
    ext_colors = ["#95a5a6" if k == "<MISSING>" else "#f39c12" for k in ext.index]
    ext.plot(kind="bar", ax=axes[1, 1], color=ext_colors)
    axes[1, 1].set_title("EotG Manual Damage Extent Distribution")
    axes[1, 1].tick_params(axis="x", rotation=45)

    plt.suptitle("Eyes on the Ground (EotG) Annotation Distributions", fontsize=14, fontweight="bold")
    plt.tight_layout()
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def plot_dataset_size_comparison(insp: dict[str, Any], out_path: Path) -> None:
    rows = [
        ("PlantVillage (raw/color)", insp["plantvillage"]["variants"]["color"]["valid_images"], 38),
        ("PlantVillage (grayscale)", insp["plantvillage"]["variants"]["grayscale"]["valid_images"], 38),
        ("PlantVillage (segmented)", insp["plantvillage"]["variants"]["segmented"]["valid_images"], 38),
        ("EotG (images)", insp["eotg"]["valid_images"], 8),
        ("PlantDoc (parquet)", insp["plantdoc"]["valid_images"], 28),
        ("Rice & Maize", insp["rice_and_maize"]["valid_images"], 17),
    ]
    df = pd.DataFrame(rows, columns=["Dataset", "Images", "Classes"])
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))

    sns.barplot(data=df, y="Dataset", x="Images", ax=axes[0], palette="viridis", hue="Dataset", legend=False)
    axes[0].set_title("Dataset Size Comparison (Total Valid Images)")
    for i, v in enumerate(df["Images"]):
        axes[0].text(v + 700, i, f"{v:,}", va="center", fontsize=9)
    axes[0].set_xlim(0, df["Images"].max() * 1.18)

    df_cls = df[df["Dataset"].isin(["PlantVillage (raw/color)", "PlantDoc (parquet)", "Rice & Maize", "EotG (images)"])]
    sns.barplot(data=df_cls, y="Dataset", x="Classes", ax=axes[1], palette="magma", hue="Dataset", legend=False)
    axes[1].set_title("Class Count Comparison (EotG = 8 manual damage codes)")
    for i, v in enumerate(df_cls["Classes"]):
        axes[1].text(v + 0.6, i, str(v), va="center", fontsize=9)
    axes[1].set_xlim(0, df_cls["Classes"].max() * 1.18)

    plt.tight_layout()
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def plot_dimensions_distribution(paths: DatasetPaths, out_path: Path) -> None:
    pv_df = pd.read_parquet(paths.reports_dir / "plantvillage_color_manifest.parquet", columns=["width", "height", "valid"])
    pd_df = pd.read_parquet(paths.reports_dir / "plantdoc_manifest.parquet", columns=["width", "height", "valid"])
    rm_df = pd.read_parquet(paths.reports_dir / "rice_maize_manifest.parquet", columns=["width", "height", "valid"])
    eo_df = pd.read_parquet(paths.reports_dir / "eotg_images_manifest.parquet", columns=["width", "height", "valid"])

    frames = []
    for name, df in [("PlantVillage (color)", pv_df), ("PlantDoc", pd_df), ("Rice & Maize", rm_df), ("EotG", eo_df)]:
        v = df[df["valid"]].copy()
        v["dataset"] = name
        frames.append(v[["dataset", "width", "height"]])
    all_df = pd.concat(frames, ignore_index=True)

    fig, axes = plt.subplots(1, 2, figsize=(13, 5.5))
    sns.boxplot(data=all_df, x="dataset", y="width", ax=axes[0], showfliers=False)
    axes[0].set_title("Image Width Distribution (outliers hidden)")
    axes[0].tick_params(axis="x", rotation=15)

    sns.boxplot(data=all_df, x="dataset", y="height", ax=axes[1], showfliers=False)
    axes[1].set_title("Image Height Distribution (outliers hidden)")
    axes[1].tick_params(axis="x", rotation=15)

    plt.suptitle("Image Dimension Comparison Across Datasets", fontsize=13, fontweight="bold")
    plt.tight_layout()
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def plot_eotg_missing_and_quality(eotg_ann: dict[str, Any], dup_summary: dict[str, Any], out_path_miss: Path, out_path_dup: Path) -> None:
    # Missingness bar chart
    total = eotg_ann["total_annotation_files"]
    ml_sum = eotg_ann["ml_generated_labels"]["summary"]
    fields = [
        ("damage (manual)", eotg_ann["manual_labels"]["damage_present_count"], eotg_ann["manual_labels"]["damage_missing_count"]),
        ("extent (manual)", eotg_ann["manual_labels"]["extent_present_count"], eotg_ann["manual_labels"]["extent_missing_count"]),
        ("growth_stage (manual)", eotg_ann["manual_labels"]["growth_stage_present_count"], eotg_ann["manual_labels"]["growth_stage_missing_count"]),
        ("drought_probability (ML)", ml_sum["drought_probability"]["non_null_count"], ml_sum["drought_probability"]["missing_count"]),
        ("disturbance_weeds (ML)", ml_sum["disturbance_weeds"]["non_null_count"], ml_sum["disturbance_weeds"]["missing_count"]),
        ("growth_vegetative (ML)", ml_sum["growth_vegetative"]["non_null_count"], ml_sum["growth_vegetative"]["missing_count"]),
    ]
    mdf = pd.DataFrame(fields, columns=["Field", "Present", "Missing"])
    fig, ax = plt.subplots(figsize=(10, 5))
    y = np.arange(len(mdf))
    ax.barh(y, mdf["Present"], label="Present", color="#27ae60")
    ax.barh(y, mdf["Missing"], left=mdf["Present"], label="Missing", color="#e74c3c")
    ax.set_yticks(y)
    ax.set_yticklabels(mdf["Field"])
    ax.set_xlabel(f"Annotation Records (Total = {total:,})")
    ax.set_title("EotG Present vs Missing Annotations (Manual vs ML-Generated)", fontsize=12, fontweight="bold")
    for i, (p, m) in enumerate(zip(mdf["Present"], mdf["Missing"])):
        ax.text(p / 2, i, f"{p:,} ({p/total*100:.1f}%)", va="center", ha="center", color="white", fontsize=8, fontweight="bold")
        if m > 0:
            ax.text(p + m / 2, i, f"{m:,}", va="center", ha="center", color="white", fontsize=8, fontweight="bold")
    ax.legend()
    plt.tight_layout()
    fig.savefig(out_path_miss, dpi=180)
    plt.close(fig)

    # Duplicate summary chart
    dup_rows = []
    for k, label in [
        ("plantvillage_color", "PlantVillage (color)"),
        ("plantdoc", "PlantDoc"),
        ("rice_and_maize", "Rice & Maize"),
        ("eotg", "EotG"),
    ]:
        d = dup_summary[k]
        dup_rows.append(
            {
                "Dataset": label,
                "Exact Extra Copies": d["exact_duplicate_extra_files"],
                "Near-Dup Pairs (dHash<=3)": d["near_duplicate_non_exact_pairs"],
            }
        )
    ddf = pd.DataFrame(dup_rows).melt(id_vars="Dataset", var_name="Type", value_name="Count")
    fig, ax = plt.subplots(figsize=(10, 5))
    sns.barplot(data=ddf, x="Dataset", y="Count", hue="Type", ax=ax)
    ax.set_title("Exact Duplicate Extra Copies & Near-Duplicate Pairs Detected", fontsize=12, fontweight="bold")
    for container in ax.containers:
        ax.bar_label(container, fontsize=8)
    plt.tight_layout()
    fig.savefig(out_path_dup, dpi=180)
    plt.close(fig)


def build_markdown_report(
    insp: dict[str, Any],
    eotg_ann: dict[str, Any],
    dup: dict[str, Any],
    paths: DatasetPaths,
) -> str:
    pv_c = insp["plantvillage"]["variants"]["color"]
    pv_g = insp["plantvillage"]["variants"]["grayscale"]
    pv_s = insp["plantvillage"]["variants"]["segmented"]
    pd_s = insp["plantdoc"]
    rm_s = insp["rice_and_maize"]
    eo_s = insp["eotg"]

    lines: list[str] = []
    lines.append("# AgriClaim AI – Comprehensive Dataset Inspection & Quality Report")
    lines.append("")
    lines.append(f"**Original Datasets Root:** `{paths.original_root}` (untouched, read-only)")
    lines.append("")

    # 1 & 2. Summary table
    lines.append("## 1. Total Images & Class Counts Overview")
    lines.append("")
    lines.append("| Dataset | Variant / Source | Total Records | Valid Images | Corrupted | Classes | Existing Split |")
    lines.append("|---|---|---:|---:|---:|---:|---|")
    lines.append(f"| PlantVillage | `raw/color` (Primary) | {pv_c['total_records']:,} | {pv_c['valid_images']:,} | {pv_c['corrupted_or_unreadable']} | {pv_c['imbalance']['num_classes']} | None |")
    lines.append(f"| PlantVillage | `raw/grayscale` (Separate) | {pv_g['total_records']:,} | {pv_g['valid_images']:,} | {pv_g['corrupted_or_unreadable']} | {pv_g['imbalance']['num_classes']} | None |")
    lines.append(f"| PlantVillage | `raw/segmented` (Separate) | {pv_s['total_records']:,} | {pv_s['valid_images']:,} | {pv_s['corrupted_or_unreadable']} | {pv_s['imbalance']['num_classes']} | None |")
    lines.append(f"| PlantDoc | 2 Parquet shards | {pd_s['total_records']:,} | {pd_s['valid_images']:,} | {pd_s['corrupted_or_unreadable']} | {pd_s['imbalance']['num_classes']} | `split` col (`train`: {pd_s['splits']['train']:,}, `test`: {pd_s['splits']['test']:,}) |")
    lines.append(f"| Rice & Maize | `Rice/` + `Maize/` dirs | {rm_s['total_records']:,} | {rm_s['valid_images']:,} | {rm_s['corrupted_or_unreadable']} | {rm_s['imbalance']['num_classes']} | None |")
    lines.append(f"| Eyes on the Ground | `images/` + `labels/` | {eo_s['total_records']:,} | {eo_s['valid_images']:,} | {eo_s['corrupted_or_unreadable']} | 8 manual damage codes / 4 growth stages / 4 crops | None (grouped by farmer/site) |")
    lines.append("")

    # 3. Samples per class
    lines.append("## 2. Dataset-Wise Class Distributions")
    lines.append("")
    lines.append("### 2.1 PlantVillage (`raw/color` — 38 Classes)")
    lines.append("Note: `raw/grayscale` has identical counts (54,305); `raw/segmented` has 54,306 (+1 in `Grape___Esca_(Black_Measles)` = 1,384).")
    lines.append("")
    lines.append("| Class | Images |")
    lines.append("|---|---:|")
    for cls, cnt in pv_c["class_counts"].items():
        lines.append(f"| `{cls}` | {cnt:,} |")
    lines.append("")

    lines.append("### 2.2 PlantDoc (Parquet Shards — 28 Classes across 13 Hosts)")
    lines.append("Note: Neither `train/` nor `test/` image directories exist on disk; images and `split` labels live inside `train-00000-of-00002.parquet` and `train-00001-of-00002.parquet`.")
    lines.append("")
    lines.append("| Class | `train` | `test` | Total |")
    lines.append("|---|---:|---:|---:|")
    for cls, sp in sorted(pd_s["class_by_split"].items()):
        tr = sp.get("train", 0)
        te = sp.get("test", 0)
        lines.append(f"| `{cls}` | {tr} | {te} | {tr + te} |")
    lines.append("")
    lines.append(f"**PlantDoc Existing Split Assessment:** Usable with caveats — `classes_in_both_splits = {pd_s['classes_in_both_splits']}/28`. **`Tomato two spotted spider mites leaf`** has **2 samples in `train` and 0 in `test`**, and several test classes have only 4–8 images. Cross-split duplicates are checked in Section 5.")
    lines.append("")

    lines.append("### 2.3 Rice and Maize (17 Classes: 9 Rice, 8 Maize)")
    lines.append("")
    lines.append("| Class | Crop | Category | Images |")
    lines.append("|---|---|---|---:|")
    for cls, cnt in rm_s["class_counts"].items():
        crop, cat, leaf = cls.split("__", 2)
        lines.append(f"| `{leaf}` | {crop} | {cat} | {cnt} |")
    lines.append("")

    # 4. Dimensions and formats
    lines.append("## 3. Image Dimensions, Formats, and Color Modes")
    lines.append("")
    lines.append("| Dataset | Formats | Color Modes | Width Range (Median) | Height Range (Median) |")
    lines.append("|---|---|---|---|---|")
    for name, d in [
        ("PlantVillage (`raw/color`)", pv_c),
        ("PlantVillage (`raw/grayscale`)", pv_g),
        ("PlantVillage (`raw/segmented`)", pv_s),
        ("PlantDoc", pd_s),
        ("Rice & Maize", rm_s),
        ("EotG (`images/`)", eo_s),
    ]:
        dims = d["dimensions"]
        lines.append(
            f"| {name} | `{d['formats']}` | `{d['modes']}` | "
            f"{dims['width_min']}–{dims['width_max']} ({dims['width_median']:.0f}) | "
            f"{dims['height_min']}–{dims['height_max']} ({dims['height_median']:.0f}) |"
        )
    lines.append("")
    lines.append("**Key Format Observations:**")
    lines.append("- PlantVillage `raw/color` contains 1 PNG RGBA image alongside 54,304 RGB JPEGs.")
    lines.append("- PlantDoc contains mixed modes (`RGB`: 2,567, `CMYK`: 5, `RGBA`: 5, `L`: 1) and 2 `MPO` multi-picture JPEGs — must be converted to standard 3-channel `RGB` during preprocessing.")
    lines.append("- Rice & Maize contains 50 `MPO` multi-picture JPEGs (with `.jpg` extensions) and very high-resolution images (up to 6944×9248) requiring resizing/re-encoding to clean RGB JPEG.")
    lines.append("")

    # 5. Corrupted & Missing
    lines.append("## 4. Corrupted, Missing, or Unreadable Images")
    lines.append("")
    lines.append("- **PlantVillage (`color`, `grayscale`, `segmented`)**: 0 corrupted/unreadable images.")
    lines.append("- **PlantDoc**: 0 corrupted/unreadable image byte streams.")
    lines.append("- **Rice & Maize**: 0 corrupted/unreadable images.")
    lines.append("- **Eyes on the Ground (`images/`)**: 0 corrupted/unreadable images.")
    lines.append("")

    # 6. Duplicates
    lines.append("## 5. Duplicate & Near-Duplicate Detection")
    lines.append("")
    lines.append("| Dataset | Hashed Images | Exact SHA-256 Groups | Exact Extra Copies | Cross-Label Exact Groups | Cross-Split Exact Groups | Near-Dup Pairs (dHash ≤ 3) | Cross-Label Near-Dups | Cross-Split Near-Dups |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for k, label in [
        ("plantvillage_color", "PlantVillage (`raw/color`)"),
        ("plantdoc", "PlantDoc"),
        ("rice_and_maize", "Rice & Maize"),
        ("eotg", "EotG (`images/`)"),
    ]:
        d = dup[k]
        lines.append(
            f"| {label} | {d['hashed_images']:,} | {d['exact_duplicate_groups']:,} | "
            f"{d['exact_duplicate_extra_files']:,} | {d['exact_cross_label_groups']:,} | "
            f"{d['exact_cross_split_groups']:,} | {d['near_duplicate_non_exact_pairs']:,} | "
            f"{d['near_duplicate_cross_label_pairs']:,} | {d['near_duplicate_cross_split_pairs']:,} |"
        )
    lines.append("")

    # 7. Class Imbalance
    lines.append("## 6. Class Imbalance Analysis")
    lines.append("")
    lines.append("- **PlantVillage (`raw/color`)**: Severe imbalance (**36.23×** ratio). Min = 152 (`Potato___healthy`), Max = 5,507 (`Orange___Haunglongbing_(Citrus_greening)`), Median = 1,092.5.")
    lines.append("- **PlantDoc**: Severe imbalance (**96.0×** ratio). Min = 2 (`Tomato two spotted spider mites leaf`), Max = 192 (`Corn leaf blight`), Median = 91.0.")
    lines.append("- **Rice & Maize**: Nearly balanced (**1.04×** ratio). 16 classes have 50 images; 1 class (`07_White_stem_borer`) has 52 images.")
    lines.append("- **EotG Manual Damage**: Severe imbalance across 8 categories (`G`: 8,993, `WD`: 7,933, `DR`: 3,949 vs `ND`: 327, `PS`: 186, `DS`: 134, `WN`: 17, `FD`: 3 — ratio **2,997.7×** excluding `<MISSING>`).")
    lines.append("")

    # 8 & 9. EotG Annotations & Matching
    ml = eotg_ann["manual_labels"]
    mt = eotg_ann["matching"]
    gr = eotg_ann["grouping_and_repeats"]
    lines.append("## 7. Eyes on the Ground (EotG) Annotation & Matching Analysis")
    lines.append("")
    lines.append(f"- **Image–Annotation Matching:** {mt['matched_exact']:,} / {eotg_ann['total_annotation_files']:,} JSON annotations match `images/` and `thumbs/` 1:1 (`0` unmatched annotations, `0` unmatched images, `0` parse errors).")
    lines.append(f"- **Field / Repeat Structure:** {gr['unique_farmers']:,} unique farmers, {gr['unique_sites']:,} unique sites; {gr['initial_images_count']:,} initial photos and {gr['repeat_images_count']:,} repeat photos. Splits MUST be grouped by `farmer_unique_id` / `site_id` to prevent temporal/field data leakage.")
    lines.append(f"- **Manual Labels (`damage`, `extent`, `growth_stage`):** Present on **{ml['damage_present_count']:,}** ({100 - ml['damage_missing_pct']:.2f}%) records; missing on **{ml['damage_missing_count']:,}** ({ml['damage_missing_pct']:.2f}%) records (all 3 manual fields co-occur identically).")
    lines.append(f"- **ML-Generated Labels (`drought_*`, `growth_*`, `disturbance_*`):** Present on **25,369** (90.36%) records; missing on **2,708** (9.64%) records. Note: `drought_extent` contains noisy negative/out-of-bounds values (`min = -2.0`, `max = 113.0`), confirming these are uncalibrated ML predictions, NOT ground-truth labels.")
    lines.append(f"- **Ancillary Data (`arc`, `era5`, `sentinel`, `tamsat`):** 7,040 zip archives per source covering all 5,964 unique `(farmer_unique_id, site_id)` pairs present in the photo annotations (`0` missing ancillary pairs).")
    lines.append("")
    lines.append("### 7.1 EotG Manual Damage Categories & Code Verification")
    lines.append("Local `README.md` lists manual field names (`damage`, `extent`, `growth_stage`) without defining the short codes. Verified definitions from CGIAR Eyes on the Ground / Zindi Picture-Based Insurance documentation:")
    lines.append("")
    lines.append("| Code | Documented Meaning | Count | % of Labeled (n=21,542) | % of Total (n=28,077) |")
    lines.append("|---|---|---:|---:|---:|")
    for code, cnt in ml["damage_counts"].items():
        meaning = "Missing / Unlabeled" if code == "<MISSING>" else DAMAGE_CODE_DOCS.get(code, "Undocumented")
        pct_lbl = f"{cnt / ml['damage_present_count'] * 100:.2f}%" if code != "<MISSING>" else "—"
        lines.append(f"| `{code}` | {meaning} | {cnt:,} | {pct_lbl} | {cnt / eotg_ann['total_annotation_files'] * 100:.2f}% |")
    lines.append("")
    lines.append("### 7.2 EotG Manual Growth Stage & Extent")
    lines.append("- **Manual `growth_stage`**: `V` (Vegetative): 8,611 | `F` (Flowering): 6,069 | `M` (Maturity): 5,783 | `S` (Sowing): 1,079 | `<MISSING>`: 6,535.")
    lines.append("- **Manual `extent`**: Discrete 10% increments from `0` to `100` (`0`: 8,984, `10`: 4,475, `20`: 2,718, `30`: 1,856, `40`: 1,364, `50`: 678, `60`: 491, `70`: 256, `80`: 359, `90`: 357, `100`: 4). Notice 8,908 / 8,993 `G` (Good) records have `extent == 0`.")
    lines.append("- **Crop Coverage**: `maize` (25,369), `sorghum` (1,718), `green gram` (975), `soybean` (15).")
    lines.append("")

    # 10. Suitability & Unified Mapping
    lines.append("## 8. ML Objective Suitability & Unified Disease Class Mapping")
    lines.append("")
    lines.append("### Model A: Crop Disease Classification")
    lines.append("- **PlantVillage (`raw/color`)**: Best for high-sample pretraining / controlled lab baseline (54,305 images, 38 classes). Caveat: uniform lab backgrounds cause domain shift in real fields; keep `grayscale` and `segmented` separate.")
    lines.append("- **PlantDoc**: Crucial for real-world leaf disease generalization (2,578 field/web images, 28 classes, 13 overlapping crops with PlantVillage), but small sample size and `Tomato two spotted spider mites leaf` has only 2 samples. **Do not blindly pool with PlantVillage without domain-aware weighting/stratification**, and watch for uncertain mappings (`Corn leaf blight`, `Corn rust leaf`, `Apple rust leaf`, `Bell_pepper leaf spot`).")
    lines.append("- **Rice & Maize**: Essential for **Rice** (absent from PlantVillage & PlantDoc) and **Maize** field diseases + insect pests (852 high-res field photos, 17 balanced classes). Requires creating a stratified train/val/test split (e.g., 70/15/15).")
    lines.append("")
    lines.append("#### Proposed Unified Disease Mapping (Uncertain Mappings Flagged)")
    lines.append("")
    lines.append("| Source | Original Class | Unified Class | Confidence | Notes |")
    lines.append("|---|---|---|---|---|")
    for src, orig, uni, conf, note in UNIFIED_MODEL_A_MAPPING:
        lines.append(f"| {src} | `{orig}` | `{uni}` | **{conf}** | {note} |")
    lines.append("")

    lines.append("### Model B: Crop Damage Assessment (Primary: EotG)")
    lines.append("- **Damage Type Classification**: Supported for major classes on the **21,542** manually labeled records (`G`: 8,993, `WD`: 7,933, `DR`: 3,949, `ND`: 327, `PS`: 186, `DS`: 134). Rare classes `WN` (17) and `FD` (3) have too few samples for reliable standalone generalization and should either be excluded from standalone evaluation or grouped into an `OTHER_DAMAGE` / flagged tail.")
    lines.append("- **Damage Extent Estimation**: Supported on **21,542** manual `extent` records (0–100 in steps of 10). Recommended as ordinal regression / binned severity (`0%`, `10–20%`, `30–50%`, `60–100%`) alongside `extent` regression.")
    lines.append("- **Crop Growth-Stage Classification**: Strongly supported on **21,542** manual `growth_stage` labels (`S`: 1,079, `V`: 8,611, `F`: 6,069, `M`: 5,783).")
    lines.append("- **Strict Separation Rule**: Never mix ML-generated `drought_probability`, `drought_extent`, or `disturbance_*` into manual ground-truth labels.")
    lines.append("")

    lines.append("### Model C: Crop Condition Analysis (Primary: EotG)")
    lines.append("- **Crop Growth Stage (`S/V/F/M`)**: **Reliable manual ground truth** available (21,542 samples).")
    lines.append("- **Weed Disturbance & Drought Disturbance**: Manual `damage` provides ground-truth labels (`WD`: 7,933, `DR`: 3,949, vs `G`: 8,993). ML-generated `disturbance_weeds` and `disturbance_drought` (25,369 records) are **machine-generated proxies only** (treat separately as weak supervision / ancillary comparison).")
    lines.append("- **Nutrient Deficiency**: Manual `damage == 'ND'` has **327** labeled samples (small minority class, viable with class weighting/focal loss); ML `disturbance_nutrient_deficit` is heavily skewed near 0 (median 0.0005, only 296 argmax predictions).")
    lines.append("")
    lines.append("## 9. Unresolved Issues & Missing Information")
    lines.append("")
    lines.append("1. **EotG Local Codebook Missing**: `README.md` does not define short `damage` codes (`G`, `WD`, `DR`, `ND`, `PS`, `DS`, `WN`, `FD`), `growth_stage` codes (`S`, `V`, `F`, `M`), or `extent` units; definitions were verified via external CGIAR EotG / Zindi PBI documentation.")
    lines.append("2. **EotG Documentation vs Data Discrepancies**: `README.md` references `disturbance_weed` (singular) and Sentinel-2 bands, whereas JSON labels use `disturbance_weeds` (plural) and `ancillary_data/sentinel/` sample zip contains `COPERNICUS/S1_GRD` (`VH`, `VV`).")
    lines.append("3. **EotG Unlabeled & Noisy ML Records**: 6,535 EotG images (23.28%) lack manual labels (`damage`, `extent`, `growth_stage`), and ML `drought_extent` has out-of-range values (`-2.0` to `113.0`).")
    lines.append("4. **EotG Rare Tail Classes**: `FD` (3 samples) and `WN` (17 samples) are too scarce for standalone supervised test evaluation.")
    lines.append("5. **PlantDoc Data Leakage & Label Noise**: 11 exact SHA-256 duplicates cross `train`/`test` (9 with conflicting labels), 4 near-duplicates cross `train`/`test`, and `Tomato two spotted spider mites leaf` has only 2 train samples and 0 test samples.")
    lines.append("6. **Cross-Dataset Taxonomic Ambiguity**: PlantDoc labels such as `Corn leaf blight`, `Corn rust leaf`, `Apple rust leaf`, and `Bell_pepper leaf spot` lack pathogen-species specificity compared to PlantVillage and Rice & Maize.")
    lines.append("7. **PlantVillage Specimen Augmentation Variants & Segmented Mismatch**: `raw/color` contains 2,547 `copy`/`flip`/`rot`/`deg` filenames requiring specimen-grouped splitting; `raw/segmented` has 1 extra file (`Grape___Esca_(Black_Measles)` = 1,384 vs 1,383) and 4 non-256×256 images.")
    lines.append("8. **Rice & Maize Sample Size & Format**: Only ~50 images per class (852 total, no predefined split) and 50 `MPO` multi-picture JPEGs requiring RGB JPEG standardization.")
    lines.append("")
    return "\n".join(lines)


def generate_all_reports(paths: DatasetPaths) -> None:
    insp = json.loads((paths.reports_dir / "inspection_summary.json").read_text(encoding="utf-8"))
    eotg_ann = json.loads((paths.reports_dir / "eotg_annotation_analysis.json").read_text(encoding="utf-8"))
    dup = json.loads((paths.image_quality_dir / "duplicates_summary.json").read_text(encoding="utf-8"))

    # Generate PNG charts
    logger.info("Generating class distribution charts...")
    plot_plantvillage_classes(insp["plantvillage"]["variants"]["color"], paths.class_dist_dir / "plantvillage_color_class_distribution.png")
    plot_plantdoc_classes(insp["plantdoc"], paths.class_dist_dir / "plantdoc_class_distribution.png")
    plot_rice_maize_classes(insp["rice_and_maize"], paths.class_dist_dir / "rice_maize_class_distribution.png")
    plot_eotg_distributions(eotg_ann, paths.class_dist_dir / "eotg_labels_distribution.png")

    logger.info("Generating image quality & missingness charts...")
    plot_dataset_size_comparison(insp, paths.image_quality_dir / "dataset_size_comparison.png")
    plot_dimensions_distribution(paths, paths.image_quality_dir / "image_dimensions_distribution.png")
    plot_eotg_missing_and_quality(
        eotg_ann,
        dup,
        paths.image_quality_dir / "eotg_missing_annotations.png",
        paths.image_quality_dir / "duplicates_and_format_quality.png",
    )

    # Save unified dataset_summary.json
    unified_json = {
        "inspection": insp,
        "eotg_annotations": eotg_ann,
        "duplicates": dup,
        "unified_model_a_mapping": [
            {
                "source_dataset": s,
                "original_class": o,
                "unified_class": u,
                "mapping_confidence": c,
                "notes": n,
            }
            for s, o, u, c, n in UNIFIED_MODEL_A_MAPPING
        ],
    }
    summary_json_path = paths.reports_dir / "dataset_summary.json"
    summary_json_path.write_text(json.dumps(unified_json, indent=2), encoding="utf-8")

    # Save dataset_summary.md
    md_text = build_markdown_report(insp, eotg_ann, dup, paths)
    summary_md_path = paths.reports_dir / "dataset_summary.md"
    summary_md_path.write_text(md_text, encoding="utf-8")
    logger.info("Generated %s and %s", summary_md_path, summary_json_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate dataset quality reports and charts.")
    parser.add_argument("--original-root", type=str, default=None, help="Root folder containing original datasets")
    parser.add_argument("--agriclaim-root", type=str, default=None, help="Root AgriClaim-AI output folder")
    args = parser.parse_args()

    paths = get_paths(args.original_root, args.agriclaim_root)
    generate_all_reports(paths)


if __name__ == "__main__":
    main()
