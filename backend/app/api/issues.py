from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.deps import require_authority
from backend.app.database.session import get_db
from backend.app.models import Issue, IssueAssignment, IssueResolution, User
from backend.app.schemas.classification import (
    ClassificationEvidence,
    ClassificationReviewRequest,
    resolve_compatible_yolo_classes,
)
from backend.app.schemas.issue import (
    IssueAssignmentCreate,
    IssueAssignmentResponse,
    IssueListResponse,
    IssueResponse,
    IssueUpdate,
)
from backend.app.services.audit_service import log_action
from backend.app.services.issue_service import (
    get_valid_transitions,
    validate_transition,
)
from backend.app.websocket.manager import ws_manager

router = APIRouter(prefix="/issues", tags=["Issues"])
_CHUNK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


async def _resolve_issue(db: AsyncSession, ref: str):
    """Resolve an issue by its human-readable issue_id OR its UUID id.

    Frontend detail pages may link with either, so accept both to avoid 404s.
    """
    import uuid as _uuid
    q = select(Issue).where(Issue.issue_id == ref)
    try:
        ref_uuid = _uuid.UUID(str(ref))
        q = select(Issue).where((Issue.issue_id == ref) | (Issue.id == ref_uuid))
    except ValueError:
        pass
    result = await db.execute(q.limit(2))
    return result.scalars().first()


