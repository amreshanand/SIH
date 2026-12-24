#!/usr/bin/env python3
"""Phase 3 Controlled 4-Way A/B Comparison + RDD2022 Held-Out Score Distribution Audit.

Compares 4 Edge validation/fusion combinations on the 3 verified exterior MP4s (1,295 frames):
  1. legacy_tv__legacy_fusion
  2. time_aware_tv__legacy_fusion
  3. legacy_tv__time_aware_fusion
  4. time_aware_tv__time_aware_fusion

Also audits raw detector confidence distributions (TP vs FP at IoU=0.50) on the
1,157-image RDD2022 held-out test split (1,009 full-frame 720x720 GT boxes) —
explicitly SEPARATING detector score calibration from event-level fusion calibration.

Zero threshold changes, zero weight promotion, zero training.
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
from ultralytics.utils.metrics import box_iou

from edge.inference.result import InferenceResult
from edge.tracking.bytetrack_engine import ByteTrackEngine
from edge.validation import ConfidenceFusionEngine, FusionFactors, TemporalValidator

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

MATRIX = [
    ("1_legacy_tv__legacy_fusion", "legacy_frames", "legacy_frames"),
    ("2_time_tv__legacy_fusion", "time_aware", "legacy_frames"),
    ("3_legacy_tv__time_fusion", "legacy_frames", "time_aware"),
    ("4_time_tv__time_fusion", "time_aware", "time_aware"),
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while buf := fh.read(1024 * 1024):
            h.update(buf)
    return h.hexdigest()


def run_combo(raw_frames: list[list[InferenceResult]], fps: float, tv_mode: str, fu_mode: str) -> dict[str, Any]:
    tracker = ByteTrackEngine()
    tv = TemporalValidator(
        min_consecutive_frames=5,
        min_track_age_frames=15,
        window_seconds=3.0,
        mode=tv_mode,
        min_track_age_seconds=0.40,
        max_frame_gap_seconds=0.35,
    )
    fusion = ConfidenceFusionEngine(mode=fu_mode)
    events = []
    accepted = 0
    rejected = 0
    t_ms = 0.0
    for fi, raw in enumerate(raw_frames):
        dets = [
            InferenceResult(class_name=d.class_name, confidence=d.confidence, bbox=d.bbox, source_model=d.source_model)
            for d in raw
        ]
        t0 = time.perf_counter()
        tracked = tracker.process(dets)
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
                track_age_seconds=c.track_age_seconds,
                consecutive_duration_seconds=c.consecutive_duration_seconds,
            )
            bd = fusion.calculate_breakdown(factors)
            action, score = fusion.evaluate(factors)
            if action == "REJECT":
                rejected += 1
            else:
                accepted += 1
            events.append({
                "track_id": c.track_id,
                "class_name": c.class_name,
                "frame": fi,
                "age_frames": c.track_age_frames,
                "age_s": round(c.track_age_seconds, 3),
                "consec_s": round(c.consecutive_duration_seconds, 3),
                "avg_conf": round(c.average_confidence, 4),
                "fused_score": score,
                "action": action,
                "components_points": bd["components_points"],
            })
        t_ms += (time.perf_counter() - t0) * 1000.0
    return {
        "candidates_total": sum(len(x) for x in raw_frames),
        "tv_confirmed": len(events),
        "fusion_accepted": accepted,
        "fusion_rejected": rejected,
        "avg_overhead_us_per_frame": round(t_ms * 1000.0 / max(1, len(raw_frames)), 2),
        "events": events,
    }


def audit_rdd2022_detector_conf(model: YOLO, keep_frac: float, full_root: Path) -> dict[str, Any]:
    """Audit TP vs FP raw YOLO confidence percentiles on labeled 720x720 held-out test set."""
    img_paths = sorted((full_root / "images" / "test").glob("*.jpg"))
    lbl_dir = full_root / "labels" / "test"
    tp_confs, fp_confs = [], []
    roi_y = 0 if keep_frac >= 0.999 else int(round(720 * (1.0 - keep_frac)))

    for i in range(0, len(img_paths), 16):
        batch_p = img_paths[i : i + 16]
        inps = []
        for p in batch_p:
            if roi_y > 0:
                img = cv2.imread(str(p))
                inps.append(np.ascontiguousarray(img[roi_y:, :]))
            else:
                inps.append(str(p))
        results = model.predict(inps, imgsz=IMGSZ, conf=CONF_THR, iou=NMS_IOU, device=DEVICE, verbose=False)
        for p, r in zip(batch_p, results):
            gt_b, gt_c = [], []
            for line in (lbl_dir / f"{p.stem}.txt").read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if not parts:
                    continue
                cid = int(parts[0])
                xc, yc, bw, bh = map(float, parts[1:5])
                gt_b.append([(xc - bw / 2) * 720, (yc - bh / 2) * 720, (xc + bw / 2) * 720, (yc + bh / 2) * 720])
                gt_c.append(cid)
            if r.boxes is None or len(r.boxes) == 0:
                continue
            xyxy = r.boxes.xyxy.cpu().numpy().astype(np.float32)
            xyxy[:, 1] += roi_y
            xyxy[:, 3] += roi_y
            confs = r.boxes.conf.cpu().numpy()
            clss = r.boxes.cls.cpu().numpy().astype(np.int64)
            if not gt_b:
                fp_confs.extend([float(c) for c in confs])
                continue
            iou = box_iou(torch.from_numpy(np.array(gt_b, dtype=np.float32)), torch.from_numpy(xyxy)).numpy()
            gt_c_arr = np.array(gt_c, dtype=np.int64)
            matched_gt: set[int] = set()
            for pi in np.argsort(-confs):
                best_gi, best_iv = -1, 0.0
                for gi in range(len(gt_c_arr)):
                    if gi in matched_gt or gt_c_arr[gi] != clss[pi]:
                        continue
                    if iou[gi, pi] >= 0.50 and iou[gi, pi] > best_iv:
                        best_iv = float(iou[gi, pi])
                        best_gi = gi
                if best_gi >= 0:
                    matched_gt.add(best_gi)
                    tp_confs.append(float(confs[pi]))
                else:
                    fp_confs.append(float(confs[pi]))

    def _pcts(arr: list[float]) -> dict[str, Any]:
        if not arr:
            return {"count": 0}
        a = np.array(arr)
        return {
            "count": int(len(a)),
            "p25": round(float(np.percentile(a, 25)), 4),
            "median": round(float(np.median(a)), 4),
            "p75": round(float(np.percentile(a, 75)), 4),
            "p90": round(float(np.percentile(a, 90)), 4),
            "frac_ge_060": round(float(np.mean(a >= 0.60)), 4),
            "frac_ge_070": round(float(np.mean(a >= 0.70)), 4),
        }

    return {
        "note": "SINGLE-FRAME DETECTOR CONFIDENCE ONLY (NOT event-level fusion ground truth — RDD2022 has no video tracks/events).",
        "tp_conf_at_iou050": _pcts(tp_confs),
        "fp_conf_at_iou050": _pcts(fp_confs),
    }


def main() -> int:
    out_dir = REPO_ROOT / "models" / "runs" / "rdd2022_phase3_fusion"
    out_dir.mkdir(parents=True, exist_ok=True)
    full_pt = REPO_ROOT / "models" / "runs" / "rdd2022_full_3cls_640_30e" / "weights" / "best.pt"
    roi50_pt = REPO_ROOT / "models" / "runs" / "rdd2022_roi50_3cls_640_30e" / "weights" / "best.pt"
    models = [
        ("full", YOLO(str(full_pt)), 1.0, sha256_file(full_pt)),
        ("roi50", YOLO(str(roi50_pt)), 0.50, sha256_file(roi50_pt)),
    ]

    summary: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "checkpoints": {m[0]: m[3] for m in models},
        "video_evaluation_type": "QUALITATIVE_ONLY_NO_GROUND_TRUTH_BOXES",
        "videos": {},
        "rdd2022_held_out_detector_conf": {},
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
            for cname, tv_m, fu_m in MATRIX:
                res = run_combo(raw_frames, fps, tv_m, fu_m)
                m_out[cname] = res
                print(
                    f"  [{mname:5s} | {cname:26s}] tv={res['tv_confirmed']} acc={res['fusion_accepted']} rej={res['fusion_rejected']} "
                    f"scores={[e['fused_score'] for e in res['events']]} oh={res['avg_overhead_us_per_frame']:.1f}us",
                    flush=True,
                )
            summary["videos"][vname]["models"][mname] = m_out

    full_root = REPO_ROOT / "data" / "rdd2022_exp_full_3cls"
    for mname, model, keep_frac, _ in models:
        print(f"[RDD2022 Test Conf Audit] {mname}...", flush=True)
        dist = audit_rdd2022_detector_conf(model, keep_frac, full_root)
        summary["rdd2022_held_out_detector_conf"][mname] = dist
        print("  ", json.dumps(dist), flush=True)

    out_path = out_dir / "phase3_fusion_summary.json"
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[DONE] -> {out_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
