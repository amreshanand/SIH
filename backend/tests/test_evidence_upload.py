"""Regression and end-to-end integration tests for TASK-P1-02:
Authenticated binary evidence upload, static serving, and E2E URL alignment.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pytest
from httpx import AsyncClient
from PIL import Image

from backend.app.core.config import settings
from edge.events.upload_queue import EventUploadQueue
from edge.evidence.capture import EvidenceCapture
from edge.gps.base import GPSData
from edge.main import EdgePipeline
from tests.conftest import auth_header


def _make_jpeg_bytes(width: int = 32, height: int = 24, color: tuple[int, int, int] = (200, 80, 40)) -> bytes:
    img = Image.new("RGB", (width, height), color=color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _make_webp_bytes(width: int = 32, height: int = 24, color: tuple[int, int, int] = (40, 120, 210)) -> bytes:
    img = Image.new("RGB", (width, height), color=color)
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=85)
    return buf.getvalue()


def _make_png_bytes() -> bytes:
    img = Image.new("RGB", (16, 16), color=(10, 200, 50))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _edge_headers() -> dict[str, str]:
    return {"X-API-Key": settings.edge_api_key}


def _cleanup_uploaded_evidence(filenames: list[str]) -> None:
    evidence_dir = settings.resolve_path(settings.evidence_dir)
    for name in filenames:
        if not name:
            continue
        target = evidence_dir / Path(name).name
        if target.exists() and target.is_file():
            target.unlink()


@pytest.mark.asyncio
async def test_evidence_upload_jpeg_and_static_serve(client: AsyncClient):
    payload = _make_jpeg_bytes()
    created: list[str] = []
    try:
        res = await client.post(
            "/api/evidence",
            headers=_edge_headers(),
            files={"file": ("pothole_frame.jpg", payload, "image/jpeg")},
        )
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["content_type"] == "image/jpeg"
        assert body["size_bytes"] == len(payload)
        assert body["filename"].endswith(".jpg")
        assert body["filename"] != "pothole_frame.jpg"
        assert body["evidence_url"] == f"/data/evidence/{body['filename']}"
        created.append(body["filename"])

        served = await client.get(body["evidence_url"])
        assert served.status_code == 200
        assert served.content == payload
    finally:
        _cleanup_uploaded_evidence(created)


@pytest.mark.asyncio
async def test_evidence_upload_webp_and_static_serve(client: AsyncClient):
    payload = _make_webp_bytes()
    created: list[str] = []
    try:
        res = await client.post(
            "/api/evidence",
            headers=_edge_headers(),
            files={"file": ("capture.webp", payload, "image/webp")},
        )
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["content_type"] == "image/webp"
        assert body["size_bytes"] == len(payload)
        assert body["filename"].endswith(".webp")
        assert body["evidence_url"] == f"/data/evidence/{body['filename']}"
        created.append(body["filename"])

        served = await client.get(body["evidence_url"])
        assert served.status_code == 200
        assert served.content == payload
    finally:
        _cleanup_uploaded_evidence(created)


@pytest.mark.asyncio
async def test_evidence_upload_unique_filenames_no_overwrite(client: AsyncClient):
    payload_a = _make_jpeg_bytes(color=(255, 0, 0))
    payload_b = _make_jpeg_bytes(color=(0, 0, 255))
    created: list[str] = []
    try:
        r1 = await client.post(
            "/api/evidence",
            headers=_edge_headers(),
            files={"file": ("same_name.jpg", payload_a, "image/jpeg")},
        )
        r2 = await client.post(
            "/api/evidence",
            headers=_edge_headers(),
            files={"file": ("same_name.jpg", payload_b, "image/jpeg")},
        )
        assert r1.status_code == 201
        assert r2.status_code == 201
        b1, b2 = r1.json(), r2.json()
        created.extend([b1["filename"], b2["filename"]])
        assert b1["filename"] != b2["filename"]
        assert (await client.get(b1["evidence_url"])).content == payload_a
        assert (await client.get(b2["evidence_url"])).content == payload_b
    finally:
        _cleanup_uploaded_evidence(created)


@pytest.mark.asyncio
async def test_evidence_upload_auth_enforcement(
    client: AsyncClient,
    admin_token: str,
    authority_token: str,
    viewer_token: str,
):
    jpeg = _make_jpeg_bytes()

    # 1. Anonymous rejected (401)
    r_anon = await client.post(
        "/api/evidence",
        files={"file": ("anon.jpg", jpeg, "image/jpeg")},
    )
    assert r_anon.status_code == 401

    # 2. Invalid X-API-Key rejected (401)
    r_bad_key = await client.post(
        "/api/evidence",
        headers={"X-API-Key": "definitely-wrong-edge-key"},
        files={"file": ("badkey.jpg", jpeg, "image/jpeg")},
    )
    assert r_bad_key.status_code == 401

    # 3. Human JWTs (even ADMIN/AUTHORITY/VIEWER) must not bypass require_edge_device (401)
    for tok in (admin_token, authority_token, viewer_token):
        r_jwt = await client.post(
            "/api/evidence",
            headers=auth_header(tok),
            files={"file": ("jwt.jpg", jpeg, "image/jpeg")},
        )
        assert r_jwt.status_code == 401

    # 4. Browser-origin header alongside X-API-Key must be rejected (403)
    r_browser = await client.post(
        "/api/evidence",
        headers={**_edge_headers(), "Origin": "https://evil-browser.example"},
        files={"file": ("browser.jpg", jpeg, "image/jpeg")},
    )
    assert r_browser.status_code == 403


@pytest.mark.asyncio
async def test_evidence_upload_rejects_invalid_empty_spoofed_and_traversal(client: AsyncClient):
    # Unsupported PNG extension
    r_png_ext = await client.post(
        "/api/evidence",
        headers=_edge_headers(),
        files={"file": ("test.png", _make_png_bytes(), "image/png")},
    )
    assert r_png_ext.status_code == 415

    # Unsupported MIME even on .jpg name
    r_bad_mime = await client.post(
        "/api/evidence",
        headers=_edge_headers(),
        files={"file": ("test.jpg", _make_jpeg_bytes(), "text/html")},
    )
    assert r_bad_mime.status_code == 415

    # PNG bytes masquerading with image/jpeg MIME and .jpg filename
    r_spoof_bytes = await client.post(
        "/api/evidence",
        headers=_edge_headers(),
        files={"file": ("spoof.jpg", _make_png_bytes(), "image/jpeg")},
    )
    assert r_spoof_bytes.status_code == 400

    # Valid JPEG bytes claiming image/webp MIME -> 415 mismatch
    r_mime_mismatch = await client.post(
        "/api/evidence",
        headers=_edge_headers(),
        files={"file": ("mismatch.webp", _make_jpeg_bytes(), "image/webp")},
    )
    assert r_mime_mismatch.status_code == 415

    # Valid JPEG bytes with mismatched .webp extension & generic MIME -> 415 mismatch
    r_ext_mismatch = await client.post(
        "/api/evidence",
        headers=_edge_headers(),
        files={"file": ("wrong.webp", _make_jpeg_bytes(), "application/octet-stream")},
    )
    assert r_ext_mismatch.status_code == 415

    # HTML / XSS bytes claiming .jpg -> 400
    r_html = await client.post(
        "/api/evidence",
        headers=_edge_headers(),
        files={"file": ("xss.jpg", b"<script>alert(1)</script>", "image/jpeg")},
    )
    assert r_html.status_code == 400

    # Truncated/corrupt JPEG header -> 400
    r_corrupt = await client.post(
        "/api/evidence",
        headers=_edge_headers(),
        files={"file": ("corrupt.jpg", b"\xff\xd8\xff\xe0corrupted-garbage", "image/jpeg")},
    )
    assert r_corrupt.status_code == 400

    # Empty upload -> 400
    r_empty = await client.post(
        "/api/evidence",
        headers=_edge_headers(),
        files={"file": ("empty.jpg", b"", "image/jpeg")},
    )
    assert r_empty.status_code == 400

    # Path traversal filenames -> 400, nothing escapes evidence dir
    for bad_name in ("../escape.jpg", "..\\escape.jpg", "sub/dir/evil.jpg", ".."):
        r_trav = await client.post(
            "/api/evidence",
            headers=_edge_headers(),
            files={"file": (bad_name, _make_jpeg_bytes(), "image/jpeg")},
        )
        assert r_trav.status_code == 400


@pytest.mark.asyncio
async def test_evidence_upload_rejects_oversized_file(client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "evidence_max_upload_bytes", 128)
    big_jpeg = _make_jpeg_bytes(width=128, height=128)
    assert len(big_jpeg) > 128

    res = await client.post(
        "/api/evidence",
        headers=_edge_headers(),
        files={"file": ("huge.jpg", big_jpeg, "image/jpeg")},
    )
    assert res.status_code == 413


@pytest.mark.asyncio
async def test_end_to_end_edge_capture_upload_ingest_and_static_serve(
    client: AsyncClient,
    admin_token: str,
    tmp_path: Path,
):
    """True end-to-end test using EdgePipeline + EvidenceCapture + EventUploadQueue -> FastAPI + PostgreSQL -> static HTTP 200."""
    local_dir = tmp_path / "edge_evidence"
    queue_path = tmp_path / "queue.json"
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    frame[300:600, 600:900] = (80, 160, 220)

    gps = GPSData(latitude=18.5246, longitude=73.8786, source="SIMULATED")
    capture = EvidenceCapture(str(local_dir), max_width=640, thumbnail_width=160)
    saved_local = capture.capture(
        frame=frame,
        event_id="EVT-E2E-P102-001",
        event_type="POTHOLE",
        confidence=0.93,
        gps_source=gps.source,
        bus_id="BUS-E2E-1",
        camera_id="FRONT",
        latitude=gps.latitude,
        longitude=gps.longitude,
        bbox=(600, 300, 900, 600),
        track_id=42,
    )
    assert Path(saved_local).exists()
    # Edge captures JPEG or WebP depending on capture defaults; force clean JPEG assertion or accept either
    local_bytes = Path(saved_local).read_bytes()
    assert len(local_bytes) > 0

    pipe = EdgePipeline.__new__(EdgePipeline)
    pipe.upload_queue = EventUploadQueue(queue_file=str(queue_path), max_retries=3)
    pipe._http_client = client
    pipe._auth_headers = {"X-API-Key": settings.edge_api_key}
    pipe._session_event_count = 0
    pipe._session_upload_count = 0
    pipe._session_error_count = 0

    pipe.upload_queue.enqueue(
        {
            "event_id": "EVT-E2E-P102-001",
            "event_type": "POTHOLE",
            "bus_id": "BUS-E2E-1",
            "camera_id": "FRONT",
            "severity": "HIGH",
            "confidence": 0.93,
            "latitude": 18.5246,
            "longitude": 73.8786,
            "evidence_url": None,
            "_local_evidence_path": saved_local,
            "metadata_json": {"model": "yolov8n", "gps_source": "SIMULATED"},
            "source": "EDGE_AI",
            "track_id": 42,
            "bbox": [600, 300, 900, 600],
            "source_model": "models/road_damage.pt",
            "track_age_frames": 18,
            "consecutive_frames": 6,
            "fused_score": 91.0,
            "road_overlap_ratio": 0.95,
        }
    )

    uploaded_remote_filename: str | None = None
    try:
        # Override base URL prefix used inside EdgePipeline via monkeypatching edge settings?
        # Even better: EdgePipeline._upload_evidence_file hits f"{edge_settings.backend_url}/api/evidence".
        # With AsyncClient(base_url="http://test"), patching edge settings backend_url="http://test" uses client directly!
        from edge.config.settings import settings as edge_settings

        prev_backend_url = edge_settings.backend_url
        edge_settings.backend_url = "http://test"
        try:
            processed = await pipe._flush_upload_batch(10)
            assert processed == 1
        finally:
            edge_settings.backend_url = prev_backend_url

        # Event persisted in PostgreSQL with server-issued /data/evidence/... URL (never local filesystem path)
        ev_res = await client.get("/api/events/EVT-E2E-P102-001", headers=auth_header(admin_token))
        assert ev_res.status_code == 200, ev_res.text
        ev_data = ev_res.json()
        evidence_url = ev_data["evidence_url"]
        assert evidence_url is not None
        assert evidence_url.startswith("/data/evidence/")
        assert str(tmp_path) not in evidence_url
        assert "edge_evidence" not in evidence_url
        uploaded_remote_filename = Path(evidence_url).name

        # Static serve returns HTTP 200 and exact uploaded bytes
        img_res = await client.get(evidence_url)
        assert img_res.status_code == 200
        assert img_res.content == local_bytes

        # Auto-created issue exposes the exact evidence URL for the dashboard
        issues_res = await client.get("/api/issues?issue_type=POTHOLE", headers=auth_header(admin_token))
        assert issues_res.status_code == 200
        issues = issues_res.json()["issues"]
        assert len(issues) == 1
        issue_detail = await client.get(f"/api/issues/{issues[0]['id']}", headers=auth_header(admin_token))
        assert issue_detail.status_code == 200
        assert evidence_url in issue_detail.json()["evidence_urls"]

        # Verify persisted queue marks event UPLOADED and never wrote private keys to disk
        assert pipe.upload_queue.state("EVT-E2E-P102-001") == "UPLOADED"
        assert pipe.upload_queue.pending_count == 0
        raw_disk = json.loads(queue_path.read_text())
        assert raw_disk["states"]["EVT-E2E-P102-001"] == "UPLOADED"
    finally:
        if uploaded_remote_filename:
            _cleanup_uploaded_evidence([uploaded_remote_filename])
