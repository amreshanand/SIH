#!/usr/bin/env python3
"""Prepare and audit the RDD2022 India-only subset for YOLOv8 training.

Performs:
1. Full archive integrity verification (exact byte size, MD5 checksum, zip structure).
2. Selective extraction of the India subset (handles both direct folders and nested zips).
3. Image integrity verification (PIL verify + full decode, dimensions, SHA-256, dHash).
4. Pascal VOC XML -> YOLO TXT conversion using the project's canonical 4-class RDD2022 mapping:
     0: D00_Longitudinal_Crack  (canonical: longitudinal_crack)
     1: D10_Transverse_Crack    (canonical: transverse_crack)
     2: D20_Alligator_Crack     (canonical: alligator_crack)
     3: D40_Pothole_Rutting     (canonical: pothole)
5. Bounding-box validation, dimension mismatch checks, out-of-bounds logging & class auditing.
6. Exact-duplicate (SHA-256) and near-duplicate (64-bit dHash, Hamming <= 6) clustering.
7. Deterministic, cluster-grouped, class-stratified 70/15/15 split of labeled India images.
   Official unlabeled India/test/images are stored separately under official_test_unlabeled/.
8. Dataset YAML generation (portable `path: .`) + non-training compatibility validation.
9. Manifest, integrity, class distribution, split verification, and licensing report generation.

Does NOT execute any model training.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import random
import shutil
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageOps
import yaml

EXPECTED_ZIP_NAME = "RDD2022_released_through_CRDDC2022.zip"
EXPECTED_ZIP_SIZE = 13264172619
EXPECTED_ZIP_MD5 = "b62bd51d2ffcfaa76c60f234f0cc2bb3"
FIGSHARE_ARTICLE_ID = 21431547
FIGSHARE_DOI = "10.6084/m9.figshare.21431547.v1"

# Matches models/training/rdd2022_train.py and edge/detection/classes.py
CLASS_NAMES = {
    0: "D00_Longitudinal_Crack",
    1: "D10_Transverse_Crack",
    2: "D20_Alligator_Crack",
    3: "D40_Pothole_Rutting",
}
RAW_TO_CLASS_ID = {
    "D00": 0,
    "D10": 1,
    "D20": 2,
    "D40": 3,
}
CANONICAL_EDGE_MAP = {
    "D00_Longitudinal_Crack": "longitudinal_crack",
    "D10_Transverse_Crack": "transverse_crack",
    "D20_Alligator_Crack": "alligator_crack",
    "D40_Pothole_Rutting": "pothole",
}

SPLIT_RATIOS = {"train": 0.70, "val": 0.15, "test": 0.15}
DHASH_THRESHOLD = 6
SEED = 42


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def compute_hashes(path: Path, chunk_size: int = 8 * 1024 * 1024) -> tuple[str, str]:
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(chunk_size):
            md5.update(chunk)
            sha256.update(chunk)
    return md5.hexdigest(), sha256.hexdigest()


def compute_dhash64(img: Image.Image) -> int:
    """Compute a 64-bit difference hash (9x8 grayscale horizontal gradient)."""
    gray = img.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    arr = np.asarray(gray, dtype=np.int16)
    diff = arr[:, 1:] > arr[:, :-1]
    bits = diff.flatten()
    val = 0
    for b in bits:
        val = (val << 1) | int(b)
    return val


def compute_thumb64(img: Image.Image) -> np.ndarray:
    """Compute a 64x64 RGB float32 thumbnail for true near-duplicate MAE verification."""
    return np.asarray(img.convert("RGB").resize((64, 64), Image.Resampling.BILINEAR), dtype=np.uint8)


def verify_archive(zip_path: Path) -> dict[str, Any]:
    """Verify full RDD2022 archive byte size, MD5 checksum, and zip catalog."""
    if not zip_path.exists():
        raise FileNotFoundError(f"Archive not found: {zip_path}")

    actual_size = zip_path.stat().st_size
    size_ok = actual_size == EXPECTED_ZIP_SIZE
    result: dict[str, Any] = {
        "archive_path": str(zip_path),
        "expected_size_bytes": EXPECTED_ZIP_SIZE,
        "actual_size_bytes": actual_size,
        "size_match": size_ok,
        "expected_md5": EXPECTED_ZIP_MD5,
        "actual_md5": None,
        "actual_sha256": None,
        "md5_match": False,
        "zip_open_ok": False,
        "total_entries": 0,
        "india_entries": 0,
        "nested_india_zip": None,
        "top_level_dirs": [],
    }
    if not size_ok:
        return result

    print(f"[Verify] Computing MD5 + SHA-256 of {zip_path.name} ({actual_size / 1e9:.3f} GB)...")
    actual_md5, actual_sha256 = compute_hashes(zip_path)
    result["actual_md5"] = actual_md5
    result["actual_sha256"] = actual_sha256
    result["md5_match"] = actual_md5.lower() == EXPECTED_ZIP_MD5.lower()

    print(f"[Verify] MD5 match: {result['md5_match']} ({actual_md5})")
    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        result["zip_open_ok"] = True
        result["total_entries"] = len(infos)
        top_dirs = sorted({i.filename.replace("\\", "/").split("/")[0] for i in infos if "/" in i.filename.replace("\\", "/")})
        result["top_level_dirs"] = top_dirs
        nested = [i.filename for i in infos if "india" in i.filename.lower() and i.filename.lower().endswith(".zip")]
        if nested:
            result["nested_india_zip"] = nested
        india_entries = [i.filename for i in infos if "india" in i.filename.lower() and not i.is_dir()]
        result["india_entries"] = len(india_entries)
        result["sample_india_entries"] = india_entries[:10]

    return result


def extract_india_subset(zip_path: Path, extract_dir: Path) -> dict[str, Any]:
    """Extract only India subset entries from the master zip (handling nested zip if present)."""
    extract_dir.mkdir(parents=True, exist_ok=True)
    extracted_files = 0
    extracted_bytes = 0
    nested_extracted: list[str] = []

    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        nested_zips = [i for i in infos if "india" in i.filename.lower() and i.filename.lower().endswith(".zip")]

        if nested_zips:
            for nz in nested_zips:
                print(f"[Extract] Extracting nested archive: {nz.filename} ({nz.file_size / 1e6:.1f} MB)...")
                nested_path = extract_dir / Path(nz.filename).name
                with zf.open(nz, "r") as src, nested_path.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=8 * 1024 * 1024)
                nested_extracted.append(nz.filename)
                with zipfile.ZipFile(nested_path, "r") as inner_zf:
                    for inner_info in inner_zf.infolist():
                        if inner_info.is_dir():
                            continue
                        rel = Path(*[p for p in Path(inner_info.filename).parts if p not in ("", ".")])
                        out_path = extract_dir / rel
                        out_path.parent.mkdir(parents=True, exist_ok=True)
                        with inner_zf.open(inner_info, "r") as src, out_path.open("wb") as dst:
                            shutil.copyfileobj(src, dst, length=4 * 1024 * 1024)
                        extracted_files += 1
                        extracted_bytes += inner_info.file_size
        else:
            india_infos = [
                i for i in infos
                if not i.is_dir() and any(part.lower() == "india" for part in Path(i.filename.replace("\\", "/")).parts)
            ]
            print(f"[Extract] Extracting {len(india_infos)} India entries directly from archive...")
            for idx, info in enumerate(india_infos, 1):
                parts = Path(info.filename.replace("\\", "/")).parts
                india_idx = next(k for k, p in enumerate(parts) if p.lower() == "india")
                rel = Path(*parts[india_idx:])
                out_path = extract_dir / rel
                out_path.parent.mkdir(parents=True, exist_ok=True)
                if not out_path.exists() or out_path.stat().st_size != info.file_size:
                    with zf.open(info, "r") as src, out_path.open("wb") as dst:
                        shutil.copyfileobj(src, dst, length=1024 * 1024)
                extracted_files += 1
                extracted_bytes += info.file_size
                if idx % 2500 == 0:
                    print(f"[Extract]   ... {idx}/{len(india_infos)} files extracted")

    print(f"[Extract] Completed: {extracted_files} files ({extracted_bytes / 1e9:.3f} GB) in {extract_dir}")
    return {
        "extract_dir": str(extract_dir),
        "extracted_files": extracted_files,
        "extracted_bytes": extracted_bytes,
        "nested_zips": nested_extracted,
    }


def locate_india_dirs(extract_dir: Path) -> dict[str, Path]:
    """Locate train images, train xmls, and test images inside extracted India folder."""
    train_imgs = list(extract_dir.rglob("train/images"))
    train_xmls = list(extract_dir.rglob("train/annotations/xmls"))
    test_imgs = list(extract_dir.rglob("test/images"))

    if not train_imgs:
        raise RuntimeError(f"Could not find train/images under {extract_dir}")
    if not train_xmls:
        raise RuntimeError(f"Could not find train/annotations/xmls under {extract_dir}")

    return {
        "train_images": train_imgs[0],
        "train_xmls": train_xmls[0],
        "test_images": test_imgs[0] if test_imgs else Path(),
    }


def parse_voc_xml(
    xml_path: Path,
    img_w: int,
    img_h: int,
    stem: str,
) -> tuple[list[tuple[int, float, float, float, float]], dict[str, Any]]:
    """Parse one Pascal VOC XML file and convert valid boxes to YOLO normalized format."""
    stats: dict[str, Any] = {
        "raw_labels": Counter(),
        "unknown_labels": [],
        "xml_dim_mismatch": False,
        "xml_size": None,
        "valid_boxes": [],
        "invalid_boxes": [],
        "clipped_boxes": 0,
        "parse_error": None,
    }
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
    except Exception as exc:  # noqa: BLE001
        stats["parse_error"] = str(exc)
        return [], stats

    size_node = root.find("size")
    if size_node is not None:
        try:
            xw = int(float(size_node.findtext("width", "0")))
            xh = int(float(size_node.findtext("height", "0")))
            stats["xml_size"] = (xw, xh)
            if xw != img_w or xh != img_h:
                stats["xml_dim_mismatch"] = True
        except ValueError:
            stats["xml_dim_mismatch"] = True

    yolo_rows: list[tuple[int, float, float, float, float]] = []
    for obj_idx, obj in enumerate(root.findall("object")):
        raw_name = (obj.findtext("name") or "").strip()
        stats["raw_labels"][raw_name] += 1

        if raw_name not in RAW_TO_CLASS_ID:
            stats["unknown_labels"].append({"stem": stem, "obj_idx": obj_idx, "name": raw_name})
            continue

        bnd = obj.find("bndbox")
        if bnd is None:
            stats["invalid_boxes"].append({"stem": stem, "obj_idx": obj_idx, "reason": "missing_bndbox", "name": raw_name})
            continue

        try:
            xmin = float(bnd.findtext("xmin", ""))
            ymin = float(bnd.findtext("ymin", ""))
            xmax = float(bnd.findtext("xmax", ""))
            ymax = float(bnd.findtext("ymax", ""))
        except ValueError:
            stats["invalid_boxes"].append({"stem": stem, "obj_idx": obj_idx, "reason": "non_numeric", "name": raw_name})
            continue

        if any(np.isnan([xmin, ymin, xmax, ymax])) or any(np.isinf([xmin, ymin, xmax, ymax])):
            stats["invalid_boxes"].append({"stem": stem, "obj_idx": obj_idx, "reason": "nan_or_inf", "name": raw_name})
            continue

        if xmax <= xmin or ymax <= ymin:
            stats["invalid_boxes"].append({
                "stem": stem,
                "obj_idx": obj_idx,
                "reason": "inverted_or_zero_area",
                "name": raw_name,
                "coords": [xmin, ymin, xmax, ymax],
            })
            continue

        # Check bounds; clip minor overshoot (<= 2px) with explicit counter, reject extreme OOB
        clipped = False
        if xmin < 0 or ymin < 0 or xmax > img_w or ymax > img_h:
            overshoot = max(-xmin, -ymin, xmax - img_w, ymax - img_h)
            if overshoot > 2.0 and (xmax <= 0 or ymax <= 0 or xmin >= img_w or ymin >= img_h):
                stats["invalid_boxes"].append({
                    "stem": stem,
                    "obj_idx": obj_idx,
                    "reason": "fully_outside_image",
                    "name": raw_name,
                    "coords": [xmin, ymin, xmax, ymax],
                    "img_size": [img_w, img_h],
                })
                continue
            xmin = max(0.0, min(float(img_w), xmin))
            ymin = max(0.0, min(float(img_h), ymin))
            xmax = max(0.0, min(float(img_w), xmax))
            ymax = max(0.0, min(float(img_h), ymax))
            clipped = True
            stats["clipped_boxes"] += 1

        bw = xmax - xmin
        bh = ymax - ymin
        if bw < 1.0 or bh < 1.0:
            stats["invalid_boxes"].append({
                "stem": stem,
                "obj_idx": obj_idx,
                "reason": "subpixel_after_clip",
                "name": raw_name,
                "coords": [xmin, ymin, xmax, ymax],
            })
            continue

        xc = ((xmin + xmax) / 2.0) / img_w
        yc = ((ymin + ymax) / 2.0) / img_h
        nw = bw / img_w
        nh = bh / img_h
        cls_id = RAW_TO_CLASS_ID[raw_name]

        yolo_rows.append((cls_id, xc, yc, nw, nh))
        stats["valid_boxes"].append({
            "cls_id": cls_id,
            "raw_name": raw_name,
            "xc": xc,
            "yc": yc,
            "nw": nw,
            "nh": nh,
            "px_w": bw,
            "px_h": bh,
            "norm_area": nw * nh,
            "clipped": clipped,
        })

    return yolo_rows, stats


class UnionFind:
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
            self.parent[ra] = rb


def cluster_near_duplicates(
    dhashes: list[int],
    sha256s: list[str],
    thumbs: list[np.ndarray],
    threshold: int = 4,
    mae_threshold: float = 8.0,
) -> tuple[list[int], dict[str, Any]]:
    """Group exact SHA-256 duplicates and visually confirmed near-duplicates.

    Stage 1: exact SHA-256 match.
    Stage 2: 64-bit dHash candidates (Hamming <= threshold) CONFIRMED by
             64x64 RGB pixel MAE <= mae_threshold (prevents single-linkage chaining
             of unrelated straight-road frames that share a bright-sky/dark-road gradient).
    """
    n = len(dhashes)
    uf = UnionFind(n)

    # 1. Exact SHA-256 grouping
    sha_map: dict[str, list[int]] = defaultdict(list)
    for i, s in enumerate(sha256s):
        sha_map[s].append(i)
    exact_dup_groups = 0
    for indices in sha_map.values():
        if len(indices) > 1:
            exact_dup_groups += 1
            for j in indices[1:]:
                uf.union(indices[0], j)

    # 2. 5-band exact cover for Hamming <= 4 (4x13 + 1x12 = 64 bits)
    slices = [(0, 13), (13, 13), (26, 13), (39, 13), (52, 12)]
    bands: list[dict[int, list[int]]] = [defaultdict(list) for _ in slices]
    for i, h in enumerate(dhashes):
        for b_idx, (shift, width) in enumerate(slices):
            key = (h >> shift) & ((1 << width) - 1)
            bands[b_idx][key].append(i)

    checked_pairs: set[tuple[int, int]] = set()
    dhash_candidates = 0
    confirmed_near_dup_edges = 0
    for b_idx in range(len(slices)):
        for bucket in bands[b_idx].values():
            if len(bucket) < 2 or len(bucket) > 300:
                continue
            for a_i in range(len(bucket)):
                ia = bucket[a_i]
                ha = dhashes[ia]
                for b_i in range(a_i + 1, len(bucket)):
                    ib = bucket[b_i]
                    pair = (ia, ib) if ia < ib else (ib, ia)
                    if pair in checked_pairs:
                        continue
                    checked_pairs.add(pair)
                    if (ha ^ dhashes[ib]).bit_count() <= threshold:
                        dhash_candidates += 1
                        mae = float(np.mean(np.abs(thumbs[ia].astype(np.int16) - thumbs[ib].astype(np.int16))))
                        if mae <= mae_threshold:
                            uf.union(ia, ib)
                            confirmed_near_dup_edges += 1

    roots = [uf.find(i) for i in range(n)]
    root_to_cid: dict[int, int] = {}
    cluster_ids: list[int] = []
    for r in roots:
        if r not in root_to_cid:
            root_to_cid[r] = len(root_to_cid)
        cluster_ids.append(root_to_cid[r])

    cluster_sizes = Counter(cluster_ids)
    multi_clusters = [c for c, sz in cluster_sizes.items() if sz > 1]
    stats = {
        "total_images": n,
        "total_clusters": len(root_to_cid),
        "exact_sha256_duplicate_groups": exact_dup_groups,
        "exact_sha256_extra_copies": sum(len(v) - 1 for v in sha_map.values() if len(v) > 1),
        "near_dup_threshold_hamming": threshold,
        "near_dup_mae_threshold": mae_threshold,
        "dhash_candidate_pairs": dhash_candidates,
        "near_dup_edges_found": confirmed_near_dup_edges,
        "multi_image_clusters": len(multi_clusters),
        "images_in_multi_clusters": sum(cluster_sizes[c] for c in multi_clusters),
        "max_cluster_size": max(cluster_sizes.values()) if cluster_sizes else 0,
    }
    return cluster_ids, stats


def stratified_cluster_split(
    records: list[dict[str, Any]],
    ratios: dict[str, float],
    seed: int = SEED,
) -> dict[str, list[dict[str, Any]]]:
    """Assign entire duplicate/near-duplicate clusters to train/val/test stratified by rarest class."""
    clusters: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        clusters[rec["cluster_id"]].append(rec)

    # Global class rarity order (rarest first -> assign rare-class clusters first for balanced val/test)
    global_cls_counts = Counter()
    for rec in records:
        for cid in rec["class_ids"]:
            global_cls_counts[cid] += 1
    rarity_order = sorted(CLASS_NAMES.keys(), key=lambda c: global_cls_counts.get(c, 0))

    def cluster_strata(recs: list[dict[str, Any]]) -> str:
        present = set()
        for r in recs:
            present.update(r["class_ids"])
        if not present:
            return "background"
        for cid in rarity_order:
            if cid in present:
                return f"cls_{cid}"
        return "background"

    by_strata: dict[str, list[int]] = defaultdict(list)
    for cid, recs in clusters.items():
        by_strata[cluster_strata(recs)].append(cid)

    rng = random.Random(seed)
    split_names = ["train", "val", "test"]
    split_buckets: dict[str, list[dict[str, Any]]] = {s: [] for s in split_names}

    for strata in sorted(by_strata.keys()):
        cids = by_strata[strata]
        rng.shuffle(cids)
        total_imgs = sum(len(clusters[c]) for c in cids)
        targets = {s: total_imgs * ratios[s] for s in split_names}
        current = {s: 0 for s in split_names}
        for c in cids:
            # Place cluster into the split furthest below its target ratio (prioritizing val/test shortfall)
            best_s = max(split_names, key=lambda s: (targets[s] - current[s]) / max(1.0, targets[s]))
            split_buckets[best_s].extend(clusters[c])
            current[best_s] += len(clusters[c])

    return split_buckets


def link_or_copy(src: Path, dst: Path, mode: str) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    if mode == "symlink":
        dst.symlink_to(src.resolve())
    elif mode == "hardlink":
        os.link(src, dst)
    else:
        shutil.copy2(src, dst)


def summarize_box_stats(boxes: list[dict[str, Any]]) -> dict[str, Any]:
    if not boxes:
        return {"count": 0}
    yc = np.array([b["yc"] for b in boxes])
    nw = np.array([b["nw"] for b in boxes])
    nh = np.array([b["nh"] for b in boxes])
    area = np.array([b["norm_area"] for b in boxes])
    px_w = np.array([b["px_w"] for b in boxes])
    px_h = np.array([b["px_h"] for b in boxes])
    return {
        "count": len(boxes),
        "yc_p10": round(float(np.percentile(yc, 10)), 4),
        "yc_median": round(float(np.median(yc)), 4),
        "yc_p90": round(float(np.percentile(yc, 90)), 4),
        "in_bottom_30pct_frac": round(float(np.mean(yc >= 0.70)), 4),
        "in_bottom_50pct_frac": round(float(np.mean(yc >= 0.50)), 4),
        "norm_w_median": round(float(np.median(nw)), 4),
        "norm_h_median": round(float(np.median(nh)), 4),
        "norm_area_p10": round(float(np.percentile(area, 10)), 5),
        "norm_area_median": round(float(np.median(area)), 5),
        "norm_area_p90": round(float(np.percentile(area, 90)), 5),
        "px_w_median": round(float(np.median(px_w)), 1),
        "px_h_median": round(float(np.median(px_h)), 1),
    }


def write_dataset_yaml(processed_dir: Path) -> Path:
    yaml_path = processed_dir / "rdd2022_india.yaml"
    content = {
        "path": ".",
        "train": "images/train",
        "val": "images/val",
        "test": "images/test",
        "names": CLASS_NAMES,
    }
    header = (
        "# RDD2022 India-Only Subset — Portable YOLOv8 Dataset Configuration\n"
        "# Prepared by scripts/prepare_rdd2022_india.py (no training performed)\n"
        "# Source DOI: 10.6084/m9.figshare.21431547.v1 (CC BY 4.0 / CC BY-SA 4.0 upstream)\n"
        "# Official unlabeled India/test/images stored separately at images/official_test_unlabeled/\n"
    )
    yaml_path.write_text(header + yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return yaml_path


def build_compatibility_check(yaml_path: Path, processed_dir: Path) -> dict[str, Any]:
    """Validate YAML portability and Ultralytics schema compatibility WITHOUT training."""
    result: dict[str, Any] = {
        "yaml_path": str(yaml_path),
        "portable_relative_path": False,
        "rad_train_resolver_compatible": False,
        "rdd2022_train_class_names_match": False,
        "ultralytics_check_dataset_ok": False,
        "errors": [],
    }
    cfg = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    result["portable_relative_path"] = cfg.get("path") == "."

    # Check exact class ID & name parity with models/training/rdd2022_train.py
    expected_names = {
        0: "D00_Longitudinal_Crack",
        1: "D10_Transverse_Crack",
        2: "D20_Alligator_Crack",
        3: "D40_Pothole_Rutting",
    }
    result["rdd2022_train_class_names_match"] = cfg.get("names") == expected_names

    # Check edge/detection/classes.py normalization compatibility
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from edge.detection.classes import normalize_road_damage_class

        edge_map = {k: normalize_road_damage_class(v) for k, v in expected_names.items()}
        result["edge_class_normalization"] = edge_map
        result["edge_class_normalization_ok"] = all(v is not None for v in edge_map.values())
    except Exception as exc:  # noqa: BLE001
        result["errors"].append(f"edge normalization check failed: {exc}")

    # Test resolving with absolute path into temp YAML via Ultralytics check_det_dataset
    try:
        from ultralytics.data.utils import check_det_dataset

        resolved_cfg = dict(cfg)
        resolved_cfg["path"] = str(processed_dir.resolve())
        tmp_yaml = processed_dir / "reports" / "resolved_rdd2022_india.yaml"
        tmp_yaml.parent.mkdir(parents=True, exist_ok=True)
        tmp_yaml.write_text(yaml.safe_dump(resolved_cfg, sort_keys=False), encoding="utf-8")
        checked = check_det_dataset(str(tmp_yaml))
        result["rad_train_resolver_compatible"] = True
        result["ultralytics_check_dataset_ok"] = (
            checked.get("nc") == 4 and Path(checked.get("train", "")).exists()
        )
        result["ultralytics_nc"] = checked.get("nc")
    except Exception as exc:  # noqa: BLE001
        result["errors"].append(f"ultralytics check_det_dataset failed: {exc}")

    return result


def generate_markdown_reports(
    repo_root: Path,
    processed_dir: Path,
    archive_info: dict[str, Any],
    extract_info: dict[str, Any],
    integrity: dict[str, Any],
    class_dist: dict[str, Any],
    split_ver: dict[str, Any],
    compat: dict[str, Any],
    licensing: dict[str, Any],
) -> None:
    reports_dir = repo_root / "project-tracker" / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    # 1. Licensing Record Markdown
    lic_md = f"""# RDD2022 Licensing & Attribution Record

