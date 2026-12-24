#!/usr/bin/env python3
"""Build paired 3-class (D00, D20, D40) RDD2022 India experiment datasets.

Creates two derived datasets WITHOUT modifying data/rdd2022_processed/ or data/rdd2022_raw/:
  1. data/rdd2022_exp_full_3cls/  — Full 720x720 images (hardlinked) + remapped 3-class labels
  2. data/rdd2022_exp_roi50_3cls/ — Bottom-50% road ROI crop (720x360 JPEG q=95) + transformed labels

Class mapping (D10 excluded cleanly; original 4-class labels preserved untouched):
  source 0 (D00_Longitudinal_Crack) -> 0 (D00_Longitudinal_Crack)
  source 2 (D20_Alligator_Crack)    -> 1 (D20_Alligator_Crack)
  source 3 (D40_Pothole_Rutting)    -> 2 (D40_Pothole_Rutting)
"""

from __future__ import annotations

import json
import os
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image
import yaml

REMAP = {0: 0, 2: 1, 3: 2}
CLASS_NAMES = {
    0: "D00_Longitudinal_Crack",
    1: "D20_Alligator_Crack",
    2: "D40_Pothole_Rutting",
}
SPLITS = ["train", "val", "test"]
ROI_TOP_FRAC = 0.50  # keep bottom 50% (y in [0.50, 1.00])


