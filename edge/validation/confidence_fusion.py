"""Confidence Fusion Engine for UrbanSense AI.

Calculates a multi-modal fused confidence score S in [0, 100] by combining
deep visual features, temporal tracking stability, geometric road masking,
sensor kinematics (GPS), and prior spatial defect history.

Weights Formula (uncalibrated heuristic weighted linear sum):
    YOLO_CONFIDENCE          = 40% (0.40)
    TRACK_STABILITY          = 20% (0.20)
    TEMPORAL_PERSISTENCE     = 15% (0.15)
    ROAD_MASK_CONFIDENCE     = 10% (0.10)
    GPS_CONFIDENCE           =  5% (0.05)
    HISTORICAL_CONFIRMATION  = 10% (0.10)

Modes:
    - ``"legacy_frames"`` (default — exact existing production behavior):
        ``c_track = min(1.0, max(0.0, track_age_frames / 30.0))``
        ``c_temporal = min(1.0, max(0.0, consecutive_frames / 10.0))``
    - ``"time_aware"`` (opt-in FPS-aware elapsed-time mode):
        Uses ``track_age_seconds / track_age_saturation_seconds`` (default 1.00 s,
        matching 30 frames @ 30 FPS) and
        ``consecutive_duration_seconds / consecutive_saturation_seconds`` (default
        0.3333 s, matching 10 frames @ 30 FPS) when valid finite time metadata is
        provided; falls back cleanly to frame-based terms when absent.

Score Thresholds (preserved unchanged):
    0 - 59.99: REJECT (drop detection; false positive / artifact)
    60 - 79.99: HUMAN REVIEW (probe/candidate; not routed as municipal work order)
    80 - 100: CONFIRMED ISSUE (admitted into municipal workflow)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

VALID_FUSION_MODES = ("legacy_frames", "time_aware")


def _safe_clamp(val: Optional[float], lo: float, hi: float, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(fv):
        return default
    if fv < lo:
        return lo
    if fv > hi:
        return hi
    return fv


def _is_valid_nonneg(val: Optional[float]) -> bool:
    if val is None:
        return False
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return False
    return math.isfinite(fv) and fv >= 0.0


@dataclass
class FusionFactors:
    """Inputs to the multi-modal confidence fusion calculation."""

    yolo_confidence: float               # Raw YOLO detection confidence [0.0, 1.0]
    track_age_frames: int                # Number of frames track has existed
    consecutive_frames: int              # Number of consecutive frames observed
    road_mask_overlap: float             # Overlap ratio with drivable road mask [0.0, 1.0]
    gps_speed_kmh: Optional[float] = None# Current vehicle GPS speed in km/h
    gps_accuracy_m: Optional[float] = None# GPS positioning accuracy in meters
    historical_observations: int = 0     # Prior observations within this spatial cluster
    # Optional elapsed-time metadata for time_aware mode (backward-compatible defaults)
    track_age_seconds: Optional[float] = None
    consecutive_duration_seconds: Optional[float] = None


class ConfidenceFusionEngine:
    """Weighted multi-modal scoring engine with configurable thresholds & mode."""

    DEFAULT_WEIGHTS = {
        "yolo": 0.40,
        "track_stability": 0.20,
        "temporal_persistence": 0.15,
        "road_mask": 0.10,
        "gps": 0.05,
        "historical": 0.10,
    }

    def __init__(
        self,
        weights: Optional[Dict[str, float]] = None,
        reject_threshold: float = 60.0,
        review_threshold: float = 80.0,
        *,
        mode: str = "legacy_frames",
        track_age_saturation_seconds: float = 1.0,
        consecutive_saturation_seconds: float = 1.0 / 3.0,
    ) -> None:
        if mode not in VALID_FUSION_MODES:
            raise ValueError(
                f"Unsupported ConfidenceFusionEngine mode={mode!r}; expected one of {VALID_FUSION_MODES}"
            )
        if not (0.0 <= reject_threshold <= review_threshold <= 100.0):
            raise ValueError(
                "Thresholds must satisfy 0.0 <= reject_threshold <= review_threshold <= 100.0"
            )
        if not (math.isfinite(track_age_saturation_seconds) and track_age_saturation_seconds > 0.0):
            raise ValueError("track_age_saturation_seconds must be finite and > 0")
        if not (math.isfinite(consecutive_saturation_seconds) and consecutive_saturation_seconds > 0.0):
            raise ValueError("consecutive_saturation_seconds must be finite and > 0")

        self.mode = mode
        self.track_age_saturation_seconds = float(track_age_saturation_seconds)
        self.consecutive_saturation_seconds = float(consecutive_saturation_seconds)
        self.weights = dict(weights or self.DEFAULT_WEIGHTS)
        total_w = sum(self.weights.values())
        if total_w > 0:
            for k in self.weights:
                self.weights[k] /= total_w

        self.reject_threshold = float(reject_threshold)
        self.review_threshold = float(review_threshold)

    def calculate_breakdown(self, factors: FusionFactors) -> Dict[str, Any]:
        """Return full component breakdown plus total fused score in [0, 100]."""
        # 1. YOLO Confidence [0.0, 1.0] (NaN/Inf safely map to 0.0)
        c_yolo = _safe_clamp(factors.yolo_confidence, 0.0, 1.0, default=0.0)

        # 2. Track Stability [0.0, 1.0]
        used_track_fallback = False
        if self.mode == "time_aware":
            if _is_valid_nonneg(factors.track_age_seconds):
                c_track = _safe_clamp(
                    float(factors.track_age_seconds) / self.track_age_saturation_seconds,
                    0.0,
                    1.0,
                )
            else:
                used_track_fallback = True
                c_track = _safe_clamp(
                    float(factors.track_age_frames) / 30.0 if _is_valid_nonneg(factors.track_age_frames) else 0.0,
                    0.0,
                    1.0,
                )
        else:
            c_track = _safe_clamp(
                float(factors.track_age_frames) / 30.0 if _is_valid_nonneg(factors.track_age_frames) else 0.0,
                0.0,
                1.0,
            )

        # 3. Temporal Persistence [0.0, 1.0]
        used_temporal_fallback = False
        if self.mode == "time_aware":
            if _is_valid_nonneg(factors.consecutive_duration_seconds):
                c_temporal = _safe_clamp(
                    float(factors.consecutive_duration_seconds) / self.consecutive_saturation_seconds,
                    0.0,
                    1.0,
                )
            else:
                used_temporal_fallback = True
                c_temporal = _safe_clamp(
                    float(factors.consecutive_frames) / 10.0 if _is_valid_nonneg(factors.consecutive_frames) else 0.0,
                    0.0,
                    1.0,
                )
        else:
            c_temporal = _safe_clamp(
                float(factors.consecutive_frames) / 10.0 if _is_valid_nonneg(factors.consecutive_frames) else 0.0,
                0.0,
                1.0,
            )

        # 4. Road Mask Overlap [0.0, 1.0]
        c_road = _safe_clamp(factors.road_mask_overlap, 0.0, 1.0, default=0.0)

        # 5. GPS Consistency [0.0, 1.0]
        c_gps = 1.0
        if factors.gps_speed_kmh is not None and math.isfinite(float(factors.gps_speed_kmh)):
            spd = float(factors.gps_speed_kmh)
            if spd < 3.0:
                c_gps *= 0.70
            elif spd > 90.0:
                c_gps *= 0.60
        if factors.gps_accuracy_m is not None and math.isfinite(float(factors.gps_accuracy_m)):
            acc = float(factors.gps_accuracy_m)
            if acc > 15.0:
                c_gps *= 0.65
            elif acc > 8.0:
                c_gps *= 0.85

        # 6. Historical Observations [0.0, 1.0]
        hist = factors.historical_observations if _is_valid_nonneg(factors.historical_observations) else 0
        c_history = (1.0 - math.exp(-0.5 * float(hist))) if float(hist) > 0 else 0.0

        components = {
            "yolo": round(self.weights["yolo"] * c_yolo * 100.0, 2),
            "track_stability": round(self.weights["track_stability"] * c_track * 100.0, 2),
            "temporal_persistence": round(self.weights["temporal_persistence"] * c_temporal * 100.0, 2),
            "road_mask": round(self.weights["road_mask"] * c_road * 100.0, 2),
            "gps": round(self.weights["gps"] * c_gps * 100.0, 2),
            "historical": round(self.weights["historical"] * c_history * 100.0, 2),
        }

        raw_score = (
            self.weights["yolo"] * c_yolo
            + self.weights["track_stability"] * c_track
            + self.weights["temporal_persistence"] * c_temporal
            + self.weights["road_mask"] * c_road
            + self.weights["gps"] * c_gps
            + self.weights["historical"] * c_history
        )
        score = round(_safe_clamp(raw_score * 100.0, 0.0, 100.0), 2)

        return {
            "mode": self.mode,
            "score": score,
            "components_points": components,
            "raw_factors": {
                "yolo": round(c_yolo, 4),
                "track_stability": round(c_track, 4),
                "temporal_persistence": round(c_temporal, 4),
                "road_mask": round(c_road, 4),
                "gps": round(c_gps, 4),
                "historical": round(c_history, 4),
            },
            "used_track_fallback": used_track_fallback,
            "used_temporal_fallback": used_temporal_fallback,
        }

    def calculate_fused_score(self, factors: FusionFactors) -> float:
        """Calculate weighted score on 0 to 100 scale."""
        return float(self.calculate_breakdown(factors)["score"])

    def evaluate(self, factors: FusionFactors) -> Tuple[str, float]:
        """Evaluate factors and return (action, final_score).

        Actions:
            "REJECT": Score < reject_threshold (default 60.0)
            "HUMAN_REVIEW": reject_threshold <= Score < review_threshold (default 60.0..79.99)
            "CONFIRMED_ISSUE": Score >= review_threshold (default 80.0)
        """
        score = self.calculate_fused_score(factors)
        if score < self.reject_threshold:
            return "REJECT", score
        elif score < self.review_threshold:
            return "HUMAN_REVIEW", score
        else:
            return "CONFIRMED_ISSUE", score
