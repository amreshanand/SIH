"""Regression tests for TASK-P0-05 (BUG-002 & BUG-010).

Covers:
1. Confirmed temporal track emits exactly one Event via EventEngine.
2. Unconfirmed / short-lived detections do not emit premature events.
3. Cooldown & validation deduplication prevent duplicate events for the same track.
4. Independent confirmed tracks of the same class emit separate events.
5. Direct non-TemporalValidator EventEngine callers retain min_observations behavior.
6. ByteTrackEngine persists internal track IDs across consecutive frames.
7. Cross-class overlapping boxes never inherit existing track IDs (IoU + ByteTrack).
8. Multiple simultaneous objects receive distinct identities.
9. Track expiry prunes lost tracks & stale ByteTrack mappings without dropping active ones.
10. Tracker reset clears all tracks, cumulative counts, and ByteTrack ID mappings.
11. Fallback pure-IoU tracker remains fully functional without bytetrack package.
12. EdgePipeline._process_frame() wires tracker -> TemporalValidator -> EventEngine cleanly.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import numpy as np

from edge.events.engine import EventEngine
from edge.gps.base import GPSData
from edge.inference.result import InferenceResult
from edge.tracking.bytetrack_engine import ByteTrackEngine
from edge.validation.temporal_validator import TemporalValidator


class _FakeBTTrack:
    def __init__(self, track_id: int, bbox: tuple[int, int, int, int]) -> None:
        self.track_id = track_id
        x1, y1, x2, y2 = bbox
        self.tlwh = [float(x1), float(y1), float(x2 - x1), float(y2 - y1)]


class _FakeByteTracker:
    def __init__(self, script: list[list[tuple[int, tuple[int, int, int, int]]]]) -> None:
        self._script = script
        self.calls = 0
        self.reset_called = False

    def update(self, dets_np, img_info, img_size):
        idx = self.calls
        self.calls += 1
        if idx >= len(self._script):
            return []
        return [_FakeBTTrack(bt_id, bbox) for bt_id, bbox in self._script[idx]]

    def reset(self) -> None:
        self.reset_called = True
        self.calls = 0


def _det(
    class_name: str,
    bbox: tuple[int, int, int, int],
    conf: float = 0.85,
    track_id: int | None = None,
    source_model: str = "models/road_damage.pt",
) -> InferenceResult:
    return InferenceResult(
        class_name=class_name,
        confidence=conf,
        bbox=bbox,
        track_id=track_id,
        source_model=source_model,
    )


def _gps() -> GPSData:
    return GPSData(latitude=18.5318, longitude=73.8428, fixed=True, source="NMEA")


# ---------------------------------------------------------------------------
# BUG-002: TemporalValidator -> EventEngine
# ---------------------------------------------------------------------------


def test_01_confirmed_track_emits_single_event():
    tv = TemporalValidator(min_consecutive_frames=5, min_track_age_frames=15, window_seconds=3.0)
    ee = EventEngine(bus_id="BUS-01", camera_id="FRONT", min_confidence=0.5, temporal_window=3.0, min_observations=2)
    gps = _gps()
    t0 = 1_700_000_000.0

    confirmed_events = []
    for frame_idx in range(15):
        det = _det("pothole", (200, 300, 340, 400), conf=0.86, track_id=1)
        confirmed = tv.update_frame([det], {1: 0.92}, timestamp=t0 + frame_idx * 0.1)
        if frame_idx < 14:
            assert confirmed == []
        for cand in confirmed:
            ev = ee.process_detection(
                det,
                gps,
                temporally_confirmed=True,
                observation_count=cand.frame_count,
                confirmed_confidence=cand.average_confidence,
                timestamp=t0 + frame_idx * 0.1,
            )
            if ev is not None:
                confirmed_events.append(ev)

    assert len(confirmed_events) == 1
    ev = confirmed_events[0]
    assert ev.event_type == "POTHOLE"
    assert ev.metadata["track_id"] == 1
    assert ev.metadata["observations"] == 15
    assert ev.severity == "CRITICAL"  # base HIGH + 1 for obs >= 4


def test_02_unconfirmed_detection_produces_no_premature_event():
    tv = TemporalValidator(min_consecutive_frames=5, min_track_age_frames=15, window_seconds=3.0)
    ee = EventEngine(bus_id="BUS-01", camera_id="FRONT", min_confidence=0.5, temporal_window=3.0, min_observations=2)
    gps = _gps()
    t0 = 1_700_000_000.0

    # Short-lived detection only seen for 6 frames (< min_track_age_frames=15)
    for frame_idx in range(6):
        det = _det("pothole", (200, 300, 340, 400), conf=0.90, track_id=9)
        confirmed = tv.update_frame([det], {9: 0.95}, timestamp=t0 + frame_idx * 0.1)
        assert confirmed == []

    # Direct single unconfirmed call to EventEngine(min_observations=2) also emits nothing
    single_det = _det("pothole", (200, 300, 340, 400), conf=0.90, track_id=9)
    assert ee.process_detection(single_det, gps, timestamp=t0 + 0.6) is None


def test_03_cooldown_and_validation_prevent_duplicate_events_for_same_track():
    tv = TemporalValidator(min_consecutive_frames=5, min_track_age_frames=15, window_seconds=3.0)
    ee = EventEngine(bus_id="BUS-01", camera_id="FRONT", min_confidence=0.5, temporal_window=3.0, min_observations=2)
    gps = _gps()
    t0 = 1_700_000_000.0

    emitted = []
    for frame_idx in range(25):
        ts = t0 + frame_idx * 0.08
        det = _det("pothole", (200, 300, 340, 400), conf=0.87, track_id=4)
        confirmed = tv.update_frame([det], {4: 0.90}, timestamp=ts)
        for cand in confirmed:
            ev = ee.process_detection(
                det,
                gps,
                temporally_confirmed=True,
                observation_count=cand.frame_count,
                confirmed_confidence=cand.average_confidence,
                timestamp=ts,
            )
            if ev is not None:
                emitted.append(ev)

    assert len(emitted) == 1

    # Even if a caller replays the same confirmed track_id inside temporal_window, cooldown blocks it
    for extra in range(3):
        replay = _det("pothole", (205, 302, 345, 402), conf=0.89, track_id=4)
        assert (
            ee.process_detection(
                replay,
                gps,
                temporally_confirmed=True,
                observation_count=20 + extra,
                timestamp=t0 + 2.1 + extra * 0.1,
            )
            is None
        )


def test_04_independent_confirmed_tracks_emit_separate_events():
    tv = TemporalValidator(min_consecutive_frames=5, min_track_age_frames=15, window_seconds=3.0)
    ee = EventEngine(bus_id="BUS-01", camera_id="FRONT", min_confidence=0.5, temporal_window=3.0, min_observations=2)
    gps = _gps()
    t0 = 1_700_000_000.0

    emitted = []
    for frame_idx in range(15):
        ts = t0 + frame_idx * 0.1
        d1 = _det("pothole", (100, 300, 180, 370), conf=0.85, track_id=11)
        d2 = _det("pothole", (420, 300, 500, 370), conf=0.84, track_id=12)
        confirmed = tv.update_frame([d1, d2], {11: 0.9, 12: 0.9}, timestamp=ts)
        for cand in confirmed:
            det = d1 if cand.track_id == 11 else d2
            ev = ee.process_detection(
                det,
                gps,
                temporally_confirmed=True,
                observation_count=cand.frame_count,
                confirmed_confidence=cand.average_confidence,
                timestamp=ts,
            )
            if ev is not None:
                emitted.append(ev)

    assert len(emitted) == 2
    assert {ev.metadata["track_id"] for ev in emitted} == {11, 12}


def test_05_direct_event_engine_caller_keeps_min_observations_threshold():
    ee = EventEngine(bus_id="BUS-02", camera_id="FRONT", min_confidence=0.5, temporal_window=5.0, min_observations=2)
    gps = _gps()
    t0 = 1_700_000_000.0

    # Untracked direct detections (temporally_confirmed=False) require min_observations=2
    assert ee.process_detection(_det("pothole", (10, 10, 40, 40), track_id=None), gps, timestamp=t0) is None
    ev = ee.process_detection(_det("pothole", (12, 10, 42, 40), track_id=None), gps, timestamp=t0 + 0.2)
    assert ev is not None
    assert ev.metadata["observations"] == 2
    # Subsequent detection inside cooldown window is suppressed
    assert ee.process_detection(_det("pothole", (14, 10, 44, 40), track_id=None), gps, timestamp=t0 + 0.4) is None


# ---------------------------------------------------------------------------
# BUG-010: ByteTrackEngine Persistence, Class Safety & Lifecycle
# ---------------------------------------------------------------------------


def test_06_bytetrack_identity_persists_across_consecutive_frames():
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    fake_bt = _FakeByteTracker(
        [
            [(42, (50, 50, 150, 150))],
            [(42, (52, 50, 152, 150))],
            [(42, (54, 51, 154, 151))],
            [(42, (56, 51, 156, 151))],
        ]
    )
    tracker = ByteTrackEngine(iou_threshold=0.3, max_lost_frames=5)
    tracker._bytetrack = fake_bt

    ids = []
    bboxes = [(50, 50, 150, 150), (52, 50, 152, 150), (54, 51, 154, 151), (56, 51, 156, 151)]
    for bbox in bboxes:
        out = tracker.process([_det("pothole", bbox)], frame)
        ids.append(out[0].track_id)

    assert len(set(ids)) == 1
    assert ids[0] == 1
    assert tracker.cumulative_counts == {"pothole": 1}
    assert tracker.active_tracks[1].frame_count == 4


def test_07_class_mismatch_never_inherits_track_id():
    # Part A: Pure IoU fallback path
    iou_tracker = ByteTrackEngine(iou_threshold=0.3, max_lost_frames=10)
    iou_tracker._bytetrack_failed = True
    frame = np.zeros((240, 320, 3), dtype=np.uint8)

    car_id = iou_tracker.process([_det("car", (50, 50, 150, 150))], frame)[0].track_id
    person_id = iou_tracker.process([_det("person", (52, 52, 152, 152))], frame)[0].track_id
    assert car_id == 1
    assert person_id == 2
    assert iou_tracker.active_tracks[1].class_name == "car"
    assert iou_tracker.active_tracks[2].class_name == "person"

    # Part B: ByteTrack path (even if class-agnostic BYTETracker reuses bt_id=77)
    bt_tracker = ByteTrackEngine(iou_threshold=0.3, max_lost_frames=10)
    bt_tracker._bytetrack = _FakeByteTracker(
        [
            [(77, (50, 50, 150, 150))],
            [(77, (52, 52, 152, 152))],
        ]
    )
    t_car = bt_tracker.process([_det("car", (50, 50, 150, 150))], frame)[0].track_id
    t_pothole = bt_tracker.process([_det("pothole", (52, 52, 152, 152))], frame)[0].track_id
    assert t_car == 1
    assert t_pothole == 2
    assert bt_tracker.active_tracks[1].class_name == "car"
    assert bt_tracker.active_tracks[2].class_name == "pothole"


def test_08_multiple_simultaneous_objects_get_distinct_identities():
    frame = np.zeros((300, 400, 3), dtype=np.uint8)
    tracker = ByteTrackEngine(iou_threshold=0.3, max_lost_frames=5)
    tracker._bytetrack = _FakeByteTracker(
        [
            [(10, (10, 10, 80, 80)), (20, (200, 10, 280, 90)), (30, (100, 180, 180, 260))],
            [(10, (12, 10, 82, 80)), (20, (202, 12, 282, 92)), (30, (101, 180, 181, 260))],
        ]
    )

    out1 = tracker.process(
        [_det("car", (10, 10, 80, 80)), _det("person", (200, 10, 280, 90)), _det("pothole", (100, 180, 180, 260))],
        frame,
    )
    out2 = tracker.process(
        [_det("car", (12, 10, 82, 80)), _det("person", (202, 12, 282, 92)), _det("pothole", (101, 180, 181, 260))],
        frame,
    )

    ids1 = [d.track_id for d in out1]
    ids2 = [d.track_id for d in out2]
    assert len(set(ids1)) == 3
    assert ids1 == ids2


def test_09_track_expiry_prunes_stale_mappings_without_dropping_active_tracks():
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    # max_lost_frames=3: lost frames 1 & 2 stay alive, frame 3 prunes.
    tracker = ByteTrackEngine(iou_threshold=0.3, max_lost_frames=3)
    tracker._bytetrack = _FakeByteTracker(
        [
            [(5, (20, 20, 100, 100)), (6, (180, 20, 260, 100))],  # frame 0: both active
            [(5, (22, 20, 102, 100))],  # frame 1: track 6 lost=1
            [(5, (24, 20, 104, 100))],  # frame 2: track 6 lost=2 (<3, still preserved!)
            [(5, (26, 20, 106, 100)), (6, (180, 20, 260, 100))],  # frame 3: track 6 recovers before expiry!
            [(5, (28, 20, 108, 100))],  # frame 4: track 6 lost=1
            [(5, (30, 20, 110, 100))],  # frame 5: track 6 lost=2
            [(5, (32, 20, 112, 100))],  # frame 6: track 6 lost=3 -> expired & purged
            [(5, (34, 20, 114, 100)), (6, (180, 20, 260, 100))],  # frame 7: bt_id=6 is a fresh track
        ]
    )

    f0 = tracker.process([_det("car", (20, 20, 100, 100)), _det("bus", (180, 20, 260, 100))], frame)
    car_id, bus_id = f0[0].track_id, f0[1].track_id

    tracker.process([_det("car", (22, 20, 102, 100))], frame)
    tracker.process([_det("car", (24, 20, 104, 100))], frame)
    assert bus_id in tracker.active_tracks  # Not pruned prematurely at lost=2

    f3 = tracker.process([_det("car", (26, 20, 106, 100)), _det("bus", (180, 20, 260, 100))], frame)
    assert f3[0].track_id == car_id
    assert f3[1].track_id == bus_id  # Recovered identity cleanly

    # Miss 3 full frames -> bus_id expires and mapping is cleaned up
    tracker.process([_det("car", (28, 20, 108, 100))], frame)
    tracker.process([_det("car", (30, 20, 110, 100))], frame)
    tracker.process([_det("car", (32, 20, 112, 100))], frame)
    assert bus_id not in tracker.active_tracks
    assert car_id in tracker.active_tracks

    f7 = tracker.process([_det("car", (34, 20, 114, 100)), _det("bus", (180, 20, 260, 100))], frame)
    assert f7[0].track_id == car_id
    assert f7[1].track_id != bus_id  # Stale bt_id=6 mapping did not resurrect expired bus_id
    assert tracker.active_tracks[f7[1].track_id].frame_count == 1


def test_10_tracker_reset_clears_all_state_and_mappings():
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    fake_bt = _FakeByteTracker(
        [
            [(1, (50, 50, 150, 150))],
            [(1, (50, 50, 150, 150))],
        ]
    )
    tracker = ByteTrackEngine(iou_threshold=0.3, max_lost_frames=5)
    tracker._bytetrack = fake_bt

    tracker.process([_det("car", (50, 50, 150, 150))], frame)
    tracker.process([_det("car", (50, 50, 150, 150))], frame)
    assert tracker.active_tracks[1].frame_count == 2
    assert tracker.cumulative_counts == {"car": 1}

    tracker.reset()
    assert fake_bt.reset_called is True
    assert tracker.active_tracks == {}
    assert tracker.cumulative_counts == {}

    # Reusing same bt_id=1 after reset must create a clean track without prior history/count
    out_after = tracker.process([_det("pothole", (50, 50, 150, 150))], frame)
    assert out_after[0].track_id == 1
    assert tracker.active_tracks[1].class_name == "pothole"
    assert tracker.active_tracks[1].frame_count == 1
    assert tracker.cumulative_counts == {"pothole": 1}


def test_11_fallback_iou_tracking_works_without_bytetrack():
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    tracker = ByteTrackEngine(iou_threshold=0.3, max_lost_frames=2)
    tracker._bytetrack_failed = True

    out1 = tracker.process([_det("pothole", (40, 120, 120, 180)), _det("car", (200, 100, 290, 170))], frame)
    out2 = tracker.process([_det("pothole", (42, 120, 122, 180)), _det("car", (204, 100, 294, 170))], frame)
    assert [d.track_id for d in out1] == [d.track_id for d in out2]
    assert len({d.track_id for d in out2}) == 2

    tracker.process([], frame)
    tracker.process([], frame)
    assert tracker.active_tracks == {}

    tracker.reset()
    assert tracker.cumulative_counts == {}


def test_12_edge_pipeline_process_frame_end_to_end_single_confirmed_event():
    """Verify full EdgePipeline._process_frame() wires tracking -> TemporalValidator -> EventEngine."""
    from edge.main import EdgePipeline

    pipeline = EdgePipeline.__new__(EdgePipeline)
    pipeline.tracker = ByteTrackEngine(iou_threshold=0.3, max_lost_frames=10)
    pipeline.tracker._bytetrack_failed = True
    pipeline._event_engines = {
        "FRONT": EventEngine(
            bus_id="BUS-TEST",
            camera_id="FRONT",
            min_confidence=0.5,
            temporal_window=3.0,
            min_observations=2,
        )
    }
    from edge.segmentation.road_segmenter import RoadSegmenter
    from edge.validation import AreaValidator, ConfidenceFusionEngine, TemporalValidator

    pipeline.road_segmenter = RoadSegmenter(min_overlap_ratio=0.80, enable_seg_model=False)
    pipeline.area_validator = AreaValidator()
    pipeline.temporal_validator = TemporalValidator(
        min_consecutive_frames=5,
        min_track_age_frames=15,
        window_seconds=3.0,
    )
    pipeline.confidence_fusion = ConfidenceFusionEngine()
    pipeline._frame_count = 0
    pipeline._total_frames = 0
    pipeline._fps_time = 0.0
    pipeline._fps = 0.0
    pipeline._inference_latency_ms = 5.0
    pipeline._tracking_latency_ms = 1.0
    pipeline._frame_latency_ms = 6.0
    pipeline._vehicle_counts = {}
    pipeline._unique_vehicles = {}
    pipeline._track_motion = {}
    pipeline._last_pedestrian_risk = 0.0
    pipeline._last_rash_driving = 0.0
    pipeline._current_gps = lambda: _gps()
    pipeline._publish_frame = lambda _frame: None

    queued: list = []
    pipeline._queue_event = lambda ev, _frame, _det: queued.append(ev)

    # Asphalt-gray frame (HSV V=100, S=0) inside default drivable trapezoid and valid area bounds
    frame = np.full((480, 640, 3), 100, dtype=np.uint8)
    fake_source = SimpleNamespace(read=lambda: (True, frame))

    pipeline.inference = SimpleNamespace(
        infer=lambda _f: ([], [_det("pothole", (240, 300, 380, 420), conf=0.88)])
    )

    for _ in range(20):
        pipeline._process_frame(fake_source, "FRONT")

    assert len(queued) == 1
    assert queued[0].event_type == "POTHOLE"
    assert queued[0].metadata["track_id"] == 1
    assert queued[0].metadata["track_age_frames"] == 15
    assert queued[0].metadata["consecutive_frames"] == 15
