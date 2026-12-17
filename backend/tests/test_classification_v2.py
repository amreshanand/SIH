"""Tests for V2 4-class clean image classification integration & compatibility layer."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from backend.app.schemas.classification import (
    CLASSIFIER_V2_CLASSES,
    resolve_compatible_yolo_classes,
)
from tests.conftest import auth_header, create_bus_in_db


def test_compatibility_layer_never_silently_coerces_non_pavement_classes():
    pothole_classes, _ = resolve_compatible_yolo_classes("Pothole Issues")
    assert pothole_classes == ["pothole"]

    damaged_classes, _ = resolve_compatible_yolo_classes("Damaged Road Issues")
    assert "longitudinal_crack" in damaged_classes
    assert "pothole" not in damaged_classes

    sign_classes, sign_note = resolve_compatible_yolo_classes("Broken Road Sign Issues")
    assert sign_classes == []
    assert "No 9-class YOLO" in sign_note

    parking_classes, parking_note = resolve_compatible_yolo_classes("Illegal Parking Issues")
    assert parking_classes == []
    assert "No 9-class YOLO" in parking_note

    oos_classes, oos_note = resolve_compatible_yolo_classes("OUT_OF_SCOPE")
    assert oos_classes == []
    assert "human review" in oos_note.lower()

    assert len(CLASSIFIER_V2_CLASSES) == 4


async def test_event_persists_classification_and_human_review_workflow(
    client: AsyncClient,
    authority_token: str,
    viewer_token: str,
):
    bus = await create_bus_in_db("BUS-V2-CLF-01")
    classification_payload = {
        "model_version": "v2.0.0",
        "model_architecture": "mobilenet_v3_large",
        "taxonomy": "4_class_clean_v2",
        "predicted_class": "Broken Road Sign Issues",
        "raw_top_class": "Broken Road Sign Issues",
        "confidence": 0.94,
        "margin": 0.88,
        "temperature": 0.5861,
        "predictions": [
            {"class_name": "Broken Road Sign Issues", "probability": 0.94},
            {"class_name": "Illegal Parking Issues", "probability": 0.03},
            {"class_name": "Pothole Issues", "probability": 0.02},
            {"class_name": "Damaged Road Issues", "probability": 0.01},
        ],
        "out_of_scope": False,
        "human_review_status": "PENDING_REVIEW",
        "compatible_yolo_classes": [],
        "compatibility_note": "No 9-class YOLO pavement-defect equivalent; tracked separately as auxiliary signage classification.",
        "inference_time_ms": 4.3,
    }

    res = await client.post(
        "/api/events",
        headers=auth_header(authority_token),
        json={
            "event_id": "EVT-V2-CLF-0001",
            "event_type": "POTHOLE",
            "bus_id": bus.bus_number,
            "severity": "HIGH",
            "confidence": 0.87,
            "latitude": 12.9716,
            "longitude": 77.5946,
            "metadata_json": {
                "track_id": 42,
                "bbox": [10, 20, 120, 140],
                "source_model": "yolov8s-road-v1",
                "inference_time_ms": 14.5,
            },
            "classification": classification_payload,
            "source": "YOLO_REAL",
        },
    )
    assert res.status_code == 201, res.text
    event_data = res.json()
    assert event_data["classification"]["model_version"] == "v2.0.0"
    assert event_data["classification"]["predicted_class"] == "Broken Road Sign Issues"
    assert event_data["classification"]["compatible_yolo_classes"] == []

    # Issue list & detail should retain classification separately from YOLO issue_type
    issues_res = await client.get("/api/issues")
    assert issues_res.status_code == 200
    issues = issues_res.json()["issues"]
    target_issue = next(i for i in issues if i["issue_type"] == "POTHOLE")
    assert target_issue["classification"]["predicted_class"] == "Broken Road Sign Issues"
    assert target_issue["classification"]["human_review_status"] == "PENDING_REVIEW"

    # Viewer cannot review classification (403)
    forbidden = await client.post(
        f"/api/issues/{target_issue['id']}/classification-review",
        headers=auth_header(viewer_token),
        json={"human_review_status": "CONFIRMED", "reviewed_label": "Broken Road Sign Issues"},
    )
    assert forbidden.status_code == 403

    # Authority can override/review classification without mutating YOLO issue_type
    review_res = await client.post(
        f"/api/issues/{target_issue['id']}/classification-review",
        headers=auth_header(authority_token),
        json={
            "human_review_status": "OVERRIDDEN",
            "reviewed_label": "Damaged Road Issues",
            "notes": "Operator verified signage was background; pavement distress present",
        },
    )
    assert review_res.status_code == 200, review_res.text
    updated_issue = review_res.json()
    assert updated_issue["issue_type"] == "POTHOLE"
    assert updated_issue["classification"]["human_review_status"] == "OVERRIDDEN"
    assert updated_issue["classification"]["reviewed_label"] == "Damaged Road Issues"

    # Classification summary & system models endpoints
    summary_res = await client.get("/api/analytics/classification-summary")
    assert summary_res.status_code == 200
    summary = summary_res.json()
    assert summary["model_version"] == "v2.0.0"
    assert summary["total_classified_issues"] >= 1
    assert summary["by_human_review_status"]["OVERRIDDEN"] >= 1

    models_res = await client.get("/api/system/models")
    assert models_res.status_code == 200
    models_data = models_res.json()
    assert "issue_classifier_v2" in models_data
    assert models_data["issue_classifier_v2"]["model_version"] == "v2.0.0"
    assert models_data["issue_classifier_v2"]["taxonomy"] == "4_class_clean_v2"
    assert "issue_classifier_v3_experimental" in models_data
    assert models_data["issue_classifier_v3_experimental"]["deployment_status"] == "EXPERIMENTAL"

    # Experimental V3 event is tracked distinctly from production V2
    v3_evt_res = await client.post(
        "/api/events",
        headers=auth_header(authority_token),
        json={
            "event_id": "EVT-V3-EXP-0001",
            "event_type": "LONGITUDINAL_CRACK",
            "bus_id": bus.bus_number,
            "severity": "MEDIUM",
            "confidence": 0.84,
            "latitude": 12.9816,
            "longitude": 77.6046,
            "metadata_json": {
                "track_id": 77,
                "bbox": [30, 40, 150, 160],
                "source_model": "yolov8s-road-v1",
                "inference_time_ms": 11.2,
            },
            "classification": {
                "model_version": "v3.0.0-experimental",
                "model_architecture": "mobilenet_v3_large",
                "taxonomy": "4_class_domain_generalized_v3",
                "predicted_class": "Damaged Road Issues",
                "raw_top_class": "Damaged Road Issues",
                "confidence": 0.86,
                "margin": 0.62,
                "temperature": 0.72,
                "predictions": [
                    {"class_name": "Damaged Road Issues", "probability": 0.86},
                    {"class_name": "Pothole Issues", "probability": 0.08},
                    {"class_name": "Broken Road Sign Issues", "probability": 0.04},
                    {"class_name": "Illegal Parking Issues", "probability": 0.02},
                ],
                "out_of_scope": False,
                "human_review_status": "PENDING_REVIEW",
                "compatible_yolo_classes": ["longitudinal_crack", "transverse_crack"],
                "deployment_status": "EXPERIMENTAL",
                "domain_evaluation_status": "MULTI_DOMAIN_RAD_KAGGLE",
            },
            "source": "YOLO_REAL",
        },
    )
    assert v3_evt_res.status_code == 201, v3_evt_res.text
    summary_v3 = (await client.get("/api/analytics/classification-summary")).json()
    assert summary_v3["experimental_v3_count"] >= 1
    assert summary_v3["by_model_version"]["v3.0.0-experimental"] >= 1
