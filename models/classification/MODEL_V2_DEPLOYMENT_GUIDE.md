# UrbanSense AI — Classifier V2 Deployment & Integration Guide

## 1. Saved Model Artifacts (`v2.0.0`)

Located under [models/classification/artifacts/v2/](file:///Users/amresh/Desktop/SIH/models/classification/artifacts/v2):
- [road_issue_classifier_v2.pt](file:///Users/amresh/Desktop/SIH/models/classification/artifacts/v2/road_issue_classifier_v2.pt): Self-contained inference checkpoint (`state_dict`, `model_version="v2.0.0"`, `architecture="mobilenet_v3_large"`, `class_names`, `temperature=0.5861`, `recommended_conf_threshold=0.55`, `recommended_margin_threshold=0.15`, `imagenet_mean/std`, `image_size=224`). *(Git-ignored binary weight file; regenerate with `train_v2.py && evaluate_v2.py`.)*
- [model_weights_state_dict_v2.pt](file:///Users/amresh/Desktop/SIH/models/classification/artifacts/v2/model_weights_state_dict_v2.pt): Pure PyTorch `state_dict` weights.
- [class_mapping_v2.json](file:///Users/amresh/Desktop/SIH/models/classification/artifacts/v2/class_mapping_v2.json): 4-class index mapping (`0: Broken Road Sign Issues`, `1: Damaged Road Issues`, `2: Illegal Parking Issues`, `3: Pothole Issues`).
- [model_config_v2.json](file:///Users/amresh/Desktop/SIH/models/classification/artifacts/v2/model_config_v2.json): Inference preprocessing, temperature calibration, and threshold parameters.
- [MODEL_V2_EVALUATION.json](file:///Users/amresh/Desktop/SIH/models/classification/artifacts/v2/MODEL_V2_EVALUATION.json): Full frozen test & external RAD metrics.

---

## 2. Reproducing Training, Evaluation & CLI Inference

Run from the repository root (`/Users/amresh/Desktop/SIH`) using the dedicated classification environment (`models/classification/.venv`):

```bash
# 1. Two-stage V2 training (MobileNetV3-Large + MobileNetV3-Small comparison + temperature calibration)
models/classification/.venv/bin/python models/classification/train_v2.py

# 2. Held-out test evaluation, plots, artifact export, and zero-shot RAD dashcam validation
models/classification/.venv/bin/python models/classification/evaluate_v2.py

# 3. Single-image CLI inference (applies T=0.5861 calibration + OOS gating by default)
models/classification/.venv/bin/python models/classification/predict.py \
  --image path/to/road_frame.jpg

# 4. Batch directory prediction with JSON output
models/classification/.venv/bin/python models/classification/predict.py \
  --dir path/to/frames/ --json
```

---

## 3. Edge Integration (`EdgeIssueClassifierAdapter`)

[edge/inference/issue_classifier.py](file:///Users/amresh/Desktop/SIH/edge/inference/issue_classifier.py) loads `road_issue_classifier_v2.pt` lazily on `mps` (with automatic `cpu` fallback) without modifying `YOLOv8` road-damage detection or `ByteTrack`:

```python
from edge.inference.issue_classifier import EdgeIssueClassifierAdapter

adapter = EdgeIssueClassifierAdapter()
res = adapter.classify_bgr_frame(frame_bgr, detector_class="pothole")
# Attach to EventCreate payload:
event_payload["classification"] = res.to_classification_evidence()
```

### Compatibility & Out-of-Scope Rules
1. `Pothole Issues` -> `compatible_yolo_classes = ["pothole"]`, `human_review_status = "AUTO_CONFIRMED"` (when confident and in-scope).
2. `Damaged Road Issues` -> `compatible_yolo_classes = ["longitudinal_crack", "transverse_crack", "alligator_crack", "edge_break", "rutting", "surface_wear", "patch_failure"]`.
3. `Broken Road Sign Issues` / `Illegal Parking Issues` -> `compatible_yolo_classes = []`, `human_review_status = "PENDING_REVIEW"` (never silently coerced into incompatible YOLO pavement classes).
4. **Out-of-Scope Gate (`confidence < 0.55` or `margin < 0.15`):** `out_of_scope = True`, `predicted_class = "OUT_OF_SCOPE"`, `raw_top_class` preserved for diagnostics, `human_review_status = "PENDING_REVIEW"`.

---

## 4. Backend & Database Deployment

1. **Migration:** Apply [8a9b0c1d2e3f_add_classification_metadata.py](file:///Users/amresh/Desktop/SIH/backend/alembic/versions/8a9b0c1d2e3f_add_classification_metadata.py) adding nullable `JSONB` `classification_json` columns to `issues` and `events`:
   ```bash
   cd backend && ../.venv/bin/alembic upgrade head
   ```
2. **Configuration:** Set `CLASSIFIER_V2_MODEL_PATH` if storing weights outside `models/classification/artifacts/v2/road_issue_classifier_v2.pt` ([backend/app/core/config.py](file:///Users/amresh/Desktop/SIH/backend/app/core/config.py)).
3. **Production Readiness Guardrail:** Do **not** enable autonomous municipality dispatch based solely on V2 image classification on color dashcam streams until color dashcam fine-tuning addresses the external RAD domain gap documented in [MODEL_V2_ERROR_ANALYSIS.md](file:///Users/amresh/Desktop/SIH/models/classification/MODEL_V2_ERROR_ANALYSIS.md). Keep YOLO 9-class object detection as the primary trigger and V2 as an auxiliary human-verified signal.
