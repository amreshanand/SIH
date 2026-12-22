"""Regression tests for TASK-P1-03 Edge requirements:
- GPS valid fix, invalid/unavailable fix, and RouteHistory only_fixed filtering
- Simulated GPS does not fabricate precision metrics
- Collision-safe Event IDs in EdgePipeline._next_event_id and EventEngine
- EventUploadQueue retains original event_id across failures, retries, and dead-letter requeue
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import httpx
import pytest

from edge.events.engine import EventEngine
from edge.events.upload_queue import EventUploadQueue
from edge.gps.base import GPSData, is_valid_coordinates
from edge.gps.nmea_gps import NMEAGPSProvider
from edge.gps.phone_gps import PhoneGPSProvider
from edge.gps.route_history import RouteHistory
from edge.gps.simulated import SimulatedGPSProvider
from edge.inference.result import InferenceResult
from edge.main import EdgePipeline


def test_is_valid_coordinates_checks():
    assert is_valid_coordinates(18.5204, 73.8567) is True
    assert is_valid_coordinates(-90.0, 180.0) is True
    assert is_valid_coordinates(0.0, 0.0) is False
    assert is_valid_coordinates(91.0, 73.85) is False
    assert is_valid_coordinates(18.52, -181.0) is False
    assert is_valid_coordinates(float("nan"), 73.85) is False
    assert is_valid_coordinates(float("inf"), 73.85) is False
    assert is_valid_coordinates(True, 73.85) is False
    assert is_valid_coordinates(None, 73.85) is False


def test_phone_gps_valid_fix_and_degraded_invalid_handling(monkeypatch: pytest.MonkeyPatch):
    class _Resp:
        def __init__(self, status_code: int, body: dict):
            self.status_code = status_code
            self._body = body

        def json(self):
            return self._body

    responses: list = [
        _Resp(200, {"latitude": 18.5246, "longitude": 73.8786, "speed": 11.2, "heading": 90.0}),
        _Resp(503, {}),
        _Resp(200, {"latitude": 999.0, "longitude": 73.8786}),
        _Resp(200, {"latitude": 18.5300, "longitude": 73.8800, "fixed": False}),
    ]

    def _fake_get(*_args, **_kwargs):
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(httpx, "get", _fake_get)
    provider = PhoneGPSProvider("http://phone.local/gps", poll_interval=0.0)

    fix1 = provider.get_location()
    assert fix1 is not None
    assert fix1.fixed is True
    assert fix1.source == "PHONE"
    assert fix1.accuracy == 0.0
    assert fix1.satellites == 0

    # Transient HTTP error marks degraded stale copy unfixed
    fix2 = provider.get_location()
    assert fix2 is not None
    assert fix2.fixed is False
    assert provider.is_degraded is True

    # Out-of-range HTTP 200 payload rejected, stale cache stays unfixed
    fix3 = provider.get_location()
    assert fix3 is not None
    assert fix3.fixed is False

    # Explicit fixed=False respected even with valid coordinates
    fix4 = provider.get_location()
    assert fix4 is not None
    assert fix4.fixed is False


def test_nmea_rmc_active_fix_and_stale_expiry(monkeypatch: pytest.MonkeyPatch):
    p = NMEAGPSProvider(host="127.0.0.1", port=1, max_age=2.0)
    # Cold start without fix -> None
    assert p.get_location() is None

    # Active RMC sentence marks fixed=True
    p._feed_line("$GPRMC,123519,A,1831.224,N,07351.402,E,022.4,084.4,230394,003.1,W*6A")
    fresh = p.get_location()
    assert fresh is not None
    assert fresh.fixed is True
    assert fresh.source == "NMEA"

    # Simulated clock advance past max_age marks returned last-known copy stale (fixed=False)
    monkeypatch.setattr("edge.gps.nmea_gps.time.time", lambda: p._last_fix_time + 10.0)
    stale = p.get_location()
    assert stale is not None
    assert stale.fixed is False
    assert p.is_available is False

    # Invalid RMC status 'V' does not produce a fix
    assert p._parse_rmc("$GPRMC,123519,V,1831.224,N,07351.402,E,022.4,084.4,230394,003.1,W*6A") is None


def test_simulated_gps_fixed_without_fabricating_precision_and_rejects_bad_route(tmp_path: Path):
    good_route = tmp_path / "good_route.json"
    good_route.write_text(
        json.dumps(
            [
                {"lat": 18.5204, "lon": 73.8567},
                {"lat": 18.5280, "lon": 73.8640},
            ]
        )
    )
    sim = SimulatedGPSProvider(str(good_route), update_interval=0.0)
    assert sim.get_location() is None  # unavailable before initialize

    sim.initialize()
    fix = sim.get_location()
    assert fix is not None
    assert fix.fixed is True
    assert fix.source == "SIMULATED"
    # Does NOT fabricate real GPS accuracy / satellite metrics
    assert fix.accuracy == 0.0
    assert fix.hdop == 0.0
    assert fix.satellites == 0

    sim.shutdown()
    assert sim.get_location() is None

    bad_route = tmp_path / "bad_route.json"
    bad_route.write_text(json.dumps([{"lat": 0.0, "lon": 0.0}, {"lat": 120.0, "lon": 73.8}]))
    bad_sim = SimulatedGPSProvider(str(bad_route))
    bad_sim.initialize()
    assert bad_sim.is_available is False
    assert bad_sim.get_location() is None


def test_route_history_only_fixed_filtering():
    rh = RouteHistory(max_points=10)
    rh.record(GPSData(latitude=18.520, longitude=73.856, fixed=True, source="PHONE"))
    rh.record(GPSData(latitude=18.521, longitude=73.857, fixed=False, source="PHONE"))
    # Invalid coordinates must never enter even if caller mistakenly tagged fixed=True
    rh.record(GPSData(latitude=999.0, longitude=73.858, fixed=True, source="NMEA"))
    rh.record(GPSData(latitude=0.0, longitude=0.0, fixed=True, source="UNKNOWN"))
    rh.record(GPSData(latitude=18.522, longitude=73.859, fixed=True, source="SIMULATED"))

    fixed_only = rh.recent(limit=10, only_fixed=True)
    assert len(fixed_only) == 2
    assert [p["latitude"] for p in fixed_only] == [18.520, 18.522]

    all_recorded = rh.recent(limit=10, only_fixed=False)
    assert len(all_recorded) == 3  # invalid (999, 73.858) and (0, 0) dropped cleanly


def test_collision_safe_event_ids_across_bursts_and_engines():
    pipe = EdgePipeline.__new__(EdgePipeline)
    pipeline_ids = {pipe._next_event_id() for _ in range(500)}
    assert len(pipeline_ids) == 500
    assert all(len(eid) <= 50 and eid.startswith("EVT-") for eid in pipeline_ids)

    # Even with identical pinned timestamp across two freshly created engines (simulating process restart)
    eng_a = EventEngine(bus_id="BUS-1", camera_id="FRONT", min_observations=1)
    eng_b = EventEngine(bus_id="BUS-1", camera_id="FRONT", min_observations=1)
    gps = GPSData(latitude=18.52, longitude=73.85, fixed=True, source="NMEA")
    ids = set()
    for i in range(100):
        det_a = InferenceResult(class_name="pothole", confidence=0.9, bbox=(1, 1, 20, 20), track_id=i + 1)
        det_b = InferenceResult(class_name="pothole", confidence=0.9, bbox=(1, 1, 20, 20), track_id=i + 1)
        ev_a = eng_a.process_detection(det_a, gps, temporally_confirmed=True, timestamp=1700000000.0)
        ev_b = eng_b.process_detection(det_b, gps, temporally_confirmed=True, timestamp=1700000000.0)
        assert ev_a is not None and ev_b is not None
        ids.add(ev_a.event_id)
        ids.add(ev_b.event_id)
    assert len(ids) == 200


@pytest.mark.asyncio
async def test_retry_retains_exact_original_event_id(tmp_path: Path):
    attempts: list[str] = []
    attempt_num = 0

    class _FakeResp:
        def __init__(self, code: int):
            self.status_code = code
            self.text = "ok" if code == 201 else "err"

        def json(self):
            return {}

    class _FlakyClient:
        async def post(self, _url: str, **kwargs):
            nonlocal attempt_num
            attempt_num += 1
            attempts.append(kwargs["json"]["event_id"])
            return _FakeResp(503 if attempt_num < 3 else 201)

    pipe = EdgePipeline.__new__(EdgePipeline)
    pipe.upload_queue = EventUploadQueue(queue_file=str(tmp_path / "q.json"), max_retries=2)
    pipe._http_client = _FlakyClient()
    pipe._auth_headers = {"X-API-Key": "edge-secret"}
    pipe._session_upload_count = 0
    pipe._session_error_count = 0

    original_id = pipe._next_event_id()
    pipe.upload_queue.enqueue(
        {
            "event_id": original_id,
            "event_type": "POTHOLE",
            "bus_id": "BUS-001",
            "severity": "HIGH",
            "confidence": 0.9,
            "latitude": 18.52,
            "longitude": 73.85,
            "evidence_url": None,
        }
    )

    # Attempt 1 fails -> retried; Attempt 2 exhausts -> dead-lettered; requeue -> Attempt 3 succeeds
    assert await pipe._flush_upload_batch(10) == 1
    pipe.upload_queue._retry_timestamps[original_id] = 0
    assert await pipe._flush_upload_batch(10) == 1
    assert pipe.upload_queue.dead_letter_count == 1

    assert pipe.upload_queue.requeue_dead_letters() == 1
    assert await pipe._flush_upload_batch(10) == 1
    assert pipe.upload_queue.state(original_id) == "UPLOADED"
    assert attempts == [original_id, original_id, original_id]
