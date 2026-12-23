"""Phase C & D Edge tests: camera sources, stabilizer, road-zone pedestrian risk,
ego-speed rash metadata, InferenceMode provenance, and auto-CLEAR verification reporter.
"""

from __future__ import annotations

import numpy as np
import pytest

from edge.camera.factory import CameraFactory, CameraFactoryError, CameraSpec
from edge.camera.phone_stream import PhoneStreamSource
from edge.camera.rtsp import RTSPSource
from edge.camera.stabilizer import FrameStabilizer
from edge.camera.webcam import WebcamSource
from edge.gps.base import GPSData
from edge.inference.result import InferenceMode, InferenceResult


class _FakeCap:
    def __init__(self, frames_before_fail: int = 3):
        self._left = frames_before_fail
        self.released = False
        self.props: dict[int, float] = {}

    def isOpened(self) -> bool:
        return not self.released

    def set(self, prop: int, val: float) -> bool:
        self.props[prop] = val
        return True

    def read(self):
        if self._left <= 0 or self.released:
            return False, None
        self._left -= 1
        return True, np.zeros((240, 320, 3), dtype=np.uint8)

    def release(self) -> None:
        self.released = True


def test_camera_sources_factory_reconnect_resize_and_cleanup(monkeypatch):
    import edge.camera.rtsp as rtsp_mod

    monkeypatch.setattr(rtsp_mod.cv2, "VideoCapture", lambda *_a, **_k: _FakeCap(frames_before_fail=2))
    src = CameraFactory.create(CameraSpec(position="REAR", source_type="rtsp", url="rtsp://cam/1", width=320, height=180))
    assert isinstance(src, RTSPSource)
    src.open()
    assert src.is_opened()
    ok, frame = src.read()
    assert ok and frame is not None and frame.shape == (180, 320, 3)
    src.release()
    assert not src.is_opened()

    import edge.camera.phone_stream as phone_mod
    monkeypatch.setattr(phone_mod.cv2, "VideoCapture", lambda *_a, **_k: _FakeCap(frames_before_fail=2))
    p = PhoneStreamSource("http://127.0.0.1:8080/video", width=320, height=240)
    p.open()
    ok, p_frame = p.read()
    assert ok and p_frame is not None and p_frame.shape == (240, 320, 3)
    p.release()

    import edge.camera.webcam as cam_mod
    monkeypatch.setattr(cam_mod.cv2, "VideoCapture", lambda *_a, **_k: _FakeCap(frames_before_fail=1))
    w = WebcamSource(device_id=0, width=320, height=240)
    w.open()
    assert w.is_opened()
    w.release()

    with pytest.raises(CameraFactoryError):
        CameraFactory.create(CameraSpec(position="FRONT", source_type="rtsp", url=None))


def test_frame_stabilizer_compensates_translation_and_bounds_cuts():
    stab = FrameStabilizer(enabled=True, smoothing_alpha=0.5, max_shift_px=25.0)
    rng = np.random.default_rng(42)
    base = np.zeros((160, 240, 3), dtype=np.uint8)
    for _ in range(40):
        x, y = int(rng.integers(20, 200)), int(rng.integers(20, 140))
        base[y : y + 8, x : x + 8] = 220

    f1, shift1 = stab.stabilize(base)
    assert f1.shape == base.shape and shift1 == (0.0, 0.0)

    # Shift texture by (+4px, +2px)
    shifted = np.roll(base, shift=(2, 4), axis=(0, 1))
    f2, shift2 = stab.stabilize(shifted)
    assert f2.shape == base.shape
    assert abs(shift2[0]) > 0.5 or abs(shift2[1]) > 0.5
    stab.reset()


