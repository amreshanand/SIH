"""Comprehensive backend QA tests for UrbanSense AI Classifier V4 integration."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from backend.app.schemas.classification import (
    CLASSIFIER_V2_CLASSES,
    CLASSIFIER_V4_CLASSES,
    resolve_compatible_yolo_classes,
)
from tests.conftest import auth_header, create_bus_in_db


def test_v4_compatibility_layer_and_clean_road_separation():
    assert len(CLASSIFIER_V4_CLASSES) == 5
    assert len(CLASSIFIER_V2_CLASSES) == 4

    assert resolve_compatible_yolo_classes("POTHOLE")[0] == ["pothole"]
    assert "longitudinal_crack" in resolve_compatible_yolo_classes("DAMAGED_ROAD")[0]
    assert resolve_compatible_yolo_classes("BROKEN_ROAD_SIGN")[0] == []
    assert resolve_compatible_yolo_classes("ILLEGAL_PARKING")[0] == []
    assert resolve_compatible_yolo_classes("CLEAN_ROAD")[0] == []
    assert resolve_compatible_yolo_classes("UNKNOWN")[0] == []


async def test_v4_metadata_review_history_and_legacy_v2_isolation(
    client: AsyncClient,
    authority_token: str,
    viewer_token: str,
):
    bus = await create_bus_in_db("BUS-V4-CLF-01")

    # 1. Legacy V2 event remains preserved and never reinterpreted as V4
    v2_payload = {
        "model_version": "v2.0.0",
        "model_architecture": "mobilenet_v3_large",
        "taxonomy": "4_class_clean_v2",
        "deployment_status": "PRODUCTION_BASELINE",
        "predicted_class": "Pothole Issues",
        "raw_top_class": "Pothole Issues",
        "confidence": 0.91,
        "margin": 0.80,
        "predictions": [
            {"class_name": "Pothole Issues", "probability": 0.91},
            {"class_name": "Damaged Road Issues", "probability": 0.05},
        ],
        "out_of_scope": False,
        "human_review_status": "AUTO_CONFIRMED",
        "compatible_yolo_classes": ["pothole"],
        "inference_time_ms": 4.1,
    }
    r_v2 = await client.post(
        "/api/events",
        headers=auth_header(authority_token),
        json={
            "event_id": "EVT-LEGACY-V2-001",
            "event_type": "POTHOLE",
            "bus_id": bus.bus_number,
            "severity": "HIGH",
            "confidence": 0.85,
            "latitude": 12.9710,
            "longitude": 77.5940,
            "metadata_json": {"track_id": 101, "bbox": [20, 20, 120, 120], "source_model": "yolov8n.pt"},
            "classification": v2_payload,
            "source": "EDGE_AI",
        },
    )
    assert r_v2.status_code == 201, r_v2.text

    # 2. V4 ROI classification event with CLEAN_ROAD override / false positive workflow
    v4_payload = {
        "model_name": "UrbanSense Road-Issue Classifier V4",
        "model_version": "v4.0.0",
        "original_model_version": "v4.0.0",
        "model_architecture": "mobilenet_v3_small",
        "taxonomy": "5_class_domain_generalized_v4",
        "deployment_status": "EXPERIMENTAL",
        "predicted_class": "DAMAGED_ROAD",
        "raw_top_class": "DAMAGED_ROAD",
        "confidence": 0.78,
        "margin": 0.44,
        "temperature": 1.15,
        "predictions": [
            {"class_name": "DAMAGED_ROAD", "probability": 0.78},
            {"class_name": "CLEAN_ROAD", "probability": 0.16},
            {"class_name": "POTHOLE", "probability": 0.04},
            {"class_name": "BROKEN_ROAD_SIGN", "probability": 0.01},
            {"class_name": "ILLEGAL_PARKING", "probability": 0.01},
        ],
        "out_of_scope": False,
        "human_review_status": "PENDING_REVIEW",
        "inference_mode": "YOLO_ROI",
        "roi_bbox": [80, 210, 420, 460],
        "yolo_detection": {"class_name": "transverse_crack", "confidence": 0.61, "track_id": 202},
        "source_video_id": "MEND-YJ-hump_20kmph",
        "frame_index": 340,
        "compatible_yolo_classes": ["transverse_crack", "longitudinal_crack"],
        "inference_time_ms": 6.4,
    }
    r_v4 = await client.post(
        "/api/events",
        headers=auth_header(authority_token),
        json={
            "event_id": "EVT-V4-ROI-001",
            "event_type": "TRANSVERSE_CRACK",
            "bus_id": bus.bus_number,
            "severity": "MEDIUM",
            "confidence": 0.61,
            "latitude": 12.9900,
            "longitude": 77.6100,
            "metadata_json": {"track_id": 202, "bbox": [100, 220, 400, 450], "source_model": "road_damage.pt"},
            "classification": v4_payload,
            "source": "EDGE_AI",
        },
    )
    assert r_v4.status_code == 201, r_v4.text
    ev_v4 = r_v4.json()
    assert ev_v4["classification"]["inference_mode"] == "YOLO_ROI"
    assert ev_v4["classification"]["roi_bbox"] == [80, 210, 420, 460]
    assert ev_v4["classification"]["source_video_id"] == "MEND-YJ-hump_20kmph"

    # 3. UNKNOWN / Missing ROI event
    v4_unknown = {
        "model_name": "UrbanSense Road-Issue Classifier V4",
        "model_version": "v4.0.0",
        "original_model_version": "v4.0.0",
        "model_architecture": "mobilenet_v3_small",
        "taxonomy": "5_class_domain_generalized_v4",
        "deployment_status": "EXPERIMENTAL",
        "predicted_class": "UNKNOWN",
        "raw_top_class": None,
        "confidence": 0.0,
        "margin": 0.0,
        "predictions": [],
        "out_of_scope": True,
        "out_of_scope_reason": "No road-relevant ROI found and full-frame fallback disabled",
        "human_review_status": "PENDING_REVIEW",
        "inference_mode": "NO_ROI",
        "roi_bbox": None,
        "compatible_yolo_classes": [],
        "inference_time_ms": 0.0,
    }
    r_unk = await client.post(
        "/api/events",
        headers=auth_header(authority_token),
        json={
            "event_id": "EVT-V4-NOROI-002",
            "event_type": "POTHOLE",
            "bus_id": bus.bus_number,
            "severity": "LOW",
            "confidence": 0.51,
            "latitude": 13.0200,
            "longitude": 77.6400,
            "metadata_json": {"track_id": 303, "bbox": [10, 10, 50, 50], "source_model": "yolov8n.pt"},
            "classification": v4_unknown,
            "source": "EDGE_AI",
        },
    )
    assert r_unk.status_code == 201, r_unk.text

    # Fetch issues and test human review workflow
    issues = (await client.get("/api/issues")).json()["issues"]
    v4_issue = next(i for i in issues if i["classification"] and i["classification"].get("source_video_id") == "MEND-YJ-hump_20kmph")
    v2_issue = next(i for i in issues if i["classification"] and i["classification"].get("model_version") == "v2.0.0")

    # Viewer cannot review classification
    r_forbid = await client.post(
        f"/api/issues/{v4_issue['id']}/classification-review",
        headers=auth_header(viewer_token),
        json={"human_review_status": "OVERRIDDEN", "reviewed_label": "CLEAN_ROAD"},
    )
    assert r_forbid.status_code == 403

    # Authority overrides V4 defect prediction -> CLEAN_ROAD (intact speed breaker false positive)
    r_rev = await client.post(
        f"/api/issues/{v4_issue['id']}/classification-review",
        headers=auth_header(authority_token),
        json={
            "human_review_status": "OVERRIDDEN",
            "reviewed_label": "CLEAN_ROAD",
            "reviewer_decision": "MARK_CLEAN_OR_FP",
            "notes": "Intact speed breaker in Bangalore video; not road damage.",
        },
    )
    assert r_rev.status_code == 200, r_rev.text
    reviewed = r_rev.json()["classification"]
    assert reviewed["human_review_status"] == "OVERRIDDEN"
    assert reviewed["reviewed_label"] == "CLEAN_ROAD"
    assert reviewed["original_model_version"] == "v4.0.0"
    assert reviewed["compatible_yolo_classes"] == []
    assert len(reviewed["review_history"]) == 1

    # Authority marks another event as UNKNOWN
    r_mark_unk = await client.post(
        f"/api/issues/{v4_issue['id']}/classification-review",
        headers=auth_header(authority_token),
        json={
            "human_review_status": "REJECTED",
            "reviewed_label": "UNKNOWN",
            "reviewer_decision": "MARK_UNKNOWN",
            "notes": "Heavy glare obscured surface.",
        },
    )
    assert r_mark_unk.status_code == 200, r_mark_unk.text
    assert r_mark_unk.json()["classification"]["out_of_scope"] is True
    assert len(r_mark_unk.json()["classification"]["review_history"]) == 2

    # V2 legacy record stayed untouched as v2.0.0 / 4_class_clean_v2
    v2_refetch = (await client.get(f"/api/issues/{v2_issue['id']}")).json()
    assert v2_refetch["classification"]["model_version"] == "v2.0.0"
    assert v2_refetch["classification"]["taxonomy"] == "4_class_clean_v2"

    # System models endpoint exposes V2, V3, and V4 metadata truthfully
    sys_models = await client.get("/api/system/models")
    assert sys_models.status_code == 200
    mdata = sys_models.json()
    assert "issue_classifier_v2" in mdata
    assert "issue_classifier_v3_experimental" in mdata
    assert "issue_classifier_v4" in mdata
    assert mdata["issue_classifier_v4"]["taxonomy"] == "5_class_domain_generalized_v4"

    # Analytics summary exposes V4 breakdowns cleanly
    ana = await client.get("/api/analytics/classification-summary")
    assert ana.status_code == 200
    sdata = ana.json()
    assert sdata["total_classified_issues"] >= 3
    assert "clean_road_vs_defect" in sdata
    assert "by_inference_mode" in sdata
    assert sdata["by_inference_mode"].get("YOLO_ROI", 0) >= 1
    assert sdata["by_inference_mode"].get("NO_ROI", 0) >= 1
    assert sdata["false_positive_summary"]["reviewed_total"] >= 1