@router.get("", response_model=IssueListResponse)
async def list_issues(
    status: Optional[str] = None,
    issue_type: Optional[str] = None,
    severity: Optional[str] = None,
    department: Optional[str] = None,
    consensus_level: Optional[str] = None,
    chunk_id: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(150, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
) -> dict:
    q = select(Issue)
    count_q = select(func.count(Issue.id))

    if status:
        norm_status = status.strip().upper()
        q = q.where(Issue.status == norm_status)
        count_q = count_q.where(Issue.status == norm_status)
    if issue_type:
        from backend.app.schemas.event import normalize_event_type
        norm_type = normalize_event_type(issue_type)
        if norm_type != issue_type:
            q = q.where((Issue.issue_type == issue_type) | (Issue.issue_type == norm_type))
            count_q = count_q.where((Issue.issue_type == issue_type) | (Issue.issue_type == norm_type))
        else:
            q = q.where(Issue.issue_type == issue_type)
            count_q = count_q.where(Issue.issue_type == issue_type)
    if severity:
        norm_sev = severity.strip().upper()
        q = q.where(Issue.severity == norm_sev)
        count_q = count_q.where(Issue.severity == norm_sev)
    if department:
        q = q.where(Issue.department == department)
        count_q = count_q.where(Issue.department == department)
    if consensus_level:
        norm_consensus = consensus_level.strip().upper()
        q = q.where(Issue.consensus_level == norm_consensus)
        count_q = count_q.where(Issue.consensus_level == norm_consensus)

    from backend.app.services.road_chunking_service import road_chunk_service

    if chunk_id is not None:
        clean_chunk = chunk_id.strip().upper()
        if not _CHUNK_ID_RE.match(clean_chunk):
            raise HTTPException(status_code=400, detail="Invalid chunk ID format")

        # Handle any legacy/test ORM rows created without `metadata_json["chunk_id"]`
        # cleanly BEFORE running SQL count and pagination.
        untagged_rows = (
            await db.execute(
                select(Issue.id, Issue.latitude, Issue.longitude).where(
                    or_(
                        Issue.metadata_json.is_(None),
                        ~Issue.metadata_json.has_key("chunk_id"),
                    )
                )
            )
        ).all()
        extra_matching_ids = []
        for row in untagged_rows:
            assigned = road_chunk_service.assign_chunk(row[1], row[2])
            if assigned.get("in_corridor") and assigned["chunk_id"].upper() == clean_chunk:
                extra_matching_ids.append(row[0])

        chunk_sql_filter = func.upper(Issue.metadata_json["chunk_id"].astext) == clean_chunk
        if extra_matching_ids:
            chunk_sql_filter = or_(chunk_sql_filter, Issue.id.in_(extra_matching_ids))
        q = q.where(chunk_sql_filter)
        count_q = count_q.where(chunk_sql_filter)

    total_result = await db.execute(count_q)
    total = total_result.scalar() or 0

    q = q.order_by(Issue.created_at.desc(), Issue.id.asc()).offset(skip).limit(limit)
    result = await db.execute(q)
    issues = list(result.scalars().all())

    from backend.app.models import Event, IssueEvent

    evidence_by_issue: dict = {}
    if issues:
        issue_uuids = [issue.id for issue in issues]
        ev_stmt = (
            select(IssueEvent.issue_id, Event.evidence_url)
            .join(Event, IssueEvent.event_id == Event.id)
            .where(IssueEvent.issue_id.in_(issue_uuids))
            .where(Event.evidence_url.is_not(None))
            .order_by(IssueEvent.created_at)
        )
        for iss_uuid, url in (await db.execute(ev_stmt)).all():
            bucket = evidence_by_issue.setdefault(iss_uuid, [])
            if url and url not in bucket and len(bucket) < 3:
                bucket.append(url)

    for issue in issues:
        meta = issue.metadata_json or {}
        c_id = meta.get("chunk_id")
        c_name = meta.get("chunk_name")
        c_chain = meta.get("chunk_chainage")
        if not c_id and not (meta.get("in_corridor") is False):
            assigned = road_chunk_service.assign_chunk(issue.latitude, issue.longitude)
            if assigned.get("in_corridor"):
                c_id = assigned["chunk_id"]
                c_name = assigned["chunk_name"]
                c_chain = assigned["chainage"]
        issue.chunk_id = c_id
        issue.chunk_name = c_name
        issue.chunk_chainage = c_chain

        # Hydrate up to 3 distinct evidence URLs from linked events + issue metadata.
        urls = list(evidence_by_issue.get(issue.id, []))
        for u in meta.get("evidence_urls", []) or []:
            if u and u not in urls and len(urls) < 3:
                urls.append(u)
        issue.evidence_urls = urls

    return {"issues": issues, "total": total}


@router.get("/{issue_id}", response_model=IssueResponse)
async def get_issue(issue_id: str, db: AsyncSession = Depends(get_db)) -> Issue:
    issue = await _resolve_issue(db, issue_id)
    if not issue:
        raise HTTPException(status_code=404, detail=f"Issue {issue_id} not found")

    from backend.app.models import Event, IssueEvent
    # Fetch up to 3 distinct evidence frames linked to this issue via events
    stmt = (
        select(Event.evidence_url)
        .join(IssueEvent, IssueEvent.event_id == Event.id)
        .where(IssueEvent.issue_id == issue.id)
        .where(Event.evidence_url.is_not(None))
        .order_by(IssueEvent.created_at)
        .limit(3)
    )
    res = await db.execute(stmt)
    # Deduplicate while preserving order
    seen: set[str] = set()
    evidence_urls: list[str] = []
    for (url,) in res.all():
        if url not in seen:
            seen.add(url)
            evidence_urls.append(url)

    # Supplement (or replace) with evidence stored in issue's metadata_json
    # This ensures we always show up to 3 real images
    if issue.metadata_json:
        stored = issue.metadata_json.get("evidence_urls", [])
        for u in stored:
            if u and u not in seen and len(evidence_urls) < 3:
                seen.add(u)
                evidence_urls.append(u)

    issue.evidence_urls = evidence_urls

    from backend.app.services.road_chunking_service import road_chunk_service
    meta = issue.metadata_json or {}
    c_id = meta.get("chunk_id")
    c_name = meta.get("chunk_name")
    c_chain = meta.get("chunk_chainage")
    if not c_id and not (meta.get("in_corridor") is False):
        assigned = road_chunk_service.assign_chunk(issue.latitude, issue.longitude)
        if assigned.get("in_corridor"):
            c_id = assigned["chunk_id"]
            c_name = assigned["chunk_name"]
            c_chain = assigned["chainage"]
    issue.chunk_id = c_id
    issue.chunk_name = c_name
    issue.chunk_chainage = c_chain

    return issue




@router.get("/{issue_id}/timeline")
async def get_issue_timeline(issue_id: str, db: AsyncSession = Depends(get_db)) -> dict:
    from backend.app.models import IssueAssignment, VerificationRecord

    issue = await _resolve_issue(db, issue_id)
    if not issue:
        raise HTTPException(status_code=404, detail=f"Issue {issue_id} not found")

    assignments_r = await db.execute(
        select(IssueAssignment).where(IssueAssignment.issue_id == issue.id).order_by(IssueAssignment.created_at)
    )
    assignments = list(assignments_r.scalars().all())

    verifications_r = await db.execute(
        select(VerificationRecord).where(VerificationRecord.issue_id == issue.id).order_by(VerificationRecord.timestamp)
    )
    verifications = list(verifications_r.scalars().all())

    timeline = []
    timeline.append({
        "type": "CREATED",
        "timestamp": issue.created_at.isoformat() if issue.created_at else None,
        "data": {"issue_type": issue.issue_type, "severity": issue.severity},
    })

    for a in assignments:
        timeline.append({
            "type": "ASSIGNED",
            "timestamp": a.created_at.isoformat() if a.created_at else None,
            "data": {"authority_id": str(a.authority_id), "status": a.status, "notes": a.notes},
        })

    for v in verifications:
        timeline.append({
            "type": "VERIFICATION",
            "timestamp": v.timestamp.isoformat() if v.timestamp else None,
            "data": {"result": v.detection_result, "bus_id": str(v.bus_id), "confidence": v.confidence},
        })

    timeline.sort(key=lambda x: x["timestamp"] or "")

    return {
        "issue_id": issue.issue_id,
        "status": issue.status,
        "timeline": timeline,
    }


@router.get("/{issue_id}/resolution-history")
async def get_issue_resolution_history(
    issue_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Append-only resolution lifecycle for an issue.

    Serves the full audit trail (creation → assignment → status changes →
    resolution) used by the Authority Performance dashboard and the audit
    requirement.
    """
    issue = await _resolve_issue(db, issue_id)
    if not issue:
        raise HTTPException(status_code=404, detail=f"Issue {issue_id} not found")

    result = await db.execute(
        select(IssueResolution)
        .where(IssueResolution.issue_id == issue.id)
        .order_by(IssueResolution.created_at)
    )
    history = list(result.scalars().all())

    return {
        "issue_id": issue.issue_id,
        "status": issue.status,
        "history": [
            {
                "action": h.action,
                "from_status": h.from_status,
                "to_status": h.to_status,
                "notes": h.notes,
                "authority_id": str(h.authority_id) if h.authority_id else None,
                "timestamp": h.created_at.isoformat() if h.created_at else None,
            }
            for h in history
        ],
    }


def _assert_issue_department_scope(user: User, issue: Issue) -> None:
    """Enforce department ownership scope for AUTHORITY users when both are scoped."""
    if (
        user.role == "AUTHORITY"
        and user.department
        and issue.department
        and issue.department != user.department
    ):
        raise HTTPException(
            status_code=403,
            detail=f"Not authorized to modify issue in department '{issue.department}'",
        )


@router.patch("/{issue_id}", response_model=IssueResponse)
async def update_issue(
    issue_id: str,
    payload: IssueUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_authority),
) -> Issue:
    issue = await _resolve_issue(db, issue_id)
    if not issue:
        raise HTTPException(status_code=404, detail=f"Issue {issue_id} not found")

    _assert_issue_department_scope(user, issue)

    update_data = payload.model_dump(exclude_unset=True)

    if (
        user.role == "AUTHORITY"
        and user.department
        and "department" in update_data
        and update_data["department"]
        and update_data["department"] != user.department
    ):
        raise HTTPException(
            status_code=403,
            detail="Authority users cannot reassign an issue to another department",
        )

    if "status" in update_data and update_data["status"] != issue.status:
        if not validate_transition(issue.status, update_data["status"]):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid transition: {issue.status} → {update_data['status']}. "
                       f"Valid: {get_valid_transitions(issue.status)}",
            )

    old_status = issue.status
    for key, value in update_data.items():
        setattr(issue, key, value)
    issue.updated_at = datetime.now(timezone.utc)

    await log_action(
        user_id=user.id,
        action="STATUS_CHANGED",
        entity_type="ISSUE",
        entity_id=issue.issue_id,
        old_value={"status": old_status},
        new_value={"status": issue.status},
        db=db,
    )
    db.add(IssueResolution(
        issue_id=issue.id,
        action="STATUS_CHANGED",
        from_status=old_status,
        to_status=issue.status,
        authority_id=user.id,
    ))
    await db.commit()
    await db.refresh(issue)

    await ws_manager.broadcast("events", {
        "type": "issue_updated",
        "issue_id": issue.issue_id,
        "status": issue.status,
        "severity": issue.severity,
        "department": issue.department,
    })
    return issue


@router.post("/{issue_id}/assign", response_model=IssueAssignmentResponse, status_code=201)
async def assign_issue(
    issue_id: str,
    payload: IssueAssignmentCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_authority),
) -> "IssueAssignment":
    from backend.app.models import IssueAssignment

    issue = await _resolve_issue(db, issue_id)
    if not issue:
        raise HTTPException(status_code=404, detail=f"Issue {issue_id} not found")

    _assert_issue_department_scope(user, issue)

    if not validate_transition(issue.status, "ASSIGNED"):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot assign issue in status {issue.status}",
        )

    assignee_res = await db.execute(select(User).where(User.id == payload.authority_id))
    assignee = assignee_res.scalar_one_or_none()
    if not assignee:
        raise HTTPException(status_code=404, detail="Target authority user not found")
    if assignee.role not in ("ADMIN", "AUTHORITY"):
        raise HTTPException(status_code=400, detail="Target user does not hold an authority role")
    if (
        user.role == "AUTHORITY"
        and user.department
        and assignee.department
        and assignee.department != user.department
    ):
        raise HTTPException(
            status_code=403,
            detail="Not authorized to assign issues to an authority in another department",
        )

    assignment = IssueAssignment(
        issue_id=issue.id,
        authority_id=payload.authority_id,
        notes=payload.notes,
        status="ASSIGNED",
    )
    db.add(assignment)

    old_status = issue.status
    issue.status = "ASSIGNED"
    issue.updated_at = datetime.now(timezone.utc)

    await log_action(
        user_id=user.id,
        action="ASSIGNED",
        entity_type="ISSUE",
        entity_id=issue.issue_id,
        old_value={"status": old_status},
        new_value={"status": "ASSIGNED", "authority_id": str(payload.authority_id)},
        metadata={"notes": payload.notes},
        db=db,
    )
    db.add(IssueResolution(
        issue_id=issue.id,
        action="ASSIGNED",
        from_status=old_status,
        to_status="ASSIGNED",
        authority_id=payload.authority_id,
        notes=payload.notes,
    ))
    await db.commit()
    await db.refresh(assignment)

    await ws_manager.broadcast("events", {
        "type": "issue_assigned",
        "issue_id": issue.issue_id,
        "authority_id": str(payload.authority_id),
    })
    return assignment


@router.post("/{issue_id}/classification-review", response_model=IssueResponse)
async def review_issue_classification(
    issue_id: str,
    payload: ClassificationReviewRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_authority),
) -> Issue:
    """Record operator human review of an issue's auxiliary 4-class V2 image classification."""
    issue = await _resolve_issue(db, issue_id)
    if not issue:
        raise HTTPException(status_code=404, detail=f"Issue {issue_id} not found")

    _assert_issue_department_scope(user, issue)

    if not issue.classification_json:
        raise HTTPException(
            status_code=400,
            detail="Issue has no auxiliary image classification evidence to review.",
        )

    old_clf = dict(issue.classification_json)
    new_clf = dict(old_clf)
    now_iso = datetime.now(timezone.utc).isoformat()
    if not new_clf.get("original_model_version") and new_clf.get("model_version"):
        new_clf["original_model_version"] = new_clf["model_version"]

    new_clf["human_review_status"] = payload.human_review_status
    new_clf["reviewer_decision"] = payload.reviewer_decision or payload.human_review_status
    if payload.reviewed_label is not None:
        new_clf["reviewed_label"] = payload.reviewed_label
        compat_classes, compat_note = resolve_compatible_yolo_classes(payload.reviewed_label)
        new_clf["compatible_yolo_classes"] = compat_classes
        new_clf["compatibility_note"] = compat_note
        if payload.reviewed_label in ("OUT_OF_SCOPE", "UNKNOWN"):
            new_clf["out_of_scope"] = True
            new_clf["out_of_scope_reason"] = payload.notes or "Marked unknown / out of scope during human review"
        elif payload.human_review_status in ("CONFIRMED", "OVERRIDDEN"):
            new_clf["out_of_scope"] = False
    elif payload.human_review_status == "REJECTED":
        new_clf["out_of_scope"] = True
        new_clf["out_of_scope_reason"] = payload.notes or "Rejected during human review"

    new_clf["reviewed_by"] = user.username
    new_clf["reviewed_at"] = now_iso
    if payload.notes is not None:
        new_clf["review_notes"] = payload.notes

    history = list(new_clf.get("review_history") or [])
    history.append({
        "human_review_status": payload.human_review_status,
        "reviewer_decision": new_clf["reviewer_decision"],
        "reviewed_label": new_clf.get("reviewed_label"),
        "reviewed_by": user.username,
        "reviewed_at": now_iso,
        "notes": payload.notes,
        "model_version": new_clf.get("model_version"),
    })
    new_clf["review_history"] = history

    # Validate updated payload against ClassificationEvidence schema
    ClassificationEvidence.model_validate(new_clf)
    issue.classification_json = new_clf
    issue.classifier_model_version = new_clf.get("model_version") or issue.classifier_model_version
    issue.updated_at = datetime.now(timezone.utc)

    await log_action(
        user_id=user.id,
        action="CLASSIFICATION_REVIEWED",
        entity_type="ISSUE",
        entity_id=issue.issue_id,
        old_value={
            "human_review_status": old_clf.get("human_review_status"),
            "reviewed_label": old_clf.get("reviewed_label"),
        },
        new_value={
            "human_review_status": new_clf.get("human_review_status"),
            "reviewed_label": new_clf.get("reviewed_label"),
            "reviewed_by": user.username,
        },
        metadata={"notes": payload.notes} if payload.notes else None,
        db=db,
    )
    db.add(IssueResolution(
        issue_id=issue.id,
        action="CLASSIFICATION_REVIEWED",
        from_status=old_clf.get("human_review_status"),
        to_status=new_clf.get("human_review_status"),
        authority_id=user.id,
        notes=payload.notes,
    ))
    await db.commit()
    await db.refresh(issue)

    await ws_manager.broadcast("events", {
        "type": "issue_updated",
        "issue_id": issue.issue_id,
        "status": issue.status,
        "classification": new_clf,
    })
    return issue