def test_pedestrian_risk_road_zone_filter_and_inference_modes():
    from edge.events.upload_queue import EventUploadQueue
    from edge.evidence.capture import EvidenceCapture
    from edge.main import EdgePipeline
    from edge.segmentation.road_segmenter import RoadSegmenter

    assert InferenceMode.SYNTHETIC_TEST_DETECTION.value == "SYNTHETIC_TEST_DETECTION"
    assert InferenceMode.REAL_MODEL_INFERENCE.value == "REAL_MODEL_INFERENCE"

    pipe = EdgePipeline.__new__(EdgePipeline)
    pipe._last_pedestrian_risk = 0.0
    pipe._inference_latency_ms = 2.0
    pipe.ocr = None
    pipe.road_segmenter = RoadSegmenter(min_overlap_ratio=0.5, enable_seg_model=False)
    pipe._queue_calls = []

    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    road_mask = np.zeros((480, 640), dtype=np.uint8)
    # Only center/bottom road lane is drivable
    road_mask[240:480, 160:480] = 255

    queued: list = []
    pipe.evidence_capture = EvidenceCapture.__new__(EvidenceCapture)
    pipe.upload_queue = EventUploadQueue.__new__(EventUploadQueue)
    pipe._queue_event = lambda ev, _fr, _det=None: queued.append(ev)

    gps = GPSData(latitude=18.52, longitude=73.85, speed=20.0, fixed=True)
    # Sidewalk person at x=[10..60] outside road_mask, even near a parked vehicle -> ignored
    sidewalk_person = [InferenceResult("person", 0.9, (10, 300, 60, 420), track_id=1)]
    near_vehicle = [InferenceResult("car", 0.9, (50, 300, 130, 420), track_id=2)]
    pipe._detect_pedestrian_risk(near_vehicle, sidewalk_person, gps, frame, frame, "FRONT", road_mask=road_mask)
    assert len(queued) == 0

    # On-road pedestrian close to moving vehicle -> triggers PEDESTRIAN_RISK
    road_person = [InferenceResult("person", 0.9, (250, 300, 300, 420), track_id=3)]
    road_vehicle = [InferenceResult("car", 0.9, (280, 300, 380, 420), track_id=4)]
    pipe._detect_pedestrian_risk(road_vehicle, road_person, gps, frame, frame, "FRONT", road_mask=road_mask)
    assert len(queued) == 1
    assert queued[0].event_type == "PEDESTRIAN_RISK"
    assert queued[0].metadata["road_zone_verified"] is True


@pytest.mark.asyncio
async def test_edge_auto_clear_verification_reporter_proximity_and_cooldown():
    from edge.main import EdgePipeline

    posted: list[dict] = []

    class _FakeHttp:
        async def post(self, url, json=None, headers=None):
            posted.append({"url": url, "json": json, "headers": headers})
            return type("_R", (), {"status_code": 201})()

    pipe = EdgePipeline.__new__(EdgePipeline)
    pipe._http_client = _FakeHttp()
    pipe._auth_headers = {"X-API-Key": "test-key"}
    pipe._clear_verifications_sent = {}

    gps = GPSData(latitude=18.5204, longitude=73.8567, speed=18.0, fixed=True)
    issues = [
        {"id": "iss-near", "latitude": 18.5205, "longitude": 73.8568, "issue_type": "POTHOLE", "status": "PENDING_VERIFICATION"},
        {"id": "iss-far", "latitude": 18.5600, "longitude": 73.9100, "issue_type": "POTHOLE", "status": "PENDING_VERIFICATION"},
        {"id": "iss-seen", "latitude": 18.5204, "longitude": 73.8567, "issue_type": "TRANSVERSE_CRACK", "status": "OPEN"},
    ]

    # Defect type TRANSVERSE_CRACK was observed in current frame -> skip iss-seen; iss-far too far -> only iss-near sent
    sent1 = await pipe.verify_nearby_issues(issues, gps, {"TRANSVERSE_CRACK"})
    assert sent1 == 1
    assert len(posted) == 1
    assert posted[0]["json"]["issue_id"] == "iss-near"
    assert posted[0]["json"]["detection_result"] == "CLEAR"

    # Immediate second pass respects 60s cooldown
    sent2 = await pipe.verify_nearby_issues(issues, gps, {"TRANSVERSE_CRACK"})
    assert sent2 == 0
