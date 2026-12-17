"""Edge inference & YOLO ROI extraction tests for UrbanSense AI Classifier V4."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import torch

from edge.inference.issue_classifier_v4 import (
    DEFAULT_V4_ARTIFACT_PATH,
    V4IssueClassifierAdapter,
)
from edge.inference.roi_extractor import extract_road_roi
from models.classification.v4.models_v4 import V4_CLASSES, build_v4_model


def test_roi_extractor_yolo_and_fallbacks():
    frame = np.full((480, 640, 3), 120, dtype=np.uint8)
    dets = [
        {"class_name": "car", "confidence": 0.91, "bbox": [50, 50, 200, 180], "track_id": 1},
        {"class_name": "pothole", "confidence": 0.78, "bbox": [220, 260, 380, 390], "track_id": 2},
    ]
    roi = extract_road_roi(frame, detections=dets, padding_ratio=0.25)
    assert roi.valid is True
    assert roi.inference_mode == "YOLO_ROI"
    assert roi.roi_bbox is not None
    assert roi.yolo_detection is not None
    assert roi.yolo_detection["class_name"] == "pothole"
    assert roi.crop_bgr is not None and roi.crop_bgr.size > 0

    # No detections & full-frame disabled & road-band disabled -> NO_ROI
    no_roi = extract_road_roi(frame, detections=[], allow_road_band_roi=False, allow_full_frame_fallback=False)
    assert no_roi.valid is False
    assert no_roi.inference_mode == "NO_ROI"

    # Full-frame fallback when explicitly configured
    ff_roi = extract_road_roi(frame, detections=[], allow_road_band_roi=False, allow_full_frame_fallback=True)
    assert ff_roi.valid is True
    assert ff_roi.inference_mode == "FULL_FRAME_FALLBACK"


def test_v4_adapter_inference_cpu_and_batch(tmp_path: Path):
    ckpt_path = DEFAULT_V4_ARTIFACT_PATH
    if not ckpt_path.exists():
        # Create an isolated temporary V4 test checkpoint only if trained artifact not yet exported
        model, _ = build_v4_model(arch="mobilenet_v3_small", num_classes=5, pretrained=False)
        ckpt_path = tmp_path / "test_v4.pt"
        torch.save({
            "model_state_dict": model.state_dict(),
            "architecture": "mobilenet_v3_small",
            "model_version": "v4.0.0",
            "taxonomy": "5_class_domain_generalized_v4",
            "class_names": list(V4_CLASSES),
            "image_size": 224,
            "normalize_mean": [0.485, 0.456, 0.406],
            "normalize_std": [0.229, 0.224, 0.225],
            "temperature": 1.0,
            "conf_threshold": 0.55,
            "margin_threshold": 0.15,
            "deployment_status": "EXPERIMENTAL",
        }, ckpt_path)

    adapter = V4IssueClassifierAdapter(checkpoint_path=ckpt_path, device="cpu", allow_full_frame_fallback=False)
    assert adapter.is_available is True

    frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
    dets = [{"class_name": "pothole", "confidence": 0.85, "bbox": [150, 220, 400, 420], "track_id": 9}]
    res = adapter.classify_bgr_frame(frame, detections=dets, source_video_id="VID-TEST-01", frame_index=12)
    assert res.valid is True
    assert res.inference_mode == "YOLO_ROI"
    assert res.roi_bbox is not None
    assert len(res.probabilities) == 5

    ev_payload = res.to_classification_evidence()
    assert ev_payload["model_version"] == "v4.0.0"
    assert ev_payload["source_video_id"] == "VID-TEST-01"
    assert ev_payload["frame_index"] == 12

    # Missing ROI returns UNKNOWN cleanly without failing
    adapter_strict = V4IssueClassifierAdapter(
        checkpoint_path=ckpt_path, device="cpu", allow_road_band_roi=False, allow_full_frame_fallback=False
    )
    res_no_roi = adapter_strict.classify_bgr_frame(frame, detections=[])
    assert res_no_roi.predicted_class == "UNKNOWN"
    assert res_no_roi.inference_mode == "NO_ROI"
    assert res_no_roi.out_of_scope is True

    # Invalid empty frame handled gracefully
    res_empty = adapter.classify_bgr_frame(np.array([], dtype=np.uint8))
    assert res_empty.valid is False
    assert res_empty.predicted_class == "UNKNOWN"

    # Batch inference
    batch_res = adapter.classify_bgr_batch([
        {"frame_bgr": frame, "detections": dets, "source_video_id": "V1", "frame_index": 1},
        {"frame_bgr": frame, "detections": dets, "source_video_id": "V1", "frame_index": 2},
    ])
    assert len(batch_res) == 2
    assert all(r.valid for r in batch_res)

    # Real exported artifact + Apple MPS check if available
    if DEFAULT_V4_ARTIFACT_PATH.exists():
        adapter_auto = V4IssueClassifierAdapter(checkpoint_path=DEFAULT_V4_ARTIFACT_PATH, device="auto")
        assert adapter_auto.is_available is True
        res_auto = adapter_auto.classify_bgr_frame(frame, detections=dets)
        assert res_auto.valid is True
        assert res_auto.model_version == "v4.0.0"
        assert res_auto.deployment_status in ("EXPERIMENTAL", "PRODUCTION")
