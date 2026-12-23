"""UrbanSense AI Edge Integration Adapter for 4-Class Image Classifier (V2).

Provides an auxiliary image-level classifier wrapper that integrates cleanly
with the existing Edge AI pipeline (OpenCV BGR frames) WITHOUT replacing or
modifying the primary 9-class YOLOv8 object/defect detectors, ByteTrack tracker,
GPS providers, or existing road-damage event taxonomies.

Compatibility contract:
    - Pothole Issues -> ["pothole"]
    - Damaged Road Issues -> ["longitudinal_crack", "transverse_crack",
      "alligator_crack", "edge_break", "rutting", "surface_wear", "patch_failure"]
    - Broken Road Sign Issues -> [] (never coerced into pavement classes)
    - Illegal Parking Issues -> [] (never coerced into pavement classes)
    - OUT_OF_SCOPE -> [] (flagged PENDING_REVIEW for human verification)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from models.classification.src.inference import (
    DEFAULT_ARTIFACT_PATH,
    RoadIssueClassifier,
)

CLASSIFIER_V2_VERSION = "v2.0.0"
CLASSIFIER_V2_TAXONOMY = "4_class_clean_v2"

CLASSIFIER_TO_URBANSENSE_LABEL = {
    "Pothole Issues": "pothole",
    "Damaged Road Issues": "damaged_road",
    "Broken Road Sign Issues": "broken_road_sign",
    "Illegal Parking Issues": "illegal_parking",
    "OUT_OF_SCOPE": "out_of_scope",
}

CLASSIFIER_TO_YOLO_COMPATIBILITY: dict[str, list[str]] = {
    "Pothole Issues": ["pothole"],
    "Damaged Road Issues": [
        "longitudinal_crack",
        "transverse_crack",
        "alligator_crack",
        "edge_break",
        "rutting",
        "surface_wear",
        "patch_failure",
    ],
    "Broken Road Sign Issues": [],
    "Illegal Parking Issues": [],
    "OUT_OF_SCOPE": [],
}

COMPATIBILITY_NOTES: dict[str, str] = {
    "Pothole Issues": "Compatible with YOLO 9-class defect 'pothole'.",
    "Damaged Road Issues": "Compatible with YOLO 9-class surface/crack defect family (non-pothole).",
    "Broken Road Sign Issues": "No 9-class YOLO pavement-defect equivalent; tracked separately as auxiliary signage classification.",
    "Illegal Parking Issues": "No 9-class YOLO pavement-defect equivalent; tracked separately as auxiliary traffic/curb classification.",
    "OUT_OF_SCOPE": "Confidence/margin below calibrated threshold; routed for human review rather than mapped to YOLO.",
}


def resolve_compatible_yolo_classes(predicted_class: str) -> tuple[list[str], str]:
    classes = list(CLASSIFIER_TO_YOLO_COMPATIBILITY.get(predicted_class, []))
    note = COMPATIBILITY_NOTES.get(
        predicted_class,
        "Unrecognized classifier label; treated as out-of-scope.",
    )
    return classes, note


@dataclass(frozen=True)
class AuxiliaryClassificationResult:
    """Structured output aligned with Backend ClassificationEvidence schema."""

    valid: bool
    predicted_class: str | None
    raw_top_class: str | None
    urbansense_label: str | None
    confidence: float
    margin: float
    temperature: float
    probabilities: dict[str, float]
    inference_time_ms: float
    model_version: str = CLASSIFIER_V2_VERSION
    model_architecture: str = "mobilenet_v3_large"
    taxonomy: str = CLASSIFIER_V2_TAXONOMY
    out_of_scope: bool = False
    out_of_scope_reason: str | None = None
    human_review_status: str = "PENDING_REVIEW"
    compatible_yolo_classes: list[str] = field(default_factory=list)
    compatibility_note: str | None = None
    agrees_with_detector: bool | None = None
    error: str | None = None

    def to_classification_evidence(self) -> dict[str, Any]:
        """Serialize to backend ClassificationEvidence schema payload."""
        sorted_preds = [
            {"class_name": k, "probability": round(float(v), 6)}
            for k, v in sorted(self.probabilities.items(), key=lambda kv: kv[1], reverse=True)
        ]
        return {
            "model_version": self.model_version,
            "model_architecture": self.model_architecture,
            "taxonomy": self.taxonomy,
            "predicted_class": self.predicted_class or "OUT_OF_SCOPE",
            "raw_top_class": self.raw_top_class,
            "confidence": round(float(self.confidence), 6),
            "margin": round(float(self.margin), 6),
            "temperature": round(float(self.temperature), 4),
            "predictions": sorted_preds,
            "out_of_scope": self.out_of_scope,
            "out_of_scope_reason": self.out_of_scope_reason,
            "human_review_status": self.human_review_status,
            "compatible_yolo_classes": list(self.compatible_yolo_classes),
            "compatibility_note": self.compatibility_note,
            "inference_time_ms": round(float(self.inference_time_ms), 2),
        }

    def to_metadata(self) -> dict[str, Any]:
        """Serialize into Event metadata while preserving backward compatibility."""
        return {
            "aux_classifier_version": self.model_version,
            "aux_classifier_class": self.predicted_class,
            "aux_raw_top_class": self.raw_top_class,
            "aux_urbansense_label": self.urbansense_label,
            "aux_confidence": round(self.confidence, 4),
            "aux_margin": round(self.margin, 4),
            "aux_out_of_scope": self.out_of_scope,
            "aux_probabilities": self.probabilities,
            "aux_inference_ms": self.inference_time_ms,
            "aux_agrees_with_detector": self.agrees_with_detector,
            "classification": self.to_classification_evidence(),
        }


class EdgeIssueClassifierAdapter:
    """Lazy-loading adapter bridging BGR OpenCV frames to V2 RoadIssueClassifier."""

    def __init__(
        self,
        checkpoint_path: str | Path = DEFAULT_ARTIFACT_PATH,
        device: str = "auto",
        min_confidence: float | None = None,
        min_margin: float | None = None,
    ) -> None:
        self.checkpoint_path = Path(checkpoint_path)
        self.device = device
        self.min_confidence = min_confidence
        self.min_margin = min_margin
        self._classifier: RoadIssueClassifier | None = None
        self._load_error: str | None = None

    @property
    def is_available(self) -> bool:
        return self._ensure_loaded()

    def _ensure_loaded(self) -> bool:
        if self._classifier is not None:
            return True
        if self._load_error is not None:
            return False
        try:
            self._classifier = RoadIssueClassifier(
                checkpoint_path=self.checkpoint_path,
                device=self.device,
                conf_threshold=self.min_confidence,
                margin_threshold=self.min_margin,
                apply_oos_gating=True,
            )
            return True
        except Exception as exc:
            self._load_error = str(exc)
            return False

    def classify_bgr_frame(
        self,
        frame_bgr: np.ndarray,
        detector_class: str | None = None,
    ) -> AuxiliaryClassificationResult:
        """Classify an OpenCV BGR frame (full frame or crop) with explicit OOS gating."""
        if not self._ensure_loaded() or self._classifier is None:
            return AuxiliaryClassificationResult(
                valid=False,
                predicted_class=None,
                raw_top_class=None,
                urbansense_label=None,
                confidence=0.0,
                margin=0.0,
                temperature=1.0,
                probabilities={},
                inference_time_ms=0.0,
                out_of_scope=True,
                out_of_scope_reason=self._load_error or "Classifier unavailable",
                human_review_status="PENDING_REVIEW",
                compatible_yolo_classes=[],
                compatibility_note="Classifier unavailable.",
                agrees_with_detector=None,
                error=self._load_error or "Classifier unavailable",
            )

        if frame_bgr is None or not isinstance(frame_bgr, np.ndarray) or frame_bgr.size == 0:
            return AuxiliaryClassificationResult(
                valid=False,
                predicted_class=None,
                raw_top_class=None,
                urbansense_label=None,
                confidence=0.0,
                margin=0.0,
                temperature=self._classifier.temperature,
                probabilities={},
                inference_time_ms=0.0,
                model_version=self._classifier.model_version,
                model_architecture=self._classifier.architecture,
                out_of_scope=True,
                out_of_scope_reason="Empty or invalid BGR frame",
                human_review_status="PENDING_REVIEW",
                compatible_yolo_classes=[],
                compatibility_note="Invalid input image.",
                agrees_with_detector=None,
                error="Empty or invalid BGR frame",
            )

        frame_rgb = np.ascontiguousarray(frame_bgr[:, :, ::-1])
        res = self._classifier.predict(frame_rgb)
        if not res["valid"]:
            return AuxiliaryClassificationResult(
                valid=False,
                predicted_class=None,
                raw_top_class=None,
                urbansense_label=None,
                confidence=0.0,
                margin=0.0,
                temperature=float(res.get("temperature", 1.0)),
                probabilities={},
                inference_time_ms=float(res["inference_time_ms"]),
                model_version=str(res.get("model_version", CLASSIFIER_V2_VERSION)),
                model_architecture=str(res.get("architecture", "mobilenet_v3_large")),
                out_of_scope=True,
                out_of_scope_reason=res["error"],
                human_review_status="PENDING_REVIEW",
                compatible_yolo_classes=[],
                compatibility_note="Invalid input frame.",
                agrees_with_detector=None,
                error=res["error"],
            )

        pred_cls = str(res["predicted_class"])
        raw_top = str(res.get("raw_top_class") or pred_cls)
        oos = bool(res.get("out_of_scope", False))
        compatible_yolo, compat_note = resolve_compatible_yolo_classes(pred_cls)
        urban_label = CLASSIFIER_TO_URBANSENSE_LABEL.get(pred_cls, pred_cls.lower().replace(" ", "_"))
        review_status = "PENDING_REVIEW" if (oos or not compatible_yolo) else "AUTO_CONFIRMED"

        agrees: bool | None = None
        if detector_class and not oos and compatible_yolo:
            det_norm = detector_class.strip().lower()
            agrees = det_norm in compatible_yolo

        return AuxiliaryClassificationResult(
            valid=True,
            predicted_class=pred_cls,
            raw_top_class=raw_top,
            urbansense_label=urban_label,
            confidence=float(res["confidence"]),
            margin=float(res.get("margin", 0.0)),
            temperature=float(res.get("temperature", 1.0)),
            probabilities=dict(res["probabilities"]),
            inference_time_ms=float(res["inference_time_ms"]),
            model_version=str(res.get("model_version", CLASSIFIER_V2_VERSION)),
            model_architecture=str(res.get("architecture", "mobilenet_v3_large")),
            out_of_scope=oos,
            out_of_scope_reason=res.get("out_of_scope_reason"),
            human_review_status=review_status,
            compatible_yolo_classes=compatible_yolo,
            compatibility_note=compat_note,
            agrees_with_detector=agrees,
        )
