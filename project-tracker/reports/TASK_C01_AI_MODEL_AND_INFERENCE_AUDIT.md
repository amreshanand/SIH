# TASK-C01..C04 — AI / Computer Vision Model, Inference & Gap Audit Report

- **Project:** SINGULARITY — UrbanSense AI (`SIH26124`)
- **Tasks Covered:** `TASK-C01` (Complete AI Model & Inference Audit), `TASK-C02` (Inference Availability & Graceful Fallback), `TASK-C03` (V2/V3/V4 Classification Evaluation & Leakage Audit), `TASK-C04` (Missing SIH Detection Categories Feasibility & `BUG-017` Fix)
- **Date:** `2026-12-23`
- **Status:** `PARTIAL / BLOCKED (WEIGHTS & TORCH ABSENT)` — Static audit, `BUG-017` code fix, and honest availability reporting completed & unit-tested; live YOLO/classifier inference remains `BLOCKED` (`BUG-001`).

---

## 1. Environment & Artifact Inventory (`TASK-C01`)

| Item | Observed State in Workspace |
|---|---|
| Model weights on disk (`*.pt`, `*.pth`, `*.onnx`, `*.engine`, `*.weights`, `*.tflite`) | **0 files** found across repository (`models/` contains documentation, `config.yaml`, `selection_report.json`, and V3/V4 evaluation JSONs only) |
| ML runtime packages in `.venv` (Python `3.12.16`) | `torch`, `torchvision`, `ultralytics`, `paddleocr`, `easyocr`, `byte_tracker`, `supervision`, `onnxruntime`, `scipy` are **NOT installed** |
| Computer vision / math packages installed | `cv2 4.11.0`, `numpy 1.26.4`, `PIL 10.4.0` |
| Installed vs claimed architectures | PPT Slides 3/6 claim **YOLOv11** + **Improved YOLOv8s** + **LSTM & Random Forest**; codebase actually integrates **YOLOv8** (`ultralytics.YOLO`), heuristic optical/pixel rules, and **ByteTrack (IoU fallback when `byte_tracker` absent)**. Zero LSTM or Random Forest code exists anywhere in the repo. |

---

## 2. Detection, Classification, Tracking & OCR Audit

### A. Object & Road-Damage Detection (`edge/inference/yoloframe.py`, `edge/detection/`)
- `VehicleDetector`: Expects `models/yolov8n.pt` (COCO classes `car`, `motorcycle`, `bus`, `truck`, `bicycle`, `person`). Without weights, `self._load_error` records the failure and `infer()` returns `[]` with `availability()["vehicle_loaded"] = False`.
- `RoadDamageDetector`: Expects `models/road_damage.pt`. Prior `models/training/selection_report.json` (`rad_train.py`) recorded `yolov8n` RAD training at **`precision: 0.0, recall: 0.0, mAP_50: 0.00301`**.
- **Mock vs Real Separation:** `edge/detection/road_defect.py` contains no synthetic fallback (`RealRoadDefectDetector` aliases `RoadDamageDetector`). `MockDetector` in `edge/detection/vehicle_detector.py` is explicitly tagged `metadata={"source": "SIMULATED"}` and kept separate from `FrameInferenceEngine`.

### B. Auxiliary Classifiers (`V2` / `V3` / `V4`) & Dataset Audit (`TASK-C03`)
- `edge/inference/issue_classifier.py` (`V2`, `v2.0.0`, `MobileNetV3-Large`):
  - `models/classification/MODEL_V2_EVALUATION.json` (199 Kaggle test samples): Top-1 accuracy `0.9598`, Macro-F1 `0.86376`, **Damaged Road Recall `0.3333`** (`4/12`, `8` FN predicted as `Pothole Issues`). Per existing gap analysis, Kaggle-trained V2 collapsed when evaluated on RAD Indian dashcams (`16.44%` recall).
- `edge/inference/issue_classifier_v3.py` (`V3`, `v3.0.0-experimental`):
  - `models/classification/v3/MODEL_V3_EVALUATION.json`: `exp_e1_mixed_domain_small` reached Kaggle val accuracy `0.97475` / damaged road recall `0.7273`, RAD val pavement recall `1.0` & illegal parking FP `0.0`, **but RAD speedbump distractor false-positive rate `0.882` (`88.2%`)**. Marked strictly `EXPERIMENTAL`.
- `edge/inference/issue_classifier_v4.py` (`V4`, `5_class_domain_generalized_v4` + `roi_extractor.py`):
  - Architecture: YOLO ROI extraction (`extract_road_roi`) + 5-class classifier (`POTHOLE`, `DAMAGED_ROAD`, `BROKEN_ROAD_SIGN`, `ILLEGAL_PARKING`, `CLEAN_ROAD`) + margin/confidence `OUT_OF_SCOPE` gate.
  - Per `V4_DEPLOYMENT_DECISION.md` & `V4_EVALUATION_RESULTS.json`: **FAILED own deployment gate** because `DAMAGED_ROAD` recall was `49.09% < 65%` threshold.
