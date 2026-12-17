# UrbanSense AI — V4 End-to-End Implementation Plan

> **Objective:** Deliver **UrbanSense AI Classifier V4 (`v4.0.0-experimental`)** built on fresh permitted road video/image sources, a mandatory **5-class taxonomy (`POTHOLE`, `DAMAGED_ROAD`, `BROKEN_ROAD_SIGN`, `ILLEGAL_PARKING`, `CLEAN_ROAD`) + `OUT_OF_SCOPE`**, **YOLO ROI extraction**, synchronized **FastAPI + PostgreSQL + Next.js** UX, and an evidence-based deployment decision while keeping **V2 frozen as `PRODUCTION`** until V4 clears strict clean-road & speed-breaker gates.

---

## 1. Component Architecture & Backward Compatibility

| Layer | File / Target | Change Summary | V2 / V3 Preservation & Compatibility |
| :--- | :--- | :--- | :--- |
| **V4 ML Pipeline** | `models/classification/v4/` (`source_v4_data.py`, `extract_frames_v4.py`, `build_v4_dataset.py`, `roi_pipeline.py`, `train_v4.py`, `evaluate_v4.py`) | Fresh dataset ingestion, video-level deduplicated frame extraction, YOLO ROI + road-region cropping, multi-architecture training (`mobilenet_v3_small`, `mobilenet_v3_large`, `efficientnet_b0`, `resnet18`), calibration, domain/camera/ROI-vs-full evaluation. | **Zero writes** to `data/raw/`, `data/rad_dataset/`, `artifacts/v2/`, `reports/v2/`, or `models/classification/v3/`. Separate `models/classification/data/v4/` workspace with explicit manifest allowlist preventing wildcard loading of old datasets. |
| **Edge Inference** | `edge/inference/roi_extractor.py`, `edge/inference/issue_classifier_v4.py` | Independent YOLO ROI / perspective road-band ROI extractor + versioned V4 classifier adapter (`inference_mode = "YOLO_ROI" | "FULL_FRAME_FALLBACK"`, `roi_bbox`, `yolo_detection`, `source_video_id`, `frame_index`, `UNKNOWN`/`OUT_OF_SCOPE`, CPU/MPS support). | `edge/inference/issue_classifier.py` (V2) & `issue_classifier_v3.py` (V3) remain completely untouched. 9-class YOLOv8 detector untouched. |
| **Backend Schemas & API** | [schemas/classification.py](file:///Users/amresh/Desktop/SIH/backend/app/schemas/classification.py), [core/config.py](file:///Users/amresh/Desktop/SIH/backend/app/core/config.py), [api/health.py](file:///Users/amresh/Desktop/SIH/backend/app/api/health.py), [api/analytics.py](file:///Users/amresh/Desktop/SIH/backend/app/api/analytics.py), [api/issues.py](file:///Users/amresh/Desktop/SIH/backend/app/api/issues.py), [services/capabilities.py](file:///Users/amresh/Desktop/SIH/backend/app/services/capabilities.py) | Extend `ClassificationEvidence` & `ClassificationReviewRequest` with `model_name`, `deployment_status` (`PRODUCTION | EXPERIMENTAL | RETIRED | PENDING_REVIEW`), `inference_mode`, `roi_bbox`, `yolo_detection`, `source_video_id`, `frame_index`, `reviewer_decision`, `review_history`; add `issue_classifier_v4` to `/api/system/models`; extend `classification-summary` with `clean_road_vs_defect`, `model_version_comparison`, `video_source_distribution`, `time_trends`. | All new fields optional (`None`/default) so existing V2/V3 rows inside `classification_json` validate without destructive migration or reinterpretation. Existing `alembic` `classification_json` columns on `events` and `issues` reused safely (add migration only if indexed columns needed; `JSONB` stores structured V4 fields cleanly with schema guard). |
| **Frontend Sync** | [types/index.ts](file:///Users/amresh/Desktop/SIH/frontend/types/index.ts), [lib/api.ts](file:///Users/amresh/Desktop/SIH/frontend/lib/api.ts), `/system`, `/issues/[id]`, `/verification`, `/analytics`, `/issues` | Synchronize TypeScript contracts, update `/system` with Active Production vs Experimental model cards + latency/deployment status, add ROI/detection bbox & inference-mode visualization on `/issues/[id]`, interactive reviewer workflow on `/verification`, and 5-class / clean-road vs defect / source-video / version breakdown charts on `/analytics`. | Uses existing restrained slate/blue municipal UI card primitives, no rainbow gradients, explicit empty states when V4 data is absent, V2 vs V3/V4 status clearly labeled. |

---

## 2. Deployment Gate Criteria for V4

V4 may **only** be promoted beyond `EXPERIMENTAL` if ALL criteria below pass on fresh held-out video/source test splits:
1. Clean-road false-positive defect rate **< 10%**.
2. Intact speed-breaker false-positive defect rate **< 10%**.
3. Macro-F1 across all 5 classes **>= 0.78** with per-class recall **>= 0.65** (notably no collapsed `DAMAGED_ROAD`, `BROKEN_ROAD_SIGN`, or `ILLEGAL_PARKING` class).
4. Demonstrated CPU inference feasibility (**< 15 ms** per ROI forward pass).

If any gate fails or real source coverage for a class is insufficient, V2 remains **`PRODUCTION`** and V4 stays **`EXPERIMENTAL`**.