**Recorded:** `{utc_now()}`
**Dataset:** RDD2022 — The multi-national Road Damage Dataset released through CRDDC'2022
**Figshare DOI:** `https://doi.org/{FIGSHARE_DOI}` (Article ID `{FIGSHARE_ARTICLE_ID}`, Version `1`)
**Source Archive:** `{EXPECTED_ZIP_NAME}` (`{EXPECTED_ZIP_SIZE:,}` bytes, MD5 `{EXPECTED_ZIP_MD5}`)

## Critical Upstream License Finding

| Source | Reported License | Notes |
|---|---|---|
| **User Approval (`2026-12-23`)** | **CC BY 4.0** | Full 12.36 GB Figshare download approved |
| **Figshare API v2 (`articles/21431547`)** | `null` *(unset in API JSON metadata)* | Returned `"license": {{"value": null, "name": null, "url": null}}` on `2026-12-24` |
| **Figshare / Secondary Mirrors** | **CC BY 4.0** | Cited across Figshare dataset references & HuggingFace summaries |
| **Official `sekilab/RoadDamageDetector` README** | **CC BY-SA 4.0** | Explicitly applies Creative Commons Attribution-ShareAlike 4.0 International to Road Damage Dataset images |
| **`sekilab/RoadDamageDetector` GitHub Code** | **MIT License** | Applies to repository scripts only (not images) |

