"""Targeted security, concurrency, and deduplication tests for TASK-P1-05:
- WebSocket JWT & Edge API key authentication + URL query credential rejection
- Role & resource authorization (camera, per-user notifications)
- Protected /api/stream/camera HTTP endpoint check
- ConnectionManager concurrency, dead-socket cleanup, empty channel purge, shutdown close_all
- No duplicate issue/verification WebSocket broadcasts
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from httpx import AsyncClient
from starlette.websockets import WebSocketDisconnect

from backend.app.core.config import settings
from backend.app.models import Issue
from backend.app.services.notification_service import create_notification
from backend.app.websocket.manager import ConnectionManager, ws_manager
from tests.conftest import app, auth_header, create_bus_in_db, create_user_in_db


class _FlakyOrFakeWS:
    def __init__(self, *, fail_send: bool = False):
        self.sent: list[dict] = []
        self.closed = False
        self.close_code: int | None = None
        self.fail_send = fail_send

    async def accept(self) -> None:
        pass

    async def send_json(self, message: dict) -> None:
        if self.fail_send:
            raise RuntimeError("broken pipe")
        await asyncio.sleep(0)
        self.sent.append(message)

    async def close(self, code: int = 1000) -> None:
        self.closed = True
        self.close_code = code


def test_websocket_unauthenticated_and_query_token_rejected(
    app_context,
    admin_user,
    admin_token: str,
):
    tc = TestClient(app)

    # 1. URL query-string credential attempts must be rejected immediately (1008)
    for path in (
        f"/api/ws/events?token={admin_token}",
        f"/api/ws/camera/FRONT?api_key={settings.edge_api_key}",
        f"/api/ws/notifications?token={admin_token}",
    ):
        with pytest.raises(WebSocketDisconnect) as exc_info, tc.websocket_connect(path):
            pass
        assert exc_info.value.code == 1008

    # 2. First-frame auth without valid auth message (e.g. ping before auth) -> 1008
    for path in ("/api/ws/events", "/api/ws/buses", "/api/ws/camera/FRONT", "/api/ws/notifications"):
        with tc.websocket_connect(path) as ws:
            ws.send_json({"type": "ping", "t": 1})
            err = ws.receive_json()
            assert err["type"] == "error"
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
            assert exc_info.value.code == 1008


def test_websocket_invalid_and_expired_jwt_rejected(app_context, admin_user):
    tc = TestClient(app)
    expired = jwt.encode(
        {
            "sub": str(admin_user.id),
            "role": admin_user.role,
            "exp": datetime.now(UTC) - timedelta(minutes=5),
        },
        settings.secret_key,
        algorithm="HS256",
    )

    # Invalid & expired in Authorization header -> rejected pre-accept
    for tok in ("forged.jwt.value", expired):
        with (
            pytest.raises(WebSocketDisconnect),
            tc.websocket_connect("/api/ws/events", headers={"Authorization": f"Bearer {tok}"}),
        ):
            pass

    # Invalid & expired in first-frame JSON auth -> rejected with 1008
    for tok in ("forged.jwt.value", expired):
        with tc.websocket_connect("/api/ws/events") as ws:
            ws.send_json({"type": "auth", "token": tok})
            err = ws.receive_json()
            assert err["type"] == "error"
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
            assert exc_info.value.code == 1008


def test_websocket_role_authorization_and_edge_key_separation(
    app_context,
    admin_user,
    viewer_user,
    admin_token: str,
    viewer_token: str,
):
    tc = TestClient(app)

    # VIEWER rejected on /ws/camera/FRONT (both header and first-frame auth)
    with (
        pytest.raises(WebSocketDisconnect),
        tc.websocket_connect(
            "/api/ws/camera/FRONT",
            headers={"Authorization": f"Bearer {viewer_token}"},
        ),
    ):
        pass

    with tc.websocket_connect("/api/ws/camera/FRONT") as ws:
        ws.send_json({"type": "auth", "token": viewer_token})
        err = ws.receive_json()
        assert err["type"] == "error"
        with pytest.raises(WebSocketDisconnect) as exc_info:
            ws.receive_text()
        assert exc_info.value.code == 1008

    # VIEWER allowed on /ws/events + ping/pong works after first-frame auth
    with tc.websocket_connect("/api/ws/events") as ws:
        ws.send_json({"type": "auth", "token": viewer_token})
        ack = ws.receive_json()
        assert ack == {"type": "auth_ok", "role": "VIEWER"}
        ws.send_json({"type": "ping", "t": 42})
        assert ws.receive_json() == {"type": "pong", "t": 42}

    # Edge X-API-Key rejected on user-only channels (/notifications, /events, /buses)
    for path in ("/api/ws/notifications", "/api/ws/events", "/api/ws/buses"):
        with (
            pytest.raises(WebSocketDisconnect),
            tc.websocket_connect(path, headers={"X-API-Key": settings.edge_api_key}),
        ):
            pass

    # Browser-origin + X-API-Key rejected on /ws/camera/FRONT
    with (
        pytest.raises(WebSocketDisconnect),
        tc.websocket_connect(
            "/api/ws/camera/FRONT",
            headers={"X-API-Key": settings.edge_api_key, "Origin": "http://localhost:3000"},
        ),
    ):
        pass

    # Non-browser Edge X-API-Key AND ADMIN JWT both succeed on /ws/camera/FRONT
    with tc.websocket_connect(
        "/api/ws/camera/FRONT",
        headers={"X-API-Key": settings.edge_api_key},
    ) as ws_edge:
        ws_edge.send_json({"type": "ping", "t": 99})
        assert ws_edge.receive_json() == {"type": "pong", "t": 99}

    with tc.websocket_connect(
        "/api/ws/camera/FRONT",
        headers={"Authorization": f"Bearer {admin_token}"},
    ) as ws_admin:
        ws_admin.send_json({"type": "ping", "t": 100})
        assert ws_admin.receive_json() == {"type": "pong", "t": 100}


@pytest.mark.asyncio
async def test_ws_notifications_isolated_per_user(client: AsyncClient, db_session):
    user_a = await create_user_in_db("ws_notif_a", "AUTHORITY", "pass1234")
    user_b = await create_user_in_db("ws_notif_b", "AUTHORITY", "pass1234")

    ws_a = _FlakyOrFakeWS()
    ws_b = _FlakyOrFakeWS()
    await ws_manager.register(ws_a, f"notifications:{user_a.id}")
    await ws_manager.register(ws_b, f"notifications:{user_b.id}")
    try:
        await create_notification(
            user_id=str(user_a.id),
            notification_type="NEW_ISSUE",
            title="For A Only",
            body="Private to A",
            metadata={"issue_id": "RS-WS-A"},
            db=db_session,
        )
        assert len(ws_a.sent) == 1
        assert ws_a.sent[0]["title"] == "For A Only"
        assert ws_b.sent == []
    finally:
        ws_manager.disconnect(ws_a, f"notifications:{user_a.id}")
        ws_manager.disconnect(ws_b, f"notifications:{user_b.id}")


@pytest.mark.asyncio
async def test_protected_backend_camera_stream_requires_authority(
    client: AsyncClient,
    admin_token: str,
    viewer_token: str,
):
    assert (await client.get("/api/stream/camera")).status_code == 401
    assert (await client.get("/api/stream/camera", headers=auth_header(viewer_token))).status_code == 403
    auth_res = await client.get("/api/stream/camera", headers=auth_header(admin_token))
    assert auth_res.status_code == 501  # Authorized, reaches edge-delegation stub


@pytest.mark.asyncio
async def test_connection_manager_concurrency_dead_cleanup_and_shutdown():
    mgr = ConnectionManager()
    good1 = _FlakyOrFakeWS()
    good2 = _FlakyOrFakeWS()
    dead = _FlakyOrFakeWS(fail_send=True)

    await mgr.connect(good1, "events")
    await mgr.connect(good1, "events")  # duplicate registration ignored
    await mgr.connect(dead, "events")
    await mgr.connect(good2, "events")
    assert len(mgr.active_connections["events"]) == 3

    async def _disconnect_mid_broadcast():
        await asyncio.sleep(0)
        mgr.disconnect(good2, "events")

    await asyncio.gather(
        mgr.broadcast("events", {"type": "new_event", "n": 1}),
        mgr.broadcast("events", {"type": "new_event", "n": 2}),
        _disconnect_mid_broadcast(),
    )
    assert dead not in mgr.active_connections.get("events", [])
    assert len(good1.sent) == 2

    # Disconnecting last client removes empty channel key cleanly (no leak)
    mgr.disconnect(good1, "events")
    assert "events" not in mgr.active_connections

    # Shutdown closes remaining sockets cleanly
    extra = _FlakyOrFakeWS()
    await mgr.connect(extra, "buses")
    await mgr.close_all(code=1001)
    assert extra.closed is True
    assert extra.close_code == 1001
    assert mgr.active_connections == {}


@pytest.mark.asyncio
async def test_no_duplicate_ws_broadcasts_on_event_ingest_or_dedup_verification(
    client: AsyncClient,
    admin_token: str,
    db_session,
    monkeypatch: pytest.MonkeyPatch,
):
    sent: list[tuple[str, dict]] = []

    async def _capture(channel: str, message: dict) -> None:
        sent.append((channel, message))

    monkeypatch.setattr(ws_manager, "broadcast", _capture)

    res = await client.post(
        "/api/events",
        headers=auth_header(admin_token),
        json={
            "event_id": "EVT-WS-NODUP-1",
            "event_type": "POTHOLE",
            "bus_id": "BUS-WS-NODUP",
            "severity": "HIGH",
            "confidence": 0.91,
            "latitude": 18.525,
            "longitude": 73.865,
            "source": "EDGE_AI",
            "track_id": 11,
            "bbox": [10, 10, 40, 40],
            "source_model": "models/road_damage.pt",
        },
    )
    assert res.status_code == 201
    event_msgs = [m for ch, m in sent if ch == "events"]
    types = [m["type"] for m in event_msgs]
    assert types == ["new_event", "new_issue"]

    # Deduplicated verification must NOT broadcast on events channel
    sent.clear()
    bus = await create_bus_in_db("BUS-VER-WS-1")
    issue = Issue(
        issue_id="RS-VER-WS-1",
        issue_type="POTHOLE",
        severity="HIGH",
        confidence=0.9,
        latitude=18.525,
        longitude=73.865,
        status="PENDING_VERIFICATION",
    )
    db_session.add(issue)
    await db_session.commit()
    await db_session.refresh(issue)

    v1 = await client.post(
        "/api/verification",
        headers=auth_header(admin_token),
        json={
            "issue_id": str(issue.id),
            "bus_id": str(bus.id),
            "latitude": 18.525,
            "longitude": 73.865,
            "detection_result": "CLEAR",
            "confidence": 0.9,
        },
    )
    assert v1.status_code == 201
    assert len(sent) == 1

    sent.clear()
    v2 = await client.post(
        "/api/verification",
        headers=auth_header(admin_token),
        json={
            "issue_id": str(issue.id),
            "bus_id": str(bus.id),
            "latitude": 18.525,
            "longitude": 73.865,
            "detection_result": "CLEAR",
            "confidence": 0.9,
        },
    )
    assert v2.status_code == 201
    assert v2.json()["status"] == "deduplicated"
    assert sent == []
