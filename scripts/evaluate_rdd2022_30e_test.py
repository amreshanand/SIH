#!/usr/bin/env python3
"""Apples-to-apples held-out TEST evaluation for Full-Frame vs Bottom-50% ROI YOLOv8n.

Evaluates BOTH best.pt checkpoints on the EXACT same 1,157 held-out test images
and EXACT same 1,009 full-frame 720x720 3-class GT boxes (D00=210, D20=297, D40=502).

For ROI-50%:
  - Runs inference on the bottom-50% cropped 720x360 images.
  - Maps every predicted box back to original 720x720 pixel coordinates:
      y1_orig = y1_roi + 360.0
      y2_orig = y2_roi + 360.0
      (clamped cleanly to [0, 720], keeping x1/x2 in [0, 720]).
  - The 1 GT box wholly above y=360 in the test split is NOT removed from GT;
    it is counted honestly as a false negative / miss for ROI-50%.

Computes identical metrics for both models using identical thresholds:
  - COCO-style mAP@50 and mAP@50-95 (IoU 0.50..0.95 step 0.05, 101-pt interpolation,
    using Ultralytics' own ap_per_class + box_iou logic, conf_pred >= 0.001, nms_iou=0.60).
  - Per-class AP@50 & AP@50-95 for D00, D20, D40.
  - Operating-point Precision, Recall, F1, TP, FP, FN and 4x4 confusion matrix
    (3 classes + background) at IDENTICAL conf=0.25, IoU=0.50.
  - End-to-end latency & throughput on the 1,157 test images.
  - Also records native ROI-50% val(split='test') (1,007 boxes) strictly as secondary diagnostic.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import torch
from PIL import Image

# PyTorch 2.6+ compatibility patch for Ultralytics YOLO checkpoint loading
if getattr(torch, "_us_load_patched", None) is None:
    _orig_torch_load = torch.load
    torch.load = lambda *args, **kwargs: _orig_torch_load(
        *args, **{k: v for k, v in kwargs.items() if k != "weights_only"}, weights_only=False
    )
    torch._us_load_patched = True

from ultralytics import YOLO
from ultralytics.utils.metrics import ap_per_class, box_iou

CLASS_NAMES = ["D00_Longitudinal_Crack", "D20_Alligator_Crack", "D40_Pothole_Rutting"]
NC = 3
IMG_W = 720
IMG_H = 720
ROI_Y_OFFSET = 360.0
CONF_AP = 0.001
NMS_IOU = 0.60
MAX_DET = 300
OP_CONF = 0.25
OP_IOU = 0.50


def load_full_gt(full_root: Path) -> tuple[list[Path], list[np.ndarray], list[np.ndarray]]:
    """Return sorted test image paths, xyxy pixel GT boxes, and class IDs."""
    img_paths = sorted((full_root / "images" / "test").glob("*.jpg"))
    lbl_dir = full_root / "labels" / "test"
    gt_boxes_all: list[np.ndarray] = []
    gt_cls_all: list[np.ndarray] = []
    for p in img_paths:
        lbl = lbl_dir / f"{p.stem}.txt"
        boxes: list[list[float]] = []
        cls_ids: list[int] = []
        for line in lbl.read_text(encoding="utf-8").splitlines():
            parts = line.strip().split()
            if not parts:
                continue
            cid = int(parts[0])
            xc, yc, bw, bh = map(float, parts[1:5])
            x1 = (xc - bw / 2.0) * IMG_W
            y1 = (yc - bh / 2.0) * IMG_H
            x2 = (xc + bw / 2.0) * IMG_W
            y2 = (yc + bh / 2.0) * IMG_H
            boxes.append([x1, y1, x2, y2])
            cls_ids.append(cid)
        gt_boxes_all.append(np.array(boxes, dtype=np.float32) if boxes else np.zeros((0, 4), dtype=np.float32))
        gt_cls_all.append(np.array(cls_ids, dtype=np.int64) if cls_ids else np.zeros((0,), dtype=np.int64))
    return img_paths, gt_boxes_all, gt_cls_all


def run_predictions(
    weights: Path,
    img_paths: list[Path],
    y_offset: float = 0.0,
    batch_size: int = 16,
    device: str = "mps",
    imgsz: int = 640,
) -> tuple[list[dict[str, np.ndarray]], dict[str, float]]:
    """Predict in batches, optionally shift y coordinates back to 720x720, record timing."""
    model = YOLO(str(weights))
    preds: list[dict[str, np.ndarray]] = []

    # Warmup 1 image (excluded from throughput timing)
    _ = model.predict(str(img_paths[0]), imgsz=imgsz, conf=CONF_AP, iou=NMS_IOU, max_det=MAX_DET, device=device, verbose=False)

    t_wall_0 = time.time()
    pre_ms, inf_ms, post_ms = 0.0, 0.0, 0.0
    for i in range(0, len(img_paths), batch_size):
        batch = [str(p) for p in img_paths[i : i + batch_size]]
        results = model.predict(
            batch,
            imgsz=imgsz,
            conf=CONF_AP,
            iou=NMS_IOU,
            max_det=MAX_DET,
            device=device,
            verbose=False,
        )
        for r in results:
            sp = r.speed
            pre_ms += float(sp["preprocess"])
            inf_ms += float(sp["inference"])
            post_ms += float(sp["postprocess"])
            if r.boxes is not None and len(r.boxes) > 0:
                xyxy = r.boxes.xyxy.cpu().numpy().astype(np.float32)
                conf = r.boxes.conf.cpu().numpy().astype(np.float32)
                cls_id = r.boxes.cls.cpu().numpy().astype(np.int64)
                if y_offset != 0.0:
                    xyxy[:, 1] += y_offset
                    xyxy[:, 3] += y_offset
                # Clamp cleanly to original 720x720 bounds
                xyxy[:, [0, 2]] = np.clip(xyxy[:, [0, 2]], 0.0, float(IMG_W))
                xyxy[:, [1, 3]] = np.clip(xyxy[:, [1, 3]], 0.0, float(IMG_H))
            else:
                xyxy = np.zeros((0, 4), dtype=np.float32)
                conf = np.zeros((0,), dtype=np.float32)
                cls_id = np.zeros((0,), dtype=np.int64)
            preds.append({"xyxy": xyxy, "conf": conf, "cls": cls_id})

    wall_s = time.time() - t_wall_0
    n = len(img_paths)
    speed = {
        "images": n,
        "wall_seconds": round(wall_s, 2),
        "wall_fps": round(n / max(wall_s, 1e-6), 2),
        "preprocess_ms_per_img": round(pre_ms / n, 3),
        "inference_ms_per_img": round(inf_ms / n, 3),
        "postprocess_ms_per_img": round(post_ms / n, 3),
        "total_pipeline_ms_per_img": round((pre_ms + inf_ms + post_ms) / n, 3),
    }
    return preds, speed


def match_predictions_iouv(det_cls: np.ndarray, true_cls: np.ndarray, iou: np.ndarray, iouv: np.ndarray) -> np.ndarray:
    """Standard Ultralytics greedy 1-to-1 matching across IoU thresholds."""
    correct = np.zeros((det_cls.shape[0], iouv.shape[0]), dtype=bool)
    correct_class = true_cls[:, None] == det_cls
    iou_masked = iou * correct_class
    for i, thr in enumerate(iouv):
        matches = np.nonzero(iou_masked >= thr)
        matches = np.array(matches).T
        if matches.shape[0]:
            if matches.shape[0] > 1:
                matches = matches[iou_masked[matches[:, 0], matches[:, 1]].argsort()[::-1]]
                matches = matches[np.unique(matches[:, 1], return_index=True)[1]]
                matches = matches[np.unique(matches[:, 0], return_index=True)[1]]
            correct[matches[:, 1].astype(int), i] = True
    return correct


def compute_metrics(
    preds: list[dict[str, np.ndarray]],
    gt_boxes_all: list[np.ndarray],
    gt_cls_all: list[np.ndarray],
) -> dict[str, Any]:
    """Compute mAP@50, mAP@50-95, per-class AP, and conf=0.25/IoU=0.50 confusion matrix & TP/FP/FN."""
    iouv = np.linspace(0.50, 0.95, 10)
    stats_tp, stats_conf, stats_pcls, stats_tcls = [], [], [], []

    # Confusion matrix: rows = predicted (0..2 + bg=3), cols = true (0..2 + bg=3)
    cm = np.zeros((NC + 1, NC + 1), dtype=np.int64)
    gt_above_y360_missed = 0
    gt_above_y360_hit = 0
    per_cls_tp = np.zeros(NC, dtype=np.int64)
    per_cls_fp = np.zeros(NC, dtype=np.int64)
    per_cls_fn = np.zeros(NC, dtype=np.int64)

    for pred, gt_b, gt_c in zip(preds, gt_boxes_all, gt_cls_all):
        pb, pc, pcls = pred["xyxy"], pred["conf"], pred["cls"]
        n_gt = len(gt_c)
        n_pred = len(pc)

        # Track AP stats (conf >= 0.001)
        if n_pred == 0:
            if n_gt > 0:
                stats_tp.append(np.zeros((0, len(iouv)), dtype=bool))
                stats_conf.append(np.zeros((0,), dtype=np.float32))
                stats_pcls.append(np.zeros((0,), dtype=np.int64))
                stats_tcls.append(gt_c)
        else:
            if n_gt > 0:
                iou_t = box_iou(torch.from_numpy(gt_b), torch.from_numpy(pb)).numpy()
                tp_mat = match_predictions_iouv(pcls, gt_c, iou_t, iouv)
            else:
                tp_mat = np.zeros((n_pred, len(iouv)), dtype=bool)
            stats_tp.append(tp_mat)
            stats_conf.append(pc)
            stats_pcls.append(pcls)
            stats_tcls.append(gt_c)

        # Operating-point confusion matrix & TP/FP/FN at OP_CONF=0.25, OP_IOU=0.50
        keep = pc >= OP_CONF
        pb_op, pc_op, pcls_op = pb[keep], pc[keep], pcls[keep]
        # Track GT boxes wholly above y=360
        above_mask = gt_b[:, 3] <= ROI_Y_OFFSET if n_gt > 0 else np.zeros((0,), dtype=bool)

        if len(pb_op) == 0:
            for j, tc in enumerate(gt_c):
                cm[NC, tc] += 1  # predicted bg, true tc (FN)
                per_cls_fn[tc] += 1
                if above_mask[j]:
                    gt_above_y360_missed += 1
            continue

        if n_gt == 0:
            for prc in pcls_op:
                cm[prc, NC] += 1  # predicted prc, true bg (FP)
                per_cls_fp[prc] += 1
            continue

        iou_op = box_iou(torch.from_numpy(gt_b), torch.from_numpy(pb_op)).numpy()
        # Class-agnostic matching for confusion matrix (standard YOLO CM convention)
        pairs = np.nonzero(iou_op >= OP_IOU)
        matches = np.array(pairs).T
        matched_gt: set[int] = set()
        matched_pred: set[int] = set()
        if matches.shape[0] > 0:
            scores = iou_op[matches[:, 0], matches[:, 1]]
            order = scores.argsort()[::-1]
            for idx in order:
                gi, pi = int(matches[idx, 0]), int(matches[idx, 1])
                if gi in matched_gt or pi in matched_pred:
                    continue
                matched_gt.add(gi)
                matched_pred.add(pi)
                cm[int(pcls_op[pi]), int(gt_c[gi])] += 1

        # Exact class-aware TP/FP/FN at OP_CONF=0.25, OP_IOU=0.50
        tp_op = match_predictions_iouv(pcls_op, gt_c, iou_op, np.array([OP_IOU]))[:, 0]
        for pi in range(len(pb_op)):
            if tp_op[pi]:
                per_cls_tp[int(pcls_op[pi])] += 1
            else:
                per_cls_fp[int(pcls_op[pi])] += 1
        matched_cls_gt = set()
        # Count class-aware FN precisely
        iou_cls_mask = iou_op * (gt_c[:, None] == pcls_op)
        m2 = np.array(np.nonzero(iou_cls_mask >= OP_IOU)).T
        if m2.shape[0] > 0:
            m2 = m2[iou_cls_mask[m2[:, 0], m2[:, 1]].argsort()[::-1]]
            m2 = m2[np.unique(m2[:, 1], return_index=True)[1]]
            m2 = m2[np.unique(m2[:, 0], return_index=True)[1]]
            matched_cls_gt = {int(x) for x in m2[:, 0]}
        for gi in range(n_gt):
            if gi not in matched_cls_gt:
                per_cls_fn[int(gt_c[gi])] += 1
            if above_mask[gi]:
                if gi in matched_cls_gt:
                    gt_above_y360_hit += 1
                else:
                    gt_above_y360_missed += 1

        for gi in range(n_gt):
            if gi not in matched_gt:
                cm[NC, int(gt_c[gi])] += 1
        for pi in range(len(pb_op)):
            if pi not in matched_pred:
                cm[int(pcls_op[pi]), NC] += 1

    tp_cat = np.concatenate(stats_tp, axis=0)
    conf_cat = np.concatenate(stats_conf, axis=0)
    pcls_cat = np.concatenate(stats_pcls, axis=0)
    tcls_cat = np.concatenate(stats_tcls, axis=0)

    tp_ap, fp_ap, p_curve, r_curve, f1_curve, ap, ap_cls, *_ = ap_per_class(
        tp_cat, conf_cat, pcls_cat, tcls_cat, plot=False, names=dict(enumerate(CLASS_NAMES))
    )

    per_class_ap = {}
    for idx, cid in enumerate(ap_cls):
        cname = CLASS_NAMES[int(cid)]
        tp_i, fp_i, fn_i = int(per_cls_tp[int(cid)]), int(per_cls_fp[int(cid)]), int(per_cls_fn[int(cid)])
        prec_op = tp_i / (tp_i + fp_i) if (tp_i + fp_i) > 0 else 0.0
        rec_op = tp_i / (tp_i + fn_i) if (tp_i + fn_i) > 0 else 0.0
        f1_op = (2 * prec_op * rec_op / (prec_op + rec_op)) if (prec_op + rec_op) > 0 else 0.0
        per_class_ap[cname] = {
            "gt_boxes": int(np.sum(tcls_cat == int(cid))),
            "mAP50": round(float(ap[idx, 0]), 4),
            "mAP50_95": round(float(ap[idx].mean()), 4),
            "best_f1_curve_p": round(float(p_curve[idx]), 4),
            "best_f1_curve_r": round(float(r_curve[idx]), 4),
            "best_f1_curve_f1": round(float(f1_curve[idx]), 4),
            "op_conf025_tp": tp_i,
            "op_conf025_fp": fp_i,
            "op_conf025_fn": fn_i,
            "op_conf025_precision": round(prec_op, 4),
            "op_conf025_recall": round(rec_op, 4),
            "op_conf025_f1": round(f1_op, 4),
        }

    tot_tp = int(per_cls_tp.sum())
    tot_fp = int(per_cls_fp.sum())
    tot_fn = int(per_cls_fn.sum())
    op_p = tot_tp / (tot_tp + tot_fp) if (tot_tp + tot_fp) > 0 else 0.0
    op_r = tot_tp / (tot_tp + tot_fn) if (tot_tp + tot_fn) > 0 else 0.0
    op_f1 = (2 * op_p * op_r / (op_p + op_r)) if (op_p + op_r) > 0 else 0.0

    return {
        "gt_boxes_total": int(len(tcls_cat)),
        "ap_protocol": {"conf_threshold": CONF_AP, "nms_iou": NMS_IOU, "max_det": MAX_DET},
        "mAP50": round(float(ap[:, 0].mean()), 4),
        "mAP50_95": round(float(ap.mean()), 4),
        "best_f1_curve_macro_p": round(float(p_curve.mean()), 4),
        "best_f1_curve_macro_r": round(float(r_curve.mean()), 4),
        "best_f1_curve_macro_f1": round(float(f1_curve.mean()), 4),
        "operating_point_conf025_iou050": {
            "tp": tot_tp,
            "fp": tot_fp,
            "fn": tot_fn,
            "precision": round(op_p, 4),
            "recall": round(op_r, 4),
            "f1": round(op_f1, 4),
        },
        "gt_boxes_wholly_above_y360": {
            "total": int(gt_above_y360_hit + gt_above_y360_missed),
            "hit_at_conf025": int(gt_above_y360_hit),
            "missed_at_conf025": int(gt_above_y360_missed),
        },
        "per_class": per_class_ap,
        "confusion_matrix_conf025_iou050": {
            "labels_rows_pred_cols_true": CLASS_NAMES + ["background"],
            "matrix": cm.tolist(),
        },
    }


def main() -> int:
    repo = Path(__file__).resolve().parents[1]
    full_root = repo / "data" / "rdd2022_exp_full_3cls"
    roi_root = repo / "data" / "rdd2022_exp_roi50_3cls"
    full_run = repo / "models" / "runs" / "rdd2022_full_3cls_640_30e"
    roi_run = repo / "models" / "runs" / "rdd2022_roi50_3cls_640_30e"
    full_pt = full_run / "weights" / "best.pt"
    roi_pt = roi_run / "weights" / "best.pt"

    full_img_paths, gt_boxes_all, gt_cls_all = load_full_gt(full_root)
    roi_img_paths = [roi_root / "images" / "test" / p.name for p in full_img_paths]
    assert all(p.exists() for p in roi_img_paths), "Missing ROI test images!"
    assert len(full_img_paths) == 1157, f"Expected 1157 test images, got {len(full_img_paths)}"
    total_gt = sum(len(x) for x in gt_cls_all)
    assert total_gt == 1009, f"Expected 1009 full-frame 3-class GT boxes, got {total_gt}"

    # Verify sample coordinate mapping sanity (720x720 vs 720x360)
    with Image.open(full_img_paths[0]) as im_f, Image.open(roi_img_paths[0]) as im_r:
        assert im_f.size == (720, 720) and im_r.size == (720, 360), (im_f.size, im_r.size)

    print(f"[Eval] Running held-out Full-Frame 720x720 inference on {len(full_img_paths)} images...", flush=True)
    full_preds, full_speed = run_predictions(full_pt, full_img_paths, y_offset=0.0, device="mps", imgsz=640)
    full_metrics = compute_metrics(full_preds, gt_boxes_all, gt_cls_all)

    print(f"[Eval] Running held-out ROI-50% (mapped back +360px to 720x720) on {len(roi_img_paths)} images...", flush=True)
    roi_preds, roi_speed = run_predictions(roi_pt, roi_img_paths, y_offset=ROI_Y_OFFSET, device="mps", imgsz=640)
    roi_metrics = compute_metrics(roi_preds, gt_boxes_all, gt_cls_all)

    # Secondary diagnostic: native ROI-50% Ultralytics val(split='test') on cropped 1,007-box GT
    print("[Eval] Running secondary diagnostic: Ultralytics native val(split='test') on cropped ROI (1,007 boxes)...", flush=True)
    roi_native_model = YOLO(str(roi_pt))
    rv = roi_native_model.val(
        data=str(roi_run / "resolved_data.yaml"),
        split="test",
        imgsz=640,
        batch=8,
        workers=2,
        device="mps",
        plots=True,
        verbose=False,
    )
    roi_native_diag = {
        "note": "SECONDARY DIAGNOSTIC ONLY — evaluated on cropped 720x360 GT (1,007 boxes; 1 box above y=360 & 1 subpx excluded). Do NOT compare directly to full-frame 1,009-box evaluation.",
        "mAP50": round(float(rv.box.map50), 4),
        "mAP50_95": round(float(rv.box.map), 4),
        "precision": round(float(rv.box.mp), 4),
        "recall": round(float(rv.box.mr), 4),
    }

    # Secondary check: native Ultralytics val(split='test') on Full-Frame for cross-check
    print("[Eval] Running cross-check: Ultralytics native val(split='test') on Full-Frame (1,009 boxes)...", flush=True)
    full_native_model = YOLO(str(full_pt))
    fv = full_native_model.val(
        data=str(full_run / "resolved_data.yaml"),
        split="test",
        imgsz=640,
        batch=8,
        workers=2,
        device="mps",
        plots=True,
        verbose=False,
    )
    full_native_diag = {
        "mAP50": round(float(fv.box.map50), 4),
        "mAP50_95": round(float(fv.box.map), 4),
        "precision": round(float(fv.box.mp), 4),
        "recall": round(float(fv.box.mr), 4),
    }

    out = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "test_split": {
            "images": len(full_img_paths),
            "gt_boxes_full_720x720": total_gt,
            "gt_boxes_wholly_above_y360": int(full_metrics["gt_boxes_wholly_above_y360"]["total"]),
            "classes": CLASS_NAMES,
            "coordinate_system": "original_720x720_xyxy_pixels",
            "roi_mapping_formula": "y1_orig = clamp(y1_roi + 360.0, 0, 720); y2_orig = clamp(y2_roi + 360.0, 0, 720)",
        },
        "full_frame_720x720_eval": {
            "checkpoint": str(full_pt),
            "checkpoint_size_mb": round(full_pt.stat().st_size / (1024 * 1024), 2),
            "metrics": full_metrics,
            "speed": full_speed,
            "ultralytics_native_val_test_crosscheck": full_native_diag,
        },
        "roi50_mapped_to_720x720_eval": {
            "checkpoint": str(roi_pt),
            "checkpoint_size_mb": round(roi_pt.stat().st_size / (1024 * 1024), 2),
            "metrics": roi_metrics,
            "speed": roi_speed,
            "roi_native_cropped_secondary_diagnostic": roi_native_diag,
        },
    }

    (full_run / "test_eval_720x720.json").write_text(json.dumps(out["full_frame_720x720_eval"], indent=2), encoding="utf-8")
    (roi_run / "test_eval_720x720.json").write_text(json.dumps(out["roi50_mapped_to_720x720_eval"], indent=2), encoding="utf-8")
    comp_path = repo / "models" / "runs" / "rdd2022_30e_comparative_test_eval.json"
    comp_path.write_text(json.dumps(out, indent=2), encoding="utf-8")

    print(f"[Eval] COMPLETE -> {comp_path}", flush=True)
    print(json.dumps({
        "full": {
            "mAP50": full_metrics["mAP50"],
            "mAP50_95": full_metrics["mAP50_95"],
            "op025": full_metrics["operating_point_conf025_iou050"],
            "speed": full_speed,
            "ultralytics_crosscheck": full_native_diag,
        },
        "roi50_mapped_720": {
            "mAP50": roi_metrics["mAP50"],
            "mAP50_95": roi_metrics["mAP50_95"],
            "op025": roi_metrics["operating_point_conf025_iou050"],
            "speed": roi_speed,
            "native_cropped_diag": roi_native_diag,
        },
    }, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
