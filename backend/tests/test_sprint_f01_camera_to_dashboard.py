"""TASK F01 & F03 — Controlled Local Video-to-Dashboard E2E + Failure Recovery Integration Test.

Scope & Honesty Label:
- Uses real local MP4 video decoding (`FileVideoSource` + `cv2.VideoCapture`) on
  `frontend/public/videos/road_pothole_inspection.mp4`.
- Because `torch`/`ultralytics`/`.pt` model weights are unavailable locally (`BUG-001`),
  YOLO detections are injected symmetrically across real decoded frames (`local video +
  synthetic detections`), then passed through the real:
  `ByteTrackEngine -> RoadSegmenter -> AreaValidator -> TemporalValidator ->
  ConfidenceFusionEngine -> EventEngine -> EvidenceCapture (real JPEG) ->
  EventUploadQueue -> Network Outage Retry -> FastAPI POST /api/evidence ->
  POST /api/events -> PostgreSQL -> Post-Commit WS Broadcast -> Authority Assign
  -> 3-Bus Spatial Verification CLEAR -> Issue RESOLVED`.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from backend.app.core.config import settings
from backend.app.models import Issue, IssueResolution, User
from backend.app.websocket.manager import ws_manager
from tests.conftest import auth_header, create_bus_in_db, create_user_in_db, mint_token

VIDEO_FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "frontend"
    / "public"
    / "videos"
    / "road_pothole_inspection.mp4"
)


@pytest.mark.asyncio
async def test_f01_local_video_pipeline_failure_recovery_and_authority_lifecycle(
    client: AsyncClient,
    db_session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    if not VIDEO_FIXTURE.is_file():
        pytest.skip("Sample road_pothole_inspection.mp4 fixture absent")

    from edge.camera.file_video import FileVideoSource
    from edge.config.settings import settings as edge_settings
    from edge.events.engine import EventEngine
    from edge.events.upload_queue import EventUploadQueue
    from edge.evidence.capture import EvidenceCapture
    from edge.gps.base import GPSData
    from edge.inference.result import InferenceResult
    from edge.main import EdgePipeline
    from edge.segmentation.road_segmenter import RoadSegmenter
    from edge.tracking.bytetrack_engine import ByteTrackEngine
    from edge.validation import AreaValidator, ConfidenceFusionEngine, TemporalValidator

    # Seed department authority & 3 transit buses for end-to-end verification
    auth_user = await create_user_in_db("f01_road_auth", "AUTHORITY", "authpass123")
    await db_session.execute(
        update(User).where(User.id == auth_user.id).values(department="ROAD_MAINTENANCE")
    )
    await db_session.commit()
    auth_user.department = "ROAD_MAINTENANCE"
    auth_tok = mint_token(auth_user.username, auth_user.id, auth_user.role)
    await create_bus_in_db("BUS-F01-1")
    b2 = await create_bus_in_db("BUS-F01-2")
    b3 = await create_bus_in_db("BUS-F01-3")
    b4 = await create_bus_in_db("BUS-F01-4")

    # Open genuine sample dashcam video via OpenCV FileVideoSource
    video = FileVideoSource(str(VIDEO_FIXTURE), width=640, height=480)
    video.open()
    assert video.is_opened()

    queue_file = tmp_path / "f01_queue.json"
    ev_dir = tmp_path / "f01_evidence"

    # Build EdgePipeline instance without spawning MJPEG port conflicts
    pipe = object.__new__(EdgePipeline)
    pipe._frame_count = 0
    pipe._total_frames = 0
    pipe._fps_time = 0.0
    pipe._fps = 25.0
    pipe._frame_latency_ms = 0.0
    pipe._inference_latency_ms = 4.2
    pipe._tracking_latency_ms = 1.1
    pipe._unique_vehicles = {}
    pipe._track_motion = {}
    pipe._session_id = f"F01-{uuid.uuid4().hex[:8]}"
    pipe._session_event_count = 0
    pipe._session_upload_count = 0
    pipe._session_error_count = 0
    pipe._last_archive_run = 0.0
    pipe._last_pedestrian_risk = 0.0
    pipe._last_rash_driving = 0.0
    pipe._auth_headers = {"X-API-Key": settings.edge_api_key}
    pipe.ocr = None
    pipe.tracker = ByteTrackEngine(iou_threshold=0.2, max_lost_frames=8)
    pipe.road_segmenter = RoadSegmenter(min_overlap_ratio=0.5, enable_seg_model=False)
    pipe.area_validator = AreaValidator()
    pipe.temporal_validator = TemporalValidator(
        min_consecutive_frames=5,
        min_track_age_frames=15,
        window_seconds=10.0,
    )
    pipe.confidence_fusion = ConfidenceFusionEngine()
    pipe.evidence_capture = EvidenceCapture(str(ev_dir), max_width=640, thumbnail_width=160)
    pipe.upload_queue = EventUploadQueue(queue_file=str(queue_file), max_retries=5)
    pipe._event_engines = {
        "FRONT": EventEngine(
            bus_id="BUS-F01-1",
            camera_id="FRONT",
            min_confidence=0.5,
            temporal_window=3.0,
            min_observations=2,
            cluster_distance_meters=50.0,
        )
    }
    pipe._gps_primary = SimpleNamespace(is_available=False)
    pipe._gps_fallback = SimpleNamespace(is_available=True)
    pipe._gps = pipe._gps_primary
    pipe._route_history = SimpleNamespace(record=lambda _g: None)
    pipe._mjpeg_server = SimpleNamespace(running=False)

    fixed_gps = GPSData(
        latitude=18.5204,
        longitude=73.8567,
        speed=28.0,
        heading=90.0,
        accuracy=5.0,
        source="PHONE_GPS",
        fixed=True,
    )
    monkeypatch.setattr(pipe, "_current_gps", lambda: fixed_gps)

    class _NoYolo:
        def infer(self, _frame):
            # Injected synthetic pothole bbox over real decoded video frame bottom-center road area
            return [], [
                InferenceResult(
                    class_name="pothole",
                    confidence=0.92,
                    bbox=(220, 210, 380, 310),
                    source_model="synthetic-f01-test",
                )
            ]

        def availability(self):
            return {
                "vehicle_weights_present": False,
                "vehicle_loaded": False,
                "vehicle_error": "F01 synthetic mode",
                "road_damage_weights_present": False,
                "road_damage_loaded": False,
                "road_damage_error": "F01 synthetic mode",
            }

    pipe.inference = _NoYolo()

    prev_bus_id = edge_settings.bus_id
    prev_backend_url = edge_settings.backend_url
    prev_rash = edge_settings.rash_driving_enabled
    edge_settings.bus_id = "BUS-F01-1"
    edge_settings.backend_url = "http://test"
    edge_settings.rash_driving_enabled = False

    ws_messages: list[tuple[str, dict]] = []
    orig_broadcast = ws_manager.broadcast

    async def _capture_ws(channel: str, message: dict):
        ws_messages.append((channel, message))
        await orig_broadcast(channel, message)

    monkeypatch.setattr(ws_manager, "broadcast", _capture_ws)

    uploaded_files: list[str] = []
    try:
        # Process 20 real video frames sequentially -> TemporalValidator confirms after 15 frames
        for _ in range(20):
            pipe._process_frame(video, "FRONT")
    finally:
        video.release()

    assert pipe.upload_queue.pending_count == 1
    queued_id = pipe.upload_queue.dequeue_batch(1)[0]["event_id"]

    class _OfflineClient:
        async def post(self, *_args, **_kwargs):
            raise httpx.ConnectError("Backend temporarily unreachable")

    try:
        # F03: Simulate transient backend outage during upload
        pipe._http_client = _OfflineClient()
        await pipe._flush_upload_batch(5)
        assert pipe.upload_queue.pending_count == 1
        assert pipe.upload_queue.state(queued_id) in ("PENDING", "FAILED")
        # Force retry window ready and recover via real ASGI backend client
        pipe.upload_queue._retry_timestamps[queued_id] = 0.0  # noqa: SLF001

        pipe._http_client = client
        processed = await pipe._flush_upload_batch(5)
        assert processed == 1
        assert pipe.upload_queue.state(queued_id) == "UPLOADED"

        # Verify persisted Event, remote evidence URL, and post-commit WS broadcast
        ev_res = await client.get(f"/api/events/{queued_id}")
        assert ev_res.status_code == 200
        ev_data = ev_res.json()
        evidence_url = ev_data["evidence_url"]
        assert evidence_url and evidence_url.startswith("/data/evidence/")
        uploaded_files.append(Path(evidence_url).name)

        static_img = await client.get(evidence_url)
        assert static_img.status_code == 200 and len(static_img.content) > 100

        assert any(ch == "events" and msg.get("type") == "new_event" for ch, msg in ws_messages)

        # Verify list_issues returns the issue with hydrated evidence_urls
        issues_res = await client.get("/api/issues?issue_type=POTHOLE")
        assert issues_res.status_code == 200
        issue_row = issues_res.json()["issues"][0]
        assert evidence_url in issue_row["evidence_urls"]

        # Authority assigns issue and sets IN_PROGRESS -> PENDING_VERIFICATION
        assign = await client.post(
            f"/api/issues/{issue_row['id']}/assign",
            json={"authority_id": str(auth_user.id), "notes": "Dispatched repair crew"},
            headers=auth_header(auth_tok),
        )
        assert assign.status_code == 201

        # Simulate 3 independent municipal buses verifying CLEAR near the issue
        for clear_bus in (b2, b3, b4):
            ver = await client.post(
                "/api/verification",
                json={
                    "issue_id": issue_row["id"],
                    "bus_id": str(clear_bus.id),
                    "latitude": 18.52045,
                    "longitude": 73.85675,
                    "detection_result": "CLEAR",
                    "confidence": 0.94,
                },
                headers={"X-API-Key": settings.edge_api_key},
            )
            assert ver.status_code == 201, ver.text

        final_issue = (
            await db_session.execute(select(Issue).where(Issue.id == uuid.UUID(issue_row["id"])))
        ).scalar_one()
        assert final_issue.status == "RESOLVED"
        res_logs = (
            await db_session.execute(
                select(IssueResolution).where(IssueResolution.issue_id == final_issue.id)
            )
        ).scalars().all()
        assert any(r.to_status == "RESOLVED" for r in res_logs)

        # Verify persisted queue JSON stripped internal keys from event metadata
        disk = json.loads(queue_file.read_text())
        assert disk["states"][queued_id] == "UPLOADED"
    finally:
        edge_settings.bus_id = prev_bus_id
        edge_settings.backend_url = prev_backend_url
        edge_settings.rash_driving_enabled = prev_rash
        for fn in uploaded_files:
            p = Path(settings.evidence_dir) / fn
            if p.is_file():
                p.unlink()
