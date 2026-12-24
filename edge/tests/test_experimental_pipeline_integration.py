"""Integration tests for opt-in time-aware TemporalValidator and IoS ContainmentSuppressor in EdgePipeline."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from edge.config.settings import Settings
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
    TemporalValidator,
)


def _gps() -> GPSData:
    return GPSData(latitude=18.5318, longitude=73.8428, speed=25.0, accuracy=4.0, fixed=True, source="NMEA")


def _det(
    cls: str,
    bbox: tuple[int, int, int, int],
    conf: float = 0.88,
    source_model: str = "models/road_damage.pt",
) -> InferenceResult:
    return InferenceResult(
        class_name=cls,
        confidence=conf,
        bbox=bbox,
        source_model=source_model,
    )


def _build_pipeline(
    *,
    mode: str = "legacy_frames",
    use_ios: bool = False,
    min_consec: int = 5,
    min_age_frames: int = 15,
    min_age_seconds: float = 0.40,
    window_seconds: float = 3.0,
) -> tuple[EdgePipeline, list]:
    pipe = EdgePipeline.__new__(EdgePipeline)
    pipe.tracker = ByteTrackEngine(iou_threshold=0.3, max_lost_frames=10)
    pipe.tracker._bytetrack_failed = True
    pipe._event_engines = {
        "FRONT": EventEngine(
            bus_id="BUS-INT",
            camera_id="FRONT",
            min_confidence=0.5,
            temporal_window=3.0,
            min_observations=2,
        )
    }
    pipe.road_segmenter = RoadSegmenter(min_overlap_ratio=0.80, enable_seg_model=False)
    pipe.area_validator = AreaValidator()
    pipe.containment_suppressor = (
        ContainmentSuppressor(ios_threshold=0.70, iou_dup_threshold=0.65) if use_ios else None
    )
    pipe.temporal_validator = TemporalValidator(
        min_consecutive_frames=min_consec,
        min_track_age_frames=min_age_frames,
        window_seconds=window_seconds,
        mode=mode,
        min_track_age_seconds=min_age_seconds,
    )
    pipe.confidence_fusion = ConfidenceFusionEngine()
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


def _gray_frame() -> np.ndarray:
    return np.full((480, 640, 3), 100, dtype=np.uint8)


def test_01_legacy_default_mode_both_features_disabled():
    pipe, queued = _build_pipeline(mode="legacy_frames", use_ios=False)
    src = SimpleNamespace(read=lambda: (True, _gray_frame()))
    pipe.inference = SimpleNamespace(infer=lambda _f: ([], [_det("pothole", (240, 300, 380, 420), conf=0.88)]))

    # At 12 FPS, 10 frames (0.75s) must NOT confirm in legacy 5/15 mode
    for i in range(10):
        pipe._process_frame(src, "FRONT", frame_timestamp=100.0 + i / 12.0)
    assert len(queued) == 0

    # Reaching frame 15 confirms exactly one event with legacy metadata
    for i in range(10, 15):
        pipe._process_frame(src, "FRONT", frame_timestamp=100.0 + i / 12.0)
    assert len(queued) == 1
    assert queued[0].metadata["temporal_mode"] == "legacy_frames"
    assert queued[0].metadata["track_age_frames"] == 15
    assert pipe._suppressed_nested_total == 0


def test_02_time_aware_mode_retains_low_fps_genuine_pothole():
    pipe, queued = _build_pipeline(mode="time_aware", use_ios=False, min_age_seconds=0.40)
    src = SimpleNamespace(read=lambda: (True, _gray_frame()))
    pipe.inference = SimpleNamespace(infer=lambda _f: ([], [_det("pothole", (240, 300, 380, 420), conf=0.88)]))

    # 7 frames @ 12 FPS = 0.50 s elapsed -> confirms on frame 6 (0.417 s)
    for i in range(7):
        pipe._process_frame(src, "FRONT", frame_timestamp=200.0 + i / 12.0)
    assert len(queued) == 1
    ev = queued[0]
    assert ev.event_type == "POTHOLE"
    assert ev.metadata["temporal_mode"] == "time_aware"
    assert ev.metadata["track_age_frames"] == 6
    assert ev.metadata["track_age_seconds"] >= 0.40
    assert ev.metadata["disappearance_gaps"] == 0


def test_03_ios_suppression_only_blocks_nested_subbox_tracks():
    pipe, queued = _build_pipeline(mode="legacy_frames", use_ios=True)
    src = SimpleNamespace(read=lambda: (True, _gray_frame()))
    outer = (200, 290, 420, 440)
    inner = (250, 310, 410, 425)  # Nested inside outer; IoS ~ 1.0, IoU ~ 0.56
    pipe.inference = SimpleNamespace(
        infer=lambda _f: ([], [_det("pothole", outer, conf=0.89), _det("pothole", inner, conf=0.55)])
    )
    for i in range(16):
        pipe._process_frame(src, "FRONT", frame_timestamp=300.0 + i * 0.04)

    assert len(queued) == 1
    assert pipe._suppressed_nested_total == 16
    assert len(pipe.tracker.active_tracks) == 1  # No competing inner track spawned


def test_04_both_experimental_features_enabled_and_json_serializable():
    pipe, queued = _build_pipeline(mode="time_aware", use_ios=True, min_age_seconds=0.40)
    src = SimpleNamespace(read=lambda: (True, _gray_frame()))
    outer = (200, 290, 420, 440)
    inner = (260, 320, 405, 420)
    pipe.inference = SimpleNamespace(
        infer=lambda _f: ([], [_det("pothole", outer, conf=0.90), _det("pothole", inner, conf=0.52)])
    )
    for i in range(8):
        pipe._process_frame(src, "FRONT", frame_timestamp=400.0 + i / 12.0)

    assert len(queued) == 1
    assert pipe._suppressed_nested_total == 8
    payload = queued[0].to_dict()
    encoded = json.dumps(payload, default=str)
    assert "POTHOLE" in encoded
    assert queued[0].latitude == 18.5318
    assert queued[0].longitude == 73.8428
    assert queued[0].metadata["track_id"] == 1
    assert queued[0].metadata["temporal_mode"] == "time_aware"


def test_05_empty_detection_frames_safe():
    pipe, queued = _build_pipeline(mode="time_aware", use_ios=True)
    src = SimpleNamespace(read=lambda: (True, _gray_frame()))
    pipe.inference = SimpleNamespace(infer=lambda _f: ([], []))
    for i in range(10):
        pipe._process_frame(src, "FRONT", frame_timestamp=500.0 + i * 0.1)
    assert queued == []
    assert pipe._suppressed_nested_total == 0


def test_06_multiple_simultaneous_defects_and_different_classes_preserved():
    pipe, queued = _build_pipeline(mode="time_aware", use_ios=True, min_age_seconds=0.40)
    src = SimpleNamespace(read=lambda: (True, _gray_frame()))
    # Overlapping pothole + alligator_crack (different classes MUST both survive IoS!)
    # Plus separate independent pothole on the left side.
    pipe.inference = SimpleNamespace(
        infer=lambda _f: (
            [],
            [
                _det("pothole", (140, 320, 240, 420), conf=0.90),
                _det("pothole", (360, 310, 490, 430), conf=0.91),
                _det("alligator_crack", (370, 320, 480, 420), conf=0.89),
            ],
        )
    )
    for i in range(8):
        pipe._process_frame(src, "FRONT", frame_timestamp=600.0 + i / 12.0)

    assert pipe._suppressed_nested_total == 0  # Cross-class overlap preserved
    assert len(queued) == 3
    assert {e.metadata["track_id"] for e in queued} == {1, 2, 3}


def test_07_tracking_gap_and_timestamp_reset_prevent_false_confirmation():
    pipe, queued = _build_pipeline(mode="time_aware", use_ios=True, min_age_seconds=0.40)
    src = SimpleNamespace(read=lambda: (True, _gray_frame()))

    # 3 hits -> 1 gap -> 3 hits (never reaches 5 consecutive)
    present_seq = [True, True, True, False, True, True, True]
    for i, present in enumerate(present_seq):
        dets = [_det("pothole", (240, 300, 380, 420), conf=0.90)] if present else []
        pipe.inference = SimpleNamespace(infer=lambda _f, d=dets: ([], d))
        pipe._process_frame(src, "FRONT", frame_timestamp=700.0 + i / 12.0)
    assert queued == []
    cand = pipe.temporal_validator.get_candidate(1)
    assert cand is not None and cand.disappearance_gaps == 1

    # Backwards clock jump must reset safely
    pipe.inference = SimpleNamespace(infer=lambda _f: ([], [_det("pothole", (240, 300, 380, 420), conf=0.90)]))
    pipe._process_frame(src, "FRONT", frame_timestamp=699.0)
    assert pipe.temporal_validator.last_discontinuity_detected is True
    assert queued == []


def test_08_fusion_gate_interaction_documented_for_short_time_aware_tracks():
    """Documents honestly that ConfidenceFusionEngine still uses track_age_frames/30.0."""
    pipe, queued = _build_pipeline(mode="time_aware", use_ios=False, min_age_seconds=0.40)
    src = SimpleNamespace(read=lambda: (True, _gray_frame()))
    # conf=0.67 at age_frames=6, consec=6 -> fused=58.73 < 60.0 (REJECT by legacy fusion!)
    pipe.inference = SimpleNamespace(infer=lambda _f: ([], [_det("pothole", (240, 300, 380, 420), conf=0.67)]))
    for i in range(6):
        pipe._process_frame(src, "FRONT", frame_timestamp=800.0 + i / 12.0)
    assert pipe.temporal_validator.get_candidate(1).is_confirmed is True
    assert len(queued) == 0  # Dropped downstream by frame-based ConfidenceFusionEngine


def test_09_invalid_settings_combinations_raise_validation_error():
    with pytest.raises(ValidationError):
        Settings(temporal_validator_mode="invalid_mode")
    with pytest.raises(ValidationError):
        Settings(temporal_min_track_age_seconds=5.0, temporal_window_seconds=3.0)
    with pytest.raises(ValidationError):
        Settings(nested_suppression_ios_threshold=0.0)
    with pytest.raises(ValidationError):
        Settings(nested_suppression_iou_dup_threshold=1.5)
    with pytest.raises(ValidationError):
        Settings(temporal_min_consecutive_frames=0)
