"""Unit tests for EdgeIssueClassifierAdapter (4-class V2 + OOS gating)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from edge.inference.issue_classifier import (  # noqa: E402
    CLASSIFIER_V2_VERSION,
    EdgeIssueClassifierAdapter,
    resolve_compatible_yolo_classes,
)


def test_v2_compatibility_mapping_keeps_yolo_separate():
    assert resolve_compatible_yolo_classes("Pothole Issues")[0] == ["pothole"]
    assert resolve_compatible_yolo_classes("Broken Road Sign Issues")[0] == []
    assert resolve_compatible_yolo_classes("Illegal Parking Issues")[0] == []
    assert resolve_compatible_yolo_classes("OUT_OF_SCOPE")[0] == []


def test_edge_classifier_adapter_handles_invalid_and_real_frames():
    adapter = EdgeIssueClassifierAdapter(device="cpu")
    assert adapter.is_available

    empty_res = adapter.classify_bgr_frame(np.zeros((0, 0, 3), dtype=np.uint8))
    assert not empty_res.valid
    assert empty_res.out_of_scope

    # Uniform gray synthetic image triggers valid calibrated prediction or OOS safely without crash
    synth = np.full((224, 224, 3), 120, dtype=np.uint8)
    res = adapter.classify_bgr_frame(synth, detector_class="pothole")
    assert res.valid
    assert res.model_version == CLASSIFIER_V2_VERSION
    evidence = res.to_classification_evidence()
    assert evidence["taxonomy"] == "4_class_clean_v2"
    assert len(evidence["predictions"]) == 4
