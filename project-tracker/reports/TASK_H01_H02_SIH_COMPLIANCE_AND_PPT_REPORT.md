# Phase H Report (`TASK-H01` & `TASK-H02`) — Official SIH26124 Compliance & 8-Slide PPT Reconciliation

- **Project:** SINGULARITY — UrbanSense AI (`SIH26124`, Bharat Electronics Limited — Software)
- **Date:** `2026-12-23`
- **Baseline:** Evaluated strictly on verified code, tests, weights, and runtime evidence as of sprint completion (`144` backend tests + `1` PostGIS skip, `54` non-ML Edge tests, `22` FE unit tests).

---

## 1. `TASK-H01` — Official SIH26124 22-Requirement Compliance Matrix (`OR-01`..`OR-22`)

| ID | Official Requirement | Current Status | Code & Verification Reality | Remaining Gap to Full SIH Verification |
|---|---|---|---|---|
| **OR-01** | Analyze multiple bus-mounted cameras (front, rear, sides, cabin) | `PARTIAL / BLOCKED` | Multi-source config (`webcam`, `rtsp`, `phone`, `file`, `youtube`) & `Camera` DB model + `/live` multi-cam feed work; `:8001` MJPEG auth tested (`1/1`); `FileVideoSource` decoded real MP4 | Sequential single-pipeline runtime without multi-thread/GPU cam workers or real bus cameras |
| **OR-02** | Edge-AI onboard processing minimizing bandwidth | `PARTIAL / BLOCKED` | Edge processes frames locally, extracts compact event JSON + cropped/compressed JPEG/WebP (`EvidenceCapture`), uploads via offline queue (`54/54` Edge + `F01` ASGI E2E) | Zero `.pt` model weights on disk; `torch`/`ultralytics` absent in `.venv` |
| **OR-03** | Detect **potholes** | `BLOCKED` | Downstream pipeline + `F01` E2E with real MP4 + synthetic pothole detections verified; V2/V4 classifier code exists | `road_damage.pt` missing (`rad_train` `yolov8n` hit `mAP_50=0.003`); real live pothole detection unverified |
| **OR-04** | Detect **damaged roads** | `BLOCKED` | Crack/surface/patch taxonomy + ROI/validation + V4 classifier code exist | No trained `road_damage.pt`; V4 failed `DAMAGED_ROAD` recall gate (`49.09% < 65%`) |
| **OR-05** | Detect **missing road dividers** | `PLANNED / NOT STARTED` | Backend `MISSING_DIVIDER` enum & `TRAFFIC_INFRASTRUCTURE` routing exist | Zero dataset, zero YOLO class, zero lane/divider segmentation model |
| **OR-06** | Detect **missing/damaged zebra crossings** | `PLANNED / NOT STARTED` | `zebra_crossing` only in `NEGATIVE_EXCLUSION_CLASSES`; no condition detector | Needs crosswalk condition model + edge rule |
| **OR-07** | Detect **damaged/missing traffic signboards** | `PARTIAL / BLOCKED` | `BROKEN_ROAD_SIGN` present in unwired V2–V4 classifiers (`MODEL_V2` Kaggle only); no missing-sign detector | Needs trained signboard model + GIS sign baseline diff |
| **OR-08** | Detect **waterlogging** & other road hazards | `PARTIAL / PLANNED` | **`BUG-017` FIXED:** `normalize_road_damage_class("waterlogging")` & `RoadDamageDetector._normalize` now retain `"waterlogging"` (`test_sprint_edge_c_d.py`) | Zero waterlogging training dataset or trained model weights yet |
| **OR-09** | Vehicle detection, classification, counting | `BLOCKED` | `VehicleDetector`, COCO mapping, `_vehicle_counts` & `TrafficRecord` persistence verified | `models/yolov8n.pt` missing & `ultralytics` absent |
| **OR-10** | Vehicle density estimation & bottleneck/congestion | `PARTIAL` | `TrafficService`, corridor `congestion_score`, `TrafficRecord.bus_speed` (`GET /api/traffic` fixed), `/traffic` honest UI | Needs real YOLO counts calibrated against road ROI area |
| **OR-11** | Vulnerable pedestrian situations (incl. school children) | `PARTIAL` | Heuristic `< 100px` vehicle-pedestrian proximity rule + `PEDESTRIAN_RISK` event type | No school-zone geofencing, school-child class, or calibrated TTC distance |
| **OR-12** | Rash driving detection | `PARTIAL` | Pixel-velocity spike heuristic (`edge/main.py`) with bounded track buffers | Uncalibrated 2D pixel speed; lacks ego-motion compensation |
| **OR-13** | Hit-and-run investigation support | `PLANNED / NOT STARTED` | `HIT_AND_RUN` & `COLLISION` enums/routing/seed constants exist | Zero edge collision/fleeing detection algorithm |
| **OR-14** | Track offending vehicle & extract plate OCR + confidence | `PARTIAL` | `ByteTrackEngine` ID persistence (`6` tests PASS) + `PaddleOCR`/`EasyOCR` wrapper (`edge/ocr/provider.py`) | `byte_tracker` pkg commented out; OCR disabled by default; no plate bbox detector |
| **OR-15** | Timestamp + GPS + secure alerts to central command | `DONE — TESTED (WITH SIM/TEST HARNESS CAVEAT)` | GPS provenance/fixed checks (`test_p1_03`), collision-safe IDs, `POST /api/evidence` + `POST /api/events` idempotency + atomic commit + `F01`/`F03` local MP4 E2E PASS; `edge_or_user` & `require_edge_device` hardened | Live hardware bus GPS & physical LTE network test pending |
| **OR-16** | Aggregate information across entire bus fleet | `DONE — TESTED (BACKEND/CONTRACT)` | `buses`, `gps_points`, deterministic latest location window queries, `/api/stream/fleet` live DB query (`simulated=false`), multi-bus consensus (`verification_service`) PASS | Multi-bus physical edge deployment pending |
| **OR-17** | GIS map & road condition maps | `PARTIAL / BLOCKED (POSTGIS RUNTIME)` | 206 persisted `road_chunks` (`RoadChunk`), SQL chunk filtering & corridor radius guard (`BUG-025`), DOM-safe Leaflet map (`mapPopups.ts`, `snapPrecision` clustering) PASS | Live PostGIS `ST_DWithin`/GiST blocked on local PG 16.16 (no PostGIS binaries) |
| **OR-18** | Traffic congestion heatmaps | `PARTIAL` | `GET /api/traffic/heatmap` + `/traffic` charts compute live segment congestion | `/map` renders markers/chunks but lacks a spatial `leaflet.heat` congestion overlay |
| **OR-19** | Identify infrastructure deficiencies | `DONE — TESTED (BACKEND/UI)` | `Issue` lifecycle, department routing, PCI scoring, `GET /api/chunks/{id}/manifest` damaged surface taxonomy, & `/analytics` deficiency views PASS | Real detections depend on `OR-03..OR-08` models |
| **OR-20** | Analyse origin–destination traffic patterns | `PARTIAL` | `GET /api/analytics/od-matrix` & `/analytics` OD UI wired (`test_analytics.py` PASS) | Aggregated from telemetry rather than full trip/passenger OD matrix |
| **OR-21** | Estimate route delays | `PARTIAL` | `GET /api/analytics/route-delays` computes route speed/delay metrics (`test_analytics.py` PASS) | Heuristic speed delta vs scheduled GTFS timetable |
| **OR-22** | Actionable insights, authority alerts & incident reports | `DONE — TESTED (BACKEND/UNIT; PLAYWRIGHT PENDING)` | RBAC (`/issues`, `/chunks/dispatch`, `/authorities`), notification IDOR isolation, `IssueResolution` timeline, CSV/manifest export, honest `/`, `/issues`, `/analytics` UI (`144` BE + `22` FE unit tests) | Interactive Playwright browser verification not run |

