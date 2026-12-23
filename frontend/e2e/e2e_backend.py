"""Ephemeral, isolated E2E FastAPI server for Playwright tests on urbansense_test."""

from __future__ import annotations

import atexit
import os
import signal
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))


def _load_env_db_url() -> str:
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and line.startswith("DATABASE_URL="):
                return line.split("=", 1)[1].strip()
    return os.environ.get(
        "DATABASE_URL",
        "postgresql+asyncpg://urbansense:urbansense@localhost:5432/urbansense",
    )


def _rewrite_db_url(base_url: str, db_name: str, scheme: str) -> str:
    _, rest = base_url.split("://", 1)
    query = ""
    if "?" in rest:
        rest, query = rest.split("?", 1)
    auth = ""
    if "@" in rest:
        auth, rest = rest.split("@", 1)
    host = rest.rsplit("/", 1)[0] + "/" + db_name
    url = f"{scheme}://{auth + '@' if auth else ''}{host}"
    return f"{url}?{query}" if query else url


BASE_DB_URL = _load_env_db_url()
os.environ["DATABASE_URL"] = _rewrite_db_url(BASE_DB_URL, "urbansense_test", "postgresql+asyncpg")
os.environ["DATABASE_URL_SYNC"] = _rewrite_db_url(BASE_DB_URL, "urbansense_test", "postgresql+psycopg2")
os.environ["ENVIRONMENT"] = "testing"
os.environ["PRODUCTION"] = "false"
os.environ["DEMO_MODE"] = "false"
os.environ["SECRET_KEY"] = "e2e-playwright-test-secret-key-at-least-32-chars"
os.environ["EDGE_API_KEY"] = "e2e-edge-key-for-playwright"
os.environ["CORS_ORIGINS"] = "http://127.0.0.1:3002,http://localhost:3002"
os.environ["LOGIN_RATE_LIMIT_PER_MINUTE"] = "60"

import sqlalchemy as sa  # noqa: E402
import uvicorn  # noqa: E402
from passlib.hash import bcrypt  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from backend.app import create_app  # noqa: E402
from backend.app.core.config import settings  # noqa: E402
from backend.app.database.base import Base  # noqa: E402
from backend.app.models import (  # noqa: E402
    Bus,
    Event,
    GPSPoint,
    Issue,
    IssueEvent,
    Route,
    TrafficRecord,
    User,
)

EVIDENCE_FILENAME = "e2e_smoke_sample.jpg"
EVIDENCE_PATH = settings.resolve_path(settings.evidence_dir) / EVIDENCE_FILENAME


def _cleanup_evidence() -> None:
    try:
        if EVIDENCE_PATH.exists():
            EVIDENCE_PATH.unlink()
    except OSError:
        pass


atexit.register(_cleanup_evidence)


