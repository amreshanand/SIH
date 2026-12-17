"""System health + truthful capability status endpoints."""
from pathlib import Path
import time

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.database.session import get_db
from backend.app.core.config import settings

router = APIRouter(tags=["System"])


@router.get("/api/system/spatial")
async def system_spatial(db: AsyncSession = Depends(get_db)) -> dict:
    from backend.app.services.spatial import postgis_available
    pg = await postgis_available(db)
    tables = ["events", "issues", "incidents", "gps_points", "traffic_records", "verification_records"]
    geog_columns = []
    gist_indexes = []
    if pg:
        for t in tables:
            try:
                r = await db.execute(text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name=:t AND column_name='geog'"
                ), {"t": t})
                if r.scalar():
                    geog_columns.append(t)
            except Exception:
                pass
            try:
                r = await db.execute(text(
                    "SELECT indexname FROM pg_indexes WHERE tablename=:t AND indexname=:ix"
                ), {"t": t, "ix": f"ix_{t}_geog_gist"})
                if r.scalar():
                    gist_indexes.append(t)
            except Exception:
                pass

    return {
        "engine": "postgis" if pg else "haversine_fallback",
        "postgis_installed": pg,
        "geometry_tables": geog_columns,
        "gist_indexes": gist_indexes,
        "cluster_distance_meters": settings.cluster_distance_meters,
        "note": "haversine_fallback is used when PostGIS is not installed; results are identical within the cluster radius.",
    }


REPO_ROOT = Path(__file__).resolve().parents[3]


def _resolve_model_path(raw_path: str) -> Path:
    p = Path(raw_path)
    if p.exists():
        return p
    return REPO_ROOT / p


def _load_v4_status_metadata() -> dict:
    import json
    status_file = _resolve_model_path("models/classification/v4/artifacts/v4_model_status.json")
    default = {
        "model_version": "v4.0.0",
        "architecture": "mobilenet_v3_small",
        "deployment_status": "EXPERIMENTAL",
        "last_evaluated_at": None,
        "inference_latency_cpu_ms": None,
        "inference_latency_mps_ms": None,
        "evaluation_summary": None,
    }
    if status_file.exists():
        try:
            data = json.loads(status_file.read_text(encoding="utf-8"))
            default.update(data)
        except Exception:
            pass
    return default


@router.get("/api/system/models")
async def system_models() -> dict:
    yolo_path = _resolve_model_path(settings.yolo_model_path)
    road_damage_path = _resolve_model_path(settings.road_damage_model_path)
    classifier_path = _resolve_model_path(settings.classifier_v2_model_path)
    classifier_v3_path = _resolve_model_path(settings.classifier_v3_exp_model_path)
    classifier_v4_path = _resolve_model_path(settings.classifier_v4_model_path)
    v4_meta = _load_v4_status_metadata()
    yolo_exists = yolo_path.exists()
    road_damage_exists = road_damage_path.exists()
    classifier_exists = classifier_path.exists()
    classifier_v3_exists = classifier_v3_path.exists()
    classifier_v4_exists = classifier_v4_path.exists()
    return {
        "vehicle_model": {
            "name": "YOLOv8 Nano (COCO)",
            "path": settings.yolo_model_path,
            "status": "ready" if yolo_exists else "missing",
            "available": yolo_exists,
            "size_bytes": yolo_path.stat().st_size if yolo_exists else 0,
        },
        "road_damage_model": {
            "name": "Urban Road Damage (RDD2022)",
            "path": settings.road_damage_model_path,
            "status": "ready" if road_damage_exists else "missing",
            "available": road_damage_exists,
            "size_bytes": road_damage_path.stat().st_size if road_damage_exists else 0,
            "note": "Road damage AI inference is available." if road_damage_exists else "Model weights not found. Real AI road-damage inference is UNAVAILABLE.",
        },
        "issue_classifier_v2": {
            "name": "Road-Issue 4-Class Image Classifier (V2)",
            "model_version": "v2.0.0",
            "taxonomy": "4_class_clean_v2",
            "deployment_status": "PRODUCTION_BASELINE",
            "classes": [
                "Broken Road Sign Issues",
                "Damaged Road Issues",
                "Illegal Parking Issues",
                "Pothole Issues",
            ],
            "path": settings.classifier_v2_model_path,
            "status": "ready" if classifier_exists else "missing",
            "available": classifier_exists,
            "size_bytes": classifier_path.stat().st_size if classifier_exists else 0,
            "note": "Auxiliary 4-class image-level classifier active (separate from 9-class YOLO detector)." if classifier_exists else "Classifier V2 artifact not found.",
        },
        "issue_classifier_v3_experimental": {
            "name": "Road-Issue 4-Class Domain-Generalized Classifier (V3 Experimental)",
            "model_version": "v3.0.0-experimental",
            "taxonomy": "4_class_domain_generalized_v3",
            "deployment_status": "EXPERIMENTAL",
            "classes": [
                "Broken Road Sign Issues",
                "Damaged Road Issues",
                "Illegal Parking Issues",
                "Pothole Issues",
            ],
            "path": settings.classifier_v3_exp_model_path,
            "status": "experimental" if classifier_v3_exists else "missing",
            "available": classifier_v3_exists,
            "size_bytes": classifier_v3_path.stat().st_size if classifier_v3_exists else 0,
            "note": (
                "Experimental V3 domain-generalized classifier ready for shadow/eval only (NOT production approved; V2 remains default)."
                if classifier_v3_exists
                else "Experimental V3 artifact not yet exported."
            ),
        },
        "issue_classifier_v4": {
            "name": "Road-Issue 5-Class ROI Classifier (V4)",
            "model_version": v4_meta["model_version"],
            "architecture": v4_meta["architecture"],
            "taxonomy": "5_class_domain_generalized_v4",
            "deployment_status": v4_meta["deployment_status"] if classifier_v4_exists else "PENDING_REVIEW",
            "classes": [
                "POTHOLE",
                "DAMAGED_ROAD",
                "BROKEN_ROAD_SIGN",
                "ILLEGAL_PARKING",
                "CLEAN_ROAD",
            ],
            "path": settings.classifier_v4_model_path,
            "status": (
                "ready"
                if classifier_v4_exists and v4_meta["deployment_status"] == "PRODUCTION"
                else ("experimental" if classifier_v4_exists else "missing")
            ),
            "available": classifier_v4_exists,
            "size_bytes": classifier_v4_path.stat().st_size if classifier_v4_exists else 0,
            "last_evaluated_at": v4_meta.get("last_evaluated_at"),
            "inference_latency_cpu_ms": v4_meta.get("inference_latency_cpu_ms"),
            "inference_latency_mps_ms": v4_meta.get("inference_latency_mps_ms"),
            "evaluation_summary": v4_meta.get("evaluation_summary"),
            "note": (
                f"V4 5-class ROI classifier ({v4_meta['deployment_status']}) trained on fresh multi-source data with CLEAN_ROAD negatives."
                if classifier_v4_exists
                else "V4 artifact not yet exported."
            ),
        },
    }


