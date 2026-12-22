"""Auth, registration, RBAC and rate-limiting security tests."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from tests.conftest import auth_header


@pytest.mark.asyncio
async def test_login_success(client: AsyncClient, admin_user):
    res = await client.post(
        "/api/auth/login",
        json={"username": admin_user.username, "password": "testpass123"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["access_token"]
    assert body["user"]["role"] == "ADMIN"


@pytest.mark.asyncio
async def test_login_wrong_password_401(client: AsyncClient, admin_user):
    res = await client.post(
        "/api/auth/login",
        json={"username": admin_user.username, "password": "nope"},
    )
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_login_unknown_user_401(client: AsyncClient):
    res = await client.post(
        "/api/auth/login",
        json={"username": "ghost", "password": "whatever"},
    )
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_register_always_forces_viewer(client: AsyncClient):
    res = await client.post(
        "/api/auth/register",
        json={"username": "newbie", "password": "password123"},
    )
    assert res.status_code == 201
    assert res.json()["role"] == "VIEWER"


@pytest.mark.asyncio
async def test_register_duplicate_409(client: AsyncClient, viewer_user):
    res = await client.post(
        "/api/auth/register",
        json={"username": viewer_user.username, "password": "password123"},
    )
    assert res.status_code == 409


@pytest.mark.asyncio
async def test_admin_users_admin_only(client: AsyncClient, viewer_token, authority_token, admin_token):
    assert (await client.get("/api/admin/users", headers=auth_header(viewer_token))).status_code == 403
    assert (await client.get("/api/admin/users", headers=auth_header(authority_token))).status_code == 403
    assert (await client.get("/api/admin/users", headers=auth_header(admin_token))).status_code == 200


@pytest.mark.asyncio
async def test_no_token_401(client: AsyncClient):
    assert (await client.get("/api/admin/users")).status_code in (401, 403)


@pytest.mark.asyncio
async def test_create_user_via_admin(client: AsyncClient, admin_token):
    res = await client.post(
        "/api/admin/users",
        headers=auth_header(admin_token),
        json={"username": "ops_staff", "password": "password123", "role": "AUTHORITY"},
    )
    assert res.status_code == 201
    assert res.json()["role"] == "AUTHORITY"
    assert res.json()["username"] == "ops_staff"


@pytest.mark.asyncio
async def test_login_rate_limit_429(admin_user):
    # Fresh app instance = fresh per-IP middleware state (deterministic).
    from backend.app import create_app

    fresh_app = create_app()
    async with AsyncClient(transport=ASGITransport(app=fresh_app), base_url="http://test") as ac:
        codes = []
        for _ in range(6):
            res = await ac.post(
                "/api/auth/login",
                json={"username": admin_user.username, "password": "wrong-pass"},
            )
            codes.append(res.status_code)
    assert codes[:5] == [401] * 5
    assert codes[5] == 429


@pytest.mark.asyncio
async def test_edge_key_rejected_from_browser_headers(client: AsyncClient):
    """Browser Fetch/CORS headers must never be accepted as trusted Edge requests."""
    from backend.app.core.config import settings

    payload = {
        "session_id": "SESS-BROWSER-TEST",
        "bus_id": "BUS-001",
        "camera_id": "FRONT",
    }
    for browser_hdr in (
        {"Origin": "http://localhost:3000"},
        {"Sec-Fetch-Site": "same-origin"},
        {"Sec-Fetch-Mode": "cors"},
    ):
        res = await client.post(
            "/api/sensing/sessions/start",
            json=payload,
            headers={"X-API-Key": settings.edge_api_key, **browser_hdr},
        )
        assert res.status_code == 403


@pytest.mark.asyncio
async def test_conflicting_jwt_and_edge_key_rejected(client: AsyncClient, admin_token):
    """X-API-Key must never override or bypass an Authorization Bearer header."""
    from backend.app.core.config import settings

    res = await client.post(
        "/api/events",
        json={
            "event_id": "EVT-CONFLICT-001",
            "event_type": "POTHOLE",
            "bus_id": "BUS-001",
            "severity": "HIGH",
            "confidence": 0.9,
            "latitude": 18.52,
            "longitude": 73.85,
            "track_id": 1,
            "bbox": [1, 2, 30, 40],
            "source_model": "models/road_damage.pt",
        },
        headers={
            **auth_header(admin_token),
            "X-API-Key": settings.edge_api_key,
        },
    )
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_sensing_session_requires_edge_key_not_jwt(client: AsyncClient, admin_token):
    """Device-only sensing endpoints must reject human JWTs and require X-API-Key."""
    from backend.app.core.config import settings

    payload = {"session_id": "SESS-EDGE-ONLY-1", "bus_id": "BUS-001", "camera_id": "FRONT"}
    jwt_res = await client.post("/api/sensing/sessions/start", json=payload, headers=auth_header(admin_token))
    assert jwt_res.status_code == 401

    bad_key_res = await client.post("/api/sensing/sessions/start", json=payload, headers={"X-API-Key": "wrong-key"})
    assert bad_key_res.status_code == 401

    ok_res = await client.post("/api/sensing/sessions/start", json=payload, headers={"X-API-Key": settings.edge_api_key})
    assert ok_res.status_code == 200


@pytest.mark.asyncio
async def test_cors_does_not_allow_x_api_key_header():
    """CORS preflight must not whitelist X-API-Key for browser origins."""
    from fastapi.testclient import TestClient

    from backend.app import create_app

    tc = TestClient(create_app())
    resp = tc.options(
        "/api/events",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "X-API-Key",
        },
    )
    assert "x-api-key" not in resp.headers.get("access-control-allow-headers", "").lower()


@pytest.mark.asyncio
async def test_viewer_jwt_cannot_ingest_events_or_verify(
    client: AsyncClient,
    viewer_token: str,
):
    """Read-only VIEWER JWTs must be rejected (403) on dual edge_or_user write endpoints."""
    res = await client.post(
        "/api/events",
        headers=auth_header(viewer_token),
        json={
            "event_id": "EVT-VIEWER-DENY-1",
            "event_type": "POTHOLE",
            "bus_id": "BUS-001",
            "severity": "HIGH",
            "confidence": 0.9,
            "latitude": 18.52,
            "longitude": 73.85,
            "track_id": 1,
            "bbox": [1, 2, 30, 40],
            "source_model": "models/road_damage.pt",
        },
    )
    assert res.status_code == 403


@pytest.mark.asyncio
async def test_expired_and_invalid_jwt_rejected(client: AsyncClient, admin_user):
    """Expired and forged JWTs must fail with 401 when demo_mode=False."""
    from datetime import datetime, timedelta, timezone

    import jwt

    from backend.app.core.config import settings

    expired = jwt.encode(
        {
            "sub": str(admin_user.id),
            "role": admin_user.role,
            "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
        },
        settings.secret_key,
        algorithm="HS256",
    )
    assert (await client.get("/api/admin/users", headers=auth_header(expired))).status_code == 401
    assert (await client.get("/api/admin/users", headers=auth_header("not.a.valid.jwt"))).status_code == 401


@pytest.mark.asyncio
async def test_demo_mode_never_bypasses_jwt_auth(client: AsyncClient, admin_user):
    """Even when DEMO_MODE=True in non-production, missing/expired/forged JWTs must return 401."""
    from datetime import datetime, timedelta, timezone

    import jwt

    from backend.app.core.config import settings

    assert admin_user.role == "ADMIN"
    prev = settings.demo_mode
    settings.demo_mode = True
    try:
        assert (await client.get("/api/admin/users")).status_code in (401, 403)
        assert (await client.get("/api/admin/users", headers=auth_header("forged.jwt.token"))).status_code == 401

        expired = jwt.encode(
            {
                "sub": str(admin_user.id),
                "role": admin_user.role,
                "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
            },
            settings.secret_key,
            algorithm="HS256",
        )
        assert (await client.get("/api/admin/users", headers=auth_header(expired))).status_code == 401

        bad_sub = jwt.encode(
            {
                "sub": "not-a-valid-uuid",
                "role": "ADMIN",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            },
            settings.secret_key,
            algorithm="HS256",
        )
        assert (await client.get("/api/admin/users", headers=auth_header(bad_sub))).status_code == 401
    finally:
        settings.demo_mode = prev


@pytest.mark.asyncio
async def test_register_rejects_short_password_and_username(client: AsyncClient):
    short_pw = await client.post(
        "/api/auth/register",
        json={"username": "valid_user", "password": "short"},
    )
    assert short_pw.status_code == 422

    short_user = await client.post(
        "/api/auth/register",
        json={"username": "ab", "password": "strongpassword123"},
    )
    assert short_user.status_code == 422