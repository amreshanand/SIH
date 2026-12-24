#!/usr/bin/env python3
"""Real-video regression comparison: Legacy TemporalValidator vs Time-Aware + IoS.

Reuses the 3 verified exterior MP4 videos (1,295 frames) and BOTH verified 30e
RDD2022 checkpoints (Full-Frame, ROI-50%) under identical conf=0.25, nms_iou=0.50,
imgsz=640, device=mps.

Evaluation only — ZERO changes to production config, weights, or models/road_damage.pt.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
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
from edge.validation import ContainmentSuppressor, TemporalValidator

EDGE_MAP = {0: "longitudinal_crack", 1: "alligator_crack", 2: "pothole"}
CONF_THR = 0.25
NMS_IOU = 0.50
IMGSZ = 640
DEVICE = "mps"

VIDEOS = [
    ("rad_pothole_dashcam", "frontend/public/videos/rad_pothole_dashcam.mp4"),
    ("road_pothole_inspection", "frontend/public/videos/road_pothole_inspection.mp4"),
    ("highway_corridor", "frontend/public/videos/highway_corridor.mp4"),
]

VALIDATOR_PROFILES = [
    {"key": "legacy_5_15", "use_ios": False, "tv_kwargs": {"mode": "legacy_frames", "min_consecutive_frames": 5, "min_track_age_frames": 15, "window_seconds": 3.0}},
    {"key": "time_aware_5_040s_ios", "use_ios": True, "tv_kwargs": {"mode": "time_aware", "min_consecutive_frames": 5, "min_track_age_seconds": 0.40, "window_seconds": 3.0, "max_frame_gap_seconds": 0.35}},
    {"key": "time_aware_5_033s_ios", "use_ios": True, "tv_kwargs": {"mode": "time_aware", "min_consecutive_frames": 5, "min_track_age_seconds": 0.33, "window_seconds": 3.0, "max_frame_gap_seconds": 0.35}},
    {"key": "time_aware_3_033s_ios", "use_ios": True, "tv_kwargs": {"mode": "time_aware", "min_consecutive_frames": 3, "min_track_age_seconds": 0.33, "window_seconds": 3.0, "max_frame_gap_seconds": 0.35}},
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while buf := fh.read(1024 * 1024):
            h.update(buf)
    return h.hexdigest()


def run_profile(raw_frames: list[list[InferenceResult]], fps: float, profile: dict[str, Any]) -> dict[str, Any]:
    suppressor = ContainmentSuppressor(ios_threshold=0.70, iou_dup_threshold=0.65) if profile["use_ios"] else None
    tracker = ByteTrackEngine()
    tv = TemporalValidator(**profile["tv_kwargs"])

    dets_before = 0
    dets_after = 0
    nested_suppressed = 0
    dup_suppressed = 0
    invalid_dropped = 0
    confirmed = []
    single_frame_tracks = 0
    seen_counts: dict[int, int] = {}
    sup_time_ms = 0.0
    tv_time_ms = 0.0

    for fi, raw in enumerate(raw_frames):
        dets_before += len(raw)
        # Fresh shallow copies so track_id never bleeds across profiles
        frame_dets = [
            InferenceResult(class_name=d.class_name, confidence=d.confidence, bbox=d.bbox, source_model=d.source_model)
            for d in raw
        ]
        if suppressor is not None:
            t0 = time.perf_counter()
            frame_dets, st = suppressor.suppress_with_stats(frame_dets)
            sup_time_ms += (time.perf_counter() - t0) * 1000.0
            nested_suppressed += st.nested_ios_suppressed
            dup_suppressed += st.duplicate_iou_suppressed
            invalid_dropped += st.invalid_dropped

        dets_after += len(frame_dets)
        tracked = tracker.process(frame_dets)
        for td in tracked:
            if td.track_id is not None:
                seen_counts[td.track_id] = seen_counts.get(td.track_id, 0) + 1

        ts = 1000.0 + fi / max(fps, 1e-6)
        t1 = time.perf_counter()
        cands = tv.update_frame(tracked, {}, timestamp=ts)
        tv_time_ms += (time.perf_counter() - t1) * 1000.0
        for c in cands:
            confirmed.append({
                "track_id": c.track_id,
                "class_name": c.class_name,
                "frame": fi,
                "age_frames": c.track_age_frames,
                "age_s": round(c.track_age_seconds, 3),
                "consecutive": c.consecutive_frames,
                "avg_conf": round(c.average_confidence, 4),
                "gaps": c.disappearance_gaps,
            })

    single_frame_tracks = sum(1 for v in seen_counts.values() if v == 1)
    nf = max(1, len(raw_frames))
    return {
        "dets_before": dets_before,
        "dets_after": dets_after,
        "nested_ios_suppressed": nested_suppressed,
        "dup_iou_suppressed": dup_suppressed,
        "invalid_dropped": invalid_dropped,
        "tracks_total": len(seen_counts),
        "single_frame_tracks_rejected": single_frame_tracks,
        "confirmed_count": len(confirmed),
        "confirmed_events": confirmed,
        "avg_suppressor_us_per_frame": round(sup_time_ms * 1000.0 / nf, 2),
        "avg_temporal_us_per_frame": round(tv_time_ms * 1000.0 / nf, 2),
    }


def main() -> int:
    out_dir = REPO_ROOT / "models" / "runs" / "rdd2022_temporal_regression"
    out_dir.mkdir(parents=True, exist_ok=True)
    full_pt = REPO_ROOT / "models" / "runs" / "rdd2022_full_3cls_640_30e" / "weights" / "best.pt"
    roi50_pt = REPO_ROOT / "models" / "runs" / "rdd2022_roi50_3cls_640_30e" / "weights" / "best.pt"
    models = [
        ("full", YOLO(str(full_pt)), 1.0, sha256_file(full_pt)),
        ("roi50", YOLO(str(roi50_pt)), 0.50, sha256_file(roi50_pt)),
    ]

    report: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "evaluation_type": "QUALITATIVE_ONLY_NO_GROUND_TRUTH_BOXES",
        "protocol": {"conf": CONF_THR, "nms_iou": NMS_IOU, "imgsz": IMGSZ, "device": DEVICE},
        "checkpoints": {m[0]: m[3] for m in models},
        "results": {},
    }

    for vname, vrel in VIDEOS:
        cap = cv2.VideoCapture(str(REPO_ROOT / vrel))
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS))
        frames = []
        while True:
            ok, f = cap.read()
            if not ok:
                break
            frames.append(f)
        cap.release()
        print(f"[Video] {vname} ({w}x{h} @ {fps:.2f} FPS, {len(frames)} frames)", flush=True)
        report["results"][vname] = {"fps": round(fps, 2), "frames": len(frames), "models": {}}

        for mname, model, keep_frac, _ in models:
            roi_y = 0 if keep_frac >= 0.999 else int(round(h * (1.0 - keep_frac)))
            raw_frames: list[list[InferenceResult]] = []
            for f in frames:
                inp = np.ascontiguousarray(f[roi_y:, :]) if roi_y > 0 else f
                r = model.predict(inp, imgsz=IMGSZ, conf=CONF_THR, iou=NMS_IOU, device=DEVICE, verbose=False)[0]
                ds: list[InferenceResult] = []
                if r.boxes is not None and len(r.boxes) > 0:
                    for xyxy, cf, cl in zip(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy(), r.boxes.cls.cpu().numpy()):
                        x1 = max(0, min(w, int(round(float(xyxy[0])))))
                        y1 = max(0, min(h, int(round(float(xyxy[1]) + roi_y))))
                        x2 = max(0, min(w, int(round(float(xyxy[2])))))
                        y2 = max(0, min(h, int(round(float(xyxy[3]) + roi_y))))
                        ds.append(InferenceResult(class_name=EDGE_MAP[int(cl)], confidence=float(cf), bbox=(x1, y1, x2, y2), source_model="road_damage"))
                raw_frames.append(ds)

            prof_out = {}
            for p in VALIDATOR_PROFILES:
                res = run_profile(raw_frames, fps, p)
                prof_out[p["key"]] = res
                print(
                    f"  [{mname:5s} | {p['key']:21s}] before={res['dets_before']:3d} after={res['dets_after']:3d} "
                    f"ios_sup={res['nested_ios_suppressed']} 1f_rej={res['single_frame_tracks_rejected']:2d} "
                    f"conf={res['confirmed_count']} sup={res['avg_suppressor_us_per_frame']:.1f}us tv={res['avg_temporal_us_per_frame']:.1f}us",
                    flush=True,
                )
            report["results"][vname]["models"][mname] = prof_out

    out_path = out_dir / "temporal_regression_summary.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"[DONE] -> {out_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