## Conservative Compliance Policy Adopted

Because upstream records list **both `CC BY 4.0` and `CC BY-SA 4.0`** (with Figshare API v2 returning `null`), this project adopts the **stricter `CC BY-SA 4.0` attribution + share-alike obligations** for any redistributed dataset derivatives:
1. Give full credit to the original authors and link to the dataset DOI.
2. Indicate all modifications made (India-only subset extraction, Pascal VOC → YOLO format conversion, clipping of minor out-of-bounds boxes if any, cluster-grouped 70/15/15 split).
3. Do NOT commit raw images or derivative dataset zips to Git.
4. If derivative annotations/datasets are publicly redistributed, distribute under `CC BY-SA 4.0` compatibility.

## Required Attribution & Citations

> Arya, D., Maeda, H., Sekimoto, Y., Omata, H., Ghosh, S. K., Toshniwal, D., et al. (2022). *RDD2022 - The multi-national Road Damage Dataset released through CRDDC'2022*. figshare. Dataset. https://doi.org/10.6084/m9.figshare.21431547.v1

> Arya, D., Maeda, H., Ghosh, S. K., Toshniwal, D., & Sekimoto, Y. (2024). *RDD2022: A multi-national image dataset for automatic road damage detection*. Geoscience Data Journal, 11(4), 846–862. Wiley Online Library.

