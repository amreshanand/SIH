"""Tests for TASK-P1-04: PostGIS migration ordering, spatial queries,
Haversine fallback, persisted road_chunks, and chunk SQL pagination.

Note: Live PostGIS execution tests explicitly skip with a BLOCKED reason when the
host PostgreSQL instance lacks the `postgis` extension (never masquerading as a
PostGIS pass via Haversine).
"""

from __future__ import annotations

import importlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from httpx import AsyncClient
from sqlalchemy import func, select, text

from backend.app.models import Issue, RoadChunk
from backend.app.services import spatial
from backend.app.services.road_chunking_service import road_chunk_service


def _alembic_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "alembic.ini"


def test_alembic_single_head_and_postgis_migration_ordering():
    """Verify 3a4b5c6d7e8f checks pg_available_extensions BEFORE CREATE EXTENSION and single head."""
    cfg = AlembicConfig(str(_alembic_dir()))
    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == ["a1b2c3d4e5f6"]

    rev_3a = importlib.import_module(
        "backend.alembic.versions.3a4b5c6d7e8f_postgis_geometry_columns"
    )
    src_3a = Path(rev_3a.__file__).read_text(encoding="utf-8")
    assert "pg_available_extensions" in src_3a
    assert "geography(Point, 4326)" in src_3a
    assert "USING gist (geog)" in src_3a
    assert "urbansense_sync_geog" in src_3a
    assert src_3a.index("pg_available_extensions") < src_3a.index("CREATE EXTENSION IF NOT EXISTS postgis")

    rev_a1 = importlib.import_module(
        "backend.alembic.versions.a1b2c3d4e5f6_postgis_spatial_and_road_chunks"
    )
    src_a1 = Path(rev_a1.__file__).read_text(encoding="utf-8")
    assert rev_a1.down_revision == "9b0c1d2e3f4a"
    assert "road_chunks" in src_a1
    assert "ix_issues_metadata_chunk_id" in src_a1
    assert "geography(LineString, 4326)" in src_a1


@pytest.mark.asyncio
async def test_spatial_fallback_works_truthfully_when_postgis_unavailable(db_session):
    pg = await spatial.postgis_available(db_session)
    if pg:
        pytest.skip("PostGIS IS installed — fallback path skipped on PostGIS host")
    assert await spatial.spatial_engine(db_session) == "haversine"
    assert await spatial.clustering_available(db_session) is False
    dist = await spatial.distance_m_async(18.5204, 73.8567, 18.5213, 73.8567, db_session)
    assert 95.0 <= dist <= 105.0
    assert await spatial.within_m(18.5204, 73.8567, 18.5205, 73.8567, 25.0, db_session) is True
    assert await spatial.within_m(18.5204, 73.8567, 18.5300, 73.8567, 50.0, db_session) is False


@pytest.mark.asyncio
async def test_postgis_sql_query_builder_and_table_whitelist():
    """Unit check on PostGIS SQL generation and table-name SQL-injection guard."""
    mock_db = MagicMock()
    mock_res = MagicMock()
    mock_res.fetchall.return_value = []
    mock_db.execute = AsyncMock(return_value=mock_res)

    await spatial.find_nearby_issues_postgis(
        mock_db,
        issue_type="POTHOLE",
        statuses=["OPEN"],
        latitude=18.52,
        longitude=73.85,
        radius_m=30.0,
    )
    sql_text = str(mock_db.execute.call_args[0][0])
    assert "ST_DWithin(geog," in sql_text
    assert "ST_Distance(geog," in sql_text
    assert "4326)::geography" in sql_text

    with pytest.raises(ValueError, match="Unsupported spatial table"):
        await spatial.sync_geog_point(
            mock_db, "users; DROP TABLE issues; --", "00000000-0000-0000-0000-000000000000", 18.5, 73.8
        )


@pytest.mark.asyncio
async def test_live_postgis_columns_srid_gist_proximity_and_distance(db_session):
    """Requires actual PostGIS extension on PostgreSQL; marks BLOCKED (skipped) when absent."""
    if not await spatial.postgis_available(db_session):
        pytest.skip("BLOCKED: PostGIS extension unavailable on local PostgreSQL 16.16 instance")

    # 1. Verify SRID=4326 geography(Point, 4326) columns and GiST indexes
    srid = (
        await db_session.execute(
            text(
                "SELECT srid, type FROM geography_columns "
                "WHERE f_table_name = 'issues' AND f_geometry_column = 'geog'"
            )
        )
    ).fetchone()
    assert srid is not None and srid[0] == 4326 and srid[1].upper() == "POINT"

    gist_row = (
        await db_session.execute(
            text(
                "SELECT indexname FROM pg_indexes "
                "WHERE tablename = 'issues' AND indexname = 'ix_issues_geog_gist'"
            )
        )
    ).fetchone()
    assert gist_row is not None

    # 2. Verify distance + proximity queries execute via PostGIS
    dist = await spatial.distance_m_async(18.5204, 73.8567, 18.5213, 73.8567, db_session)
    assert 95.0 <= dist <= 105.0
    assert await spatial.within_m(18.5204, 73.8567, 18.5205, 73.8567, 25.0, db_session) is True

    iss = Issue(
        issue_id="RS-PGIS-001",
        issue_type="POTHOLE",
        severity="HIGH",
        confidence=0.92,
        latitude=18.5204,
        longitude=73.8567,
        status="OPEN",
    )
    db_session.add(iss)
    await db_session.flush()
    await spatial.sync_geog_point(db_session, "issues", iss.id, iss.latitude, iss.longitude)

    nearby = await spatial.find_nearby_issues_postgis(
        db_session,
        issue_type="POTHOLE",
        statuses=["OPEN"],
        latitude=18.5205,
        longitude=73.8567,
        radius_m=30.0,
    )
    assert any(row[0] == iss.id for row in nearby)


