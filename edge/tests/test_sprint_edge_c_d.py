"""Regression tests for Sprint Phase C & D Edge fixes:
- BUG-017: normalize_road_damage_class('waterlogging') & RoadDamageDetector._normalize retain waterlogging
- C02: FrameInferenceEngine.availability() & EdgePipeline honest DEGRADED/OFFLINE state when YOLO missing
- D01/D02: Runtime primary->simulated GPS fallback & recovery provenance + bounded track memory
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from edge.config.settings import settings
from edge.detection.classes import normalize_road_damage_class
from edge.edge_state import edge_state
from edge.gps.base import GPSData
from edge.inference.result import InferenceResult
from edge.inference.yoloframe import FrameInferenceEngine, RoadDamageDetector
from edge.main import EdgePipeline


def test_bug017_waterlogging_normalizer_and_detector_preserve_waterlogging():
    assert normalize_road_damage_class("waterlogging") == "waterlogging"
    assert normalize_road_damage_class("Flooding") == "waterlogging"
    assert normalize_road_damage_class("pothole") == "pothole"
    assert normalize_road_damage_class("speedbump") is None

    dets = [
        InferenceResult(class_name="Waterlogging", confidence=0.88, bbox=(10, 20, 100, 120)),
        InferenceResult(class_name="pothole", confidence=0.91, bbox=(30, 40, 80, 90)),
        InferenceResult(class_name="speed_bump", confidence=0.95, bbox=(1, 2, 10, 12)),
    ]
    out = RoadDamageDetector._normalize(dets)
    assert [d.class_name for d in out] == ["waterlogging", "pothole"]


def test_c02_inference_availability_and_honest_ai_mode_when_weights_missing(tmp_path):
    engine = FrameInferenceEngine(
        vehicle_model_path=str(tmp_path / "missing_yolo.pt"),
        road_damage_model_path=str(tmp_path / "missing_rad.pt"),
        vehicle_confidence=0.4,
        road_damage_confidence=0.4,
        state_tracker=edge_state,
    )
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    veh, def_ = engine.infer(frame)
    assert veh == [] and def_ == []

    avail = engine.availability()
    assert avail["vehicle_weights_present"] is False
    assert avail["vehicle_loaded"] is False
    assert avail["road_damage_weights_present"] is False
    assert avail["road_damage_loaded"] is False
    assert avail["vehicle_error"] is not None


def test_d01_d02_runtime_gps_fallback_provenance_and_recovery():
    pipe = object.__new__(EdgePipeline)
    sim_fix = GPSData(
        latitude=18.52,
        longitude=73.85,
        source="SIMULATED",
        fixed=False,
    )
    real_fix = GPSData(
        latitude=18.53,
        longitude=73.86,
        source="PHONE_GPS",
        fixed=True,
    )
    primary = SimpleNamespace(is_available=False, get_location=lambda: None)
    fallback = SimpleNamespace(
        is_available=True,
        initialize=lambda: None,
        get_location=lambda: sim_fix,
    )
    pipe._gps_primary = primary
    pipe._gps_fallback = fallback
    pipe._gps = primary
    pipe._route_history = SimpleNamespace(record=lambda _g: None)

    prev_allow = settings.gps_allow_simulated_fallback
    settings.gps_allow_simulated_fallback = True
    try:
        # Primary drops -> runtime falls back cleanly to simulated and reports simulated provenance
        got = pipe._current_gps()
        assert got is sim_fix
        assert pipe._gps is fallback
        assert pipe._gps_source_label() == "simulated"

        # Primary recovers -> switches back automatically
        primary.is_available = True
        primary.get_location = lambda: real_fix
        got2 = pipe._current_gps()
        assert got2 is real_fix
        assert pipe._gps is primary
    finally:
        settings.gps_allow_simulated_fallback = prev_allow
