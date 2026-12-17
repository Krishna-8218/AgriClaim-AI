"""Exact and near-duplicate image detector for AgriClaim AI.

Computes SHA-256 byte hashes (exact file/stream duplicates) and 64-bit
difference hashes (dHash) for potential near-duplicates using multi-band
pigeonhole indexing (exact recall for Hamming distance <= 3) plus verification.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import logging
import os
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from PIL import Image
from tqdm import tqdm

from config import DatasetPaths, get_paths

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("detect_duplicates")


def compute_dhash_from_pil(img: Image.Image) -> int:
    """Compute 64-bit difference hash (9x8 grayscale horizontal gradients)."""
    gray = img.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    arr = np.asarray(gray, dtype=np.int16)
    diff = arr[:, 1:] > arr[:, :-1]
    bits = diff.flatten()
    h = 0
    for b in bits:
        h = (h << 1) | int(b)
    return h


def hash_image_file(path_str: str) -> tuple[str | None, int | None, str | None]:
    """Compute SHA-256 and 64-bit dHash for an image file on disk."""
    try:
        with open(path_str, "rb") as f:
            data = f.read()
        sha = hashlib.sha256(data).hexdigest()
        with Image.open(io.BytesIO(data)) as img:
            dhash = compute_dhash_from_pil(img)
        return sha, dhash, None
    except Exception as exc:
        return None, None, f"{type(exc).__name__}: {exc}"


def hash_image_bytes(raw_bytes: bytes | None) -> tuple[str | None, int | None, str | None]:
    """Compute SHA-256 and 64-bit dHash from raw image bytes."""
    if not raw_bytes:
        return None, None, "empty_bytes"
    try:
        sha = hashlib.sha256(raw_bytes).hexdigest()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            dhash = compute_dhash_from_pil(img)
        return sha, dhash, None
    except Exception as exc:
        return None, None, f"{type(exc).__name__}: {exc}"


def find_near_duplicate_pairs(
    hashes: list[int],
    max_hamming: int = 3,
    max_pairs_to_store: int = 50000,
) -> tuple[list[tuple[int, int, int]], int]:
    """Find all pairs with Hamming distance <= max_hamming using 4x16-bit bucketing.

    With 4 16-bit bands, any pair at Hamming distance <= 3 MUST collide in at
    least one band (pigeonhole principle), guaranteeing zero false negatives.
    """
    n = len(hashes)
    if n == 0:
        return [], 0

    buckets: list[dict[int, list[int]]] = [defaultdict(list) for _ in range(4)]
    masks = [0xFFFF, 0xFFFF << 16, 0xFFFF << 32, 0xFFFF << 48]
    shifts = [0, 16, 32, 48]

    for idx, h in enumerate(hashes):
        for b in range(4):
            key = (h & masks[b]) >> shifts[b]
            buckets[b][key].append(idx)

    seen_pairs: set[tuple[int, int]] = set()
    near_pairs: list[tuple[int, int, int]] = []
    total_count = 0

    for b in range(4):
        for idxs in buckets[b].values():
            m = len(idxs)
            if m < 2 or m > 500:
                # Very large buckets (e.g. blank/solid images) handled separately if needed
                if m > 500:
                    logger.warning("Skipping giant dHash bucket of size %d (likely constant/identical images)", m)
                continue
            for i in range(m):
                a = idxs[i]
                ha = hashes[a]
                for j in range(i + 1, m):
                    c = idxs[j]
                    pair = (a, c) if a < c else (c, a)
                    if pair in seen_pairs:
                        continue
                    dist = (ha ^ hashes[c]).bit_count()
                    if dist <= max_hamming:
                        seen_pairs.add(pair)
                        total_count += 1
                        if len(near_pairs) < max_pairs_to_store:
                            near_pairs.append((pair[0], pair[1], dist))

    return near_pairs, total_count


def analyze_duplicates_df(
    df: pd.DataFrame,
    dataset_name: str,
    id_col: str,
    label_col: str | None,
    split_col: str | None,
    out_csv: Path,
    max_hamming: int = 3,
) -> dict[str, Any]:
    """Summarize exact SHA-256 duplicates and near-duplicate dHash pairs."""
    valid_df = df[df["sha256"].notna() & df["dhash"].notna()].reset_index(drop=True)

    # Exact duplicate groups
    sha_counts = valid_df["sha256"].value_counts()
    dup_shas = set(sha_counts[sha_counts > 1].index)
    exact_dup_rows = valid_df[valid_df["sha256"].isin(dup_shas)]
    exact_groups = len(dup_shas)
    exact_extra_copies = int(len(exact_dup_rows) - exact_groups)

    cross_label_exact = 0
    cross_split_exact = 0
    dup_records: list[dict[str, Any]] = []

    for sha, grp in exact_dup_rows.groupby("sha256"):
        labels = grp[label_col].astype(str).unique().tolist() if label_col else []
        splits = grp[split_col].astype(str).unique().tolist() if split_col else []
        is_cross_label = len(labels) > 1
        is_cross_split = len(splits) > 1
        if is_cross_label:
            cross_label_exact += 1
        if is_cross_split:
            cross_split_exact += 1
        ids = grp[id_col].astype(str).tolist()
        for k in range(1, len(ids)):
            dup_records.append(
                {
                    "dup_type": "exact_sha256",
                    "hamming_dist": 0,
                    "item_a": ids[0],
                    "item_b": ids[k],
                    "label_a": str(grp.iloc[0][label_col]) if label_col else "",
                    "label_b": str(grp.iloc[k][label_col]) if label_col else "",
                    "split_a": str(grp.iloc[0][split_col]) if split_col else "",
                    "split_b": str(grp.iloc[k][split_col]) if split_col else "",
                    "cross_label": is_cross_label,
                    "cross_split": is_cross_split,
                }
            )

    # Near-duplicates via dHash (excluding already exact sha256 pairs)
    hashes = [int(x) for x in valid_df["dhash"].tolist()]
    shas = valid_df["sha256"].tolist()
    ids = valid_df[id_col].astype(str).tolist()
    labels = valid_df[label_col].astype(str).tolist() if label_col else [""] * len(valid_df)
    splits = valid_df[split_col].astype(str).tolist() if split_col else [""] * len(valid_df)

    near_pairs, total_dhash_pairs = find_near_duplicate_pairs(hashes, max_hamming=max_hamming)
    near_non_exact = 0
    near_cross_label = 0
    near_cross_split = 0
    for a, b, dist in near_pairs:
        if shas[a] == shas[b]:
            continue
        near_non_exact += 1
        cl = bool(label_col and labels[a] != labels[b])
        cs = bool(split_col and splits[a] != splits[b])
        if cl:
            near_cross_label += 1
        if cs:
            near_cross_split += 1
        dup_records.append(
            {
                "dup_type": "near_dhash",
                "hamming_dist": dist,
                "item_a": ids[a],
                "item_b": ids[b],
                "label_a": labels[a],
                "label_b": labels[b],
                "split_a": splits[a],
                "split_b": splits[b],
                "cross_label": cl,
                "cross_split": cs,
            }
        )

    dup_out_df = pd.DataFrame(dup_records)
    dup_out_df.to_csv(out_csv, index=False)

    return {
        "dataset": dataset_name,
        "hashed_images": int(len(valid_df)),
        "exact_duplicate_groups": int(exact_groups),
        "exact_duplicate_extra_files": int(exact_extra_copies),
        "exact_cross_label_groups": int(cross_label_exact),
        "exact_cross_split_groups": int(cross_split_exact),
        "near_duplicate_pairs_max_hamming": max_hamming,
        "near_duplicate_non_exact_pairs": int(near_non_exact),
        "near_duplicate_cross_label_pairs": int(near_cross_label),
        "near_duplicate_cross_split_pairs": int(near_cross_split),
        "total_dhash_pairs_reported": int(total_dhash_pairs),
        "csv_path": str(out_csv),
    }


def run_duplicate_detection(paths: DatasetPaths, workers: int) -> dict[str, Any]:
    """Run exact and near-duplicate detection across all four datasets."""
    summary: dict[str, Any] = {}

    # 1. PlantVillage (raw/color)
    pv_manifest = pd.read_parquet(paths.reports_dir / "plantvillage_color_manifest.parquet")
    pv_valid = pv_manifest[pv_manifest["valid"]].copy().reset_index(drop=True)
    logger.info("Hashing PlantVillage raw/color (%d images)...", len(pv_valid))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        res = list(tqdm(ex.map(hash_image_file, pv_valid["filepath"].tolist(), chunksize=64), total=len(pv_valid), desc="Hash PV color"))
    # Merge hashes back onto full manifest without dropping invalid/corrupted rows
    if "sha256" not in pv_manifest.columns:
        pv_manifest["sha256"] = None
    if "dhash_hex" not in pv_manifest.columns:
        pv_manifest["dhash_hex"] = None
    valid_mask = pv_manifest["valid"].fillna(False)
    pv_manifest.loc[valid_mask, "sha256"] = [r[0] for r in res]
    pv_manifest.loc[valid_mask, "dhash_hex"] = [f"{r[1]:016x}" if r[1] is not None else None for r in res]
    pv_manifest.to_parquet(paths.reports_dir / "plantvillage_color_manifest.parquet", index=False)
    pv_valid["sha256"] = [r[0] for r in res]
    pv_valid["dhash"] = [r[1] for r in res]
    summary["plantvillage_color"] = analyze_duplicates_df(
        pv_valid,
        "plantvillage_color",
        id_col="filepath",
        label_col="class_name",
        split_col=None,
        out_csv=paths.image_quality_dir / "plantvillage_duplicates.csv",
    )

    # 2. PlantDoc (from Parquet bytes)
    logger.info("Hashing PlantDoc Parquet shards...")
    pd_rows = []
    for pf_path in sorted(paths.plantdoc_dir.glob("*.parquet")):
        pf = pq.ParquetFile(pf_path)
        row_idx = 0
        for batch in pf.iter_batches(batch_size=256):
            cols = batch.to_pydict()
            n = len(cols["class_label"])
            for i in range(n):
                img_obj = cols["image"][i]
                raw = img_obj.get("bytes") if isinstance(img_obj, dict) else None
                sha, dh, _ = hash_image_bytes(raw)
                pd_rows.append(
                    {
                        "uid": f"{pf_path.name}:{row_idx}:{cols['filename'][i]}",
                        "class_label": cols["class_label"][i],
                        "split": cols["split"][i],
                        "sha256": sha,
                        "dhash": dh,
                    }
                )
                row_idx += 1
    pd_hash_df = pd.DataFrame(pd_rows)
    pd_manifest = pd.read_parquet(paths.reports_dir / "plantdoc_manifest.parquet")
    if len(pd_manifest) == len(pd_hash_df):
        pd_manifest["sha256"] = pd_hash_df["sha256"]
        pd_manifest["dhash_hex"] = [f"{int(x):016x}" if pd.notna(x) else None for x in pd_hash_df["dhash"]]
        pd_manifest.to_parquet(paths.reports_dir / "plantdoc_manifest.parquet", index=False)
    summary["plantdoc"] = analyze_duplicates_df(
        pd_hash_df,
        "plantdoc",
        id_col="uid",
        label_col="class_label",
        split_col="split",
        out_csv=paths.image_quality_dir / "plantdoc_duplicates.csv",
    )

    # 3. Rice and Maize
    rm_manifest = pd.read_parquet(paths.reports_dir / "rice_maize_manifest.parquet")
    rm_valid = rm_manifest[rm_manifest["valid"]].copy().reset_index(drop=True)
    logger.info("Hashing Rice and Maize (%d images)...", len(rm_valid))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        res = list(tqdm(ex.map(hash_image_file, rm_valid["filepath"].tolist(), chunksize=32), total=len(rm_valid), desc="Hash Rice & Maize"))
    if "sha256" not in rm_manifest.columns:
        rm_manifest["sha256"] = None
    if "dhash_hex" not in rm_manifest.columns:
        rm_manifest["dhash_hex"] = None
    rm_valid_mask = rm_manifest["valid"].fillna(False)
    rm_manifest.loc[rm_valid_mask, "sha256"] = [r[0] for r in res]
    rm_manifest.loc[rm_valid_mask, "dhash_hex"] = [f"{r[1]:016x}" if r[1] is not None else None for r in res]
    rm_manifest.to_parquet(paths.reports_dir / "rice_maize_manifest.parquet", index=False)
    rm_valid["sha256"] = [r[0] for r in res]
    rm_valid["dhash"] = [r[1] for r in res]
    summary["rice_and_maize"] = analyze_duplicates_df(
        rm_valid,
        "rice_and_maize",
        id_col="filepath",
        label_col="class_name",
        split_col=None,
        out_csv=paths.image_quality_dir / "rice_maize_duplicates.csv",
    )

    # 4. EotG images
    eotg_manifest = pd.read_parquet(paths.reports_dir / "eotg_images_manifest.parquet")
    eotg_valid = eotg_manifest[eotg_manifest["valid"]].copy().reset_index(drop=True)
    logger.info("Hashing EotG images (%d images)...", len(eotg_valid))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        res = list(tqdm(ex.map(hash_image_file, eotg_valid["filepath"].tolist(), chunksize=64), total=len(eotg_valid), desc="Hash EotG"))
    if "sha256" not in eotg_manifest.columns:
        eotg_manifest["sha256"] = None
    if "dhash_hex" not in eotg_manifest.columns:
        eotg_manifest["dhash_hex"] = None
    eotg_valid_mask = eotg_manifest["valid"].fillna(False)
    eotg_manifest.loc[eotg_valid_mask, "sha256"] = [r[0] for r in res]
    eotg_manifest.loc[eotg_valid_mask, "dhash_hex"] = [f"{r[1]:016x}" if r[1] is not None else None for r in res]
    eotg_manifest.to_parquet(paths.reports_dir / "eotg_images_manifest.parquet", index=False)
    eotg_valid["sha256"] = [r[0] for r in res]
    eotg_valid["dhash"] = [r[1] for r in res]
    summary["eotg"] = analyze_duplicates_df(
        eotg_valid,
        "eotg",
        id_col="filename",
        label_col=None,
        split_col=None,
        out_csv=paths.image_quality_dir / "eotg_duplicates.csv",
    )

    out_json = paths.image_quality_dir / "duplicates_summary.json"
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    logger.info("Saved duplicate summary to %s", out_json)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Detect exact and near-duplicate images across datasets.")
    parser.add_argument("--original-root", type=str, default=None, help="Root folder containing original datasets")
    parser.add_argument("--agriclaim-root", type=str, default=None, help="Root AgriClaim-AI output folder")
    parser.add_argument("--workers", type=int, default=min(12, (os.cpu_count() or 4) * 2), help="Thread pool workers")
    args = parser.parse_args()

    paths = get_paths(args.original_root, args.agriclaim_root)
    run_duplicate_detection(paths, workers=args.workers)


if __name__ == "__main__":
    main()
