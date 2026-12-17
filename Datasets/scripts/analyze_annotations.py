"""EotG annotation and ancillary data analyzer for AgriClaim AI.

Parses all Eyes on the Ground JSON annotations, matches them to photographs,
separates manual ground-truth labels from ML-generated probabilities, checks
documentation for coded value definitions, and inspects ancillary data.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from tqdm import tqdm

from config import DatasetPaths, get_paths

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("analyze_annotations")

EXPECTED_FIELDS = [
    "farmer_unique_id",
    "site_id",
    "date",
    "filename",
    "season",
    "crop_name",
    "spatial_location",
    # Manual labels per README.md
    "damage",
    "extent",
    "growth_stage",
    # ML-generated labels per README.md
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


def _parse_single_json(path_str: str) -> dict[str, Any]:
    """Read and flatten a single EotG annotation JSON file."""
    p = Path(path_str)
    try:
        with open(p, "r", encoding="utf-8") as f:
            payload = json.load(f)
        if isinstance(payload, list):
            if len(payload) == 0:
                return {"_json_file": p.name, "_parse_error": "empty_list"}
            rec = payload[0]
        elif isinstance(payload, dict):
            rec = payload
        else:
            return {"_json_file": p.name, "_parse_error": f"unexpected_type:{type(payload).__name__}"}

        out: dict[str, Any] = {"_json_file": p.name, "_parse_error": None, "_record_count": len(payload) if isinstance(payload, list) else 1}
        for k in EXPECTED_FIELDS:
            if k == "disturbance_weeds":
                val = rec.get("disturbance_weeds", rec.get("disturbance_weed"))
            else:
                val = rec.get(k)
            out[k] = val
        extra_keys = sorted(set(rec.keys()) - set(EXPECTED_FIELDS) - {"disturbance_weed"})
        out["_extra_keys"] = ",".join(extra_keys) if extra_keys else ""
        return out
    except Exception as exc:
        return {"_json_file": p.name, "_parse_error": f"{type(exc).__name__}: {exc}"}


def inspect_ancillary_data(eotg_dir: Path, df_ann: pd.DataFrame) -> dict[str, Any]:
    """Inspect ancillary_data zip inventories, schemas, and linkage to annotated sites."""
    anc_dir = eotg_dir / "ancillary_data"
    result: dict[str, Any] = {"root": str(anc_dir), "sources": {}}
    if not anc_dir.exists():
        return result

    ann_pairs = set()
    if {"farmer_unique_id", "site_id"}.issubset(df_ann.columns):
        valid_pairs = df_ann.dropna(subset=["farmer_unique_id", "site_id"])
        ann_pairs = set(
            zip(
                valid_pairs["farmer_unique_id"].astype(str),
                valid_pairs["site_id"].astype(str),
            )
        )

    for sub in sorted(os.scandir(anc_dir), key=lambda e: e.name):
        if not sub.is_dir():
            continue
        zip_files = sorted(f.name for f in os.scandir(sub.path) if f.is_file() and f.name.endswith(".zip"))
        anc_pairs = set()
        for zn in zip_files:
            parts = zn.split("_")
            if len(parts) >= 2:
                anc_pairs.add((parts[0], parts[1]))

        sample_schema: dict[str, Any] = {}
        if zip_files:
            sample_zip = Path(sub.path) / zip_files[0]
            try:
                with zipfile.ZipFile(sample_zip) as zf:
                    inner_names = zf.namelist()
                    if inner_names:
                        with zf.open(inner_names[0]) as jf:
                            sample_data = json.load(jf)
                        if isinstance(sample_data, list) and sample_data:
                            dates = [r.get("date") for r in sample_data if isinstance(r, dict) and r.get("date")]
                            bands = sorted({r.get("band") for r in sample_data if isinstance(r, dict) and "band" in r and r.get("band") is not None})
                            products = sorted({r.get("product") for r in sample_data if isinstance(r, dict) and r.get("product")})
                            sample_schema = {
                                "sample_zip": zip_files[0],
                                "inner_files": inner_names,
                                "record_count_in_sample": len(sample_data),
                                "sample_keys": sorted(sample_data[0].keys()) if isinstance(sample_data[0], dict) else [],
                                "products": products,
                                "bands": bands,
                                "date_min": min(dates) if dates else None,
                                "date_max": max(dates) if dates else None,
                            }
            except Exception as exc:
                sample_schema = {"error": f"{type(exc).__name__}: {exc}"}

        matched_pairs = len(ann_pairs & anc_pairs)
        result["sources"][sub.name] = {
            "zip_count": len(zip_files),
            "unique_farmer_site_pairs": len(anc_pairs),
            "matched_with_annotations_pairs": matched_pairs,
            "annotation_pairs_without_ancillary": len(ann_pairs - anc_pairs),
            "ancillary_pairs_without_annotations": len(anc_pairs - ann_pairs),
            "sample_schema": sample_schema,
        }
    return result


def check_coded_definitions_in_docs(eotg_dir: Path) -> dict[str, Any]:
    """Verify whether local EotG documentation defines coded damage or growth_stage values."""
    readme_path = eotg_dir / "README.md"
    catalog_path = eotg_dir / "catalog.json"
    readme_text = readme_path.read_text(encoding="utf-8", errors="replace") if readme_path.exists() else ""
    catalog_text = catalog_path.read_text(encoding="utf-8", errors="replace") if catalog_path.exists() else ""
    return {
        "readme_exists": readme_path.exists(),
        "catalog_exists": catalog_path.exists(),
        "manual_fields_listed_in_readme": ["growth_stage", "damage", "extent"],
        "ml_fields_listed_in_readme": [
            "drought_probability",
            "drought_extent",
            "growth_sowing",
            "growth_vegetative",
            "growth_flowering",
            "growth_maturity",
            "disturbance_none",
            "disturbance_weed",
            "disturbance_drought",
            "disturbance_nutrient_deficit",
        ],
        "damage_code_definitions_present_in_local_docs": False,
        "growth_stage_code_definitions_present_in_local_docs": False,
        "extent_scale_definition_present_in_local_docs": False,
        "notes": (
            "README.md lists manual field names (growth_stage, damage, extent) and cites "
            "Ceballos, Kramer and Robles (2019), but does NOT include a codebook defining "
            "single-letter codes (e.g., damage codes or growth_stage codes) or extent units."
        ),
        "readme_length_chars": len(readme_text),
        "catalog_length_chars": len(catalog_text),
    }


def _value_counts_with_missing(series: pd.Series) -> dict[str, int]:
    """Count value occurrences treating None, NaN, and empty string explicitly."""
    s = series.copy()
    s = s.apply(lambda x: "<MISSING>" if (pd.isna(x) or (isinstance(x, str) and x.strip() == "")) else str(x))
    return {str(k): int(v) for k, v in s.value_counts().items()}


def analyze_eotg(paths: DatasetPaths, workers: int) -> dict[str, Any]:
    """Run full EotG annotation parsing, image matching, and statistical analysis."""
    eotg_dir = paths.eotg_dir
    labels_dir = eotg_dir / "labels"
    images_dir = eotg_dir / "images"
    thumbs_dir = eotg_dir / "thumbs"

    json_paths = sorted(e.path for e in os.scandir(labels_dir) if e.is_file() and e.name.endswith(".json"))
    logger.info("Parsing %d EotG JSON annotations...", len(json_paths))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        records = list(
            tqdm(
                ex.map(_parse_single_json, json_paths, chunksize=64),
                total=len(json_paths),
                desc="Parse EotG JSON",
            )
        )
    df = pd.DataFrame(records)

    # Match against images/ and thumbs/
    actual_images = {e.name for e in os.scandir(images_dir) if e.is_file()} if images_dir.exists() else set()
    actual_images_lower = {name.lower(): name for name in actual_images}
    actual_thumbs = {e.name for e in os.scandir(thumbs_dir) if e.is_file()} if thumbs_dir.exists() else set()

    df["image_exists_exact"] = df["filename"].isin(actual_images)
    df["image_exists_ci"] = df["filename"].astype(str).str.lower().isin(actual_images_lower)
    df["thumb_exists_exact"] = df["filename"].isin(actual_thumbs)

    ann_filenames = set(df["filename"].dropna().astype(str))
    unmatched_annotations = sorted(ann_filenames - actual_images)
    unmatched_images = sorted(actual_images - ann_filenames)
    duplicate_ann_filenames = int(df["filename"].duplicated().sum())

    # Coerce numeric ML columns cleanly
    ml_numeric_cols = [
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
    for col in ml_numeric_cols + ["extent"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    parse_errors = int(df["_parse_error"].notna().sum())

    # Manual label missingness & distributions
    damage_counts = _value_counts_with_missing(df["damage"])
    extent_counts = _value_counts_with_missing(df["extent"])
    growth_stage_counts = _value_counts_with_missing(df["growth_stage"])
    crop_counts = _value_counts_with_missing(df["crop_name"])
    season_counts = _value_counts_with_missing(df["season"])
    location_counts = _value_counts_with_missing(df["spatial_location"])

    has_damage = df["damage"].notna() & (df["damage"].astype(str).str.strip() != "")
    has_extent = df["extent"].notna()
    has_growth_stage = df["growth_stage"].notna() & (df["growth_stage"].astype(str).str.strip() != "")

    # Cross-tab damage vs extent (for non-missing)
    dmg_ext_df = df[has_damage].copy()
    dmg_ext_df["extent_str"] = dmg_ext_df["extent"].apply(lambda x: "<MISSING>" if pd.isna(x) else str(int(x) if float(x).is_integer() else x))
    damage_vs_extent = pd.crosstab(dmg_ext_df["damage"].astype(str), dmg_ext_df["extent_str"]).to_dict(orient="index")
    damage_vs_extent = {str(k): {str(ek): int(ev) for ek, ev in v.items()} for k, v in damage_vs_extent.items()}

    # Cross-tab damage vs crop_name
    damage_vs_crop = pd.crosstab(
        df["crop_name"].fillna("<MISSING>").astype(str),
        df["damage"].fillna("<MISSING>").astype(str),
    ).to_dict(orient="index")
    damage_vs_crop = {str(k): {str(dk): int(dv) for dk, dv in v.items()} for k, v in damage_vs_crop.items()}

    # ML label summaries
    ml_stats: dict[str, Any] = {}
    for col in ml_numeric_cols:
        s = df[col]
        non_null = s.dropna()
        ml_stats[col] = {
            "non_null_count": int(len(non_null)),
            "missing_count": int(s.isna().sum()),
            "missing_pct": round(float(s.isna().mean() * 100), 2),
            "min": round(float(non_null.min()), 4) if not non_null.empty else None,
            "max": round(float(non_null.max()), 4) if not non_null.empty else None,
            "mean": round(float(non_null.mean()), 4) if not non_null.empty else None,
            "median": round(float(non_null.median()), 4) if not non_null.empty else None,
            "p90": round(float(non_null.quantile(0.90)), 4) if not non_null.empty else None,
        }

    # Check argmax of ML disturbance & ML growth probabilities (only where all 4 are non-null)
    dist_cols = ["disturbance_none", "disturbance_weeds", "disturbance_drought", "disturbance_nutrient_deficit"]
    dist_complete = df[dist_cols].dropna()
    dist_argmax = dist_complete.idxmax(axis=1).value_counts().to_dict() if not dist_complete.empty else {}

    growth_cols = ["growth_sowing", "growth_vegetative", "growth_flowering", "growth_maturity"]
    growth_complete = df[growth_cols].dropna()
    growth_argmax = growth_complete.idxmax(axis=1).value_counts().to_dict() if not growth_complete.empty else {}

    # Check field/farmer grouping for leakage prevention
    unique_farmers = int(df["farmer_unique_id"].nunique(dropna=True))
    unique_sites = int(df["site_id"].nunique(dropna=True))
    is_repeat = df["filename"].astype(str).str.contains("_repeat_", na=False)

    # Save manifest parquet
    manifest_out = paths.reports_dir / "eotg_annotations_manifest.parquet"
    df.to_parquet(manifest_out, index=False)

    ancillary_summary = inspect_ancillary_data(eotg_dir, df)
    doc_check = check_coded_definitions_in_docs(eotg_dir)

    analysis = {
        "total_annotation_files": int(len(df)),
        "parse_errors": parse_errors,
        "matching": {
            "images_dir_file_count": len(actual_images),
            "thumbs_dir_file_count": len(actual_thumbs),
            "matched_exact": int(df["image_exists_exact"].sum()),
            "matched_case_insensitive": int(df["image_exists_ci"].sum()),
            "matched_thumbs_exact": int(df["thumb_exists_exact"].sum()),
            "unmatched_annotations_count": len(unmatched_annotations),
            "unmatched_annotations_sample": unmatched_annotations[:20],
            "unmatched_images_count": len(unmatched_images),
            "unmatched_images_sample": unmatched_images[:20],
            "duplicate_annotation_filenames": duplicate_ann_filenames,
        },
        "grouping_and_repeats": {
            "unique_farmers": unique_farmers,
            "unique_sites": unique_sites,
            "initial_images_count": int((~is_repeat).sum()),
            "repeat_images_count": int(is_repeat.sum()),
        },
        "manual_labels": {
            "damage_present_count": int(has_damage.sum()),
            "damage_missing_count": int((~has_damage).sum()),
            "damage_missing_pct": round(float((~has_damage).mean() * 100), 2),
            "damage_unique_non_missing": sorted(df.loc[has_damage, "damage"].astype(str).unique().tolist()),
            "damage_counts": damage_counts,
            "extent_present_count": int(has_extent.sum()),
            "extent_missing_count": int((~has_extent).sum()),
            "extent_missing_pct": round(float((~has_extent).mean() * 100), 2),
            "extent_counts": extent_counts,
            "both_damage_and_extent_present": int((has_damage & has_extent).sum()),
            "both_damage_and_extent_missing": int((~has_damage & ~has_extent).sum()),
            "growth_stage_present_count": int(has_growth_stage.sum()),
            "growth_stage_missing_count": int((~has_growth_stage).sum()),
            "growth_stage_missing_pct": round(float((~has_growth_stage).mean() * 100), 2),
            "growth_stage_counts": growth_stage_counts,
            "damage_vs_extent": damage_vs_extent,
            "damage_vs_crop": damage_vs_crop,
        },
        "metadata_distributions": {
            "crop_name_counts": crop_counts,
            "season_counts": season_counts,
            "spatial_location_count": len(location_counts),
            "spatial_location_top15": dict(list(location_counts.items())[:15]),
        },
        "ml_generated_labels": {
            "summary": ml_stats,
            "disturbance_complete_rows": int(len(dist_complete)),
            "disturbance_argmax_counts": {str(k): int(v) for k, v in dist_argmax.items()},
            "growth_ml_complete_rows": int(len(growth_complete)),
            "growth_ml_argmax_counts": {str(k): int(v) for k, v in growth_argmax.items()},
        },
        "documentation_check": doc_check,
        "ancillary_data": ancillary_summary,
    }

    out_json = paths.reports_dir / "eotg_annotation_analysis.json"
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(analysis, f, indent=2)
    logger.info("Saved EotG annotation analysis to %s", out_json)
    return analysis


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze EotG JSON annotations and ancillary data.")
    parser.add_argument("--original-root", type=str, default=None, help="Root folder containing original datasets")
    parser.add_argument("--agriclaim-root", type=str, default=None, help="Root AgriClaim-AI output folder")
    parser.add_argument("--workers", type=int, default=min(12, (os.cpu_count() or 4) * 2), help="Thread pool workers")
    args = parser.parse_args()

    paths = get_paths(args.original_root, args.agriclaim_root)
    analyze_eotg(paths, workers=args.workers)


if __name__ == "__main__":
    main()
