from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.deps import require_edge_device
from backend.app.database.session import get_db
from backend.app.models import SensingSession

router = APIRouter(prefix="/sensing", tags=["Sensing"])


class SessionStart(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    bus_id: str = Field(min_length=1, max_length=50)
    camera_id: str = Field(min_length=1, max_length=50)
    gps_source: str = Field(default="simulated", max_length=32)
    ai_mode: str = Field(default="mock", max_length=32)
    model_name: Optional[str] = Field(default=None, max_length=255)
    metadata: Optional[dict] = None


class SessionUpdate(BaseModel):
    frame_count: Optional[int] = Field(default=None, ge=0)
    event_count: Optional[int] = Field(default=None, ge=0)
    upload_count: Optional[int] = Field(default=None, ge=0)
    error_count: Optional[int] = Field(default=None, ge=0)
    status: Optional[str] = Field(default=None, max_length=20)
    gps_source: Optional[str] = Field(default=None, max_length=32)
    ai_mode: Optional[str] = Field(default=None, max_length=32)
    metadata: Optional[dict] = None


@router.post("/sessions/start")
async def start_session(
    payload: SessionStart,
    db: AsyncSession = Depends(get_db),
    _actor: str = Depends(require_edge_device),
) -> dict:
    existing = await db.execute(
        select(SensingSession).where(SensingSession.session_id == payload.session_id)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Session already exists")
    session = SensingSession(
        session_id=payload.session_id,
        bus_id=payload.bus_id,
        camera_id=payload.camera_id,
        started_at=datetime.now(timezone.utc),
        gps_source=payload.gps_source,
        ai_mode=payload.ai_mode,
        model_name=payload.model_name,
        metadata_json=payload.metadata,
        status="ACTIVE",
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return {"session_id": session.session_id, "status": session.status}


@router.post("/sessions/{session_id}/update")
async def update_session(
    session_id: str,
    payload: SessionUpdate,
    db: AsyncSession = Depends(get_db),
    _actor: str = Depends(require_edge_device),
) -> dict:
    result = await db.execute(select(SensingSession).where(SensingSession.session_id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if payload.frame_count is not None:
        session.frame_count = payload.frame_count
    if payload.event_count is not None:
        session.event_count = payload.event_count
    if payload.upload_count is not None:
        session.upload_count = payload.upload_count
    if payload.error_count is not None:
        session.error_count = payload.error_count
    if payload.status is not None:
        session.status = payload.status
    if payload.gps_source is not None:
        session.gps_source = payload.gps_source
    if payload.ai_mode is not None:
        session.ai_mode = payload.ai_mode
    if payload.metadata is not None:
        merged = dict(session.metadata_json or {})
        merged.update(payload.metadata)
        session.metadata_json = merged
    await db.commit()
    await db.refresh(session)
    return {
        "session_id": session.session_id,
        "status": session.status,
        "frame_count": session.frame_count,
        "event_count": session.event_count,
        "upload_count": session.upload_count,
        "error_count": session.error_count,
    }


@router.post("/sessions/{session_id}/close")
async def close_session(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    _actor: str = Depends(require_edge_device),
) -> dict:
    result = await db.execute(select(SensingSession).where(SensingSession.session_id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    session.ended_at = datetime.now(timezone.utc)
    session.status = "CLOSED"
    await db.commit()
    await db.refresh(session)
    return {
        "session_id": session.session_id,
        "status": "CLOSED",
        "duration_seconds": max(0, (session.ended_at - session.started_at).total_seconds()),
        "frame_count": session.frame_count,
        "event_count": session.event_count,
        "upload_count": session.upload_count,
        "error_count": session.error_count,
    }


def _serialize_session(s: SensingSession) -> dict:
    return {
        "session_id": s.session_id,
        "bus_id": s.bus_id,
        "camera_id": s.camera_id,
        "started_at": s.started_at.isoformat() if s.started_at else None,
        "ended_at": s.ended_at.isoformat() if s.ended_at else None,
        "gps_source": s.gps_source,
        "ai_mode": s.ai_mode,
        "model_name": s.model_name,
        "frame_count": s.frame_count,
        "event_count": s.event_count,
        "upload_count": s.upload_count,
        "error_count": s.error_count,
        "status": s.status,
    }


@router.get("/sessions/active")
async def active_sessions(db: AsyncSession = Depends(get_db)) -> dict:
    result = await db.execute(
        select(SensingSession).where(SensingSession.status == "ACTIVE").order_by(SensingSession.started_at.desc())
    )
    sessions = list(result.scalars().all())
    return {"total": len(sessions), "sessions": [_serialize_session(s) for s in sessions]}


@router.get("/sessions")
async def list_sessions(
    bus_id: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
) -> dict:
    q = select(SensingSession)
    count_q = select(func.count(SensingSession.id))
    if bus_id:
        q = q.where(SensingSession.bus_id == bus_id)
        count_q = count_q.where(SensingSession.bus_id == bus_id)
    total = (await db.execute(count_q)).scalar() or 0
    q = q.order_by(SensingSession.started_at.desc()).offset(skip).limit(limit)
    sessions = list((await db.execute(q)).scalars().all())
    return {"total": total, "sessions": [_serialize_session(s) for s in sessions]}

