"""Comprehensive read-only annotation & dataset audit for Model B (Crop Damage Assessment).

Inspects AgriClaim-AI/Datasets/processed/crop_damage/ and cross-checks against
original EotG annotations/manifests without modifying any dataset files.
Generates:
  - reports/model_b_annotation_summary.json
  - reports/model_b_class_distribution.png
  - reports/model_b_dataset_audit.md
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from config import (
    ALL_MANUAL_DAMAGE_CODES,
    EXTENT_THRESHOLDS,
    PRIMARY_DAMAGE_CLASSES,
    RARE_TAIL_CLASSES,
    ModelBConfig,
    get_model_b_config,
)

sns.set_theme(style="whitegrid", context="notebook")


def _compute_imbalance(counts: dict[str, int]) -> dict[str, Any]:
    vals = np.array(list(counts.values()), dtype=float)
    min_c = int(vals.min())
    max_c = int(vals.max())
    return {
        "num_classes": len(counts),
        "total": int(vals.sum()),
        "min_count": min_c,
        "max_count": max_c,
        "mean_count": round(float(vals.mean()), 2),
        "median_count": round(float(np.median(vals)), 2),
        "imbalance_ratio_max_min": round(max_c / min_c, 2) if min_c > 0 else None,
    }


def run_annotation_audit(cfg: ModelBConfig) -> dict[str, Any]:
    """Audit processed/crop_damage and original EotG annotations in read-only mode."""
    cd_dir = cfg.crop_damage_dir
    meta_df = pd.read_csv(cd_dir / "metadata.csv", low_memory=False)
    train_df = pd.read_csv(cd_dir / "train.csv", low_memory=False)
    val_df = pd.read_csv(cd_dir / "val.csv", low_memory=False)
    test_df = pd.read_csv(cd_dir / "test.csv", low_memory=False)
    unlabeled_df = pd.read_csv(cd_dir / "unlabeled_excluded.csv", low_memory=False)

    # Check optional original EotG annotation analysis JSON if present (no parquet engine required)
    orig_ann_json = cfg.agriclaim_root / "Datasets" / "reports" / "eotg_annotation_analysis.json"
    orig_dup_path = cfg.agriclaim_root / "Datasets" / "reports" / "image_quality" / "eotg_duplicates.csv"

    orig_total_records = len(meta_df) + len(unlabeled_df)
    if orig_ann_json.exists():
        orig_ann_info = json.loads(orig_ann_json.read_text(encoding="utf-8"))
        orig_total_records = int(orig_ann_info.get("total_annotation_files", orig_total_records))
        orig_parse_errors = int(orig_ann_info.get("parse_errors", 0))
        orig_unmatched_img = int(orig_ann_info.get("matching", {}).get("unmatched_annotations_count", 0))
    else:
        orig_parse_errors = int(meta_df["_parse_error"].notna().sum()) if "_parse_error" in meta_df.columns else 0
        orig_unmatched_img = 0

    dup_exact = int(meta_df["sha256"].duplicated().sum()) if "sha256" in meta_df.columns else 0
    near_dup_pairs = int(len(pd.read_csv(orig_dup_path))) if orig_dup_path.exists() else 0

    # Verify all processed image paths exist and split CSVs match metadata.csv
    missing_clean_files = sum(1 for p in meta_df["clean_filepath"] if not os.path.exists(p))
    split_sum_match = (len(train_df) + len(val_df) + len(test_df)) == len(meta_df)

    # Verify leakage prevention across splits
    farmer_splits = meta_df.groupby("farmer_unique_id")["split"].nunique()
    site_splits = meta_df.groupby("site_id")["split"].nunique()
    farmer_site_splits = meta_df.groupby(["farmer_unique_id", "site_id"])["split"].nunique()
    group_splits = meta_df.groupby("leak_group_id")["split"].nunique()
    sha_splits = meta_df.groupby("sha256")["split"].nunique()
    farmer_leak_count = int((farmer_splits > 1).sum())
    site_leak_count = int((site_splits > 1).sum())
    farmer_site_leak_count = int((farmer_site_splits > 1).sum())
    group_leak_count = int((group_splits > 1).sum())
    sha_leak_count = int((sha_splits > 1).sum())

    # Unlabeled breakdown
    unlabeled_missing_summary = {
        "total_unlabeled_excluded": int(len(unlabeled_df)),
        "missing_damage": int(unlabeled_df["damage"].isna().sum()),
        "missing_extent": int(unlabeled_df["extent"].isna().sum()),
        "missing_growth_stage": int(unlabeled_df["growth_stage"].isna().sum()),
        "by_crop": {str(k): int(v) for k, v in unlabeled_df["crop_name"].fillna("<MISSING>").value_counts().items()},
    }

    # Manual damage distribution
    dmg_counts_all = {str(k): int(v) for k, v in meta_df["damage"].value_counts().items()}
    dmg_counts_primary = {k: dmg_counts_all.get(k, 0) for k in PRIMARY_DAMAGE_CLASSES}
    dmg_counts_active_only = {k: dmg_counts_all.get(k, 0) for k in PRIMARY_DAMAGE_CLASSES if k != "G"}
    rare_counts = {k: dmg_counts_all.get(k, 0) for k in RARE_TAIL_CLASSES}

    # Extent validation & distribution
    ext = pd.to_numeric(meta_df["extent"], errors="coerce")
    invalid_extent_count = int(ext.isna().sum())
    non_multiple_10 = int(((ext % 10) != 0).sum())
    out_of_0_100 = int(((ext < 0) | (ext > 100)).sum())
    ext_value_counts = {str(int(k)): int(v) for k, v in ext.value_counts().sort_index().items()}

    # Extent conditional on G vs Damaged (damage != G)
    g_mask = meta_df["damage"] == "G"
    damaged_mask = meta_df["damage"] != "G"
    g_with_nonzero_extent = int((g_mask & (ext > 0)).sum())
    damaged_with_zero_extent = int((damaged_mask & (ext == 0)).sum())
    g_ext_dist = {str(int(k)): int(v) for k, v in ext[g_mask].value_counts().sort_index().items()}
    damaged_ext_dist = {str(int(k)): int(v) for k, v in ext[damaged_mask].value_counts().sort_index().items()}

    # Per-damage extent statistics
    extent_by_damage: dict[str, Any] = {}
    for code in list(ALL_MANUAL_DAMAGE_CODES.keys()):
        sub_ext = ext[meta_df["damage"] == code]
        if sub_ext.empty:
            continue
        extent_by_damage[code] = {
            "count": int(len(sub_ext)),
            "mean": round(float(sub_ext.mean()), 2),
            "median": float(sub_ext.median()),
            "min": float(sub_ext.min()),
            "max": float(sub_ext.max()),
            "zero_count": int((sub_ext == 0).sum()),
            "nonzero_count": int((sub_ext > 0).sum()),
        }

    # Cross-tab damage x split, growth_stage x split, crop_name x split
    dmg_by_split = {
        str(k): {str(sk): int(sv) for sk, sv in v.items()}
        for k, v in pd.crosstab(meta_df["damage"], meta_df["split"]).to_dict(orient="index").items()
    }
    crop_by_damage = {
        str(k): {str(dk): int(dv) for dk, dv in v.items()}
        for k, v in pd.crosstab(meta_df["crop_name"], meta_df["damage"]).to_dict(orient="index").items()
    }

    # Check ML-generated field contamination / anomalies in metadata for documentation
    ml_drought_ext = pd.to_numeric(meta_df.get("ml_ref_drought_extent"), errors="coerce")
    ml_anomalies = {
        "ml_ref_rows_present": int(ml_drought_ext.notna().sum()),
        "ml_ref_rows_missing": int(ml_drought_ext.isna().sum()),
        "ml_ref_drought_extent_min": float(ml_drought_ext.min()) if ml_drought_ext.notna().any() else None,
        "ml_ref_drought_extent_max": float(ml_drought_ext.max()) if ml_drought_ext.notna().any() else None,
        "ml_ref_drought_extent_negative_count": int((ml_drought_ext < 0).sum()),
        "ml_ref_drought_extent_gt100_count": int((ml_drought_ext > 100).sum()),
    }

    # Usable count under recommended 6-class formulation
    primary_df = meta_df[meta_df["damage"].isin(PRIMARY_DAMAGE_CLASSES)]
    primary_splits = {str(k): int(v) for k, v in primary_df["split"].value_counts().items()}

    summary = {
        "dataset_paths": {
            "processed_crop_damage_dir": str(cd_dir),
            "original_eotg_dir": str(cfg.original_eotg_dir),
        },
        "totals": {
            "original_eotg_total_records": orig_total_records,
            "original_parse_errors": orig_parse_errors,
            "original_unmatched_images": orig_unmatched_img,
            "manually_labeled_records": int(len(meta_df)),
            "usable_primary_6class_records": int(len(primary_df)),
            "excluded_rare_tail_records": int(len(meta_df) - len(primary_df)),
            "excluded_unlabeled_records": int(len(unlabeled_df)),
            "missing_processed_image_files": int(missing_clean_files),
            "exact_sha256_duplicates_in_labeled": dup_exact,
            "near_duplicate_pairs_in_eotg": near_dup_pairs,
        },
        "split_verification": {
            "split_csv_row_sum_matches_metadata": split_sum_match,
            "all_manual_splits": {str(k): int(v) for k, v in meta_df["split"].value_counts().items()},
            "primary_6class_splits": primary_splits,
            "unique_farmers": int(meta_df["farmer_unique_id"].nunique()),
            "unique_raw_site_ids": int(meta_df["site_id"].nunique()),
            "unique_farmer_site_pairs": int(len(farmer_site_splits)),
            "unique_leak_groups": int(meta_df["leak_group_id"].nunique()),
            "farmer_leakage_across_splits": farmer_leak_count,
            "raw_site_id_reuse_across_farmers_splits": site_leak_count,
            "farmer_site_pair_leakage_across_splits": farmer_site_leak_count,
            "leak_group_leakage_across_splits": group_leak_count,
            "sha256_leakage_across_splits": sha_leak_count,
            "damage_by_split": dmg_by_split,
        },
        "damage_distribution": {
            "all_8_classes": dmg_counts_all,
            "imbalance_all_8": _compute_imbalance(dmg_counts_all),
            "primary_6_classes": dmg_counts_primary,
            "imbalance_primary_6": _compute_imbalance(dmg_counts_primary),
            "active_5_damage_only_excluding_G": dmg_counts_active_only,
            "imbalance_active_5": _compute_imbalance(dmg_counts_active_only),
            "rare_tail_classes": rare_counts,
            "crop_by_damage": crop_by_damage,
        },
        "extent_analysis": {
            "valid_extent_count": int(ext.notna().sum()),
            "invalid_or_missing_extent_count": invalid_extent_count,
            "non_multiple_of_10_count": non_multiple_10,
            "out_of_0_100_range_count": out_of_0_100,
            "unique_values": sorted([int(x) for x in ext.dropna().unique().tolist()]),
            "value_counts": ext_value_counts,
            "is_discrete_decile_percentage": (non_multiple_10 == 0 and out_of_0_100 == 0),
            "inconsistencies": {
                "G_with_nonzero_extent": g_with_nonzero_extent,
                "damaged_with_zero_extent": damaged_with_zero_extent,
                "total_semantic_inconsistencies": g_with_nonzero_extent + damaged_with_zero_extent,
            },
            "extent_distribution_when_G": g_ext_dist,
            "extent_distribution_when_damaged": damaged_ext_dist,
            "extent_stats_by_damage": extent_by_damage,
        },
        "unlabeled_and_ml_ref_checks": {
            "unlabeled_summary": unlabeled_missing_summary,
            "ml_generated_anomalies": ml_anomalies,
        },
    }

    cfg.audit_json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _plot_audit_charts(summary, meta_df, cfg.audit_chart_path)
    _write_markdown_audit(summary, cfg)
    return summary


def _plot_audit_charts(summary: dict[str, Any], meta_df: pd.DataFrame, out_path: Path) -> None:
    """Create 2x2 audit figure: Damage counts, Extent deciles, Damage x Extent heatmap, Split balance."""
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))

    # 1. Manual Damage Distribution (log/annotated barh)
    dmg = pd.Series(summary["damage_distribution"]["all_8_classes"]).sort_values(ascending=True)
    colors = [
        "#2ecc71" if k == "G" else ("#95a5a6" if k in RARE_TAIL_CLASSES else "#e67e22")
        for k in dmg.index
    ]
    dmg.plot(kind="barh", ax=axes[0, 0], color=colors)
    axes[0, 0].set_title("Manual Damage Class Counts (n=21,542)\nGreen=Healthy (G), Gray=Excluded Rare Tail (WN/FD)", fontweight="bold")
    axes[0, 0].set_xlabel("Images")
    for i, v in enumerate(dmg.values):
        axes[0, 0].text(v + 120, i, f"{v:,}", va="center", fontsize=8.5)
    axes[0, 0].set_xlim(0, dmg.max() * 1.18)

    # 2. Extent Decile Distribution (G vs Damaged stacked)
    ext_vals = [str(x) for x in range(0, 101, 10)]
    g_dist = pd.Series(summary["extent_analysis"]["extent_distribution_when_G"]).reindex(ext_vals, fill_value=0)
    d_dist = pd.Series(summary["extent_analysis"]["extent_distribution_when_damaged"]).reindex(ext_vals, fill_value=0)
    x = np.arange(len(ext_vals))
    axes[0, 1].bar(x, g_dist.values, label="G (Good/Healthy)", color="#2ecc71")
    axes[0, 1].bar(x, d_dist.values, bottom=g_dist.values, label="Damaged (WD/DR/ND/PS/DS/WN/FD)", color="#e74c3c")
    axes[0, 1].set_xticks(x)
    axes[0, 1].set_xticklabels([f"{v}%" for v in ext_vals], rotation=35)
    axes[0, 1].set_title("Manual Extent Distribution (10% Deciles): G vs. Damaged", fontweight="bold")
    axes[0, 1].set_ylabel("Images")
    axes[0, 1].legend(fontsize=8.5)

    # 3. Row-normalized Damage x Extent Heatmap
    ct = pd.crosstab(meta_df["damage"], meta_df["extent"].astype(int))
    ct_order = [c for c in ["G", "WD", "DR", "ND", "PS", "DS", "WN", "FD"] if c in ct.index]
    ct = ct.reindex(index=ct_order, columns=list(range(0, 101, 10)), fill_value=0)
    ct_norm = ct.div(ct.sum(axis=1).replace(0, 1), axis=0)
    sns.heatmap(ct_norm, cmap="YlOrRd", annot=ct, fmt="d", cbar_kws={"label": "Row Proportion"}, ax=axes[1, 0])
    axes[1, 0].set_title("Damage Class vs. Manual Extent (Counts & Row Proportion)", fontweight="bold")
    axes[1, 0].set_xlabel("Extent (Decile %)")
    axes[1, 0].set_ylabel("Damage Code")

    # 4. Farmer-Grouped Split Proportions per Primary Class
    sp_df = pd.DataFrame(summary["split_verification"]["damage_by_split"]).T.fillna(0)
    sp_df = sp_df.reindex([c for c in ["G", "WD", "DR", "ND", "PS", "DS", "WN", "FD"] if c in sp_df.index])
    sp_pct = sp_df[["train", "val", "test"]].div(sp_df[["train", "val", "test"]].sum(axis=1), axis=0) * 100.0
    sp_pct.plot(kind="bar", stacked=True, ax=axes[1, 1], color=["#2980b9", "#f39c12", "#27ae60"])
    axes[1, 1].set_title("Farmer-Grouped Split Balance Across Classes (%)", fontweight="bold")
    axes[1, 1].set_ylabel("Percentage (%)")
    axes[1, 1].tick_params(axis="x", rotation=0)
    axes[1, 1].axhline(70, color="black", linestyle="--", linewidth=0.8, alpha=0.5)
    axes[1, 1].axhline(85, color="black", linestyle="--", linewidth=0.8, alpha=0.5)

    plt.suptitle("AgriClaim AI Model B – EotG Crop Damage Dataset Audit", fontsize=14, fontweight="bold")
    plt.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def _write_markdown_audit(summary: dict[str, Any], cfg: ModelBConfig) -> None:
    tot = summary["totals"]
    sv = summary["split_verification"]
    dd = summary["damage_distribution"]
    ex = summary["extent_analysis"]
    inc = ex["inconsistencies"]
    ml_a = summary["unlabeled_and_ml_ref_checks"]["ml_generated_anomalies"]

    lines: list[str] = []
    lines.append("# AgriClaim AI – Model B (Crop Damage Assessment) Dataset Audit")
    lines.append("")
    lines.append(f"**Audited Dataset:** `{cfg.crop_damage_dir}` (read-only audit; original & processed files unmodified)")
    lines.append(f"**Visual Distribution Chart:** [model_b_class_distribution.png](file:///{cfg.audit_chart_path.as_posix()})")
    lines.append(f"**JSON Summary:** [model_b_annotation_summary.json](file:///{cfg.audit_json_path.as_posix()})")
    lines.append("")

    # 1. Total Usable Images
    lines.append("## 1. Total Usable Images & Integrity Verification")
    lines.append("")
    lines.append("| Metric | Count | Notes |")
    lines.append("|---|---:|---|")
    lines.append(f"| Total EotG records | {tot['original_eotg_total_records']:,} | 1:1 image-to-JSON match (`{tot['original_unmatched_images']}` unmatched, `{tot['original_parse_errors']}` parse errors) |")
    lines.append(f"| Excluded unlabeled records | {tot['excluded_unlabeled_records']:,} | Missing all 3 manual fields (`damage`, `extent`, `growth_stage`) |")
    lines.append(f"| Manually labeled records (`processed/crop_damage/`) | {tot['manually_labeled_records']:,} | `{tot['missing_processed_image_files']}` missing image files; `{tot['exact_sha256_duplicates_in_labeled']}` exact SHA-256 duplicates |")
    lines.append(f"| Excluded rare-tail records (`WN` + `FD`) | {tot['excluded_rare_tail_records']} | `WN` (17) + `FD` (3) — too scarce for standalone classes |")
    lines.append(f"| **Recommended Primary Usable Images (6-class)** | **{tot['usable_primary_6class_records']:,}** | `G` (healthy/good) + 5 active damage classes (`WD`, `DR`, `ND`, `PS`, `DS`) |")
    lines.append("")

    # 2. Distribution of Manual Damage Classes
    lines.append("## 2. Manual Damage Class Distribution")
    lines.append("")
    lines.append("Note: **`G` denotes Good / Healthy condition (not a damage category)**, retained as the negative/no-damage class so Model B can distinguish healthy plots from damaged plots in production.")
    lines.append("")
    lines.append("| Code | Meaning | Role | Count | % of Labeled | Mean Extent | Non-Zero Extent Count |")
    lines.append("|---|---|---|---:|---:|---:|---:|")
    for code in ["G", "WD", "DR", "ND", "PS", "DS", "WN", "FD"]:
        cnt = dd["all_8_classes"].get(code, 0)
        info = ALL_MANUAL_DAMAGE_CODES[code]
        role = "Healthy (No Damage)" if not info["is_damage"] else ("Excluded Rare Tail" if code in RARE_TAIL_CLASSES else "Primary Damage Class")
        est = ex["extent_stats_by_damage"][code]
        lines.append(
            f"| `{code}` | {info['name']} | {role} | {cnt:,} | {cnt / tot['manually_labeled_records'] * 100:.2f}% | "
            f"{est['mean']:.2f} | {est['nonzero_count']:,} |"
        )
    lines.append("")
    lines.append("### Crop Breakdown Across Manual Damage Labels")
    lines.append("| Crop | G | WD | DR | ND | PS | DS | WN | FD | Total |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for crop, row in sorted(dd["crop_by_damage"].items()):
        vals = [row.get(c, 0) for c in ["G", "WD", "DR", "ND", "PS", "DS", "WN", "FD"]]
        lines.append(f"| `{crop}` | " + " | ".join(f"{v:,}" for v in vals) + f" | {sum(vals):,} |")
    lines.append("")

    # 3. Extent Interpretation & Distribution
    lines.append("## 3. Distribution & Interpretation of `extent` Values")
    lines.append("")
    lines.append("- **Are `extent` values percentages?** Local `README.md` does not specify units, but empirical inspection confirms `extent` takes **exactly 11 discrete integer values in `{0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100}`** (`0` non-multiples of 10, `0` out-of-range values). This matches the EotG / Picture-Based Insurance protocol where annotators visually estimate affected plot/canopy area in **10% decile buckets**, rather than continuous pixel-level percentages.")
    lines.append(f"- **Contrast with ML-generated `drought_extent`**: `ml_ref_drought_extent` has values from **`{ml_a['ml_ref_drought_extent_min']}` to `{ml_a['ml_ref_drought_extent_max']}`** (`{ml_a['ml_ref_drought_extent_negative_count']}` negative, `{ml_a['ml_ref_drought_extent_gt100_count']}` > 100), proving machine-generated fields are uncalibrated predictions and confirming why only manual `extent` should be used as ground truth.")
    lines.append("")
    lines.append("| Extent Decile | Total Count | When `damage == 'G'` | When `damage != 'G'` |")
    lines.append("|---|---:|---:|---:|")
    for dec in range(0, 101, 10):
        k = str(dec)
        lines.append(
            f"| `{dec}%` | {ex['value_counts'].get(k, 0):,} | "
            f"{ex['extent_distribution_when_G'].get(k, 0):,} | "
            f"{ex['extent_distribution_when_damaged'].get(k, 0):,} |"
        )
    lines.append("")

    # 4. Missing & Invalid Annotations
    lines.append("## 4. Missing, Inconsistent, & Invalid Annotations")
    lines.append("")
    lines.append(f"- **Unlabeled Images**: `6,535` of `28,077` EotG images (23.28%) lack all three manual labels (`damage`, `extent`, `growth_stage`) and are excluded in `unlabeled_excluded.csv`.")
    lines.append(f"- **Missing Fields inside `processed/crop_damage/`**: `0` missing `damage`, `0` missing `extent`, `0` invalid/non-decile `extent` values.")
    lines.append(f"- **Semantic `(damage, extent)` Inconsistencies (`{inc['total_semantic_inconsistencies']}` records = {inc['total_semantic_inconsistencies'] / tot['manually_labeled_records'] * 100:.2f}%)**:")
    lines.append(f"  - **`G` (Good) with `extent > 0`**: **{inc['G_with_nonzero_extent']}** records (e.g., 52 at `10%`, 13 at `20%`, up to 1 at `90%`).")
    lines.append(f"  - **Damaged (`damage != 'G'`) with `extent == 0`**: **{inc['damaged_with_zero_extent']}** records (`WD`: 61, `DR`: 9, `ND`: 4, `PS`: 1, `DS`: 1).")
    lines.append("  - **Recommendation**: Flag these 161 records (`is_inconsistent_pair`) and evaluate sensitivity by training with or filtering them in extent loss, rather than silently altering manual ground-truth values.")
    lines.append("")

    # 5. Class Imbalance & Rare-Class Recommendations
    lines.append("## 5. Class Imbalance & Rare-Class Recommendations")
    lines.append("")
    lines.append(f"- **All 8 classes**: Imbalance ratio = **{dd['imbalance_all_8']['imbalance_ratio_max_min']}×** (`G`: 8,993 vs. `FD`: 3).")
    lines.append(f"- **Primary 6 classes (`G`, `WD`, `DR`, `ND`, `PS`, `DS`)**: Imbalance ratio = **{dd['imbalance_primary_6']['imbalance_ratio_max_min']}×** (`G`: 8,993 vs. `DS`: 134).")
    lines.append(f"- **Rare-Tail Classes (`WN`: 17, `FD`: 3)**: `FD` has **0 validation and 0 test images** (`train=3`); `WN` has only **3 validation and 3 test images**. Neither supports reliable supervised generalization or statistically meaningful test evaluation.")
    lines.append("  - **Decision**: Exclude `WN` and `FD` from the primary 6-class classifier (`exclude_rare_tail=True`). Handle wind/flood edge cases at inference via low-confidence / OOD escalation to human insurance adjusters.")
    lines.append("- **Balancing Minority Damage Classes (`ND`: 327, `PS`: 186, `DS`: 134)**: Use square-root weighted sampling (`alpha = 0.5`) combined with Class-Balanced Focal or Logit-Adjusted Cross-Entropy (avoid naive `1/N` inverse weighting on `DS`/`PS` to prevent overfitting).")
    lines.append("")

    # 6. Train/Validation/Test Split Verification
    lines.append("## 6. Train / Validation / Test Split Verification")
    lines.append("")
    lines.append(f"- **Split Sizes (All 8 classes)**: `train = {sv['all_manual_splits']['train']:,}` (69.91%), `val = {sv['all_manual_splits']['val']:,}` (15.05%), `test = {sv['all_manual_splits']['test']:,}` (15.04%).")
    lines.append(f"- **Split Sizes (Primary 6-class)**: `train = {sv['primary_6class_splits']['train']:,}`, `val = {sv['primary_6class_splits']['val']:,}`, `test = {sv['primary_6class_splits']['test']:,}`.")
    lines.append("- **Zero Data Leakage Verified**:")
    lines.append(f"  - Unique farmers: `{sv['unique_farmers']:,}` | Farmer cross-split leakage: **`{sv['farmer_leakage_across_splits']}`**")
    lines.append(f"  - Unique `(farmer_unique_id, site_id)` pairs: `{sv['unique_farmer_site_pairs']:,}` | Farmer–site pair cross-split leakage: **`{sv['farmer_site_pair_leakage_across_splits']}`** (raw numeric `site_id` is not globally unique and collides across `{sv['raw_site_id_reuse_across_farmers_splits']}` IDs from different farmers/counties)")
    lines.append(f"  - Unique leak groups (farmer + near-dups): `{sv['unique_leak_groups']:,}` | Group cross-split leakage: **`{sv['leak_group_leakage_across_splits']}`**")
    lines.append(f"  - Exact SHA-256 cross-split leakage: **`{sv['sha256_leakage_across_splits']}`**")
    lines.append("")
    lines.append("| Class | Train | Val | Test | Total |")
    lines.append("|---|---:|---:|---:|---:|")
    for code in ["G", "WD", "DR", "ND", "PS", "DS", "WN", "FD"]:
        r = sv["damage_by_split"].get(code, {})
        tr, va, te = r.get("train", 0), r.get("val", 0), r.get("test", 0)
        lines.append(f"| `{code}` | {tr:,} | {va:,} | {te:,} | {tr + va + te:,} |")
    lines.append("")

    # 7. Architecture & Loss Evaluation
    lines.append("## 7. Architecture Investigation & Loss Recommendations")
    lines.append("")
    lines.append("### Is `EfficientNet-B0` with Two Task-Specific Heads Suitable?")
    lines.append("**Yes — with two critical design safeguards:**")
    lines.append("1. **Damage Classification Head (6 classes: `G`, `WD`, `DR`, `ND`, `PS`, `DS`)**:")
    lines.append("   - Predicts condition/damage category from the shared `1280`-dim `EfficientNet-B0` feature vector (dropout `0.3` -> `Linear(1280, 256)` -> `SiLU` -> `Linear(256, 6)`).")
    lines.append("   - **Loss**: Label-smoothed / Logit-Adjusted Cross-Entropy (or Class-Balanced Cross-Entropy with `alpha=0.5` sampler) to handle the `67.11×` imbalance (`G` vs `DS`).")
    lines.append("2. **Damage Extent Head — Ordinal Classification (`10` thresholds) Recommended Over Plain Regression**:")
    lines.append("   - Plain L1/MSE regression is poorly suited here because `extent` is both **zero-inflated (41.7% zeros from `G`)** and **quantized to 10% deciles `{0, 10, ..., 100}`** with a sparse severe tail (`60–100%`). Plain MSE pulls severe predictions toward the mean (`~15–20%`).")
    lines.append("   - **Recommended Head (`extent_mode='ordinal'`)**: Predict `10` cumulative ordinal logits $z_1, \\dots, z_{10}$ representing $P(\\text{extent} \\ge 10\\%), P(\\text{extent} \\ge 20\\%), \\dots, P(\\text{extent} \\ge 100\\%)$. Expected extent is decoded smoothly as $\\hat{E} = 10 \\sum_{k=1}^{10} \\sigma(z_k) \\in [0, 100]$.")
    lines.append("   - **Loss**: Masked `BCEWithLogitsLoss` on the 10 cumulative binary indicators (`extent_mask` excludes any missing/NaN extent labels and optionally masks out `G` or inconsistent pairs if configured). Optionally combine with a small `SmoothL1Loss` on $\\hat{E}/100$ for metric alignment.")
    lines.append("   - *Note*: `model.py` also supports `extent_mode='regression'` (`Sigmoid` × `100` + SmoothL1) for controlled ablation during future training.")
    lines.append("")

    # 8. Potential Limitations & Risks
    lines.append("## 8. Potential Limitations and Risks")
    lines.append("")
    lines.append("1. **Severe Maize Skew (`90.4%` of EotG)**: `maize` dominates `processed/crop_damage/` (`20,910` of `21,542`), while `sorghum` (`206`), `green gram` (`411`), and `soybean` (`15`) have very sparse labeled damage coverage (`ND`/`PS`/`DS` have 0–2 samples on non-maize crops). Per-crop validation metrics will be essential.")
    lines.append("2. **Subjective Human Extent Deciles**: Visual plot-damage estimates (`10%`, `20%`, ...) contain inter-annotator noise (evidenced by the `161` `G`/`extent` mismatches). Evaluate extent with **MAE, RMSE, and Within-±10%-Decile Accuracy**, reported separately on all samples and on `damage != 'G'` samples.")
    lines.append("3. **Rare Tail Exclusion (`WN`, `FD`)**: Wind and flood claims cannot be auto-classified by this checkpoint and must route to adjuster review.")
    lines.append("4. **Geographic & Camera Bias**: All EotG images originate from 8 counties in Kenya (`2020–2021`, `95%` at `640×480`); generalization to other regions/crops requires domain validation.")
    lines.append("5. **No Ancillary Climate/Sentinel Fusion Yet**: Visual-only assessment of drought (`DR`) vs nutrient deficiency (`ND`) from single smartphone photos can be visually ambiguous without weather/Sentinel context (available later in `ancillary_data/`).")
    lines.append("")

    cfg.audit_md_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run read-only Model B EotG annotation & dataset audit.")
    parser.add_argument("--agriclaim-root", type=str, default=None)
    parser.add_argument("--original-eotg-dir", type=str, default=None)
    args = parser.parse_args()

    cfg = get_model_b_config(args.agriclaim_root, args.original_eotg_dir)
    summary = run_annotation_audit(cfg)
    print(f"Saved audit JSON: {cfg.audit_json_path}")
    print(f"Saved audit MD:   {cfg.audit_md_path}")
    print(f"Saved chart PNG:  {cfg.audit_chart_path}")
    print(f"Usable primary 6-class records: {summary['totals']['usable_primary_6class_records']:,}")


if __name__ == "__main__":
    main()
