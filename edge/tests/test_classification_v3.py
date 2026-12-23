"""Unit tests for Experimental V3 Classifier Adapter (keeps V2 baseline intact)."""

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
)
from edge.inference.issue_classifier_v3 import (  # noqa: E402
    CLASSIFIER_V3_VERSION,
    ExperimentalV3IssueClassifierAdapter,
)


def test_v3_experimental_adapter_preserves_v2_and_reports_experimental_metadata():
    v2 = EdgeIssueClassifierAdapter(device="cpu")
    v3 = ExperimentalV3IssueClassifierAdapter(device="cpu")

    assert v2.is_available
    assert v3.is_available

    synth = np.full((224, 224, 3), 120, dtype=np.uint8)
    res_v2 = v2.classify_bgr_frame(synth, detector_class="pothole")
    res_v3 = v3.classify_bgr_frame(synth, detector_class="pothole")

    assert res_v2.model_version == CLASSIFIER_V2_VERSION
    assert res_v3.base.model_version == CLASSIFIER_V3_VERSION
    ev_v3 = res_v3.to_classification_evidence()
    assert ev_v3["deployment_status"] == "EXPERIMENTAL"
    assert ev_v3["domain_evaluation_status"] == "MULTI_DOMAIN_RAD_KAGGLE"
    assert ev_v3["human_review_status"] == "PENDING_REVIEW"
    assert len(ev_v3["predictions"]) == 4

    empty_v3 = v3.classify_bgr_frame(np.zeros((0, 0, 3), dtype=np.uint8))
    assert not empty_v3.valid
    assert empty_v3.out_of_scope
