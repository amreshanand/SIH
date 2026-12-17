"""Single source of truth for AI/edge capability status.

UrbanSense AI is a real-inference platform: there is no mock/simulated
detection mode. This module computes a truthful per-capability status based on
configuration and whether the backing YOLO weights actually exist on disk.

The only remaining "simulated" capability is GPS, and only when explicitly
configured as a fallback — that is reported honestly with simulated=True.
"""
from __future__ import annotations

from pathlib import Path

from backend.app.core.config import settings


def _model_present(path: str) -> bool:
    if not path:
        return False
    p = Path(str(settings.project_root)) / path if not Path(path).is_absolute() else Path(path)
    return p.exists()


def capability_status() -> dict:
    vehicle_weights = _model_present(settings.yolo_model_path)
    defect_weights = _model_present(settings.road_damage_model_path)
    classifier_weights = _model_present(settings.classifier_v2_model_path)
    classifier_v3_weights = _model_present(settings.classifier_v3_exp_model_path)
    classifier_v4_weights = _model_present(settings.classifier_v4_model_path)
    v4_status_path = Path(str(settings.project_root)) / "models/classification/v4/artifacts/v4_model_status.json"
    v4_deploy_status = "EXPERIMENTAL"
    v4_ver = "v4.0.0"
    if v4_status_path.exists():
        try:
            import json
            v4_data = json.loads(v4_status_path.read_text(encoding="utf-8"))
            v4_deploy_status = str(v4_data.get("deployment_status", "EXPERIMENTAL"))
            v4_ver = str(v4_data.get("model_version", "v4.0.0"))
        except Exception:
            pass

    def vehicle_status():
        if not settings.yolo_model_path:
            return {"mode": "UNAVAILABLE", "detail": "model path not configured", "live": False}
        if not vehicle_weights:
            return {"mode": "UNAVAILABLE", "detail": f"weights not found: {settings.yolo_model_path}", "live": False}
        return {"mode": "REAL", "detail": f"YOLO {settings.yolo_model_path}", "live": True}

    def defect_status():
        if not settings.road_damage_model_path:
            return {"mode": "UNAVAILABLE", "detail": "model path not configured", "live": False}
        if not defect_weights:
            return {"mode": "UNAVAILABLE", "detail": f"weights not found: {settings.road_damage_model_path}", "live": False}
        return {"mode": "REAL", "detail": f"YOLO {settings.road_damage_model_path}", "live": True}

    def ocr_status():
        if not settings.ocr_enabled:
            return {"mode": "OFF", "detail": "ocr disabled", "live": False}
        if str(settings.ocr_provider).lower() in ("mock", "off"):
            return {"mode": "OFF", "detail": "no real ocr provider configured", "live": False}
        return {"mode": str(settings.ocr_provider).upper(), "detail": f"{settings.ocr_provider} provider", "live": True}

    def gps_status():
        if str(settings.gps_mode).lower() == "simulated":
            return {
                "mode": "SIMULATED", "detail": "simulated route fallback",
                "live": False, "simulated": True,
            }
        # phone / nmea are real.
        return {
            "mode": str(settings.gps_mode).upper(),
            "detail": "real GPS source",
            "live": True,
            "simulated": False,
        }

    return {
        "vehicle_detection": vehicle_status(),
        "road_defect_detection": defect_status(),
        "image_classification": {
            "mode": "REAL" if classifier_weights else "UNAVAILABLE",
            "detail": (
                f"4-class V2 classifier ({settings.classifier_v2_model_path})"
                if classifier_weights
                else f"weights not found: {settings.classifier_v2_model_path}"
            ),
            "live": classifier_weights,
            "model_version": "v2.0.0",
            "taxonomy": "4_class_clean_v2",
            "deployment_status": "PRODUCTION_BASELINE",
        },
        "image_classification_v3_experimental": {
            "mode": "EXPERIMENTAL" if classifier_v3_weights else "UNAVAILABLE",
            "detail": (
                f"Experimental V3 domain-generalized classifier ({settings.classifier_v3_exp_model_path})"
                if classifier_v3_weights
                else f"weights not found: {settings.classifier_v3_exp_model_path}"
            ),
            "live": classifier_v3_weights,
            "model_version": "v3.0.0-experimental",
            "taxonomy": "4_class_domain_generalized_v3",
            "deployment_status": "EXPERIMENTAL",
        },
        "image_classification_v4": {
            "mode": ("REAL" if v4_deploy_status == "PRODUCTION" else "EXPERIMENTAL") if classifier_v4_weights else "UNAVAILABLE",
            "detail": (
                f"5-class ROI V4 classifier ({settings.classifier_v4_model_path})"
                if classifier_v4_weights
                else f"weights not found: {settings.classifier_v4_model_path}"
            ),
            "live": classifier_v4_weights,
            "model_version": v4_ver,
            "taxonomy": "5_class_domain_generalized_v4",
            "deployment_status": v4_deploy_status if classifier_v4_weights else "PENDING_REVIEW",
        },
        "tracking": {
            "mode": "REAL",
            "detail": "bytetrack (persistent IDs)",
            "live": vehicle_weights,
        },
        "ocr": ocr_status(),
        "pedestrian_detection": {
            "mode": "REAL",
            "detail": "person class + proximity risk",
            "live": vehicle_weights,
        },
        "incident_detection": {
            "mode": "REAL",
            "detail": "rule-based on tracked motion",
            "live": vehicle_weights,
        },
        "gps": gps_status(),
    }


def pipeline_mode() -> str:
    """Overall pipeline label.

    Because detection is always real inference when configured, the pipeline is
    LIVE unless the YOLO weights are missing.
    """
    if _model_present(settings.yolo_model_path) or _model_present(settings.road_damage_model_path):
        return "LIVE"
    return "UNAVAILABLE"
