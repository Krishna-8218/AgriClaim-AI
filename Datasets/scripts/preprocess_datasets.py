"""Safe, leak-free preprocessing pipeline for AgriClaim AI.

Creates cleaned dataset copies in AgriClaim-AI/Datasets/processed/:
  - crop_disease/ (plantvillage_color, plantdoc, rice_and_maize + unified mapping)
  - crop_damage/ (EotG manual ground-truth damage, extent, growth_stage; farmer-grouped)
  - crop_condition/ (EotG manual ground truth separated from ML-generated proxies)

Original dataset folders are NEVER modified.
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import os
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from PIL import Image, ImageOps
from tqdm import tqdm

from config import RANDOM_SEED, DatasetPaths, get_paths
from generate_reports import UNIFIED_MODEL_A_MAPPING

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("preprocess_datasets")

DAMAGE_READABLE = {
    "G": "good_no_damage",
    "WD": "weed",
    "DR": "drought",
    "ND": "nutrient_deficient",
    "PS": "pest",
    "DS": "disease",
    "WN": "wind",
    "FD": "flood",
}

GROWTH_STAGE_READABLE = {
    "S": "sowing",
    "V": "vegetative",
    "F": "flowering",
    "M": "maturity",
}


class UnionFind:
    """Disjoint-set structure for clustering duplicate/near-duplicate specimens."""

    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def normalize_class_name(name: str) -> str:
    """Normalize arbitrary class labels into clean lowercase snake_case identifiers."""
    s = name.strip().lower()
    s = s.replace("___", "__")
    s = re.sub(r"[^a-z0-9_]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s


def extract_pv_specimen_id(class_name: str, filename: str) -> str:
    """Extract leaf specimen identifier from PlantVillage filenames to prevent augmentation leakage."""
    stem = Path(filename).stem
    if "___" in stem:
        suffix = stem.split("___", 1)[1]
    else:
        suffix = stem
    # Strip trailing augmentation / copy markers
    suffix = re.sub(r"(_final_masked|_newPixel25|_flipTB|_flipLR|_180deg|_90deg|_270deg|\s+copy(\s+\d+)?)$", "", suffix, flags=re.IGNORECASE)
    return f"{class_name}::{suffix.strip().lower()}"


def grouped_stratified_split(
    df: pd.DataFrame,
    group_col: str,
    label_col: str,
    ratios: tuple[float, float, float] = (0.70, 0.15, 0.15),
    seed: int = RANDOM_SEED,
) -> pd.Series:
    """Assign groups deterministically to train/val/test matching target class ratios without group leakage."""
    rng = np.random.default_rng(seed)
    split_names = ("train", "val", "test")
    ratios_arr = np.array(ratios, dtype=float)
    ratios_arr = ratios_arr / ratios_arr.sum()

    classes = sorted(df[label_col].astype(str).unique())
    cls_to_idx = {c: i for i, c in enumerate(classes)}
    total_cls_counts = np.zeros(len(classes), dtype=float)
    for c, cnt in df[label_col].astype(str).value_counts().items():
        total_cls_counts[cls_to_idx[c]] = float(cnt)

    # Build group vectors
    groups: list[tuple[Any, int, np.ndarray, float]] = []
    for g_id, grp in df.groupby(group_col, sort=True):
        vec = np.zeros(len(classes), dtype=float)
        for c, cnt in grp[label_col].astype(str).value_counts().items():
            vec[cls_to_idx[c]] = float(cnt)
        # Deterministic jitter tie-breaker
        groups.append((g_id, int(len(grp)), vec, float(rng.random())))

    # Assign rarest classes / largest groups first so minority classes get balanced coverage
    groups.sort(key=lambda item: (-item[1], item[3]))

    assigned_counts = np.zeros((3, len(classes)), dtype=float)
    target_counts = np.outer(ratios_arr, total_cls_counts)
    group_to_split: dict[Any, str] = {}

    for g_id, g_size, vec, _ in groups:
        active = vec > 0
        best_split = 0
        best_score = float("inf")
        for s_idx in range(3):
            if ratios_arr[s_idx] <= 0.0:
                continue
            old_counts = assigned_counts[s_idx, active]
            new_counts = old_counts + vec[active]
            tgt = target_counts[s_idx, active]
            denom = np.maximum(tgt, 1.0)
            old_err = np.sum(((old_counts - tgt) / denom) ** 2)
            new_err = np.sum(((new_counts - tgt) / denom) ** 2)
            # Marginal reduction in squared relative error across active classes, plus tiny-class guard
            tiny_penalty = np.sum(np.where((tgt < 0.75) & (s_idx > 0), 10.0, 0.0))
            # Also track global total split balance so large multi-class groups respect target split totals
            tot_tgt = max(float(target_counts[s_idx].sum()), 1.0)
            tot_old = float(assigned_counts[s_idx].sum())
            tot_new = tot_old + float(g_size)
            tot_delta = ((tot_new - tot_tgt) / tot_tgt) ** 2 - ((tot_old - tot_tgt) / tot_tgt) ** 2
            score = (new_err - old_err) + 0.5 * tot_delta + tiny_penalty
            if score < best_score:
                best_score = score
                best_split = s_idx
        assigned_counts[best_split] += vec
        group_to_split[g_id] = split_names[best_split]

    return df[group_col].map(group_to_split)


def save_rgb_jpeg_from_file(task: tuple[str, str]) -> tuple[str, bool, str | None]:
    """Read image from disk, normalize EXIF + RGB mode, and write clean JPEG."""
    src, dst = task
    try:
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        with Image.open(src) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
                bg = Image.new("RGB", img.size, (255, 255, 255))
                rgba = img.convert("RGBA")
                bg.paste(rgba, mask=rgba.split()[3])
                out = bg
            elif img.mode != "RGB":
                out = img.convert("RGB")
            else:
                out = img
            out.save(dst, format="JPEG", quality=95)
        return dst, True, None
    except Exception as exc:
        return dst, False, f"{type(exc).__name__}: {exc}"


def save_rgb_jpeg_from_bytes(raw_bytes: bytes, dst: str) -> tuple[bool, str | None]:
    """Decode raw bytes, normalize EXIF + RGB mode, and write clean JPEG."""
    try:
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
                bg = Image.new("RGB", img.size, (255, 255, 255))
                rgba = img.convert("RGBA")
                bg.paste(rgba, mask=rgba.split()[3])
                out = bg
            elif img.mode != "RGB":
                out = img.convert("RGB")
            else:
                out = img
            out.save(dst, format="JPEG", quality=95)
        return True, None
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _build_mapping_lookup() -> dict[tuple[str, str], tuple[str, str]]:
    return {(src, orig): (uni, conf) for src, orig, uni, conf, _ in UNIFIED_MODEL_A_MAPPING}


def preprocess_plantvillage(paths: DatasetPaths, workers: int, mapping: dict[tuple[str, str], tuple[str, str]]) -> pd.DataFrame:
    """Clean, deduplicate, specimen-group, split, and copy PlantVillage raw/color."""
    logger.info("Preprocessing PlantVillage (raw/color)...")
    out_root = paths.processed_dir / "crop_disease" / "plantvillage_color"
    out_root.mkdir(parents=True, exist_ok=True)

    df = pd.read_parquet(paths.reports_dir / "plantvillage_color_manifest.parquet")
    removed: list[dict[str, Any]] = []

    # 1. Drop corrupted
    corrupted = df[~df["valid"].fillna(False)]
    for _, r in corrupted.iterrows():
        removed.append({"filepath": r["filepath"], "class_name": r["class_name"], "reason": f"corrupted:{r['error']}"})
    df = df[df["valid"].fillna(False)].copy().reset_index(drop=True)

    # 2. Drop exact SHA-256 duplicates (keep deterministic first sorted by filepath)
    df = df.sort_values("filepath").reset_index(drop=True)
    dup_mask = df["sha256"].duplicated(keep="first")
    for _, r in df[dup_mask].iterrows():
        removed.append({"filepath": r["filepath"], "class_name": r["class_name"], "reason": f"exact_sha256_duplicate:{r['sha256'][:12]}"})
    df = df[~dup_mask].copy().reset_index(drop=True)

    # 3. Specimen-level grouping + same-class near-dup clustering (dHash <= 2)
    df["specimen_group"] = [extract_pv_specimen_id(c, f) for c, f in zip(df["class_name"], df["filename"])]
    uf = UnionFind(len(df))
    # Union by specimen_group
    spec_first: dict[str, int] = {}
    for i, sg in enumerate(df["specimen_group"]):
        if sg in spec_first:
            uf.union(spec_first[sg], i)
        else:
            spec_first[sg] = i
    # Union by same-class near-dups from duplicates csv (hamming_dist <= 2)
    path_to_idx = {p: i for i, p in enumerate(df["filepath"])}
    dup_csv = paths.image_quality_dir / "plantvillage_duplicates.csv"
    if dup_csv.exists():
        ddf = pd.read_csv(dup_csv)
        same_cls_near = ddf[(ddf["dup_type"] == "near_dhash") & (ddf["hamming_dist"] <= 2) & (~ddf["cross_label"].astype(bool))]
        for _, r in same_cls_near.iterrows():
            ia = path_to_idx.get(r["item_a"])
            ib = path_to_idx.get(r["item_b"])
            if ia is not None and ib is not None:
                uf.union(ia, ib)
    df["leak_group_id"] = [f"pv_grp_{uf.find(i)}" for i in range(len(df))]

    # 4. Normalize labels & unified mapping
    df["normalized_class"] = df["class_name"].map(normalize_class_name)
    df["unified_class"] = [mapping.get(("PlantVillage", c), (normalize_class_name(c), "unmapped"))[0] for c in df["class_name"]]
    df["mapping_confidence"] = [mapping.get(("PlantVillage", c), (normalize_class_name(c), "unmapped"))[1] for c in df["class_name"]]

    # 5. Grouped stratified split
    df["split"] = grouped_stratified_split(df, group_col="leak_group_id", label_col="normalized_class", ratios=(0.70, 0.15, 0.15), seed=RANDOM_SEED)

    # 6. Copy/standardize images
    tasks = []
    dst_paths = []
    for _, r in df.iterrows():
        stem = Path(r["filename"]).stem
        dst = out_root / r["split"] / r["normalized_class"] / f"{stem}.jpg"
        tasks.append((r["filepath"], str(dst)))
        dst_paths.append(str(dst))
    df["clean_filepath"] = dst_paths

    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(tqdm(ex.map(save_rgb_jpeg_from_file, tasks, chunksize=64), total=len(tasks), desc="Copy PV color"))
    failed = [(d, err) for d, ok, err in results if not ok]
    if failed:
        logger.warning("PlantVillage copy failures: %d", len(failed))

    df.to_csv(out_root / "metadata.csv", index=False)
    pd.DataFrame(removed).to_csv(out_root / "removed_records.csv", index=False)
    split_summary = {
        "total_clean": int(len(df)),
        "removed_count": len(removed),
        "splits": {str(k): int(v) for k, v in df["split"].value_counts().items()},
        "unique_leak_groups": int(df["leak_group_id"].nunique()),
        "classes": int(df["normalized_class"].nunique()),
    }
    (out_root / "split_summary.json").write_text(json.dumps(split_summary, indent=2), encoding="utf-8")
    return df


def preprocess_plantdoc(paths: DatasetPaths, mapping: dict[tuple[str, str], tuple[str, str]]) -> pd.DataFrame:
    """Clean, deduplicate, resolve cross-split leakage, standardize RGB, and export PlantDoc."""
    logger.info("Preprocessing PlantDoc...")
    out_root = paths.processed_dir / "crop_disease" / "plantdoc"
    out_root.mkdir(parents=True, exist_ok=True)

    df = pd.read_parquet(paths.reports_dir / "plantdoc_manifest.parquet")
    df["uid"] = [f"{pf}:{ri}:{fn}" for pf, ri, fn in zip(df["parquet_file"], df["row_index"], df["filename"])]
    removed_uids: dict[str, str] = {}

    # 1. Corrupted
    for _, r in df[~df["valid"].fillna(False)].iterrows():
        removed_uids[r["uid"]] = f"corrupted:{r['error']}"

    # 2. Exact SHA-256 duplicates:
    #    - If cross_label (conflicting ground truth), remove ALL copies in group to avoid label noise
    #    - If same label, keep test copy if present (else first train copy) and drop extra copies
    valid_df = df[df["valid"].fillna(False)].copy()
    for sha, grp in valid_df.groupby("sha256"):
        if len(grp) <= 1:
            continue
        if grp["class_label"].nunique() > 1:
            for uid in grp["uid"]:
                removed_uids[uid] = f"exact_dup_conflicting_label:{sha[:12]}"
        else:
            # Prefer keeping test split copy if any, else first
            grp_sorted = grp.sort_values(by=["split", "uid"], ascending=[True, True])  # 'test' < 'train' alphabetically
            for uid in grp_sorted["uid"].iloc[1:]:
                removed_uids[uid] = f"exact_dup_cross_split_or_redundant:{sha[:12]}"

    # 3. Near-duplicate cross-split leakage (dHash <= 3) from duplicates csv
    dup_csv = paths.image_quality_dir / "plantdoc_duplicates.csv"
    if dup_csv.exists():
        ddf = pd.read_csv(dup_csv)
        uid_split = dict(zip(df["uid"], df["split"]))
        near_cs = ddf[(ddf["dup_type"] == "near_dhash") & (ddf["cross_split"].astype(bool))]
        for _, r in near_cs.iterrows():
            ua, ub = r["item_a"], r["item_b"]
            if ua in removed_uids or ub in removed_uids:
                continue
            # Remove the train copy (keep test untouched unless cross-label conflict? drop train to eliminate leakage)
            if uid_split.get(ua) == "train":
                removed_uids[ua] = f"near_dup_cross_split_leakage_with:{ub}"
            elif uid_split.get(ub) == "train":
                removed_uids[ub] = f"near_dup_cross_split_leakage_with:{ua}"

    removed_rows = df[df["uid"].isin(removed_uids)].copy()
    removed_rows["reason"] = removed_rows["uid"].map(removed_uids)
    removed_rows[["uid", "class_label", "split", "filename", "reason"]].to_csv(out_root / "removed_records.csv", index=False)

    clean_df = df[df["valid"].fillna(False) & (~df["uid"].isin(removed_uids))].copy().reset_index(drop=True)

    # Build near-dup clusters within remaining train rows so train/val split has zero near-dup leakage
    uid_to_idx = {u: i for i, u in enumerate(clean_df["uid"])}
    uf = UnionFind(len(clean_df))
    if dup_csv.exists():
        ddf = pd.read_csv(dup_csv)
        near_in = ddf[(ddf["dup_type"] == "near_dhash") & (~ddf["cross_split"].astype(bool))]
        for _, r in near_in.iterrows():
            ia = uid_to_idx.get(r["item_a"])
            ib = uid_to_idx.get(r["item_b"])
            if ia is not None and ib is not None:
                uf.union(ia, ib)
    clean_df["leak_group_id"] = [f"pd_grp_{uf.find(i)}" for i in range(len(clean_df))]

    clean_df["normalized_class"] = clean_df["class_label"].map(normalize_class_name)
    clean_df["unified_class"] = [mapping.get(("PlantDoc", c), (normalize_class_name(c), "unmapped"))[0] for c in clean_df["class_label"]]
    clean_df["mapping_confidence"] = [mapping.get(("PlantDoc", c), (normalize_class_name(c), "unmapped"))[1] for c in clean_df["class_label"]]

    # Preserve original test split; split remaining train into train (85%) / val (15%)
    train_mask = clean_df["split"] == "train"
    train_sub = clean_df[train_mask].copy()
    # Classes with < 2 groups in train (e.g. Tomato two spotted spider mites leaf = 2 samples) stay in train
    train_val_split = grouped_stratified_split(train_sub, group_col="leak_group_id", label_col="normalized_class", ratios=(0.85, 0.15, 0.0), seed=RANDOM_SEED)
    clean_df.loc[train_mask, "final_split"] = train_val_split.values
    clean_df.loc[~train_mask, "final_split"] = "test"
    # Guarantee tiny class (<= 2 total samples) stays in train
    cls_counts = clean_df["normalized_class"].value_counts()
    tiny_classes = set(cls_counts[cls_counts <= 2].index)
    clean_df.loc[clean_df["normalized_class"].isin(tiny_classes), "final_split"] = "train"
    clean_df["split"] = clean_df["final_split"]

    # Stream parquet bytes once and save cleaned RGB JPEGs
    uid_to_dst: dict[str, str] = {}
    for _, r in clean_df.iterrows():
        safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(str(r["filename"])).stem)[:60]
        dst = out_root / r["split"] / r["normalized_class"] / f"{r['parquet_file'].split('-')[1]}_{r['row_index']:04d}_{safe_stem}.jpg"
        uid_to_dst[r["uid"]] = str(dst)
    clean_df["clean_filepath"] = clean_df["uid"].map(uid_to_dst)

    for pf_path in sorted(paths.plantdoc_dir.glob("*.parquet")):
        pf = pq.ParquetFile(pf_path)
        row_idx = 0
        for batch in pf.iter_batches(batch_size=256):
            cols = batch.to_pydict()
            for i in range(len(cols["class_label"])):
                uid = f"{pf_path.name}:{row_idx}:{cols['filename'][i]}"
                if uid in uid_to_dst:
                    raw = cols["image"][i]["bytes"]
                    ok, err = save_rgb_jpeg_from_bytes(raw, uid_to_dst[uid])
                    if not ok:
                        logger.warning("Failed saving PlantDoc %s: %s", uid, err)
                row_idx += 1

    clean_df.to_csv(out_root / "metadata.csv", index=False)
    split_summary = {
        "total_clean": int(len(clean_df)),
        "removed_count": int(len(removed_rows)),
        "splits": {str(k): int(v) for k, v in clean_df["split"].value_counts().items()},
        "classes": int(clean_df["normalized_class"].nunique()),
        "tiny_classes_train_only": sorted(tiny_classes),
    }
    (out_root / "split_summary.json").write_text(json.dumps(split_summary, indent=2), encoding="utf-8")
    return clean_df


def preprocess_rice_maize(paths: DatasetPaths, workers: int, mapping: dict[tuple[str, str], tuple[str, str]]) -> pd.DataFrame:
    """Clean, deduplicate, cluster near-dups, stratified-split, and standardize Rice & Maize."""
    logger.info("Preprocessing Rice and Maize...")
    out_root = paths.processed_dir / "crop_disease" / "rice_and_maize"
    out_root.mkdir(parents=True, exist_ok=True)

    df = pd.read_parquet(paths.reports_dir / "rice_maize_manifest.parquet")
    removed: list[dict[str, Any]] = []

    for _, r in df[~df["valid"].fillna(False)].iterrows():
        removed.append({"filepath": r["filepath"], "class_name": r["class_name"], "reason": f"corrupted:{r['error']}"})
    df = df[df["valid"].fillna(False)].copy().sort_values("filepath").reset_index(drop=True)

    dup_mask = df["sha256"].duplicated(keep="first")
    for _, r in df[dup_mask].iterrows():
        removed.append({"filepath": r["filepath"], "class_name": r["class_name"], "reason": f"exact_sha256_duplicate:{r['sha256'][:12]}"})
    df = df[~dup_mask].copy().reset_index(drop=True)

    # Cluster near-duplicates so pairs stay in the same split
    path_to_idx = {p: i for i, p in enumerate(df["filepath"])}
    uf = UnionFind(len(df))
    dup_csv = paths.image_quality_dir / "rice_maize_duplicates.csv"
    if dup_csv.exists():
        ddf = pd.read_csv(dup_csv)
        near = ddf[ddf["dup_type"] == "near_dhash"]
        for _, r in near.iterrows():
            ia = path_to_idx.get(r["item_a"])
            ib = path_to_idx.get(r["item_b"])
            if ia is not None and ib is not None:
                uf.union(ia, ib)
    df["leak_group_id"] = [f"rm_grp_{uf.find(i)}" for i in range(len(df))]

    df["normalized_class"] = [mapping.get(("Rice_and_Maize", c), (normalize_class_name(c), "unmapped"))[0] for c in df["class_name"]]
    df["unified_class"] = df["normalized_class"]
    df["mapping_confidence"] = [mapping.get(("Rice_and_Maize", c), (normalize_class_name(c), "unmapped"))[1] for c in df["class_name"]]

    df["split"] = grouped_stratified_split(df, group_col="leak_group_id", label_col="normalized_class", ratios=(0.70, 0.15, 0.15), seed=RANDOM_SEED)

    tasks = []
    dst_paths = []
    for idx, r in df.iterrows():
        stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(r["filename"]).stem)
        dst = out_root / r["split"] / r["normalized_class"] / f"{stem}_{idx:04d}.jpg"
        tasks.append((r["filepath"], str(dst)))
        dst_paths.append(str(dst))
    df["clean_filepath"] = dst_paths

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(tqdm(ex.map(save_rgb_jpeg_from_file, tasks, chunksize=16), total=len(tasks), desc="Copy Rice & Maize"))

    df.to_csv(out_root / "metadata.csv", index=False)
    pd.DataFrame(removed).to_csv(out_root / "removed_records.csv", index=False)
    split_summary = {
        "total_clean": int(len(df)),
        "removed_count": len(removed),
        "splits": {str(k): int(v) for k, v in df["split"].value_counts().items()},
        "classes": int(df["normalized_class"].nunique()),
    }
    (out_root / "split_summary.json").write_text(json.dumps(split_summary, indent=2), encoding="utf-8")
    return df


def _bin_extent(val: float) -> str:
    if val == 0:
        return "none_0"
    if val <= 20:
        return "low_10_20"
    if val <= 50:
        return "moderate_30_50"
    return "severe_60_100"


def preprocess_eotg_damage_and_condition(paths: DatasetPaths, workers: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """Prepare Model B (crop_damage) and Model C (crop_condition) from EotG with farmer-grouped splits."""
    logger.info("Preprocessing EotG for Model B (crop_damage) and Model C (crop_condition)...")
    dmg_root = paths.processed_dir / "crop_damage"
    cond_root = paths.processed_dir / "crop_condition"
    (cond_root / "manual_ground_truth").mkdir(parents=True, exist_ok=True)
    (cond_root / "ml_generated_proxy").mkdir(parents=True, exist_ok=True)

    ann_df = pd.read_parquet(paths.reports_dir / "eotg_annotations_manifest.parquet")
    img_df = pd.read_parquet(paths.reports_dir / "eotg_images_manifest.parquet")
    merged = ann_df.merge(img_df[["filename", "filepath", "valid", "width", "height", "sha256"]], on="filename", how="inner")

    # Separate ML-generated columns with explicit prefix so they are never confused with manual labels
    ml_cols = [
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

    # Filter manual ground-truth records
    has_manual = (
        merged["valid"].fillna(False)
        & merged["damage"].notna()
        & (merged["damage"].astype(str).str.strip() != "")
        & merged["extent"].notna()
        & merged["growth_stage"].notna()
        & (merged["growth_stage"].astype(str).str.strip() != "")
    )
    unlabeled = merged[~has_manual].copy()
    unlabeled[["filename", "farmer_unique_id", "site_id", "crop_name", "damage", "extent", "growth_stage"]].to_csv(
        dmg_root / "unlabeled_excluded.csv", index=False
    )

    clean = merged[has_manual].copy().reset_index(drop=True)
    clean["damage"] = clean["damage"].astype(str).str.strip()
    clean["damage_readable"] = clean["damage"].map(lambda x: DAMAGE_READABLE.get(x, x))
    clean["growth_stage"] = clean["growth_stage"].astype(str).str.strip()
    clean["growth_stage_readable"] = clean["growth_stage"].map(lambda x: GROWTH_STAGE_READABLE.get(x, x))
    clean["extent"] = pd.to_numeric(clean["extent"], errors="coerce")
    clean["extent_bin"] = clean["extent"].map(_bin_extent)
    clean["is_rare_tail"] = clean["damage"].isin(["WN", "FD"])

    # Cluster farmer_unique_id + any near-dup pairs across farmers
    fn_to_idx = {fn: i for i, fn in enumerate(clean["filename"])}
    uf = UnionFind(len(clean))
    farmer_first: dict[str, int] = {}
    for i, fid in enumerate(clean["farmer_unique_id"].astype(str)):
        if fid in farmer_first:
            uf.union(farmer_first[fid], i)
        else:
            farmer_first[fid] = i
    dup_csv = paths.image_quality_dir / "eotg_duplicates.csv"
    if dup_csv.exists():
        ddf = pd.read_csv(dup_csv)
        for _, r in ddf.iterrows():
            ia = fn_to_idx.get(r["item_a"])
            ib = fn_to_idx.get(r["item_b"])
            if ia is not None and ib is not None:
                uf.union(ia, ib)
    clean["leak_group_id"] = [f"eotg_grp_{uf.find(i)}" for i in range(len(clean))]

    # Grouped stratified 70 / 15 / 15 split by damage across farmer groups
    clean["split"] = grouped_stratified_split(clean, group_col="leak_group_id", label_col="damage", ratios=(0.70, 0.15, 0.15), seed=RANDOM_SEED)

    # Copy cleaned images to processed/crop_damage/{split}/{damage}/{filename}
    tasks = []
    dst_paths = []
    for _, r in clean.iterrows():
        dst = dmg_root / r["split"] / r["damage"] / f"{Path(r['filename']).stem}.jpg"
        tasks.append((r["filepath"], str(dst)))
        dst_paths.append(str(dst))
    clean["clean_filepath"] = dst_paths

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(tqdm(ex.map(save_rgb_jpeg_from_file, tasks, chunksize=64), total=len(tasks), desc="Copy EotG manual"))

    # Rename ML cols with ml_ref_ prefix in Model B metadata
    dmg_df = clean.rename(columns={c: f"ml_ref_{c}" for c in ml_cols})
    dmg_df.to_csv(dmg_root / "metadata.csv", index=False)
    for sp in ("train", "val", "test"):
        dmg_df[dmg_df["split"] == sp].to_csv(dmg_root / f"{sp}.csv", index=False)

    dmg_summary = {
        "total_manual_records": int(len(dmg_df)),
        "excluded_unlabeled_records": int(len(unlabeled)),
        "splits": {str(k): int(v) for k, v in dmg_df["split"].value_counts().items()},
        "damage_by_split": pd.crosstab(dmg_df["damage"], dmg_df["split"]).to_dict(orient="index"),
        "growth_stage_by_split": pd.crosstab(dmg_df["growth_stage"], dmg_df["split"]).to_dict(orient="index"),
        "unique_farmer_leak_groups": int(dmg_df["leak_group_id"].nunique()),
    }
    dmg_summary["damage_by_split"] = {str(k): {str(sk): int(sv) for sk, sv in v.items()} for k, v in dmg_summary["damage_by_split"].items()}
    dmg_summary["growth_stage_by_split"] = {str(k): {str(sk): int(sv) for sk, sv in v.items()} for k, v in dmg_summary["growth_stage_by_split"].items()}
    (dmg_root / "split_summary.json").write_text(json.dumps(dmg_summary, indent=2), encoding="utf-8")

    # Model C: crop_condition — strictly separate manual ground truth vs ML-generated proxy
    cond_manual = clean[
        [
            "filename",
            "clean_filepath",
            "farmer_unique_id",
            "site_id",
            "leak_group_id",
            "split",
            "crop_name",
            "season",
            "spatial_location",
            "date",
            "growth_stage",
            "growth_stage_readable",
            "damage",
            "damage_readable",
            "extent",
        ]
    ].copy()
    cond_manual["label_provenance"] = "manual_ground_truth"
    cond_manual["is_good_condition"] = cond_manual["damage"] == "G"
    cond_manual["is_weed_disturbance"] = cond_manual["damage"] == "WD"
    cond_manual["is_drought_disturbance"] = cond_manual["damage"] == "DR"
    cond_manual["is_nutrient_deficient"] = cond_manual["damage"] == "ND"
    cond_manual.to_csv(cond_root / "manual_ground_truth" / "metadata.csv", index=False)
    for sp in ("train", "val", "test"):
        cond_manual[cond_manual["split"] == sp].to_csv(cond_root / "manual_ground_truth" / f"{sp}.csv", index=False)

    # ML-generated proxy dataset (25,369 rows with ML probabilities, explicitly flagged)
    has_ml = merged["drought_probability"].notna()
    ml_proxy = merged[has_ml][
        [
            "filename",
            "filepath",
            "farmer_unique_id",
            "site_id",
            "crop_name",
            "season",
            "spatial_location",
            "date",
            "damage",
            "growth_stage",
        ]
        + ml_cols
    ].copy()
    ml_proxy["label_provenance"] = "MACHINE_GENERATED_PROXY_NOT_GROUND_TRUTH"
    # Attach split for farmers already assigned in manual split
    farmer_split_map = dict(zip(clean["farmer_unique_id"].astype(str), clean["split"]))
    ml_proxy["manual_split_if_farmer_present"] = ml_proxy["farmer_unique_id"].astype(str).map(farmer_split_map).fillna("unassigned_unlabeled_farmer")
    ml_proxy.to_csv(cond_root / "ml_generated_proxy" / "ml_proxy_annotations.csv", index=False)

    cond_summary = {
        "manual_ground_truth_records": int(len(cond_manual)),
        "ml_generated_proxy_records": int(len(ml_proxy)),
        "manual_splits": {str(k): int(v) for k, v in cond_manual["split"].value_counts().items()},
        "manual_binary_condition_positives": {
            "is_good_condition": int(cond_manual["is_good_condition"].sum()),
            "is_weed_disturbance": int(cond_manual["is_weed_disturbance"].sum()),
            "is_drought_disturbance": int(cond_manual["is_drought_disturbance"].sum()),
            "is_nutrient_deficient": int(cond_manual["is_nutrient_deficient"].sum()),
        },
        "note": "Cleaned images for manual_ground_truth live in processed/crop_damage/{split}/{damage}/ to avoid duplicating 21,542 identical JPEGs.",
    }
    (cond_root / "split_summary.json").write_text(json.dumps(cond_summary, indent=2), encoding="utf-8")
    return dmg_summary, cond_summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Preprocess cleaned AgriClaim AI datasets without modifying originals.")
    parser.add_argument("--original-root", type=str, default=None, help="Root folder containing original datasets")
    parser.add_argument("--agriclaim-root", type=str, default=None, help="Root AgriClaim-AI output folder")
    parser.add_argument("--workers", type=int, default=min(12, (os.cpu_count() or 4) * 2), help="Thread pool workers")
    args = parser.parse_args()

    paths = get_paths(args.original_root, args.agriclaim_root)
    mapping = _build_mapping_lookup()

    pv_df = preprocess_plantvillage(paths, workers=args.workers, mapping=mapping)
    pd_df = preprocess_plantdoc(paths, mapping=mapping)
    rm_df = preprocess_rice_maize(paths, workers=args.workers, mapping=mapping)

    # Save unified Model A mapping & combined index (without merging raw folders)
    cd_root = paths.processed_dir / "crop_disease"
    pd.DataFrame(
        UNIFIED_MODEL_A_MAPPING,
        columns=["source_dataset", "original_class", "unified_class", "mapping_confidence", "notes"],
    ).to_csv(cd_root / "unified_class_mapping.csv", index=False)

    idx_frames = []
    for src, frame, orig_col, dom in [
        ("PlantVillage", pv_df, "class_name", "lab_controlled"),
        ("PlantDoc", pd_df, "class_label", "field_web"),
        ("Rice_and_Maize", rm_df, "class_name", "field_highres"),
    ]:
        sub = frame[["clean_filepath", "split", "normalized_class", "unified_class", "mapping_confidence"]].copy()
        sub["source_dataset"] = src
        sub["domain_type"] = dom
        sub["original_class"] = frame[orig_col]
        idx_frames.append(sub)
    unified_idx = pd.concat(idx_frames, ignore_index=True)
    unified_idx.to_csv(cd_root / "unified_metadata.csv", index=False)

    dmg_summary, cond_summary = preprocess_eotg_damage_and_condition(paths, workers=args.workers)

    overall_prep_summary = {
        "random_seed": RANDOM_SEED,
        "crop_disease": {
            "plantvillage_color": json.loads((cd_root / "plantvillage_color" / "split_summary.json").read_text()),
            "plantdoc": json.loads((cd_root / "plantdoc" / "split_summary.json").read_text()),
            "rice_and_maize": json.loads((cd_root / "rice_and_maize" / "split_summary.json").read_text()),
        },
        "crop_damage": dmg_summary,
        "crop_condition": cond_summary,
    }
    (paths.reports_dir / "preprocessing_summary.json").write_text(json.dumps(overall_prep_summary, indent=2), encoding="utf-8")
    logger.info("Preprocessing completed cleanly. Summary saved to %s", paths.reports_dir / "preprocessing_summary.json")


if __name__ == "__main__":
    main()