def _seed_test_database() -> None:
    if "urbansense_test" not in settings.database_url_sync:
        raise RuntimeError(f"Refusing to run E2E seed against non-test DB: {settings.database_url_sync}")

    EVIDENCE_PATH.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (96, 64), color=(180, 90, 45)).save(EVIDENCE_PATH, format="JPEG")

    sync_engine = sa.create_engine(settings.database_url_sync)
    Base.metadata.create_all(sync_engine)

    with sync_engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(text(f'TRUNCATE TABLE "{table.name}" CASCADE'))

    now = datetime.now(timezone.utc)
    with Session(sync_engine) as session:
        admin = User(
            id=uuid.uuid4(),
            username="admin_e2e",
            password_hash=bcrypt.hash("AdminPass123!"),
            role="ADMIN",
        )
        authority = User(
            id=uuid.uuid4(),
            username="auth_e2e",
            password_hash=bcrypt.hash("AuthPass123!"),
            role="AUTHORITY",
            department="ROAD_MAINTENANCE",
        )
        viewer = User(
            id=uuid.uuid4(),
            username="viewer_e2e",
            password_hash=bcrypt.hash("ViewerPass123!"),
            role="VIEWER",
        )
        route = Route(
            id=uuid.uuid4(),
            route_name="PUNE-BRT-1",
            start_stop="Swargate",
            end_stop="Nigdi",
            distance_km=18.5,
            scheduled_duration_min=55,
        )
        session.add_all([admin, authority, viewer, route])
        session.flush()

        bus = Bus(
            id=uuid.uuid4(),
            bus_number="MH-12-E2E-01",
            route_id=route.id,
            status="ACTIVE",
        )
        session.add(bus)
        session.flush()

        gps = GPSPoint(
            id=uuid.uuid4(),
            bus_id=bus.id,
            latitude=18.5204,
            longitude=73.8567,
            speed=31.4,
            heading=90.0,
            timestamp=now.isoformat(),
        )
        traffic = TrafficRecord(
            id=uuid.uuid4(),
            bus_id=bus.id,
            latitude=18.5204,
            longitude=73.8567,
            road_segment="FC Road E2E Corridor",
            vehicle_count=46,
            vehicle_distribution={"car": 28, "bus": 4, "motorcycle": 14},
            average_speed=15.0,
            congestion_score=84,
            bus_speed=18.5,
        )
        event = Event(
            id=uuid.uuid4(),
            event_id="evt_e2e_001",
            event_type="POTHOLE",
            bus_id=bus.id,
            severity="HIGH",
            confidence=0.92,
            latitude=18.5204,
            longitude=73.8567,
            evidence_url=f"/data/evidence/{EVIDENCE_FILENAME}",
            metadata_json={"gps_fixed": True, "location": "FC Road E2E"},
            source="EDGE_AI",
            ward="Shivajinagar",
            track_id=101,
        )
        issue_xss = Issue(
            id=uuid.uuid4(),
            issue_id="ISS-E2E-001",
            issue_type="POTHOLE",
            severity="HIGH",
            confidence=0.92,
            latitude=18.5204,
            longitude=73.8567,
            first_seen=now,
            last_seen=now,
            observation_count=2,
            affected_road="FC Road E2E",
            department="ROAD_MAINTENANCE",
            status="OPEN",
            ward="Shivajinagar",
            consensus_level="CONFIRMED",
            unique_bus_count=2,
            distinct_buses_observed=["MH-12-E2E-01", "MH-12-E2E-02"],
            metadata_json={
                "title": '<img src=x onerror="window.__xssTriggered=1"> FC Road XSS Probe',
                "evidence_urls": [f"/data/evidence/{EVIDENCE_FILENAME}"],
            },
        )
        issue_pending = Issue(
            id=uuid.uuid4(),
            issue_id="ISS-E2E-002",
            issue_type="DAMAGED_ROAD",
            severity="MEDIUM",
            confidence=0.81,
            latitude=18.5240,
            longitude=73.8595,
            first_seen=now,
            last_seen=now,
            observation_count=1,
            affected_road="JM Road E2E",
            department="ROAD_MAINTENANCE",
            status="PENDING_VERIFICATION",
            ward="Deccan",
            consensus_level="DETECTED",
            unique_bus_count=1,
            distinct_buses_observed=["MH-12-E2E-01"],
            metadata_json={"title": "JM Road Pending Verification"},
        )
        session.add_all([gps, traffic, event, issue_xss, issue_pending])
        session.flush()

        session.add(
            IssueEvent(
                id=uuid.uuid4(),
                issue_id=issue_xss.id,
                event_id=event.id,
            )
        )
        session.commit()

    sync_engine.dispose()


def _handle_signal(_signum, _frame) -> None:
    _cleanup_evidence()
    raise SystemExit(0)


signal.signal(signal.SIGTERM, _handle_signal)
signal.signal(signal.SIGINT, _handle_signal)

_seed_test_database()
app = create_app()

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8002, log_level="warning")
