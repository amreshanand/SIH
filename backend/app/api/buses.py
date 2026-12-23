from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.deps import edge_or_user, require_admin
from backend.app.database.session import get_db
from backend.app.models import Bus, Camera, Event, GPSPoint, Route, User
from backend.app.schemas.bus import (
    BusCreate,
    BusLocationResponse,
    BusResponse,
    CameraResponse,
    RouteCreate,
    RouteResponse,
    TelemetryCreate,
)
from backend.app.websocket.manager import ws_manager

router = APIRouter(prefix="/buses", tags=["Buses"])


async def _latest_gps_locations(
    db: AsyncSession,
    bus_id: uuid.UUID | None = None,
) -> dict[uuid.UUID, GPSPoint]:
    """Most recent GPSPoint per bus using deterministic window ranking."""
    ranked = select(
        GPSPoint.id.label("pid"),
        func.row_number()
        .over(
            partition_by=GPSPoint.bus_id,
            order_by=(GPSPoint.timestamp.desc(), GPSPoint.id.desc()),
        )
        .label("rn"),
    )
    if bus_id is not None:
        ranked = ranked.where(GPSPoint.bus_id == bus_id)
    ranked_sq = ranked.subquery()
    stmt = select(GPSPoint).join(ranked_sq, (GPSPoint.id == ranked_sq.c.pid) & (ranked_sq.c.rn == 1))
    result = await db.execute(stmt)
    return {p.bus_id: p for p in result.scalars().all()}


async def _latest_event_locations(
    db: AsyncSession,
    bus_id: uuid.UUID | None = None,
) -> dict[uuid.UUID, Event]:
    """Most recent Event per bus (fallback GPS source) with deterministic ranking."""
    ranked = select(
        Event.id.label("eid"),
        func.row_number()
        .over(
            partition_by=Event.bus_id,
            order_by=(Event.created_at.desc(), Event.id.desc()),
        )
        .label("rn"),
    )
    if bus_id is not None:
        ranked = ranked.where(Event.bus_id == bus_id)
    ranked_sq = ranked.subquery()
    stmt = select(Event).join(ranked_sq, (Event.id == ranked_sq.c.eid) & (ranked_sq.c.rn == 1))
    result = await db.execute(stmt)
    return {e.bus_id: e for e in result.scalars().all()}


def _bus_location(bus: Bus, event: Event | None, gps: GPSPoint | None = None) -> dict:
    if gps is not None:
        return {
            "bus_id": str(bus.id),
            "bus_number": bus.bus_number,
            "status": bus.status,
            "route_id": str(bus.route_id) if bus.route_id else None,
            "latitude": gps.latitude,
            "longitude": gps.longitude,
            "speed": gps.speed,
            "heading": gps.heading,
            "last_updated": gps.timestamp,
            "source": "GPS_TELEMETRY",
        }
    return {
        "bus_id": str(bus.id),
        "bus_number": bus.bus_number,
        "status": bus.status,
        "route_id": str(bus.route_id) if bus.route_id else None,
        "latitude": event.latitude if event else None,
        "longitude": event.longitude if event else None,
        "speed": None,
        "heading": None,
        "last_updated": event.created_at.isoformat() if event else None,
        "source": event.source if event else None,
    }