def hardlink_or_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def write_yaml(ds_dir: Path, title: str) -> Path:
    yaml_path = ds_dir / "data.yaml"
    cfg = {
        "path": ".",
        "train": "images/train",
        "val": "images/val",
        "test": "images/test",
        "names": CLASS_NAMES,
    }
    header = (
        f"# {title}\n"
        "# Derived from data/rdd2022_processed (original 4-class labels preserved untouched)\n"
        "# D10 excluded from this experiment; classes remapped cleanly: 0=D00, 1=D20, 2=D40\n"
    )
    yaml_path.write_text(header + yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    return yaml_path


def main() -> int:
    repo = Path(__file__).resolve().parents[1]
    src_root = repo / "data" / "rdd2022_processed"
    full_root = repo / "data" / "rdd2022_exp_full_3cls"
    roi_root = repo / "data" / "rdd2022_exp_roi50_3cls"

    stats: dict = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_dir": str(src_root),
        "class_remap": {"0_D00": 0, "2_D20": 1, "3_D40": 2, "1_D10": "excluded"},
        "names": CLASS_NAMES,
        "roi_top_frac": ROI_TOP_FRAC,
        "full": {},
        "roi50": {},
    }

    split_stems_full: dict[str, set[str]] = {}
    split_stems_roi: dict[str, set[str]] = {}

    for split in SPLITS:
        src_imgs = sorted((src_root / "images" / split).glob("*.jpg"))
        src_lbls = src_root / "labels" / split

        for base in [full_root, roi_root]:
            (base / "images" / split).mkdir(parents=True, exist_ok=True)
            (base / "labels" / split).mkdir(parents=True, exist_ok=True)

        full_cls = Counter()
        roi_cls = Counter()
        full_pos = 0
        roi_pos = 0
        d10_excluded = 0
        roi_dropped_above = 0
        roi_top_clipped = 0
        roi_subpx_dropped = 0
        invalid_coords = 0
        stems_f: set[str] = set()
        stems_r: set[str] = set()

        for img_path in src_imgs:
            stem = img_path.stem
            lbl_path = src_lbls / f"{stem}.txt"
            if not lbl_path.exists():
                raise FileNotFoundError(f"Missing label file: {lbl_path}")

            # --- Full-frame dataset ---
            hardlink_or_copy(img_path, full_root / "images" / split / img_path.name)
            stems_f.add(stem)

            # --- ROI bottom-50% crop ---
            with Image.open(img_path) as im:
                w, h = im.size
                y0 = int(round(h * ROI_TOP_FRAC))
                roi_h = h - y0
                crop_path = roi_root / "images" / split / img_path.name
                if not crop_path.exists():
                    cropped = im.crop((0, y0, w, h))
                    cropped.save(crop_path, format="JPEG", quality=95)
            stems_r.add(stem)

            full_lines: list[str] = []
            roi_lines: list[str] = []
            for raw_line in lbl_path.read_text(encoding="utf-8").splitlines():
                parts = raw_line.strip().split()
                if not parts:
                    continue
                src_cid = int(parts[0])
                xc, yc, bw, bh = map(float, parts[1:5])
                if src_cid == 1:
                    d10_excluded += 1
                    continue
                if src_cid not in REMAP:
                    raise ValueError(f"Unexpected class ID {src_cid} in {lbl_path}")
                new_cid = REMAP[src_cid]

                # Full label
                if not (0.0 <= xc <= 1.0 and 0.0 <= yc <= 1.0 and 0.0 < bw <= 1.0 and 0.0 < bh <= 1.0):
                    invalid_coords += 1
                    raise ValueError(f"Invalid source coord in {lbl_path}: {parts}")
                full_lines.append(f"{new_cid} {xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}")
                full_cls[CLASS_NAMES[new_cid]] += 1

                # Transform box to bottom-50% ROI coordinates (y0..h mapped to 0..1)
                ymin = yc - bh / 2.0
                ymax = yc + bh / 2.0
                roi_frac_start = y0 / h
                roi_frac_span = roi_h / h

                if ymax <= roi_frac_start:
                    roi_dropped_above += 1
                    continue
                if ymin < roi_frac_start:
                    ymin_c = roi_frac_start
                    roi_top_clipped += 1
                else:
                    ymin_c = ymin
                ymax_c = min(1.0, ymax)

                new_ymin = (ymin_c - roi_frac_start) / roi_frac_span
                new_ymax = (ymax_c - roi_frac_start) / roi_frac_span
                new_bh = new_ymax - new_ymin
                new_yc = (new_ymin + new_ymax) / 2.0

                if new_bh * roi_h < 1.0 or bw * w < 1.0:
                    roi_subpx_dropped += 1
                    continue
                if not (0.0 <= xc <= 1.0 and 0.0 <= new_yc <= 1.0 and 0.0 < bw <= 1.0 and 0.0 < new_bh <= 1.0):
                    invalid_coords += 1
                    raise ValueError(f"Invalid ROI coord in {lbl_path}: {(new_cid, xc, new_yc, bw, new_bh)}")
                roi_lines.append(f"{new_cid} {xc:.6f} {new_yc:.6f} {bw:.6f} {new_bh:.6f}")
                roi_cls[CLASS_NAMES[new_cid]] += 1

            if full_lines:
                full_pos += 1
            if roi_lines:
                roi_pos += 1
            (full_root / "labels" / split / f"{stem}.txt").write_text(
                "\n".join(full_lines) + ("\n" if full_lines else ""), encoding="utf-8"
            )
            (roi_root / "labels" / split / f"{stem}.txt").write_text(
                "\n".join(roi_lines) + ("\n" if roi_lines else ""), encoding="utf-8"
            )

        split_stems_full[split] = stems_f
        split_stems_roi[split] = stems_r
        assert stems_f == stems_r, f"Split mismatch on {split}!"

        stats["full"][split] = {
            "images": len(src_imgs),
            "positive_images": full_pos,
            "background_images": len(src_imgs) - full_pos,
            "boxes_total": sum(full_cls.values()),
            "d10_excluded": d10_excluded,
            "class_boxes": dict(sorted(full_cls.items())),
        }
        stats["roi50"][split] = {
            "images": len(src_imgs),
            "image_size": "720x360",
            "positive_images": roi_pos,
            "background_images": len(src_imgs) - roi_pos,
            "boxes_total": sum(roi_cls.values()),
            "d10_excluded": d10_excluded,
            "roi_dropped_fully_above": roi_dropped_above,
            "roi_top_clipped": roi_top_clipped,
            "roi_subpx_dropped": roi_subpx_dropped,
            "class_boxes": dict(sorted(roi_cls.items())),
        }
        print(f"[Build] {split}: full={sum(full_cls.values())} boxes | roi50={sum(roi_cls.values())} boxes (dropped={roi_dropped_above}, clipped={roi_top_clipped}, subpx={roi_subpx_dropped}, D10_excl={d10_excluded})")

    write_yaml(full_root, "RDD2022 India 3-Class (D00, D20, D40) — Full Frame 720x720")
    write_yaml(roi_root, "RDD2022 India 3-Class (D00, D20, D40) — Bottom-50% Road ROI 720x360")

    stats["splits_identical_between_full_and_roi"] = all(
        split_stems_full[s] == split_stems_roi[s] for s in SPLITS
    )
    stats["invalid_coords"] = invalid_coords

    for d in [full_root, roi_root]:
        (d / "build_verification.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")

    # Verify non-training Ultralytics compatibility for both
    from ultralytics.data.utils import check_det_dataset
    for label, d in [("full", full_root), ("roi50", roi_root)]:
        cfg = yaml.safe_load((d / "data.yaml").read_text(encoding="utf-8"))
        cfg["path"] = str(d.resolve())
        resolved = d / "resolved_data.yaml"
        resolved.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
        checked = check_det_dataset(str(resolved))
        assert checked["nc"] == 3, f"Expected nc=3 for {label}, got {checked['nc']}"
        stats[f"{label}_ultralytics_check_ok"] = True
        print(f"[Check] {label} Ultralytics check_det_dataset OK (nc={checked['nc']})")

    for d in [full_root, roi_root]:
        (d / "build_verification.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")

    print("[DONE] Both 3-class datasets built and verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
