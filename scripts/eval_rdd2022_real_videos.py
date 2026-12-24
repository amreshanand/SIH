#!/usr/bin/env python3
"""Real-world dashcam MP4 validation for BOTH completed RDD2022 30-epoch checkpoints.

Evaluates:
  - Full-Frame: models/runs/rdd2022_full_3cls_640_30e/weights/best.pt
  - ROI-50%:    models/runs/rdd2022_roi50_3cls_640_30e/weights/best.pt

Strictly evaluation-only:
  - Does NOT modify original videos.
  - Does NOT promote weights or touch models/road_damage.pt.
  - Labels outputs strictly as QUALITATIVE (no ground-truth boxes on these MP4s;
    zero invented precision/recall/mAP).
  - Writes all artifacts under models/runs/rdd2022_video_eval/ (gitignored).
"""

from __future__ import annotations

import csv
import hashlib
import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch

if getattr(torch, "_us_load_patched", None) is None:
    _orig_torch_load = torch.load
    torch.load = lambda *args, **kwargs: _orig_torch_load(
        *args, **{k: v for k, v in kwargs.items() if k != "weights_only"}, weights_only=False
    )
    torch._us_load_patched = True

from ultralytics import YOLO

CLASS_NAMES = {
    0: "D00_Longitudinal_Crack",
    1: "D20_Alligator_Crack",
    2: "D40_Pothole_Rutting",
}
SHORT_NAMES = {0: "D00", 1: "D20", 2: "D40"}
COLORS_BGR = {
    0: (0, 200, 255),   # D00 yellow-orange
    1: (255, 100, 0),   # D20 blue-cyan
    2: (0, 0, 255),     # D40 red
}
CONF_THR = 0.25
NMS_IOU = 0.50
IMGSZ = 640
DEVICE = "mps"

VIDEO_SPECS = [
    {"name": "rad_pothole_dashcam", "path": "frontend/public/videos/rad_pothole_dashcam.mp4", "start": 0, "count": 205, "stride": 1},
    {"name": "road_pothole_inspection", "path": "frontend/public/videos/road_pothole_inspection.mp4", "start": 0, "count": 340, "stride": 1},
    {"name": "highway_corridor", "path": "frontend/public/videos/highway_corridor.mp4", "start": 0, "count": 750, "stride": 1},
    {"name": "bad_road_15min_sample", "path": "frontend/public/videos/bad_road_15min.mp4", "start": 1800, "count": 300, "stride": 1},
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while buf := fh.read(1024 * 1024):
            h.update(buf)
    return h.hexdigest()


def iou_xyxy(a: np.ndarray, b: np.ndarray) -> float:
    x1 = max(float(a[0]), float(b[0]))
    y1 = max(float(a[1]), float(b[1]))
    x2 = min(float(a[2]), float(b[2]))
    y2 = min(float(a[3]), float(b[3]))
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, float(a[2] - a[0])) * max(0.0, float(a[3] - a[1]))
    area_b = max(0.0, float(b[2] - b[0])) * max(0.0, float(b[3] - b[1]))
    denom = area_a + area_b - inter
    return inter / denom if denom > 0 else 0.0


