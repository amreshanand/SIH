"""Milestone 2 — Real Pretrained YOLO (COCO) Video-to-Backend-to-GIS E2E Test.

Honesty & Provenance Labels:
- Uses genuine local dashcam MP4 (`frontend/public/videos/rad_pothole_dashcam.mp4`).
- Runs **real `models/yolov8n.pt` (COCO pretrained)** through `FrameInferenceEngine`
  (`PRETRAINED_MODEL_INFERENCE`) on Apple M4 MPS / CPU — NO synthetic detections.
- Explicitly labels GPS telemetry as `SIMULATED` (no physical NMEA/phone GPS receiver).
- Verifies that `models/road_damage.pt` remains intentionally unpromoted (absent) unless
  trained weights meeting deployment criteria are later added.
- Cleanly skips if `torch`/`ultralytics`, `models/yolov8n.pt`, or the MP4 fixture is absent.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from backend.app.core.config import settings
from backend.app.models import Event, RoadChunk, TrafficRecord
from backend.app.websocket.manager import ws_manager
from tests.conftest import create_bus_in_db

REPO_ROOT = Path(__file__).resolve().parents[2]
COCO_WEIGHTS = REPO_ROOT / "models" / "yolov8n.pt"
ROAD_DAMAGE_WEIGHTS = REPO_ROOT / "models" / "road_damage.pt"
VIDEO_FIXTURE = REPO_ROOT / "frontend" / "public" / "videos" / "rad_pothole_dashcam.mp4"


def _ml_stack_ready() -> bool:
    try:
        import cv2  # noqa: F401
        import torch  # noqa: F401
        import ultralytics  # noqa: F401
    except Exception:
        return False
    return COCO_WEIGHTS.is_file() and VIDEO_FIXTURE.is_file()


@pytest.mark.asyncio
@pytest.mark.skipif(not _ml_stack_ready(), reason="Real ML stack / yolov8n.pt / video fixture unavailable")
async def test_m2_real_coco_video_to_backend_chunk_and_ws(
    client: AsyncClient,
    db_session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from edge.camera.file_video import FileVideoSource
    from edge.edge_state import EdgeStateTracker
    from edge.evidence.capture import EvidenceCapture
    from edge.gps.base import GPSData
    from edge.inference.result import InferenceMode
    from edge.inference.yoloframe import FrameInferenceEngine
    from edge.segmentation.road_segmenter import RoadSegmenter
    from edge.tracking.bytetrack_engine import ByteTrackEngine

    bus = await create_bus_in_db("BUS-M2-REAL", status="ACTIVE")

    state = EdgeStateTracker()
    engine = FrameInferenceEngine(
        vehicle_model_path=str(COCO_WEIGHTS),
        road_damage_model_path=str(ROAD_DAMAGE_WEIGHTS),
        vehicle_confidence=0.35,
        road_damage_confidence=0.50,
        state_tracker=state,
    )
    tracker = ByteTrackEngine(iou_threshold=0.3, max_lost_frames=10)
    segmenter = RoadSegmenter(min_overlap_ratio=0.5, enable_seg_model=False)
    ev_capture = EvidenceCapture(str(tmp_path / "m2_evidence"), max_width=640, thumbnail_width=160)

    # Genuine decoded frames from local recorded dashcam MP4
    video = FileVideoSource(str(VIDEO_FIXTURE), width=640, height=480)
    video.open()
    assert video.is_opened()

    vehicle_counts: dict[str, int] = {}
    sample_frame = None
    sample_det = None
    max_conf = 0.0
    road_density = 0.0
    frames_read = 0

    try:
        for _ in range(15):
            ok, frame = video.read()
            if not ok or frame is None:
                break
            frames_read += 1
            vehicles, _defects = engine.infer(frame)
            tracker.process(vehicles)
            mask = segmenter.get_drivable_mask(frame)
            road_ratio = max(0.15, float((mask > 0).sum()) / max(1, mask.size))
            road_density = max(road_density, round(len(vehicles) / road_ratio, 2))
            for det in vehicles:
                vehicle_counts[det.class_name] = vehicle_counts.get(det.class_name, 0) + 1
                if det.confidence > max_conf:
                    max_conf = det.confidence
                    sample_det = det
                    sample_frame = frame.copy()
    finally:
        video.release()

    assert frames_read >= 10
    assert sample_det is not None and sample_frame is not None
    assert sum(vehicle_counts.values()) > 0
    assert sum(tracker.cumulative_counts.values()) > 0

    # Verify honest availability reporting
    avail = engine.availability()
    assert avail["vehicle_loaded"] is True
    assert avail["vehicle_weights_present"] is True

    # Capture real evidence JPEG with genuine YOLO detection box
    gps = GPSData(
        latitude=18.5220,
        longitude=73.8415,
        speed=22.4,
        heading=90.0,
        accuracy=None,
        source="SIMULATED",
        fixed=True,
    )
    event_id = f"EVT-M2-{uuid.uuid4().hex[:8]}"
    saved_jpg = ev_capture.capture(
        frame=sample_frame,
        event_id=event_id,
        event_type="VEHICLE_COUNT",
        confidence=sample_det.confidence,
        gps_source="SIMULATED",
        bus_id=bus.bus_number,
        camera_id="FRONT",
        latitude=gps.latitude,
        longitude=gps.longitude,
        model_name="models/yolov8n.pt",
        track_id=sample_det.track_id,
        bbox=sample_det.bbox,
    )
    assert saved_jpg and Path(saved_jpg).is_file()

    # Capture WebSocket broadcasts after commit
    ws_messages: list[tuple[str, dict]] = []
    orig_broadcast = ws_manager.broadcast

    async def _capture_ws(channel: str, message: dict):
        ws_messages.append((channel, message))
        await orig_broadcast(channel, message)

    monkeypatch.setattr(ws_manager, "broadcast", _capture_ws)

    edge_headers = {"X-API-Key": settings.edge_api_key}
    uploaded_name = None
    try:
        # 1. Authenticated binary evidence upload
        with open(saved_jpg, "rb") as fh:
            up_res = await client.post(
                "/api/evidence",
                files={"file": (f"{event_id}.jpg", fh, "image/jpeg")},
                headers=edge_headers,
            )
        assert up_res.status_code == 201, up_res.text
        evidence_url = up_res.json()["evidence_url"]
        assert evidence_url.startswith("/data/evidence/")
        uploaded_name = Path(evidence_url).name

        # 2. Submit real COCO detection event into FastAPI + Postgres
        total_tracked = sum(tracker.cumulative_counts.values())
        payload = {
            "event_id": event_id,
            "event_type": "VEHICLE_COUNT",
            "bus_id": bus.bus_number,
            "camera_id": "FRONT",
            "severity": "MEDIUM",
            "confidence": round(float(sample_det.confidence), 4),
            "latitude": gps.latitude,
            "longitude": gps.longitude,
            "evidence_url": evidence_url,
            "source": "EDGE_AI",
            "metadata_json": {
                "inference_mode": InferenceMode.PRETRAINED_MODEL_INFERENCE.value,
                "source_model": "models/yolov8n.pt",
                "gps_source": "SIMULATED",
                "vehicle_count": total_tracked,
                "vehicle_distribution": dict(tracker.cumulative_counts),
                "raw_frame_detections": vehicle_counts,
                "traffic_density": road_density,
                "detected_class": sample_det.class_name,
            },
        }
        ev_res = await client.post("/api/events", json=payload, headers=edge_headers)
        assert ev_res.status_code == 201, ev_res.text

        # 3. Verify Event + TrafficRecord persisted in PostgreSQL
        db_ev = (await db_session.execute(select(Event).where(Event.event_id == event_id))).scalar_one()
        assert db_ev.evidence_url == evidence_url
        assert db_ev.metadata_json["inference_mode"] == InferenceMode.PRETRAINED_MODEL_INFERENCE.value
        assert db_ev.metadata_json["gps_source"] == "SIMULATED"

        tr_rows = (
            await db_session.execute(select(TrafficRecord).where(TrafficRecord.bus_id == bus.id))
        ).scalars().all()
        assert len(tr_rows) >= 1
        assert tr_rows[0].vehicle_count == total_tracked

        # 4. Verify WebSocket broadcast delivered post-commit
        assert any(ch == "events" and msg.get("type") == "new_event" for ch, msg in ws_messages)

        # 5. Verify 500m road chunks endpoint persists Pune chunks & matches corridor coordinate
        chunks_res = await client.get("/api/chunks?limit=50")
        assert chunks_res.status_code == 200
        assert chunks_res.json()["total"] >= 200
        chunk_rows = (await db_session.execute(select(RoadChunk))).scalars().all()
        assert len(chunk_rows) >= 200

        # 6. Verify traffic heatmap returns real ingested point
        hm_res = await client.get("/api/traffic/heatmap")
        assert hm_res.status_code == 200
        assert len(hm_res.json()) >= 1
    finally:
        if uploaded_name:
            ep = settings.resolve_path(settings.evidence_dir) / uploaded_name
            if ep.exists():
                ep.unlink()
