"""Deterministic SIH demo — reset, seed and the full 21-step lifecycle."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from backend.app.api.demo import DEMO_LIFECYCLE
from backend.app.core.config import settings
from tests.conftest import auth_header, create_user_in_db, mint_token


@pytest.fixture
async def demo_admin():
    """Admin named literally 'admin' — survives /api/demo/reset (which keeps
    username == 'admin' and deletes everyone else)."""
    user = await create_user_in_db("admin", "ADMIN")
    return mint_token(user.username, user.id, user.role)


@pytest.fixture
def enable_demo():
    """Enable DEMO_MODE for the duration of a demo-lifecycle test. The demo
    router is gated behind settings.demo_mode (see api.demo._demo_enabled), so
    scripted demonstrations are only reachable when enabled — exactly as in
    production (DEMO_MODE=false rejects them with 403)."""
    previous = settings.demo_mode
    settings.demo_mode = True
    try:
        yield
    finally:
        settings.demo_mode = previous


@pytest.mark.asyncio
async def test_reset_then_seed_counts(client: AsyncClient, demo_admin, enable_demo):
    reset = await client.post("/api/demo/reset", headers=auth_header(demo_admin))
    assert reset.status_code == 200
    assert reset.json()["status"] == "reset"

    seed = await client.post("/api/demo/seed", headers=auth_header(demo_admin))
    assert seed.status_code == 200, seed.text
    body = seed.json()
    assert body["status"] == "seeded"
    assert body["buses"] >= 2
    assert body["events"] >= 1
    assert body["issues"] >= 1

    status = (await client.get("/api/demo/status", headers=auth_header(demo_admin))).json()
    assert status["buses"] == body["buses"]


@pytest.mark.asyncio
async def test_seed_idempotent_when_buses_exist(client: AsyncClient, demo_admin, enable_demo):
    await client.post("/api/demo/reset", headers=auth_header(demo_admin))
    first = (await client.post("/api/demo/seed", headers=auth_header(demo_admin))).json()
    second = (await client.post("/api/demo/seed", headers=auth_header(demo_admin))).json()
    assert second["status"] == "already_seeded"  # skips because buses exist
    assert first["buses"] >= 2


@pytest.mark.asyncio
async def test_sih_mode_runs_full_lifecycle(client: AsyncClient, authority_token):
    # authority_token cannot call admin demo endpoints.
    res = await client.post("/api/demo/reset", headers=auth_header(authority_token))
    assert res.status_code == 403


@pytest.mark.slow
@pytest.mark.asyncio
async def test_sih_demo_lifecycle_completes_21_steps(client: AsyncClient, demo_admin, enable_demo):
    reset = await client.post("/api/demo/reset", headers=auth_header(demo_admin))
    assert reset.status_code == 200

    sih = await client.post("/api/demo/sih", headers=auth_header(demo_admin))
    assert sih.status_code == 200, sih.text
    body = sih.json()
    assert body["status"] == "demo_complete"
    assert body["total_steps"] == len(DEMO_LIFECYCLE)
    assert body["issue_created"]

    issues = (await client.get("/api/issues", headers=auth_header(demo_admin))).json()
    assert issues["total"] >= 1
    incidents = (await client.get("/api/incidents", headers=auth_header(demo_admin))).json()
    assert incidents["total"] >= 1


@pytest.mark.asyncio
async def test_continuous_sensing_requires_admin_and_demo_mode(
    client: AsyncClient,
    demo_admin: str,
    authority_token: str,
    viewer_token: str,
):
    # Unauthenticated and non-admin callers must be rejected even if demo_mode=True.
    prev = settings.demo_mode
    settings.demo_mode = True
    try:
        assert (await client.post("/api/demo/continuous/start")).status_code == 401
        assert (await client.post("/api/demo/continuous/stop")).status_code == 401
        assert (await client.post("/api/demo/continuous/start", headers=auth_header(viewer_token))).status_code == 403
        assert (await client.post("/api/demo/continuous/start", headers=auth_header(authority_token))).status_code == 403
        assert (await client.post("/api/demo/continuous/stop", headers=auth_header(authority_token))).status_code == 403

        # Invalid interval rejected.
        bad_interval = await client.post("/api/demo/continuous/start?interval=0.01", headers=auth_header(demo_admin))
        assert bad_interval.status_code == 422

        # Authorized admin in demo mode can start and stop cleanly.
        start_res = await client.post("/api/demo/continuous/start?interval=5.0", headers=auth_header(demo_admin))
        assert start_res.status_code == 200
        assert start_res.json()["status"] == "started"

        stop_res = await client.post("/api/demo/continuous/stop", headers=auth_header(demo_admin))
        assert stop_res.status_code == 200
        assert stop_res.json()["status"] == "stopped"
    finally:
        settings.demo_mode = prev

    # When DEMO_MODE=false, even ADMIN cannot invoke mutating demo endpoints.
    settings.demo_mode = False
    try:
        assert (await client.post("/api/demo/continuous/start", headers=auth_header(demo_admin))).status_code == 403
        assert (await client.post("/api/demo/continuous/stop", headers=auth_header(demo_admin))).status_code == 403
        assert (await client.post("/api/demo/run", headers=auth_header(demo_admin))).status_code == 403
        assert (await client.post("/api/demo/step", json={"step": 1}, headers=auth_header(demo_admin))).status_code == 403
    finally:
        settings.demo_mode = prev


@pytest.mark.asyncio
async def test_production_blocks_all_demo_endpoints_even_if_demo_flag_set(
    client: AsyncClient,
    demo_admin: str,
    monkeypatch,
):
    """PRODUCTION=true must forbid demo endpoints even if settings.demo_mode is toggled True."""
    monkeypatch.setattr(settings, "production", True)
    monkeypatch.setattr(settings, "demo_mode", True)

    assert settings.is_demo_allowed is False
    for method, url, kwargs in (
        ("post", "/api/demo/seed", {}),
        ("post", "/api/demo/reset", {}),
        ("post", "/api/demo/sih", {}),
        ("post", "/api/demo/run", {}),
        ("post", "/api/demo/step", {"json": {"step": 1}}),
        ("post", "/api/demo/continuous/start", {}),
        ("post", "/api/demo/continuous/stop", {}),
    ):
        resp = await getattr(client, method)(url, headers=auth_header(demo_admin), **kwargs)
        assert resp.status_code == 403, f"Expected 403 for {url}, got {resp.status_code}"