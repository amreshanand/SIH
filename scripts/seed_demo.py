#!/usr/bin/env python3
"""Safe Python CLI for seeding UrbanSense AI demo data in non-production environments."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

SAMPLE_ENDPOINTS = (
    "GET /api/buses",
    "GET /api/events",
    "GET /api/issues",
    "GET /api/incidents",
    "GET /api/dashboard/stats",
    "GET /docs",
)


def _env_truthy(val: str | None) -> bool:
    return (val or "").strip().lower() in {"1", "true", "yes", "on"}


def ensure_non_production_env() -> None:
    """Abort if environment variables indicate a production configuration."""
    environment = (os.environ.get("ENVIRONMENT") or "").strip().lower()
    production_flag = _env_truthy(os.environ.get("PRODUCTION"))
    if environment == "production" or production_flag:
        raise RuntimeError(
            "Refusing to run demo seeding in production (ENVIRONMENT=production or PRODUCTION=true)."
        )


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    token: str | None = None,
    timeout: float = 10.0,
) -> tuple[int, dict[str, Any]]:
    body: bytes | None = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            data = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            data = {"detail": raw}
        return exc.code, data


def seed_via_api(
    base_url: str,
    *,
    token: str | None = None,
    username: str | None = None,
    password: str | None = None,
) -> dict[str, Any]:
    """Authenticate as ADMIN and call POST /api/demo/seed after checking production status."""
    clean_base = base_url.rstrip("/")
    status_code, health = _http_json(f"{clean_base}/api/system/health")
    if status_code != 200:
        raise RuntimeError(
            f"Backend health check failed at {clean_base}/api/system/health (HTTP {status_code})."
        )
    if health.get("production") is True:
        raise RuntimeError("Target backend reports production=true; refusing to seed.")
    if health.get("demo_mode") is not True:
        raise RuntimeError("Target backend has demo_mode disabled; demo seeding is only allowed when DEMO_MODE=true.")

    auth_token = token
    if not auth_token:
        if not username or not password:
            raise RuntimeError(
                "Admin authentication required: provide --token / URBANSENSE_TOKEN or --username and --password."
            )
        login_code, login_data = _http_json(
            f"{clean_base}/api/auth/login",
            method="POST",
            payload={"username": username, "password": password},
        )
        if login_code != 200 or not login_data.get("access_token"):
            detail = login_data.get("detail", f"HTTP {login_code}")
            raise RuntimeError(f"Admin login failed: {detail}")
        auth_token = str(login_data["access_token"])

    seed_code, seed_data = _http_json(
        f"{clean_base}/api/demo/seed",
        method="POST",
        token=auth_token,
        timeout=30.0,
    )
    if seed_code not in (200, 201):
        detail = seed_data.get("detail", f"HTTP {seed_code}")
        raise RuntimeError(f"Demo seed request failed (HTTP {seed_code}): {detail}")
    return seed_data


async def seed_directly(*, force: bool = False) -> dict[str, Any]:
    """Run direct database seeding strictly in non-production environments with DEMO_MODE=true."""
    from backend.app.core.config import settings
    from backend.app.database.session import async_session_factory
    from backend.app.seed.demo_data import seed_demo_data

    if settings.production or settings.environment == "production":
        raise RuntimeError("Refusing to seed when backend settings specify production.")
    if not settings.is_demo_allowed:
        raise RuntimeError("Refusing direct seed when DEMO_MODE is not enabled.")

    async with async_session_factory() as db:
        return await seed_demo_data(db, force=force)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Seed demo data into a local non-production UrbanSense AI backend or database."
    )
    parser.add_argument(
        "--mode",
        choices=("api", "db"),
        default="api",
        help="Seed via authenticated HTTP API ('api') or direct async SQLAlchemy session ('db').",
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("BACKEND_URL", "http://localhost:8000"),
        help="Backend base URL for --mode api (default: BACKEND_URL or http://localhost:8000).",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("URBANSENSE_TOKEN"),
        help="Admin Bearer JWT for --mode api.",
    )
    parser.add_argument(
        "--username",
        default=os.environ.get("URBANSENSE_ADMIN_USERNAME"),
        help="Admin username used to obtain JWT if --token is not given.",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("URBANSENSE_ADMIN_PASSWORD"),
        help="Admin password used to obtain JWT if --token is not given.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Reset existing non-admin demo tables before reseeding (direct --mode db only).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate environment safety guards and configuration without mutating data.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        ensure_non_production_env()
    except RuntimeError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    if args.dry_run:
        print(
            json.dumps(
                {
                    "status": "dry_run_ok",
                    "mode": args.mode,
                    "base_url": args.base_url if args.mode == "api" else None,
                },
                indent=2,
            )
        )
        return 0

    try:
        if args.mode == "db":
            result = asyncio.run(seed_directly(force=args.force))
        else:
            result = seed_via_api(
                args.base_url,
                token=args.token,
                username=args.username,
                password=args.password,
            )
    except (RuntimeError, urllib.error.URLError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2, default=str))
    print("\nSample endpoints:")
    for ep in SAMPLE_ENDPOINTS:
        print(f"  {ep}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
