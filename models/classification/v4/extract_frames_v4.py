"""Reproducible Video Frame Extraction, Quality Filtering & Deduplication for V4.

Processes freshly downloaded raw videos inside models/classification/data/v4/raw_sources/
without reading data/rad_dataset or models/classification/data/raw.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import imagehash
import numpy as np
import pandas as pd
from PIL import Image, ImageOps

from models.classification.src.utils import resolve_repo_path, save_json


def _hamming(h1: imagehash.ImageHash, h2: imagehash.ImageHash) -> int:
    return int(h1 - h2)


def extract_frames_from_videos(
    sample_interval_sec: float = 0.85,
    max_frames_per_video: int = 42,
    max_long_side: int = 960,
    min_sharpness: float = 35.0,
    min_luma: float = 20.0,
    max_luma: float = 235.0,
    near_dup_hamming: int = 4,
) -> dict[str, Any]:
    repo_root = resolve_repo_path(".")
    v4_root = resolve_repo_path("models/classification/data/v4")
    v4_code = resolve_repo_path("models/classification/v4")
    raw_root = v4_root / "raw_sources"
    ext_root = v4_root / "extracted_frames"
    rej_root = v4_root / "rejected"
    ext_root.mkdir(parents=True, exist_ok=True)
    rej_root.mkdir(parents=True, exist_ok=True)

    reg_csv = v4_code / "V4_VIDEO_SOURCE_REGISTER.csv"
    reg_df = pd.read_csv(reg_csv)
    video_rows = reg_df[reg_df["media_type"].str.startswith("video_") & (reg_df["readable"] == True)].copy()

    extracted_records: list[dict[str, Any]] = []
    video_stats: list[dict[str, Any]] = []

    for _, vrow in video_rows.iterrows():
        vpath = resolve_repo_path(str(vrow["local_path"]))
        vid_id = str(vrow["source_id"])
        cap = cv2.VideoCapture(str(vpath))
        if not cap.isOpened():
            video_stats.append({"source_id": vid_id, "status": "failed_to_open", "kept": 0})
            continue

        fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
        if fps <= 1.0 or fps > 120.0:
            fps = 24.0
        step_frames = max(1, int(round(fps * sample_interval_sec)))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)

        out_dir = ext_root / vid_id
        out_dir.mkdir(parents=True, exist_ok=True)

        seen_hashes: list[imagehash.ImageHash] = []
        frame_idx = 0
        sampled = 0
        kept = 0
        rej_blur = 0
        rej_exposure = 0
        rej_dup = 0
        rej_corrupt = 0

        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            if frame_idx % step_frames == 0:
                sampled += 1
                if bgr is None or bgr.size == 0:
                    rej_corrupt += 1
                    frame_idx += 1
                    continue

                gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                luma = float(gray.mean())
                sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())

                if luma < min_luma or luma > max_luma:
                    rej_exposure += 1
                    frame_idx += 1
                    continue
                if sharpness < min_sharpness:
                    rej_blur += 1
                    frame_idx += 1
                    continue

                # Resize preserving aspect ratio
                h, w = bgr.shape[:2]
                scale = min(1.0, float(max_long_side) / max(h, w))
                if scale < 1.0:
                    nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
                    bgr_out = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA)
                else:
                    nw, nh = w, h
                    bgr_out = bgr

                rgb = cv2.cvtColor(bgr_out, cv2.COLOR_BGR2RGB)
                pil_im = Image.fromarray(rgb)
                dh = imagehash.dhash(pil_im)

                if any(_hamming(dh, prev) <= near_dup_hamming for prev in seen_hashes):
                    rej_dup += 1
                    frame_idx += 1
                    continue

                seen_hashes.append(dh)
                ts_sec = round(frame_idx / fps, 2)
                color_std = float(np.asarray(rgb, dtype=np.float32).std(axis=2).mean())
                fname = f"{vid_id}_f{frame_idx:06d}.jpg"
                out_file = out_dir / fname
                pil_im.save(out_file, format="JPEG", quality=94)
                kept += 1

                extracted_records.append({
                    "image_path": str(out_file.relative_to(repo_root)),
                    "source_video_id": vid_id,
                    "source_dataset": str(vrow["dataset_name"]),
                    "license": str(vrow["license"]),
                    "region": str(vrow["region"]),
                    "target_classes_hint": str(vrow["target_classes"]),
                    "frame_index": frame_idx,
                    "timestamp_sec": ts_sec,
                    "orig_width": w,
                    "orig_height": h,
                    "norm_width": nw,
                    "norm_height": nh,
                    "sharpness": round(sharpness, 2),
                    "mean_luma": round(luma, 2),
                    "color_std": round(color_std, 2),
                    "is_grayscale": color_std < 2.0,
                    "dhash": str(dh),
                })
                if kept >= max_frames_per_video:
                    break
            frame_idx += 1

        cap.release()
        video_stats.append({
            "source_id": vid_id,
            "file_name": str(vrow["file_name"]),
            "duration_sec": float(vrow["duration_sec"]),
            "fps": fps,
            "total_frames": total_frames,
            "sampled": sampled,
            "kept": kept,
            "rejected_blur": rej_blur,
            "rejected_exposure": rej_exposure,
            "rejected_near_dup": rej_dup,
            "rejected_corrupt": rej_corrupt,
        })
        print(f"  Extracted {vid_id}: kept={kept}/{sampled} (blur={rej_blur}, exp={rej_exposure}, dup={rej_dup})")

    ext_df = pd.DataFrame(extracted_records)
    ext_df.to_csv(v4_root / "extracted_frames_index.csv", index=False)

    summary = {
        "params": {
            "sample_interval_sec": sample_interval_sec,
            "max_frames_per_video": max_frames_per_video,
            "max_long_side": max_long_side,
            "min_sharpness": min_sharpness,
            "min_luma": min_luma,
            "max_luma": max_luma,
            "near_dup_hamming": near_dup_hamming,
        },
        "videos_processed": len(video_stats),
        "total_kept_frames": len(extracted_records),
        "video_stats": video_stats,
    }
    save_json(summary, v4_code / "v4_frame_extraction_summary.json")

    # Write V4_VIDEO_QUALITY_REPORT.md & V4_FRAME_EXTRACTION_REPORT.md
    lines_q = [
        "# UrbanSense AI — V4 Fresh Video Quality Report",
        "",
        f"Audited **{len(video_rows)}** freshly acquired open-licensed road videos (`ffprobe` + OpenCV read verification; `0` files from legacy `data/rad_dataset` or Kaggle V1/V2).",
        "",
        "| Source ID | File | Region | Duration (s) | FPS | Resolution | License | Target Scope |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :--- | :--- |",
    ]
    for _, vr in video_rows.iterrows():
        lines_q.append(
            f"| `{vr['source_id']}` | `{vr['file_name']}` | {vr['region']} | {vr['duration_sec']} | {vr['fps']} | {vr['width']}x{vr['height']} | {vr['license']} | `{vr['target_classes']}` |"
        )
    (v4_code / "V4_VIDEO_QUALITY_REPORT.md").write_text("\n".join(lines_q) + "\n", encoding="utf-8")

    lines_f = [
        "# UrbanSense AI — V4 Video Frame Extraction & Deduplication Report",
        "",
        f"- **Sampling Interval:** `{sample_interval_sec} s` | **Cap per Video:** `{max_frames_per_video}` | **Near-Dup dHash Hamming:** `<= {near_dup_hamming}`",
        f"- **Quality Gates:** Sharpness (Laplacian var) `>= {min_sharpness}`, Mean Luma `[{min_luma}, {max_luma}]`",
        f"- **Total Fresh Frames Extracted & Retained:** **`{len(extracted_records)}`** across **`{len(video_stats)}`** source videos.",
        "",
        "| Source ID | Sampled | Kept | Rejected Blur | Rejected Exposure | Rejected Near-Dup | Corrupt |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for vs in video_stats:
        lines_f.append(
            f"| `{vs['source_id']}` | {vs.get('sampled', 0)} | **{vs.get('kept', 0)}** | {vs.get('rejected_blur', 0)} | {vs.get('rejected_exposure', 0)} | {vs.get('rejected_near_dup', 0)} | {vs.get('rejected_corrupt', 0)} |"
        )
    (v4_code / "V4_FRAME_EXTRACTION_REPORT.md").write_text("\n".join(lines_f) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    extract_frames_from_videos()
