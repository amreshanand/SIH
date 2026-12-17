from __future__ import annotations

from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.database.session import get_db
from backend.app.models import Event, Issue

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/insights")
async def insights(
    days: int = Query(7, ge=1, le=30),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from backend.app.services.insights import build_insights
    return await build_insights(db, days)


@router.get("/road-health")
async def road_health(db: AsyncSession = Depends(get_db)) -> dict:
    result = await db.execute(
        select(
            Issue.department,
            func.count(Issue.id).label("issue_count"),
            # Weighted severity in SQL: avg() is invalid on a varchar column.
            func.avg(
                case(
                    (Issue.severity == "LOW", 1),
                    (Issue.severity == "MEDIUM", 2),
                    (Issue.severity == "HIGH", 3),
                    (Issue.severity == "CRITICAL", 4),
                    else_=2,
                )
            ).label("avg_severity"),
        )
        .where(Issue.status.in_(["OPEN", "ASSIGNED", "IN_PROGRESS", "REOPENED"]))
        .group_by(Issue.department)
    )
    rows = result.all()

    roads = []
    for row in rows:
        dept = row.department or "UNKNOWN"
        count = row.issue_count
        avg_severity = float(row.avg_severity or 0)
        base_health = max(0, 100 - (count * 12) - (avg_severity - 2) * 5)
        roads.append({
            "department": dept,
            "issue_count": count,
            "health_score": min(100, base_health),
        })

    roads.sort(key=lambda x: x["health_score"])

    return {"roads": roads, "note": "Prototype analytical score — not an official standard"}


@router.get("/route-performance")
async def route_performance(db: AsyncSession = Depends(get_db)) -> dict:
    event_count = (await db.execute(select(func.count(Event.id)))).scalar() or 0
    issue_count = (await db.execute(select(func.count(Issue.id)))).scalar() or 0
    resolved = (await db.execute(
        select(func.count(Issue.id)).where(Issue.status == "RESOLVED")
    )).scalar() or 0

    return {
        "total_detections": event_count,
        "total_issues": issue_count,
        "resolved_issues": resolved,
        "resolution_rate": round(resolved / issue_count * 100, 1) if issue_count > 0 else 0,
    }


@router.get("/od-matrix")
async def od_matrix(
    days: int = Query(7, ge=1, le=30),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from backend.app.services.insights import od_matrix as _od_matrix
    return await _od_matrix(db, days)


@router.get("/route-delays")
async def route_delays(db: AsyncSession = Depends(get_db)) -> dict:
    from backend.app.services.insights import route_delays as _route_delays
    delays = await _route_delays(db)
    return {"routes": delays}


@router.get("/infrastructure")
async def infrastructure(db: AsyncSession = Depends(get_db)) -> dict:
    from backend.app.services.insights import infrastructure_health
    return await infrastructure_health(db)


@router.get("/defect-trends")
async def defect_trends(db: AsyncSession = Depends(get_db)) -> dict:
    result = await db.execute(
        select(
            Event.event_type,
            func.count(Event.id).label("count"),
        )
        .group_by(Event.event_type)
        .order_by(func.count(Event.id).desc())
    )
    rows = result.all()

    return {
        "trends": [
            {"event_type": row.event_type, "count": row.count}
            for row in rows
        ]
    }


@router.get("/classification-summary")
async def classification_summary(db: AsyncSession = Depends(get_db)) -> dict:
    """Summarize auxiliary 4-class V2 image classification separately from YOLO detection trends."""
    res = await db.execute(select(Issue.classification_json, Issue.metadata_json))
    rows = res.all()

    total_classified = 0
    out_of_scope_count = 0
    experimental_v3_count = 0
    by_class: dict[str, int] = {}
    by_review_status: dict[str, int] = {}
    by_model_version: dict[str, int] = {}

    for clf_col, meta_col in rows:
        clf = clf_col or ((meta_col or {}).get("classification") if isinstance(meta_col, dict) else None)
        if not isinstance(clf, dict):
            continue
        total_classified += 1
        pred_cls = str(clf.get("predicted_class") or "UNKNOWN")
        by_class[pred_cls] = by_class.get(pred_cls, 0) + 1
        if clf.get("out_of_scope"):
            out_of_scope_count += 1
        rev = str(clf.get("human_review_status") or "PENDING_REVIEW")
        by_review_status[rev] = by_review_status.get(rev, 0) + 1
        mv = str(clf.get("model_version") or "v2.0.0")
        by_model_version[mv] = by_model_version.get(mv, 0) + 1
        if mv.startswith("v3") or clf.get("deployment_status") == "EXPERIMENTAL":
            experimental_v3_count += 1

    return {
        "model_version": "v2.0.0",
        "taxonomy": "4_class_clean_v2",
        "total_classified_issues": total_classified,
        "out_of_scope_count": out_of_scope_count,
        "experimental_v3_count": experimental_v3_count,
        "by_predicted_class": by_class,
        "by_human_review_status": by_review_status,
        "by_model_version": by_model_version,
    }
