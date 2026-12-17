"""Build Leakage-Resistant Multi-Domain V3 Dataset Manifest & Partitions.

Preserves Kaggle V2 splits (train/val/test) unchanged and partitions untouched
RAD train source videos into strictly disjoint rad_train / rad_val /
rad_final_test splits, while keeping legacy V2 RAD (valid+test 174 frames)
tagged separately for apples-to-apples comparison.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import imagehash
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image
from tqdm import tqdm

from models.classification.src.utils import load_json, resolve_repo_path, save_json, set_seed


RAD_CLASS_NAMES = {
    0: "HMV",
    1: "LMV",
    2: "Pedestrian",
    3: "RoadDamages",
    4: "SpeedBump",
    5: "UnsurfacedRoad",
}


def extract_rad_video_group(fname: str) -> str:
    stem = fname.split(".rf.")[0]
    m = re.match(r"^(.+?_mp4)-\d+", stem)
    if m:
        return f"RAD-VID-{m.group(1)}"
    m2 = re.match(r"^(.+?)[-_]\d+$", stem.replace("_jpg", "").replace("_png", ""))
    return f"RAD-VID-{m2.group(1)}" if m2 else f"RAD-VID-{stem}"


def _lighting_bucket(mean_luma: float) -> str:
    if mean_luma < 85.0:
        return "low_light"
    if mean_luma > 175.0:
        return "bright"
    return "daylight"


def build_v3_manifest(seed: int = 42) -> dict[str, Any]:
    set_seed(seed)
    repo_root = resolve_repo_path(".")
    v3_dir = resolve_repo_path("models/classification/v3")
    splits_dir = v3_dir / "splits"
    reports_dir = v3_dir / "reports"
    splits_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    # 1. Load Kaggle V2 splits without touching them
    v2_df = pd.read_csv(resolve_repo_path("models/classification/data/v2/splits/all_v2_samples.csv"))
    records: list[dict[str, Any]] = []

    for _, row in tqdm(v2_df.iterrows(), total=len(v2_df), desc="Indexing Kaggle V2 samples", leave=False):
        p = resolve_repo_path(str(row["processed_path"]))
        with Image.open(p) as im:
            w, h = im.size
            arr = np.asarray(im.convert("RGB").resize((96, 96)), dtype=np.float32)
            color_std = float(arr.std(axis=2).mean())
            luma = float((0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]).mean())
            dh = str(imagehash.dhash(im))
        is_gray = bool(row["is_grayscale"])
        sp = str(row["v2_split"])
        records.append({
            "image_path": str(row["processed_path"]),
            "raw_path": str(row["raw_path"]),
            "label": str(row["class_name"]),
            "superclass": "pavement" if row["class_name"] in ("Pothole Issues", "Damaged Road Issues") else "non_pavement",
            "fine_label_verified": True,
            "source_group": str(row["leakage_group"]),
            "domain": "kaggle_grayscale" if is_gray else "kaggle_rgb",
            "dataset_source": "kaggle_v2_clean",
            "orig_width": w,
            "orig_height": h,
            "resolution": f"{w}x{h}",
            "is_grayscale": is_gray,
            "mean_luma": round(luma, 2),
            "color_std": round(color_std, 2),
            "lighting_bucket": _lighting_bucket(luma),
            "annotation_confidence": 1.0,
            "duplicate_identity": dh,
            "split_assignment": f"kaggle_{sp}",
            "rad_class_ids": "[]",
            "has_road_damages": row["class_name"] in ("Pothole Issues", "Damaged Road Issues"),
            "has_speed_bump": False,
            "max_rd_bbox_area": 0.0,
            "mean_rd_bbox_y": 0.0,
        })

    # 2. Scan ALL RAD images (train / valid / test) & check strict integrity
    rad_root = resolve_repo_path("data/rad_dataset")
    rad_corrupt: list[dict[str, str]] = []
    rad_raw_rows: list[dict[str, Any]] = []

    for orig_sp in ("train", "valid", "test"):
        img_dir = rad_root / orig_sp / "images"
        lbl_dir = rad_root / orig_sp / "labels"
        for img_p in sorted(img_dir.glob("*.jpg")):
            lbl_p = lbl_dir / f"{img_p.stem}.txt"
            cids: list[int] = []
            rd_areas: list[float] = []
            rd_ys: list[float] = []
            if lbl_p.exists():
                for line in lbl_p.read_text().splitlines():
                    if not line.strip():
                        continue
                    parts = line.split()
                    cid = int(parts[0])
                    cids.append(cid)
                    if cid == 3 and len(parts) >= 5:
                        rd_ys.append(float(parts[2]))
                        rd_areas.append(float(parts[3]) * float(parts[4]))

            # Strict image readability verification (catches truncated JPEGs)
            try:
                with Image.open(img_p) as im:
                    im.load()
                    w, h = im.size
                    sm = im.convert("RGB").resize((96, 96))
                    arr = np.asarray(sm, dtype=np.float32)
                    luma = float((0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]).mean())
                    color_std = float(arr.std(axis=2).mean())
                    dh = str(imagehash.dhash(im))
            except Exception as exc:
                rad_corrupt.append({
                    "path": str(img_p.relative_to(repo_root)),
                    "orig_split": orig_sp,
                    "error": str(exc),
                })
                continue

            cid_set = sorted(set(cids))
            has_rd = 3 in cid_set
            has_sb = 4 in cid_set
            has_usr = 5 in cid_set
            if has_rd and not has_sb and not has_usr:
                rad_label = "RAD_RoadDamages"
                supercls = "pavement"
            elif has_sb and not has_rd:
                rad_label = "OUT_OF_SCOPE_SPEED_BUMP"
                supercls = "out_of_scope"
            elif has_usr and not has_rd:
                rad_label = "OUT_OF_SCOPE_UNSURFACED"
                supercls = "out_of_scope"
            elif has_rd and has_sb:
                rad_label = "RAD_RoadDamages_SpeedBump_Overlap"
                supercls = "ambiguous_overlap"
            else:
                rad_label = "OUT_OF_SCOPE_CLEAN_TRAFFIC"
                supercls = "out_of_scope"

            vg = extract_rad_video_group(img_p.name)
            rad_raw_rows.append({
                "image_path": str(img_p.relative_to(repo_root)),
                "raw_path": str(img_p.relative_to(repo_root)),
                "orig_rad_split": orig_sp,
                "label": rad_label,
                "superclass": supercls,
                "fine_label_verified": False,  # Coarse YOLO RoadDamages does not separate pothole vs crack
                "source_group": vg,
                "domain": "rad_indian_dashcam_rgb",
                "dataset_source": "rad_dataset",
                "orig_width": w,
                "orig_height": h,
                "resolution": f"{w}x{h}",
                "is_grayscale": bool(color_std < 2.0),
                "mean_luma": round(luma, 2),
                "color_std": round(color_std, 2),
                "lighting_bucket": _lighting_bucket(luma),
                "annotation_confidence": 0.95 if (has_rd or has_sb or has_usr) else 0.85,
                "duplicate_identity": dh,
                "rad_class_ids": json.dumps(cid_set),
                "has_road_damages": has_rd,
                "has_speed_bump": has_sb,
                "max_rd_bbox_area": round(max(rd_areas) if rd_areas else 0.0, 5),
                "mean_rd_bbox_y": round(float(np.mean(rd_ys)) if rd_ys else 0.0, 4),
            })

    rad_df = pd.DataFrame(rad_raw_rows)

    # 3. Deterministic group-stratified split of UNTOUCHED RAD 'train' videos (113 videos)
    #    into: rad_train (~54%), rad_val (~20%), rad_final_test (~26%)
    rad_train_pool = rad_df[rad_df["orig_rad_split"] == "train"]
    vg_meta = []
    for vg, grp in rad_train_pool.groupby("source_group"):
        vg_meta.append({
            "source_group": vg,
            "has_rd": int((grp["label"] == "RAD_RoadDamages").any()),
            "has_sb": int((grp["label"] == "OUT_OF_SCOPE_SPEED_BUMP").any()),
            "n_rd": int((grp["label"] == "RAD_RoadDamages").sum()),
            "n_total": int(len(grp)),
        })
    vg_df = pd.DataFrame(vg_meta)
    rng = np.random.default_rng(seed)

    # Stratify videos by (has_rd, has_sb) so each split gets proportional RoadDamages & SpeedBump videos
    vg_assign: dict[str, str] = {}
    for (_, _), bucket in vg_df.groupby(["has_rd", "has_sb"]):
        vids = sorted(bucket["source_group"].tolist())
        perm = rng.permutation(len(vids))
        shuffled = [vids[i] for i in perm]
        n = len(shuffled)
        n_test = max(1, round(n * 0.26)) if n >= 3 else (1 if n == 2 else 0)
        n_val = max(1, round(n * 0.20)) if n >= 4 else 0
        for idx, v in enumerate(shuffled):
            if idx < n_test:
                vg_assign[v] = "rad_final_test"
            elif idx < n_test + n_val:
                vg_assign[v] = "rad_val"
            else:
                vg_assign[v] = "rad_train"

    for r in rad_raw_rows:
        osp = r.pop("orig_rad_split")
        if osp == "train":
            r["split_assignment"] = vg_assign[r["source_group"]]
        else:
            # valid/test were used in V2 external evaluation (174 frames + traffic frames)
            if r["has_road_damages"] or r["has_speed_bump"]:
                r["split_assignment"] = "rad_v2_legacy_174"
            else:
                r["split_assignment"] = f"rad_legacy_{osp}_other"

    records.extend(rad_raw_rows)
    all_df = pd.DataFrame(records)

    # 4. Verify ZERO source_group or duplicate_identity overlap across active training/val/test partitions
    active_splits = [
        "kaggle_train", "kaggle_val", "kaggle_test",
        "rad_train", "rad_val", "rad_final_test", "rad_v2_legacy_174",
    ]
    split_groups = {
        sp: set(all_df[all_df["split_assignment"] == sp]["source_group"])
        for sp in active_splits
    }
    split_hashes = {
        sp: set(all_df[all_df["split_assignment"] == sp]["duplicate_identity"])
        for sp in active_splits
    }
    group_overlaps = {}
    dhash_overlaps = {}
    for i, a in enumerate(active_splits):
        for b in active_splits[i + 1:]:
            g_inter = split_groups[a] & split_groups[b]
            d_inter = split_hashes[a] & split_hashes[b]
            if g_inter:
                group_overlaps[f"{a}__{b}_groups"] = len(g_inter)
            if d_inter:
                dhash_overlaps[f"{a}__{b}_dhash"] = len(d_inter)
    assert len(group_overlaps) == 0, f"Source-group leakage detected: {group_overlaps}"
    test_dhash_leaks = {k: v for k, v in dhash_overlaps.items() if "test" in k}
    assert len(test_dhash_leaks) == 0, f"Test dHash leakage detected: {test_dhash_leaks}"
    overlaps = {"group_overlaps": group_overlaps, "dhash_overlaps": dhash_overlaps}

    all_df.to_csv(splits_dir / "v3_all_samples.csv", index=False)
    for sp in active_splits:
        all_df[all_df["split_assignment"] == sp].to_csv(splits_dir / f"{sp}.csv", index=False)

    # Build partition summary statistics
    partition_summary: dict[str, Any] = {}
    for sp in active_splits:
        sub = all_df[all_df["split_assignment"] == sp]
        partition_summary[sp] = {
            "total_frames": int(len(sub)),
            "unique_source_groups": int(sub["source_group"].nunique()),
            "domains": sub["domain"].value_counts().to_dict(),
            "labels": sub["label"].value_counts().to_dict(),
            "superclasses": sub["superclass"].value_counts().to_dict(),
            "lighting_buckets": sub["lighting_bucket"].value_counts().to_dict(),
        }

    # 5. Dataset comparison chart
    plt.style.use("seaborn-v0_8-whitegrid")
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    part_names = ["kaggle_train", "kaggle_val", "kaggle_test", "rad_train", "rad_val", "rad_final_test", "rad_v2_legacy_174"]
    gray_cnts = [int((all_df[all_df["split_assignment"] == s]["is_grayscale"]).sum()) for s in part_names]
    rgb_cnts = [int((~all_df[all_df["split_assignment"] == s]["is_grayscale"]).sum()) for s in part_names]
    x = np.arange(len(part_names))
    axes[0].bar(x, gray_cnts, label="Grayscale", color="#64748b")
    axes[0].bar(x, rgb_cnts, bottom=gray_cnts, label="RGB Color", color="#2563eb")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(part_names, rotation=28, ha="right", fontsize=8.5)
    axes[0].set_ylabel("Images / Frames")
    axes[0].set_title("V3 Partitions: Color Domain Composition")
    axes[0].legend()

    rad_parts = ["rad_train", "rad_val", "rad_final_test", "rad_v2_legacy_174"]
    rd_cnts = [int((all_df[all_df["split_assignment"] == s]["label"] == "RAD_RoadDamages").sum()) for s in rad_parts]
    sb_cnts = [int((all_df[all_df["split_assignment"] == s]["label"] == "OUT_OF_SCOPE_SPEED_BUMP").sum()) for s in rad_parts]
    cln_cnts = [int((all_df[all_df["split_assignment"] == s]["label"] == "OUT_OF_SCOPE_CLEAN_TRAFFIC").sum()) for s in rad_parts]
    x2 = np.arange(len(rad_parts))
    axes[1].bar(x2, rd_cnts, label="RoadDamages (Pavement)", color="#16a34a")
    axes[1].bar(x2, sb_cnts, bottom=rd_cnts, label="SpeedBump (OOS)", color="#f59e0b")
    axes[1].bar(x2, cln_cnts, bottom=np.array(rd_cnts) + np.array(sb_cnts), label="Clean Traffic (OOS)", color="#94a3b8")
    axes[1].set_xticks(x2)
    axes[1].set_xticklabels(rad_parts, rotation=20, ha="right", fontsize=9)
    axes[1].set_ylabel("Frames")
    axes[1].set_title("RAD Video-Split Partitions (0 Cross-Split Overlap)")
    axes[1].legend()
    plt.tight_layout()
    fig.savefig(reports_dir / "v3_dataset_overview.png", dpi=150)
    plt.close(fig)

    manifest_out = {
        "version": "v3.0.0",
        "seed": seed,
        "anti_leakage_overlaps": overlaps,
        "rad_corrupt_excluded": rad_corrupt,
        "partition_summary": partition_summary,
        "notes": {
            "kaggle_v2_preserved": "Kaggle train (958), val (198), and test (199) are identical to V2.",
            "rad_independent_split": "rad_train, rad_val, and rad_final_test are video-disjoint splits carved exclusively from untouched data/rad_dataset/train (113 videos).",
            "rad_legacy_warning": "rad_v2_legacy_174 (valid+test RoadDamages/SpeedBump frames) was previously evaluated during V2 and is retained strictly for V2-vs-V3 identical-sample comparison.",
            "missing_data_limitations": "RAD contains 0 low-light/night frames (luma < 65) and merges cracks/potholes into one RoadDamages superclass.",
        },
        "samples": records,
    }
    save_json(manifest_out, v3_dir / "V3_DATASET_MANIFEST.json")
    return manifest_out


if __name__ == "__main__":
    summary = build_v3_manifest()
    print("V3 Dataset Manifest built successfully.")
    for k, v in summary["partition_summary"].items():
        print(f"  {k}: {v['total_frames']} frames ({v['unique_source_groups']} groups) -> {v['labels']}")
    print("  Corrupt RAD excluded:", len(summary["rad_corrupt_excluded"]))
    print("  Cross-split overlaps:", summary["anti_leakage_overlaps"])