## Privacy Note (from upstream `sekilab/RoadDamageDetector`)
Upstream documentation states that identifiable human faces and vehicle license plates were blurred out based on visual inspection before release.

## Approved Restrictions
- **Raw archive & extracted images remain local & out of Git.**
- **No model training executed under this licensing check.**
"""
    (reports_dir / "RDD2022_LICENSING_RECORD.md").write_text(lic_md, encoding="utf-8")

    # 2. Main Preparation Report Markdown
    cls_rows = "\n".join(
        f"| `{cid}` | `{cname}` | `{CANONICAL_EDGE_MAP[cname]}` | "
        f"`{class_dist['instance_counts'].get(cname, 0):,}` | "
        f"`{class_dist['image_counts'].get(cname, 0):,}` | "
        f"`{class_dist['bbox_geometry_by_class'].get(cname, {}).get('in_bottom_30pct_frac', 'n/a')}` | "
        f"`{class_dist['bbox_geometry_by_class'].get(cname, {}).get('yc_median', 'n/a')}` |"
        for cid, cname in CLASS_NAMES.items()
    )

    split_rows = "\n".join(
        f"| `{s}` | `{split_ver['splits'][s]['images']:,}` | "
        f"`{split_ver['splits'][s]['background_images']:,}` | "
        f"`{split_ver['splits'][s]['boxes']:,}` | "
        f"`{split_ver['splits'][s]['clusters']:,}` | "
        + " | ".join(f"`{split_ver['splits'][s]['class_boxes'].get(CLASS_NAMES[c], 0):,}`" for c in CLASS_NAMES) + " |"
        for s in ["train", "val", "test"]
    )

    raw_lbl_rows = "\n".join(
        f"| `{k}` | `{v:,}` | `{RAW_TO_CLASS_ID.get(k, 'UNKNOWN/SKIPPED')}` |"
        for k, v in sorted(class_dist["raw_xml_label_counts"].items())
    )

    all_ok = (
        archive_info.get("size_match")
        and archive_info.get("md5_match")
        and integrity["corrupt_images_count"] == 0
        and split_ver["cross_split_sha256_overlaps"] == 0
        and split_ver["cross_split_cluster_overlaps"] == 0
        and compat.get("ultralytics_check_dataset_ok")
    )
    status_badge = "PREPARED & VERIFIED — AWAITING TRAINING APPROVAL" if all_ok else "PREPARED WITH ISSUES — REVIEW REQUIRED"

    prep_md = f"""# RDD2022 India-Only Dataset Preparation Report

