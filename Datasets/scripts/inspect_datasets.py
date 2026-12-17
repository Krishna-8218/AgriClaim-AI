    """Dataset inspection script for AgriClaim AI.

Inspects all four datasets independently without modifying original files:
1. PlantVillage (raw/color, raw/grayscale, raw/segmented kept separate)
2. PlantDoc (directory check + batched Parquet schema & image verification)
3. Eyes on the Ground (EotG images, thumbs, STAC, labels, ancillary inventory)
4. Rice and Maize (folder hierarchy, crop/category/class counts, image quality)
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from PIL import Image, ImageFile
from tqdm import tqdm

from config import IMAGE_EXTENSIONS, DatasetPaths, get_paths

ImageFile.LOAD_TRUNCATED_IMAGES = False

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("inspect_datasets")


def verify_image_file(path_str: str) -> dict[str, Any]:
    """Verify readability, format, mode, and dimensions of an image file."""
    p = Path(path_str)
    ext = p.suffix.lower()
    try:
        size_bytes = p.stat().st_size
        if size_bytes == 0:
            return {
                "valid": False,
                "error": "zero_byte_file",
                "format": None,
                "mode": None,
                "width": None,
                "height": None,
                "file_size_bytes": 0,
                "ext": ext,
            }
        with Image.open(p) as img:
            fmt = img.format
            mode = img.mode
            w, h = img.size
            img.verify()
        # Re-open briefly to ensure pixel stream decodes cleanly without truncation
        with Image.open(p) as img2:
            img2.load()
        return {
            "valid": True,
            "error": None,
            "format": fmt,
            "mode": mode,
            "width": int(w),
            "height": int(h),
            "file_size_bytes": int(size_bytes),
            "ext": ext,
        }
    except Exception as exc:
        return {
            "valid": False,
            "error": f"{type(exc).__name__}: {exc}",
            "format": None,
            "mode": None,
            "width": None,
            "height": None,
            "file_size_bytes": p.stat().st_size if p.exists() else 0,
            "ext": ext,
        }


def verify_image_bytes(raw_bytes: bytes | None) -> dict[str, Any]:
    """Verify readability, format, mode, and dimensions of in-memory image bytes."""
    if not raw_bytes:
        return {
            "valid": False,
            "error": "empty_bytes",
            "format": None,
            "mode": None,
            "width": None,
            "height": None,
            "byte_len": 0,
        }
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            fmt = img.format
            mode = img.mode
            w, h = img.size
            img.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img2:
            img2.load()
        return {
            "valid": True,
            "error": None,
            "format": fmt,
            "mode": mode,
            "width": int(w),
            "height": int(h),
            "byte_len": len(raw_bytes),
        }
    except Exception as exc:
        return {
            "valid": False,
            "error": f"{type(exc).__name__}: {exc}",
            "format": None,
            "mode": None,
            "width": None,
            "height": None,
            "byte_len": len(raw_bytes),
        }


def compute_imbalance_stats(counts: dict[str, int]) -> dict[str, Any]:
    """Compute class imbalance metrics from class counts."""
    if not counts:
        return {}
    vals = np.array(list(counts.values()), dtype=float)
    min_c = int(vals.min())
    max_c = int(vals.max())
    min_cls = [k for k, v in counts.items() if v == min_c]
    max_cls = [k for k, v in counts.items() if v == max_c]
    return {
        "num_classes": len(counts),
        "total_samples": int(vals.sum()),
        "min_count": min_c,
        "max_count": max_c,
        "min_classes": min_cls,
        "max_classes": max_cls,
        "mean_count": round(float(vals.mean()), 2),
        "median_count": round(float(np.median(vals)), 2),
        "std_count": round(float(vals.std()), 2),
        "imbalance_ratio_max_min": round(max_c / min_c, 2) if min_c > 0 else None,
    }


def summarize_manifest_df(df: pd.DataFrame, class_col: str | None = None) -> dict[str, Any]:
    """Build aggregate dimension, format, and corruption stats from a manifest DataFrame."""
    valid_df = df[df["valid"]]
    corrupted_df = df[~df["valid"]]
    dim_summary: dict[str, Any] = {}
    if not valid_df.empty:
        widths = valid_df["width"].dropna()
        heights = valid_df["height"].dropna()
        top_dims = (
            valid_df.groupby(["width", "height"])
            .size()
            .sort_values(ascending=False)
            .head(10)
        )
        dim_summary = {
            "width_min": int(widths.min()),
            "width_max": int(widths.max()),
            "width_median": float(widths.median()),
            "height_min": int(heights.min()),
            "height_max": int(heights.max()),
            "height_median": float(heights.median()),
            "top_dimensions": [
                {"width": int(w), "height": int(h), "count": int(c)}
                for (w, h), c in top_dims.items()
            ],
        }

    out: dict[str, Any] = {
        "total_records": int(len(df)),
        "valid_images": int(len(valid_df)),
        "corrupted_or_unreadable": int(len(corrupted_df)),
        "corrupted_samples": corrupted_df.head(20).to_dict(orient="records"),
        "formats": {str(k): int(v) for k, v in valid_df["format"].value_counts(dropna=False).items()},
        "modes": {str(k): int(v) for k, v in valid_df["mode"].value_counts(dropna=False).items()},
        "dimensions": dim_summary,
    }
    if "ext" in df.columns:
        out["extensions"] = {str(k): int(v) for k, v in df["ext"].value_counts(dropna=False).items()}
    if class_col and class_col in df.columns:
        counts = {str(k): int(v) for k, v in df[class_col].value_counts().sort_index().items()}
        out["class_counts"] = counts
        out["imbalance"] = compute_imbalance_stats(counts)
    return out


def parse_plantvillage_class(class_name: str) -> tuple[str, str]:
    """Split PlantVillage folder name 'Crop___Condition' into crop and condition."""
    if "___" in class_name:
        crop, cond = class_name.split("___", 1)
        return crop.strip(), cond.strip()
    return class_name, "unknown"


def inspect_plantvillage(pv_dir: Path, workers: int) -> tuple[dict[str, Any], pd.DataFrame]:
    """Inspect PlantVillage raw/color, raw/grayscale, and raw/segmented separately."""
    logger.info("Inspecting PlantVillage at %s", pv_dir)
    raw_dir = pv_dir / "raw"
    variants = ["color", "grayscale", "segmented"]
    summary: dict[str, Any] = {"root": str(pv_dir), "variants": {}}
    color_df = pd.DataFrame()

    for variant in variants:
        v_dir = raw_dir / variant
        if not v_dir.exists():
            summary["variants"][variant] = {"exists": False}
            continue

        class_dirs = sorted([d for d in v_dir.iterdir() if d.is_dir()])
        records = []
        non_image_files = []
        for cdir in class_dirs:
            crop, disease = parse_plantvillage_class(cdir.name)
            for entry in os.scandir(cdir):
                if not entry.is_file():
                    continue
                ext = Path(entry.name).suffix.lower()
                if ext not in IMAGE_EXTENSIONS:
                    non_image_files.append(entry.path)
                    continue
                records.append(
                    {
                        "variant": variant,
                        "class_name": cdir.name,
                        "crop": crop,
                        "disease": disease,
                        "is_healthy": "healthy" in disease.lower(),
                        "filename": entry.name,
                        "filepath": entry.path,
                    }
                )

        logger.info("PlantVillage [%s]: verifying %d images across %d classes...", variant, len(records), len(class_dirs))
        paths_list = [r["filepath"] for r in records]
        with ThreadPoolExecutor(max_workers=workers) as ex:
            results = list(
                tqdm(
                    ex.map(verify_image_file, paths_list, chunksize=64),
                    total=len(paths_list),
                    desc=f"PV {variant}",
                )
            )
        for rec, res in zip(records, results):
            rec.update(res)

        v_df = pd.DataFrame(records)
        v_summary = summarize_manifest_df(v_df, class_col="class_name")
        v_summary["exists"] = True
        v_summary["non_image_files_count"] = len(non_image_files)
        v_summary["non_image_files"] = non_image_files[:20]
        v_summary["crops"] = sorted(v_df["crop"].unique().tolist()) if not v_df.empty else []
        summary["variants"][variant] = v_summary

        if variant == "color":
            color_df = v_df

    # Check if segmented or grayscale differ from color by class counts
    if all(v in summary["variants"] and summary["variants"][v].get("exists") for v in variants):
        c_counts = summary["variants"]["color"]["class_counts"]
        g_counts = summary["variants"]["grayscale"]["class_counts"]
        s_counts = summary["variants"]["segmented"]["class_counts"]
        diffs_cg = {k: (c_counts.get(k, 0), g_counts.get(k, 0)) for k in set(c_counts) | set(g_counts) if c_counts.get(k) != g_counts.get(k)}
        diffs_cs = {k: (c_counts.get(k, 0), s_counts.get(k, 0)) for k in set(c_counts) | set(s_counts) if c_counts.get(k) != s_counts.get(k)}
        summary["variant_count_diffs_color_vs_grayscale"] = diffs_cg
        summary["variant_count_diffs_color_vs_segmented"] = diffs_cs

    return summary, color_df


def inspect_plantdoc(pd_dir: Path) -> tuple[dict[str, Any], pd.DataFrame]:
    """Inspect PlantDoc directories (if present) and Parquet shards in batches."""
    logger.info("Inspecting PlantDoc at %s", pd_dir)
    train_dir = pd_dir / "train"
    test_dir = pd_dir / "test"
    parquet_files = sorted(pd_dir.glob("*.parquet"))

    summary: dict[str, Any] = {
        "root": str(pd_dir),
        "train_dir_exists": train_dir.exists(),
        "test_dir_exists": test_dir.exists(),
        "other_entries": [p.name for p in pd_dir.iterdir() if not p.name.endswith(".parquet")],
        "parquet_files": [],
    }

    all_records: list[dict[str, Any]] = []
    for pf_path in parquet_files:
        pf = pq.ParquetFile(pf_path)
        hf_meta = pf.schema_arrow.metadata.get(b"huggingface", b"").decode("utf-8", errors="replace") if pf.schema_arrow.metadata else ""
        schema_str = str(pf.schema_arrow)
        summary["parquet_files"].append(
            {
                "filename": pf_path.name,
                "num_rows": int(pf.metadata.num_rows),
                "num_row_groups": int(pf.metadata.num_row_groups),
                "schema": schema_str,
                "huggingface_metadata": hf_meta,
            }
        )

        row_idx = 0
        pbar = tqdm(total=pf.metadata.num_rows, desc=f"PlantDoc {pf_path.name}")
        for batch in pf.iter_batches(batch_size=256):
            cols = batch.to_pydict()
            n_rows = len(cols["class_label"])
            for i in range(n_rows):
                img_obj = cols["image"][i]
                img_bytes = img_obj.get("bytes") if isinstance(img_obj, dict) else None
                img_path = img_obj.get("path") if isinstance(img_obj, dict) else None
                ver = verify_image_bytes(img_bytes)
                all_records.append(
                    {
                        "parquet_file": pf_path.name,
                        "row_index": row_idx,
                        "class_label": cols["class_label"][i],
                        "class_idx": int(cols["class_idx"][i]),
                        "host": cols["host"][i],
                        "disease": cols["disease"][i],
                        "is_healthy": bool(cols["is_healthy"][i]),
                        "split": cols["split"][i],
                        "filename": cols["filename"][i],
                        "embedded_path": img_path,
                        **ver,
                    }
                )
                row_idx += 1
            pbar.update(n_rows)
        pbar.close()

    df = pd.DataFrame(all_records)
    if not df.empty:
        summary.update(summarize_manifest_df(df, class_col="class_label"))
        summary["splits"] = {str(k): int(v) for k, v in df["split"].value_counts(dropna=False).items()}
        summary["hosts"] = {str(k): int(v) for k, v in df["host"].value_counts(dropna=False).items()}

        # Split-by-class matrix to assess usability of existing train/test split
        split_ct = pd.crosstab(df["class_label"], df["split"]).to_dict(orient="index")
        summary["class_by_split"] = {
            str(cls): {str(sp): int(cnt) for sp, cnt in counts.items()}
            for cls, counts in split_ct.items()
        }
        train_classes = set(df[df["split"] == "train"]["class_label"].unique())
        test_classes = set(df[df["split"] == "test"]["class_label"].unique())
        summary["classes_in_train_only"] = sorted(train_classes - test_classes)
        summary["classes_in_test_only"] = sorted(test_classes - train_classes)
        summary["classes_in_both_splits"] = len(train_classes & test_classes)
        summary["class_idx_mapping"] = {
            str(k): int(v)
            for k, v in df.groupby("class_label")["class_idx"].first().sort_values().items()
        }
    return summary, df


def inspect_rice_maize(rm_dir: Path, workers: int) -> tuple[dict[str, Any], pd.DataFrame]:
    """Inspect Rice and Maize folder hierarchy, splits, classes, and images."""
    logger.info("Inspecting Rice and Maize at %s", rm_dir)
    records = []
    non_image_files = []
    top_dirs = [d.name for d in rm_dir.iterdir() if d.is_dir()]
    has_split_dirs = any(name.lower() in {"train", "val", "valid", "validation", "test"} for name in top_dirs)

    for root, dirs, files in os.walk(rm_dir):
        if any(d.lower() in {"train", "val", "valid", "validation", "test"} for d in dirs):
            has_split_dirs = True
        rel = Path(root).relative_to(rm_dir)
        parts = rel.parts
        for fn in files:
            fpath = os.path.join(root, fn)
            ext = Path(fn).suffix.lower()
            if ext not in IMAGE_EXTENSIONS:
                non_image_files.append(fpath)
                continue
            crop = parts[0] if len(parts) >= 1 else "unknown"
            category = parts[1] if len(parts) >= 2 else "unknown"
            leaf_class = parts[2] if len(parts) >= 3 else category
            full_class = f"{crop}__{category}__{leaf_class}"
            records.append(
                {
                    "crop": crop,
                    "category": category,
                    "leaf_class": leaf_class,
                    "class_name": full_class,
                    "relative_dir": str(rel),
                    "filename": fn,
                    "filepath": fpath,
                }
            )

    logger.info("Rice and Maize: verifying %d images...", len(records))
    paths_list = [r["filepath"] for r in records]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(
            tqdm(
                ex.map(verify_image_file, paths_list, chunksize=32),
                total=len(paths_list),
                desc="Rice & Maize",
            )
        )
    for rec, res in zip(records, results):
        rec.update(res)

    df = pd.DataFrame(records)
    summary = summarize_manifest_df(df, class_col="class_name")
    summary.update(
        {
            "root": str(rm_dir),
            "top_level_dirs": top_dirs,
            "has_train_val_test_dirs": has_split_dirs,
            "non_image_files_count": len(non_image_files),
            "non_image_files": non_image_files[:20],
            "by_crop_counts": {str(k): int(v) for k, v in df["crop"].value_counts().items()} if not df.empty else {},
            "by_category_counts": {str(k): int(v) for k, v in df["category"].value_counts().items()} if not df.empty else {},
        }
    )
    return summary, df


def inspect_eotg_images(eotg_dir: Path, workers: int) -> tuple[dict[str, Any], pd.DataFrame]:
    """Inspect EotG images, thumbs, STAC metadata count, and ancillary folder counts."""
    logger.info("Inspecting Eyes on the Ground at %s", eotg_dir)
    images_dir = eotg_dir / "images"
    thumbs_dir = eotg_dir / "thumbs"
    labels_dir = eotg_dir / "labels"
    stac_dir = eotg_dir / "EotG_images"
    ancillary_dir = eotg_dir / "ancillary_data"

    image_entries = [e for e in os.scandir(images_dir) if e.is_file()]
    records = []
    non_image_files = []
    for entry in image_entries:
        ext = Path(entry.name).suffix.lower()
        if ext not in IMAGE_EXTENSIONS:
            non_image_files.append(entry.path)
            continue
        records.append({"filename": entry.name, "stem": Path(entry.name).stem, "filepath": entry.path})

    logger.info("EotG images: verifying %d images...", len(records))
    paths_list = [r["filepath"] for r in records]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(
            tqdm(
                ex.map(verify_image_file, paths_list, chunksize=64),
                total=len(paths_list),
                desc="EotG images",
            )
        )
    for rec, res in zip(records, results):
        rec.update(res)

    df = pd.DataFrame(records)
    summary = summarize_manifest_df(df)
    thumbs_count = sum(1 for e in os.scandir(thumbs_dir) if e.is_file()) if thumbs_dir.exists() else 0
    labels_count = sum(1 for e in os.scandir(labels_dir) if e.is_file() and e.name.endswith(".json")) if labels_dir.exists() else 0

    stac_collections = 0
    stac_items = 0
    if stac_dir.exists():
        for region_entry in os.scandir(stac_dir):
            if region_entry.is_dir():
                stac_collections += 1
                stac_items += sum(1 for item_entry in os.scandir(region_entry.path) if item_entry.is_dir())

    ancillary_counts = {}
    if ancillary_dir.exists():
        for sub in sorted(os.scandir(ancillary_dir), key=lambda x: x.name):
            if sub.is_dir():
                ancillary_counts[sub.name] = sum(1 for f in os.scandir(sub.path) if f.is_file())

    summary.update(
        {
            "root": str(eotg_dir),
            "images_dir": str(images_dir),
            "thumbs_dir": str(thumbs_dir),
            "labels_dir": str(labels_dir),
            "thumbs_count": thumbs_count,
            "labels_json_count": labels_count,
            "stac_collections_count": stac_collections,
            "stac_item_dirs_count": stac_items,
            "ancillary_file_counts": ancillary_counts,
            "non_image_files_count": len(non_image_files),
            "non_image_files": non_image_files[:20],
        }
    )
    return summary, df


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect all four AgriClaim AI datasets.")
    parser.add_argument("--original-root", type=str, default=None, help="Root folder containing original datasets")
    parser.add_argument("--agriclaim-root", type=str, default=None, help="Root AgriClaim-AI output folder")
    parser.add_argument("--workers", type=int, default=min(12, (os.cpu_count() or 4) * 2), help="Thread pool workers")
    args = parser.parse_args()

    paths: DatasetPaths = get_paths(args.original_root, args.agriclaim_root)

    pv_summary, pv_color_df = inspect_plantvillage(paths.plantvillage_dir, workers=args.workers)
    pd_summary, pd_df = inspect_plantdoc(paths.plantdoc_dir)
    rm_summary, rm_df = inspect_rice_maize(paths.rice_maize_dir, workers=args.workers)
    eotg_summary, eotg_df = inspect_eotg_images(paths.eotg_dir, workers=args.workers)

    pv_color_df.to_parquet(paths.reports_dir / "plantvillage_color_manifest.parquet", index=False)
    pd_df.to_parquet(paths.reports_dir / "plantdoc_manifest.parquet", index=False)
    rm_df.to_parquet(paths.reports_dir / "rice_maize_manifest.parquet", index=False)
    eotg_df.to_parquet(paths.reports_dir / "eotg_images_manifest.parquet", index=False)

    inspection_summary = {
        "plantvillage": pv_summary,
        "plantdoc": pd_summary,
        "rice_and_maize": rm_summary,
        "eotg": eotg_summary,
    }
    out_json = paths.reports_dir / "inspection_summary.json"
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(inspection_summary, f, indent=2)

    logger.info("Saved inspection summary to %s", out_json)


if __name__ == "__main__":
    main()
