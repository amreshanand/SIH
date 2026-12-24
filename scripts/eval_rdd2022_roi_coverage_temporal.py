#!/usr/bin/env python3
"""Controlled Full-Frame vs ROI-50% vs ROI-60% + Real TemporalValidator Evaluation.

Strictly evaluation-only (ZERO training, ZERO promotion, ZERO production edits):
  - Evaluates ONLY the 3 verified exterior road videos (1,295 eligible frames):
      1. frontend/public/videos/rad_pothole_dashcam.mp4     (1920x1080 @ 12.00 FPS, 205 frames)
      2. frontend/public/videos/road_pothole_inspection.mp4 (640x360   @ 25.00 FPS, 340 frames)
      3. frontend/public/videos/highway_corridor.mp4        (640x360   @ 29.97 FPS, 750 frames)
  - Excludes bad_road_15min.mp4 (12/12 visual scan points confirmed interior cabin/driver view),
    bus_preview.mp4, and bus_cabin_view.mp4 from exterior statistics.
  - Compares 4 configs on identical frames (conf=0.25, nms_iou=0.50, imgsz=640, device=mps):
      * full         : Full-Frame 30e weights on full w x h
      * roi50        : ROI-50% 30e weights on bottom 50% (y >= 0.50*h)
      * roi60_roiwt  : ROI-50% 30e weights on bottom 60% (y >= 0.40*h)  [zero-retrain inference crop]
      * roi60_fullwt : Full-Frame 30e weights on bottom 60% (y >= 0.40*h) [crop-vs-weights control]
  - Runs the REAL production ByteTrackEngine + TemporalValidator
    (min_consecutive_frames=5, min_track_age_frames=15, window_seconds=3.0)
    without modifying any production file.
  - Also logs a diagnostic-only sensitivity pass (min_consecutive=3, min_track_age=5).
  - Writes all artifacts under models/runs/rdd2022_roi_coverage_eval/ (gitignored).
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

if getattr(torch, "_us_load_patched", None) is None:
    _orig_torch_load = torch.load
    torch.load = lambda *args, **kwargs: _orig_torch_load(
        *args, **{k: v for k, v in kwargs.items() if k != "weights_only"}, weights_only=False
    )
    torch._us_load_patched = True

from ultralytics import YOLO

from edge.inference.result import InferenceResult
from edge.tracking.bytetrack_engine import ByteTrackEngine
from edge.validation.temporal_validator import TemporalValidator

CLASS_NAMES = {
    0: "D00_Longitudinal_Crack",
    1: "D20_Alligator_Crack",
    2: "D40_Pothole_Rutting",
}
SHORT_NAMES = {0: "D00", 1: "D20", 2: "D40"}
EDGE_MAP = {
    0: "longitudinal_crack",
    1: "alligator_crack",
    2: "pothole",
}
COLORS_BGR = {
    0: (0, 200, 255),
    1: (255, 100, 0),
    2: (0, 0, 255),
}

CONF_THR = 0.25
NMS_IOU = 0.50
IMGSZ = 640
DEVICE = "mps"

EXTERIOR_VIDEOS = [
    {"name": "rad_pothole_dashcam", "path": "frontend/public/videos/rad_pothole_dashcam.mp4"},
    {"name": "road_pothole_inspection", "path": "frontend/public/videos/road_pothole_inspection.mp4"},
    {"name": "highway_corridor", "path": "frontend/public/videos/highway_corridor.mp4"},
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while buf := fh.read(1024 * 1024):
            h.update(buf)
    return h.hexdigest()


def box_iou_ios(a: list[float], b: list[float]) -> tuple[float, float]:
    x1 = max(a[0], b[0])
    y1 = max(a[1], b[1])
    x2 = min(a[2], b[2])
    y2 = min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0, 0.0
    aa = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    ab = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = aa + ab - inter
    min_a = min(aa, ab)
    return (inter / union if union > 0 else 0.0), (inter / min_a if min_a > 0 else 0.0)


def draw_panel(frame: np.ndarray, dets: list[dict[str, Any]], title: str, roi_y: int | None, confirmed_ids: set[int]) -> np.ndarray:
    out = frame.copy()
    h, w = out.shape[:2]
    thick = max(1, h // 360)
    fs = max(0.45, h / 1150)
    if roi_y is not None:
        cv2.line(out, (0, roi_y), (w, roi_y), (255, 255, 0), thick)
        cv2.putText(out, f"ROI y>={roi_y}", (8, max(20, roi_y - 6)), cv2.FONT_HERSHEY_SIMPLEX, fs, (255, 255, 0), thick, cv2.LINE_AA)
    for d in dets:
        x1, y1, x2, y2 = [int(round(v)) for v in d["xyxy"]]
        cid = int(d["cls"])
        col = COLORS_BGR.get(cid, (0, 255, 0))
        tid = d.get("track_id")
        is_conf = tid in confirmed_ids if tid is not None else False
        cv2.rectangle(out, (x1, y1), (x2, y2), (0, 255, 0) if is_conf else col, thick + (1 if is_conf else 0))
        tag = f"{SHORT_NAMES[cid]} {d['conf']:.2f}" + (f" T{tid}{'*' if is_conf else ''}" if tid is not None else "")
        (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, fs, max(1, thick - 1))
        ty = max(th + 4, y1 - 3)
        cv2.rectangle(out, (x1, ty - th - 3), (x1 + tw + 4, ty + 2), (0, 255, 0) if is_conf else col, -1)
        cv2.putText(out, tag, (x1 + 2, ty - 1), cv2.FONT_HERSHEY_SIMPLEX, fs, (0, 0, 0), max(1, thick - 1), cv2.LINE_AA)
    bar_h = max(26, h // 20)
    cv2.rectangle(out, (0, 0), (w, bar_h), (20, 20, 20), -1)
    cv2.putText(out, f"{title} | dets={len(dets)} conf*={len(confirmed_ids)}", (8, int(bar_h * 0.72)), cv2.FONT_HERSHEY_SIMPLEX, max(0.45, h / 1200), (255, 255, 255), max(1, thick - 1), cv2.LINE_AA)
    return out


def analyze_temporal_and_dups(
    per_frame_dets: list[list[dict[str, Any]]],
    fps: float,
    min_consec: int,
    min_age: int,
    window_s: float = 3.0,
) -> tuple[dict[str, Any], list[set[int]]]:
    """Run REAL ByteTrackEngine + REAL TemporalValidator over sequential frames."""
    tracker = ByteTrackEngine()
    validator = TemporalValidator(
        min_consecutive_frames=min_consec,
        min_track_age_frames=min_age,
        window_seconds=window_s,
    )
    total_dets = 0
    frames_with_det = 0
    cls_counts: Counter = Counter()
    iou_dup_pairs = 0
    nested_ios_pairs = 0
    confirmed_events: list[dict[str, Any]] = []
    confirmed_ids_per_frame: list[set[int]] = []
    track_frames: dict[int, list[int]] = defaultdict(list)
    track_cls: dict[int, str] = {}

    for f_idx, dets in enumerate(per_frame_dets):
        total_dets += len(dets)
        if dets:
            frames_with_det += 1
        for i in range(len(dets)):
            cls_counts[CLASS_NAMES[dets[i]["cls"]]] += 1
            for j in range(i + 1, len(dets)):
                if dets[i]["cls"] == dets[j]["cls"]:
                    iv, ios = box_iou_ios(dets[i]["xyxy"], dets[j]["xyxy"])
                    if iv >= 0.50:
                        iou_dup_pairs += 1
                    if ios >= 0.70:
                        nested_ios_pairs += 1

        inf_objs = [
            InferenceResult(
                class_name=EDGE_MAP[d["cls"]],
                confidence=float(d["conf"]),
                bbox=(int(round(d["xyxy"][0])), int(round(d["xyxy"][1])), int(round(d["xyxy"][2])), int(round(d["xyxy"][3]))),
                source_model="road_damage",
            )
            for d in dets
        ]
        # Base timestamp offset > 0 to avoid `timestamp or time.time()` falsy zero trap!
        ts = 1000.0 + (f_idx / max(fps, 1e-6))
        tracked = tracker.process(inf_objs)
        for d, tobj in zip(dets, tracked):
            d["track_id"] = tobj.track_id
            if tobj.track_id is not None:
                track_frames[tobj.track_id].append(f_idx)
                track_cls[tobj.track_id] = tobj.class_name
        confirmed = validator.update_frame(tracked, {}, timestamp=ts)
        frame_conf_ids = {c.track_id for c in confirmed}
        for c in confirmed:
            confirmed_events.append({
                "track_id": c.track_id,
                "class_name": c.class_name,
                "confirmed_at_frame": f_idx,
                "first_frame": c.first_frame_idx,
                "consecutive_frames": c.consecutive_frames,
                "age_frames": c.track_age_frames,
                "avg_conf": round(c.average_confidence, 4),
                "last_bbox": list(c.last_bbox),
            })
        confirmed_ids_per_frame.append(frame_conf_ids)

    # Track lifecycle & disappearance/reappearance gaps
    single_frame_tracks = 0
    multi_frame_tracks = 0
    tracks_with_gaps = 0
    max_streak_overall = 0
    for tid, f_list in track_frames.items():
        if len(f_list) == 1:
            single_frame_tracks += 1
        else:
            multi_frame_tracks += 1
        gaps = sum(1 for a, b in zip(f_list, f_list[1:]) if (b - a) > 1)
        if gaps > 0:
            tracks_with_gaps += 1
        # max consecutive streak for this track
        cur, best = 1, 1
        for a, b in zip(f_list, f_list[1:]):
            if b == a + 1:
                cur += 1
                best = max(best, cur)
            else:
                cur = 1
        max_streak_overall = max(max_streak_overall, best)

    # Consecutive persistence ratio at IoU>=0.30 (frame-to-frame raw metric)
    persisted_from_prev = 0
    prev_ds: list[dict[str, Any]] = []
    for ds in per_frame_dets:
        used: set[int] = set()
        for d in ds:
            best_pi, best_iv = -1, 0.0
            for pi, pd in enumerate(prev_ds):
                if pi in used or pd["cls"] != d["cls"]:
                    continue
                iv, _ = box_iou_ios(d["xyxy"], pd["xyxy"])
                if iv >= 0.30 and iv > best_iv:
                    best_iv = iv
                    best_pi = pi
            if best_pi >= 0:
                used.add(best_pi)
                persisted_from_prev += 1
        prev_ds = ds

    return {
        "total_detections": total_dets,
        "frames_with_detections": frames_with_det,
        "frame_detection_rate_pct": round(100.0 * frames_with_det / max(1, len(per_frame_dets)), 2),
        "by_class": {cname: int(cls_counts.get(cname, 0)) for cname in CLASS_NAMES.values()},
        "consecutive_frame_matches_iou030": persisted_from_prev,
        "consecutive_persistence_pct": round(100.0 * persisted_from_prev / max(1, total_dets), 2),
        "intra_frame_dup_iou050_pairs": iou_dup_pairs,
        "intra_frame_nested_ios070_pairs": nested_ios_pairs,
        "tracks_total": len(track_frames),
        "single_frame_tracks": single_frame_tracks,
        "multi_frame_tracks": multi_frame_tracks,
        "tracks_with_disappear_reappear_gaps": tracks_with_gaps,
        "max_consecutive_streak_frames": max_streak_overall,
        "confirmed_events_count": len(confirmed_events),
        "confirmed_events": confirmed_events,
        "temporal_params": {"min_consecutive_frames": min_consec, "min_track_age_frames": min_age, "window_seconds": window_s},
    }, confirmed_ids_per_frame


def make_writer(path: Path, fps: float, size: tuple[int, int]) -> cv2.VideoWriter:
    path.parent.mkdir(parents=True, exist_ok=True)
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    if not w.isOpened():
        raise RuntimeError(f"Cannot open VideoWriter: {path}")
    return w


def main() -> int:
    out_root = REPO_ROOT / "models" / "runs" / "rdd2022_roi_coverage_eval"
    out_root.mkdir(parents=True, exist_ok=True)

    full_pt = REPO_ROOT / "models" / "runs" / "rdd2022_full_3cls_640_30e" / "weights" / "best.pt"
    roi50_pt = REPO_ROOT / "models" / "runs" / "rdd2022_roi50_3cls_640_30e" / "weights" / "best.pt"
    full_sha = sha256_file(full_pt)
    roi50_sha = sha256_file(roi50_pt)
    assert full_sha == "e87a50fb853b8ebe8443fcd59480cfa22601db562539255ee4b1bd25277e602e"
    assert roi50_sha == "8f9792eb9872d9c20d1f36be830aa2c39b795a7f6e71b89ccde61b0f68e4c464"

    full_model = YOLO(str(full_pt))
    roi50_model = YOLO(str(roi50_pt))
    dummy = np.zeros((360, 640, 3), dtype=np.uint8)
    _ = full_model.predict(dummy, imgsz=IMGSZ, conf=CONF_THR, iou=NMS_IOU, device=DEVICE, verbose=False)
    _ = roi50_model.predict(dummy, imgsz=IMGSZ, conf=CONF_THR, iou=NMS_IOU, device=DEVICE, verbose=False)

    configs = [
        {"key": "full", "label": "FULL (full_pt)", "model": full_model, "keep_frac": 1.0},
        {"key": "roi50", "label": "ROI-50% (roi50_pt)", "model": roi50_model, "keep_frac": 0.50},
        {"key": "roi60_roiwt", "label": "ROI-60% (roi50_pt*)", "model": roi50_model, "keep_frac": 0.60},
        {"key": "roi60_fullwt", "label": "ROI-60% (full_pt*)", "model": full_model, "keep_frac": 0.60},
    ]

    summary: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "evaluation_type": "QUALITATIVE_ONLY_NO_GROUND_TRUTH_BOXES",
        "excluded_footage": {
            "bad_road_15min.mp4": "All 12/12 evenly spaced frames (incl. 1800-2099) visually verified as interior bus cabin / driver-over-shoulder footage",
            "bus_preview.mp4": "Interior driver/dashboard view",
            "bus_cabin_view.mp4": "Interior passenger cabin view",
        },
        "roi60_disclosure": "NO ROI-60%-trained checkpoint exists (no additional training authorized). roi60_roiwt applies ROI-50% 30e weights to bottom-60% crop; roi60_fullwt applies Full-Frame 30e weights to bottom-60% crop as control.",
        "protocol": {"conf_threshold": CONF_THR, "nms_iou": NMS_IOU, "imgsz": IMGSZ, "device": DEVICE},
        "checkpoints": {"full": {"path": str(full_pt), "sha256": full_sha}, "roi50": {"path": str(roi50_pt), "sha256": roi50_sha}},
        "videos": {},
    }

    csv_rows: list[dict[str, Any]] = []

    for vspec in EXTERIOR_VIDEOS:
        vname = vspec["name"]
        vpath = REPO_ROOT / vspec["path"]
        cap = cv2.VideoCapture(str(vpath))
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS))
        frames: list[np.ndarray] = []
        while True:
            ok, f = cap.read()
            if not ok:
                break
            frames.append(f)
        cap.release()
        nf = len(frames)
        print(f"[Video] {vname}: {w}x{h} @ {fps:.2f} FPS, {nf} exterior frames", flush=True)

        vid_dir = out_root / vname
        sframes_dir = vid_dir / "sample_frames"
        sframes_dir.mkdir(parents=True, exist_ok=True)

        vid_res: dict[str, Any] = {
            "source_path": vspec["path"],
            "resolution": f"{w}x{h}",
            "fps": round(fps, 2),
            "eligible_exterior_frames": nf,
            "duration_s": round(nf / max(fps, 1e-6), 2),
            "configs": {},
        }

        all_dets_by_cfg: dict[str, list[list[dict[str, Any]]]] = {}
        all_conf_ids_prod: dict[str, list[set[int]]] = {}

        for cfg in configs:
            ck = cfg["key"]
            kf = cfg["keep_frac"]
            roi_y = 0 if kf >= 0.999 else int(round(h * (1.0 - kf)))
            crop_ms = pre_ms = inf_ms = post_ms = 0.0
            t0 = time.perf_counter()
            frame_dets: list[list[dict[str, Any]]] = []
            for f_idx, frame in enumerate(frames):
                if roi_y > 0:
                    tc0 = time.perf_counter()
                    inp = np.ascontiguousarray(frame[roi_y:, :])
                    crop_ms += (time.perf_counter() - tc0) * 1000.0
                else:
                    inp = frame
                r = cfg["model"].predict(inp, imgsz=IMGSZ, conf=CONF_THR, iou=NMS_IOU, device=DEVICE, verbose=False)[0]
                pre_ms += float(r.speed["preprocess"])
                inf_ms += float(r.speed["inference"])
                post_ms += float(r.speed["postprocess"])
                ds: list[dict[str, Any]] = []
                if r.boxes is not None and len(r.boxes) > 0:
                    for xyxy, cf, cl in zip(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy(), r.boxes.cls.cpu().numpy()):
                        y1 = max(0.0, min(float(h), float(xyxy[1]) + roi_y))
                        y2 = max(0.0, min(float(h), float(xyxy[3]) + roi_y))
                        x1 = max(0.0, min(float(w), float(xyxy[0])))
                        x2 = max(0.0, min(float(w), float(xyxy[2])))
                        d = {"xyxy": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)], "conf": round(float(cf), 4), "cls": int(cl)}
                        ds.append(d)
                        csv_rows.append({"video": vname, "config": ck, "frame": f_idx, "ts_s": round(f_idx / max(fps, 1e-6), 3), "cls": SHORT_NAMES[int(cl)], "conf": d["conf"], "x1": d["xyxy"][0], "y1": d["xyxy"][1], "x2": d["xyxy"][2], "y2": d["xyxy"][3]})
                frame_dets.append(ds)
            wall_s = time.perf_counter() - t0

            # Production TemporalValidator (5 / 15 / 3.0s)
            prod_stats, prod_conf_ids = analyze_temporal_and_dups(frame_dets, fps, min_consec=5, min_age=15, window_s=3.0)
            # Diagnostic sensitivity TemporalValidator (3 / 5 / 3.0s — NOT changing prod!)
            diag_dets = [[dict(d) for d in fd] for fd in frame_dets]
            diag_stats, _ = analyze_temporal_and_dups(diag_dets, fps, min_consec=3, min_age=5, window_s=3.0)

            all_dets_by_cfg[ck] = frame_dets
            all_conf_ids_prod[ck] = prod_conf_ids

            vid_res["configs"][ck] = {
                "label": cfg["label"],
                "roi_y_start_px": roi_y,
                "speed_ms_per_frame": {
                    "crop": round(crop_ms / nf, 3),
                    "preprocess": round(pre_ms / nf, 3),
                    "inference": round(inf_ms / nf, 3),
                    "postprocess": round(post_ms / nf, 3),
                    "wall_total": round(1000.0 * wall_s / nf, 3),
                    "wall_fps": round(nf / max(wall_s, 1e-6), 2),
                },
                "temporal_prod_5_15": prod_stats,
                "temporal_diag_3_5": {
                    "confirmed_events_count": diag_stats["confirmed_events_count"],
                    "confirmed_events": diag_stats["confirmed_events"],
                },
            }
            print(
                f"  [{ck:12s}] dets={prod_stats['total_detections']:3d} {prod_stats['by_class']} "
                f"| dup={prod_stats['intra_frame_dup_iou050_pairs']} nested={prod_stats['intra_frame_nested_ios070_pairs']} "
                f"| tracks={prod_stats['tracks_total']} (1f={prod_stats['single_frame_tracks']}, gaps={prod_stats['tracks_with_disappear_reappear_gaps']}) "
                f"| prod_5_15={prod_stats['confirmed_events_count']} diag_3_5={diag_stats['confirmed_events_count']} "
                f"| {vid_res['configs'][ck]['speed_ms_per_frame']['wall_fps']:.1f} FPS",
                flush=True,
            )

        # Render 2x2 comparison video (Full, ROI-50%, ROI-60% roiwt, ROI-60% fullwt)
        pw = min(w, 640)
        ph = int(round(h * pw / w))
        vw = make_writer(vid_dir / f"{vname}_2x2_compare.mp4", fps, (pw * 2, ph * 2))
        key_frames = {0, nf // 4, nf // 2, (3 * nf) // 4}
        if vname == "rad_pothole_dashcam":
            key_frames.update({6, 19, 102})
        elif vname == "road_pothole_inspection":
            key_frames.update({85, 135})
        elif vname == "highway_corridor":
            key_frames.update({16, 48})

        for f_idx, frame in enumerate(frames):
            panels = []
            for cfg in configs:
                ck = cfg["key"]
                kf = cfg["keep_frac"]
                roi_y = None if kf >= 0.999 else int(round(h * (1.0 - kf)))
                p = draw_panel(frame, all_dets_by_cfg[ck][f_idx], f"{cfg['label']} | f={f_idx}", roi_y, all_conf_ids_prod[ck][f_idx])
                panels.append(cv2.resize(p, (pw, ph)))
            grid = np.vstack([np.hstack([panels[0], panels[1]]), np.hstack([panels[2], panels[3]])])
            vw.write(grid)
            if f_idx in key_frames:
                cv2.imwrite(str(sframes_dir / f"cmp2x2_f{f_idx:05d}.jpg"), grid, [cv2.IMWRITE_JPEG_QUALITY, 90])
        vw.release()
        vid_res["comparison_video"] = str(vid_dir / f"{vname}_2x2_compare.mp4")
        vid_res["sample_frames_dir"] = str(sframes_dir)
        summary["videos"][vname] = vid_res

    (out_root / "roi_coverage_temporal_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    with (out_root / "roi_coverage_temporal_detections.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["video", "config", "frame", "ts_s", "cls", "conf", "x1", "y1", "x2", "y2"])
        w.writeheader()
        w.writerows(csv_rows)

    print(f"[DONE] Saved -> {out_root / 'roi_coverage_temporal_summary.json'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
