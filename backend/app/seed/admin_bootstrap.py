"""Controlled production administrator provisioning without hardcoded defaults.

Used in two ways:
1. During production startup (`ensure_production_admin`) when zero ADMIN accounts
   exist in the database and `BOOTSTRAP_ADMIN_USERNAME` + strong
   `BOOTSTRAP_ADMIN_PASSWORD` are supplied in the environment. Never overwrites
   or resets an existing ADMIN password.
2. Manually via CLI (`python -m backend.app.seed.admin_bootstrap --username ops_admin`)
   which prompts securely via `getpass` when password env vars are unset.
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
from typing import Optional

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings, validate_bootstrap_admin_credentials
from backend.app.core.logging_setup import get_logger
from backend.app.core.security import get_password_hash
from backend.app.models import User

log = get_logger("urbansense.bootstrap")


_BOOTSTRAP_ADVISORY_LOCK_ID = 72612401


async def ensure_production_admin(
    db: AsyncSession,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> dict:
    """Ensure at least one ADMIN user exists in production without weak defaults.

    - Acquires a PostgreSQL transaction-level advisory lock when running on
      PostgreSQL so simultaneous multi-replica startups serialize safely
      without introducing extra tables.
    - If an ADMIN user already exists in the database, returns immediately and
      NEVER resets or modifies existing administrator passwords.
    - If zero ADMIN users exist, validates explicit bootstrap credentials
      (>= 12 characters, non-weak) and provisions the initial ADMIN account using
      the project's bcrypt password hasher.
    - Raises RuntimeError if no ADMIN exists and bootstrap credentials are absent
      or invalid.
    """
    try:
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            await db.execute(
                text("SELECT pg_advisory_xact_lock(:lock_id)"),
                {"lock_id": _BOOTSTRAP_ADVISORY_LOCK_ID},
            )
    except Exception:
        # Mock/non-PG test sessions fall back to the IntegrityError guard below.
        pass

    admin_count = (
        await db.execute(select(func.count(User.id)).where(User.role == "ADMIN"))
    ).scalar() or 0
    if admin_count > 0:
        return {"status": "existing_admin_present", "admin_count": admin_count}

    raw_user = settings.bootstrap_admin_username if username is None else username
    raw_pass = settings.bootstrap_admin_password if password is None else password
    uname = (raw_user or "").strip()
    pwd = raw_pass or ""

    if not uname or not pwd:
        raise RuntimeError(
            "PRODUCTION=true startup blocked: no ADMIN user exists in the database. "
            "Configure BOOTSTRAP_ADMIN_USERNAME and strong BOOTSTRAP_ADMIN_PASSWORD "
            "(>= 12 chars) for initial provisioning, or run "
            "'python -m backend.app.seed.admin_bootstrap' prior to startup."
        )

    validate_bootstrap_admin_credentials(uname, pwd)

    existing_user = (
        await db.execute(select(User).where(User.username == uname))
    ).scalar_one_or_none()
    if existing_user is not None:
        raise RuntimeError(
            "Cannot provision initial ADMIN: target username already exists in the database."
        )

    admin = User(
        username=uname,
        password_hash=get_password_hash(pwd),
        role="ADMIN",
        department=None,
    )
    db.add(admin)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        concurrent_admin_count = (
            await db.execute(select(func.count(User.id)).where(User.role == "ADMIN"))
        ).scalar() or 0
        if concurrent_admin_count > 0:
            return {"status": "existing_admin_present", "admin_count": concurrent_admin_count}
        raise RuntimeError(
            "Cannot provision initial ADMIN: target username already exists in the database."
        )

    log.info("Provisioned initial production ADMIN account for username '%s'.", uname)
    return {"status": "provisioned", "username": uname}


async def _run_cli(username: str, password: str) -> dict:
    from backend.app.database.session import async_session_factory

    async with async_session_factory() as db:
        return await ensure_production_admin(db, username=username, password=password)


def cli_main() -> None:
    parser = argparse.ArgumentParser(description="Provision initial UrbanSense production ADMIN")
    parser.add_argument("--username", default=settings.bootstrap_admin_username or "")
    args = parser.parse_args()

    uname = (args.username or "").strip()
    if not uname:
        uname = input("Admin username: ").strip()

    pwd = settings.bootstrap_admin_password or getpass.getpass("Admin password (>= 12 chars): ")
    if not settings.bootstrap_admin_password:
        confirm = getpass.getpass("Confirm admin password: ")
        if pwd != confirm:
            raise SystemExit("Passwords do not match.")

    result = asyncio.run(_run_cli(uname, pwd))
    print(f"Provisioning result: {result['status']}")


if __name__ == "__main__":
    cli_main()
