"""Security, RBAC, department scope, and JSONB persistence tests for road chunk dispatch."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from backend.app.models import AuditLog, Issue, IssueResolution, User
from backend.app.services.road_chunking_service import road_chunk_service
from tests.conftest import auth_header, mint_token


async def _mk_chunk_issue(
    session,
    issue_id: str = "RS-CHK-0001",
    status: str = "OPEN",
    dept: str = "ROAD_MAINTENANCE",
    metadata_json: dict | None = None,
) -> tuple[Issue, str]:
    chunk = road_chunk_service.chunks[0]
    issue = Issue(
        issue_id=issue_id,
        issue_type="POTHOLE",
        severity="HIGH",
        confidence=0.92,
        latitude=chunk["center_lat"],
        longitude=chunk["center_lon"],
        first_seen=datetime.now(timezone.utc),
        last_seen=datetime.now(timezone.utc),
        observation_count=2,
        department=dept,
        status=status,
        metadata_json=metadata_json if metadata_json is not None else {"seed": True},
    )
    session.add(issue)
    await session.commit()
    await session.refresh(issue)
    return issue, chunk["chunk_id"]


@pytest.mark.asyncio
async def test_chunk_dispatch_requires_auth_and_authority_role(
    client: AsyncClient,
    viewer_token: str,
    db_session,
):
    issue, chunk_id = await _mk_chunk_issue(db_session, issue_id="RS-CHK-AUTH1")

    unauth = await client.post(f"/api/chunks/{chunk_id}/dispatch")
    assert unauth.status_code == 401

    viewer_res = await client.post(
        f"/api/chunks/{chunk_id}/dispatch",
        headers=auth_header(viewer_token),
    )
    assert viewer_res.status_code == 403

    await db_session.refresh(issue)
    assert issue.status == "OPEN"
    assert "work_order_id" not in (issue.metadata_json or {})


@pytest.mark.asyncio
async def test_chunk_dispatch_rejects_out_of_scope_department(
    client: AsyncClient,
    db_session,
):
    issue, chunk_id = await _mk_chunk_issue(
        db_session,
        issue_id="RS-CHK-SCOPE1",
        dept="ROAD_MAINTENANCE",
    )
    drainage_user = User(
        username="auth_drainage_test",
        password_hash="not-used-for-jwt",
        role="AUTHORITY",
        department="DRAINAGE",
    )
    db_session.add(drainage_user)
    await db_session.commit()
    await db_session.refresh(drainage_user)

    token = mint_token(drainage_user.username, drainage_user.id, drainage_user.role)
    res = await client.post(
        f"/api/chunks/{chunk_id}/dispatch",
        headers=auth_header(token),
    )
    assert res.status_code == 403

    await db_session.refresh(issue)
    assert issue.status == "OPEN"
    assert "work_order_id" not in (issue.metadata_json or {})


@pytest.mark.asyncio
async def test_chunk_dispatch_persists_jsonb_audit_and_resolution(
    client: AsyncClient,
    admin_user: User,
    admin_token: str,
    db_session,
):
    issue, chunk_id = await _mk_chunk_issue(
        db_session,
        issue_id="RS-CHK-OK1",
        status="REOPENED",
        dept="ROAD_MAINTENANCE",
        metadata_json={"existing_key": "keep_me"},
    )

    bad_fmt = await client.post(
        "/api/chunks/invalid!chunk/dispatch",
        headers=auth_header(admin_token),
    )
    assert bad_fmt.status_code == 400

    missing = await client.post(
        "/api/chunks/CHK-NONE-999/dispatch",
        headers=auth_header(admin_token),
    )
    assert missing.status_code == 404

    res = await client.post(
        f"/api/chunks/{chunk_id}/dispatch",
        headers=auth_header(admin_token),
        json={"notes": "Crew A dispatched"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["dispatched_count"] == 1
    work_order_id = body["work_order_id"]

    await db_session.refresh(issue)
    assert issue.status == "ASSIGNED"
    assert issue.metadata_json["existing_key"] == "keep_me"
    assert issue.metadata_json["work_order_id"] == work_order_id
    assert issue.metadata_json["chunk_id"] == chunk_id

    logs = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.entity_id == "RS-CHK-OK1",
                AuditLog.action == "WORK_ORDER_DISPATCHED",
            )
        )
    ).scalars().all()
    assert len(logs) == 1
    assert logs[0].user_id == admin_user.id
    assert logs[0].old_value == {"status": "REOPENED"}

    resolutions = (
        await db_session.execute(
            select(IssueResolution).where(IssueResolution.issue_id == issue.id)
        )
    ).scalars().all()
    assert len(resolutions) == 1
    assert resolutions[0].from_status == "REOPENED"
    assert resolutions[0].to_status == "ASSIGNED"