@router.post("", response_model=BusResponse, status_code=201)
async def create_bus(
    payload: BusCreate,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> Bus:
    bus = Bus(bus_number=payload.bus_number, route_id=payload.route_id, status=payload.status)
    db.add(bus)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        detail = str(getattr(exc, "orig", exc)).lower()
        if "unique" in detail or "bus_number" in detail:
            raise HTTPException(status_code=409, detail=f"Bus '{payload.bus_number}' already exists") from exc
        raise HTTPException(status_code=422, detail="Invalid route_id or bus constraint violation") from exc
    await db.refresh(bus)
    return bus


@router.get("", response_model=list[BusResponse])
async def list_buses(db: AsyncSession = Depends(get_db)) -> list[Bus]:
    result = await db.execute(select(Bus).order_by(Bus.bus_number))
    return list(result.scalars().all())


# NOTE: declared BEFORE "/{bus_id}" so an exact-match /locations is not
# swallowed by the generic slug and rejected as an invalid UUID.
@router.get("/locations", response_model=list[BusLocationResponse])
async def list_bus_locations(db: AsyncSession = Depends(get_db)) -> list[dict]:
    buses = (await db.execute(select(Bus).order_by(Bus.bus_number))).scalars().all()
    latest_gps = await _latest_gps_locations(db)
    latest_events = await _latest_event_locations(db)
    return [_bus_location(bus, latest_events.get(bus.id), latest_gps.get(bus.id)) for bus in buses]


async def _resolve_bus_by_ref(bus_ref: str, db: AsyncSession) -> Bus | None:
    try:
        bid = uuid.UUID(bus_ref)
    except ValueError:
        bid = None
    if bid is not None:
        bus = (await db.execute(select(Bus).where(Bus.id == bid))).scalar_one_or_none()
        if bus is not None:
            return bus
    return (await db.execute(select(Bus).where(Bus.bus_number == str(bus_ref)))).scalar_one_or_none()


@router.get("/{bus_id}", response_model=BusResponse)
async def get_bus(bus_id: str, db: AsyncSession = Depends(get_db)) -> Bus:
    bus = await _resolve_bus_by_ref(bus_id, db)
    if not bus:
        raise HTTPException(status_code=404, detail=f"Bus {bus_id} not found")
    return bus


@router.get("/{bus_id}/location", response_model=BusLocationResponse)
async def get_bus_location(bus_id: str, db: AsyncSession = Depends(get_db)) -> dict:
    try:
        bid = uuid.UUID(bus_id)
    except ValueError:
        bid = None
    if bid is not None:
        result = await db.execute(select(Bus).where(Bus.id == bid))
        bus = result.scalar_one_or_none()
    else:
        bus = None
    if bus is None:
        result = await db.execute(select(Bus).where(Bus.bus_number == str(bus_id)))
        bus = result.scalar_one_or_none()
    if not bus:
        raise HTTPException(status_code=404, detail=f"Bus {bus_id} not found")
    latest_gps = await _latest_gps_locations(db, bus_id=bus.id)
    latest_events = await _latest_event_locations(db, bus_id=bus.id)
    return _bus_location(bus, latest_events.get(bus.id), latest_gps.get(bus.id))


@router.post("/{bus_id}/telemetry", status_code=201)
async def ingest_telemetry(
    bus_id: str,
    payload: TelemetryCreate,
    db: AsyncSession = Depends(get_db),
    _actor: str = Depends(edge_or_user),
) -> dict:
    try:
        bid = uuid.UUID(bus_id)
    except ValueError:
        bid = None

    if bid is not None:
        result = await db.execute(select(Bus).where(Bus.id == bid))
        bus = result.scalar_one_or_none()
    else:
        bus = None

    if bus is None:
        result = await db.execute(select(Bus).where(Bus.bus_number == str(bus_id)))
        bus = result.scalar_one_or_none()

    if not bus:
        raise HTTPException(status_code=404, detail=f"Bus {bus_id} not found")

    ts = payload.timestamp or datetime.now(timezone.utc).isoformat()
    gps_point = GPSPoint(
        bus_id=bus.id,
        latitude=payload.latitude,
        longitude=payload.longitude,
        speed=payload.speed,
        heading=payload.heading,
        timestamp=ts,
    )
    db.add(gps_point)
    await db.commit()
    await db.refresh(gps_point)

    telemetry_data = {
        "bus_id": str(bus.id),
        "bus_number": bus.bus_number,
        "latitude": gps_point.latitude,
        "longitude": gps_point.longitude,
        "speed": gps_point.speed,
        "heading": gps_point.heading,
        "timestamp": gps_point.timestamp,
        "status": bus.status,
    }

    # Broadcast live location update to WebSocket "buses" channel
    await ws_manager.broadcast("buses", {"type": "telemetry", "data": telemetry_data})

    return {
        "status": "success",
        "telemetry": telemetry_data,
    }


@router.get("/{bus_id}/cameras", response_model=list[CameraResponse])
async def get_bus_cameras(bus_id: str, db: AsyncSession = Depends(get_db)) -> list[Camera]:
    bus = await _resolve_bus_by_ref(bus_id, db)
    if not bus:
        raise HTTPException(status_code=404, detail=f"Bus {bus_id} not found")
    result = await db.execute(select(Camera).where(Camera.bus_id == bus.id))
    return list(result.scalars().all())



@router.post("/routes", response_model=RouteResponse, status_code=201)
async def create_route(
    payload: RouteCreate,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> Route:
    route = Route(
        route_name=payload.route_name,
        start_stop=payload.start_stop,
        end_stop=payload.end_stop,
        stops=payload.stops,
        distance_km=payload.distance_km,
        scheduled_duration_min=payload.scheduled_duration_min,
    )
    db.add(route)
    await db.commit()
    await db.refresh(route)
    return route


@router.get("/routes/all", response_model=list[RouteResponse])
async def list_routes(db: AsyncSession = Depends(get_db)) -> list[Route]:
    result = await db.execute(select(Route).order_by(Route.route_name))
    return list(result.scalars().all())
