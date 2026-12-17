"""Read-only Dataset Forensics, Color/Domain Bias Analysis & Human Review Manifest Generator.

Strictly preserves all original files in data/raw/ untouched and never uses
the held-out test set for selection, relabeling, or hyperparameter tuning.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import torch
from PIL import Image, ImageOps
from torch.utils.data import DataLoader
from tqdm import tqdm

from .dataset import RoadIssueDataset, build_transforms
from .model import build_model
from .utils import load_config, resolve_repo_path, save_json, select_device


def _compute_image_forensics(img_path: Path) -> dict[str, Any]:
    """Extract objective pixel-level forensic signals from an image."""
    with Image.open(img_path) as im:
        rgb = ImageOps.exif_transpose(im).convert("RGB")
        hsv = rgb.convert("HSV")
        arr = np.asarray(rgb, dtype=np.uint8)
        hsv_arr = np.asarray(hsv, dtype=np.uint8)

    h, w, _ = arr.shape
    # Colorfulness / grayscale detection
    rg_diff = np.abs(arr[:, :, 0].astype(np.int16) - arr[:, :, 1].astype(np.int16))
    gb_diff = np.abs(arr[:, :, 1].astype(np.int16) - arr[:, :, 2].astype(np.int16))
    max_chroma_diff = int(max(rg_diff.max(), gb_diff.max()))
    mean_chroma_diff = float((rg_diff.mean() + gb_diff.mean()) / 2.0)
    is_grayscale = max_chroma_diff <= 2
    mean_saturation = float(hsv_arr[:, :, 1].mean()) / 255.0

    # Brightness / exposure / clipping
    gray = arr.mean(axis=2)
    mean_luma = float(gray.mean())
    std_luma = float(gray.std())
    pct_black_clip = float((gray <= 5.0).mean())
    pct_white_clip = float((gray >= 250.0).mean())

    # Border black-padding signature (Roboflow arbitrary/90deg rotation padding)
    border_strip = np.concatenate([
        gray[:8, :].ravel(),
        gray[-8:, :].ravel(),
        gray[:, :8].ravel(),
        gray[:, -8:].ravel(),
    ])
    border_black_pct = float((border_strip <= 8.0).mean())

    # Sharpness proxy (mean squared gradient)
    gx = np.diff(gray, axis=1)
    gy = np.diff(gray, axis=0)
    sharpness = float((gx[:-1, :] ** 2 + gy[:, :-1] ** 2).mean())

    return {
        "is_grayscale": is_grayscale,
        "max_chroma_diff": max_chroma_diff,
        "mean_chroma_diff": round(mean_chroma_diff, 3),
        "mean_saturation": round(mean_saturation, 4),
        "mean_luma": round(mean_luma, 2),
        "std_luma": round(std_luma, 2),
        "pct_black_clip": round(pct_black_clip, 4),
        "pct_white_clip": round(pct_white_clip, 4),
        "border_black_pct": round(border_black_pct, 4),
        "sharpness": round(sharpness, 2),
    }


def _scan_cross_class_hashes(df: pd.DataFrame, max_dist: int = 6) -> list[dict[str, Any]]:
    """Find cross-class perceptual-hash matches (pHash <= max_dist OR dHash <= max_dist)."""
    reps = df.drop_duplicates(["class_name", "source_prefix"]).reset_index(drop=True)
    n = len(reps)
    ph_bits = np.unpackbits(
        np.frombuffer(b"".join(bytes.fromhex(h) for h in reps["phash"]), dtype=np.uint8).reshape(n, 8),
        axis=1,
    ).astype(np.int16)
    dh_bits = np.unpackbits(
        np.frombuffer(b"".join(bytes.fromhex(h) for h in reps["dhash"]), dtype=np.uint8).reshape(n, 8),
        axis=1,
    ).astype(np.int16)
    ph_sum = ph_bits.sum(axis=1, keepdims=True)
    ph_dist = ph_sum + ph_sum.T - 2 * (ph_bits @ ph_bits.T)
    dh_sum = dh_bits.sum(axis=1, keepdims=True)
    dh_dist = dh_sum + dh_sum.T - 2 * (dh_bits @ dh_bits.T)

    cls_list = reps["class_name"].tolist()
    ii, jj = np.where((ph_dist <= max_dist) | (dh_dist <= max_dist))
    matches = []
    for i, j in zip(ii.tolist(), jj.tolist()):
        if i >= j or cls_list[i] == cls_list[j]:
            continue
        pa = resolve_repo_path(str(reps.iloc[i]["raw_path"]))
        pb = resolve_repo_path(str(reps.iloc[j]["raw_path"]))
        with Image.open(pa) as ia, Image.open(pb) as ib:
            mae = float(np.mean(np.abs(np.asarray(ia, dtype=np.float32) - np.asarray(ib, dtype=np.float32))))
        matches.append({
            "class_a": cls_list[i],
            "group_a": reps.iloc[i]["leakage_group"],
            "raw_a": str(reps.iloc[i]["raw_path"]),
            "class_b": cls_list[j],
            "group_b": reps.iloc[j]["leakage_group"],
            "raw_b": str(reps.iloc[j]["raw_path"]),
            "phash_dist": int(ph_dist[i, j]),
            "dhash_dist": int(dh_dist[i, j]),
            "pixel_mae": round(mae, 2),
        })
    matches.sort(key=lambda m: (m["pixel_mae"], min(m["phash_dist"], m["dhash_dist"])))
    return matches


def _render_grid(
    rows: pd.DataFrame,
    title: str,
    out_path: Path,
    caption_fn,
    cols: int = 4,
    border_color: str = "#dc2626",
) -> None:
    n = len(rows)
    if n == 0:
        return
    r_cnt = max(1, (n + cols - 1) // cols)
    fig, axes = plt.subplots(r_cnt, cols, figsize=(4.2 * cols, 4.3 * r_cnt))
    axes_flat = np.array(axes).reshape(-1)
    for ax in axes_flat:
        ax.axis("off")

    for idx, (_, row) in enumerate(rows.iterrows()):
        if idx >= len(axes_flat):
            break
        ax = axes_flat[idx]
        p = resolve_repo_path(str(row["raw_path"]))
        with Image.open(p) as im:
            ax.imshow(ImageOps.exif_transpose(im).convert("RGB"))
        ax.set_title(caption_fn(row), fontsize=8.0, fontweight="bold", color=border_color)
        for sp in ax.spines.values():
            sp.set_visible(True)
            sp.set_color(border_color)
            sp.set_linewidth(1.8)
    fig.suptitle(title, fontsize=13, fontweight="bold", y=0.99)
    plt.tight_layout(rect=[0, 0, 1, 0.95], h_pad=1.8, w_pad=0.8)
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def run_forensics() -> dict[str, Any]:
    cfg = load_config()
    splits_dir = resolve_repo_path(cfg["data"]["splits_dir"])
    reports_dir = resolve_repo_path(cfg["data"]["reports_dir"])
    artifacts_dir = resolve_repo_path(cfg["artifacts"]["artifacts_dir"])
    rem_dir = reports_dir / "remediation"
    rem_dir.mkdir(parents=True, exist_ok=True)

    all_df = pd.read_csv(splits_dir / "all_samples.csv")
    class_names = [c["name"] for c in cfg["data"]["classes"]]

    print(f"[FORENSICS] Extracting pixel forensics for {len(all_df)} images (read-only)...")
    forensic_rows = []
    for _, row in tqdm(all_df.iterrows(), total=len(all_df), desc="Forensic scan", leave=False):
        p = resolve_repo_path(str(row["raw_path"]))
        forensic_rows.append(_compute_image_forensics(p))
    fdf = pd.concat([all_df.reset_index(drop=True), pd.DataFrame(forensic_rows)], axis=1)

    # Flag dataset-intrinsic quality issues (no test leakage!)
    fdf["flag_rotated_border"] = fdf["border_black_pct"] >= 0.08
    fdf["flag_underexposed"] = (fdf["mean_luma"] < 45.0) | (fdf["pct_black_clip"] >= 0.35)
    fdf["flag_overexposed"] = (fdf["mean_luma"] > 210.0) | (fdf["pct_white_clip"] >= 0.35)
    fdf["flag_low_contrast"] = fdf["std_luma"] < 25.0
    fdf["flag_extreme_blur"] = fdf["sharpness"] < 60.0

    # Check within-group color consistency (did Roboflow convert some copies to grayscale, or are whole source groups grayscale?)
    grp_color_consistency = (
        fdf.groupby(["class_name", "leakage_group"])["is_grayscale"]
        .agg(["size", "sum", "mean"])
        .reset_index()
    )
    mixed_color_groups = grp_color_consistency[(grp_color_consistency["mean"] > 0.0) & (grp_color_consistency["mean"] < 1.0)]

    # Cross-class near-duplicates (intrinsic hash check)
    cross_class_hashes = _scan_cross_class_hashes(fdf, max_dist=6)
    cross_class_paths = set()
    for m in cross_class_hashes:
        if m["pixel_mae"] < 25.0:
            cross_class_paths.add(m["raw_a"])
            cross_class_paths.add(m["raw_b"])

    # Run model audit ONLY on train + val splits (NEVER touch held-out test set for decisions!)
    ckpt = torch.load(artifacts_dir / "road_issue_classifier.pt", map_location="cpu", weights_only=False)
    model, _ = build_model(ckpt["architecture"], len(class_names), pretrained=False)
    model.load_state_dict(ckpt["model_state_dict"])
    device = select_device("auto")
    model = model.to(device).eval()
    _, eval_tf = build_transforms(int(ckpt["image_size"]))

    trainval_mask = fdf["split"].isin(["train", "val"]).to_numpy()
    tv_df = fdf[trainval_mask].reset_index(drop=True)
    tv_loader = DataLoader(RoadIssueDataset(tv_df, transform=eval_tf), batch_size=64, shuffle=False)
    tv_probs = []
    with torch.no_grad():
        for imgs, _ in tv_loader:
            tv_probs.append(torch.softmax(model(imgs.to(device)), dim=1).cpu().numpy())
    tv_probs_mat = np.concatenate(tv_probs, axis=0)
    tv_pred_idx = tv_probs_mat.argmax(axis=1)
    tv_conf = tv_probs_mat.max(axis=1)

    fdf["tv_audit_pred"] = ""
    fdf["tv_audit_conf"] = np.nan
    fdf.loc[trainval_mask, "tv_audit_pred"] = [class_names[i] for i in tv_pred_idx]
    fdf.loc[trainval_mask, "tv_audit_conf"] = np.round(tv_conf, 4)

    # Check filename patterns (stock / screenshot / cctv / camera)
    def _origin_tag(fname: str) -> str:
        lo = fname.lower()
        if lo.startswith("2012-"):
            return "pk_lot_timelapse"
        if "screenshot" in lo:
            return "screenshot"
        if "maxresdefault" in lo or "hqdefault" in lo:
            return "youtube_thumb"
        if lo.startswith("img_") or lo.startswith("dsc"):
            return "camera_dcim"
        if "_jpg.rf." in lo and lo.split("_jpg.rf.")[0].isdigit():
            return "numbered_roboflow_crop"
        return "web_or_other"

    fdf["filename_origin"] = fdf["raw_path"].apply(lambda s: _origin_tag(Path(str(s)).name))

    # Build HUMAN_REVIEW_MANIFEST.csv (without auto-relabeling!)
    review_records = []
    for _, row in fdf.iterrows():
        reasons = []
        suggested = "KEEP_PENDING_REVIEW"
        rec_conf = 0.0

        if row["raw_path"] in cross_class_paths:
            reasons.append("CROSS_CLASS_NEAR_DUPLICATE")
            rec_conf = max(rec_conf, 0.90)
        if row["class_name"] == "Mixed Issues":
            reasons.append("TAXONOMY_AMBIGUOUS_MIXED_CLASS")
            suggested = "CONVERT_TO_MULTILABEL_OR_RECLASSIFY"
            rec_conf = max(rec_conf, 0.85)
        if row["flag_rotated_border"]:
            reasons.append("BAKED_IN_ROTATION_BORDER")
            rec_conf = max(rec_conf, 0.75)
        if row["flag_underexposed"]:
            reasons.append("EXTREME_UNDEREXPOSURE")
            rec_conf = max(rec_conf, 0.80)
        if row["flag_overexposed"]:
            reasons.append("EXTREME_OVEREXPOSURE")
            rec_conf = max(rec_conf, 0.80)
        if row["class_name"] == "Damaged Road Issues":
            fname_lo = Path(str(row["raw_path"])).name.lower()
            if any(kw in fname_lo for kw in ("bump", "hum", "sign", "zebra", "parking")):
                reasons.append("SPEED_BUMP_OR_NON_DEFECT_KEYWORD_IN_DAMAGED_ROAD")
                suggested = "EXCLUDE_OR_NEW_SPEED_BUMP_CLASS"
                rec_conf = max(rec_conf, 0.92)
        if row["split"] in ("train", "val") and row["tv_audit_pred"] and row["tv_audit_pred"] != row["class_name"] and row["tv_audit_conf"] >= 0.70:
            reasons.append(f"TRAINVAL_MODEL_DISAGREEMENT({row['tv_audit_pred']}@{row['tv_audit_conf']:.2f})")
            suggested = str(row["tv_audit_pred"])
            rec_conf = max(rec_conf, float(row["tv_audit_conf"]))

        if reasons:
            review_records.append({
                "image_path": row["raw_path"],
                "split_v1": row["split"],
                "current_label": row["class_name"],
                "source_group": row["leakage_group"],
                "is_grayscale": bool(row["is_grayscale"]),
                "mean_luma": row["mean_luma"],
                "border_black_pct": row["border_black_pct"],
                "reason_for_review": "; ".join(reasons),
                "suggested_label": suggested,
                "recommendation_confidence": round(rec_conf, 3),
            })

    review_df = pd.DataFrame(review_records)
    review_csv_path = resolve_repo_path("models/classification/HUMAN_REVIEW_MANIFEST.csv")
    review_df.to_csv(review_csv_path, index=False)

    # Aggregate statistics per class
    class_forensics: dict[str, Any] = {}
    for cname in class_names:
        sub = fdf[fdf["class_name"] == cname]
        reps = sub.drop_duplicates("leakage_group")
        class_forensics[cname] = {
            "total_images": int(len(sub)),
            "unique_groups": int(len(reps)),
            "copy_multiplier": round(len(sub) / max(1, len(reps)), 2),
            "grayscale_images_pct": round(float(sub["is_grayscale"].mean() * 100), 1),
            "grayscale_groups_pct": round(float(reps["is_grayscale"].mean() * 100), 1),
            "mean_saturation": round(float(sub["mean_saturation"].mean()), 4),
            "mean_luma": round(float(sub["mean_luma"].mean()), 1),
            "rotated_border_images": int(sub["flag_rotated_border"].sum()),
            "rotated_border_pct": round(float(sub["flag_rotated_border"].mean() * 100), 1),
            "underexposed_images": int(sub["flag_underexposed"].sum()),
            "overexposed_images": int(sub["flag_overexposed"].sum()),
            "low_contrast_images": int(sub["flag_low_contrast"].sum()),
            "origin_breakdown": dict(Counter(sub["filename_origin"])),
        }

    # Save forensics summary JSON
    summary = {
        "total_images": int(len(fdf)),
        "total_unique_groups": int(fdf["leakage_group"].nunique()),
        "mixed_color_groups_count": int(len(mixed_color_groups)),
        "cross_class_hash_matches_dist_le_6": cross_class_hashes,
        "human_review_rows": int(len(review_df)),
        "human_review_unique_groups": int(review_df["source_group"].nunique()) if len(review_df) else 0,
        "class_forensics": class_forensics,
    }
    save_json(summary, rem_dir / "forensics_summary.json")
    fdf.to_csv(rem_dir / "image_forensics_full.csv", index=False)

    # ---- Visualizations ----
    plt.style.use("seaborn-v0_8-whitegrid")

    # 1. Color & Domain Bias chart
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    short = [c.replace(" Issues", "") for c in class_names]
    gray_pct = [class_forensics[c]["grayscale_groups_pct"] for c in class_names]
    color_pct = [100.0 - g for g in gray_pct]
    x = np.arange(len(class_names))
    axes[0].bar(x, gray_pct, label="Grayscale Source Groups (%)", color="#475569")
    axes[0].bar(x, color_pct, bottom=gray_pct, label="Color RGB Source Groups (%)", color="#2563eb")
    for xi, gp in zip(x, gray_pct):
        axes[0].text(xi, 50, f"{gp:.1f}% Gray\n{100-gp:.1f}% Color", ha="center", va="center", color="white", fontsize=8.5, fontweight="bold")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(short, rotation=15, ha="right")
    axes[0].set_ylabel("Percentage of Unique Source Groups (%)")
    axes[0].set_title("Color vs. Grayscale Domain Split Across Classes")
    axes[0].legend()

    sns.boxplot(
        data=fdf.assign(short_cls=fdf["class_name"].str.replace(" Issues", "", regex=False)),
        x="short_cls",
        y="mean_saturation",
        ax=axes[1],
        color="#3b82f6",
    )
    axes[1].set_xlabel("Class")
    axes[1].set_ylabel("Mean HSV Saturation [0-1]")
    axes[1].set_title("HSV Color Saturation Distribution (Domain Shortcut Signal)")
    axes[1].tick_params(axis="x", rotation=15)
    plt.tight_layout()
    fig.savefig(rem_dir / "forensics_color_domain_bias.png", dpi=160)
    plt.close(fig)

    # 2. Baked-in Artifacts & Quality Issues per Class
    fig, ax = plt.subplots(figsize=(11, 5))
    rot_p = [class_forensics[c]["rotated_border_pct"] for c in class_names]
    und_p = [class_forensics[c]["underexposed_images"] / class_forensics[c]["total_images"] * 100 for c in class_names]
    ovr_p = [class_forensics[c]["overexposed_images"] / class_forensics[c]["total_images"] * 100 for c in class_names]
    w = 0.26
    b1 = ax.bar(x - w, rot_p, width=w, label="Baked-in Rotation Border (>=8% black border)", color="#7c3aed")
    b2 = ax.bar(x, und_p, width=w, label="Extreme Underexposure (luma<45)", color="#1e293b")
    b3 = ax.bar(x + w, ovr_p, width=w, label="Extreme Overexposure (luma>210)", color="#f59e0b")
    for bars in (b1, b2, b3):
        ax.bar_label(bars, fmt="%.1f%%", padding=2, fontsize=8)
    ax.set_xticks(x)
    ax.set_xticklabels(short, rotation=15, ha="right")
    ax.set_ylabel("Share of Images (%)")
    ax.set_title("Pre-existing Offline Augmentation Artifacts in Raw Dataset")
    ax.legend()
    plt.tight_layout()
    fig.savefig(rem_dir / "forensics_artifacts_rates.png", dpi=160)
    plt.close(fig)

    # 3. Visual gallery of worst offline artifacts (rotations, blackouts, overexposure)
    art_samples = pd.concat([
        fdf[fdf["flag_rotated_border"]].sort_values("border_black_pct", ascending=False).drop_duplicates("leakage_group").head(4),
        fdf[fdf["flag_underexposed"]].sort_values("mean_luma", ascending=True).drop_duplicates("leakage_group").head(4),
        fdf[fdf["flag_overexposed"]].sort_values("mean_luma", ascending=False).drop_duplicates("leakage_group").head(4),
    ], ignore_index=True)
    _render_grid(
        art_samples,
        "Forensic Gallery: Baked-in Rotations, Extreme Underexposure & Overexposure in data/raw/",
        rem_dir / "review_gallery_artifacts.png",
        caption_fn=lambda r: f"{r['class_name'].replace(' Issues','')} | {r['leakage_group']}\nLuma={r['mean_luma']:.0f} | BorderBlack={r['border_black_pct']*100:.1f}%",
        cols=4,
        border_color="#7c3aed",
    )

    # 4. Visual gallery of Mixed Issues & Damaged Road Issues source groups
    mix_dmg = pd.concat([
        fdf[fdf["class_name"] == "Mixed Issues"].drop_duplicates("leakage_group").head(8),
        fdf[fdf["class_name"] == "Damaged Road Issues"].drop_duplicates("leakage_group").head(8),
    ], ignore_index=True)
    _render_grid(
        mix_dmg,
        "Taxonomy Review Gallery: Unique Source Groups in Mixed Issues (Top 2 Rows) vs. Damaged Road (Bottom 2 Rows)",
        rem_dir / "review_gallery_mixed_vs_damaged.png",
        caption_fn=lambda r: f"{r['class_name'].replace(' Issues','')} | {r['leakage_group']}\n{Path(str(r['raw_path'])).name[:26]}",
        cols=4,
        border_color="#0284c7",
    )

    # 5. Visual gallery of Train/Val label-noise & cross-class near-dup candidates
    tv_dis = fdf[(fdf["split"].isin(["train", "val"])) & (fdf["tv_audit_pred"] != "") & (fdf["tv_audit_pred"] != fdf["class_name"])].sort_values("tv_audit_conf", ascending=False).drop_duplicates("leakage_group").head(12)
    _render_grid(
        tv_dis,
        "Human Review Gallery: Train/Val High-Confidence Label Disagreement Candidates",
        rem_dir / "review_gallery_label_noise.png",
        caption_fn=lambda r: f"Cur: {r['class_name'].replace(' Issues','')} -> Sug: {str(r['tv_audit_pred']).replace(' Issues','')}\nConf: {r['tv_audit_conf']*100:.1f}% | {r['leakage_group']} ({r['split']})",
        cols=4,
        border_color="#b91c1c",
    )

    print("[FORENSICS] Done! Summary:")
    print(f"  Mixed-color source groups: {len(mixed_color_groups)}")
    print(f"  Cross-class hash matches (dist<=6): {len(cross_class_hashes)}")
    print(f"  Human review manifest rows: {len(review_df)} ({summary['human_review_unique_groups']} unique groups)")
    for c, info in class_forensics.items():
        print(f"  {c:25s}: {info['total_images']:4d} imgs / {info['unique_groups']:3d} grps ({info['copy_multiplier']}x) | gray={info['grayscale_groups_pct']:5.1f}% | rot_border={info['rotated_border_pct']:4.1f}% | under={info['underexposed_images']:3d} | over={info['overexposed_images']:3d}")
    return summary


if __name__ == "__main__":
    run_forensics()
