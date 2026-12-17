"""Build V4 5-Class ROI Dataset, Group-Stratified Leak-Free Splits & Audit Reports.

Sources strictly from models/classification/data/v4/raw_sources/ and extracted_frames/.
Zero files from data/rad_dataset, models/classification/data/raw, or data/v2.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
from typing import Any
import xml.etree.ElementTree as ET

import cv2
import imagehash
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image, ImageOps

from edge.inference.roi_extractor import extract_road_roi, sanitize_bbox
from models.classification.src.utils import resolve_repo_path, save_json, set_seed
from models.classification.v4.models_v4 import V4_CLASSES

FORBIDDEN_TOKENS = ("rad_dataset", "data/raw", "data/v2")
COCO_VEHICLE_IDS = {1, 2, 3, 5, 7}  # bicycle, car, motorcycle, bus, truck


class UnionFind:
    def __init__(self, n: int) -> None:
        self.p = list(range(n))

    def find(self, x: int) -> int:
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def _enforce_min_roi_size(box: list[int], w: int, h: int, min_side: int = 112) -> list[int]:
    x1, y1, x2, y2 = box
    bw, bh = x2 - x1, y2 - y1
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    tw = max(bw, min(w, min_side))
    th = max(bh, min(h, min_side))
    nx1 = max(0, int(round(cx - tw / 2.0)))
    ny1 = max(0, int(round(cy - th / 2.0)))
    nx2 = min(w, nx1 + int(round(tw)))
    ny2 = min(h, ny1 + int(round(th)))
    nx1 = max(0, nx2 - int(round(tw)))
    ny1 = max(0, ny2 - int(round(th)))
    return [nx1, ny1, nx2, ny2]


def _parse_yolo_any_to_xyxy(line: str, w: int, h: int) -> tuple[int, list[int]] | None:
    parts = line.strip().split()
    if len(parts) < 5:
        return None
    cls_id = int(float(parts[0]))
    vals = [float(x) for x in parts[1:]]
    if len(vals) == 4:
        xc, yc, bw, bh = vals
        x1 = int(round((xc - bw / 2.0) * w))
        y1 = int(round((yc - bh / 2.0) * h))
        x2 = int(round((xc + bw / 2.0) * w))
        y2 = int(round((yc + bh / 2.0) * h))
    else:
        xs = vals[0::2]
        ys = vals[1::2]
        x1 = int(round(min(xs) * w))
        y1 = int(round(min(ys) * h))
        x2 = int(round(max(xs) * w))
        y2 = int(round(max(ys) * h))
    box = sanitize_bbox([x1, y1, x2, y2], w, h, padding_ratio=0.28)
    if box is None:
        return None
    return cls_id, _enforce_min_roi_size(box, w, h, min_side=112)


def _safe_open_bgr(path: Path) -> tuple[np.ndarray | None, float, float, float]:
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            arr = np.asarray(im)
        if arr.ndim != 3 or arr.shape[0] < 48 or arr.shape[1] < 48:
            return None, 0.0, 0.0, 0.0
        color_std = float(arr.astype(np.float32).std(axis=2).mean())
        luma = float(arr.mean())
        # Reject pure document scans (>55% near-white)
        white_frac = float((arr.min(axis=2) > 240).mean())
        bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        return bgr, color_std, luma, white_frac
    except Exception:
        return None, 0.0, 0.0, 0.0


def _collect_all_candidates(yolo_vehicle_model: Any | None) -> tuple[list[dict[str, Any]], dict[str, int]]:
    repo_root = resolve_repo_path(".")
    v4_raw = resolve_repo_path("models/classification/data/v4/raw_sources")
    ext_csv = resolve_repo_path("models/classification/data/v4/extracted_frames_index.csv")

    items: list[dict[str, Any]] = []
    rejected_counts: Counter[str] = Counter()

    def _add_item(
        img_path: Path,
        label: str,
        source_name: str,
        source_group: str,
        *,
        roi_box: list[int] | None = None,
        inference_mode: str = "ROAD_REGION_ROI",
        is_speed_breaker: bool = False,
        lighting: str = "daylight",
        domain: str = "street_photo",
        bgr_cached: np.ndarray | None = None,
        min_color_std: float = 0.6,
    ) -> None:
        rel = str(img_path.relative_to(repo_root))
        if any(tok in rel for tok in FORBIDDEN_TOKENS):
            raise RuntimeError(f"Forbidden path detected: {rel}")
        if bgr_cached is None:
            bgr, cstd, luma, wfrac = _safe_open_bgr(img_path)
        else:
            bgr = bgr_cached
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            cstd = float(rgb.astype(np.float32).std(axis=2).mean())
            luma = float(rgb.mean())
            wfrac = float((rgb.min(axis=2) > 240).mean())
        if bgr is None:
            rejected_counts["corrupt_or_too_small"] += 1
            return
        if cstd < min_color_std:
            rejected_counts["grayscale_or_archival"] += 1
            return
        if luma < 22.0 or luma > 235.0 or wfrac > 0.55:
            rejected_counts["document_scan_or_overexposed"] += 1
            return

        h, w = bgr.shape[:2]
        if roi_box is None:
            roi_res = extract_road_roi(
                bgr,
                detections=None,
                allow_road_band_roi=(inference_mode == "ROAD_REGION_ROI"),
                allow_full_frame_fallback=True,
            )
            roi_box = roi_res.roi_bbox or [0, 0, w, h]
            inference_mode = roi_res.inference_mode

        roi_box = [int(round(v)) for v in roi_box]
        rx1, ry1, rx2, ry2 = roi_box
        crop_bgr = bgr[ry1:ry2, rx1:rx2]
        if crop_bgr.size == 0 or crop_bgr.shape[0] < 24 or crop_bgr.shape[1] < 24:
            crop_bgr = bgr
            roi_box = [0, 0, w, h]
            inference_mode = "FULL_FRAME_FALLBACK"

        pil_full = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        dh = str(imagehash.dhash(pil_full))

        items.append({
            "orig_path": rel,
            "full_frame_path": rel,
            "label": label,
            "source_name": source_name,
            "source_group": source_group,
            "roi_bbox": roi_box,
            "inference_mode": inference_mode,
            "is_speed_breaker": is_speed_breaker,
            "lighting": lighting,
            "domain": domain,
            "width": w,
            "height": h,
            "color_std": round(cstd, 2),
            "phash": dh,
        })

    # 1. Extracted Video Frames (Bangalore GoPro + Mumbai Wikimedia + Wikimedia Pothole)
    if ext_csv.exists():
        ext_df = pd.read_csv(ext_csv)
        for _, row in ext_df.iterrows():
            vid_id = str(row["source_video_id"])
            fpath = resolve_repo_path(str(row["image_path"]))
            if not fpath.exists():
                continue
            if vid_id.startswith("MEND-YJ-"):
                is_sb = "hump" in vid_id.lower()
                # Focus on mid-lower road horizon band to exclude motorcycle handlebars at bottom
                bgr_t, *_ = _safe_open_bgr(fpath)
                if bgr_t is None:
                    continue
                ht, wt = bgr_t.shape[:2]
                road_band = [0, int(round(ht * 0.36)), wt, int(round(ht * 0.78))]
                _add_item(
                    fpath, "CLEAN_ROAD", "Mendeley-Bangalore-Dashcam", vid_id,
                    roi_box=road_band, inference_mode="ROAD_REGION_ROI", is_speed_breaker=is_sb,
                    domain="dashcam_india", bgr_cached=bgr_t
                )
            elif vid_id.startswith("WM-VID-Street_in_Mumbai"):
                _add_item(
                    fpath, "CLEAN_ROAD", "Wikimedia-Mumbai-Video", vid_id,
                    inference_mode="ROAD_REGION_ROI", is_speed_breaker=False, domain="dashcam_india"
                )
            elif vid_id == "WM-VID-Pothole":
                _add_item(
                    fpath, "POTHOLE", "Wikimedia-Pothole-Video", vid_id,
                    inference_mode="ROAD_REGION_ROI", domain="street_video"
                )

    # 2. RoadDefects-ISeg (Crack=0, Lane=1, Pothole=2, Speed_Breaker=3)
    iseg_root = v4_raw / "roaddefects_iseg/RoadDefects-ISeg"
    if iseg_root.exists():
        for lbl_p in sorted(iseg_root.glob("*/labels/*.txt")):
            img_p = lbl_p.parent.parent / "images" / (lbl_p.stem + ".jpg")
            if not img_p.exists():
                img_p = lbl_p.parent.parent / "images" / (lbl_p.stem + ".png")
            if not img_p.exists():
                continue
            bgr, cstd, luma, wf = _safe_open_bgr(img_p)
            if bgr is None:
                rejected_counts["corrupt_or_too_small"] += 1
                continue
            h, w = bgr.shape[:2]
            parsed = [res for ln in lbl_p.read_text().splitlines() if (res := _parse_yolo_any_to_xyxy(ln, w, h)) is not None]
            if not parsed:
                continue
            cls_present = {c for c, _ in parsed}
            stem_grp = "iseg:" + re.split(r"\.rf\.", lbl_p.stem)[0]

            if 2 in cls_present:
                boxes = [b for c, b in parsed if c == 2]
                best_box = max(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
                _add_item(img_p, "POTHOLE", "RoadDefects-ISeg", stem_grp, roi_box=best_box, inference_mode="YOLO_ROI", bgr_cached=bgr)
            elif 0 in cls_present:
                boxes = [b for c, b in parsed if c == 0]
                best_box = max(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
                _add_item(img_p, "DAMAGED_ROAD", "RoadDefects-ISeg", stem_grp, roi_box=best_box, inference_mode="YOLO_ROI", bgr_cached=bgr)
            elif 3 in cls_present:
                boxes = [b for c, b in parsed if c == 3]
                best_box = max(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
                _add_item(img_p, "CLEAN_ROAD", "RoadDefects-ISeg", stem_grp, roi_box=best_box, inference_mode="YOLO_ROI", is_speed_breaker=True, bgr_cached=bgr)
            elif 1 in cls_present:
                _add_item(img_p, "CLEAN_ROAD", "RoadDefects-ISeg", stem_grp, inference_mode="ROAD_REGION_ROI", is_speed_breaker=False, bgr_cached=bgr)

    # 3. Mendeley tp95cdvgm8 annotated potholes
    tp_dir = v4_raw / "tp95cdvgm8_potholes"
    if tp_dir.exists():
        for jpg in sorted(tp_dir.glob("Pothole-*.jpg")):
            txt = jpg.with_suffix(".txt")
            if not txt.exists():
                continue
            bgr, *_ = _safe_open_bgr(jpg)
            if bgr is None:
                continue
            h, w = bgr.shape[:2]
            parsed = [res for ln in txt.read_text().splitlines() if (res := _parse_yolo_any_to_xyxy(ln, w, h)) is not None]
            if not parsed:
                continue
            best_box = max([b for _, b in parsed], key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
            m = re.search(r"(\d+)", jpg.stem)
            seq_grp = f"tp95_seq_{(int(m.group(1)) // 12) if m else 0}"
            _add_item(jpg, "POTHOLE", "Mendeley-tp95cdvgm8", seq_grp, roi_box=best_box, inference_mode="YOLO_ROI", bgr_cached=bgr, domain="dashcam_pothole")

    # 4. RDD2022 YOLO format (myrdd2022/labels/{train,val}/*.txt: 0=D00, 1=D10, 2=D20 -> DAMAGED_ROAD; 3=D40 -> POTHOLE)
    rdd_root = v4_raw / "rdd2022/myrdd2022"
    if rdd_root.exists():
        lbl_files = sorted((rdd_root / "labels").rglob("*.txt"))
        rdd_crack_cnt = 0
        rdd_pot_cnt = 0
        for lbl_p in lbl_files:
            if rdd_crack_cnt >= 420 and rdd_pot_cnt >= 260:
                break
            rel_parts = lbl_p.relative_to(rdd_root / "labels")
            img_cand = (rdd_root / "images" / rel_parts).with_suffix(".jpg")
            if not img_cand.exists():
                img_cand = (rdd_root / "images" / rel_parts).with_suffix(".png")
            if not img_cand.exists():
                continue
            bgr, *_ = _safe_open_bgr(img_cand)
            if bgr is None:
                continue
            h, w = bgr.shape[:2]
            parsed = [res for ln in lbl_p.read_text().splitlines() if (res := _parse_yolo_any_to_xyxy(ln, w, h)) is not None]
            if not parsed:
                continue
            pots = [b for c, b in parsed if c == 3]
            cracks = [b for c, b in parsed if c in (0, 1, 2)]
            parts = img_cand.stem.split("_")
            prefix = "_".join(parts[:-1]) if len(parts) > 1 else parts[0]
            num_m = re.search(r"(\d+)$", img_cand.stem)
            seq_blk = (int(num_m.group(1)) // 25) if num_m else img_cand.stem
            grp = f"rdd_{prefix}_{seq_blk}"

            if pots and rdd_pot_cnt < 260:
                bx = max(pots, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
                _add_item(
                    img_cand, "POTHOLE", f"RDD2022-{prefix}", grp,
                    roi_box=bx, inference_mode="YOLO_ROI", bgr_cached=bgr, domain="dashcam_rdd"
                )
                rdd_pot_cnt += 1
            elif cracks and rdd_crack_cnt < 420:
                bx = max(cracks, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
                _add_item(
                    img_cand, "DAMAGED_ROAD", f"RDD2022-{prefix}", grp,
                    roi_box=bx, inference_mode="YOLO_ROI", bgr_cached=bgr, domain="dashcam_rdd"
                )
                rdd_crack_cnt += 1

    # 5. Indian Rural Dashcam July 2025 (Zenodo 15869374, CC BY 4.0) -> CLEAN_ROAD (daylight + dusk/glare)
    rural_dir = v4_raw / "indian_rural_dashcam_2025/unstructured road boundry detection dataset July 2025"
    if rural_dir.exists():
        seen_rural_stems: set[str] = set()
        rural_added = 0
        for jp in sorted(rural_dir.rglob("*.jpg")):
            if rural_added >= 240:
                break
            base_stem = re.split(r"\.rf\.|_jpg\.rf\.", jp.stem)[0]
            if base_stem in seen_rural_stems:
                continue
            seen_rural_stems.add(base_stem)
            bgr, cstd, luma, wf = _safe_open_bgr(jp)
            if bgr is None or cstd < 3.5:
                continue
            h_orig, w_orig = bgr.shape[:2]
            # Compute non-black road-band ROI in original image coordinates
            gray_cols = bgr.mean(axis=(0, 2))
            non_black = np.where(gray_cols > 16)[0]
            x1 = int(non_black[0]) if len(non_black) >= 64 else 0
            x2 = int(non_black[-1]) + 1 if len(non_black) >= 64 else w_orig
            y1 = int(round(h_orig * 0.44))
            y2 = int(round(h_orig * 0.89))  # exclude 70mai bottom OSD overlay
            num_m = re.search(r"(\d+)", base_stem)
            fnum = int(num_m.group(1)) if num_m else 0
            if fnum % 2 != 0:
                continue
            lighting = "low_light_dusk" if luma < 85.0 else "daylight"
            grp = f"rural_india_{fnum // 25}"
            _add_item(
                jp, "CLEAN_ROAD", "Zenodo-IndianRuralDashcam2025", grp,
                roi_box=[x1, y1, x2, y2], inference_mode="ROAD_REGION_ROI", is_speed_breaker=False,
                lighting=lighting, domain="dashcam_india_rural", bgr_cached=bgr
            )
            rural_added += 1

    # 6. Wikimedia Curated Categories (strict quality + archival + YOLO vehicle verification!)
    # Note: TrafficSigns-OC (Zenodo 22052437) merges intact+damaged signs into class 0 in its crop images,
    # so we rely on explicitly labeled Wikimedia Category:Damaged_road_signs for BROKEN_ROAD_SIGN.
    wm_specs = [
        ("wikimedia_illegal_parking", "ILLEGAL_PARKING", "Wikimedia-IllegalParking", True),
        ("wikimedia_damaged_signs", "BROKEN_ROAD_SIGN", "Wikimedia-DamagedSigns", False),
        ("wikimedia_potholes_india", "POTHOLE", "Wikimedia-PotholesIndia", False),
    ]
    bad_uploaders = ("us national archives", "nara", "bundesarchiv", "library of congress")
    for folder, cls_lbl, src_name, require_vehicle in wm_specs:
        wdir = v4_raw / folder
        mcsv = wdir / "metadata.csv"
        if not mcsv.exists():
            continue
        df = pd.read_csv(mcsv)
        for _, row in df.iterrows():
            fn = str(row.get("file_name", ""))
            uploader = str(row.get("uploader", "unknown")).strip()
            title_l = str(row.get("title", "")).lower()
            if any(bu in uploader.lower() for bu in bad_uploaders) or "nara" in title_l or "ticket" in title_l or "fine" in title_l:
                rejected_counts["archival_or_document"] += 1
                continue
            fpath = wdir / fn
            if not fpath.exists():
                continue
            bgr, cstd, luma, wf = _safe_open_bgr(fpath)
            if bgr is None or cstd < 3.8 or wf > 0.45:
                rejected_counts["wm_quality_or_scan"] += 1
                continue
            h, w = bgr.shape[:2]

            roi_box = None
            inf_mode = "FULL_FRAME_FALLBACK"
            if require_vehicle and yolo_vehicle_model is not None:
                res = yolo_vehicle_model.predict(source=bgr, conf=0.25, verbose=False)
                dets = []
                if res and len(res) > 0 and res[0].boxes is not None:
                    for b in res[0].boxes:
                        cid = int(b.cls.item())
                        if cid in COCO_VEHICLE_IDS:
                            xyxy = [int(v) for v in b.xyxy[0].tolist()]
                            dets.append({"class_id": cid, "class_name": res[0].names[cid], "confidence": float(b.conf.item()), "bbox": xyxy})
                if not dets:
                    rejected_counts["wm_parking_no_vehicle_detected"] += 1
                    continue
                best = max(dets, key=lambda d: (d["bbox"][2] - d["bbox"][0]) * (d["bbox"][3] - d["bbox"][1]))
                roi_box = sanitize_bbox(best["bbox"], w, h, padding_ratio=0.22)
                inf_mode = "YOLO_ROI"

            _add_item(
                fpath, cls_lbl, src_name, f"wm:{cls_lbl}:{uploader}",
                roi_box=roi_box, inference_mode=inf_mode, bgr_cached=bgr, domain="street_photo",
                min_color_std=3.8,
            )

    return items, dict(rejected_counts)


def _group_and_split(items: list[dict[str, Any]], seed: int = 42) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    set_seed(seed)
    n = len(items)
    uf = UnionFind(n)

    # Union by source_group
    grp_first: dict[str, int] = {}
    for i, it in enumerate(items):
        sg = it["source_group"]
        if sg in grp_first:
            uf.union(i, grp_first[sg])
        else:
            grp_first[sg] = i

    # Union near-duplicate perceptual hashes (hamming <= 6) across ALL classes
    hashes = [imagehash.hex_to_hash(it["phash"]) for it in items]
    exact_seen: dict[str, int] = {}
    for i, hs in enumerate(it["phash"] for it in items):
        if hs in exact_seen:
            uf.union(i, exact_seen[hs])
        else:
            exact_seen[hs] = i
    # O(N^2) integer XOR bitcount with numpy uint64 is <50ms for N~2500
    bits = np.packbits(np.array([h.hash.flatten() for h in hashes], dtype=np.uint8), axis=1).view(np.uint64).ravel()
    for i in range(n):
        xor = bits[i] ^ bits[i + 1 :]
        # Quick popcount check in Python on matches
        for offset in np.where(xor == 0)[0]:
            uf.union(i, i + 1 + int(offset))
        # Fast hamming check via bit_count for remaining
        b_i = int(bits[i])
        for j in range(i + 1, n):
            if (b_i ^ int(bits[j])).bit_count() <= 6:
                uf.union(i, j)

    comps: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        comps[uf.find(i)].append(i)

    # Assign components to train (~70%), val (~15%), test (~15%) balancing class counts & speed_breakers
    comp_list = list(comps.values())
    rng = np.random.default_rng(seed)
    rng.shuffle(comp_list)
    # Sort larger components first for smooth bin packing per majority class
    comp_list.sort(key=lambda idxs: len(idxs), reverse=True)

    target_ratios = {"train": 0.70, "val": 0.15, "test": 0.15}
    total_per_cls = Counter(it["label"] for it in items)
    split_cls_counts: dict[str, Counter[str]] = {sp: Counter() for sp in target_ratios}
    split_sb_counts: Counter[str] = Counter()

    for idxs in comp_list:
        c_cls = Counter(items[i]["label"] for i in idxs)
        has_sb = sum(1 for i in idxs if items[i]["is_speed_breaker"])

        def _deficit_score(sp: str) -> float:
            score = 0.0
            for cls, cnt in c_cls.items():
                target = target_ratios[sp] * total_per_cls[cls]
                cur = split_cls_counts[sp][cls]
                score += ((target - cur) / max(1.0, target)) * cnt
            if has_sb:
                sb_target = target_ratios[sp] * sum(1 for it in items if it["is_speed_breaker"])
                score += ((sb_target - split_sb_counts[sp]) / max(1.0, sb_target)) * 0.5
            return score

        chosen = max(target_ratios.keys(), key=_deficit_score)
        for i in idxs:
            items[i]["split"] = chosen
            items[i]["dup_group"] = f"comp_{uf.find(i)}"
            split_cls_counts[chosen][items[i]["label"]] += 1
            if items[i]["is_speed_breaker"]:
                split_sb_counts[chosen] += 1

    split_stats = {
        "total_items": n,
        "connected_components": len(comp_list),
        "splits": {sp: dict(split_cls_counts[sp]) for sp in ("train", "val", "test")},
        "speed_breakers_per_split": dict(split_sb_counts),
    }
    return items, split_stats


def _materialize_rois_and_reports(
    items: list[dict[str, Any]],
    split_stats: dict[str, Any],
    rejected_counts: dict[str, int],
) -> dict[str, Any]:
    repo_root = resolve_repo_path(".")
    roi_root = resolve_repo_path("models/classification/data/v4/processed_rois")
    if roi_root.exists():
        import shutil
        shutil.rmtree(roi_root)
    reports_dir = resolve_repo_path("models/classification/v4/reports")
    reports_dir.mkdir(parents=True, exist_ok=True)

    for idx, it in enumerate(items):
        src = resolve_repo_path(it["full_frame_path"])
        out_dir = roi_root / it["split"] / it["label"]
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"v4_{idx:05d}.jpg"
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            x1, y1, x2, y2 = it["roi_bbox"]
            crop = im.crop((x1, y1, x2, y2))
            crop.save(out_file, format="JPEG", quality=93)
        it["roi_path"] = str(out_file.relative_to(repo_root))
        it["image_path"] = it["full_frame_path"]

    # Generate contact sheets per class
    for cls in V4_CLASSES:
        c_items = [it for it in items if it["label"] == cls]
        if not c_items:
            continue
        sample = c_items[:: max(1, len(c_items) // 16)][:16]
        fig, axes = plt.subplots(4, 4, figsize=(12, 10))
        for ax, rec in zip(axes.ravel(), sample):
            ax.axis("off")
            with Image.open(resolve_repo_path(rec["roi_path"])) as im:
                ax.imshow(im)
            ax.set_title(f"{rec['source_name'][:18]} [{rec['inference_mode'][:8]}]", fontsize=7)
        for ax in list(axes.ravel())[len(sample) :]:
            ax.axis("off")
        fig.suptitle(f"V4 Class Samples (ROI): {cls} (Total={len(c_items)})", fontsize=11)
        fig.tight_layout()
        fig.savefig(reports_dir / f"v4_samples_{cls}.png", dpi=115)
        plt.close(fig)

    # Distribution chart
    fig, ax = plt.subplots(figsize=(8.5, 4.5))
    x = np.arange(len(V4_CLASSES))
    w = 0.26
    for k, (sp, col) in enumerate([("train", "#2563eb"), ("val", "#d97706"), ("test", "#059669")]):
        vals = [split_stats["splits"][sp].get(c, 0) for c in V4_CLASSES]
        ax.bar(x + (k - 1) * w, vals, w, label=sp.upper(), color=col)
    ax.set_xticks(x)
    ax.set_xticklabels(V4_CLASSES, rotation=18, ha="right", fontsize=8)
    ax.set_ylabel("Image / ROI Count")
    ax.set_title("UrbanSense V4 Fresh Dataset Distribution (Group-Split, Zero Leakage)")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(reports_dir / "v4_class_split_dist.png", dpi=140)
    plt.close(fig)

    manifest = {
        "version": "v4.0.0",
        "taxonomy": V4_CLASSES,
        "excluded_legacy_sources": ["data/rad_dataset", "models/classification/data/raw", "models/classification/data/v2"],
        "split_stats": split_stats,
        "rejected_counts": rejected_counts,
        "records": items,
    }
    v4_dir = resolve_repo_path("models/classification/v4")
    save_json(manifest, v4_dir / "V4_DATASET_MANIFEST.json")

    audit_lines = [
        "# UrbanSense AI — V4 Dataset Audit & Provenance Report",
        "",
        f"- **Total Retained Samples:** **`{len(items)}`** across **{split_stats['connected_components']}** source/hash-isolated components.",
        f"- **Excluded Legacy Sources Confirmed:** `0` images loaded from `data/rad_dataset/`, `models/classification/data/raw/`, or `models/classification/data/v2/`.",
        f"- **Leakage Check:** Union-Find over `source_group` (video ID / Wikimedia uploader / Roboflow original stem / sequential ID block) + near-duplicate `dhash` (`hamming <= 6`) guarantees zero cross-split leakage.",
        "",
        "## Class & Split Distribution",
        "",
        "| Class | Train | Val | Test | Total |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for cls in V4_CLASSES:
        tr = split_stats["splits"]["train"].get(cls, 0)
        va = split_stats["splits"]["val"].get(cls, 0)
        te = split_stats["splits"]["test"].get(cls, 0)
        audit_lines.append(f"| `{cls}` | {tr} | {va} | {te} | **{tr+va+te}** |")
    audit_lines.extend([
        "",
        f"- **Hard-Negative Speed Breakers Included (`CLEAN_ROAD`):** `{sum(split_stats['speed_breakers_per_split'].values())}` (`{split_stats['speed_breakers_per_split']}`)",
        f"- **Filtered/Rejected Candidates:** `{rejected_counts}`",
        "",
        "## Fresh Source Breakdown",
        "",
    ])
    src_cnt = Counter(it["source_name"] for it in items)
    for sname, cnt in src_cnt.most_common():
        audit_lines.append(f"- `{sname}`: **{cnt}** samples")
    (v4_dir / "V4_DATASET_AUDIT.md").write_text("\n".join(audit_lines) + "\n", encoding="utf-8")
    print(f"Built V4 Dataset Manifest: {len(items)} samples -> {dict(Counter(it['label'] for it in items))}")
    return manifest


def run_build_v4_dataset() -> dict[str, Any]:
    from ultralytics import YOLO
    yolo_path = resolve_repo_path("models/yolov8n.pt")
    yolo_model = YOLO(str(yolo_path))
    items, rejected = _collect_all_candidates(yolo_model)
    items, split_stats = _group_and_split(items, seed=42)
    return _materialize_rois_and_reports(items, split_stats, rejected)


if __name__ == "__main__":
    run_build_v4_dataset()