@pytest.mark.asyncio
async def test_road_chunks_persisted_500m_and_filtered_paginated(
    client: AsyncClient,
    db_session,
):
    """Verify all 206 existing 500m Pune chunks persist cleanly in PostgreSQL and paginate after filter."""
    r = await client.get("/api/chunks?corridor_id=FC_ROAD_VIMAN_NAGAR&skip=2&limit=5")
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["chunks"]) == 5
    assert body["total"] > 5
    assert body["total_unfiltered"] == 206
    assert all(c["corridor_id"] == "FC_ROAD_VIMAN_NAGAR" for c in body["chunks"])
    assert all(c["length_m"] > 0 for c in body["chunks"])

    persisted_count = (await db_session.execute(select(func.count(RoadChunk.id)))).scalar_one()
    assert persisted_count == 206

    single = await client.get("/api/chunks?chunk_id=CHK-FCR-001")
    assert single.status_code == 200
    assert single.json()["total"] == 1
    assert single.json()["chunks"][0]["chunk_id"] == "CHK-FCR-001"


@pytest.mark.asyncio
async def test_issues_chunk_id_sql_filtering_before_pagination_and_total(
    client: AsyncClient,
    db_session,
):
    """chunk_id filtering on /api/issues runs BEFORE LIMIT/OFFSET and returns accurate total."""
    chunk_a = road_chunk_service.chunks[0]
    chunk_b = road_chunk_service.chunks[10]
    base_time = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)

    # 3 older tagged issues + 1 older untagged ORM issue belonging to chunk_a
    for idx in range(3):
        db_session.add(
            Issue(
                issue_id=f"RS-P104-A{idx}",
                issue_type="POTHOLE",
                severity="HIGH",
                confidence=0.9,
                latitude=chunk_a["center_lat"],
                longitude=chunk_a["center_lon"],
                status="OPEN",
                metadata_json={"chunk_id": chunk_a["chunk_id"]},
                created_at=base_time + timedelta(minutes=idx),
            )
        )
    db_session.add(
        Issue(
            issue_id="RS-P104-A-UNTAGGED",
            issue_type="POTHOLE",
            severity="MEDIUM",
            confidence=0.85,
            latitude=chunk_a["center_lat"],
            longitude=chunk_a["center_lon"],
            status="OPEN",
            metadata_json={"seed": True},  # no chunk_id key
            created_at=base_time + timedelta(minutes=3),
        )
    )
    # 5 newer issues in chunk_b that previously starved limit=2 for chunk_a
    for idx in range(5):
        db_session.add(
            Issue(
                issue_id=f"RS-P104-B{idx}",
                issue_type="ROAD_CRACK",
                severity="LOW",
                confidence=0.8,
                latitude=chunk_b["center_lat"],
                longitude=chunk_b["center_lon"],
                status="OPEN",
                metadata_json={"chunk_id": chunk_b["chunk_id"]},
                created_at=base_time + timedelta(hours=2, minutes=idx),
            )
        )
    await db_session.commit()

    page1 = await client.get(f"/api/issues?chunk_id={chunk_a['chunk_id']}&skip=0&limit=2")
    assert page1.status_code == 200, page1.text
    p1_data = page1.json()
    assert p1_data["total"] == 4
    assert len(p1_data["issues"]) == 2
    assert all(i["chunk_id"] == chunk_a["chunk_id"] for i in p1_data["issues"])

    page2 = await client.get(f"/api/issues?chunk_id={chunk_a['chunk_id']}&skip=2&limit=2")
    assert page2.status_code == 200, page2.text
    p2_data = page2.json()
    assert p2_data["total"] == 4
    assert len(p2_data["issues"]) == 2
    ids_p1 = {i["issue_id"] for i in p1_data["issues"]}
    ids_p2 = {i["issue_id"] for i in p2_data["issues"]}
    assert len(ids_p1 & ids_p2) == 0
    assert ids_p1 | ids_p2 == {"RS-P104-A0", "RS-P104-A1", "RS-P104-A2", "RS-P104-A-UNTAGGED"}


@pytest.mark.asyncio
async def test_invalid_chunk_id_validation_across_endpoints(client: AsyncClient):
    assert (await client.get("/api/issues?chunk_id=invalid!chunk")).status_code == 400
    assert (await client.get("/api/chunks?chunk_id=invalid!chunk")).status_code == 400
    assert (await client.get("/api/chunks/invalid!chunk")).status_code == 400
    assert (await client.get("/api/chunks/invalid!chunk/manifest")).status_code == 400
    assert (await client.get("/api/chunks/CHK-NONE-999")).status_code == 404

    unknown_issues = await client.get("/api/issues?chunk_id=CHK-NONE-999")
    assert unknown_issues.status_code == 200
    assert unknown_issues.json() == {"issues": [], "total": 0}
