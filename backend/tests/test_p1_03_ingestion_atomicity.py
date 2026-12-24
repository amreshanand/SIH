"""Regression tests for TASK-P1-03:
- Idempotent sequential and concurrent duplicate event/incident submissions
- IntegrityError prevention (no HTTP 500 leaks)
- Single-transaction atomicity & rollback on failure
- WebSocket broadcasting strictly after database commit
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from backend.app.models import (
    AuditLog,
    Bus,
    Event,
    Incident,
    Issue,
    IssueEvent,
    IssueResolution,
    Notification,
    TrafficRecord,
)
from backend.app.websocket.manager import ws_manager
from tests.conftest import auth_header, create_bus_in_db


def _event_payload(
    event_id: str,
    event_type: str = "POTHOLE",
    lat: float = 18.525,
    lon: float = 73.865,
    bus: str = "BUS-P103-1",
) -> dict:
    return {
        "event_id": event_id,
        "event_type": event_type,
        "bus_id": bus,
        "camera_id": "FRONT",
        "severity": "HIGH",
        "confidence": 0.91,
        "latitude": lat,
        "longitude": lon,
        "metadata_json": {"model": "yolov8n", "gps_source": "NMEA"},
        "source": "EDGE_AI",
        "track_id": 55,
        "bbox": [10, 20, 110, 140],
        "source_model": "models/road_damage.pt",
        "track_age_frames": 18,
        "consecutive_frames": 6,
        "fused_score": 89.0,
        "road_overlap_ratio": 0.93,
    }


@pytest.mark.asyncio
async def test_incident_duplicate_id_is_idempotent_and_safe(
    client: AsyncClient,
    admin_token: str,
    db_session,
):
    bus = await create_bus_in_db("BUS-INC-DUP-1")
    payload = {
        "incident_id": "INC-DUP-001",
        "incident_type": "RASH_DRIVING",
        "bus_id": str(bus.id),
        "severity": "CRITICAL",
        "confidence": 0.94,
        "latitude": 18.531,
        "longitude": 73.844,
        "plate_text": "MH12AB1234",
        "plate_confidence": 0.89,
    }

    r1 = await client.post("/api/incidents", json=payload, headers=auth_header(admin_token))
    assert r1.status_code == 201, r1.text

    r2 = await client.post("/api/incidents", json=payload, headers=auth_header(admin_token))
    assert r2.status_code == 200, r2.text
    assert r2.json()["id"] == r1.json()["id"]
    assert r2.json()["incident_id"] == "INC-DUP-001"

    cnt = (
        await db_session.execute(
            select(func.count(Incident.id)).where(Incident.incident_id == "INC-DUP-001")
        )
    ).scalar_one()
    assert cnt == 1

    # Invalid foreign key bus_id must fail cleanly with 422 instead of 500 IntegrityError.
    bad_fk = dict(payload, incident_id="INC-BAD-FK-1", bus_id=str(uuid.uuid4()))
    r_bad = await client.post("/api/incidents", json=bad_fk, headers=auth_header(admin_token))
    assert r_bad.status_code == 422


@pytest.mark.asyncio
async def test_concurrent_duplicate_event_submissions_no_500_no_duplicate_rows(
    client: AsyncClient,
    admin_token: str,
    db_session,
):
    payload = _event_payload("EVT-CONC-001", bus="BUS-CONC-NEW")
    payload["metadata_json"] = {"vehicle_distribution": {"car": 2, "motorcycle": 1}}
    responses = await asyncio.gather(
        *(
            client.post("/api/events", json=payload, headers=auth_header(admin_token))
            for _ in range(5)
        )
    )
    statuses = [r.status_code for r in responses]
    assert all(code in (200, 201) for code in statuses), statuses
    assert statuses.count(201) == 1
    assert statuses.count(200) == 4

    row_ids = {r.json()["id"] for r in responses}
    assert len(row_ids) == 1

    assert (
        await db_session.execute(select(func.count(Event.id)).where(Event.event_id == "EVT-CONC-001"))
    ).scalar_one() == 1
    assert (
        await db_session.execute(select(func.count(Bus.id)).where(Bus.bus_number == "BUS-CONC-NEW"))
    ).scalar_one() == 1
    assert (
        await db_session.execute(select(func.count(TrafficRecord.id)))
    ).scalar_one() == 1
    issue = (
        await db_session.execute(select(Issue).where(Issue.issue_type == "POTHOLE"))
    ).scalar_one()
    assert issue.observation_count == 1


@pytest.mark.asyncio
async def test_concurrent_duplicate_incident_submissions_no_500_no_duplicate_rows(
    client: AsyncClient,
    admin_token: str,
    db_session,
):
    bus = await create_bus_in_db("BUS-INC-CONC-1")
    payload = {
        "incident_id": "INC-CONC-001",
        "incident_type": "COLLISION",
        "bus_id": str(bus.id),
        "severity": "HIGH",
        "confidence": 0.90,
        "latitude": 18.540,
        "longitude": 73.850,
    }
    responses = await asyncio.gather(
        *(
            client.post("/api/incidents", json=payload, headers=auth_header(admin_token))
            for _ in range(5)
        )
    )
    statuses = [r.status_code for r in responses]
    assert all(code in (200, 201) for code in statuses), statuses
    assert statuses.count(201) == 1
    assert statuses.count(200) == 4
    assert len({r.json()["id"] for r in responses}) == 1
    assert (
        await db_session.execute(
            select(func.count(Incident.id)).where(Incident.incident_id == "INC-CONC-001")
        )
    ).scalar_one() == 1


@pytest.mark.asyncio
async def test_event_ingestion_rolls_back_atomically_and_never_broadcasts_on_failure(
    client: AsyncClient,
    admin_token: str,
    db_session,
    monkeypatch: pytest.MonkeyPatch,
):
    """If any sub-step fails mid-ingestion, Event/Traffic/Audit/Issue rows all roll back and WS is silent."""
    from backend.app.services import issue_service

    broadcasts: list[tuple[str, dict]] = []

    async def _record_broadcast(channel: str, message: dict) -> None:
        broadcasts.append((channel, message))

    async def _boom(*_args, **_kwargs):
        raise RuntimeError("Simulated mid-transaction issue persistence failure")

    monkeypatch.setattr(ws_manager, "broadcast", _record_broadcast)
    monkeypatch.setattr(issue_service, "create_or_merge_issue", _boom)

    payload = _event_payload("EVT-ROLLBACK-001", bus="BUS-ROLLBACK-1")
    with pytest.raises(RuntimeError, match="Simulated mid-transaction"):
        await client.post("/api/events", json=payload, headers=auth_header(admin_token))

    assert broadcasts == []
    assert (
        await db_session.execute(select(func.count(Event.id)).where(Event.event_id == "EVT-ROLLBACK-001"))
    ).scalar_one() == 0
    assert (await db_session.execute(select(func.count(TrafficRecord.id)))).scalar_one() == 0
    assert (
        await db_session.execute(
            select(func.count(AuditLog.id)).where(AuditLog.entity_id == "EVT-ROLLBACK-001")
        )
    ).scalar_one() == 0
    assert (await db_session.execute(select(func.count(Issue.id)))).scalar_one() == 0
    assert (await db_session.execute(select(func.count(IssueEvent.id)))).scalar_one() == 0
    assert (await db_session.execute(select(func.count(IssueResolution.id)))).scalar_one() == 0
    assert (await db_session.execute(select(func.count(Notification.id)))).scalar_one() == 0


@pytest.mark.asyncio
async def test_websocket_broadcasts_only_after_commit_and_stays_silent_on_duplicate(
    client: AsyncClient,
    admin_token: str,
    db_session,
    monkeypatch: pytest.MonkeyPatch,
):
    from backend.app.services import notification_service
    from tests.conftest import create_user_in_db

    await create_user_in_db("auth_road_ws", "AUTHORITY", "authpass123")

    commit_seen: list[str] = []
    real_broadcast = ws_manager.broadcast

    async def _spy_broadcast(channel: str, message: dict) -> None:
        # Query DB in a fresh check session to prove rows are committed BEFORE WS broadcast runs.
        ev = (
            await db_session.execute(select(Event).where(Event.event_id == "EVT-WS-ORDER-1"))
        ).scalar_one_or_none()
        if ev is not None:
            commit_seen.append(f"{channel}:{message.get('type')}")
        await real_broadcast(channel, message)

    monkeypatch.setattr(ws_manager, "broadcast", _spy_broadcast)
    # Keep unused import quiet / satisfy typecheck
    assert callable(notification_service.create_incident_notification)

    payload = _event_payload("EVT-WS-ORDER-1", bus="BUS-WS-1")
    r1 = await client.post("/api/events", json=payload, headers=auth_header(admin_token))
    assert r1.status_code == 201
    assert "events:new_event" in commit_seen
    assert "events:new_issue" in commit_seen

    before_dup = len(commit_seen)
    r2 = await client.post("/api/events", json=payload, headers=auth_header(admin_token))
    assert r2.status_code == 200
    assert len(commit_seen) == before_dup