- **Pipeline Wiring:** Neither `issue_classifier.py`, `issue_classifier_v3.py`, `issue_classifier_v4.py`, nor `roi_extractor.py` is imported or invoked inside `edge/main.py`.

### C. Object Tracking (`edge/tracking/bytetrack_engine.py`) & OCR (`edge/ocr/provider.py`)
- `ByteTrackEngine`: Persistent `_bt_id_map: dict[tuple[int, str], int]`, class-compatibility guard, stale mapping expiry, `reset()`, and IoU fallback work cleanly and pass all unit tests (`54/54` non-ML Edge tests), while external `byte_tracker` package remains commented out in `edge/requirements-ml.txt`.
- `edge/ocr/provider.py`: Wraps PaddleOCR / EasyOCR, defaults to `ocr_enabled=False`, and crops the offending **vehicle bbox** rather than a dedicated license-plate detector.

---

## 3. Fixes Applied in C02 & C04

### `TASK-C02` — Honest Inference Availability (`edge/inference/yoloframe.py`, `edge/main.py`)
- Added `FrameInferenceEngine.availability()` returning exact `vehicle_weights_present`, `vehicle_loaded`, `vehicle_error`, `road_damage_weights_present`, `road_damage_loaded`, `road_damage_error`.
- Added `EdgePipeline._inference_availability()` and `_ai_mode_label()` in `edge/main.py` returning `"LIVE"` (both loaded), `"DEGRADED"` (partial), or `"OFFLINE"` (neither loaded). Stopped marking `edge_state.component("AI")` as `ONLINE` when zero weights are loaded, while keeping stubbed `SimpleNamespace(infer=...)` unit-test harnesses backward-compatible.

### `TASK-C04` & `BUG-017` — Missing SIH Classes & Waterlogging Fix (`edge/detection/classes.py`, `edge/inference/yoloframe.py`)
- **Fixed `BUG-017`:** Both `edge/detection/classes.py:121` and `edge/inference/yoloframe.py` (`RoadDamageDetector._normalize`) previously checked `ROAD_DAMAGE_CLASSES` instead of `ALL_ROAD_HAZARD_CLASSES`, silently dropping `"waterlogging"` and `"flooding"`. Both now validate against `ALL_ROAD_HAZARD_CLASSES`.
- **Feasibility Gap Assessment for Remaining Missing SIH26124 Categories:**

| Missing SIH Category | Current Code Support | Feasibility / Recommended Implementation Path |
|---|---|---|
| Waterlogging (`OR-08`) | Normalization (`BUG-017`) fixed + backend `DRAINAGE` routing + schema support | Curate monsoon dashcam dataset + train road-surface segmentation/YOLOv8 class; wire `waterlogging` model weights |
| Missing Road Divider (`OR-05`) | Backend enum/routing (`TRAFFIC_INFRASTRUCTURE`) only | Train lane/median segmentation (e.g., YOLOv8-seg / TwinLiteNet) + longitudinal gap detector |
| Missing / Damaged Zebra Crossing (`OR-06`) | Listed in `NEGATIVE_EXCLUSION_CLASSES`; no condition detector | Add crosswalk segmentation class + paint contrast degradation metric |
| Missing / Damaged Traffic Signboard (`OR-07`) | `BROKEN_ROAD_SIGN` exists in unwired V2–V4 classifiers | Combine Mapillary/Indian sign detector with GIS baseline sign registry for missing-sign diffing |
| Hit-and-Run / Collision (`OR-13`) | String constant `HIT_AND_RUN`/`COLLISION` in `edge/main.py:62` only | Track sudden deceleration + bounding-box overlap + post-impact fleeing trajectory + plate crop OCR |
| Dedicated Plate Detector (`OR-14`) | Crops entire vehicle bbox (`ocr/provider.py`) | Add lightweight YOLOv8-tiny Indian ANPR plate detector prior to PaddleOCR |
| School-Child Crossing (`OR-11`) | Generic `person` `< 100px` proximity check only | Integrate OpenStreetMap school-zone geofencing + TTC (Time-To-Collision) velocity vectoring |

---

## 4. Verification Results

- `pytest edge/tests/test_sprint_edge_c_d.py -v`: **`3/3 PASSED`** (`test_bug017_waterlogging_normalizer_and_detector_preserve_waterlogging`, `test_c02_inference_availability_and_honest_ai_mode_when_weights_missing`, `test_d01_d02_runtime_gps_fallback_provenance_and_recovery`).
- Full non-ML Edge suite (`edge/tests/{test_sprint_edge_c_d,test_p1_05_mjpeg_security,test_p1_03_gps_and_ids,test_evidence_upload_p1_02,test_temporal_tracking_p0_05,test_events,test_edge_hardening}.py`): **`54/54 PASSED`**.
- `edge/tests/test_classification_v2/v3/v4.py`: **`BLOCKED`** (`No module named 'torch'`, zero weight artifacts).