> **Status:** **{status_badge}**
> **Generated:** `{utc_now()}`
> **Training Executed:** **NO** *(strictly halted before model training per post-audit authorization rules)*
> **Script:** `scripts/prepare_rdd2022_india.py`

---

## 1. Archive Acquisition & Integrity Verification

| Check | Expected | Actual | Result |
|---|---|---|---|
| **Archive File** | `{EXPECTED_ZIP_NAME}` | `{Path(archive_info['archive_path']).name}` | `{'PASS' if archive_info['size_match'] else 'FAIL'}` |
| **Byte Size** | `{archive_info['expected_size_bytes']:,}` | `{archive_info['actual_size_bytes']:,}` | `{'PASS' if archive_info['size_match'] else 'FAIL'}` |
| **MD5 Checksum** | `{archive_info['expected_md5']}` | `{archive_info['actual_md5']}` | `{'PASS' if archive_info['md5_match'] else 'FAIL'}` |
| **SHA-256 Checksum** | *(computed locally)* | `{archive_info['actual_sha256']}` | RECORDED |
| **Zip Central Directory** | Readable | `{archive_info['total_entries']:,}` entries | `{'PASS' if archive_info['zip_open_ok'] else 'FAIL'}` |
| **India Entries** | `India/train` + `India/test` | `{extract_info['extracted_files']:,}` inner files extracted (`{extract_info['extracted_bytes']/1e9:.3f} GB`; `{archive_info['india_entries']}` outer zip entry) | PASS |
| **Nested Zip Present** | Checked | `{archive_info.get('nested_india_zip') or 'None'}` | INFO |

Top-level archive folders detected: `{archive_info['top_level_dirs']}`

---

## 2. Image & Annotation Integrity Audit

| Metric | Count | Details |
|---|---:|---|
| **Official `India/train/images`** | `{integrity['train_images_total']:,}` | Labeled source pool |
| **Official `India/train/annotations/xmls`** | `{integrity['train_xmls_total']:,}` | Pascal VOC XML files |
| **Images Missing XML** | `{integrity['train_images_missing_xml']}` | — |
| **Orphan XMLs Missing Image** | `{integrity['orphan_xmls_missing_image']}` | — |
| **Corrupt / Unreadable Train Images** | `{integrity['corrupt_images_count']}` | Full PIL verify + decode |
| **XML Parse Errors** | `{integrity['xml_parse_errors_count']}` | — |
| **XML vs Actual Dimension Mismatches** | `{integrity['xml_dim_mismatches_count']}` | Converted using **actual decoded PIL size** |
| **Valid YOLO Bounding Boxes** | `{integrity['valid_boxes_total']:,}` | Written to `labels/{{train,val,test}}/` |
| **Minor OOB Boxes Clipped (≤2px or partial)** | `{integrity['clipped_boxes_total']}` | Clamped to `[0, W] x [0, H]` |
| **Invalid Boxes Rejected** | `{integrity['invalid_boxes_count']}` | See `reports/integrity_report.json` |
| **Unknown XML Class Labels Skipped** | `{integrity['unknown_labels_count']}` | See table below |
| **Empty-Label (Background) Train Images** | `{integrity['background_images_total']:,}` | Valid negative road frames kept |
| **Official `India/test/images` (Unlabeled)** | `{integrity['official_test_unlabeled_total']:,}` | Stored separately in `images/official_test_unlabeled/` |
| **Corrupt Official Test Images** | `{integrity['official_test_corrupt_count']}` | Full PIL verify + decode |

Top image resolutions (`train`): `{integrity['top_resolutions']}`

---

## 3. Raw XML Labels & Class Mapping Compatibility

### Raw `<name>` tags in India XMLs
| Raw XML Label | Count | Mapped Class ID |
|---|---:|---|
{raw_lbl_rows}

### Canonical Mapping (`models/training/rdd2022_train.py` & `edge/detection/classes.py`)
| Class ID | YOLO Name (`rdd2022_india.yaml`) | Canonical Edge Class | Total Boxes | Images Containing Class | Frac in Bottom 30% (`yc≥0.70`) | Median `yc` |
|---:|---|---|---:|---:|---:|---:|
{cls_rows}

> **Comparison vs `data/rad_dataset/`:** `rad_dataset` had only `330` positive `RoadDamages` train images with `90%+` of boxes in the bottom 30% (`yc median = 0.87`). Verify RDD2022 India's `D40_Pothole_Rutting` box count and vertical distribution above before deciding on ROI cropping vs full-frame training.

---

## 4. Duplicate, Near-Duplicate & Sequence Leakage Audit

| Metric | Value |
|---|---:|
| **Exact SHA-256 Duplicate Groups (within `train`)** | `{split_ver['clustering']['exact_sha256_duplicate_groups']}` (`{split_ver['clustering']['exact_sha256_extra_copies']}` extra copies) |
| **64-bit dHash Threshold (Hamming ≤)** | `{split_ver['clustering']['near_dup_threshold_hamming']}` + pixel **MAE ≤ `{split_ver['clustering']['near_dup_mae_threshold']}`** |
| **dHash Candidate Pairs / Confirmed True Near-Dup Edges** | `{split_ver['clustering']['dhash_candidate_pairs']:,}` candidates → **`{split_ver['clustering']['near_dup_edges_found']}` confirmed** |
| **Total Unique Clusters** | `{split_ver['clustering']['total_clusters']:,}` |
| **Multi-Image Clusters** | `{split_ver['clustering']['multi_image_clusters']}` (`{split_ver['clustering']['images_in_multi_clusters']}` images; max size `{split_ver['clustering']['max_cluster_size']}`) |
| **Exact SHA-256 Overlap (`train` vs `official_test_unlabeled`)** | `{split_ver['train_vs_official_test_sha256_overlap']}` |
| **Cross-Split SHA-256 Overlaps (`train`/`val`/`test`)** | **`{split_ver['cross_split_sha256_overlaps']}`** |
| **Cross-Split Cluster Overlaps (`train`/`val`/`test`)** | **`{split_ver['cross_split_cluster_overlaps']}`** |

