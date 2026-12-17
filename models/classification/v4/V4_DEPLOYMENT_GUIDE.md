# UrbanSense AI — Classifier V4 Deployment & Operations Guide

## 1. Architecture Separation Contract

UrbanSense AI maintains strict separation between primary object detection and auxiliary image-level classification:

1. **Primary 9-Class Road-Damage & Traffic Detection (YOLOv8 + ByteTrack)**
   - Unchanged; continues producing spatial bounding boxes, track IDs, and the 9-class pavement taxonomy (`POTHOLE`, `LONGITUDINAL_CRACK`, `TRANSVERSE_CRACK`, `ALLIGATOR_CRACK`, `EDGE_BREAK`, `RUTTING`, `SURFACE_WEAR`, `PATCH_FAILURE`, `UTILITY_COVER_DAMAGE`).
2. **Auxiliary Image Classification Versions**
   - `v2.0.0` (`models/classification/artifacts/v2/road_issue_classifier_v2.pt`): **Frozen Production Baseline** (4 classes). Preserved intact.
   - `v3.0.0-experimental` (`models/classification/v3/artifacts/road_issue_classifier_v3_exp.pt`): **Experimental Only** (4 classes, domain-generalized). Preserved intact.
   - `v4.0.0` (`models/classification/v4/artifacts/road_issue_classifier_v4.pt`): **5-Class ROI Classifier** (`POTHOLE`, `DAMAGED_ROAD`, `BROKEN_ROAD_SIGN`, `ILLEGAL_PARKING`, `CLEAN_ROAD`) + explicit `OUT_OF_SCOPE` / `UNKNOWN` gating, trained strictly on fresh open-licensed videos and multi-source imagery.

---

## 2. YOLO ROI -> V4 Inference Pipeline

`edge/inference/roi_extractor.py` + `edge/inference/issue_classifier_v4.py`:

```
Traffic Frame (BGR)
   └─▶ Primary YOLOv8 Detections
          ├─ Road/Defect/Sign/Curb Box present ─▶ extract_road_roi (25% context padding) ─▶ mode="YOLO_ROI"
          ├─ No defect bbox, road band enabled  ─▶ Lower-perspective road trapezoid      ─▶ mode="ROAD_REGION_ROI"
          ├─ Explicitly allow_full_frame_fallback=True ───────────────────────────────▶ mode="FULL_FRAME_FALLBACK"
          └─ No valid ROI ──────────────────────▶ Returns UNKNOWN / PENDING_REVIEW     ─▶ mode="NO_ROI"
```

### Usage in Python

```python
import cv2
from edge.inference.issue_classifier_v4 import V4IssueClassifierAdapter

adapter = V4IssueClassifierAdapter(allow_full_frame_fallback=False)
frame = cv2.imread("path/to/frame.jpg")
detections = [
    {"class_name": "pothole", "confidence": 0.82, "bbox": [180, 260, 410, 420], "track_id": 14}
]
result = adapter.classify_bgr_frame(frame, detections=detections, source_video_id="CAM-01", frame_index=42)
evidence_payload = result.to_classification_evidence()
```

---

## 3. Reproducibility Commands

All ML commands run inside `models/classification/.venv`:

```bash
# 1. Source fresh CC-licensed videos & datasets into data/v4/raw_sources/
models/classification/.venv/bin/python -m models.classification.v4.source_v4_data

# 2. Extract, deduplicate (dHash), and quality-filter video frames
models/classification/.venv/bin/python -m models.classification.v4.extract_frames_v4

# 3. Build ROI/full-frame manifest with zero source-group/phash leakage
models/classification/.venv/bin/python -m models.classification.v4.build_v4_dataset

# 4. Train and calibrate V4 experiments (MobileNetV3-Small/Large, EfficientNet-B0, ResNet18 + ablation)
models/classification/.venv/bin/python -m models.classification.v4.train_v4

# 5. Evaluate V2 vs V3 vs V4 cleanly on fresh held-out test split and emit deployment decision
models/classification/.venv/bin/python -m models.classification.v4.evaluate_v4
```

---

## 4. Database Migration & Rollback Safety

- Migration `9b0c1d2e3f4a_add_v4_classifier_metadata.py` adds nullable indexed `classifier_model_version` (`VARCHAR(64)`) to `issues` and `events`.
- Existing `v2.0.0` rows in `classification_json` are untouched and never reinterpreted as V4.
- `deployment_status` on `/api/system/models` and `/api/system/health` reads dynamically from `models/classification/v4/artifacts/v4_model_status.json`, keeping `EXPERIMENTAL` vs `PRODUCTION` truthfully surfaced in Next.js `/system`, `/issues/[id]`, `/verification`, and `/analytics`.
