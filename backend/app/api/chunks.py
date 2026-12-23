"""API endpoints for 500-Meter Road Chunks."""

from __future__ import annotations

import copy
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.deps import require_authority
from backend.app.database.session import get_db
from backend.app.models import AuditLog, Issue, IssueResolution, User
from backend.app.services.issue_service import DEPARTMENT_ROUTING
from backend.app.services.road_chunking_service import road_chunk_service

router = APIRouter(prefix="/chunks", tags=["Road Chunks"])

_CHUNK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def _validate_chunk_id(chunk_id: str) -> str:
    clean = chunk_id.strip().upper()
    if not _CHUNK_ID_RE.match(clean):
        raise HTTPException(status_code=400, detail="Invalid chunk ID format")
    return clean


class ChunkDispatchRequest(BaseModel):
    notes: Optional[str] = Field(default=None, max_length=500)


@router.get("")
async def list_road_chunks(
    corridor_id: Optional[str] = None,
    chunk_id: Optional[str] = None,
    status: Optional[str] = None,
    ward: Optional[str] = None,
    min_issues: Optional[int] = Query(default=None, ge=0),
    skip: int = Query(0, ge=0),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Returns persisted 500m road chunks with geometry, health scores, and active issue counts."""
    clean_chunk_filter = _validate_chunk_id(chunk_id) if chunk_id is not None else None

    chunks = await road_chunk_service.get_all_chunks_with_metrics(db)

    filtered = chunks
    if clean_chunk_filter:
        filtered = [c for c in filtered if c["chunk_id"].upper() == clean_chunk_filter]
    if corridor_id:
        filtered = [c for c in filtered if c["corridor_id"].lower() == corridor_id.lower()]
    if status:
        filtered = [c for c in filtered if c["status"].upper() == status.upper()]
    if ward:
        filtered = [c for c in filtered if ward.lower() in c.get("ward", "").lower()]
    if min_issues is not None:
        filtered = [c for c in filtered if c["active_issues_count"] >= min_issues]

    total_filtered = len(filtered)
    paged = filtered[skip : skip + limit] if limit is not None else filtered[skip:]

    return {
        "chunks": paged,
        "total": total_filtered,
        "total_unfiltered": len(chunks),
    }


@router.get("/summary")
async def road_chunks_summary(db: AsyncSession = Depends(get_db)) -> dict:
    """Returns city-wide network road chunk statistics and PCI health distribution."""
    chunks = await road_chunk_service.get_all_chunks_with_metrics(db)

    total = len(chunks)
    excellent = sum(1 for c in chunks if c["status"] == "EXCELLENT")
    good = sum(1 for c in chunks if c["status"] == "GOOD")
    fair = sum(1 for c in chunks if c["status"] == "FAIR")
    poor = sum(1 for c in chunks if c["status"] == "POOR")

    avg_health = round(sum(c["health_score"] for c in chunks) / total, 1) if total > 0 else 100.0
    total_issues = sum(c["active_issues_count"] for c in chunks)
    hotspot_chunks = [c for c in chunks if c["active_issues_count"] > 0]
    hotspot_chunks.sort(key=lambda c: (c["active_issues_count"], -c["health_score"]), reverse=True)

    return {
        "total_chunks": total,
        "total_network_km": round(sum(float(c.get("length_m", 0) or 0) for c in chunks) / 1000.0, 1),
        "average_pci_health": avg_health,
        "total_active_defects": total_issues,
        "distribution": {
            "excellent": excellent,
            "good": good,
            "fair": fair,
            "poor": poor,
        },
        "critical_hotspots": hotspot_chunks[:8],
    }


@router.get("/{chunk_id}")
async def get_road_chunk(
    chunk_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Returns details and all contained issues for a specific 500m chunk."""
    clean_chunk_id = _validate_chunk_id(chunk_id)
    chunk = await road_chunk_service.get_chunk_details(clean_chunk_id, db)
    if not chunk:
        raise HTTPException(status_code=404, detail=f"Road chunk '{chunk_id}' not found")
    return chunk


@router.post("/{chunk_id}/dispatch")
async def dispatch_chunk_work_orders(
    chunk_id: str,
    payload: Optional[ChunkDispatchRequest] = Body(default=None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_authority),
) -> dict:
    """Dispatches municipal remediation work orders for all open defects in this 500m chunk."""
    clean_chunk_id = _validate_chunk_id(chunk_id)

    user_role = user.role
    user_dept = user.department
    user_id = user.id

    chunk = await road_chunk_service.get_chunk_details(clean_chunk_id, db)
    if not chunk:
        raise HTTPException(status_code=404, detail=f"Road chunk '{chunk_id}' not found")

    issues_data = chunk.get("issues", [])
    dispatched_count = 0
    out_of_scope_count = 0
    now = datetime.now(timezone.utc)
    work_order_id = f"WO-{clean_chunk_id}-{int(now.timestamp())}"
    dispatch_notes = payload.notes if payload else None

    for iss in issues_data:
        stmt = select(Issue).where(Issue.id == iss["id"])
        res = await db.execute(stmt)
        issue_model = res.scalar_one_or_none()
        if issue_model and issue_model.status in ["OPEN", "DETECTED", "CONFIRMED", "REOPENED"]:
            target_dept = issue_model.department or DEPARTMENT_ROUTING.get(issue_model.issue_type, "ROAD_MAINTENANCE")
            if user_role == "AUTHORITY" and user_dept and target_dept != user_dept:
                out_of_scope_count += 1
                continue

            old_status = issue_model.status
            issue_model.status = "ASSIGNED"
            issue_model.department = target_dept
            issue_model.updated_at = now

            meta = copy.deepcopy(issue_model.metadata_json) if isinstance(issue_model.metadata_json, dict) else {}
            meta["work_order_id"] = work_order_id
            meta["dispatched_at"] = now.isoformat()
            meta["chunk_id"] = clean_chunk_id
            issue_model.metadata_json = meta

            db.add(AuditLog(
                id=uuid.uuid4(),
                user_id=user_id,
                action="WORK_ORDER_DISPATCHED",
                entity_type="ISSUE",
                entity_id=issue_model.issue_id,
                old_value={"status": old_status},
                new_value={"status": "ASSIGNED", "department": target_dept, "work_order_id": work_order_id},
                metadata_json={"chunk_id": clean_chunk_id, "notes": dispatch_notes},
                created_at=now,
            ))
            db.add(IssueResolution(
                issue_id=issue_model.id,
                authority_id=user_id,
                action="WORK_ORDER_DISPATCHED",
                from_status=old_status,
                to_status="ASSIGNED",
                notes=dispatch_notes,
            ))
            dispatched_count += 1

    if dispatched_count == 0 and out_of_scope_count > 0 and user_role == "AUTHORITY" and user_dept:
        await db.rollback()
        raise HTTPException(
            status_code=403,
            detail=f"Not authorized to dispatch issues outside department '{user_dept}'",
        )

    if dispatched_count > 0:
        await db.commit()

    return {
        "status": "success",
        "work_order_id": work_order_id,
        "chunk_id": clean_chunk_id,
        "chunk_name": chunk["chunk_name"],
        "chainage": chunk["chainage"],
        "dispatched_count": dispatched_count,
        "message": f"Dispatched {dispatched_count} defects in 500m chunk {clean_chunk_id} to municipal maintenance units.",
    }


@router.get("/{chunk_id}/manifest")
async def get_chunk_manifest(
    chunk_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Generates an engineering Pavement Distress Manifest for this 500m chunk."""
    clean_chunk_id = _validate_chunk_id(chunk_id)
    chunk = await road_chunk_service.get_chunk_details(clean_chunk_id, db)
    if not chunk:
        raise HTTPException(status_code=404, detail=f"Road chunk '{chunk_id}' not found")

    issues = chunk.get("issues", [])
    potholes = sum(1 for i in issues if i.get("issue_type") == "POTHOLE")
    cracks = sum(1 for i in issues if "CRACK" in i.get("issue_type", ""))
    damaged = sum(
        1
        for i in issues
        if i.get("issue_type") in {"DAMAGED_ROAD", "SURFACE_WEAR", "PATCH_FAILURE", "EDGE_BREAK", "RUTTING"}
    )

    est_asphalt_cum = round(potholes * 0.12 + damaged * 1.5, 2)
    est_sealant_m = round(cracks * 25.0, 1)
    crew_size = 6 if potholes > 2 or damaged > 0 else 3

    return {
        "chunk_id": chunk["chunk_id"],
        "corridor_name": chunk["corridor_name"],
        "chunk_name": chunk["chunk_name"],
        "chainage": chunk["chainage"],
        "ward": chunk["ward"],
        "health_score": chunk["health_score"],
        "status": chunk["status"],
        "coordinates": {
            "start": [chunk["start_lat"], chunk["start_lon"]],
            "center": [chunk["center_lat"], chunk["center_lon"]],
            "end": [chunk["end_lat"], chunk["end_lon"]],
        },
        "defect_summary": {
            "total_defects": len(issues),
            "potholes": potholes,
            "cracks": cracks,
            "damaged_surfaces": damaged,
        },
        "remediation_estimates": {
            "asphalt_mix_cum": est_asphalt_cum,
            "crack_sealant_meters": est_sealant_m,
            "estimated_crew_size": crew_size,
            "recommended_sla_hours": 24 if any(i.get("severity") == "CRITICAL" for i in issues) else 48,
        },
        "defects": issues,
    }
