"""Adaptive spatial engine.

UrbanSense AI spatial work should use PostGIS when the extension is available,
and fall back to an in-process haversine implementation when it is not.

This module detects PostGIS at runtime and exposes a uniform interface:

    spatial_engine()            -> "postgis" | "haversine"
    distance_m(lat1, lon1, ...) -> meters
    within_m(lat1, lon1, lat2, lon2, radius_m) -> bool
    clustering_available()      -> bool

Callers never need to know which backend is in use. The active backend is
reported truthfully via /api/system/health.
"""
from __future__ import annotations

import math
import uuid
from typing import Awaitable, Iterable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings

_ALLOWED_SPATIAL_TABLES = frozenset(
    {
        "events",
        "issues",
        "incidents",
        "gps_points",
        "traffic_records",
        "verification_records",
    }
)


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


async def postgis_available(db: AsyncSession) -> bool:
    """Return True if the PostGIS extension is installed in this database."""
    if settings.spatial_engine == "haversine":
        return False
    if db is None or db.bind is None:
        return False
    try:
        # Probe on a separate connection so a failed probe never aborts the
        # caller's transaction nor expires its loaded objects.
        async with db.bind.connect() as conn:
            r = await conn.execute(text("SELECT PostGIS_Version()"))
            return r.scalar() is not None
    except Exception:
        return False


async def spatial_engine(db: AsyncSession) -> str:
    """Return the active spatial engine for a given DB session."""
    if await postgis_available(db):
        return "postgis"
    return "haversine"


def distance_m(
    lat1: float, lon1: float, lat2: float, lon2: float,
    spatial: str = "haversine",
    db: AsyncSession | None = None,
) -> float | Awaitable[float]:
    """Distance in meters. Uses WGS84 spheroid ST_Distance when PostGIS is active,
    otherwise falls back to in-process Haversine."""
    if spatial == "postgis" and db is not None:
        return distance_m_async(lat1, lon1, lat2, lon2, db)
    return _haversine_m(lat1, lon1, lat2, lon2)


async def distance_m_async(
    lat1: float, lon1: float, lat2: float, lon2: float, db: AsyncSession
) -> float:
    if not await postgis_available(db):
        return _haversine_m(lat1, lon1, lat2, lon2)
    r = await db.execute(
        text(
            "SELECT ST_Distance("
            "ST_SetSRID(ST_MakePoint(:lon1, :lat1), 4326)::geography, "
            "ST_SetSRID(ST_MakePoint(:lon2, :lat2), 4326)::geography)"
        ),
        {"lon1": lon1, "lat1": lat1, "lon2": lon2, "lat2": lat2},
    )
    val = r.scalar()
    return float(val) if val is not None else _haversine_m(lat1, lon1, lat2, lon2)


async def within_m(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    radius_m: float,
    db: AsyncSession | None = None,
) -> bool:
    """Return True when two WGS84 coordinates are within `radius_m` meters."""
    if db is not None and await postgis_available(db):
        r = await db.execute(
            text(
                "SELECT ST_DWithin("
                "ST_SetSRID(ST_MakePoint(:lon1, :lat1), 4326)::geography, "
                "ST_SetSRID(ST_MakePoint(:lon2, :lat2), 4326)::geography, "
                ":radius_m)"
            ),
            {"lon1": lon1, "lat1": lat1, "lon2": lon2, "lat2": lat2, "radius_m": radius_m},
        )
        return bool(r.scalar())
    return _haversine_m(lat1, lon1, lat2, lon2) <= radius_m


async def sync_geog_point(
    db: AsyncSession,
    table_name: str,
    record_id: uuid.UUID,
    latitude: float,
    longitude: float,
) -> bool:
    """Explicitly sync `geog` geography(Point, 4326) when PostGIS + column exist."""
    if table_name not in _ALLOWED_SPATIAL_TABLES:
        raise ValueError(f"Unsupported spatial table: {table_name}")
    if not await postgis_available(db):
        return False
    col_check = await db.execute(
        text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = :t AND column_name = 'geog'"
        ),
        {"t": table_name},
    )
    if not col_check.scalar():
        return False
    await db.execute(
        text(
            f"UPDATE {table_name} SET geog = "
            "ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography "
            "WHERE id = :rid"
        ),
        {"lon": longitude, "lat": latitude, "rid": record_id},
    )
    return True


async def find_nearby_issues_postgis(
    db: AsyncSession,
    *,
    issue_type: str,
    statuses: Iterable[str],
    latitude: float,
    longitude: float,
    radius_m: float,
) -> list[tuple[uuid.UUID, float]]:
    """Query nearby active issues using PostGIS `ST_DWithin` + GiST `geog` index."""
    res = await db.execute(
        text(
            "SELECT id, "
            "ST_Distance(geog, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) AS distance_m "
            "FROM issues "
            "WHERE issue_type = :issue_type "
            "AND status = ANY(:statuses) "
            "AND geog IS NOT NULL "
            "AND ST_DWithin(geog, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :radius_m) "
            "ORDER BY distance_m ASC"
        ),
        {
            "issue_type": issue_type,
            "statuses": list(statuses),
            "lon": longitude,
            "lat": latitude,
            "radius_m": float(radius_m),
        },
    )
    return [(row[0], float(row[1])) for row in res.fetchall()]


async def clustering_available(db: AsyncSession) -> bool:
    """Whether true GeoSpatial clustering (GiST + ST_DWithin) is available."""
    return await postgis_available(db)
