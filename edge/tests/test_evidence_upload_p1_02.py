"""Regression tests for TASK-P1-02:
- EvidenceCapture bounding-box resize scaling
- EventUploadQueue dead-letter retention, crash recovery, state pruning, payload stripping
- EdgePipeline binary evidence upload ordering & failure handling
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import cv2
import httpx
import numpy as np
import pytest

from edge.events.engine import Event
from edge.events.upload_queue import EventUploadQueue, prepare_event_payload
from edge.evidence.capture import EvidenceCapture
from edge.inference.result import InferenceResult
from edge.main import EdgePipeline


def test_evidence_capture_scales_bbox_on_resize(tmp_path: Path):
    """When an HD frame (1920x1080) is resized to max_width=640, bbox must scale by 1/3."""
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    cap = EvidenceCapture(str(tmp_path / "ev"), max_width=640, thumbnail_width=160)
    out_path = cap.capture(
        frame=frame,
        event_id="EVT-SCALE-001",
        event_type="POTHOLE",
        confidence=0.92,
        gps_source="SIMULATED",
        latitude=18.52,
        longitude=73.85,
        bbox=(900, 300, 1500, 900),
        track_id=7,
    )
    saved = cv2.imread(out_path)
    assert saved is not None
    assert saved.shape[1] == 640
    assert saved.shape[0] == 360

    # Expected scaled box: x in [300, 500], y in [100, 300].
    # Sample midpoint along top edge (x=400, y=100) and confirm bright HIGH-severity red/orange pixel
    # whereas near old unscaled coordinates (x=639, y=300) there is NO box drawn at x=600,y=100.
    pixel_on_scaled_edge = saved[100, 400]
    assert int(pixel_on_scaled_edge.sum()) > 50
    pixel_outside_scaled = saved[200, 100]
    assert int(pixel_outside_scaled.sum()) < 20


def test_prepare_event_payload_strips_private_keys():
    raw = {
        "event_id": "EVT-1",
        "event_type": "POTHOLE",
        "evidence_url": "/data/evidence/ev_123.jpg",
        "_local_evidence_path": "/tmp/local.jpg",
        "_retry_attempts": 2,
        "_failure_reason": "transient",
    }
    clean = prepare_event_payload(raw)
    assert clean == {
        "event_id": "EVT-1",
        "event_type": "POTHOLE",
        "evidence_url": "/data/evidence/ev_123.jpg",
    }
    # Original dict untouched
    assert "_local_evidence_path" in raw


def test_upload_queue_dead_letters_persist_and_requeue(tmp_path: Path):
    qfile = tmp_path / "queue.json"
    q = EventUploadQueue(queue_file=str(qfile), max_retries=3)
    q.enqueue({"event_id": "EVT-DL-1", "event_type": "POTHOLE", "_local_evidence_path": "/tmp/a.jpg"})

    # Retries 1 & 2 stay FAILED (mark_failed returns True indicating retry scheduled)
    assert q.mark_failed("EVT-DL-1", reason="network timeout") is True
    assert q.state("EVT-DL-1") == "FAILED"
    assert q.pending_count == 1
    assert q.dead_letter_count == 0

    assert q.mark_failed("EVT-DL-1", reason="502 bad gateway") is True
    assert q.state("EVT-DL-1") == "FAILED"
    assert q.pending_count == 1

    # Retry 3 hits max_retries -> moved to dead_letters (mark_failed returns False), preserved across reload
    assert q.mark_failed("EVT-DL-1", reason="503 unavailable") is False
    assert q.state("EVT-DL-1") == "DEAD_LETTER"
    assert q.pending_count == 0
    assert q.dead_letter_count == 1
    assert q.dead_letters[0]["_retry_attempts"] == 3
    assert q.dead_letters[0]["_failure_reason"] == "503 unavailable"

    # Reload from disk
    q2 = EventUploadQueue(queue_file=str(qfile), max_retries=3)
    assert q2.dead_letter_count == 1
    assert q2.state("EVT-DL-1") == "DEAD_LETTER"
    assert q2.requeue_dead_letters() == 1
    assert q2.dead_letter_count == 0
    assert q2.pending_count == 1
    assert q2.state("EVT-DL-1") == "PENDING"


def test_upload_queue_recovers_uploading_state_and_prunes_old_uploaded_history(tmp_path: Path):
    qfile = tmp_path / "queue.json"
    states = {f"EVT-OLD-{i}": "UPLOADED" for i in range(15)}
    states["EVT-CRASH"] = "UPLOADING"
    states["EVT-WAIT"] = "PENDING"
    qfile.write_text(
        json.dumps(
            {
                "pending": [
                    {"event_id": "EVT-CRASH", "event_type": "POTHOLE"},
                    {"event_id": "EVT-WAIT", "event_type": "POTHOLE"},
                ],
                "states": states,
            }
        )
    )

    q = EventUploadQueue(queue_file=str(qfile), max_retries=3, max_state_history=10)
    assert q.state("EVT-CRASH") == "PENDING"
    assert q.state("EVT-WAIT") == "PENDING"
    # Active events are never pruned; uploaded history is trimmed to stay within max_state_history=10
    assert len(q._states) <= 10
    assert "EVT-CRASH" in q._states
    assert "EVT-WAIT" in q._states


def test_upload_queue_update_event_persists_remote_url(tmp_path: Path):
    qfile = tmp_path / "queue.json"
    q = EventUploadQueue(queue_file=str(qfile), max_retries=3)
    q.enqueue({"event_id": "EVT-UPD-1", "evidence_url": None, "_local_evidence_path": "/tmp/x.jpg"})
    assert q.update_event("EVT-UPD-1", {"evidence_url": "/data/evidence/ev_abc.jpg", "_local_evidence_path": None})

    reloaded = EventUploadQueue(queue_file=str(qfile), max_retries=3)
    batch = reloaded.dequeue_batch(5)
    assert len(batch) == 1
    assert batch[0]["evidence_url"] == "/data/evidence/ev_abc.jpg"
    assert batch[0]["_local_evidence_path"] is None


class _FakeResponse:
    def __init__(self, status_code: int, json_body: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._json_body = json_body or {}
        self.text = text or json.dumps(self._json_body)

    def json(self) -> dict:
        return self._json_body


class _FakeHttpClient:
    def __init__(self, evidence_handler, event_handler):
        self.calls: list[tuple[str, str]] = []
        self.evidence_headers: list[dict] = []
        self.event_payloads: list[dict] = []
        self._evidence_handler = evidence_handler
        self._event_handler = event_handler

    async def post(self, url: str, **kwargs):
        if url.endswith("/api/evidence"):
            self.calls.append(("evidence", url))
            self.evidence_headers.append(dict(kwargs.get("headers") or {}))
            return self._evidence_handler(url, **kwargs)
        if url.endswith("/api/events"):
            self.calls.append(("events", url))
            self.event_payloads.append(dict(kwargs.get("json") or {}))
            return self._event_handler(url, **kwargs)
        raise AssertionError(f"Unexpected URL: {url}")


@pytest.mark.asyncio
async def test_edge_pipeline_uploads_binary_evidence_before_event(tmp_path: Path):
    local_img = tmp_path / "ev_local.jpg"
    local_img.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg-payload\xff\xd9")

    pipe = EdgePipeline.__new__(EdgePipeline)
    pipe.upload_queue = EventUploadQueue(queue_file=str(tmp_path / "q.json"), max_retries=3)
    fake_client = _FakeHttpClient(
        evidence_handler=lambda _u, **_kw: _FakeResponse(
            201,
            {
                "filename": "ev_server_999.jpg",
                "evidence_url": "/data/evidence/ev_server_999.jpg",
                "content_type": "image/jpeg",
                "size_bytes": local_img.stat().st_size,
            },
        ),
        event_handler=lambda _u, **_kw: _FakeResponse(201, {"event_id": "EVT-EDGE-BIN-1"}),
    )
    pipe._http_client = fake_client
    pipe._auth_headers = {"X-API-Key": "edge-secret-key"}
    pipe._session_event_count = 0
    pipe._session_upload_count = 0
    pipe._session_error_count = 0

    pipe.evidence_capture = EvidenceCapture(str(tmp_path / "cap"))
    # Test _queue_event never puts local filesystem path into evidence_url
    ev = Event(
        event_id="EVT-EDGE-BIN-1",
        event_type="POTHOLE",
        bus_id="BUS-001",
        camera_id="FRONT",
        severity="HIGH",
        confidence=0.91,
        latitude=18.52,
        longitude=73.85,
        timestamp=1700000000.0,
    )
    det = InferenceResult(class_name="pothole", confidence=0.91, bbox=(10, 10, 50, 50), track_id=3)
    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    pipe._queue_event(ev, frame, det)

    queued = pipe.upload_queue.dequeue_batch(1)[0]
    assert queued["evidence_url"] is None
    assert queued["_local_evidence_path"] is not None
    assert Path(queued["_local_evidence_path"]).exists()

    # Reset state to PENDING via enqueue-like flush so _flush_upload_batch handles dequeue + mark_success cleanly
    assert await pipe._flush_upload_batch(1) == 1
    assert [c[0] for c in fake_client.calls] == ["evidence", "events"]
    assert fake_client.evidence_headers[0] == {"X-API-Key": "edge-secret-key"}
    sent_payload = fake_client.event_payloads[0]
    assert sent_payload["evidence_url"] == "/data/evidence/ev_server_999.jpg"
    assert not any(k.startswith("_") for k in sent_payload)
    assert pipe.upload_queue.state("EVT-EDGE-BIN-1") == "UPLOADED"


@pytest.mark.asyncio
async def test_edge_pipeline_evidence_upload_failure_keeps_event_queued_and_never_fakes_url(tmp_path: Path):
    local_img = tmp_path / "ev_retry.jpg"
    local_img.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg-payload\xff\xd9")

    pipe = EdgePipeline.__new__(EdgePipeline)
    pipe.upload_queue = EventUploadQueue(queue_file=str(tmp_path / "q.json"), max_retries=2)
    fake_client = _FakeHttpClient(
        evidence_handler=lambda _u, **_kw: _FakeResponse(503, text="storage temporarily down"),
        event_handler=lambda _u, **_kw: _FakeResponse(201, {"event_id": "EVT-FAIL-1"}),
    )
    pipe._http_client = fake_client
    pipe._auth_headers = {"X-API-Key": "edge-secret-key"}
    pipe._session_event_count = 0
    pipe._session_upload_count = 0
    pipe._session_error_count = 0

    pipe.upload_queue.enqueue(
        {
            "event_id": "EVT-FAIL-1",
            "event_type": "POTHOLE",
            "bus_id": "BUS-001",
            "severity": "HIGH",
            "confidence": 0.9,
            "latitude": 18.52,
            "longitude": 73.85,
            "evidence_url": None,
            "_local_evidence_path": str(local_img),
        }
    )

    batch1 = pipe.upload_queue.dequeue_batch(1)
    assert await pipe._submit_queued_event(batch1[0]) is False
    # Must NOT post event when evidence upload failed
    assert fake_client.calls == [("evidence", fake_client.calls[0][1])]
    assert pipe.upload_queue.state("EVT-FAIL-1") == "FAILED"
    assert pipe.upload_queue.pending_count == 1
    assert pipe.upload_queue.dead_letter_count == 0

    # Simulate elapsed backoff before second attempt -> hits max_retries=2 -> moves cleanly to dead_letter
    pipe.upload_queue._retry_timestamps["EVT-FAIL-1"] = 0
    batch2 = pipe.upload_queue.dequeue_batch(1)
    assert len(batch2) == 1
    assert await pipe._submit_queued_event(batch2[0]) is False
    assert pipe.upload_queue.state("EVT-FAIL-1") == "DEAD_LETTER"
    assert pipe.upload_queue.pending_count == 0
    assert pipe.upload_queue.dead_letter_count == 1


@pytest.mark.asyncio
async def test_edge_pipeline_network_error_marks_failed_and_preserves_queue(tmp_path: Path):
    local_img = tmp_path / "ev_net.jpg"
    local_img.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg-payload\xff\xd9")

    class _NetworkErrorClient:
        async def post(self, _url: str, **_kwargs):
            raise httpx.ConnectError("connection refused")

    pipe = EdgePipeline.__new__(EdgePipeline)
    pipe.upload_queue = EventUploadQueue(queue_file=str(tmp_path / "q.json"), max_retries=3)
    pipe._http_client = _NetworkErrorClient()
    pipe._auth_headers = {"X-API-Key": "edge-secret-key"}
    pipe._session_upload_count = 0
    pipe._session_error_count = 0

    pipe.upload_queue.enqueue(
        {
            "event_id": "EVT-NET-1",
            "event_type": "POTHOLE",
            "evidence_url": None,
            "_local_evidence_path": str(local_img),
        }
    )
    ok = await pipe._submit_queued_event(pipe.upload_queue.dequeue_batch(1)[0])
    assert ok is False
    assert pipe.upload_queue.state("EVT-NET-1") == "FAILED"
    assert pipe.upload_queue.pending_count == 1
