# UrbanSense AI — V4 Initial Repository & Dataset Audit

> **Branch:** `main` (`0af1101`, synced with `origin/main`)  
> **Uncommitted Work Preserved:** Pre-existing `D FINAL_IMPLEMENTATION_PLAN.md` untouched in working tree.  
> **Scope:** Complete audit prior to V4 dataset replacement, YOLO ROI integration, 5-class training, and stack synchronization.

---

## 1. Existing ML & Edge Inference Architecture

| Component | Path | Status | Production / Role Constraints |
| :--- | :--- | :--- | :--- |
| YOLOv8 Detectors & Tracker | [yoloframe.py](file:///Users/amresh/Desktop/SIH/edge/inference/yoloframe.py), [classes.py](file:///Users/amresh/Desktop/SIH/edge/detection/classes.py), [road_segmenter.py](file:///Users/amresh/Desktop/SIH/edge/segmentation/road_segmenter.py) | Active code (`yolov8n.pt` & `road_damage.pt` weights absent locally) | Maintains independent 9-class pavement defect taxonomy (`pothole`, `longitudinal_crack`, `transverse_crack`, `alligator_crack`, `edge_break`, `rutting`, `surface_wear`, `patch_failure`, `utility_cover_damage`) + adaptive perspective drivable-road mask. |
| Classifier V2 (Frozen) | [road_issue_classifier_v2.pt](file:///Users/amresh/Desktop/SIH/models/classification/artifacts/v2/road_issue_classifier_v2.pt), [issue_classifier.py](file:///Users/amresh/Desktop/SIH/edge/inference/issue_classifier.py) | **`PRODUCTION`** baseline (`v2.0.0`, `mobilenet_v3_large`, `T=0.5861`) | Remains frozen & untouched. High Kaggle clean-test (`95.98%` acc, `0.8638` F1), severe RGB dashcam `Illegal Parking` false positives (`81.5%` on legacy RAD). |
| Classifier V3 (Frozen) | [road_issue_classifier_v3_exp.pt](file:///Users/amresh/Desktop/SIH/models/classification/v3/artifacts/road_issue_classifier_v3_exp.pt), [issue_classifier_v3.py](file:///Users/amresh/Desktop/SIH/edge/inference/issue_classifier_v3.py) | **`EXPERIMENTAL`** (`v3.0.0-experimental`, `mobilenet_v3_small`, `T=0.5829`) | Remains frozen & untouched. Improved RAD `RoadDamages` recall (`89.87%`) and cut false `Illegal Parking` (`1.27%`), but suffered **`57.54%` gated pavement false positives** on clean RAD traffic/speed-bump distractors because V3 lacked a 5th `CLEAN_ROAD` class and classified whole `1920x1080` frames rather than YOLO ROIs. |

---

## 2. Old Dataset Provenance & Limitations Requiring Replacement

1. **Kaggle Road-Issues V1/V2 Dataset (`models/classification/data/raw/`):**
   - `6,113` heavily augmented Roboflow images (`1,355` canonical groups across 4 classes).
   - **Fatal Structural Bias:** `100%` of V2 canonical `Pothole` (`546`) and `Damaged Road` (`84`) groups are grayscale (`R==G==B`), whereas signage (`682`) and parking (`43`) are RGB. Zero intact normal road (`CLEAN_ROAD`) class exists.
2. **Legacy `data/rad_dataset/` (`2,878` frames, `162` videos):**
   - Single coarse defect label `RoadDamages` (`class 3`) merges potholes, cracks, and surface wear; lacks `Broken Road Sign` and `Illegal Parking`; contains `0` night frames; `valid + test` (`174` frames) were repeatedly inspected during V2/V3 development.
   - **Decision:** Excluded completely from V4 training and primary V4 evaluation (preserved in `data/rad_dataset/` strictly as untouched historical archive).
3. **`data/evidence/` & `data/videos/bus_dashcam.f398.mp4.part`:**
   - `1,582` `.webp` edge snapshots contain baked-in bounding boxes and HUD banners; `.mp4.part` is an incomplete partial file. Excluded completely from V4.

---

## 3. Backend, Database, Frontend & Test Inventory

- **Backend ([backend/app/](file:///Users/amresh/Desktop/SIH/backend/app)):**
  - PostgreSQL schema on Alembic revision `8a9b0c1d2e3f` (`issues.classification_json` and `events.classification_json`, nullable `JSONB`).
  - Existing endpoints: `POST /api/events`, `GET /api/issues`, `POST /api/issues/{issue_id}/classification-review` (`require_authority`), `GET /api/analytics/classification-summary`, `GET /api/system/models`, `GET /api/system/health`.
  - **V4 Gaps:** Needs structured fields in `ClassificationEvidence` for `model_name`, `deployment_status` (`PRODUCTION | EXPERIMENTAL | RETIRED | PENDING_REVIEW`), `top_margin`, `roi_bbox`, `inference_mode` (`YOLO_ROI | FULL_FRAME_FALLBACK`), `yolo_detection` metadata, `source_video_id` / `frame_index`, `reviewer_decision`, and explicit `CLEAN_ROAD` + `OUT_OF_SCOPE`/`UNKNOWN` analytics.
- **Frontend ([frontend/app/](file:///Users/amresh/Desktop/SIH/frontend/app)):**
  - Synchronized through [types/index.ts](file:///Users/amresh/Desktop/SIH/frontend/types/index.ts) and [lib/api.ts](file:///Users/amresh/Desktop/SIH/frontend/lib/api.ts) on `/issues/[id]`, `/verification`, `/analytics`, and `/system`.
  - **V4 Gaps:** Needs `/system` diagnostics to show active Production V2 alongside Experimental V3/V4 cards with architecture/latency/deployment status, `/issues/[id]` to visualize ROI vs full-frame bbox coordinates & review history, `/verification` to support full V4 reviewer workflow (Confirm / Reject / Override / Mark `OUT_OF_SCOPE` / `UNKNOWN` after backend confirmation), and `/analytics` to break down 5-class predictions including `CLEAN_ROAD` vs defects and model versions cleanly.
- **Installed Local Tooling (`models/classification/.venv` & root `.venv`):**
  - `ffmpeg` (`7.x`), `ffprobe`, `torch`, `torchvision`, `opencv-python-headless`, `ultralytics`, `PIL`, `imagehash`, `scikit-learn`, `pandas`, Apple MPS available (`torch.backends.mps.is_available() == True`). `yolov8n.pt` weights can be fetched via Ultralytics/GitHub release (COCO pretrained) when needed for vehicle/person ROI tests alongside heuristic/custom road ROI extraction.
