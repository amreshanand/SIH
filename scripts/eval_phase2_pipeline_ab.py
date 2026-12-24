#!/usr/bin/env python3
"""4-Way A/B Real-Video Evaluation of Integrated Edge Experimental Features.

Compares on the exact 3 verified exterior MP4s (1,295 frames) & both verified 30e checkpoints:
  A. legacy_baseline   : legacy_frames (5/15/3.0s), IoS OFF
  B. time_aware_only   : time_aware (5, 0.40s/3.0s), IoS OFF
  C. ios_only          : legacy_frames (5/15/3.0s), IoS ON (0.70/0.65)
  D. both_experimental : time_aware (5, 0.40s/3.0s), IoS ON (0.70/0.65)

Also measures downstream ConfidenceFusionEngine (reject_threshold=60.0) pass count
to document honestly how frame-based track_age_frames/30.0 interacts with time_aware mode.

Zero promotion, zero training, zero production edits.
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
from edge.validation import (
    ConfidenceFusionEngine,
    ContainmentSuppressor,
    FusionFactors,
    TemporalValidator,
)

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

AB_CONFIGS = [
    {"key": "A_legacy_baseline", "mode": "legacy_frames", "use_ios": False},
    {"key": "B_time_aware_only", "mode": "time_aware", "use_ios": False},
    {"key": "C_ios_only", "mode": "legacy_frames", "use_ios": True},
    {"key": "D_both_experimental", "mode": "time_aware", "use_ios": True},
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while buf := fh.read(1024 * 1024):
            h.update(buf)
    return h.hexdigest()


def run_ab(raw_frames: list[list[InferenceResult]], fps: float, cfg: dict[str, Any]) -> dict[str, Any]:
    suppressor = ContainmentSuppressor(ios_threshold=0.70, iou_dup_threshold=0.65) if cfg["use_ios"] else None
    tracker = ByteTrackEngine()
    tv = TemporalValidator(
        min_consecutive_frames=5,
        min_track_age_frames=15,
        window_seconds=3.0,
        mode=cfg["mode"],
        min_track_age_seconds=0.40,
        max_frame_gap_seconds=0.35,
    )
    fusion = ConfidenceFusionEngine()

    before = 0
    after = 0
    ios_sup = 0
    dup_sup = 0
    tracks_seen: dict[int, int] = {}
    tv_confirmed = []
    fusion_passed = []
    t_overhead_ms = 0.0

    for fi, raw in enumerate(raw_frames):
        before += len(raw)
        dets = [
            InferenceResult(class_name=d.class_name, confidence=d.confidence, bbox=d.bbox, source_model=d.source_model)
            for d in raw
        ]
        t0 = time.perf_counter()
        if suppressor is not None and dets:
            dets, st = suppressor.suppress_with_stats(dets)
            ios_sup += st.nested_ios_suppressed
            dup_sup += st.duplicate_iou_suppressed
        after += len(dets)
        tracked = tracker.process(dets)
        for td in tracked:
            if td.track_id is not None:
                tracks_seen[td.track_id] = tracks_seen.get(td.track_id, 0) + 1
        ts = 1000.0 + fi / max(fps, 1e-6)
        cands = tv.update_frame(tracked, {}, timestamp=ts)
        for c in cands:
            factors = FusionFactors(
                yolo_confidence=c.average_confidence,
                track_age_frames=c.track_age_frames,
                consecutive_frames=c.consecutive_frames,
                road_mask_overlap=1.0,
                gps_speed_kmh=25.0,
                gps_accuracy_m=4.0,
                historical_observations=1,
            )
            action, score = fusion.evaluate(factors)
            rec = {
                "track_id": c.track_id,
                "class_name": c.class_name,
                "frame": fi,
                "age_frames": c.track_age_frames,
                "age_s": round(c.track_age_seconds, 3),
                "consecutive": c.consecutive_frames,
                "avg_conf": round(c.average_confidence, 4),
                "fused_score": score,
                "fusion_action": action,
            }
            tv_confirmed.append(rec)
            if action != "REJECT":
                fusion_passed.append(rec)
        t_overhead_ms += (time.perf_counter() - t0) * 1000.0

    nf = max(1, len(raw_frames))
    return {
        "dets_before": before,
        "dets_after": after,
        "ios_suppressed": ios_sup,
        "iou_dup_suppressed": dup_sup,
        "tracks_total": len(tracks_seen),
        "single_frame_tracks_rejected": sum(1 for v in tracks_seen.values() if v == 1),
        "tv_confirmed_count": len(tv_confirmed),
        "fusion_passed_count": len(fusion_passed),
        "tv_confirmed_events": tv_confirmed,
        "avg_pipeline_post_inf_us_per_frame": round(t_overhead_ms * 1000.0 / nf, 2),
    }


def main() -> int:
    out_dir = REPO_ROOT / "models" / "runs" / "rdd2022_phase2_ab"
    out_dir.mkdir(parents=True, exist_ok=True)
    full_pt = REPO_ROOT / "models" / "runs" / "rdd2022_full_3cls_640_30e" / "weights" / "best.pt"
    roi50_pt = REPO_ROOT / "models" / "runs" / "rdd2022_roi50_3cls_640_30e" / "weights" / "best.pt"
    models = [
        ("full", YOLO(str(full_pt)), 1.0, sha256_file(full_pt)),
        ("roi50", YOLO(str(roi50_pt)), 0.50, sha256_file(roi50_pt)),
    ]

    summary: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "evaluation_type": "QUALITATIVE_ONLY_NO_GROUND_TRUTH_BOXES",
        "checkpoints": {m[0]: m[3] for m in models},
        "videos": {},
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
        summary["videos"][vname] = {"fps": round(fps, 2), "frames": len(frames), "models": {}}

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

            m_out = {}
            for cfg in AB_CONFIGS:
                res = run_ab(raw_frames, fps, cfg)
                m_out[cfg["key"]] = res
                print(
                    f"  [{mname:5s} | {cfg['key']:20s}] {res['dets_before']:3d}->{res['dets_after']:3d} "
                    f"ios={res['ios_suppressed']} trk={res['tracks_total']:2d} 1f={res['single_frame_tracks_rejected']:2d} "
                    f"tv_conf={res['tv_confirmed_count']} fusion_ok={res['fusion_passed_count']} "
                    f"oh={res['avg_pipeline_post_inf_us_per_frame']:.1f}us",
                    flush=True,
                )
            summary["videos"][vname]["models"][mname] = m_out

    out_path = out_dir / "phase2_ab_summary.json"
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[DONE] -> {out_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
