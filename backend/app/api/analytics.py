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
    """Summarize auxiliary image classification separately from YOLO detection trends."""
    res = await db.execute(select(Issue.classification_json, Issue.metadata_json, Issue.created_at))
    rows = res.all()

    total_classified = 0
    out_of_scope_count = 0
    experimental_v3_count = 0
    experimental_v4_count = 0
    by_class: dict[str, int] = {}
    by_review_status: dict[str, int] = {}
    by_model_version: dict[str, int] = {}
    by_deployment_status: dict[str, int] = {}
    by_inference_mode: dict[str, int] = {}
    by_video_source: dict[str, int] = {}
    clean_road_vs_defect = {"CLEAN_ROAD": 0, "DEFECT": 0, "OUT_OF_SCOPE_OR_UNKNOWN": 0}
    confidence_buckets = {"0.00-0.50": 0, "0.50-0.75": 0, "0.75-0.90": 0, "0.90-1.00": 0}
    human_review_outcomes = {"CONFIRMED": 0, "OVERRIDDEN": 0, "REJECTED": 0, "PENDING_REVIEW": 0, "AUTO_CONFIRMED": 0}
    false_positive_summary = {"reviewed_total": 0, "overridden_or_rejected": 0, "estimated_false_positive_rate": None}
    trends_map: dict[str, dict[str, int]] = {}

    for clf_col, meta_col, created_at in rows:
        clf = clf_col or ((meta_col or {}).get("classification") if isinstance(meta_col, dict) else None)
        if not isinstance(clf, dict):
            continue
        total_classified += 1
        pred_cls = str(clf.get("predicted_class") or "UNKNOWN")
        by_class[pred_cls] = by_class.get(pred_cls, 0) + 1
        if clf.get("out_of_scope") or pred_cls in ("OUT_OF_SCOPE", "UNKNOWN"):
            out_of_scope_count += 1
            clean_road_vs_defect["OUT_OF_SCOPE_OR_UNKNOWN"] += 1
        elif pred_cls == "CLEAN_ROAD":
            clean_road_vs_defect["CLEAN_ROAD"] += 1
        else:
            clean_road_vs_defect["DEFECT"] += 1

        rev = str(clf.get("human_review_status") or "PENDING_REVIEW")
        by_review_status[rev] = by_review_status.get(rev, 0) + 1
        human_review_outcomes[rev] = human_review_outcomes.get(rev, 0) + 1
        if rev in ("CONFIRMED", "OVERRIDDEN", "REJECTED"):
            false_positive_summary["reviewed_total"] += 1
            if rev in ("OVERRIDDEN", "REJECTED"):
                false_positive_summary["overridden_or_rejected"] += 1

        mv = str(clf.get("model_version") or "v2.0.0")
        by_model_version[mv] = by_model_version.get(mv, 0) + 1
        dep = str(clf.get("deployment_status") or "PRODUCTION_BASELINE")
        by_deployment_status[dep] = by_deployment_status.get(dep, 0) + 1
        if mv.startswith("v3"):
            experimental_v3_count += 1
        elif mv.startswith("v4") and dep != "PRODUCTION":
            experimental_v4_count += 1

        inf_mode = str(clf.get("inference_mode") or "FULL_FRAME")
        by_inference_mode[inf_mode] = by_inference_mode.get(inf_mode, 0) + 1

        vid_src = clf.get("source_video_id") or ((meta_col or {}).get("source_video_id") if isinstance(meta_col, dict) else None)
        if vid_src:
            vs = str(vid_src)
            by_video_source[vs] = by_video_source.get(vs, 0) + 1

        conf = clf.get("confidence")
        if isinstance(conf, (int, float)):
            cval = float(conf)
            if cval < 0.50:
                confidence_buckets["0.00-0.50"] += 1
            elif cval < 0.75:
                confidence_buckets["0.50-0.75"] += 1
            elif cval < 0.90:
                confidence_buckets["0.75-0.90"] += 1
            else:
                confidence_buckets["0.90-1.00"] += 1

        if created_at is not None:
            day_key = created_at.date().isoformat()
            if day_key not in trends_map:
                trends_map[day_key] = {"total": 0, "defects": 0, "clean_road": 0, "out_of_scope": 0}
            trends_map[day_key]["total"] += 1
            if clf.get("out_of_scope") or pred_cls in ("OUT_OF_SCOPE", "UNKNOWN"):
                trends_map[day_key]["out_of_scope"] += 1
            elif pred_cls == "CLEAN_ROAD":
                trends_map[day_key]["clean_road"] += 1
            else:
                trends_map[day_key]["defects"] += 1

    if false_positive_summary["reviewed_total"] > 0:
        false_positive_summary["estimated_false_positive_rate"] = round(
            false_positive_summary["overridden_or_rejected"] / false_positive_summary["reviewed_total"], 4
        )

    time_trends = [{"date": k, **v} for k, v in sorted(trends_map.items())]

    return {
        "model_version": "v2.0.0",
        "taxonomy": "4_class_clean_v2",
        "total_classified_issues": total_classified,
        "out_of_scope_count": out_of_scope_count,
        "experimental_v3_count": experimental_v3_count,
        "experimental_v4_count": experimental_v4_count,
        "by_predicted_class": by_class,
        "by_human_review_status": by_review_status,
        "by_model_version": by_model_version,
        "by_deployment_status": by_deployment_status,
        "by_inference_mode": by_inference_mode,
        "by_video_source": by_video_source,
        "clean_road_vs_defect": clean_road_vs_defect,
        "confidence_buckets": confidence_buckets,
        "human_review_outcomes": human_review_outcomes,
        "false_positive_summary": false_positive_summary,
        "time_trends": time_trends,
    }