def draw_detections(frame: np.ndarray, dets: list[dict[str, Any]], label_banner: str, roi_y: int | None = None) -> np.ndarray:
    out = frame.copy()
    h, w = out.shape[:2]
    if roi_y is not None:
        cv2.line(out, (0, roi_y), (w, roi_y), (255, 255, 0), max(1, h // 540))
        cv2.putText(out, f"ROI bottom 50% (y>={roi_y})", (12, max(24, roi_y - 8)), cv2.FONT_HERSHEY_SIMPLEX, max(0.45, h / 1440), (255, 255, 0), max(1, h // 540), cv2.LINE_AA)
    thick = max(1, h // 360)
    fscale = max(0.45, h / 1200)
    for d in dets:
        x1, y1, x2, y2 = [int(round(v)) for v in d["xyxy"]]
        cid = int(d["cls"])
        col = COLORS_BGR.get(cid, (0, 255, 0))
        cv2.rectangle(out, (x1, y1), (x2, y2), col, thick)
        txt = f"{SHORT_NAMES[cid]} {d['conf']:.2f}"
        (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, fscale, max(1, thick - 1))
        ty = max(th + 4, y1 - 4)
        cv2.rectangle(out, (x1, ty - th - 4), (x1 + tw + 4, ty + 2), col, -1)
        cv2.putText(out, txt, (x1 + 2, ty - 1), cv2.FONT_HERSHEY_SIMPLEX, fscale, (0, 0, 0), max(1, thick - 1), cv2.LINE_AA)
    # Banner
    bar_h = max(28, h // 22)
    cv2.rectangle(out, (0, 0), (w, bar_h), (20, 20, 20), -1)
    cv2.putText(out, f"{label_banner} | dets={len(dets)}", (10, int(bar_h * 0.72)), cv2.FONT_HERSHEY_SIMPLEX, max(0.5, h / 1200), (255, 255, 255), max(1, thick - 1), cv2.LINE_AA)
    return out


def compute_temporal_and_dup_stats(frame_dets: list[list[dict[str, Any]]]) -> dict[str, Any]:
    """Measure consecutive-frame persistence (IoU>=0.30) and intra-frame overlapping pairs (IoU>=0.50)."""
    total_dets = sum(len(ds) for ds in frame_dets)
    frames_with_det = sum(1 for ds in frame_dets if ds)
    persisted_from_prev = 0
    persisted_3plus = 0
    intra_dup_pairs = 0
    conf_vals: list[float] = []
    conf_bins = {"0.25_0.40": 0, "0.40_0.60": 0, "0.60_plus": 0}
    cls_counts: Counter = Counter()

    prev_tracks: list[dict[str, Any]] = []
    for ds in frame_dets:
        # Intra-frame overlap check (same class IoU >= 0.50)
        for i in range(len(ds)):
            for j in range(i + 1, len(ds)):
                if ds[i]["cls"] == ds[j]["cls"] and iou_xyxy(np.array(ds[i]["xyxy"]), np.array(ds[j]["xyxy"])) >= 0.50:
                    intra_dup_pairs += 1

        cur_tracks: list[dict[str, Any]] = []
        used_prev: set[int] = set()
        for d in ds:
            c = float(d["conf"])
            conf_vals.append(c)
            if c < 0.40:
                conf_bins["0.25_0.40"] += 1
            elif c < 0.60:
                conf_bins["0.40_0.60"] += 1
            else:
                conf_bins["0.60_plus"] += 1
            cls_counts[CLASS_NAMES[int(d["cls"])]] += 1

            best_pi = -1
            best_iou = 0.0
            for pi, pt in enumerate(prev_tracks):
                if pi in used_prev or pt["cls"] != d["cls"]:
                    continue
                iv = iou_xyxy(np.array(d["xyxy"]), np.array(pt["xyxy"]))
                if iv >= 0.30 and iv > best_iou:
                    best_iou = iv
                    best_pi = pi
            if best_pi >= 0:
                used_prev.add(best_pi)
                age = prev_tracks[best_pi]["age"] + 1
                persisted_from_prev += 1
                if age >= 3:
                    persisted_3plus += 1
                cur_tracks.append({"cls": d["cls"], "xyxy": d["xyxy"], "age": age})
            else:
                cur_tracks.append({"cls": d["cls"], "xyxy": d["xyxy"], "age": 1})
        prev_tracks = cur_tracks

    return {
        "total_detections": total_dets,
        "frames_with_detections": frames_with_det,
        "frame_detection_rate_pct": round(100.0 * frames_with_det / max(1, len(frame_dets)), 2),
        "by_class": {cname: int(cls_counts.get(cname, 0)) for cname in CLASS_NAMES.values()},
        "avg_conf": round(float(np.mean(conf_vals)), 4) if conf_vals else 0.0,
        "max_conf": round(float(np.max(conf_vals)), 4) if conf_vals else 0.0,
        "conf_bins": conf_bins,
        "consecutive_frame_matches_iou030": persisted_from_prev,
        "consecutive_persistence_pct": round(100.0 * persisted_from_prev / max(1, total_dets), 2),
        "detections_in_streak_3plus_frames": persisted_3plus,
        "streak_3plus_pct": round(100.0 * persisted_3plus / max(1, total_dets), 2),
        "intra_frame_same_cls_overlap_iou050_pairs": intra_dup_pairs,
    }


def make_writer(path: Path, fps: float, size: tuple[int, int]) -> cv2.VideoWriter:
    path.parent.mkdir(parents=True, exist_ok=True)
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    w = cv2.VideoWriter(str(path), fourcc, fps, size)
    if not w.isOpened():
        raise RuntimeError(f"Failed to open VideoWriter: {path}")
    return w


def main() -> int:
    repo = Path(__file__).resolve().parents[1]
    out_root = repo / "models" / "runs" / "rdd2022_video_eval"
    out_root.mkdir(parents=True, exist_ok=True)

    full_pt = repo / "models" / "runs" / "rdd2022_full_3cls_640_30e" / "weights" / "best.pt"
    roi_pt = repo / "models" / "runs" / "rdd2022_roi50_3cls_640_30e" / "weights" / "best.pt"
    full_sha = sha256_file(full_pt)
    roi_sha = sha256_file(roi_pt)
    print(f"[Init] Full SHA-256: {full_sha}", flush=True)
    print(f"[Init] ROI  SHA-256: {roi_sha}", flush=True)

    full_model = YOLO(str(full_pt))
    roi_model = YOLO(str(roi_pt))

    # Warmup both models once
    dummy = np.zeros((360, 640, 3), dtype=np.uint8)
    _ = full_model.predict(dummy, imgsz=IMGSZ, conf=CONF_THR, iou=NMS_IOU, device=DEVICE, verbose=False)
    _ = roi_model.predict(dummy, imgsz=IMGSZ, conf=CONF_THR, iou=NMS_IOU, device=DEVICE, verbose=False)

    csv_rows: list[dict[str, Any]] = []
    summary: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "evaluation_type": "QUALITATIVE_ONLY_NO_GROUND_TRUTH_BOXES",
        "protocol": {"conf_threshold": CONF_THR, "nms_iou": NMS_IOU, "imgsz": IMGSZ, "device": DEVICE},
        "checkpoints": {
            "full_frame": {"path": str(full_pt), "sha256": full_sha},
            "roi50": {"path": str(roi_pt), "sha256": roi_sha},
        },
        "videos": {},
    }

    for spec in VIDEO_SPECS:
        vname = spec["name"]
        vpath = repo / spec["path"]
        cap = cv2.VideoCapture(str(vpath))
        if not cap.isOpened():
            raise RuntimeError(f"Could not open video: {vpath}")
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS))
        total_nf = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        roi_y = h // 2

        vid_out_dir = out_root / vname
        frames_dir = vid_out_dir / "sample_frames"
        frames_dir.mkdir(parents=True, exist_ok=True)

        w_full = make_writer(vid_out_dir / f"{vname}_full.mp4", fps, (w, h))
        w_roi = make_writer(vid_out_dir / f"{vname}_roi50.mp4", fps, (w, h))
        # Side-by-side capped to 1280 width per panel for compact viewing
        sbs_w = min(w, 960)
        sbs_h = int(round(h * sbs_w / w))
        w_sbs = make_writer(vid_out_dir / f"{vname}_side_by_side.mp4", fps, (sbs_w * 2, sbs_h))

        cap.set(cv2.CAP_PROP_POS_FRAMES, spec["start"])
        sampled = 0
        full_frame_dets: list[list[dict[str, Any]]] = []
        roi_frame_dets: list[list[dict[str, Any]]] = []
        full_speed = {"pre": 0.0, "inf": 0.0, "post": 0.0}
        roi_speed = {"pre": 0.0, "inf": 0.0, "post": 0.0, "crop": 0.0}
        det_score_per_frame: list[tuple[int, int, int, np.ndarray]] = []  # (idx, f_dets, r_dets, frame_sbs)

        t_f_wall = 0.0
        t_r_wall = 0.0
        print(f"[Video] {vname} ({w}x{h} @ {fps:.2f} FPS, total={total_nf}) start={spec['start']} count={spec['count']}", flush=True)

        for i in range(spec["count"]):
            ok, frame = cap.read()
            if not ok:
                break
            frame_idx = spec["start"] + i
            ts_s = round(frame_idx / max(fps, 1e-6), 3)

            # Full-frame inference
            tf0 = time.perf_counter()
            rf = full_model.predict(frame, imgsz=IMGSZ, conf=CONF_THR, iou=NMS_IOU, device=DEVICE, verbose=False)[0]
            t_f_wall += time.perf_counter() - tf0
            full_speed["pre"] += float(rf.speed["preprocess"])
            full_speed["inf"] += float(rf.speed["inference"])
            full_speed["post"] += float(rf.speed["postprocess"])
            fdets: list[dict[str, Any]] = []
            if rf.boxes is not None and len(rf.boxes) > 0:
                for xyxy, cf, cl in zip(rf.boxes.xyxy.cpu().numpy(), rf.boxes.conf.cpu().numpy(), rf.boxes.cls.cpu().numpy()):
                    d = {"xyxy": [round(float(v), 1) for v in xyxy], "conf": round(float(cf), 4), "cls": int(cl)}
                    fdets.append(d)
                    csv_rows.append({"video": vname, "model": "full", "frame": frame_idx, "ts_s": ts_s, "cls": SHORT_NAMES[int(cl)], "conf": d["conf"], "x1": d["xyxy"][0], "y1": d["xyxy"][1], "x2": d["xyxy"][2], "y2": d["xyxy"][3]})

            # ROI-50% inference (crop bottom half, map y += roi_y)
            tr0 = time.perf_counter()
            tc0 = time.perf_counter()
            crop = np.ascontiguousarray(frame[roi_y:, :])
            roi_speed["crop"] += (time.perf_counter() - tc0) * 1000.0
            rr = roi_model.predict(crop, imgsz=IMGSZ, conf=CONF_THR, iou=NMS_IOU, device=DEVICE, verbose=False)[0]
            t_r_wall += time.perf_counter() - tr0
            roi_speed["pre"] += float(rr.speed["preprocess"])
            roi_speed["inf"] += float(rr.speed["inference"])
            roi_speed["post"] += float(rr.speed["postprocess"])
            rdets: list[dict[str, Any]] = []
            if rr.boxes is not None and len(rr.boxes) > 0:
                for xyxy, cf, cl in zip(rr.boxes.xyxy.cpu().numpy(), rr.boxes.conf.cpu().numpy(), rr.boxes.cls.cpu().numpy()):
                    mapped = [float(xyxy[0]), float(xyxy[1]) + roi_y, float(xyxy[2]), float(xyxy[3]) + roi_y]
                    mapped[0] = max(0.0, min(float(w), mapped[0]))
                    mapped[2] = max(0.0, min(float(w), mapped[2]))
                    mapped[1] = max(0.0, min(float(h), mapped[1]))
                    mapped[3] = max(0.0, min(float(h), mapped[3]))
                    d = {"xyxy": [round(v, 1) for v in mapped], "conf": round(float(cf), 4), "cls": int(cl)}
                    rdets.append(d)
                    csv_rows.append({"video": vname, "model": "roi50", "frame": frame_idx, "ts_s": ts_s, "cls": SHORT_NAMES[int(cl)], "conf": d["conf"], "x1": d["xyxy"][0], "y1": d["xyxy"][1], "x2": d["xyxy"][2], "y2": d["xyxy"][3]})

            full_frame_dets.append(fdets)
            roi_frame_dets.append(rdets)

            ann_f = draw_detections(frame, fdets, f"FULL 30e | f={frame_idx} t={ts_s:.2f}s", roi_y=None)
            ann_r = draw_detections(frame, rdets, f"ROI-50% 30e | f={frame_idx} t={ts_s:.2f}s", roi_y=roi_y)
            w_full.write(ann_f)
            w_roi.write(ann_r)
            sbs = np.hstack([cv2.resize(ann_f, (sbs_w, sbs_h)), cv2.resize(ann_r, (sbs_w, sbs_h))])
            w_sbs.write(sbs)

            # Save representative snapshots (first, middle, plus top-detection / disagreement candidates)
            if i in (0, spec["count"] // 4, spec["count"] // 2, 3 * spec["count"] // 4):
                cv2.imwrite(str(frames_dir / f"sbs_idx_{frame_idx:05d}.jpg"), sbs, [cv2.IMWRITE_JPEG_QUALITY, 90])
            if (len(fdets) + len(rdets)) > 0 and len(det_score_per_frame) < 200:
                det_score_per_frame.append((len(fdets) + len(rdets), abs(len(fdets) - len(rdets)), frame_idx, sbs.copy()))

            sampled += 1

        # Save top-2 highest-activity + top-1 biggest-disagreement side-by-side frames
        if det_score_per_frame:
            top_act = sorted(det_score_per_frame, key=lambda x: -x[0])[:2]
            top_diff = sorted(det_score_per_frame, key=lambda x: -x[1])[:1]
            for tag, item in [("top_act_1", top_act[0])] + ([("top_act_2", top_act[1])] if len(top_act) > 1 else []) + [("top_diff", top_diff[0])]:
                cv2.imwrite(str(frames_dir / f"sbs_{tag}_f{item[2]:05d}.jpg"), item[3], [cv2.IMWRITE_JPEG_QUALITY, 92])

        cap.release()
        w_full.release()
        w_roi.release()
        w_sbs.release()

        full_stats = compute_temporal_and_dup_stats(full_frame_dets)
        roi_stats = compute_temporal_and_dup_stats(roi_frame_dets)

        summary["videos"][vname] = {
            "source_path": spec["path"],
            "resolution": f"{w}x{h}",
            "fps": round(fps, 2),
            "source_total_frames": total_nf,
            "sampled_start_frame": spec["start"],
            "frames_evaluated": sampled,
            "stride": spec["stride"],
            "duration_evaluated_s": round(sampled / max(fps, 1e-6), 2),
            "full_frame": {
                "stats": full_stats,
                "speed_ms_per_frame": {
                    "preprocess": round(full_speed["pre"] / max(1, sampled), 3),
                    "inference": round(full_speed["inf"] / max(1, sampled), 3),
                    "postprocess": round(full_speed["post"] / max(1, sampled), 3),
                    "wall_total": round(1000.0 * t_f_wall / max(1, sampled), 3),
                    "wall_fps": round(sampled / max(t_f_wall, 1e-6), 2),
                },
                "output_video": str(vid_out_dir / f"{vname}_full.mp4"),
            },
            "roi50": {
                "stats": roi_stats,
                "speed_ms_per_frame": {
                    "crop": round(roi_speed["crop"] / max(1, sampled), 3),
                    "preprocess": round(roi_speed["pre"] / max(1, sampled), 3),
                    "inference": round(roi_speed["inf"] / max(1, sampled), 3),
                    "postprocess": round(roi_speed["post"] / max(1, sampled), 3),
                    "wall_total": round(1000.0 * t_r_wall / max(1, sampled), 3),
                    "wall_fps": round(sampled / max(t_r_wall, 1e-6), 2),
                },
                "output_video": str(vid_out_dir / f"{vname}_roi50.mp4"),
            },
            "side_by_side_video": str(vid_out_dir / f"{vname}_side_by_side.mp4"),
            "sample_frames_dir": str(frames_dir),
        }
        print(f"  -> Full dets={full_stats['total_detections']} ({full_stats['by_class']}) | {summary['videos'][vname]['full_frame']['speed_ms_per_frame']['wall_fps']} FPS", flush=True)
        print(f"  -> ROI  dets={roi_stats['total_detections']} ({roi_stats['by_class']}) | {summary['videos'][vname]['roi50']['speed_ms_per_frame']['wall_fps']} FPS", flush=True)

    # Save structured JSON and CSV
    (out_root / "video_eval_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    csv_path = out_root / "video_eval_detections.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["video", "model", "frame", "ts_s", "cls", "conf", "x1", "y1", "x2", "y2"])
        w.writeheader()
        w.writerows(csv_rows)

    print(f"[DONE] Saved summary -> {out_root / 'video_eval_summary.json'} ({len(csv_rows)} total detections logged)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
