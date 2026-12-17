"""UrbanSense AI Edge Integration Adapter for Experimental V3 Classifier.

Strictly preserves V2 (`edge/inference/issue_classifier.py`) as the default
production baseline while exposing `v3.0.0-experimental` (multi-domain
generalized MobileNetV3 / EfficientNet-B0) through an explicitly flagged,
backward-compatible adapter.

Does NOT modify the primary 9-class YOLOv8 road-defect detector or ByteTrack.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from edge.inference.issue_classifier import (
    CLASSIFIER_TO_URBANSENSE_LABEL,
    AuxiliaryClassificationResult,
    EdgeIssueClassifierAdapter,
    resolve_compatible_yolo_classes,
)
from models.classification.src.inference import RoadIssueClassifier

DEFAULT_V3_EXP_ARTIFACT_PATH = Path("models/classification/v3/artifacts/road_issue_classifier_v3_exp.pt")
CLASSIFIER_V3_VERSION = "v3.0.0-experimental"
CLASSIFIER_V3_TAXONOMY = "4_class_domain_generalized_v3"


@dataclass(frozen=True)
class V3ExperimentalClassificationResult:
    """Backward-compatible wrapper adding V3 experimental & domain-evaluation provenance."""

    base: AuxiliaryClassificationResult
    deployment_status: str = "EXPERIMENTAL"
    domain_evaluation_status: str = "MULTI_DOMAIN_RAD_KAGGLE"

    @property
    def valid(self) -> bool:
        return self.base.valid

    @property
    def predicted_class(self) -> str | None:
        return self.base.predicted_class

    @property
    def out_of_scope(self) -> bool:
        return self.base.out_of_scope

    @property
    def agrees_with_detector(self) -> bool | None:
        return self.base.agrees_with_detector

    def to_classification_evidence(self) -> dict[str, Any]:
        payload = self.base.to_classification_evidence()
        payload["deployment_status"] = self.deployment_status
        payload["domain_evaluation_status"] = self.domain_evaluation_status
        return payload

    def to_metadata(self) -> dict[str, Any]:
        meta = self.base.to_metadata()
        meta["aux_deployment_status"] = self.deployment_status
        meta["aux_domain_evaluation_status"] = self.domain_evaluation_status
        meta["classification"] = self.to_classification_evidence()
        return meta


class ExperimentalV3IssueClassifierAdapter:
    """Separate versioned adapter for experimental V3 domain-generalized classifier."""

    def __init__(
        self,
        checkpoint_path: str | Path = DEFAULT_V3_EXP_ARTIFACT_PATH,
        device: str = "auto",
        min_confidence: float | None = None,
        min_margin: float | None = None,
    ) -> None:
        self._delegate = EdgeIssueClassifierAdapter(
            checkpoint_path=checkpoint_path,
            device=device,
            min_confidence=min_confidence,
            min_margin=min_margin,
        )

    @property
    def is_available(self) -> bool:
        return self._delegate.is_available

    def classify_bgr_frame(
        self,
        frame_bgr: np.ndarray,
        detector_class: str | None = None,
    ) -> V3ExperimentalClassificationResult:
        res = self._delegate.classify_bgr_frame(frame_bgr, detector_class=detector_class)
        # Enforce V3 taxonomy/experimental flags in returned metadata without touching V2 code
        patched = AuxiliaryClassificationResult(
            valid=res.valid,
            predicted_class=res.predicted_class,
            raw_top_class=res.raw_top_class,
            urbansense_label=res.urbansense_label,
            confidence=res.confidence,
            margin=res.margin,
            temperature=res.temperature,
            probabilities=res.probabilities,
            inference_time_ms=res.inference_time_ms,
            model_version=res.model_version if res.model_version.startswith("v3") else CLASSIFIER_V3_VERSION,
            model_architecture=res.model_architecture,
            taxonomy=CLASSIFIER_V3_TAXONOMY,
            out_of_scope=res.out_of_scope,
            out_of_scope_reason=res.out_of_scope_reason,
            human_review_status="PENDING_REVIEW",  # Experimental V3 always routes for human sign-off
            compatible_yolo_classes=res.compatible_yolo_classes,
            compatibility_note=res.compatibility_note,
            agrees_with_detector=res.agrees_with_detector,
            error=res.error,
        )
        return V3ExperimentalClassificationResult(base=patched)