**Official SIH26124 Scorecard Summary (`22` Requirements):**
- **Fully Verified End-to-End with Real Weights & Hardware:** `0 / 22` (**0.0%**) *(requires physical bus cam/GPS + `.pt` weights + PostGIS host + Playwright)*
- **Verified in Code + Automated Backend/Edge/Unit Tests (`DONE — TESTED` within software/test harness scope):** `4 / 22` (**18.2%** — `OR-15`, `OR-16`, `OR-19`, `OR-22` software layers verified end-to-end via PostgreSQL/ASGI/unit suites)
- **Partially Implemented / Blocked on ML Weights or PostGIS:** `15 / 22` (**68.2%**)
- **Not Started (`PLANNED / NOT STARTED`):** `3 / 22` (**13.6%** — `OR-05` missing dividers, `OR-06` zebra crossings, `OR-13` hit-and-run detection)

---

## 2. `TASK-H02` — 8-Slide PPT vs Implementation Reconciliation (`PPT-01`..`PPT-28`)

| Claim ID | Slide(s) | Presentation Claim | Actual Implementation Reality | Gap Classification |
|---|---|---|---|---|
| **PPT-01** | S2/S3/S7 | Existing bus camera multi-feed Edge AI video analysis | Camera sources + `FileVideoSource` + `:8001` MJPEG work; zero live bus cameras or multi-stream GPU pipeline | `PARTIALLY DEMONSTRATED` |
| **PPT-02** | S2/S7 | Potholes & damaged road detection | Full downstream validation/ingestion/UI pipeline works (`F01` synthetic injection PASS); **0 `.pt` weights on disk**, V4 failed recall | `PARTIALLY DEMONSTRATED` (`BLOCKED` on weights) |
| **PPT-03** | S2/S7 | Waterlogging detection | `BUG-017` normalization fixed & `DRAINAGE` routing ready; **0 waterlogging training data/weights** | `VISUALLY / SCHEMA ONLY` |
| **PPT-04** | S2/S7 | Road infrastructure defects | Pothole/crack taxonomy + `RoadChunk` PCI & manifest work; missing dividers & zebra crossings not started | `PARTIALLY DEMONSTRATED` |
| **PPT-05** | S2/S7 | Vehicle detection & counting | Pipeline + `TrafficRecord` storage + `/traffic` charts work; **`yolov8n.pt` missing** | `PARTIALLY DEMONSTRATED` |
| **PPT-06** | S2/S7 | Traffic congestion detection & insights | `TrafficService`, `insights.py`, `/traffic`, `/analytics` operational with honest non-mocked API data | `DEMONSTRATED` |
| **PPT-07** | S2/S3/S7 | GPS + Timestamp + Bus ID + Type + Confidence | Verified in `F01`, `P1-03` GPS provenance & `test_event_ingestion.py` | `DEMONSTRATED` |
| **PPT-08** | S3 | **YOLOv11** object detection | Codebase uses **`ultralytics.YOLO` (YOLOv8n / YOLOv8s)**, NOT YOLOv11; no weights on disk | `MISMATCH / NOT IMPLEMENTED` |
| **PPT-09** | S3 | **ByteTrack** object tracking | `ByteTrackEngine` ID persistence/class guard verified via IoU fallback & mock-BT tests; `byte_tracker` pkg commented out in `requirements-ml.txt` | `PARTIALLY DEMONSTRATED` |
| **PPT-10** | S3 | **PaddleOCR** plate extraction | Wrapper in `edge/ocr/provider.py`; disabled by default (`ocr_enabled=False`); no plate detector precedes OCR | `PARTIALLY DEMONSTRATED` |
| **PPT-11** | S3/S8 | Temporal / multi-frame validation | `TemporalValidator` + `EventEngine` double-gating fixed and verified (`test_temporal_tracking_p0_05.py`, `F01`) | `DEMONSTRATED` |
| **PPT-12** | S3 | Evidence generation (Image + GPS + Severity) | `EvidenceCapture` + `POST /api/evidence` + `/data/evidence` verified end-to-end (`F01`, `P1-02`) | `DEMONSTRATED` |
| **PPT-13** | S3/S8 | Event upload queue (4G/5G) offline/auto-sync | `EventUploadQueue` disk persistence, backoff retry, dead-letters & outage recovery verified (`F01`/`F03`) | `DEMONSTRATED` |
| **PPT-14** | S3 | FastAPI backend with JWT auth & WebSockets | Verified with RBAC, IDOR guards, production secrets check, first-frame WS auth (`144` BE tests) | `DEMONSTRATED` |
| **PPT-15** | S3 | PostgreSQL persistence (w/ PostGIS migrations) | PostgreSQL `16.16` 19 tables + Alembic `a1b2c3d4e5f6` verified; local PG lacks PostGIS binaries (`BUG-009` runtime `BLOCKED`) | `PARTIALLY DEMONSTRATED` |
| **PPT-16** | S3 | Next.js 16 + React + Tailwind + Leaflet + Recharts | Built `22/22` routes; XSS-hardened Leaflet map + Recharts analytics + honest live data (`22/22` FE unit tests) | `DEMONSTRATED` |
| **PPT-17** | S3 | Issue management & Authority assignment | RBAC assignment, dept scoping, status lifecycle, & `IssueResolution` timeline verified | `DEMONSTRATED` |
| **PPT-18** | S3 | Routing to **Road Maint., Sanitation, Electrical, Water** | Backend routes `ROAD_MAINTENANCE`, `DRAINAGE`, `TRAFFIC_INFRASTRUCTURE`, `TRAFFIC_POLICE`; **no `SANITATION` dept or illegal-dumping model** | `PARTIALLY DEMONSTRATED` |
| **PPT-19** | S3/S5 | Repair + Multi-Bus Verification loop (`RESOLVED` / `REOPENED`) | Backend 3-bus `CLEAR` / 2-bus `DETECTED` + GPS proximity guard + conflict/timeline verified (`F01`/`F02`); Edge lacks auto-`CLEAR` emission | `PARTIALLY DEMONSTRATED` |
| **PPT-20** | S5 | Congestion-weighted repair prioritization | Not implemented in `issue_service.py` priority calculation | `MISSING` |
| **PPT-21** | S5 | Cabin overcrowding detection | Zero Edge cabin overcrowding model (`math.sin` mock now gated off behind `DEMO_MODE`) | `MISSING` |
| **PPT-22** | S5 | Illegal dumping detection | Zero code/dataset/department in Edge, Backend, or DB | `MISSING` |
| **PPT-23** | S5 | Early hazard & pedestrian-risk alerts | Naive `< 100px` proximity check exists; WebSocket notification pipeline verified | `PARTIALLY DEMONSTRATED` |
| **PPT-24** | S6 | Lightweight models (`Improved YOLOv8s`, **LSTM & Random Forest**) | Zero LSTM / Random Forest code; MobileNetV3 (`V2`/`V3`/`V4`) & YOLOv8 training scripts exist | `MISMATCH / PARTIAL` |
| **PPT-25** | S8 | Diverse datasets + data augmentation | V3/V4 training scripts (`models/classification/v4/`) implement multi-domain Kaggle+RAD augmentation (V4 failed recall gate) | `PARTIALLY DEMONSTRATED` |
| **PPT-26** | S8 | Video stabilization | Zero frame stabilization code in `edge/` | `MISSING` |
| **PPT-27** | S8 | Encryption for network & data security | TLS supported at reverse proxy (Render); local disk `events_queue.json` & evidence JPEGs unencrypted; `localStorage` JWT deferred (`BUG-008`) | `PARTIALLY DEMONSTRATED` |
| **PPT-28** | S3 | Docker & Git/GitHub CI | Dockerfiles & `ci.yml` exist and statically verified; **Docker CLI absent locally** | `PARTIALLY DEMONSTRATED` (`BLOCKED` runtime build) |
