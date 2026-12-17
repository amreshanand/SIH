"""Dataset V2 Manifest & Quality Comparison Builder (Read-Only Staging — No Training).

Creates DATASET_V2_MANIFEST.json and dataset_v2_comparison.png while preserving
data/raw/ untouched and without auto-relabeling human-review items.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .dataset import _group_stratified_split
from .utils import load_config, resolve_repo_path, save_json


def build_v2_manifest() -> dict[str, Any]:
    cfg = load_config()
    reports_dir = resolve_repo_path(cfg["data"]["reports_dir"])
    rem_dir = reports_dir / "remediation"
    rem_dir.mkdir(parents=True, exist_ok=True)

    fdf = pd.read_csv(rem_dir / "image_forensics_full.csv")
    class_names = [c["name"] for c in cfg["data"]["classes"]]

    # Objective pixel-corruption / severe-artifact exclusions (no test tuning!)
    fdf["exclude_blackout"] = (fdf["mean_luma"] <= 25.0) | (fdf["pct_black_clip"] >= 0.50)
    fdf["exclude_washout"] = (fdf["mean_luma"] >= 225.0) | (fdf["pct_white_clip"] >= 0.50)
    fdf["exclude_severe_border"] = fdf["border_black_pct"] >= 0.15
    fdf["exclude_objective_artifact"] = (
        fdf["exclude_blackout"] | fdf["exclude_washout"] | fdf["exclude_severe_border"]
    )

    # Taxonomy / keyword quarantine flags (explicitly logged, NOT auto-relabeled)
    fdf["flag_speed_bump_keyword"] = (
        (fdf["class_name"] == "Damaged Road Issues")
        & fdf["raw_path"].str.lower().str.contains("bump|hum|sign|zebra|parking")
    )
    fdf["flag_mixed_quarantine"] = fdf["class_name"] == "Mixed Issues"

    # Score each image's visual cleanliness to pick 1 canonical representative per group
    # Prefer: color (if available), low border_black_pct, balanced luma near 120, higher sharpness
    fdf["quality_score"] = (
        (~fdf["is_grayscale"]).astype(float) * 20.0
        - fdf["border_black_pct"] * 100.0
        - np.abs(fdf["mean_luma"] - 120.0) / 10.0
        + np.log1p(fdf["sharpness"])
    )

    # Pool A: All non-corrupted images (retaining up to 2 cleanest copies per group, excluding blackout/washout/severe border)
    clean_pool = fdf[~fdf["exclude_objective_artifact"]].copy()

    # Pool B (Recommended Canonical V2 Core): 1 cleanest representative per clean source group,
    # excluding Mixed Issues (pending multi-label / taxonomy sign-off) and speed-bump-flagged Damaged Road groups
    core_candidates = clean_pool[
        (~clean_pool["flag_mixed_quarantine"]) & (~clean_pool["flag_speed_bump_keyword"])
    ].copy()
    core_canonical = (
        core_candidates.sort_values("quality_score", ascending=False)
        .drop_duplicates("leakage_group")
        .reset_index(drop=True)
    )

    # Preserve V1 split assignment per leakage_group wherever possible so no train/test leakage is introduced!
    group_to_v1_split = fdf.groupby("leakage_group")["split"].first().to_dict()
    core_canonical["v2_split"] = core_canonical["leakage_group"].map(group_to_v1_split)

    # Also build a clean 5-class canonical table (including Mixed groups that passed pixel checks) for reference
    five_class_canonical = (
        clean_pool.sort_values("quality_score", ascending=False)
        .drop_duplicates("leakage_group")
        .reset_index(drop=True)
    )
    five_class_canonical["v2_split"] = five_class_canonical["leakage_group"].map(group_to_v1_split)

    # External untouched validation index from data/rad_dataset (valid + test splits)
    external_rad_samples = []
    rad_root = resolve_repo_path("data/rad_dataset")
    if rad_root.exists():
        for r_split in ("valid", "test"):
            lbl_dir = rad_root / r_split / "labels"
            img_dir = rad_root / r_split / "images"
            if not lbl_dir.exists():
                continue
            for lf in sorted(lbl_dir.glob("*.txt")):
                img_p = img_dir / (lf.stem + ".jpg")
                if not img_p.exists():
                    continue
                cls_ids = sorted({int(line.split()[0]) for line in lf.read_text().splitlines() if line.strip()})
                if 3 in cls_ids or 4 in cls_ids:
                    external_rad_samples.append({
                        "image_path": str(img_p.relative_to(resolve_repo_path("."))),
                        "rad_split": r_split,
                        "rad_class_ids": cls_ids,
                        "has_road_damages": 3 in cls_ids,
                        "has_speed_bump": 4 in cls_ids,
                    })

    # Verify 0 overlap across V2 splits
    v2_split_groups = {
        sp: set(core_canonical[core_canonical["v2_split"] == sp]["leakage_group"])
        for sp in ("train", "val", "test")
    }
    assert len(v2_split_groups["train"] & v2_split_groups["val"]) == 0
    assert len(v2_split_groups["train"] & v2_split_groups["test"]) == 0
    assert len(v2_split_groups["val"] & v2_split_groups["test"]) == 0

    exclusion_counts = {
        "total_v1_raw_images": int(len(fdf)),
        "excluded_blackout": int(fdf["exclude_blackout"].sum()),
        "excluded_washout": int(fdf["exclude_washout"].sum()),
        "excluded_severe_rotation_border": int(fdf["exclude_severe_border"].sum()),
        "total_excluded_objective_artifacts": int(fdf["exclude_objective_artifact"].sum()),
        "quarantined_mixed_issues_images": int(fdf["flag_mixed_quarantine"].sum()),
        "quarantined_damaged_road_speed_bump_images": int(fdf["flag_speed_bump_keyword"].sum()),
        "clean_pool_images_before_dedup": int(len(clean_pool)),
        "v2_core_4class_canonical_groups": int(len(core_canonical)),
        "v2_5class_canonical_groups": int(len(five_class_canonical)),
    }

    v2_core_dist = {}
    for cname in [c for c in class_names if c != "Mixed Issues"]:
        sub = core_canonical[core_canonical["class_name"] == cname]
        v2_core_dist[cname] = {
            "total_canonical_groups": int(len(sub)),
            "train": int((sub["v2_split"] == "train").sum()),
            "val": int((sub["v2_split"] == "val").sum()),
            "test": int((sub["v2_split"] == "test").sum()),
        }

    manifest = {
        "version": "2.0-proposal-staged",
        "status": "PENDING_TAXONOMY_AND_HUMAN_REVIEW_APPROVAL",
        "raw_data_preserved_untouched": True,
        "test_set_leakage_overlaps": {"train_val": 0, "train_test": 0, "val_test": 0},
        "filtering_summary": exclusion_counts,
        "recommended_v2_core_4class_distribution": v2_core_dist,
        "external_untouched_validation": {
            "source": "data/rad_dataset (valid + test splits)",
            "total_selected_frames": len(external_rad_samples),
            "frames_with_road_damages": sum(1 for s in external_rad_samples if s["has_road_damages"]),
            "frames_with_speed_bump": sum(1 for s in external_rad_samples if s["has_speed_bump"]),
            "note": "Color Indian dashcam frames reserved strictly for zero-shot / external domain evaluation.",
        },
        "v2_core_samples": core_canonical[
            ["raw_path", "class_name", "leakage_group", "v2_split", "is_grayscale", "mean_luma", "border_black_pct", "quality_score"]
        ].to_dict(orient="records"),
        "quarantined_mixed_groups": sorted(fdf[fdf["flag_mixed_quarantine"]]["leakage_group"].unique().tolist()),
        "quarantined_speed_bump_groups": sorted(fdf[fdf["flag_speed_bump_keyword"]]["leakage_group"].unique().tolist()),
        "external_rad_samples": external_rad_samples,
    }

    manifest_path = resolve_repo_path("models/classification/DATASET_V2_MANIFEST.json")
    save_json(manifest, manifest_path)

    # Plot V1 vs V2 comparison
    plt.style.use("seaborn-v0_8-whitegrid")
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    short = [c.replace(" Issues", "") for c in class_names]
    v1_imgs = [int((fdf["class_name"] == c).sum()) for c in class_names]
    v1_grps = [int(fdf[fdf["class_name"] == c]["leakage_group"].nunique()) for c in class_names]
    v2_grps = [int((core_canonical["class_name"] == c).sum()) for c in class_names]

    x = np.arange(len(class_names))
    w = 0.27
    b1 = axes[0].bar(x - w, v1_imgs, width=w, label="V1 Raw Images (Roboflow Copies)", color="#94a3b8")
    b2 = axes[0].bar(x, v1_grps, width=w, label="V1 Unique Source Groups", color="#2563eb")
    b3 = axes[0].bar(x + w, v2_grps, width=w, label="V2 Clean Canonical Groups", color="#16a34a")
    for bars in (b1, b2, b3):
        axes[0].bar_label(bars, padding=2, fontsize=7.5)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(short, rotation=15, ha="right")
    axes[0].set_ylabel("Count")
    axes[0].set_title("Dataset V1 Raw vs. V2 Clean Canonical Source Groups")
    axes[0].legend(fontsize=8)

    # Right subplot: Waterfall of V1 -> V2 filtering
    stages = [
        "V1 Raw\nImages",
        "After Objective\nArtifact Filter",
        "After Speed-Bump\n& Mixed Quarantine",
        "V2 Canonical\n(1 / Group)",
    ]
    vals = [
        len(fdf),
        len(clean_pool),
        len(core_candidates),
        len(core_canonical),
    ]
    colors = ["#64748b", "#0ea5e9", "#f59e0b", "#16a34a"]
    bars = axes[1].bar(stages, vals, color=colors, width=0.55)
    axes[1].bar_label(bars, padding=3, fontsize=9, fontweight="bold")
    axes[1].set_ylabel("Image / Group Count")
    axes[1].set_title("Dataset V2 Remediation Funnel (Read-Only Staged)")
    plt.tight_layout()
    fig.savefig(rem_dir / "dataset_v2_comparison.png", dpi=160)
    plt.close(fig)

    print("[DATASET_V2] Manifest written to:", manifest_path)
    print("  Filtering summary:", exclusion_counts)
    print("  V2 4-class canonical distribution:", v2_core_dist)
    print("  External RAD samples:", manifest["external_untouched_validation"])
    return manifest


if __name__ == "__main__":
    build_v2_manifest()
