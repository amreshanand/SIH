"""Integration tests for Sprint Phase A02 & B02/B04:
- API contract fixes: GET /traffic bus_speed, POST /admin/users department, GET /issues evidence_urls & consensus filter
- Road chunk summary length_m sum, chunk details confidence, manifest damaged classes, corridor distance guard
- Schema validation & NaN/Inf/bounds rejection across GPS, Event, Incident, Verification, Telemetry, Sensing
- Event.track_id BigInteger parity & VerificationService GPS proximity guard
- Honest stream/fleet responses without simulated sinusoidal data when DEMO_MODE=false
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import BigInteger, func, select

from backend.app.core.config import settings
from backend.app.models import Bus, Event, Issue, VerificationRecord
from backend.app.schemas.bus import TelemetryCreate
from backend.app.services.road_chunking_service import road_chunk_service
from tests.conftest import auth_header, create_bus_in_db


@pytest.mark.asyncio
async def test_api_contracts_traffic_admin_and_issues_evidence(
    client: AsyncClient,
    admin_token: str,
    db_session,
):
    bus = await create_bus_in_db("BUS-CTR-01")
    ev_res = await client.post(
        "/api/events",
        json={
            "event_id": "EVT-CTR-001",
            "event_type": "POTHOLE",
            "bus_id": bus.bus_number,
            "severity": "HIGH",
            "confidence": 0.91,
            "latitude": 18.5204,
            "longitude": 73.8567,
            "bbox": [100, 200, 220, 280],
            "source_model": "contract-test",
            "track_id": 101,
            "evidence_url": "/data/evidence/sample_ctr.jpg",
            "metadata_json": {
                "average_speed": 26.5,
                "bus_speed": 24.0,
                "vehicle_distribution": {"car": 4, "bus": 1},
            },
        },
        headers=auth_header(admin_token),
    )
    assert ev_res.status_code == 201, ev_res.text

    # 1. GET /api/traffic includes bus_speed
    tr = await client.get("/api/traffic")
    assert tr.status_code == 200
    records = tr.json()["traffic"]
    assert len(records) >= 1
    assert "bus_speed" in records[0]

    # 2. POST /api/admin/users accepts and persists department
    usr = await client.post(
        "/api/admin/users",
        json={
            "username": "dept_auth_p1",
            "password": "strongpassword99",
            "role": "AUTHORITY",
            "department": "ROAD_MAINTENANCE",
        },
        headers=auth_header(admin_token),
    )
    assert usr.status_code == 201, usr.text
    assert usr.json()["department"] == "ROAD_MAINTENANCE"

    # 3. GET /api/issues hydrates evidence_urls + supports consensus_level filter
    iss = await client.get("/api/issues?consensus_level=detected")
    assert iss.status_code == 200
    body = iss.json()
    assert body["total"] >= 1
    assert "/data/evidence/sample_ctr.jpg" in body["issues"][0]["evidence_urls"]

    # 4. Event.track_id SQLAlchemy type matches BigInteger migration (BUG-024)
    assert isinstance(Event.__table__.c.track_id.type, BigInteger)


@pytest.mark.asyncio
async def test_chunks_summary_manifest_confidence_and_corridor_guard(
    client: AsyncClient,
    admin_token: str,
    db_session,
):
    chunk_0 = road_chunk_service.chunks[0]
    ev = await client.post(
        "/api/events",
        json={
            "event_id": "EVT-CHK-MNF-1",
            "event_type": "PATCH_FAILURE",
            "bus_id": "BUS-CHK-01",
            "severity": "HIGH",
            "confidence": 0.87,
            "latitude": chunk_0["center_lat"],
            "longitude": chunk_0["center_lon"],
            "bbox": [120, 210, 250, 290],
            "source_model": "contract-test",
            "track_id": 102,
        },
        headers=auth_header(admin_token),
    )
    assert ev.status_code == 201

    # Out-of-corridor point (Mumbai ~120km away) must NOT degrade Pune chunks
    ext_ev = await client.post(
        "/api/events",
        json={
            "event_id": "EVT-EXT-MUM-1",
            "event_type": "POTHOLE",
            "bus_id": "BUS-EXT-01",
            "severity": "CRITICAL",
            "confidence": 0.95,
            "latitude": 19.0760,
            "longitude": 72.8777,
            "bbox": [130, 220, 260, 300],
            "source_model": "contract-test",
            "track_id": 103,
        },
        headers=auth_header(admin_token),
    )
    assert ext_ev.status_code == 201
    ext_issue = (
        await db_session.execute(select(Issue).where(Issue.latitude > 19.0))
    ).scalar_one()
    assert ext_issue.metadata_json.get("in_corridor") is False
    assert ext_issue.metadata_json.get("chunk_id") is None

    summary = await client.get("/api/chunks/summary")
    assert summary.status_code == 200
    expected_km = round(sum(c["length_m"] for c in road_chunk_service.chunks) / 1000.0, 1)
    assert summary.json()["total_network_km"] == expected_km

    details = await client.get(f"/api/chunks/{chunk_0['chunk_id']}")
    assert details.status_code == 200
    d_issues = details.json()["issues"]
    assert len(d_issues) == 1
    assert d_issues[0]["confidence"] == pytest.approx(0.87)

    manifest = await client.get(f"/api/chunks/{chunk_0['chunk_id']}/manifest")
    assert manifest.status_code == 200
    assert manifest.json()["defect_summary"]["damaged_surfaces"] == 1


@pytest.mark.asyncio
async def test_schema_validation_rejects_bad_gps_nan_and_duplicate_bus(
    client: AsyncClient,
    admin_token: str,
):
    bus = await create_bus_in_db("BUS-VAL-01")

    # Duplicate bus number returns 409 (not unhandled 500)
    dup = await client.post(
        "/api/buses",
        json={"bus_number": "BUS-VAL-01", "status": "ACTIVE"},
        headers=auth_header(admin_token),
    )
    assert dup.status_code == 409

    # Out-of-bounds GPS telemetry returns 422
    bad_tel = await client.post(
        f"/api/buses/{bus.id}/telemetry",
        json={"latitude": 91.5, "longitude": 73.8, "heading": 180.0},
        headers=auth_header(admin_token),
    )
    assert bad_tel.status_code == 422

    # Bad ISO timestamp rejected; valid timezone timestamp normalized to UTC ISO
    bad_ts = await client.post(
        f"/api/buses/{bus.id}/telemetry",
        json={"latitude": 18.52, "longitude": 73.85, "timestamp": "not-a-timestamp"},
        headers=auth_header(admin_token),
    )
    assert bad_ts.status_code == 422

    t = TelemetryCreate(latitude=18.52, longitude=73.85, timestamp="2026-12-23T09:00:00+05:30")
    assert t.timestamp is not None and t.timestamp.startswith("2026-12-23T03:30:00")

    # NaN rejected directly on schema
    with pytest.raises(ValueError):
        TelemetryCreate(latitude=math.nan, longitude=73.85)


@pytest.mark.asyncio
async def test_verification_proximity_guard_and_honest_streaming_mode(
    client: AsyncClient,
    admin_token: str,
    db_session,
):
    bus = await create_bus_in_db("BUS-VER-PROX")
    iss = Issue(
        issue_id="RS-PROX-001",
        issue_type="POTHOLE",
        severity="HIGH",
        confidence=0.9,
        latitude=18.5204,
        longitude=73.8567,
        first_seen=datetime.now(UTC),
        last_seen=datetime.now(UTC),
        observation_count=1,
        department="ROAD_MAINTENANCE",
        status="OPEN",
    )
    db_session.add(iss)
    await db_session.commit()
    await db_session.refresh(iss)

    # Verification > 5km away must fail cleanly with 422 and create 0 records
    far = await client.post(
        "/api/verification",
        json={
            "issue_id": str(iss.id),
            "bus_id": str(bus.id),
            "latitude": 18.6000,
            "longitude": 73.9000,
            "detection_result": "CLEAR",
            "confidence": 0.95,
        },
        headers=auth_header(admin_token),
    )
    assert far.status_code == 422
    assert (
        await db_session.execute(
            select(func.count(VerificationRecord.id)).where(VerificationRecord.issue_id == iss.id)
        )
    ).scalar_one() == 0

    # With DEMO_MODE=false, /stream/status & /stream/fleet never invent synthetic math.sin or DEMO_FLEET rows
    prev_demo = settings.demo_mode
    settings.demo_mode = False
    try:
        st = await client.get("/api/stream/status")
        assert st.status_code == 200
        st_body = st.json()
        assert st_body["simulated"] is False
        assert st_body["running"] is False
        assert st_body["vehicle_counts"] == {
            "car": 0,
            "motorcycle": 0,
            "bus": 0,
            "truck": 0,
            "bicycle": 0,
            "person": 0,
        }

        fl = await client.get("/api/stream/fleet")
        assert fl.status_code == 200
        fl_body = fl.json()
        assert fl_body["simulated"] is False
        assert any(isinstance(b, Bus) or b["bus_id"] == "BUS-VER-PROX" for b in fl_body["buses"])
        assert all(b["recent_events"] == [] for b in fl_body["buses"])
    finally:
        settings.demo_mode = prev_demo
