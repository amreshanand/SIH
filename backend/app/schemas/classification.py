"""Explicit compatibility layer & schemas for UrbanSense AI 4-Class Image Classifier (V2).

Keeps the 9-class YOLOv8 object detection taxonomy completely separate from
the 4-class auxiliary image-level classifier, while enforcing explicit
out-of-scope handling, version provenance, and human-review status tracking.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


CLASSIFIER_V2_VERSION = "v2.0.0"
CLASSIFIER_V2_TAXONOMY = "4_class_clean_v2"
CLASSIFIER_V2_CLASSES = (
    "Broken Road Sign Issues",
    "Damaged Road Issues",
    "Illegal Parking Issues",
    "Pothole Issues",
)

CLASSIFIER_V4_VERSION = "v4.0.0"
CLASSIFIER_V4_TAXONOMY = "5_class_domain_generalized_v4"
CLASSIFIER_V4_CLASSES = (
    "POTHOLE",
    "DAMAGED_ROAD",
    "BROKEN_ROAD_SIGN",
    "ILLEGAL_PARKING",
    "CLEAN_ROAD",
)

DeploymentStatus = Literal[
    "PRODUCTION",
    "PRODUCTION_BASELINE",
    "EXPERIMENTAL",
    "RETIRED",
    "PENDING_REVIEW",
]

# Explicit advisory compatibility map to the 9-class YOLO road-damage vocabulary.
# Classes without a 9-class pavement-defect equivalent MUST map to [] rather than
# being silently coerced into an incompatible YOLO class.
CLASSIFIER_TO_YOLO_COMPATIBILITY: dict[str, list[str]] = {
    "Pothole Issues": ["pothole"],
    "POTHOLE": ["pothole"],
    "Damaged Road Issues": [
        "longitudinal_crack",
        "transverse_crack",
        "alligator_crack",
        "edge_break",
        "rutting",
        "surface_wear",
        "patch_failure",
    ],
    "DAMAGED_ROAD": [
        "longitudinal_crack",
        "transverse_crack",
        "alligator_crack",
        "edge_break",
        "rutting",
        "surface_wear",
        "patch_failure",
    ],
    "Broken Road Sign Issues": [],
    "BROKEN_ROAD_SIGN": [],
    "Illegal Parking Issues": [],
    "ILLEGAL_PARKING": [],
    "CLEAN_ROAD": [],
    "OUT_OF_SCOPE": [],
    "UNKNOWN": [],
}

COMPATIBILITY_NOTES: dict[str, str] = {
    "Pothole Issues": "Compatible with YOLO 9-class defect 'pothole'.",
    "POTHOLE": "Compatible with YOLO 9-class defect 'pothole'.",
    "Damaged Road Issues": "Compatible with YOLO 9-class surface/crack defect family (non-pothole).",
    "DAMAGED_ROAD": "Compatible with YOLO 9-class surface/crack defect family (non-pothole).",
    "Broken Road Sign Issues": "No 9-class YOLO pavement-defect equivalent; tracked separately as auxiliary signage classification.",
    "BROKEN_ROAD_SIGN": "No 9-class YOLO pavement-defect equivalent; tracked separately as auxiliary signage classification.",
    "Illegal Parking Issues": "No 9-class YOLO pavement-defect equivalent; tracked separately as auxiliary traffic/curb classification.",
    "ILLEGAL_PARKING": "No 9-class YOLO pavement-defect equivalent; tracked separately as auxiliary traffic/curb classification.",
    "CLEAN_ROAD": "Intact normal road / hard-negative condition; no pavement defect alert mapped.",
    "OUT_OF_SCOPE": "Confidence/margin below calibrated threshold; routed for human review rather than mapped to YOLO.",
    "UNKNOWN": "Uncertain prediction or missing road ROI; routed for human verification.",
}

HumanReviewStatus = Literal[
    "AUTO_CONFIRMED",
    "PENDING_REVIEW",
    "CONFIRMED",
    "OVERRIDDEN",
    "REJECTED",
]


class ClassificationPrediction(BaseModel):
    class_name: str
    probability: float = Field(ge=0.0, le=1.0)


class ClassificationEvidence(BaseModel):
    model_name: Optional[str] = None
    model_version: str = CLASSIFIER_V2_VERSION
    original_model_version: Optional[str] = None
    model_architecture: str = "mobilenet_v3_large"
    taxonomy: str = CLASSIFIER_V2_TAXONOMY
    predicted_class: str
    raw_top_class: Optional[str] = None
    confidence: float = Field(ge=0.0, le=1.0)
    margin: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    temperature: Optional[float] = None
    predictions: list[ClassificationPrediction] = Field(default_factory=list)
    out_of_scope: bool = False
    out_of_scope_reason: Optional[str] = None
    human_review_status: HumanReviewStatus = "PENDING_REVIEW"
    reviewed_label: Optional[str] = None
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    review_notes: Optional[str] = None
    reviewer_decision: Optional[str] = None
    review_history: list[dict[str, Any]] = Field(default_factory=list)
    inference_mode: Optional[str] = None
    roi_bbox: Optional[list[int]] = None
    yolo_detection: Optional[dict[str, Any]] = None
    source_video_id: Optional[str] = None
    frame_index: Optional[int] = None
    compatible_yolo_classes: list[str] = Field(default_factory=list)
    compatibility_note: Optional[str] = None
    inference_time_ms: Optional[float] = None
    deployment_status: Optional[str] = "PRODUCTION_BASELINE"
    domain_evaluation_status: Optional[str] = None


class ClassificationReviewRequest(BaseModel):
    human_review_status: HumanReviewStatus
    reviewed_label: Optional[str] = None
    notes: Optional[str] = None
    reviewer_decision: Optional[str] = None


def resolve_compatible_yolo_classes(predicted_class: str) -> tuple[list[str], str]:
    """Return explicit compatible YOLO classes and note without silent coercion."""
    classes = list(CLASSIFIER_TO_YOLO_COMPATIBILITY.get(predicted_class, []))
    note = COMPATIBILITY_NOTES.get(
        predicted_class,
        "Unrecognized classifier label; treated as out-of-scope.",
    )
    return classes, note
