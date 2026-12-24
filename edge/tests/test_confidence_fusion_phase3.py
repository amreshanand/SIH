"""Phase 3 tests for opt-in time-aware ConfidenceFusionEngine and 4-way Edge integration matrix."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from edge.config.settings import Settings, settings
from edge.events.engine import EventEngine
from edge.gps.base import GPSData
from edge.inference.result import InferenceResult
from edge.main import EdgePipeline
from edge.segmentation.road_segmenter import RoadSegmenter
from edge.tracking.bytetrack_engine import ByteTrackEngine
from edge.validation import (
    AreaValidator,
    ConfidenceFusionEngine,
    ContainmentSuppressor,
    FusionFactors,
    TemporalValidator,
)


def _gps() -> GPSData:
    return GPSData(latitude=18.5318, longitude=73.8428, speed=25.0, accuracy=4.0, fixed=True, source="NMEA")


def _det(cls: str, bbox: tuple[int, int, int, int], conf: float = 0.85) -> InferenceResult:
    return InferenceResult(class_name=cls, confidence=conf, bbox=bbox, source_model="models/road_damage.pt")


def _gray() -> np.ndarray:
    return np.full((480, 640, 3), 100, dtype=np.uint8)


def _build_pipe(tv_mode: str, fusion_mode: str, *, use_ios: bool = False) -> tuple[EdgePipeline, list]:
    pipe = EdgePipeline.__new__(EdgePipeline)
    pipe.tracker = ByteTrackEngine(iou_threshold=0.3, max_lost_frames=10)
    pipe.tracker._bytetrack_failed = True
    pipe._event_engines = {
        "FRONT": EventEngine(
            bus_id="BUS-P3",
            camera_id="FRONT",
            min_confidence=0.5,
            temporal_window=3.0,
            min_observations=2,
        )
    }
    pipe.road_segmenter = RoadSegmenter(min_overlap_ratio=0.80, enable_seg_model=False)
    pipe.area_validator = AreaValidator()
    pipe.containment_suppressor = ContainmentSuppressor() if use_ios else None
    pipe.temporal_validator = TemporalValidator(
        min_consecutive_frames=5,
        min_track_age_frames=15,
        window_seconds=3.0,
        mode=tv_mode,
        min_track_age_seconds=0.40,
    )
    pipe.confidence_fusion = ConfidenceFusionEngine(mode=fusion_mode)
    pipe._suppressed_nested_total = 0
    pipe._suppressed_dup_total = 0
    pipe._suppressed_invalid_total = 0
    pipe._frame_count = 0
    pipe._total_frames = 0
    pipe._fps_time = 0.0
    pipe._fps = 0.0
    pipe._inference_latency_ms = 5.0
    pipe._tracking_latency_ms = 1.0
    pipe._frame_latency_ms = 6.0
    pipe._vehicle_counts = {}
    pipe._unique_vehicles = {}
    pipe._track_motion = {}
    pipe._last_pedestrian_risk = 0.0
    pipe._last_rash_driving = 0.0
    pipe._current_gps = lambda: _gps()
    pipe._publish_frame = lambda _f: None
    queued: list = []
    pipe._queue_event = lambda ev, _f, _d: queued.append(ev)
    return pipe, queued


# ---------------------------------------------------------------------------
# 1. Exact legacy defaults & formula parity
# ---------------------------------------------------------------------------


def test_defaults_preserve_legacy_production_behavior():
    assert settings.confidence_fusion_mode == "legacy_frames"
    assert settings.confidence_fusion_reject_threshold == 60.0
    assert settings.confidence_fusion_review_threshold == 80.0
    eng = ConfidenceFusionEngine()
    assert eng.mode == "legacy_frames"


def test_legacy_exact_formula_and_frame_rate_penalty():
    eng = ConfidenceFusionEngine(mode="legacy_frames")
    # 12 FPS, 0.50 s elapsed = 6 frames -> c_track=6/30=0.20, c_temp=6/10=0.60
    f_12 = FusionFactors(0.67, 6, 6, 1.0, 25.0, 4.0, 1, track_age_seconds=0.50, consecutive_duration_seconds=0.50)
    # 30 FPS, 0.50 s elapsed = 15 frames -> c_track=15/30=0.50, c_temp=1.0
    f_30 = FusionFactors(0.67, 15, 15, 1.0, 25.0, 4.0, 1, track_age_seconds=0.50, consecutive_duration_seconds=0.50)
    s_12 = eng.calculate_fused_score(f_12)
    s_30 = eng.calculate_fused_score(f_30)
    assert s_12 == pytest.approx(58.73, abs=0.05)
    assert s_30 == pytest.approx(70.73, abs=0.05)
    assert s_30 > s_12  # Legacy heavily penalizes 12 FPS for the exact same physical duration!


# ---------------------------------------------------------------------------
# 2. Time-aware FPS invariance (12 / 25 / 30 FPS)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fps", [12.0, 25.0, 30.0])
def test_time_aware_gives_identical_score_for_equal_elapsed_duration(fps: float):
    eng = ConfidenceFusionEngine(mode="time_aware")
    frames = int(round(0.50 * fps))
    factors = FusionFactors(
        yolo_confidence=0.67,
        track_age_frames=frames,
        consecutive_frames=frames,
        road_mask_overlap=1.0,
        gps_speed_kmh=25.0,
        gps_accuracy_m=4.0,
        historical_observations=1,
        track_age_seconds=0.50,
        consecutive_duration_seconds=0.50,
    )
    bd = eng.calculate_breakdown(factors)
    assert bd["used_track_fallback"] is False
    assert bd["used_temporal_fallback"] is False
    # 0.40*0.67 + 0.20*0.50 + 0.15*1.0 + 0.10*1.0 + 0.05*1.0 + 0.10*(1-exp(-0.5)) = 70.73
    assert bd["score"] == pytest.approx(70.73, abs=0.05)


def test_short_lived_candidate_vs_long_candidate_time_aware():
    eng = ConfidenceFusionEngine(mode="time_aware")
    short = FusionFactors(0.60, 3, 3, 1.0, 25.0, 4.0, 0, track_age_seconds=0.16, consecutive_duration_seconds=0.16)
    long = FusionFactors(0.60, 12, 12, 1.0, 25.0, 4.0, 0, track_age_seconds=1.00, consecutive_duration_seconds=1.00)
    assert eng.calculate_fused_score(long) > eng.calculate_fused_score(short)


# ---------------------------------------------------------------------------
# 3. Edge cases: gaps, irregular timestamps, zero, NaN/Inf, fallback, bounds
# ---------------------------------------------------------------------------


def test_consecutive_duration_resets_across_gap_and_clock_jump():
    tv = TemporalValidator(min_consecutive_frames=3, mode="time_aware", min_track_age_seconds=0.20)
    # 0.0 -> 0.1 -> 0.2 -> GAP -> 0.7 -> 0.8 (total age=0.8s, current streak duration=0.1s!)
    for ts, present in [(0.0, True), (0.1, True), (0.2, True), (0.7, False), (0.8, True), (0.9, True)]:
        dets = [InferenceResult("pothole", 0.7, (10, 10, 90, 90), track_id=1)] if present else []
        tv.update_frame(dets, {}, timestamp=ts)
    cand = tv.get_candidate(1)
    assert cand is not None
    assert cand.first_seen == 0.0
    assert cand.consecutive_duration_seconds == pytest.approx(0.1, abs=1e-6)
    assert cand.track_age_seconds == pytest.approx(0.9, abs=1e-6)

    # Backwards clock jump resets both timestamps cleanly
    tv.update_frame([InferenceResult("pothole", 0.7, (10, 10, 90, 90), track_id=1)], {}, timestamp=0.5)
    assert tv.get_candidate(1).consecutive_duration_seconds == 0.0


def test_missing_time_metadata_falls_back_cleanly_to_frames():
    eng = ConfidenceFusionEngine(mode="time_aware")
    f = FusionFactors(0.70, 15, 5, 1.0, 25.0, 4.0, 1)  # both seconds fields None
    bd = eng.calculate_breakdown(f)
    assert bd["used_track_fallback"] is True
    assert bd["used_temporal_fallback"] is True
    assert bd["score"] == ConfidenceFusionEngine(mode="legacy_frames").calculate_fused_score(f)


def test_nan_and_inf_inputs_never_inflate_to_one():
    eng = ConfidenceFusionEngine(mode="time_aware")
    f = FusionFactors(
        yolo_confidence=math.nan,
        track_age_frames=-5,
        consecutive_frames=1,
        road_mask_overlap=math.inf,
        gps_speed_kmh=math.nan,
        gps_accuracy_m=math.inf,
        historical_observations=-2,
        track_age_seconds=math.nan,
        consecutive_duration_seconds=math.inf,
    )
    bd = eng.calculate_breakdown(f)
    assert bd["raw_factors"]["yolo"] == 0.0
    assert bd["raw_factors"]["road_mask"] == 0.0
    assert bd["raw_factors"]["track_stability"] == 0.0
    assert bd["used_track_fallback"] is True
    assert bd["used_temporal_fallback"] is True
    # Invalid consecutive_duration_seconds=inf falls back cleanly to consecutive_frames/10 = 0.1 (never 1.0!)
    assert bd["raw_factors"]["temporal_persistence"] == 0.1
    assert 0.0 <= bd["score"] <= 100.0
    assert math.isfinite(bd["score"])


def test_threshold_boundaries():
    eng = ConfidenceFusionEngine(reject_threshold=60.0, review_threshold=80.0)
    # Build helper returning exact scores via direct mock
    eng.calculate_fused_score = lambda _f: 59.99  # type: ignore[method-assign]
    assert eng.evaluate(FusionFactors(0.5, 1, 1, 1.0))[0] == "REJECT"
    eng.calculate_fused_score = lambda _f: 60.00  # type: ignore[method-assign]
    assert eng.evaluate(FusionFactors(0.5, 1, 1, 1.0))[0] == "HUMAN_REVIEW"
    eng.calculate_fused_score = lambda _f: 79.99  # type: ignore[method-assign]
    assert eng.evaluate(FusionFactors(0.5, 1, 1, 1.0))[0] == "HUMAN_REVIEW"
    eng.calculate_fused_score = lambda _f: 80.00  # type: ignore[method-assign]
    assert eng.evaluate(FusionFactors(0.5, 1, 1, 1.0))[0] == "CONFIRMED_ISSUE"


def test_invalid_fusion_settings_and_constructor_rejected():
    with pytest.raises(ValueError):
        ConfidenceFusionEngine(mode="bad")
    with pytest.raises(ValueError):
        ConfidenceFusionEngine(reject_threshold=85.0, review_threshold=80.0)
    with pytest.raises(ValueError):
        ConfidenceFusionEngine(track_age_saturation_seconds=0.0)
    with pytest.raises(ValidationError):
        Settings(confidence_fusion_mode="bad")
    with pytest.raises(ValidationError):
        Settings(confidence_fusion_reject_threshold=90.0, confidence_fusion_review_threshold=70.0)
    with pytest.raises(ValidationError):
        Settings(confidence_fusion_consecutive_saturation_seconds=-1.0)


# ---------------------------------------------------------------------------
# 4. Full 4-way EdgePipeline integration matrix @ 12 FPS (conf=0.67 pothole)
# ---------------------------------------------------------------------------


def test_four_way_integration_matrix_at_12fps():
    src = SimpleNamespace(read=lambda: (True, _gray()))
    # Genuine 12 FPS pothole visible for 7 frames (0.50 s) at conf=0.67
    configs = [
        ("legacy_frames", "legacy_frames", 0, None),   # 1. TV drops (needs 15f)
        ("time_aware", "legacy_frames", 0, None),      # 2. TV confirms f=6, legacy fusion REJECTS (58.73 < 60)
        ("legacy_frames", "time_aware", 0, None),      # 3. TV drops (needs 15f)
        ("time_aware", "time_aware", 1, "time_aware"), # 4. TV confirms f=6, time_aware fusion PASSES (~69.07 >= 60)!
    ]
    for tv_m, fu_m, expected_ev, expected_fm in configs:
        pipe, queued = _build_pipe(tv_m, fu_m)
        pipe.inference = SimpleNamespace(infer=lambda _f: ([], [_det("pothole", (240, 300, 380, 420), conf=0.67)]))
        for i in range(7):
            pipe._process_frame(src, "FRONT", frame_timestamp=1000.0 + i / 12.0)
        assert len(queued) == expected_ev, f"Mismatch for TV={tv_m}, FUSION={fu_m}: got {len(queued)}"
        if expected_ev == 1:
            ev = queued[0]
            assert ev.metadata["fusion_mode"] == expected_fm
            assert ev.metadata["temporal_mode"] == "time_aware"
            assert 0.0 <= ev.metadata["fused_score"] <= 100.0
            payload = json.dumps(ev.to_dict(), default=str)
            assert "POTHOLE" in payload
