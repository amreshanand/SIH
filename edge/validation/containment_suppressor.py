"""Deterministic IoS (Intersection-over-Smaller) containment & duplicate suppression.

Complements standard IoU NMS without replacing it:
  - Standard IoU NMS misses nested sub-boxes (e.g., a smaller pothole sub-box
    sitting completely inside a higher-confidence bounding box of the same class,
    where IoU < 0.50 even though IoS = 0.90+).
  - Strictly class-scoped by default so overlapping defects of different classes
    (e.g., a crack intersecting a pothole) are ALWAYS preserved.
  - Deterministic ranking policy: highest confidence first, then larger box area,
    then canonical (x1, y1, x2, y2) order.

Opt-in / isolated until verified against production data.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Sequence, Tuple

from edge.inference.result import InferenceResult


@dataclass(frozen=True)
class SuppressionStats:
    """Telemetry returned by ``ContainmentSuppressor.suppress_with_stats``."""

    input_count: int
    invalid_dropped: int
    nested_ios_suppressed: int
    duplicate_iou_suppressed: int
    kept_count: int

    @property
    def total_suppressed(self) -> int:
        return self.nested_ios_suppressed + self.duplicate_iou_suppressed


def _bbox_area(bbox: Tuple[int, int, int, int]) -> float:
    x1, y1, x2, y2 = bbox
    return max(0.0, float(x2 - x1)) * max(0.0, float(y2 - y1))


def compute_iou_ios(
    a: Tuple[int, int, int, int],
    b: Tuple[int, int, int, int],
) -> Tuple[float, float]:
    """Return ``(IoU, IoS)`` for two axis-aligned ``(x1, y1, x2, y2)`` boxes."""
    x1 = max(float(a[0]), float(b[0]))
    y1 = max(float(a[1]), float(b[1]))
    x2 = min(float(a[2]), float(b[2]))
    y2 = min(float(a[3]), float(b[3]))
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0, 0.0
    area_a = _bbox_area(a)
    area_b = _bbox_area(b)
    union = area_a + area_b - inter
    min_area = min(area_a, area_b)
    iou = inter / union if union > 0.0 else 0.0
    ios = inter / min_area if min_area > 0.0 else 0.0
    return iou, ios


def _is_valid_detection(det: InferenceResult) -> bool:
    if det is None or det.bbox is None or len(det.bbox) != 4:
        return False
    x1, y1, x2, y2 = det.bbox
    if not all(math.isfinite(float(v)) for v in (x1, y1, x2, y2)):
        return False
    if x2 <= x1 or y2 <= y1:
        return False
    if not math.isfinite(float(det.confidence)) or det.confidence < 0.0:
        return False
    return True


class ContainmentSuppressor:
    """Suppresses same-class nested/duplicate detections deterministically."""

    def __init__(
        self,
        ios_threshold: float = 0.70,
        iou_dup_threshold: float = 0.65,
        same_class_only: bool = True,
        drop_invalid: bool = True,
    ) -> None:
        if not (0.0 < ios_threshold <= 1.0):
            raise ValueError("ios_threshold must be in (0.0, 1.0]")
        if not (0.0 < iou_dup_threshold <= 1.0):
            raise ValueError("iou_dup_threshold must be in (0.0, 1.0]")

        self.ios_threshold = ios_threshold
        self.iou_dup_threshold = iou_dup_threshold
        self.same_class_only = same_class_only
        self.drop_invalid = drop_invalid

    def suppress_with_stats(
        self,
        detections: Sequence[InferenceResult],
    ) -> Tuple[List[InferenceResult], SuppressionStats]:
        """Filter invalid boxes and suppress nested/duplicate detections."""
        input_count = len(detections)
        invalid_dropped = 0
        valid: List[InferenceResult] = []
        for det in detections:
            if _is_valid_detection(det):
                valid.append(det)
            elif self.drop_invalid:
                invalid_dropped += 1
            else:
                valid.append(det)

        # Deterministic ranking: highest confidence, then largest area, then box coords
        ranked = sorted(
            valid,
            key=lambda d: (
                -float(d.confidence),
                -_bbox_area(d.bbox),
                d.bbox[0],
                d.bbox[1],
                d.bbox[2],
                d.bbox[3],
                d.class_name,
            ),
        )

        kept: List[InferenceResult] = []
        nested_suppressed = 0
        dup_suppressed = 0

        for cand in ranked:
            suppressed = False
            for winner in kept:
                if self.same_class_only and winner.class_name != cand.class_name:
                    continue
                iou, ios = compute_iou_ios(winner.bbox, cand.bbox)
                if iou >= self.iou_dup_threshold:
                    dup_suppressed += 1
                    suppressed = True
                    break
                if ios >= self.ios_threshold:
                    nested_suppressed += 1
                    suppressed = True
                    break
            if not suppressed:
                kept.append(cand)

        return kept, SuppressionStats(
            input_count=input_count,
            invalid_dropped=invalid_dropped,
            nested_ios_suppressed=nested_suppressed,
            duplicate_iou_suppressed=dup_suppressed,
            kept_count=len(kept),
        )

    def suppress(self, detections: Sequence[InferenceResult]) -> List[InferenceResult]:
        """Return kept detections only."""
        kept, _ = self.suppress_with_stats(detections)
        return kept