@router.get("/api/system/health")
async def system_health(db: AsyncSession = Depends(get_db)) -> dict:
    import os
    db_ok = False
    db_latency_ms = 0
    try:
        t0 = time.time()
        await db.execute(text("SELECT 1"))
        db_latency_ms = round((time.time() - t0) * 1000, 1)
        db_ok = True
    except Exception:
        pass

    postgis_ok = False
    try:
        r = await db.execute(text("SELECT PostGIS_Version()"))
        postgis_ok = r.scalar() is not None
    except Exception:
        postgis_ok = False

    overall = "ok" if db_ok else "degraded"

    from backend.app.services.capabilities import capability_status, pipeline_mode
    from backend.app.services.operational_state import compute_operational_state

    vehicle_model_available = _resolve_model_path(settings.yolo_model_path).exists()
    road_damage_model_available = _resolve_model_path(settings.road_damage_model_path).exists()
    classifier_v2_available = _resolve_model_path(settings.classifier_v2_model_path).exists()
    classifier_v3_available = _resolve_model_path(settings.classifier_v3_exp_model_path).exists()
    classifier_v4_available = _resolve_model_path(settings.classifier_v4_model_path).exists()
    any_model = vehicle_model_available or road_damage_model_available
    gps_simulated = str(settings.gps_mode).lower() == "simulated"

    operational_state = compute_operational_state(
        db_ok=db_ok,
        demo_mode=settings.demo_mode,
        vehicle_model_available=vehicle_model_available,
        road_damage_model_available=road_damage_model_available,
        gps_simulated=gps_simulated,
        postgis_ok=postgis_ok,
    )

    return {
        "status": overall,
        "timestamp": time.time(),
        "database": {
            "status": "online" if db_ok else "offline",
            "latency_ms": db_latency_ms,
        },
        "postgis": {"status": "installed" if postgis_ok else "not_installed"},
        "models": {
            "vehicle_model": vehicle_model_available,
            "road_damage_model": road_damage_model_available,
            "issue_classifier_v2": classifier_v2_available,
            "issue_classifier_v3_experimental": classifier_v3_available,
            "issue_classifier_v4": classifier_v4_available,
        },
        "operational_state": operational_state,
        "ai_state": "LIVE" if any_model else "UNAVAILABLE",
        "ai_mode": operational_state,  # backward compatibility
        "vehicle_model_available": vehicle_model_available,
        "road_damage_model_available": road_damage_model_available,
        "postgis_available": postgis_ok,
        "gps_mode": settings.gps_mode,
        "demo_mode": settings.demo_mode,
        "debug": settings.debug,
        "bus_id": settings.bus_id,
        "camera": settings.camera_position,
        "spatial_engine": "postgis" if postgis_ok else "haversine_fallback",
        "pipeline": pipeline_mode(),
        "capabilities": capability_status(),
        "production": settings.production,
    }

