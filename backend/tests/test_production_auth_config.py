"""Production authentication, configuration, demo isolation, and admin bootstrap tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import PROJECT_ROOT, Settings, settings, validate_config
from backend.app.core.security import verify_password
from backend.app.models import User
from backend.app.seed.admin_bootstrap import ensure_production_admin
from backend.app.seed.demo_data import seed_demo_data


def _configure_valid_prod(monkeypatch) -> None:
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "production", True)
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "secret_key", "prod-jwt-signing-secret-with-at-least-32-chars")
    monkeypatch.setattr(settings, "edge_api_key", "prod-edge-device-key-with-at-least-32-chars")
    monkeypatch.setattr(
        settings,
        "database_url",
        "postgresql+asyncpg://produser:Str0ngProdDbPass!@db.internal:5432/urbansense",
    )
    monkeypatch.setattr(
        settings,
        "database_url_sync",
        "postgresql://produser:Str0ngProdDbPass!@db.internal:5432/urbansense",
    )
    monkeypatch.setattr(settings, "cors_origins", "https://urbansense-frontend.onrender.com")
    monkeypatch.setattr(settings, "bootstrap_admin_username", "")
    monkeypatch.setattr(settings, "bootstrap_admin_password", "")


# ---------------------------------------------------------------------------
# Group 1: Production, Development, and Testing Configuration Validation
# ---------------------------------------------------------------------------


def test_production_missing_or_weak_jwt_secret_fails(monkeypatch):
    _configure_valid_prod(monkeypatch)
    for bad_secret in (
        "",
        "   ",
        "change-me-to-a-random-secret-key",
        "test-secret-key-not-for-production",
        "short-secret-123",
        "GENERATE_WITH: openssl rand -hex 32",
    ):
        monkeypatch.setattr(settings, "secret_key", bad_secret)
        with pytest.raises(RuntimeError) as exc:
            validate_config()
        if bad_secret.strip():
            assert bad_secret not in str(exc.value)


def test_production_weak_edge_key_wildcard_cors_default_db_fail(monkeypatch):
    _configure_valid_prod(monkeypatch)
    monkeypatch.setattr(settings, "edge_api_key", "urbansense-edge-key-change-me")
    with pytest.raises(RuntimeError):
        validate_config()

    _configure_valid_prod(monkeypatch)
    monkeypatch.setattr(settings, "cors_origins", "*")
    with pytest.raises(RuntimeError):
        validate_config()

    _configure_valid_prod(monkeypatch)
    monkeypatch.setattr(
        settings,
        "database_url",
        "postgresql+asyncpg://urbansense:urbansense@localhost:5432/urbansense",
    )
    with pytest.raises(RuntimeError):
        validate_config()


def test_production_with_demo_mode_or_testing_env_fails(monkeypatch):
    _configure_valid_prod(monkeypatch)
    monkeypatch.setattr(settings, "demo_mode", True)
    with pytest.raises(RuntimeError):
        validate_config()

    _configure_valid_prod(monkeypatch)
    monkeypatch.setattr(settings, "environment", "testing")
    with pytest.raises(RuntimeError):
        validate_config()


def test_production_with_valid_config_succeeds(monkeypatch):
    _configure_valid_prod(monkeypatch)
    validate_config()


def test_development_and_test_configs_remain_usable_and_isolated(monkeypatch):
    # Test environment configured by conftest
    assert settings.environment == "testing"
    assert settings.production is False
    assert settings.demo_mode is False
    validate_config()

    # Local dev defaults remain usable
    monkeypatch.delenv("PRODUCTION", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("DEMO_MODE", raising=False)
    dev = Settings(environment="development", production=False, _env_file=None)
    assert dev.production is False
    assert dev.is_demo_allowed is False
    validate_config(dev)

    # ENVIRONMENT=production automatically turns production=True when PRODUCTION is unset
    prod_env = Settings(environment="production", _env_file=None)
    assert prod_env.production is True
    assert prod_env.is_demo_allowed is False

    # Explicit conflicting ENVIRONMENT + PRODUCTION flags must fail safely
    for bad_env, bad_prod in (("development", True), ("testing", True), ("production", False)):
        bad = Settings(environment=bad_env, production=bad_prod, _env_file=None)
        with pytest.raises(RuntimeError):
            validate_config(bad)


# ---------------------------------------------------------------------------
# Group 2: Demo-Mode Bypass Prevention in Production
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_production_rejects_simulated_events_even_if_demo_toggled(
    client: AsyncClient,
    monkeypatch,
):
    monkeypatch.setattr(settings, "production", True)
    monkeypatch.setattr(settings, "demo_mode", True)

    res = await client.post(
        "/api/events",
        headers={"X-API-Key": settings.edge_api_key},
        json={
            "event_id": "EVT-PROD-SIM-001",
            "event_type": "POTHOLE",
            "bus_id": "BUS-001",
            "severity": "HIGH",
            "confidence": 0.9,
            "latitude": 18.52,
            "longitude": 73.85,
            "source": "SIMULATED",
        },
    )
    assert res.status_code == 422


# ---------------------------------------------------------------------------
# Group 3: Production Admin Provisioning & Demo Seeding Isolation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_production_blocks_demo_seeding(db_session: AsyncSession, monkeypatch):
    monkeypatch.setattr(settings, "production", True)
    with pytest.raises(RuntimeError):
        await seed_demo_data(db_session)

    count = (await db_session.execute(select(func.count(User.id)))).scalar() or 0
    assert count == 0


@pytest.mark.asyncio
async def test_production_admin_bootstrap_requires_explicit_strong_creds(
    db_session: AsyncSession,
    monkeypatch,
):
    monkeypatch.setattr(settings, "production", True)
    monkeypatch.setattr(settings, "bootstrap_admin_username", "")
    monkeypatch.setattr(settings, "bootstrap_admin_password", "")

    with pytest.raises(RuntimeError):
        await ensure_production_admin(db_session)

    # Weak or demo password must fail safely without leaking the password
    monkeypatch.setattr(settings, "bootstrap_admin_username", "admin")
    monkeypatch.setattr(settings, "bootstrap_admin_password", "admin123")
    with pytest.raises(RuntimeError) as exc:
        await ensure_production_admin(db_session)
    assert "admin123" not in str(exc.value)

    count = (await db_session.execute(select(func.count(User.id)))).scalar() or 0
    assert count == 0


@pytest.mark.asyncio
async def test_production_admin_bootstrap_provisions_once_and_never_resets(
    db_session: AsyncSession,
    monkeypatch,
):
    first_pass = "InitialStrongProdPass!2026"
    other_pass = "AttemptedOverwritePass!9999"

    monkeypatch.setattr(settings, "production", True)
    monkeypatch.setattr(settings, "bootstrap_admin_username", "ops_root")
    monkeypatch.setattr(settings, "bootstrap_admin_password", first_pass)

    res1 = await ensure_production_admin(db_session)
    assert res1["status"] == "provisioned"

    admin = (await db_session.execute(select(User).where(User.username == "ops_root"))).scalar_one()
    assert admin.role == "ADMIN"
    assert admin.password_hash != first_pass
    assert admin.password_hash.startswith("$2")
    assert verify_password(first_pass, admin.password_hash)
    saved_hash = admin.password_hash

    # Subsequent startup with different bootstrap password must NOT reset existing admin
    monkeypatch.setattr(settings, "bootstrap_admin_password", other_pass)
    res2 = await ensure_production_admin(db_session)
    assert res2["status"] == "existing_admin_present"

    await db_session.refresh(admin)
    assert admin.password_hash == saved_hash
    assert verify_password(first_pass, admin.password_hash)
    assert not verify_password(other_pass, admin.password_hash)


@pytest.mark.asyncio
async def test_production_admin_bootstrap_rejects_non_admin_username_collision(
    db_session: AsyncSession,
    viewer_user: User,
    monkeypatch,
):
    orig_hash = viewer_user.password_hash
    monkeypatch.setattr(settings, "production", True)
    monkeypatch.setattr(settings, "bootstrap_admin_username", viewer_user.username)
    monkeypatch.setattr(settings, "bootstrap_admin_password", "StrongBootstrapPass!2026")

    with pytest.raises(RuntimeError):
        await ensure_production_admin(db_session)

    refreshed = (await db_session.execute(select(User).where(User.id == viewer_user.id))).scalar_one()
    assert refreshed.role == "VIEWER"
    assert refreshed.password_hash == orig_hash


@pytest.mark.asyncio
async def test_dev_demo_seed_still_works_and_preserves_existing_passwords(
    db_session: AsyncSession,
    monkeypatch,
):
    monkeypatch.setattr(settings, "production", False)
    result = await seed_demo_data(db_session)
    assert result["status"] == "seeded"

    admin = (await db_session.execute(select(User).where(User.username == "admin"))).scalar_one()
    assert admin.password_hash.startswith("$2")
    assert verify_password("admin123", admin.password_hash)


# ---------------------------------------------------------------------------
# Group 4: Render Blueprint Static Consistency
# ---------------------------------------------------------------------------


def test_render_yaml_has_hardened_production_settings():
    render_text = Path(PROJECT_ROOT / "render.yaml").read_text()
    assert 'value: "production"' in render_text
    assert 'value: "true"' in render_text
    assert 'value: "false"' in render_text
    assert "urbansense-edge-key-change-me" not in render_text
    assert "change-me-to-a-random-secret-key" not in render_text
    assert 'value: "*"' not in render_text
    assert "BOOTSTRAP_ADMIN_USERNAME" in render_text
    assert "BOOTSTRAP_ADMIN_PASSWORD" in render_text
    assert "NEXT_PUBLIC_DEMO_MODE" in render_text
