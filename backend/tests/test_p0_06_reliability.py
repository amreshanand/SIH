"""Regression tests for TASK-P0-06 (BUG-011, BUG-007, BUG-019 seed_demo.py, JSONB).

Covers:
1. ContinuousSensingService route UUID resolution (unseeded DB, invalid route string, valid Route FK).
2. ContinuousSensingService verification cycle passing evidence_url to process_verification() on PostgreSQL.
3. ContinuousSensingService event emission cycle creating unique Event, Bus, GPSPoint & Issue/Incident rows.
4. chunks.py nested JSONB metadata persistence verified across fresh PostgreSQL sessions.
5. .dockerignore vs Dockerfile.edge model inclusion and secret exclusions.
6. scripts/seed_demo.py valid Python syntax, --help, production refusal, and API seeding flow.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.app.core.config import settings
from backend.app.models import (
    AuditLog,
    Bus,
    Event,
    GPSPoint,
    Issue,
    Route,
    User,
    VerificationRecord,
)
from backend.app.services import continuous_sensing as cs_mod
from backend.app.services.continuous_sensing import ContinuousSensingService
from backend.app.services.road_chunking_service import road_chunk_service
from scripts import seed_demo
from tests.conftest import auth_header

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


# ---------------------------------------------------------------------------
# BUG-011: ContinuousSensingService (Real PostgreSQL urbansense_test)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_continuous_sensing_ensure_bus_route_uuid_resolution(db_session):
    svc = ContinuousSensingService()

    # 1. Empty routes table -> route_id safely defaults to None instead of invalid "PUNE-BRT-1" FK
    bus_no_route = await svc._ensure_bus(db_session, "BUS-901")
    await db_session.commit()
    await db_session.refresh(bus_no_route)
    assert bus_no_route.bus_number == "BUS-901"
    assert bus_no_route.route_id is None

    # 2. Invalid route string and nonexistent UUID -> safely leave route_id=None
    bus_bad_str = await svc._ensure_bus(db_session, "BUS-902", route_ref="NOT-A-VALID-ROUTE")
    bus_missing_uuid = await svc._ensure_bus(db_session, "BUS-903", route_ref=uuid.uuid4())
    await db_session.commit()
    assert bus_bad_str.route_id is None
    assert bus_missing_uuid.route_id is None

    # 3. Valid seeded Route -> attaches true Route.id UUID FK by name or UUID
    route = Route(
        route_name="PUNE-BRT-1",
        start_stop="Swargate",
        end_stop="Pimpri",
        stops=[{"name": "Swargate", "lat": 18.501, "lon": 73.861}],
    )
    db_session.add(route)
    await db_session.commit()
    await db_session.refresh(route)

    bus_by_name = await svc._ensure_bus(db_session, "BUS-904", route_ref="PUNE-BRT-1")
    bus_default = await svc._ensure_bus(db_session, "BUS-905")
    await db_session.commit()
    assert bus_by_name.route_id == route.id
    assert bus_default.route_id == route.id


@pytest.mark.asyncio
async def test_continuous_sensing_verification_cycle_passes_evidence_url(
    app_context,
    monkeypatch,
):
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    test_factory = async_sessionmaker(engine, expire_on_commit=False)

    try:
        async with test_factory() as seed_db:
            issue = Issue(
                issue_id="RS-CS-VER-001",
                issue_type="POTHOLE",
                severity="HIGH",
                confidence=0.9,
                latitude=18.5318,
                longitude=73.8428,
                first_seen=datetime.now(UTC),
                last_seen=datetime.now(UTC),
                observation_count=1,
                department="ROAD_MAINTENANCE",
                status="OPEN",
            )
            seed_db.add(issue)
            await seed_db.commit()
            await seed_db.refresh(issue)
            issue_uuid = issue.id

        monkeypatch.setattr(cs_mod, "async_session_factory", test_factory)

        broadcasts: list[tuple[str, dict]] = []

        async def fake_broadcast(channel: str, msg: dict) -> None:
            broadcasts.append((channel, msg))

        monkeypatch.setattr(cs_mod.ws_manager, "broadcast", fake_broadcast)

        svc = ContinuousSensingService()

        # Cycle 5 (CLEAR -> evidence_url=None)
        monkeypatch.setattr(cs_mod.random, "choice", lambda seq: "CLEAR")
        svc._step_counter = 4  # incremented to 5 inside _emit_cycle -> triggers % 5 verification
        await svc._emit_cycle()

        # Cycle 10 with next bus in BUS_FLEET (DETECTED -> evidence_url populated)
        monkeypatch.setattr(cs_mod.random, "choice", lambda seq: "DETECTED")
        svc._step_counter = 9  # incremented to 10 inside _emit_cycle -> triggers % 5 verification
        await svc._emit_cycle()

        assert svc._verifications_run == 2

        async with test_factory() as check_db:
            records = (
                await check_db.execute(
                    select(VerificationRecord)
                    .where(VerificationRecord.issue_id == issue_uuid)
                    .order_by(VerificationRecord.timestamp.asc())
                )
            ).scalars().all()
            assert len(records) == 2
            by_res = {r.detection_result: r for r in records}
            assert by_res["CLEAR"].evidence_url is None
            assert by_res["DETECTED"].evidence_url == "/evidence/pothole_detected_2.jpg"

        ver_msgs = [m for ch, m in broadcasts if ch == "events" and m.get("type") == "verification"]
        assert len(ver_msgs) == 2
        assert {m["result"] for m in ver_msgs} == {"CLEAR", "DETECTED"}
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_continuous_sensing_event_cycles_persist_unique_records(
    app_context,
    monkeypatch,
):
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    test_factory = async_sessionmaker(engine, expire_on_commit=False)

    try:
        monkeypatch.setattr(cs_mod, "async_session_factory", test_factory)
        svc = ContinuousSensingService()

        # Cycles 1 and 2 (neither divisible by 5 -> run event + issue creation path)
        await svc._emit_cycle()
        await svc._emit_cycle()

        assert svc._events_emitted == 2
        async with test_factory() as check_db:
            events = (await check_db.execute(select(Event))).scalars().all()
            buses = (await check_db.execute(select(Bus))).scalars().all()
            gps_pts = (await check_db.execute(select(GPSPoint))).scalars().all()
            assert len(events) == 2
            assert len({e.event_id for e in events}) == 2
            assert all(e.event_id.startswith("EVT-LIVE-") for e in events)
            assert len(buses) >= 1
            assert len(gps_pts) == 2
    finally:
        await engine.dispose()


# ---------------------------------------------------------------------------
# chunks.py JSONB Persistence Across Fresh PostgreSQL Sessions
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_chunk_dispatch_preserves_nested_jsonb_across_fresh_sessions(
    client: AsyncClient,
    admin_user: User,
    admin_token: str,
    db_session,
):
    chunk = road_chunk_service.chunks[0]
    chunk_id = chunk["chunk_id"]

    nested_meta = {
        "existing_flag": True,
        "defect_dimensions": {"width_cm": 74.5, "depth_cm": 9.2},
        "inspection_tags": ["brt-lane", "priority"],
        "history": [{"step": 1, "source": "EDGE_AI"}],
    }
    issue_with_nested = Issue(
        issue_id="RS-JSONB-NESTED-1",
        issue_type="POTHOLE",
        severity="HIGH",
        confidence=0.93,
        latitude=chunk["center_lat"],
        longitude=chunk["center_lon"],
        first_seen=datetime.now(UTC),
        last_seen=datetime.now(UTC),
        observation_count=3,
        department="ROAD_MAINTENANCE",
        status="OPEN",
        metadata_json=nested_meta,
    )
    issue_null_meta = Issue(
        issue_id="RS-JSONB-NULL-1",
        issue_type="POTHOLE",
        severity="MEDIUM",
        confidence=0.81,
        latitude=chunk["center_lat"],
        longitude=chunk["center_lon"],
        first_seen=datetime.now(UTC),
        last_seen=datetime.now(UTC),
        observation_count=1,
        department="ROAD_MAINTENANCE",
        status="OPEN",
        metadata_json=None,
    )
    db_session.add_all([issue_with_nested, issue_null_meta])
    await db_session.commit()
    await db_session.refresh(issue_with_nested)
    await db_session.refresh(issue_null_meta)

    res = await client.post(
        f"/api/chunks/{chunk_id}/dispatch",
        headers=auth_header(admin_token),
        json={"notes": "JSONB nested persistence check"},
    )
    assert res.status_code == 200, res.text
    wo_id = res.json()["work_order_id"]
    assert res.json()["dispatched_count"] == 2

    # Verify via HTTP GET detail endpoint
    get_res = await client.get(f"/api/issues/{issue_with_nested.id}")
    assert get_res.status_code == 200
    api_meta = get_res.json()["metadata_json"]
    assert api_meta["work_order_id"] == wo_id
    assert api_meta["defect_dimensions"] == {"width_cm": 74.5, "depth_cm": 9.2}
    assert api_meta["inspection_tags"] == ["brt-lane", "priority"]

    # Verify directly from PostgreSQL in an independent fresh session (no session identity cache)
    fresh_engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    fresh_factory = async_sessionmaker(fresh_engine, expire_on_commit=False)
    try:
        async with fresh_factory() as fresh_db:
            reloaded_nested = (
                await fresh_db.execute(select(Issue).where(Issue.id == issue_with_nested.id))
            ).scalar_one()
            reloaded_null = (
                await fresh_db.execute(select(Issue).where(Issue.id == issue_null_meta.id))
            ).scalar_one()
            audit_rows = (
                await fresh_db.execute(
                    select(AuditLog).where(
                        AuditLog.entity_id == "RS-JSONB-NESTED-1",
                        AuditLog.action == "WORK_ORDER_DISPATCHED",
                    )
                )
            ).scalars().all()

        assert reloaded_nested.status == "ASSIGNED"
        assert reloaded_nested.metadata_json["existing_flag"] is True
        assert reloaded_nested.metadata_json["defect_dimensions"] == {"width_cm": 74.5, "depth_cm": 9.2}
        assert reloaded_nested.metadata_json["inspection_tags"] == ["brt-lane", "priority"]
        assert reloaded_nested.metadata_json["history"] == [{"step": 1, "source": "EDGE_AI"}]
        assert reloaded_nested.metadata_json["work_order_id"] == wo_id
        assert reloaded_nested.metadata_json["chunk_id"] == chunk_id

        assert reloaded_null.status == "ASSIGNED"
        assert reloaded_null.metadata_json["work_order_id"] == wo_id
        assert reloaded_null.metadata_json["chunk_id"] == chunk_id

        assert len(audit_rows) == 1
        assert audit_rows[0].user_id == admin_user.id
        assert audit_rows[0].new_value["work_order_id"] == wo_id
        assert audit_rows[0].metadata_json == {
            "chunk_id": chunk_id,
            "notes": "JSONB nested persistence check",
        }
    finally:
        await fresh_engine.dispose()


# ---------------------------------------------------------------------------
# BUG-007: .dockerignore & Dockerfile.edge Model Context Static Verification
# ---------------------------------------------------------------------------


def test_dockerignore_allows_models_for_dockerfile_edge_and_excludes_secrets():
    dockerignore_lines = [
        line.strip()
        for line in (REPO_ROOT / ".dockerignore").read_text().splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    dockerfile_edge = (REPO_ROOT / "Dockerfile.edge").read_text()

    assert "COPY models/ ./models/" in dockerfile_edge
    assert "models/" not in dockerignore_lines, ".dockerignore must not exclude models/ needed by Dockerfile.edge"
    assert ".env" in dockerignore_lines
    assert ".env.*" in dockerignore_lines
    assert "!.env.example" in dockerignore_lines
    assert ".venv/" in dockerignore_lines
    assert ".git" in dockerignore_lines


# ---------------------------------------------------------------------------
# BUG-019 (Seed Script): scripts/seed_demo.py Conversion & Production Safety
# ---------------------------------------------------------------------------


def test_seed_demo_py_valid_python_syntax_and_help():
    script_path = REPO_ROOT / "scripts" / "seed_demo.py"
    source = script_path.read_text(encoding="utf-8")
    ast.parse(source)

    proc = subprocess.run(
        [sys.executable, str(script_path), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "--mode" in proc.stdout
    assert "--dry-run" in proc.stdout


def test_seed_demo_py_refuses_production_env():
    script_path = REPO_ROOT / "scripts" / "seed_demo.py"

    for extra_env in (
        {"ENVIRONMENT": "production", "PRODUCTION": "false"},
        {"ENVIRONMENT": "development", "PRODUCTION": "true"},
    ):
        env = os.environ.copy()
        env.update(extra_env)
        proc = subprocess.run(
            [sys.executable, str(script_path), "--dry-run"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 2
        assert "Refusing" in proc.stderr

    # Safe non-production dry-run succeeds cleanly without mutating data
    safe_env = os.environ.copy()
    safe_env.update({"ENVIRONMENT": "testing", "PRODUCTION": "false"})
    ok = subprocess.run(
        [sys.executable, str(script_path), "--mode", "db", "--dry-run"],
        env=safe_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok.returncode == 0
    assert '"status": "dry_run_ok"' in ok.stdout


def test_seed_demo_py_seed_via_api_guards_and_auth(monkeypatch):
    # 1. Production target rejected
    monkeypatch.setattr(
        seed_demo,
        "_http_json",
        lambda url, **kwargs: (200, {"production": True, "demo_mode": False}),
    )
    with pytest.raises(RuntimeError, match="production=true"):
        seed_demo.seed_via_api("http://localhost:8000", token="jwt")

    # 2. Demo disabled target rejected
    monkeypatch.setattr(
        seed_demo,
        "_http_json",
        lambda url, **kwargs: (200, {"production": False, "demo_mode": False}),
    )
    with pytest.raises(RuntimeError, match="demo_mode disabled"):
        seed_demo.seed_via_api("http://localhost:8000", token="jwt")

    # 3. Valid authenticated ADMIN seed flow logs in and posts to /api/demo/seed
    calls: list[tuple[str, str, str | None]] = []

    def fake_http(url: str, *, method: str = "GET", payload=None, token=None, timeout=10.0):
        calls.append((method, url, token))
        if url.endswith("/api/system/health"):
            return 200, {"production": False, "demo_mode": True}
        if url.endswith("/api/auth/login"):
            assert payload == {"username": "admin", "password": "secret-password"}
            return 200, {"access_token": "jwt-admin-token"}
        if url.endswith("/api/demo/seed"):
            assert token == "jwt-admin-token"
            return 200, {"status": "seeded", "buses": 6}
        return 404, {}

    monkeypatch.setattr(seed_demo, "_http_json", fake_http)
    res = seed_demo.seed_via_api(
        "http://localhost:8000",
        username="admin",
        password="secret-password",
    )
    assert res == {"status": "seeded", "buses": 6}
    assert [c[1] for c in calls] == [
        "http://localhost:8000/api/system/health",
        "http://localhost:8000/api/auth/login",
        "http://localhost:8000/api/demo/seed",
    ]
