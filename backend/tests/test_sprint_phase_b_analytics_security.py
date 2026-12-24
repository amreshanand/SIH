"""Regression tests for Phase B hardening:
- Unified road_health formula across /analytics/road-health and /analytics/insights
- Full coverage of all 8 /api/analytics/* endpoints + dashboard stats
- Bus lookup by UUID and bus_number on GET /api/buses/{bus_id} & /cameras
- Bounded SlidingWindowLimiter key eviction + X-Request-ID correlation header
- Strict EventCreate.metadata_json['classification'] validation (HTTP 422 on invalid payload)
- Road chunk historical defect count, last_inspection_at, traffic density, configurable chunk size & repair priority
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from backend.app.core.ratelimit import SlidingWindowLimiter
from backend.app.models import Camera, Issue, TrafficRecord
from backend.app.services.road_chunking_service import (
    RoadChunkService,
    road_chunk_service,
)
from tests.conftest import auth_header, create_bus_in_db


@pytest.mark.asyncio
async def test_analytics_all_endpoints_and_unified_road_health(
    client: AsyncClient,
    admin_token: str,
    db_session,
):
    bus = await create_bus_in_db("ANA-SYNC-01")
    chunk_0 = road_chunk_service.chunks[0]

    # Seed traffic record near chunk_0 and an event to exercise all analytics + repair priority
    db_session.add(
        TrafficRecord(
            bus_id=bus.id,
            latitude=chunk_0["center_lat"],
            longitude=chunk_0["center_lon"],
            road_segment=chunk_0["chunk_name"],
            vehicle_count=34,
            vehicle_distribution={"car": 20, "motorcycle": 14},
            average_speed=14.5,
            congestion_score=80.0,
            bus_speed=13.0,
        )
    )
    await db_session.commit()

    ev = await client.post(
        "/api/events",
        json={
            "event_id": "EVT-ANA-ALL-1",
            "event_type": "POTHOLE",
            "bus_id": bus.bus_number,
            "severity": "CRITICAL",
            "confidence": 0.93,
            "latitude": chunk_0["center_lat"],
            "longitude": chunk_0["center_lon"],
            "bbox": [80, 120, 200, 220],
            "source_model": "analytics-test",
            "track_id": 401,
        },
        headers=auth_header(admin_token),
    )
    assert ev.status_code == 201

    rh_res = await client.get("/api/analytics/road-health")
    ins_res = await client.get("/api/analytics/insights")
    assert rh_res.status_code == 200 and ins_res.status_code == 200
    assert rh_res.json()["roads"] == ins_res.json()["road_health"]

    for ep in (
        "/api/analytics/route-performance",
        "/api/analytics/od-matrix",
        "/api/analytics/route-delays",
        "/api/analytics/infrastructure",
        "/api/analytics/defect-trends",
        "/api/analytics/classification-summary",
        "/api/dashboard/stats",
    ):
        r = await client.get(ep)
        assert r.status_code == 200, f"{ep} failed: {r.text}"

    # Verify chunk metrics include historical count, inspection timestamp & traffic density
    chk_res = await client.get(f"/api/chunks?chunk_id={chunk_0['chunk_id']}")
    assert chk_res.status_code == 200
    chk = chk_res.json()["chunks"][0]
    assert chk["historical_defect_count"] >= 1
    assert chk["last_inspection_at"] is not None
    # Only the 1 real seeded TrafficRecord exists (no fabricated defaults on POTHOLE event).
    assert chk["traffic_sample_count"] == 1
    assert chk["congestion_score_avg"] > 50.0
    assert chk["maintenance_priority_score"] > 45.0

    # Verify repair_priority_score stored on Issue includes congestion boost (> base 80 for CRITICAL)
    iss = (
        await db_session.execute(select(Issue).where(Issue.latitude == chunk_0["center_lat"]))
    ).scalar_one()
    assert iss.metadata_json.get("repair_priority_score", 0) > 80.0
    assert iss.metadata_json.get("congestion_score", 0) > 50.0


@pytest.mark.asyncio
async def test_configurable_100m_chunk_granularity_vs_500m_default():
    c500 = RoadChunkService(chunk_size_m=500.0)
    c100 = RoadChunkService(chunk_size_m=100.0)
    assert len(c500.chunks) == 206
    assert len(c100.chunks) > len(c500.chunks) * 3


@pytest.mark.asyncio
async def test_bus_lookup_by_number_and_cameras(
    client: AsyncClient,
    db_session,
):
    bus = await create_bus_in_db("BUS-REF-77")
    cam = Camera(bus_id=bus.id, position="FRONT", status="ONLINE", stream_url="/dev/video0")
    db_session.add(cam)
    await db_session.commit()

    by_num = await client.get(f"/api/buses/{bus.bus_number}")
    assert by_num.status_code == 200
    assert by_num.json()["id"] == str(bus.id)

    cams = await client.get(f"/api/buses/{bus.bus_number}/cameras")
    assert cams.status_code == 200
    assert len(cams.json()) == 1
    assert cams.json()[0]["position"] == "FRONT"


@pytest.mark.asyncio
async def test_event_metadata_classification_validation_and_request_id(
    client: AsyncClient,
    admin_token: str,
):
    # Valid custom X-Request-ID is echoed back
    h_res = await client.get("/health", headers={"X-Request-ID": "trace-abc-123"})
    assert h_res.status_code == 200
    assert h_res.headers.get("X-Request-ID") == "trace-abc-123"

    # Malformed metadata_json.classification fails schema validation with 422
    bad_ev = await client.post(
        "/api/events",
        json={
            "event_id": f"EVT-BAD-CLF-{int(datetime.now(UTC).timestamp())}",
            "event_type": "POTHOLE",
            "bus_id": "BUS-CLF-ERR",
            "severity": "MEDIUM",
            "confidence": 0.85,
            "latitude": 18.52,
            "longitude": 73.85,
            "bbox": [10, 20, 60, 80],
            "source_model": "test",
            "track_id": 1,
            "metadata_json": {"classification": {"confidence": "not-a-float"}},
        },
        headers=auth_header(admin_token),
    )
    assert bad_ev.status_code == 422


def test_sliding_window_limiter_bounds_key_memory():
    limiter = SlidingWindowLimiter(max_requests=5, window_seconds=60, max_keys=100)
    for i in range(150):
        limiter.check(f"10.0.0.{i}")
    assert len(limiter._hits) <= 100
