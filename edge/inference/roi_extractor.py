"""Road-relevant YOLO ROI extraction for UrbanSense AI V4 Classifier.

Decouples YOLOv8 detection from V4 classification while eliminating full-frame
traffic distractions. Handles:
  1. Validating & filtering YOLO detections (maintaining original image coords).
  2. Mapping detection classes (`ROAD_DAMAGE_CLASSES`, traffic/curb vehicles, signs)
     to road-relevant padded ROIs with safe clipping.
  3. Drivable road-band ROI fallback via perspective road geometry when no defect box
     exists, or explicit `FULL_FRAME_FALLBACK` only when explicitly enabled.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np

from edge.detection.classes import ALL_ROAD_HAZARD_CLASSES, NEGATIVE_EXCLUSION_CLASSES


DEFAULT_PADDING_RATIO = 0.25
MIN_ROI_DIM_PX = 24
TRAFFIC_CONTEXT_CLASSES = frozenset({"car", "motorcycle", "bus", "truck", "bicycle", "stop sign", "traffic light"})


@dataclass(frozen=True)
class ExtractedROI:
    """Extracted RGB/BGR region with full original-frame coordinate traceability."""

    valid: bool
    crop_bgr: np.ndarray | None
    inference_mode: str  # YOLO_ROI | ROAD_REGION_ROI | FULL_FRAME_FALLBACK | NO_ROI
    roi_bbox: list[float] | None  # [x1, y1, x2, y2] in original frame pixels
    yolo_detection: dict[str, Any] | None
    reason: str | None = None


def _read_det_field(det: Any, key: str, default: Any = None) -> Any:
    if isinstance(det, Mapping):
        return det.get(key, default)
    return getattr(det, key, default)


def sanitize_bbox(
    bbox: Sequence[float] | None,
    frame_w: int,
    frame_h: int,
    padding_ratio: float = DEFAULT_PADDING_RATIO,
    min_side_px: int = MIN_ROI_DIM_PX,
) -> list[float] | None:
    """Validate bbox in original coordinates, apply symmetric padding, and clip to frame."""
    if bbox is None or len(bbox) != 4 or frame_w <= 0 or frame_h <= 0:
        return None
    try:
        x1, y1, x2, y2 = [float(v) for v in bbox]
    except (TypeError, ValueError):
        return None
    if not np.isfinite([x1, y1, x2, y2]).all():
        return None
    if x2 <= x1 or y2 <= y1:
        return None

    # Intersect raw box with frame first so completely off-screen boxes are rejected
    ix1 = max(0.0, x1)
    iy1 = max(0.0, y1)
    ix2 = min(float(frame_w), x2)
    iy2 = min(float(frame_h), y2)
    if (ix2 - ix1) < min_side_px * 0.5 or (iy2 - iy1) < min_side_px * 0.5:
        return None

    bw = ix2 - ix1
    bh = iy2 - iy1
    pad_x = max(8.0, bw * max(0.0, padding_ratio))
    pad_y = max(8.0, bh * max(0.0, padding_ratio))

    px1 = max(0.0, ix1 - pad_x)
    py1 = max(0.0, iy1 - pad_y)
    px2 = min(float(frame_w), ix2 + pad_x)
    py2 = min(float(frame_h), iy2 + pad_y)

    # Ensure minimum square crop size around box center when small defect box is tight
    if (px2 - px1) < min_side_px:
        cx = 0.5 * (px1 + px2)
        px1 = max(0.0, cx - min_side_px / 2.0)
        px2 = min(float(frame_w), px1 + min_side_px)
    if (py2 - py1) < min_side_px:
        cy = 0.5 * (py1 + py2)
        py1 = max(0.0, cy - min_side_px / 2.0)
        py2 = min(float(frame_h), py1 + min_side_px)

    if (px2 - px1) < 8 or (py2 - py1) < 8:
        return None
    return [int(round(px1)), int(round(py1)), int(round(px2)), int(round(py2))]


def select_best_road_detection(
    detections: Sequence[Any] | None,
    frame_w: int,
    frame_h: int,
    min_confidence: float = 0.25,
) -> tuple[dict[str, Any] | None, list[float] | None]:
    """Filter YOLO detections to pick the highest-priority valid road-relevant ROI."""
    if not detections:
        return None, None

    best_score = -1.0
    best_det: dict[str, Any] | None = None
    best_bbox: list[float] | None = None

    for raw in detections:
        cls_name = str(_read_det_field(raw, "class_name", "") or "").strip().lower()
        conf = float(_read_det_field(raw, "confidence", 0.0) or 0.0)
        bbox = _read_det_field(raw, "bbox", None)
        if conf < min_confidence or not cls_name:
            continue
        if cls_name in NEGATIVE_EXCLUSION_CLASSES:
            continue

        # Only accept road hazard classes OR traffic/sign context classes in lower/curb 80% of frame
        is_hazard = cls_name in ALL_ROAD_HAZARD_CLASSES or cls_name in {"pothole", "crack", "roaddamages", "damaged_road", "broken_sign"}
        is_context = cls_name in TRAFFIC_CONTEXT_CLASSES
        if not (is_hazard or is_context):
            continue

        clipped = sanitize_bbox(bbox, frame_w, frame_h)
        if clipped is None:
            continue

        # Reject high sky detections above upper 15% unless signage
        cy_frac = 0.5 * (clipped[1] + clipped[3]) / max(1.0, float(frame_h))
        if cy_frac < 0.15 and "sign" not in cls_name:
            continue

        # Prioritize actual road-damage detections strongly over generic vehicle boxes
        priority = 2.0 if is_hazard else 0.8
        area_frac = ((clipped[2] - clipped[0]) * (clipped[3] - clipped[1])) / max(1.0, float(frame_w * frame_h))
        score = priority * conf + 0.15 * min(0.5, area_frac)
        if score > best_score:
            best_score = score
            best_bbox = clipped
            best_det = {
                "class_name": cls_name,
                "confidence": round(conf, 4),
                "raw_bbox": [round(float(v), 1) for v in bbox],
                "track_id": _read_det_field(raw, "track_id", None),
                "is_road_hazard": is_hazard,
            }
    return best_det, best_bbox


def extract_road_roi(
    frame_bgr: np.ndarray,
    detections: Sequence[Any] | None = None,
    *,
    padding_ratio: float = DEFAULT_PADDING_RATIO,
    allow_road_band_roi: bool = True,
    allow_full_frame_fallback: bool = False,
) -> ExtractedROI:
    """Extract road-relevant ROI from a BGR frame using YOLO detections or safe fallback."""
    if frame_bgr is None or not isinstance(frame_bgr, np.ndarray) or frame_bgr.ndim != 3 or frame_bgr.size == 0:
        return ExtractedROI(False, None, "NO_ROI", None, None, reason="Invalid or empty BGR frame")

    h, w = frame_bgr.shape[:2]
    best_det, best_bbox = select_best_road_detection(detections, w, h)
    if best_det is not None and best_bbox is not None:
        padded = sanitize_bbox(best_det["raw_bbox"], w, h, padding_ratio=padding_ratio)
        if padded is not None:
            x1, y1, x2, y2 = [int(round(v)) for v in padded]
            crop = np.ascontiguousarray(frame_bgr[y1:y2, x1:x2])
            if crop.size > 0:
                return ExtractedROI(
                    valid=True,
                    crop_bgr=crop,
                    inference_mode="YOLO_ROI",
                    roi_bbox=[x1, y1, x2, y2],
                    yolo_detection=best_det,
                )

    if allow_road_band_roi and w >= 48 and h >= 48:
        # Adaptive lower drivable road band matching RoadSegmenter geometry (excludes upper sky/trees)
        x1, y1 = int(round(w * 0.14)), int(round(h * 0.44))
        x2, y2 = int(round(w * 0.86)), h
        crop = np.ascontiguousarray(frame_bgr[y1:y2, x1:x2])
        if crop.size > 0:
            return ExtractedROI(
                valid=True,
                crop_bgr=crop,
                inference_mode="ROAD_REGION_ROI",
                roi_bbox=[int(x1), int(y1), int(x2), int(y2)],
                yolo_detection=None,
                reason="No qualifying YOLO bounding box; extracted perspective lower road-band ROI.",
            )

    if allow_full_frame_fallback:
        return ExtractedROI(
            valid=True,
            crop_bgr=np.ascontiguousarray(frame_bgr),
            inference_mode="FULL_FRAME_FALLBACK",
            roi_bbox=[0, 0, int(w), int(h)],
            yolo_detection=None,
            reason="Explicitly enabled full-frame fallback after no suitable ROI was detected.",
        )

    return ExtractedROI(
        valid=False,
        crop_bgr=None,
        inference_mode="NO_ROI",
        roi_bbox=None,
        yolo_detection=None,
        reason="No valid YOLO ROI found and full-frame fallback disabled.",
    )