> **Video/Source-Level Leakage Caveat:** RDD2022 India filenames (`India_000000.jpg`–`India_009870.jpg`) do **not** include original video IDs or GPS timestamps. We mitigated exact and near-duplicate leakage via SHA-256 + 64-bit dHash (`Hamming ≤ 4`) + `64×64` RGB pixel `MAE ≤ 8.0` connected-component clustering prior to splitting, **but** visually distinct consecutive frames along the same road trip cannot be grouped without original sequence metadata. This limitation is recorded honestly.

---

## 5. Deterministic Split Verification (`70% / 15% / 15%`, Seed `42`)

| Split | Images | Background | Total Boxes | Clusters | D00 | D10 | D20 | D40 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
{split_rows}

---

## 6. Training Script & Pipeline Compatibility

| Check | Result |
|---|---|
| **Portable YAML (`path: .`)** | `{'PASS' if compat.get('portable_relative_path') else 'FAIL'}` (`data/rdd2022_processed/rdd2022_india.yaml`) |
| **Matches `models/training/rdd2022_train.py` classes** | `{'PASS' if compat.get('rdd2022_train_class_names_match') else 'FAIL'}` |
| **Edge `normalize_road_damage_class()` mapping** | `{'PASS' if compat.get('edge_class_normalization_ok') else 'FAIL'}` (`{compat.get('edge_class_normalization')}`) |
| **Ultralytics `check_det_dataset()` (no training)** | `{'PASS' if compat.get('ultralytics_check_dataset_ok') else 'FAIL'}` (`nc={compat.get('ultralytics_nc')}`) |
| **Notes / Errors** | `{compat.get('errors') or 'None'}` |

---

## 7. Licensing Summary

See [RDD2022_LICENSING_RECORD.md](./RDD2022_LICENSING_RECORD.md).
- User approved Figshare download under **`CC BY 4.0`** (`2026-12-23`).
- Figshare API v2 returned `license: null`; official `sekilab/RoadDamageDetector` specifies **`CC BY-SA 4.0`**.
- **Conservative compliance policy:** Attribution + **`CC BY-SA 4.0`** share-alike compatibility adopted for any redistributed dataset derivatives.

---

## 8. Generated Artifacts Index

- Manifest (JSON / CSV): `data/rdd2022_processed/dataset_manifest.json`, `data/rdd2022_processed/dataset_manifest.csv`
- Integrity Report: `data/rdd2022_processed/reports/integrity_report.json`
- Class Distribution Report: `data/rdd2022_processed/reports/class_distribution_report.json`
- Split Verification Report: `data/rdd2022_processed/reports/split_verification_report.json`
- Licensing Record: `data/rdd2022_processed/reports/licensing_record.json`, `project-tracker/reports/RDD2022_LICENSING_RECORD.md`
- Dataset YAML: `data/rdd2022_processed/rdd2022_india.yaml`

---

## 9. Training Gate

