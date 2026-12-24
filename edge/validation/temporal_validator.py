"""Temporal Validation Engine for UrbanSense AI.

Enforces physical defect persistence across consecutive video frames to prevent
momentary visual artifacts (camera lens glare, fluttering shadows, dynamic vehicle reflections)
from generating false-positive road defect issues.

Modes:
    - ``"legacy_frames"`` (default — preserves exact existing production behavior):
        Confirms when ``consecutive_frames >= min_consecutive_frames``,
        ``track_age_frames >= min_track_age_frames``, and ``age_sec <= window_seconds``.
    - ``"time_aware"`` (opt-in FPS-aware elapsed-time mode):
        Confirms when ``consecutive_frames >= min_consecutive_frames``,
        ``min_track_age_seconds <= age_sec <= window_seconds``.
        Handles varying FPS (12 / 25 / 30 FPS), irregular frame intervals,
        tracking gaps, and backwards/forward timestamp discontinuities safely.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from edge.inference.result import InferenceResult
from edge.utils.logger import log

VALID_MODES = ("legacy_frames", "time_aware")


@dataclass
class TemporalCandidate:
    """State record for a temporally tracked road defect candidate."""

    track_id: int
    class_name: str
    first_seen: float
    last_seen: float
    frame_count: int = 1
    consecutive_frames: int = 1
    confidence_history: List[float] = field(default_factory=list)
    road_overlap_history: List[float] = field(default_factory=list)
    trajectory: List[Tuple[int, int]] = field(default_factory=list)
    last_bbox: Tuple[int, int, int, int] = (0, 0, 0, 0)
    source_model: str = "road_damage"
    is_confirmed: bool = False
    first_frame_idx: int = 0
    last_frame_idx: int = 0
    disappearance_gaps: int = 0
    timestamp_resets: int = 0
    mode: str = "legacy_frames"
    consecutive_first_seen: Optional[float] = None

    @property
    def consecutive_duration_seconds(self) -> float:
        base = self.first_seen if self.consecutive_first_seen is None else self.consecutive_first_seen
        return max(0.0, self.last_seen - base)

    @property
    def average_confidence(self) -> float:
        if not self.confidence_history:
            return 0.0
        return float(sum(self.confidence_history) / len(self.confidence_history))

    @property
    def average_road_overlap(self) -> float:
        if not self.road_overlap_history:
            return 1.0
        return float(sum(self.road_overlap_history) / len(self.road_overlap_history))

    @property
    def track_age_seconds(self) -> float:
        return max(0.0, self.last_seen - self.first_seen)

    @property
    def track_age_frames(self) -> int:
        return max(1, self.last_frame_idx - self.first_frame_idx + 1)


class TemporalValidator:
    """Manages active temporal defect candidates and enforces persistence thresholds."""

    def __init__(
        self,
        min_consecutive_frames: int = 5,
        min_track_age_frames: int = 15,
        window_seconds: float = 3.0,
        purge_timeout_seconds: float = 4.0,
        *,
        mode: str = "legacy_frames",
        min_track_age_seconds: float = 0.40,
        max_frame_gap_seconds: float = 0.35,
        max_timestamp_jump_seconds: float = 60.0,
    ) -> None:
        if mode not in VALID_MODES:
            raise ValueError(f"Unsupported TemporalValidator mode={mode!r}; expected one of {VALID_MODES}")
        if min_consecutive_frames < 1:
            raise ValueError("min_consecutive_frames must be >= 1")
        if min_track_age_frames < 1:
            raise ValueError("min_track_age_frames must be >= 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be > 0")
        if min_track_age_seconds < 0:
            raise ValueError("min_track_age_seconds must be >= 0")
        if max_frame_gap_seconds <= 0:
            raise ValueError("max_frame_gap_seconds must be > 0")
        if max_timestamp_jump_seconds <= 0:
            raise ValueError("max_timestamp_jump_seconds must be > 0")

        self.mode = mode
        self.min_consecutive_frames = min_consecutive_frames
        self.min_track_age_frames = min_track_age_frames
        self.min_track_age_seconds = min_track_age_seconds
        self.max_frame_gap_seconds = max_frame_gap_seconds
        self.max_timestamp_jump_seconds = max_timestamp_jump_seconds
        self.window_seconds = window_seconds
        self.purge_timeout_seconds = purge_timeout_seconds
        # track_id -> TemporalCandidate
        self._candidates: Dict[int, TemporalCandidate] = {}
        self._current_frame_idx = 0
        self._last_timestamp: Optional[float] = None
        self.last_discontinuity_detected: bool = False

    def reset(self) -> None:
        """Clear all candidate tracks and timestamp state."""
        self._candidates.clear()
        self._current_frame_idx = 0
        self._last_timestamp = None
        self.last_discontinuity_detected = False

    def update_frame(
        self,
        detections: List[InferenceResult],
        road_overlap_ratios: Dict[int, float],
        timestamp: Optional[float] = None,
    ) -> List[TemporalCandidate]:
        """Process detections for the current video frame.

        Returns a list of TemporalCandidates that satisfy persistence and stability
        thresholds in this frame.
        """
        raw_now = time.time() if timestamp is None else float(timestamp)
        if not math.isfinite(raw_now):
            self.last_discontinuity_detected = True
            return []
        now = raw_now

        # Detect global backwards or massive forward timestamp discontinuities.
        self.last_discontinuity_detected = False
        if self._last_timestamp is not None:
            global_dt = now - self._last_timestamp
            if global_dt < 0.0 or global_dt > self.max_timestamp_jump_seconds:
                self.last_discontinuity_detected = True
                log.debug(
                    "TemporalValidator timestamp discontinuity detected (dt=%.3fs) — resetting active candidates",
                    global_dt,
                )
                self._candidates.clear()
        self._last_timestamp = now

        self._current_frame_idx += 1
        confirmed_in_frame: List[TemporalCandidate] = []

        for det in detections:
            if det is None or det.track_id is None:
                continue
            if not math.isfinite(det.confidence):
                continue

            tid = det.track_id
            overlap = road_overlap_ratios.get(tid, 1.0)

            if tid not in self._candidates:
                cand = TemporalCandidate(
                    track_id=tid,
                    class_name=det.class_name,
                    first_seen=now,
                    last_seen=now,
                    frame_count=1,
                    consecutive_frames=1,
                    confidence_history=[det.confidence],
                    road_overlap_history=[overlap],
                    trajectory=[det.center],
                    last_bbox=det.bbox,
                    source_model=det.source_model,
                    first_frame_idx=self._current_frame_idx,
                    last_frame_idx=self._current_frame_idx,
                    mode=self.mode,
                    consecutive_first_seen=now,
                )
                self._candidates[tid] = cand
            else:
                cand = self._candidates[tid]
                dt = now - cand.last_seen
                frame_gap = self._current_frame_idx - cand.last_frame_idx
                if dt < 0.0 or dt > self.max_timestamp_jump_seconds:
                    # Per-candidate clock reset — do not treat discontinuity as persistence.
                    cand.first_seen = now
                    cand.last_seen = now
                    cand.first_frame_idx = self._current_frame_idx
                    cand.last_frame_idx = self._current_frame_idx
                    cand.frame_count = 1
                    cand.consecutive_frames = 1
                    cand.consecutive_first_seen = now
                    cand.timestamp_resets += 1
                    cand.confidence_history = [det.confidence]
                    cand.road_overlap_history = [overlap]
                    cand.trajectory = [det.center]
                    cand.last_bbox = det.bbox
                else:
                    if frame_gap > 1:
                        cand.disappearance_gaps += 1
                    if dt <= self.max_frame_gap_seconds and frame_gap == 1:
                        cand.consecutive_frames += 1
                    elif self.mode == "legacy_frames" and dt <= self.max_frame_gap_seconds:
                        # Preserve legacy behavior exactly when frame_gap > 1 but dt <= 0.35s
                        cand.consecutive_frames += 1
                    else:
                        cand.consecutive_frames = 1  # Reset streak across gap or irregular interval
                        cand.consecutive_first_seen = now

                    cand.last_seen = now
                    cand.frame_count += 1
                    cand.last_frame_idx = self._current_frame_idx
                    cand.confidence_history.append(det.confidence)
                    cand.road_overlap_history.append(overlap)
                    cand.trajectory.append(det.center)
                    cand.last_bbox = det.bbox

            age_sec = cand.track_age_seconds
            age_frames = cand.track_age_frames

            if self.mode == "time_aware":
                meets_age = age_sec >= self.min_track_age_seconds
            else:
                meets_age = age_frames >= self.min_track_age_frames

            if (
                cand.consecutive_frames >= self.min_consecutive_frames
                and meets_age
                and age_sec <= self.window_seconds
            ):
                if not cand.is_confirmed:
                    cand.is_confirmed = True
                    confirmed_in_frame.append(cand)
                    log.debug(
                        "Temporal candidate CONFIRMED [%s]: track_id=%d class=%s age_frames=%d age_s=%.3f consecutive=%d avg_conf=%.2f",
                        self.mode,
                        tid,
                        cand.class_name,
                        age_frames,
                        age_sec,
                        cand.consecutive_frames,
                        cand.average_confidence,
                    )

        self._purge_stale(now)
        return confirmed_in_frame

    def _purge_stale(self, now: float) -> None:
        """Remove tracks that disappeared before meeting criteria or timed out."""
        expired = [
            tid
            for tid, cand in self._candidates.items()
            if (now - cand.last_seen) > self.purge_timeout_seconds
        ]
        for tid in expired:
            del self._candidates[tid]

    def get_candidate(self, track_id: int) -> Optional[TemporalCandidate]:
        return self._candidates.get(track_id)
