from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.deps import edge_or_user, rate_limit_verification
from backend.app.database.session import get_db
from backend.app.models import Bus, Issue, VerificationRecord
from backend.app.schemas.verification import VerificationCreate, VerificationResponse
from backend.app.services.verification_service import process_verification
from backend.app.websocket.manager import ws_manager

router = APIRouter(prefix="/verification", tags=["Verification"])
logger = logging.getLogger(__name__)


@router.post("", status_code=201)
async def create_verification(
    payload: VerificationCreate,
    db: AsyncSession = Depends(get_db),
    _actor: str = Depends(edge_or_user),
    _rl: None = Depends(rate_limit_verification),
) -> dict:
    issue_result = await db.execute(select(Issue).where(Issue.id == payload.issue_id))
    issue = issue_result.scalar_one_or_none()
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")

    bus: Bus | None = None
    try:
        bus_uuid = payload.bus_id if isinstance(payload.bus_id, uuid.UUID) else uuid.UUID(str(payload.bus_id))
    except ValueError:
        bus_uuid = None
    if bus_uuid is not None:
        bus = (await db.execute(select(Bus).where(Bus.id == bus_uuid))).scalar_one_or_none()
    if bus is None:
        bus = (await db.execute(select(Bus).where(Bus.bus_number == str(payload.bus_id)))).scalar_one_or_none()
    if not bus:
        raise HTTPException(status_code=404, detail=f"Bus {payload.bus_id} not found")

    result = await process_verification(
        issue_id=payload.issue_id,
        bus_id=bus.id,
        latitude=payload.latitude,
        longitude=payload.longitude,
        detection_result=payload.detection_result,
        confidence=payload.confidence,
        evidence_url=payload.evidence_url,
        db=db,
    )

    base = {
        "issue_id": str(payload.issue_id),
        "bus_id": str(bus.id),
        "detection_result": payload.detection_result,
        "confidence": payload.confidence,
        "latitude": payload.latitude,
        "longitude": payload.longitude,
    }

    if result.get("status") == "rejected_out_of_range":
        raise HTTPException(status_code=422, detail=result.get("reason", "Verification coordinates out of range"))

    if result.get("status") == "deduplicated":
        return {
            **base,
            "status": "deduplicated",
            "reason": result.get("reason"),
            "result": "PENDING",
        }

    await ws_manager.broadcast("events", {
        "type": "verification",
        "issue_id": str(payload.issue_id),
        "bus_id": str(payload.bus_id),
        "result": payload.detection_result,
        "confidence": payload.confidence,
        "issue_status": result.get("issue_status"),
    })

    return {
        **base,
        "status": "processed",
        "verification_id": result.get("verification_id"),
        "result": result.get("result", "PENDING"),
        "unique_clear_count": result.get("unique_clear_count", 0),
        "unique_detected_count": result.get("unique_detected_count", 0),
        "issue_status": result.get("issue_status"),
        "timestamp": datetime.now(timezone.utc),
    }


@router.get("/issue/{issue_id}", response_model=list[VerificationResponse])
async def get_verification_history(
    issue_id: str, db: AsyncSession = Depends(get_db)
) -> list[VerificationRecord]:
    try:
        iid = uuid.UUID(issue_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid issue ID")
    result = await db.execute(
        select(VerificationRecord)
        .where(VerificationRecord.issue_id == iid)
        .order_by(VerificationRecord.timestamp.desc())
    )
    return list(result.scalars().all())