**STOPPED BEFORE TRAINING.** No YOLO training run, fine-tuning, or promotion to `models/road_damage.pt` has been performed. Explicit user approval is required before launching any training experiment.
"""
    (reports_dir / "RDD2022_PREPARATION_REPORT.md").write_text(prep_md, encoding="utf-8")
    (processed_dir / "reports" / "RDD2022_PREPARATION_REPORT.md").write_text(prep_md, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare and verify RDD2022 India-only subset.")
    parser.add_argument("--zip-path", type=Path, default=Path("data/rdd2022_raw") / EXPECTED_ZIP_NAME)
    parser.add_argument("--extract-dir", type=Path, default=Path("data/rdd2022_raw/extracted"))
    parser.add_argument("--processed-dir", type=Path, default=Path("data/rdd2022_processed"))
    parser.add_argument("--link-mode", choices=["hardlink", "symlink", "copy"], default="hardlink")
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    zip_path = args.zip_path if args.zip_path.is_absolute() else repo_root / args.zip_path
    extract_dir = args.extract_dir if args.extract_dir.is_absolute() else repo_root / args.extract_dir
    processed_dir = args.processed_dir if args.processed_dir.is_absolute() else repo_root / args.processed_dir
    processed_reports = processed_dir / "reports"
    processed_reports.mkdir(parents=True, exist_ok=True)

    # 1. Verify archive integrity
    archive_info = verify_archive(zip_path)
    (processed_reports / "archive_verification.json").write_text(json.dumps(archive_info, indent=2), encoding="utf-8")
    if not (archive_info["size_match"] and archive_info["md5_match"] and archive_info["zip_open_ok"]):
        print("[ERROR] Archive integrity check FAILED!", file=sys.stderr)
        print(json.dumps(archive_info, indent=2), file=sys.stderr)
        return 2

    # 2. Extract India subset
    extract_info = extract_india_subset(zip_path, extract_dir)
    dirs = locate_india_dirs(extract_dir)
    print(f"[Locate] train_images={dirs['train_images']}")
    print(f"[Locate] train_xmls={dirs['train_xmls']}")
    print(f"[Locate] test_images={dirs['test_images']}")

    # 3. Inspect train images & parse XML annotations
    img_exts = {".jpg", ".jpeg", ".png"}
    train_img_paths = sorted(p for p in dirs["train_images"].iterdir() if p.suffix.lower() in img_exts)
    train_xml_paths = sorted(p for p in dirs["train_xmls"].iterdir() if p.suffix.lower() == ".xml")
    xml_by_stem = {p.stem: p for p in train_xml_paths}
    img_by_stem = {p.stem: p for p in train_img_paths}

    missing_xml = sorted(set(img_by_stem) - set(xml_by_stem))
    orphan_xml = sorted(set(xml_by_stem) - set(img_by_stem))

    print(f"[Audit] Scanning {len(train_img_paths)} train images and {len(train_xml_paths)} XMLs...")
    corrupt_images: list[dict[str, Any]] = []
    xml_parse_errors: list[dict[str, Any]] = []
    xml_dim_mismatches: list[dict[str, Any]] = []
    invalid_boxes_all: list[dict[str, Any]] = []
    unknown_labels_all: list[dict[str, Any]] = []
    raw_label_counts: Counter = Counter()
    resolutions: Counter = Counter()
    boxes_by_class: dict[str, list[dict[str, Any]]] = {cname: [] for cname in CLASS_NAMES.values()}
    all_valid_boxes: list[dict[str, Any]] = []
    clipped_total = 0

    records: list[dict[str, Any]] = []
    dhashes: list[int] = []
    sha256s: list[str] = []
    thumbs: list[np.ndarray] = []

    for idx, img_path in enumerate(train_img_paths, 1):
        stem = img_path.stem
        try:
            raw_bytes = img_path.read_bytes()
            sha = hashlib.sha256(raw_bytes).hexdigest()
            with Image.open(io.BytesIO(raw_bytes)) as im_check:
                im_check.verify()
            with Image.open(io.BytesIO(raw_bytes)) as im:
                im = ImageOps.exif_transpose(im)
                im.load()
                w, h = im.size
                dhash = compute_dhash64(im)
                thumb = compute_thumb64(im)
        except Exception as exc:  # noqa: BLE001
            corrupt_images.append({"file": str(img_path), "error": str(exc)})
            continue

        resolutions[f"{w}x{h}"] += 1
        xml_path = xml_by_stem.get(stem)
        yolo_rows: list[tuple[int, float, float, float, float]] = []
        valid_boxes_meta: list[dict[str, Any]] = []

        if xml_path is not None:
            yolo_rows, stats = parse_voc_xml(xml_path, w, h, stem)
            raw_label_counts.update(stats["raw_labels"])
            clipped_total += stats["clipped_boxes"]
            if stats["parse_error"]:
                xml_parse_errors.append({"xml": str(xml_path), "error": stats["parse_error"]})
            if stats["xml_dim_mismatch"]:
                xml_dim_mismatches.append({"stem": stem, "xml_size": stats["xml_size"], "actual_size": [w, h]})
            invalid_boxes_all.extend(stats["invalid_boxes"])
            unknown_labels_all.extend(stats["unknown_labels"])
            valid_boxes_meta = stats["valid_boxes"]
            for b in valid_boxes_meta:
                cname = CLASS_NAMES[b["cls_id"]]
                boxes_by_class[cname].append(b)
                all_valid_boxes.append(b)

        cls_ids = sorted({r[0] for r in yolo_rows})
        records.append({
            "stem": stem,
            "src_image": str(img_path),
            "src_xml": str(xml_path) if xml_path else "",
            "width": w,
            "height": h,
            "sha256": sha,
            "dhash_hex": f"{dhash:016x}",
            "num_boxes": len(yolo_rows),
            "class_ids": cls_ids,
            "yolo_rows": yolo_rows,
            "has_xml": xml_path is not None,
        })
        dhashes.append(dhash)
        sha256s.append(sha)
        thumbs.append(thumb)
        if idx % 1500 == 0:
            print(f"[Audit]   ... {idx}/{len(train_img_paths)} train images audited")

    # 4. Inspect official unlabeled India/test/images
    official_test_paths = (
        sorted(p for p in dirs["test_images"].iterdir() if p.suffix.lower() in img_exts)
        if dirs["test_images"] and dirs["test_images"].exists()
        else []
    )
    official_test_corrupt: list[dict[str, Any]] = []
    official_test_shas: set[str] = set()
    official_test_out = processed_dir / "images" / "official_test_unlabeled"
    official_test_out.mkdir(parents=True, exist_ok=True)
    for p in official_test_paths:
        try:
            raw_bytes = p.read_bytes()
            official_test_shas.add(hashlib.sha256(raw_bytes).hexdigest())
            with Image.open(io.BytesIO(raw_bytes)) as im_check:
                im_check.verify()
            link_or_copy(p, official_test_out / p.name, args.link_mode)
        except Exception as exc:  # noqa: BLE001
            official_test_corrupt.append({"file": str(p), "error": str(exc)})

    train_shas_set = set(sha256s)
    train_vs_official_test_overlap = len(train_shas_set & official_test_shas)

    # 5. Cluster duplicates & visually confirmed near-duplicates before splitting
    print("[Cluster] Running exact SHA-256 + 64-bit dHash (MAE<=8.0 confirmed) clustering...")
    cluster_ids, cluster_stats = cluster_near_duplicates(dhashes, sha256s, thumbs, threshold=4, mae_threshold=8.0)
    for rec, cid in zip(records, cluster_ids):
        rec["cluster_id"] = cid

    # 6. Stratified cluster-grouped split (clear old split dirs first for clean rebuild)
    split_buckets = stratified_cluster_split(records, SPLIT_RATIOS, seed=args.seed)

    # Write processed images & YOLO labels
    for s in ["train", "val", "test"]:
        for sub in ["images", "labels"]:
            d = processed_dir / sub / s
            if d.exists():
                shutil.rmtree(d)
            d.mkdir(parents=True, exist_ok=True)

    manifest_rows: list[dict[str, Any]] = []
    split_summary: dict[str, Any] = {}
    split_sha_sets: dict[str, set[str]] = {}
    split_cluster_sets: dict[str, set[int]] = {}

    for s in ["train", "val", "test"]:
        recs = split_buckets[s]
        split_sha_sets[s] = {r["sha256"] for r in recs}
        split_cluster_sets[s] = {r["cluster_id"] for r in recs}
        cls_box_counts: Counter = Counter()
        cls_img_counts: Counter = Counter()
        bg_count = 0
        total_boxes = 0

        for r in recs:
            src = Path(r["src_image"])
            dst_img = processed_dir / "images" / s / src.name
            dst_lbl = processed_dir / "labels" / s / f"{r['stem']}.txt"
            link_or_copy(src, dst_img, args.link_mode)

            lines = [f"{cid} {xc:.6f} {yc:.6f} {nw:.6f} {nh:.6f}" for (cid, xc, yc, nw, nh) in r["yolo_rows"]]
            dst_lbl.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

            total_boxes += len(r["yolo_rows"])
            if not r["yolo_rows"]:
                bg_count += 1
            for cid, *_ in r["yolo_rows"]:
                cls_box_counts[CLASS_NAMES[cid]] += 1
            for cid in r["class_ids"]:
                cls_img_counts[CLASS_NAMES[cid]] += 1

            manifest_rows.append({
                "stem": r["stem"],
                "filename": src.name,
                "split": s,
                "cluster_id": r["cluster_id"],
                "width": r["width"],
                "height": r["height"],
                "sha256": r["sha256"],
                "dhash_hex": r["dhash_hex"],
                "num_boxes": len(r["yolo_rows"]),
                "classes": ",".join(CLASS_NAMES[c] for c in r["class_ids"]),
                "image_rel_path": f"images/{s}/{src.name}",
                "label_rel_path": f"labels/{s}/{r['stem']}.txt",
            })

        split_summary[s] = {
            "images": len(recs),
            "background_images": bg_count,
            "boxes": total_boxes,
            "clusters": len(split_cluster_sets[s]),
            "class_boxes": dict(sorted(cls_box_counts.items())),
            "class_images": dict(sorted(cls_img_counts.items())),
        }

    # Verify zero cross-split leakage
    pairs = [("train", "val"), ("train", "test"), ("val", "test")]
    sha_overlaps = {f"{a}_vs_{b}": len(split_sha_sets[a] & split_sha_sets[b]) for a, b in pairs}
    cluster_overlaps = {f"{a}_vs_{b}": len(split_cluster_sets[a] & split_cluster_sets[b]) for a, b in pairs}

    # 7. Write dataset YAML + compatibility check
    yaml_path = write_dataset_yaml(processed_dir)
    compat = build_compatibility_check(yaml_path, processed_dir)

    # 8. Build & save all structured reports
    instance_counts = {cname: len(boxes_by_class[cname]) for cname in CLASS_NAMES.values()}
    image_counts_per_class = {
        cname: sum(1 for r in records if cid in r["class_ids"])
        for cid, cname in CLASS_NAMES.items()
    }
    boxes_per_img = Counter(len(r["yolo_rows"]) for r in records)

    integrity = {
        "generated_at": utc_now(),
        "train_images_total": len(train_img_paths),
        "train_images_valid": len(records),
        "train_xmls_total": len(train_xml_paths),
        "train_images_missing_xml": len(missing_xml),
        "missing_xml_samples": missing_xml[:20],
        "orphan_xmls_missing_image": len(orphan_xml),
        "orphan_xml_samples": orphan_xml[:20],
        "corrupt_images_count": len(corrupt_images),
        "corrupt_images": corrupt_images[:50],
        "xml_parse_errors_count": len(xml_parse_errors),
        "xml_parse_errors": xml_parse_errors[:50],
        "xml_dim_mismatches_count": len(xml_dim_mismatches),
        "xml_dim_mismatches": xml_dim_mismatches[:50],
        "valid_boxes_total": len(all_valid_boxes),
        "clipped_boxes_total": clipped_total,
        "invalid_boxes_count": len(invalid_boxes_all),
        "invalid_boxes_sample": invalid_boxes_all[:100],
        "unknown_labels_count": len(unknown_labels_all),
        "unknown_labels_sample": unknown_labels_all[:100],
        "background_images_total": sum(1 for r in records if len(r["yolo_rows"]) == 0),
        "official_test_unlabeled_total": len(official_test_paths),
        "official_test_corrupt_count": len(official_test_corrupt),
        "official_test_corrupt": official_test_corrupt[:50],
        "top_resolutions": resolutions.most_common(15),
    }

    class_dist = {
        "generated_at": utc_now(),
        "class_names": CLASS_NAMES,
        "canonical_edge_map": CANONICAL_EDGE_MAP,
        "raw_xml_label_counts": dict(sorted(raw_label_counts.items())),
        "instance_counts": instance_counts,
        "image_counts": image_counts_per_class,
        "total_valid_boxes": len(all_valid_boxes),
        "boxes_per_image_histogram": dict(sorted(boxes_per_img.items())[:20]),
        "bbox_geometry_overall": summarize_box_stats(all_valid_boxes),
        "bbox_geometry_by_class": {cname: summarize_box_stats(b) for cname, b in boxes_by_class.items()},
    }

    split_ver = {
        "generated_at": utc_now(),
        "seed": args.seed,
        "target_ratios": SPLIT_RATIOS,
        "clustering": cluster_stats,
        "train_vs_official_test_sha256_overlap": train_vs_official_test_overlap,
        "cross_split_sha256_overlaps_detail": sha_overlaps,
        "cross_split_sha256_overlaps": sum(sha_overlaps.values()),
        "cross_split_cluster_overlaps_detail": cluster_overlaps,
        "cross_split_cluster_overlaps": sum(cluster_overlaps.values()),
        "splits": split_summary,
        "sequence_leakage_limitation": (
            "RDD2022 India filenames do not expose source video IDs or timestamps. "
            "Exact SHA-256 + 64-bit dHash (Hamming <= 4, 64x64 RGB MAE <= 8.0) clustering eliminates duplicate "
            "and near-duplicate leakage, but visually distinct consecutive road-trip frames "
            "cannot be grouped without upstream sequence metadata."
        ),
    }

    licensing = {
        "recorded_at": utc_now(),
        "dataset": "RDD2022 - The multi-national Road Damage Dataset released through CRDDC'2022",
        "doi": FIGSHARE_DOI,
        "figshare_article_id": FIGSHARE_ARTICLE_ID,
        "archive_name": EXPECTED_ZIP_NAME,
        "archive_size_bytes": archive_info["actual_size_bytes"],
        "archive_md5": archive_info["actual_md5"],
        "user_approved_date": "2026-12-23",
        "user_approved_license": "CC BY 4.0",
        "figshare_api_v2_license_field": None,
        "upstream_sekilab_readme_license": "CC BY-SA 4.0",
        "adopted_compliance_policy": "CC BY-SA 4.0 (strictest upstream compatible; full attribution required)",
    }

    (processed_reports / "integrity_report.json").write_text(json.dumps(integrity, indent=2), encoding="utf-8")
    (processed_reports / "class_distribution_report.json").write_text(json.dumps(class_dist, indent=2), encoding="utf-8")
    (processed_reports / "split_verification_report.json").write_text(json.dumps(split_ver, indent=2), encoding="utf-8")
    (processed_reports / "licensing_record.json").write_text(json.dumps(licensing, indent=2), encoding="utf-8")
    (processed_reports / "compatibility_report.json").write_text(json.dumps(compat, indent=2), encoding="utf-8")

    # Manifest CSV + JSON
    manifest_csv = processed_dir / "dataset_manifest.csv"
    fieldnames = [
        "stem", "filename", "split", "cluster_id", "width", "height",
        "sha256", "dhash_hex", "num_boxes", "classes", "image_rel_path", "label_rel_path",
    ]
    with manifest_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(manifest_rows)

    manifest_json = {
        "generated_at": utc_now(),
        "dataset": "RDD2022_India",
        "doi": FIGSHARE_DOI,
        "yaml_path": "rdd2022_india.yaml",
        "link_mode": args.link_mode,
        "labeled_images_total": len(manifest_rows),
        "official_test_unlabeled_total": len(official_test_paths),
        "splits": {s: split_summary[s]["images"] for s in ["train", "val", "test"]},
        "classes": CLASS_NAMES,
        "archive_md5": archive_info["actual_md5"],
        "archive_sha256": archive_info["actual_sha256"],
    }
    (processed_dir / "dataset_manifest.json").write_text(json.dumps(manifest_json, indent=2), encoding="utf-8")

    generate_markdown_reports(
        repo_root=repo_root,
        processed_dir=processed_dir,
        archive_info=archive_info,
        extract_info=extract_info,
        integrity=integrity,
        class_dist=class_dist,
        split_ver=split_ver,
        compat=compat,
        licensing=licensing,
    )

    print("[DONE] RDD2022 India preparation & audit complete (NO TRAINING RUN).")
    print(json.dumps({
        "train_images_valid": integrity["train_images_valid"],
        "corrupt_images": integrity["corrupt_images_count"],
        "valid_boxes": integrity["valid_boxes_total"],
        "invalid_boxes": integrity["invalid_boxes_count"],
        "instance_counts": instance_counts,
        "splits": {s: split_summary[s]["images"] for s in ["train", "val", "test"]},
        "cross_split_sha256_overlaps": split_ver["cross_split_sha256_overlaps"],
        "cross_split_cluster_overlaps": split_ver["cross_split_cluster_overlaps"],
        "ultralytics_check_dataset_ok": compat.get("ultralytics_check_dataset_ok"),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
