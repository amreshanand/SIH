# PROJECT MASTER TRACKER — SINGULARITY (SIH 2026)

> **SINGLE AUTHORITATIVE SOURCE OF TRUTH**
> Last Audited & Consolidated: **`2026-12-24`** | Auditor: Principal Software Architect / SIH Compliance Audit (direct repository, PDF, Git, and test verification).
> Every supporting document in `project-tracker/` must reference this file's Task/Requirement IDs and MUST NOT contradict statuses here. All original tracker files are preserved untouched for history.
>
> **Status Vocabulary (Strict Evidence Rule — Never Inflate):**
> `VERIFIED COMPLETE` · `IMPLEMENTED — UNVERIFIED` · `PARTIALLY IMPLEMENTED` · `MOCKED` · `PLANNED` · `BLOCKED` · `NOT IMPLEMENTED` · `NOT APPLICABLE`

---

## 1. Project Identity

| Field | Verified Value | Source |
|---|---|---|
| **Project Name** | UrbanSense AI — Mobile Urban Intelligence Platform | `README.md`, `backend/app/core/config.py` |
| **Team Name** | SINGULARITY | Presentation Page 1 (`SIHPresentation_SINGULARITY.pptx (1).pdf`) |
| **Team ID** | `TBD` *(blank on Presentation Page 1)* | Needs team confirmation (Open Question #2) |
| **Competition** | Smart India Hackathon 2026 (SIH 2026) | Presentation Page 1 |
| **Problem Statement ID** | **SIH26124** | `doc/Problem-Statement-...txt` |
| **Organization / Department** | Bharat Electronics Limited | `doc/Problem-Statement-...txt` |
| **Category / Theme** | Software / Fitness & Sports *(as listed in official PS file & Page 1)* | `doc/Problem-Statement-...txt` |
| **Repository Root** | `/Users/arpit/Desktop/SIH/SIH` | Local filesystem |
| **Active Branch / HEAD** | `main` @ **`986b053`** *(synced with `origin/main`; `47` total commits + uncommitted working tree changes)* | `git status --short --branch` (`2026-12-24`) |
| **User-Owned Local Changes** | `D "doc/SIHPresentation_SINGULARITY 01.pdf"`, `?? "doc/SIHPresentation_SINGULARITY.pptx (1).pdf"` *(preserved untouched)* | `git status` |

### 1.1 Team Management & Ownership *(Team-Approved Category #1 — No Names/Roles Invented)*

| Member Name | Role / Primary Domain | Assigned Task IDs | Completed Tasks | Pending Tasks | Blockers |
|---|---|---|---|---|---|
| `TBD — Team Member 1` | `TBD` | `TBD` | `TBD` | `TBD` | Confirm roster |
| `TBD — Team Member 2` | `TBD` | `TBD` | `TBD` | `TBD` | Confirm roster |
| `TBD — Team Member 3` | `TBD` | `TBD` | `TBD` | `TBD` | Confirm roster |
| `TBD — Team Member 4` | `TBD` | `TBD` | `TBD` | `TBD` | Confirm roster |
| `TBD — Team Member 5` | `TBD` | `TBD` | `TBD` | `TBD` | Confirm roster |
| `TBD — Team Member 6` | `TBD` | `TBD` | `TBD` | `TBD` | Confirm roster |

---

## 2. Official SIH Problem Statement (`SIH26124`)

- **Title:** AI-Powered Mobile Urban Intelligence Platform Using Public Transport Fleet
- **Source File:** [Problem-Statement-Title-AI-Powered-Mobile-Urban-Intelligence-Platform-Using-Publ.txt](../doc/Problem-Statement-Title-AI-Powered-Mobile-Urban-Intelligence-Platform-Using-Publ.txt)
- **Core Mandate:** Onboard + centralized software transforming public transport buses (multi-camera + GPS) into mobile urban sensing units to:
  1. Detect road defects (potholes, damaged roads, missing road dividers, missing zebra crossings, damaged/missing traffic signboards, waterlogging, other road hazards).
  2. Estimate vehicle density via vehicle detection, classification, and counting; identify traffic bottlenecks; monitor congestion & heatmaps.
  3. Detect vulnerable pedestrian situations (incl. school children crossing roads).
  4. Support hit-and-run & rash-driving investigation (detect/track offending vehicle, extract registration plate + confidence score, timestamp, GPS, secure alerts).
  5. Aggregate fleet-wide data on a centralized GIS platform (event map, congestion heatmaps, infrastructure deficiencies, origin–destination patterns, route delay estimation, actionable authority insights).
  6. Minimize bandwidth via onboard Edge-AI processing.

---

## 3. Project Objectives

1. Convert existing public bus fleets into continuous urban sensing nodes without dedicated survey vehicles.
2. Execute AI detection, tracking, temporal validation, and evidence capture on the Edge; transmit compact event JSON + annotated JPEGs instead of raw video streams.
3. Persist geotagged, deduplicated, road-chunk-aggregated urban intelligence in PostgreSQL/PostGIS.
4. Provide role-secured, real-time GIS dashboards, incident assignment, and closed-loop multi-bus verification/resolution (`3 CLEAR → RESOLVED`, `2 DETECTED → REOPENED`).
5. Maintain strict truthfulness separating real pretrained/trained AI inference, simulated GPS, recorded preview video, and synthetic test harnesses.

---

## 4. Submitted Presentation Requirements (`SIHPresentation_SINGULARITY.pptx (1).pdf` — 8 Pages)

- **Pages 1–6:** Core SIH deck (Title, Solution, Technical Approach, Feasibility & Challenges, Impact & Benefits, Research & References).
- **Page 7:** Alternate visual slide for Proposed Solution / End-to-End Workflow.
- **Page 8:** Mitigation Strategy card corresponding to Page 4's blank "MITIGATION STRATEGIES" box.
- **Key Architectural Claims Observed in PDF:** Existing bus cameras + GPS, Edge AI on bus, **YOLOv11**, **ByteTrack**, **PaddleOCR**, multi-frame temporal validation, evidence generation, 4G/5G offline upload queue, FastAPI + JWT + WebSockets, PostgreSQL, Next.js 16 / React / Tailwind / Leaflet / Recharts, Docker, Git/GitHub, 4 departments (`Road Maintenance`, `Sanitation`, `Electrical`, `Water`), multi-bus verification, congestion-weighted repair prioritization, cabin overcrowding detection, illegal dumping detection, video stabilization, local storage + auto-sync, encryption, and Page 6 references (`LSTM & Random Forest`, `Sensors 2024`, `Scientific Reports 2024 Improved YOLOv8s`, `JCSSR`).
- **Important Audit Observation:** The 8-page PDF **does NOT explicitly state "500m road chunks", "100m road chunks", "PostGIS map matching", or "LineString segmentation"** — those concepts originate in `doc/SINGULARITY-–-MASTER-PROJECT-CONTEXT.txt` (`~100m`) and `backend/app/services/road_chunking_service.py` / `doc/ARCHITECTURE.md` (`500m`). See Section 33 (Open Question #1).

---

## 5. Current Verified Architecture

```text
[Bus Camera / Local MP4 / RTSP / Phone MJPEG] + [GPS: Phone / NMEA / Simulated Fallback]
          │
          ▼
[edge/main.py — EdgePipeline]
  • CameraFactory + optional FrameStabilizer (OpenCV phase correlation)
  • FrameInferenceEngine:
      - Vehicle/Person: models/yolov8n.pt (COCO pretrained, Apple M4 MPS VERIFIED)
      - Road Damage:    models/road_damage.pt (INTENTIONALLY ABSENT / UNPROMOTED -> DEGRADED)
  • ByteTrackEngine (IoU fallback verified; byte_tracker pkg uninstalled)
  • RoadSegmenter (heuristic HSV + trapezoid; neural seg disabled)
  • AreaValidator + TemporalValidator + ConfidenceFusionEngine
  • EventEngine (uuid4 IDs, cooldown, no double-gating)
  • EvidenceCapture (annotated JPEG/WebP + EXIF GPS) + EventUploadQueue (disk JSON + dead letters)
  • Optional OCR (edge/ocr/provider.py — ocr_enabled=False, paddleocr commented in ML reqs)
  • MjpegStreamServer (:8001 — Bearer JWT / X-API-Key, CORS allowlist)
          │  (X-API-Key device auth, non-browser only)
          ▼
[backend/app — FastAPI] (20 router files incl. evidence.py; 4 WS channels w/ first-frame auth)
  • Auth: HS256 JWT (browser) vs X-API-Key (Edge); RBAC (ADMIN/AUTHORITY/VIEWER); IDOR guards
  • Services: traffic (zero fake defaults), issue, incident, verification, consensus,
              road_chunking (500m default, 206 Pune chunks, configurable chunk_size_m),
              spatial (PostGIS ST_DWithin/ST_Distance w/ explicit Haversine fallback),
              insights, audit, notification, continuous_sensing (DEMO_MODE gated)
          │
          ▼
[PostgreSQL 16.16] (19 domain tables + alembic_version = 20 in urbansense @ a1b2c3d4e5f6)
  • PostGIS binaries ABSENT locally -> Haversine fallback active
  • Isolated CI workflow .github/workflows/postgis.yml ready (postgis/postgis:16-3.4, NOT RUN yet)
          │  (WebSocket post-commit broadcast + REST)
          ▼
[frontend/ — Next.js 16.3.3 / React 19.2.8 / TS 5 / Tailwind v4 / Leaflet 1.9.4 / Recharts 3.10.1]
  • 20 page.tsx routes (22 built static+dynamic routes)
  • DOM-safe Leaflet popups/tooltips (no XSS) + Congestion Heatmap + 500m Road Chunks
  • Playwright Chromium E2E: 5/5 PASS on isolated urbansense_test
```

---

## 6. Technology Stack (Verified vs. Configured)

| Layer | Active / Verified | Configured / Optional / Absent |
|---|---|---|
| **Frontend** | Next.js `16.3.3`, React `19.2.8`, TypeScript `5.9.3`, Tailwind v4, Leaflet `1.9.4`, Recharts `3.10.1`, ESLint `9.39.5`, `@playwright/test` + Chromium `1260` | `react-leaflet` `5.0.0` (0 imports — unused) |
| **Backend** | Python `3.12.16` (`.venv`), FastAPI, Uvicorn, Pydantic v2, SQLAlchemy async, `asyncpg`, `psycopg2-binary`, Alembic `a1b2c3d4e5f6`, PyJWT, `bcrypt`, `python-multipart` (`POST /api/evidence`), `httpx`, `pytest`, `ruff` | `python-jose` (unused duplicate), `geoalchemy2` (0 imports), `passlib` (unused; direct `bcrypt` active) |
| **Database / GIS** | PostgreSQL `16.16` (Homebrew, `urbansense` & `urbansense_test`) | **PostGIS `3.4` extension binaries ABSENT locally** (`postgis/postgis:16-3.4` in Compose & CI) |
| **Edge AI / CV** | OpenCV `4.11.0`, NumPy `1.26.4`, Pillow `10.4.0`, **`torch==2.16.0`**, **`torchvision==0.29.2`**, **`ultralytics==8.4.254`**, `psutil==7.2.2`, Apple M4 **MPS verified** | `byte_tracker` (uninstalled; IoU fallback active), `paddleocr` (commented out in `edge/requirements-ml.txt`), `easyocr` (commented out), `yt_dlp`/`streamlink` (undeclared optional) |
| **Infra / CI** | `.github/workflows/ci.yml`, `.github/workflows/postgis.yml`, `docker-compose.yml` (`ALL YAML VALID`), `Dockerfile.{backend,edge,frontend}`, `.dockerignore`, `render.yaml` | **Docker / OrbStack / Colima / Podman / Lima ALL absent locally** |

---

## 7. Repository Structure (`3,903` non-vendor/dataset files)

| Path | Files (code/doc) | Verified Purpose |
|---|---:|---|
| `backend/app/` | `75` | FastAPI app, `20` API files (`api/*.py`), `12` ORM model files, `15` service modules, `core/`, `database/`, `schemas/`, `seed/`, `websocket/` |
| `backend/alembic/versions/` | `10` | Strictly linear migration chain `191f9df4f7fe` → `a1b2c3d4e5f6` |
| `backend/tests/` | `27` | `25` pytest modules (incl. `test_milestone2_real_ai_e2e.py` & `test_sprint_f01_camera_to_dashboard.py`) + `conftest.py` |
| `edge/` | `66` (`64`) | Camera (`7`), config, detection (`3`), events (`2`), evidence, GPS (`5`), inference (`6`), OCR, segmentation, streaming, tracking (`2`), utils, validation (`3`), tests (`11`) |
| `frontend/app/` | `24` (`21`) | `20` `page.tsx` routes + layout/globals |
| `frontend/{components,lib,hooks,tests,e2e}/` | `20` | UI components (`6`), lib controllers/sanitizers/API (`6`), `useWebSocket`, `5` unit/contract test files, `2` Playwright E2E files |
| `models/training/` | `3` | `rad_train.py` (portable + MPS verified), `rdd2022_train.py`, `selection_report.json` |
| `models/classification/` | `171` (`107`) | Offline V1–V4 MobileNetV3 classification research, reports & `inference.py` (decoupled from `dataset.py`) |
| `models/runs/` *(gitignored)* | `3` runs | `smoke_yolov8n_mps`, `exp01_yolov8n_rad_640_15e`, `exp02_rad_roaddamages_1cls` |
| `data/` | `rad_dataset` (`2,878` imgs) + `1,590` evidence files + `5` videos (in `frontend/public/videos/`) | Active datasets, evidence dir, `events_queue.json`, `gps/`, `postgis_init/`, `demo/` |
| `scripts/` | `7` | `seed_demo.py`, `download_models.sh`, `setup.sh`, `prepare_rad_dataset.py`, `compile_rad_video.py`, `judge_demo.py`, `test_full_flow.py` |
| `benchmarks/` | `5` (`4`) | `rad_video_benchmark.py` + synthetic `evaluation_report.json` |
| `doc/` | `10` (`6`) | Official PS, 8-page PDF, Master Context, `ARCHITECTURE.md`, `CURRENT_STATE.md`, `FINAL_IMPLEMENTATION_PLAN.md`, audits |
| `project-tracker/` | `30` | `14` top-level trackers/reports + `16` historical reports in `reports/` |
| `.github/workflows/` | `2` | `ci.yml`, `postgis.yml` |

---

## 8. Overall Project Status & Separate Progress Calculations

**Methodology (Zero Inflation):** `VERIFIED COMPLETE` = `1.00`, `IMPLEMENTED — UNVERIFIED` = `0.60`, `PARTIALLY IMPLEMENTED` = `0.40`, `MOCKED` = `0.00`, `PLANNED` = `0.00`, `BLOCKED` = `0.20`, `NOT IMPLEMENTED` = `0.00`. Planned, mocked, and unverified code NEVER count as `VERIFIED COMPLETE`.

| Dimension | Exact Score / Count | Calculation Basis |
|---|---|---|
| **Official SIH26124 Compliance (Strict Real ML + Field HW)** | **`0 / 22` (`0.0%`)** | Requires production `road_damage.pt`, live bus camera/NMEA GPS, PostGIS runtime |
| **Official SIH26124 Compliance (Software + Pretrained COCO Verified)** | **`6 / 22` (`27.3%`)** | `OR-09`, `OR-15`, `OR-16`, `OR-18`, `OR-19`, `OR-22` verified via automated tests |
| **Frontend (`22` tracked items in `FEATURE_IMPLEMENTATION_TRACKER.md`)** | **`14 / 22` (`63.6%`) tested** | `23/23` unit/contract + `5/5` Playwright E2E + `tsc 0` + `next build 22/22` |
| **Backend (`22` items)** | **`16 / 22` (`72.7%`) tested** | `151/152` pytest (`1` PostGIS skip) + real-AI M2 E2E |
| **Database / GIS (`13` GIS items)** | **`7 / 13` (`53.8%`) tested** | PG `16.16` + `206` 500m chunks + SQL filtering pass; **PostGIS runtime `BLOCKED`** |
| **Edge AI (`21` items)** | **`13 / 21` (`61.9%`) tested** | `61/63` pytest (2 honest missing V2/V3 weight fails); `yolov8n.pt` live on MPS |
| **AI / Dataset / Models (`17` `FE-AI` items)** | **`3 / 17` (`17.6%`) verified** | `FE-AI-007/008/011` (COCO `yolov8n.pt`); `road_damage.pt` unpromoted |
| **Integration / E2E** | **`2` E2E harnesses PASS** | `test_milestone2_real_ai_e2e.py` (real COCO MP4) + `test_sprint_f01` (synthetic defect lifecycle) |
| **Testing (Automated Suites)** | **`240 / 243` executed checks PASS** | BE `151/152` (`1` skip) + Edge `61/63` (`2` missing-wt) + FE unit `23/23` + Playwright `5/5` |
| **Deployment / Infra (`4` `FE-DEP` items)** | **`0 / 4` (`0.0%`) live verified** | Static configs & YAML valid (`ci.yml`, `postgis.yml`, `docker-compose.yml`); **Docker CLI absent** |
| **Overall Engineering Weighted Estimate (`113` features)** | **`68.1%` (`77.00 / 113`)** | `6×1.00 + 61×0.90 + 3×0.70 + 32×0.40 + 6×0.20 + 5×0.00` *(tested ratio `67/113 = 59.3%`)* |

---

## 9. Official SIH26124 Requirement Compliance Matrix (`OR-01` – `OR-22`)

| ID | Category | Official Requirement | Implementation Location | Status | Evidence / Verification | Gap | Priority | Next Action |
|---|---|---|---|---|---|---|---|---|
| **OR-01** | Mobile Sensing | Multiple bus cameras (front, rear, sides, cabin) | `edge/camera/{factory,rtsp,phone_stream,webcam,youtube,file_video}.py`, `Camera` model | `PARTIALLY IMPLEMENTED` | Mock `VideoCapture` tests + `FileVideoSource` MP4 + `:8001` MJPEG auth (`1/1`) | No multi-stream concurrent workers or physical bus cameras | High | Pilot multi-camera RTSP worker pool |
| **OR-02** | Edge Processing | Onboard Edge-AI processing minimizing bandwidth | `edge/main.py`, `EvidenceCapture`, `EventUploadQueue` | `PARTIALLY IMPLEMENTED` | `yolov8n.pt` live on MPS; compact JSON + JPEG upload (`test_milestone2_real_ai_e2e.py`) | `road_damage.pt` unpromoted; no embedded Jetson/edge SoC test | Critical | Promote trained `road_damage.pt` + SoC benchmark |
| **OR-03** | Road Defects | **Potholes** | `edge/detection/classes.py`, `models/training/rad_train.py`, `data/rdd2022_processed/` | `BLOCKED` | `exp02` Val `mAP@50=0.0863` / Test `0.0687`; `0` hits `>=0.50` on all 3 MP4s. **UPDATE `2026-12-24`:** RDD2022 India `D40` prepared (`3,187` boxes / `1,530` imgs, `0` corrupt, `0` cross-split leaks) | Training not approved yet; no promoted `road_damage.pt` | Critical | Await explicit training approval on `rdd2022_india.yaml` |
| **OR-04** | Road Defects | **Damaged roads** | `classes.py`, `models/classification/v4/`, `data/rdd2022_processed/` | `BLOCKED` | `road_damage.pt` unpromoted; V4 recall `49.09% < 65%`. **UPDATE `2026-12-24`:** RDD2022 India `D00/D10/D20/D40` prepared (`6,831` valid boxes) | Training not approved yet (`D10` rare: `68` boxes) | Critical | Await explicit training approval on `rdd2022_india.yaml` |
| **OR-05** | Road Defects | **Missing road dividers** | `backend/app/services/issue_service.py` enum only | `NOT IMPLEMENTED` | String constant `MISSING_DIVIDER` only | Zero dataset, zero YOLO class, zero Edge detector | Medium | Source/annotate divider dataset + detector |
| **OR-06** | Road Defects | **Missing / damaged zebra crossings** | `classes.py` (negative exclusion only) | `NOT IMPLEMENTED` | String constant `MISSING_CROSSING` only | Zero crosswalk condition model | Medium | Source/annotate crosswalk dataset + detector |
| **OR-07** | Road Defects | **Damaged / missing traffic signboards** | Unwired `models/classification/` V2–V4 (`BROKEN_ROAD_SIGN`) | `PARTIALLY IMPLEMENTED` | Kaggle-only V2 report; no `.pt` weights on disk | No Edge integration or missing-sign GIS baseline diff | Medium | Train sign detector + GIS baseline diff |
| **OR-08** | Road Defects | **Waterlogging & other road hazards** | `edge/detection/classes.py` (`BUG-017` fixed), `DRAINAGE` routing | `PARTIALLY IMPLEMENTED` | `test_bug017_waterlogging_normalizer_and_detector_preserve_waterlogging` PASS | Zero waterlogging training dataset/weights | Medium | Curate waterlogging bbox data & train |
| **OR-09** | Traffic | **Vehicle detection, classification & counting** | `models/yolov8n.pt` (COCO) + `ByteTrackEngine` + `traffic_service.py` | **`VERIFIED COMPLETE` (COCO pretrained)** | `test_milestone2_real_ai_e2e.py` (`1/1`), `260` + `162` real dets across 2 MP4s (`avg conf 0.613/0.581`) | Ground-truth Indian traffic precision/recall & field cam | High | Benchmark on labeled Indian bus footage |
| **OR-10** | Traffic | **Traffic density & bottleneck/congestion** | `edge/main.py` `_traffic_density`, `traffic_service.py` (no fake defaults) | `PARTIALLY IMPLEMENTED` | Zero fabricated `DEFAULT_DISTRIBUTION`; `TrafficRecord` tested | Density formula uncalibrated against physical road area | High | Calibrate ROI-area density on real traffic |
| **OR-11** | Safety | **Vulnerable pedestrians (incl. school children)** | `yolov8n.pt` `person` + road-zone `_detect_pedestrian_risk` | `PARTIALLY IMPLEMENTED` | `106` + `104` real `person` dets on MP4s; road-zone filter unit-tested | No school-child class, school-zone geofence, or TTC | Medium | Add school-zone geofences + child/TTC logic |
| **OR-12** | Incident | **Rash driving detection** | `edge/main.py` `_detect_rash_driving` (`ego_gps_speed_kmh`) | `PARTIALLY IMPLEMENTED` | Unit-tested heuristic with ego speed metadata | Uncalibrated 2D pixel velocity; no homography | Medium | Calibrate perspective/homography scaling |
| **OR-13** | Incident | **Hit-and-run investigation support** | Enum/routing constants only | `NOT IMPLEMENTED` | `HIT_AND_RUN` / `COLLISION` constants only | Zero collision/fleeing detection or clip buffer | Medium | Implement trajectory collision trigger + clip save |
| **OR-14** | Incident | **Offending vehicle tracking + plate OCR + confidence** | `ByteTrackEngine` (IoU fixed) + `edge/ocr/provider.py` | `PARTIALLY IMPLEMENTED` | IoU tracking verified (`6` tests); `paddleocr` made opt-in | `ocr_enabled=False`; no plate bbox detector before OCR | High | Add YOLO plate detector + Indian plate OCR eval |
| **OR-15** | Central / Safety | **Timestamp, GPS & secure central alerts** | `edge/gps/*`, `api/{events,evidence}.py`, `deps.py` | **`VERIFIED COMPLETE` (software; `SIMULATED` GPS caveat)** | `test_evidence_upload` (`7/7`), `test_p1_03` (`7/7`), `test_milestone2_real_ai_e2e` (`1/1`), `test_auth_security` (`17/17`) | Real hardware NMEA/phone GPS + LTE test | High | Field-test physical GPS + cellular upload |
| **OR-16** | Central | **Fleet-wide multi-bus aggregation** | `buses.py`, `verification_service.py`, `edge/main.py` auto-`CLEAR` | **`VERIFIED COMPLETE` (backend/UI/Playwright)** | `test_verification` (`7/7`), Playwright `/fleet` & `/verification`, `test_sprint_f01` | Multi-bus physical deployment | Medium | Run 2+ bus simultaneous test |
| **OR-17** | Central / GIS | **GIS map & road condition mapping** | `road_chunking_service.py` (500m, `206` chunks), `spatial.py`, `map/page.tsx` | **`BLOCKED` (PostGIS runtime; UI/Haversine PASS)** | Playwright `/map` XSS+chunks+heatmap PASS; `postgis.yml` ready (`YAML VALID`) | Local PG `16.16` lacks PostGIS; `postgis.yml` NOT RUN yet | High | Run `postgis.yml` in GitHub Actions / Docker |
| **OR-18** | Central / Traffic | **Congestion heatmaps** | `GET /api/traffic/heatmap`, `/traffic`, `/map` `L.circle` layer | **`VERIFIED COMPLETE` (API + Playwright UI)** | `test_milestone2_real_ai_e2e.py`, `test_sprint_phase_b`, Playwright `/map` heatmap | Live multi-bus congestion calibration | Low | Calibrate heatmap weights on field data |
| **OR-19** | Central | **Infrastructure deficiency identification** | `Issue`, `road_chunking_service.py` (`PCI`, history, manifest), `/analytics` | **`VERIFIED COMPLETE` (backend/UI)** | `test_sprint_phase_b` (`5/5`), `test_p1_04` (`6/7`), Playwright `/analytics` | Upstream real defect models (`OR-03..08`) | High | Connect real `road_damage.pt` outputs |
| **OR-20** | Central / Traffic | **Origin–destination traffic patterns** | `GET /api/analytics/od-matrix`, `/analytics` | `PARTIALLY IMPLEMENTED` | `test_analytics.py` (`3/3`) + Playwright `/analytics` | Telemetry-derived rather than trip/passenger OD | Low | Add trip-level OD aggregation |
| **OR-21** | Central / Traffic | **Route delay estimation** | `GET /api/analytics/route-delays`, `/analytics` | `PARTIALLY IMPLEMENTED` | `test_analytics.py` (`3/3`) + Playwright `/analytics` | Heuristic speed delta vs scheduled GTFS | Low | Integrate GTFS timetable baselines |
| **OR-22** | Central | **Actionable authority insights, alerts & reports** | `insights.py`, `issues.py`, `/authorities`, `notifications.py`, CSV export | **`VERIFIED COMPLETE` (backend/Playwright)** | `test_issue_lifecycle` (`10/10`), `test_notifications_idor` (`3/3`), Playwright `/authorities` & `/admin` | Optional SMTP/FCM push & Render deploy | Low | Add optional push/email delivery |

---

## 10. Presentation vs. Implementation Matrix (`SIHPresentation_SINGULARITY.pptx (1).pdf`)

| Page | Presentation Claim | Actual Codebase Status | Reality / Discrepancy |
|---|---|---|---|
| **P1** | `SIH26124`, Title, `SINGULARITY`, Software, Fitness & Sports, `Team ID -` | `PARTIALLY IMPLEMENTED` | `Team ID` left blank on slide — confirm before final submission |
| **P2 / P7** | Existing bus cameras + GPS → Edge AI → defects/waterlogging/vehicles/congestion → central GIS alerts | `PARTIALLY IMPLEMENTED` | Pipeline + COCO vehicles/persons + GIS/alerts work; `road_damage.pt`, waterlogging, dividers, crossings missing |
| **P3** | **YOLOv11** object detection | **`NOT IMPLEMENTED` (mismatch)** | Code uses **`YOLOv8n`** (`ultralytics`), NOT `YOLOv11` |
| **P3** | ByteTrack, multi-frame validation, evidence, 4G/5G queue, FastAPI/JWT/WS, PostgreSQL, Next.js 16/Leaflet/Recharts | `VERIFIED COMPLETE` (software; IoU tracker fallback) | `byte_tracker` pkg absent (IoU matcher active); Docker CLI absent locally |
| **P3** | PaddleOCR plate reading | `PARTIALLY IMPLEMENTED` | Wrapper exists (`ocr_enabled=False`); `paddleocr` commented out in ML reqs |
| **P3** | 4 departments (`Road Maint.`, `Sanitation`, `Electrical`, `Water`) | `PARTIALLY IMPLEMENTED` | Backend has `ROAD_MAINTENANCE`, `DRAINAGE`, `TRAFFIC_INFRASTRUCTURE`, `TRAFFIC_POLICE`; no `SANITATION` / illegal dumping |
| **P3 / P5** | Multi-bus verification (`RESOLVED`/`REOPENED`) & congestion-weighted repair priority | `VERIFIED COMPLETE` (backend/edge code + tests) | `_compute_repair_priority()` & `verify_nearby_issues()` tested; live field bus validation pending |
| **P4 / P8** | Challenges & Mitigation (augmentation, video stabilization, lightweight models, local queue, encryption) | `PARTIALLY IMPLEMENTED` | **PDF formatting note:** P4 Mitigation box is blank (text sits on P8). `FrameStabilizer`, queue & TLS ready; local disk queue/JPEGs unencrypted; `localStorage` JWT deferred (`BUG-008`) |
| **P5** | Cabin overcrowding detection & Illegal dumping detection | `NOT IMPLEMENTED` | `math.sin` mock gated behind `DEMO_MODE`; 0 dumping model/code/dept |
| **P6** | References (`LSTM & Random Forest`, `Sensors 2024`, `Improved YOLOv8s`, `JCSSR`) | `PLANNED` / reference only | 0 LSTM / Random Forest code; `YOLOv8s` rejected on CPU (`6.7 FPS`) |
| *(Context vs Code)* | Road chunking (`~100m` in Master Context vs `500m` in code vs absent in PDF) | `PARTIALLY IMPLEMENTED` (conflict logged) | **`500m` (`206` Pune chunks)** is active default; `chunk_size_m` configurable. Needs team sign-off (Open Question #1) |

---

## 11–18. Domain-Wise Status Summary

- **11. Frontend:** `VERIFIED COMPLETE` (build/unit/E2E scope) — `20` pages (`22` Next.js routes), `0` TS errors, `23/23` `node --test`, `5/5` Playwright Chromium E2E, DOM-safe Leaflet popups + heatmap + 500m chunks, `16` pre-existing repo ESLint problems (`0` in edited/E2E files). Deferred: `BUG-008` `HttpOnly` JWT cookie, `/command-center` live RTSP feed.
- **12. Backend:** `VERIFIED COMPLETE` (software scope) — `20` API files, `15` services, `151/152` pytest (`1` PostGIS skip), `traffic_service.py` fake `DEFAULT_DISTRIBUTION` eliminated, `X-Request-ID`, bounded `SlidingWindowLimiter`, RBAC/IDOR/edge-key isolation, idempotent atomic ingestion, authenticated binary `/api/evidence`.
- **13. Database & GIS:** `PARTIALLY IMPLEMENTED` / `BLOCKED` (PostGIS runtime) — PG `16.16`, `10` linear Alembic migrations (`a1b2c3d4e5f6` head), `19` domain tables (`road_chunks` persisted w/ `206` 500m Pune chunks), explicit Haversine fallback; **local PG lacks PostGIS binaries**; `.github/workflows/postgis.yml` ready (`NOT RUN`).
- **14. Edge AI:** `PARTIALLY IMPLEMENTED` — `torch==2.16.0` + `torchvision==0.29.2` + `ultralytics==8.4.254` on Apple M4 MPS; `models/yolov8n.pt` live (`260`/`162` dets on MP4s); `FrameStabilizer`, `TemporalValidator`→`EventEngine` fixed, `ByteTrackEngine` IoU fixed, GPS `fixed` checks, binary upload queue, `:8001` MJPEG secured; `edge/tests` **`61/63`** (2 honest missing V2/V3 weight fails).
- **15. Dataset & Model Readiness (AI/ML Experiment Registry — Category #4):**

| Asset / Experiment | Source & License | Splits / Size | Config / Arch | Real Measured Metrics | Status |
|---|---|---|---|---|---|
| **`data/rad_dataset/`** | RAD (`rohitsuresh15`, local `658 MB`) | `1,965` tr (`1,095` empty) / `533` val / `380` test (`162` vids, `0` cross-split leakage) | `6` classes (`1920x1080`), portable `path: .` | `90%+` of `RoadDamages` boxes in bottom 30% (`yc p10=0.73, med=0.87`) | `VERIFIED COMPLETE` (audit) |
| **`models/yolov8n.pt`** | Ultralytics `v8.2.0` (`6.3 MB`, SHA-256 `f59b3d83...`) | COCO pretrained (80 cls) | `YOLOv8n` on MPS | `rad_pothole_dashcam.mp4`: `260` dets (avg `0.613`); `highway_corridor.mp4`: `162` (avg `0.581`) | **`VERIFIED COMPLETE` (vehicles/people)** |
| `smoke_yolov8n_mps` | `rad_dataset` (6-cls) | `1,965` train / `533` val | `1e`, `640px`, `b=8`, MPS (`87.6s`, `2.12 GB`) | Val `mAP@50=0.065`, `RoadDamages=0.0121`, `10.39ms` (`96.2 FPS`) | `EXPERIMENTAL` (smoke) |
| `exp01_yolov8n_rad_640_15e` | `rad_dataset` (6-cls) | `1,965` train / `533` val / `380` test | `15e`, `640px`, `b=8`, MPS (`1207.3s`, `6.18 MB`) | Best ep `8`: Val `P=0.568, R=0.326, F1=0.414, mAP@50=0.2112` (Test `0.1892`); `RoadDamages` Val `0.0813` / Test `0.0494` | `EXPERIMENTAL` (not promoted) |
| `exp02_rad_roaddamages_1cls` | `rad_dataset` (1-cls 2:1 bal.) | `495` train / `533` val / `380` test | `25e`, `640px`, `b=8`, MPS (`652.8s`, `6.18 MB`) | Best ep `20`: Val `P=0.227, R=0.120, F1=0.157, mAP@50=0.0863`; Test `0.0687`; `0` MP4 hits `>=0.50` | `EXPERIMENTAL` (**NOT promoted**) |
| **`RDD2022` (`CRDDC'2022`) — India Subset** | Figshare `10.6084/m9.figshare.21431547.v1` (**approved `2026-12-23` under `CC BY 4.0`**; Figshare API v2 `license: null`; upstream `sekilab/RoadDamageDetector` `CC BY-SA 4.0` → **stricter `CC BY-SA 4.0` policy adopted**) | Archive `13,264,172,619` B (MD5 `b62bd51d...` exact match); India `7,706` labeled (`720×720`, `5,392`/`1,157`/`1,157` split) + `1,959` unlabeled official test | VOC `.xml` → YOLO `.txt` (`6,831` valid boxes: `D00=1,555`, `D10=68`, `D20=2,021`, `D40=3,187`; `1,372` non-target skipped; `4,483` background; `0` corrupt/invalid/leaks) | 3-class derived datasets built (`D00/D20/D40`, `D10` excl. only in copies); 1-epoch smoke checks passed below ([RDD2022_PREPARATION_REPORT.md](./reports/RDD2022_PREPARATION_REPORT.md)) | **`VERIFIED COMPLETE` (dataset prepared)** |
| `smoke_rdd2022_full_3cls_640_1e` | `data/rdd2022_exp_full_3cls/` (`D00/D20/D40`) | `5,392` tr / `1,157` val (`1,057` boxes) | `1e`, `640px`, `b=8`, MPS (`194.4s`, `6.20 MB`) | Sanity only: `P=0.0539, R=0.0589, F1=0.0563, mAP@50=0.0320, mAP@50-95=0.0082`, finite losses | `EXPERIMENTAL` (smoke PASS; **not promoted**) |
| `rdd2022_full_3cls_640_30e` | `data/rdd2022_exp_full_3cls/` (`D00/D20/D40`) | `5,392` tr / `1,157` val / `1,157` te (`1,009` GT) | `30e`, `640px`, `b=8`, MPS (`5,309.9s`, `6.20 MB`, `e87a50fb...`) | Val `mAP@50=0.3754`; **Test `720×720` `mAP@50=0.3830`, `mAP@50-95=0.1565`, `D00=0.2452`, `D20=0.5491`, `D40=0.3548`, `110.2 FPS`** | `EXPERIMENTAL` (**not promoted**) |
| `rdd2022_roi50_3cls_640_30e` | `data/rdd2022_exp_roi50_3cls/` (`720×360` bottom 50%) | `5,392` tr / `1,157` val / `1,157` te (`1,009` GT mapped) | `30e`, `640px`, `b=8`, MPS (`6,118.7s*`, `6.18 MB`, `8f9792eb...`) | Val `0.4016` (crop); **Test `720×720` mapped `mAP@50=0.3953`, `mAP@50-95=0.1611`, `D00=0.2866`, `D20=0.5266`, `D40=0.3727`, `197.4 FPS`** | `EXPERIMENTAL` (best so far; **not promoted**) |
| Kaggle `road-issues-detection-dataset` | Kaggle (`CC0-1.0`, `~503 MB`) | `9,660` JPGs, 7 folders | **Classification-only (NO bboxes)** | Rejected for YOLO detection | `NOT APPLICABLE` (no bboxes) |
| `V1–V4` MobileNetV3 Classifiers | `models/classification/` | Offline reports only | **0 `.pt` weights on disk** | V4 failed `DAMAGED_ROAD` recall (`49.09% < 65%`) | `BLOCKED` (unwired, no weights) |

- **16. Traffic Intelligence:** `PARTIALLY IMPLEMENTED` (COCO vehicle counting/classification & `/map` heatmap verified; ROI density calibration, OD depth, and GTFS route delays pending).
- **17. Pedestrian Safety:** `PARTIALLY IMPLEMENTED` (`person` detected live; road-zone filter tested; school-child class, school-zone geofences & TTC pending).
- **18. Vehicle Tracking & ANPR:** `PARTIALLY IMPLEMENTED` (IoU persistence/class guard fixed; `byte_tracker` uninstalled; `ocr_enabled=False`; `paddleocr` opt-in; zero plate bbox detector).

---

## 19. Infrastructure & Deployment Status *(Category #6)*

| Service / Config | Status | Verified Details |
|---|---|---|
| Local PostgreSQL `16.16` | `VERIFIED COMPLETE` (non-PostGIS) | Running `127.0.0.1:5432`, `urbansense` @ `a1b2c3d4e5f6`, `urbansense_test` isolated |
| `docker-compose.yml` | `IMPLEMENTED — UNVERIFIED` | Fixed `postgresql+psycopg2://`, `evidence_data` volume, `service_healthy` (`YAML OK`); `edge` still mounts `.env` |
| `Dockerfile.{backend,edge,frontend}` | `BLOCKED` (no Docker CLI) | Static audit OK; `paddleocr` commented out in `edge/requirements-ml.txt` |
| `.github/workflows/ci.yml` | `IMPLEMENTED — UNVERIFIED` | Fixed `ci.yml:62` `postgresql+psycopg2://`; Edge & FE unit steps added; remote run pending |
| `.github/workflows/postgis.yml` | `IMPLEMENTED — UNVERIFIED` | `postgis/postgis:16-3.4`, roundtrip migrations, SRID/GiST/`ST_Distance`/`ST_DWithin`, fail-if-skipped (`YAML OK`, NOT RUN) |
| `render.yaml` | `IMPLEMENTED — UNVERIFIED` | Prod hardened (`DEMO_MODE=false`, `PRODUCTION=true`, `sync: false` secrets); manual dashboard secrets & disk persistence needed |

---

## 20. Testing, Benchmarking & Bug Registry *(Category #5)*

| Suite / Check | Exact Latest Result | Date | Notes |
|---|---|---|---|
| Backend `pytest` (`25` files) | **`151 passed, 1 skipped`** (`60.27s`) | `2026-12-23` | Skip: `live_postgis` (PG `16.16` lacks PostGIS) |
| Edge `pytest` (all `11` files) | **`61 passed, 2 failed`** (`15.15s`) | `2026-12-23` | 2 fails honestly assert `is_available` on missing V2/V3 `.pt` weights |
| Frontend `node --test` (`5` files) | **`23 passed, 0 failed`** | `2026-12-23` | `liveFeed`, `mapSecurity`, `evidenceUrl`, `wsSync`, `sprintUiAndContracts` |
| Frontend Playwright E2E (`app.spec.ts`) | **`5 passed, 0 failed`** (`22.4s`) | `2026-12-23` | Chromium `1260` on `:3002` + `urbansense_test` `:8002` |
| Frontend `tsc --noEmit` / `next build` | **`0` errors / `22/22` routes** | `2026-12-23` | Next.js `16.3.3` standalone |
| Frontend `eslint` | **`0` err on 10 edited + `e2e/`; `16` repo-wide** | `2026-12-23` | Reduced from `52 -> 40 -> 16` |
| Ruff core / Python AST / YAML | **`All checks passed!` / `218/218` / `ALL YAML VALID`** | `2026-12-23` | `scripts/` has pre-existing Ruff debt |

- **Bug Summary (`BUG-001`–`BUG-025`, details in [BUG_AND_ISSUE_TRACKER.md](./BUG_AND_ISSUE_TRACKER.md)):**
  - **Open / Partially Blocked:** `BUG-001` (`road_damage.pt` unpromoted; COCO live), `BUG-007` (static fixed; `docker build` blocked), `BUG-008` (Leaflet XSS fixed; `HttpOnly` JWT deferred), `BUG-009` (code/CI fixed; PostGIS runtime blocked), `BUG-018` (local/alembic fixed; Docker boot blocked), `BUG-019` (core clean; `16` legacy FE lint + `scripts/` Ruff remain).
  - **Fixed & Verified:** `BUG-002`, `BUG-003`, `BUG-004`, `BUG-005` (local/test), `BUG-006`, `BUG-010`, `BUG-011`, `BUG-012`, `BUG-013`, `BUG-014`, `BUG-015`, `BUG-016`, `BUG-017`, `BUG-020`, `BUG-021`, `BUG-022`, `BUG-023`, `BUG-024`, `BUG-025`.
  - **Newly Fixed (`2026-12-23`):** `traffic_service.py` silent `DEFAULT_DISTRIBUTION` fabrication (`21` fake vehicles) & ignored explicit `vehicle_count`; `inference.py`→`dataset.py` training-dep coupling; `edge/requirements-ml.txt` `paddleocr` mismatch.

---

## 21. Existing Tracker Reconciliation (All `30` Files in `project-tracker/` + External Docs)

| File Group | Role | Stale Conflicts / Findings Reconciled | Disposition |
|---|---|---|---|
| `project-tracker/PROJECT_MASTER_TRACKER.md` | **Authoritative master** | Section 4 still cited `138/139`, `51/51`, `0 .pt`, `aa616d0`, `5/22`; **fully reconciled here** | **UPDATED (Single Source of Truth)** |
| `FEATURE_IMPLEMENTATION_TRACKER.md` | `113` feature detail rows | Consistent counts (`61+6+3+32+6+5=113`) | Retained as supporting detail |
| `AI_MODEL_INVENTORY.md` | Model & dataset inventory | Updated through `exp01`/`exp02`, RAD ROI, `RDD2022` | Retained (synced) |
| `API_AND_DATABASE_TRACKER.md` | REST/WS & DB schema log | Updated w/ `postgis.yml` note | Retained (synced) |
| `TESTING_AND_QA_TRACKER.md` | QA test ledger | `QA-STAT-04` (`2026-12-18`: `0 weight files`) superseded by `yolov8n.pt` + 3 exp ckpts | Retained (`QA-ED-03`, `QA-DEP-01/02` synced) |
| `BUG_AND_ISSUE_TRACKER.md` | `BUG-001`–`BUG-025` | `BUG-001` & `BUG-007` synced | Retained |
| `CHANGELOG.md` | Chronological log | Up to `CHG-2026-12-23-06` | Retained (append-only) |
| `RELEASE_READINESS.md` | Go/No-Go gate table | Verdict: **NO-GO** (road_damage, PostGIS, Docker, HW) | Retained (synced) |
| `TECHNOLOGY_STACK_INVENTORY.md` | Library audit | **STALE snapshot** (lists `node_modules missing`, `torch` absent, `9` migrations, `0` upload routes) | Preserved as baseline; superseded by Section 6 above |
| `ARCHITECTURE_DECISIONS.md` | ADRs `ADR-001`–`ADR-009` | Valid; `ADR-004` (`500m` vs `100m`) awaits confirmation | Retained |
| `IMPLEMENTATION_ROADMAP.md` | P0–P3 task roadmap | Valid; `TASK-P1-01` partial (COCO done, `road_damage.pt` open) | Retained |
| `MASTER_EXECUTION_SPRINT.md`, `MASTER_EXECUTION_FINAL_REPORT.md` | Current sprint journal & report | Synced `2026-12-23` (`151/152`, `61/63`, `6/22`) | Retained |
| `SINGULARITY_MASTER_EXECUTION_FINAL_REPORT.md` | Older Phase A–H snapshot (`144/54/22` @ `4bd22ea`) | Historical only — superseded | Preserved untouched |
| `project-tracker/reports/TASK_*.md` (`16` files) | Point-in-time task reports | Historical evidence only — **do NOT edit** | Preserved untouched |
| `doc/{CURRENT_STATE,FINAL_IMPLEMENTATION_PLAN,ARCHITECTURE,API_FRONTEND_CONTRACT_AUDIT,SIH_COMPLETE_TECHNICAL_AUDIT_REPORT,SINGULARITY_SIH_COMPLETE_GAP_ANALYSIS}.md` | Legacy docs & `2026-08-27` / `2026-12-18` audits | `CURRENT_STATE.md` lists already-fixed P0 bugs (`B1–B8`); `README.md` still says `MODEL_MODE=mock` | Preserved untouched; live status lives here |
| `models/classification/**/*.md/.json` & `benchmarks/reports/*.json` | Model research reports | `benchmarks/reports/evaluation_report.json` uses **synthetic `InferenceResult`s** (`100%` fake metric — never cite!) | Preserved with honest caveat |

---

## 22–25. Task Summary Buckets

- **22. Completed & Verified (`VERIFIED COMPLETE`):** `TASK-P0-01..05`, `TASK-P1-02`, `TASK-P1-03`, `TASK-P1-05` (core WS/MJPEG/FE sync), `TASK-P2-04` (backend+Edge unit), `TASK-P2-05`, `TASK-P3-02`, Playwright E2E (`5/5`), real COCO M2 E2E (`1/1`), `traffic_service.py` truthfulness fix, `inference.py` decoupling, `paddleocr` opt-in, `rad_data.yaml`/`rad_train.py` portability, `exp01`/`exp02` controlled runs.
- **23. In-Progress / Unverified (`IMPLEMENTED — UNVERIFIED`):** `.github/workflows/postgis.yml` (YAML valid, awaits GH run), `docker-compose.yml` hardening (YAML valid, awaits Docker), `FE-FRONT-006/017/020/022` deep browser walkthroughs, `render.yaml` prod deploy.
- **24. Pending (`PLANNED` / `NOT IMPLEMENTED`):** Lower-road ROI or full-frame `road_damage.pt` training on prepared `data/rdd2022_processed/rdd2022_india.yaml` (**awaiting explicit training approval**), `OR-05` dividers, `OR-06` zebra crossings, `OR-07` signboards, `OR-08` waterlogging, `OR-13` hit-and-run, `OR-14` plate bbox detector + OCR eval, `OR-20/21` depth, cabin overcrowding, illegal dumping, `BUG-008` `HttpOnly` JWT cookies, `16` legacy ESLint + `scripts/` Ruff cleanup.
- **25. Blocked (`BLOCKED`):** `BUG-001` (`road_damage.pt` quality + V2/V3 `.pt` weights), `BUG-007` (Docker CLI absent), `BUG-009` (PG `16.16` lacks PostGIS binaries), physical bus RTSP cameras + NMEA GPS hardware.

---

## 26. Critical Gaps (Consolidated 17-Domain View)

1. **Road-damage detection (`OR-03/04`, Critical):** No promoted `models/road_damage.pt`; `exp02` Test `mAP@50=0.0687`.
2. **Missing SIH classes (`OR-05/06/07/08/13`, High/Med):** Zero models/datasets for dividers, zebra crossings, waterlogging, missing signs, hit-and-run.
3. **ANPR (`OR-14`, High):** No plate bbox detector; OCR disabled by default.
4. **Live PostGIS (`OR-17`, High):** Workflow written (`postgis.yml`), not yet executed on PostGIS host.
5. **Docker build & prod deploy (High):** No container runtime locally; Render secrets/storage manual.
6. **Security debt (Med):** `localStorage` JWT (`BUG-008`), `edge` `.env` scope in `docker-compose.yml`, unencrypted local disk queue/JPEGs.
7. **Hardware proof (High):** No live bus RTSP camera, NMEA GPS, or cellular upload field test.
8. **PPT vs Code honesty (Med):** Slide 3 `YOLOv11` vs `YOLOv8n`; Slide 6 `LSTM/RF` absent; Slide 5 overcrowding/dumping absent; `Team ID` blank.

---

## 27. Development Roadmap & Milestones *(Category #7 — Deadlines `TBD`)*

| Milestone | Scope | Target Date | Status | Critical-Path Dependency |
|---|---|---|---|---|
| **M1 — Real AI Inference (Vehicles + Road Damage)** | COCO `yolov8n.pt` live (done) + `RDD2022` India prep + ROI `road_damage.pt` (`mAP@50 >= 0.50`) | `TBD` | `PARTIALLY IMPLEMENTED` | Download `RDD2022` → approve training |
| **M2 — Complete Operational Pipeline** | Local MP4 COCO E2E + synthetic defect lifecycle (done); real-defect E2E pending M1 | `TBD` | `PARTIALLY IMPLEMENTED` | M1 `road_damage.pt` |
| **M3 — Deployment & PostGIS Reliability** | Run `postgis.yml` in GH Actions; build Docker images; Render staging deploy | `TBD` | `BLOCKED` | Commit/push `postgis.yml`; Docker host |
| **M4 — Official SIH26124 Coverage** | Close/scope `OR-05..08`, `OR-11..14`, `OR-20/21` + fix PPT claims | `TBD` | `PARTIALLY IMPLEMENTED` | M1 + dataset curation |
| **M5 — Live Demo & Pilot Readiness** | Field phone/RTSP camera + GPS run, judge demo dry-run, final deck alignment | `TBD` | `PLANNED` | M1–M3 + hardware |

---

## 28. Key Dependencies

- `OR-03/04` & real-defect M2 E2E → `RDD2022` India subset → lower-road ROI training approval → `models/road_damage.pt`.
- `OR-17` live PostGIS → Git push of `.github/workflows/postgis.yml` (or Docker/PG@18+ host).
- `BUG-007` real container builds → Docker Desktop / Colima / GitHub Actions Docker job.
- `OR-14` ANPR → license plate bbox detector → enable `paddleocr` / `easyocr` benchmark.

---

## 29. Risk Register

| Risk ID | Risk | Severity | Likelihood | Mitigation |
|---|---|---|---|---|
| **RSK-01** | SIH judges test live pothole detection on unseen dashcam video and get 0 hits | **CRITICAL** | High (today) | Do NOT fake/promote `exp02`; acquire `RDD2022` India + ROI-crop training |
| **RSK-02** | Judge asks about `YOLOv11`, `LSTM/RF`, cabin overcrowding, or illegal dumping on PPT | **HIGH** | High | Update PPT or state clearly what is implemented (`YOLOv8n`) vs roadmap |
| **RSK-03** | PostGIS migration fails subtly on real `postgis/postgis:16-3.4` | **HIGH** | Medium | Execute `.github/workflows/postgis.yml` immediately after push |
| **RSK-04** | Render free-tier ephemeral disk loses `/data/evidence` JPEGs on redeploy | **HIGH** | High | Attach persistent disk / object storage before production demo |
| **RSK-05** | `localStorage` JWT XSS exposure if new sink introduced | **MEDIUM** | Low | DOM-safe popups enforced; plan `HttpOnly` cookie + CSRF redesign |
| **RSK-06** | `edge` container in `docker-compose.yml` receives `SECRET_KEY`/`DATABASE_URL` via `.env` | **MEDIUM** | Medium | Replace broad `env_file: .env` with explicit scoped `EDGE_*` env vars |

---

## 30. Decisions, Daily Dev History & Git Tracking *(Categories #2, #3, #9)*

- **Authoritative ADRs:** See [ARCHITECTURE_DECISIONS.md](./ARCHITECTURE_DECISIONS.md) (`ADR-001`–`ADR-009`).
- **Git Snapshot (`2026-12-24`):** Branch `main` @ `986b053` (`47` commits; synced `0/0` with `origin/main`). Uncommitted local work: `backend/app/services/traffic_service.py`, `4` updated backend tests + new `test_milestone2_real_ai_e2e.py`, `.github/workflows/{ci.yml,postgis.yml}`, `docker-compose.yml`, `edge/requirements-ml.txt`, `models/classification/src/inference.py`, `models/training/rad_train.py`, `data/rad_dataset/rad_data.yaml`, `data/rad_dataset/*/labels.cache`, tracker docs, and user-owned PDF rename.
- **Dated Development History (append-only full detail in [CHANGELOG.md](./CHANGELOG.md)):**
  - `2026-12-18`–`2026-12-22`: P0 security/RBAC/prod-auth/XSS/live-fix/temporal-tracking/reliability + P1 evidence upload, idempotency, PostGIS migrations, WS/MJPEG security (`8ed7324` → `4bd22ea`).
  - `2026-12-23` (`aa616d0` → `986b053`): Deep Sprint Phases A–H, Playwright `5/5`, ESLint `52 → 16`, tracker mock/sim reconciliation, M4 MPS stack (`torch==2.16.0`, `ultralytics==8.4.254`), `models/yolov8n.pt` live, `exp01`/`exp02` RAD runs, `test_milestone2_real_ai_e2e.py`, `traffic_service.py` truthfulness fix, `postgis.yml`, Compose hardening, `paddleocr`/`inference.py` decoupling.
  - `2026-12-24`: Full source/PDF/tracker reconciliation audit & consolidation into this authoritative `PROJECT_MASTER_TRACKER.md`.
  - `2026-12-24` *(Post-Audit RDD2022 Acquisition)*: Downloaded approved full `13,264,172,619`-byte `RDD2022_released_through_CRDDC2022.zip` (resumable 64 MiB chunked script `scripts/download_rdd2022_resumable.py`, exact MD5 match `b62bd51d2ffcfaa76c60f234f0cc2bb3`), extracted nested `India.zip` (`17,371` files), prepared & audited India-only YOLO subset via `scripts/prepare_rdd2022_india.py` (`7,706` labeled `720×720` imgs, `6,831` valid boxes, `0` corrupt/invalid/leaks, `5,392`/`1,157`/`1,157` stratified split via SHA-256 + `dHash≤4` + `64×64 MAE≤8.0`, `1,959` unlabeled official test kept separate), recorded `CC BY 4.0` / `CC BY-SA 4.0` licensing policy, generated [RDD2022_PREPARATION_REPORT.md](./reports/RDD2022_PREPARATION_REPORT.md) & [RDD2022_LICENSING_RECORD.md](./reports/RDD2022_LICENSING_RECORD.md). **Stopped before model training pending explicit approval.**
  - `2026-12-24` *(RDD2022 3-Class Smoke Checks)*: Added `data/rdd2022_raw/`, `data/rdd2022_processed/`, and `data/rdd2022_exp_*/` to `.gitignore`; built paired 3-class (`D00`, `D20`, `D40`; `D10` excluded only in derived copies) datasets via `scripts/build_rdd2022_3cls_experiments.py` (`full` `720×720` + `roi50` `720×360`); executed two 1-epoch Apple M4 MPS smoke checks via `scripts/run_rdd2022_smoke.py` (`smoke_rdd2022_full_3cls_640_1e`: `194.4s`, `mAP@50=0.0320`; `smoke_rdd2022_roi50_3cls_640_1e`: `174.6s`, `mAP@50=0.0500`, `19` val boxes above `y=360` excluded; finite losses & checkpoints OK on both). Wrote [RDD2022_SMOKE_CHECK_REPORT.md](./reports/RDD2022_SMOKE_CHECK_REPORT.md). **Stopped at mandatory training gate before 30-epoch runs.**
  - `2026-12-24` *(RDD2022 30-Epoch Comparative Experiments)*: Executed both approved 30-epoch YOLOv8n runs sequentially on Apple M4 MPS via `scripts/run_rdd2022_experiment.py` (`rdd2022_full_3cls_640_30e`: `30/30`, `5,309.9s`, `best_ep=30`, `Val mAP@50=0.3754`; `rdd2022_roi50_3cls_640_30e`: `30/30`, `6,118.7s`, `best_ep=30`, `Val mAP@50=0.4016` cropped) and unified held-out `720×720` test evaluation (`1,157` imgs, `1,009` GT boxes, ROI mapped `+360 px`) via `scripts/evaluate_rdd2022_30e_test.py`: **ROI-50% led overall (`mAP@50=0.3953` vs `0.3830`, `D40=0.3727` vs `0.3548` [`5.4×` RAD `exp02`], `D00=0.2866` vs `0.2452`, `197.4` vs `110.2 FPS`)**, Full-Frame led `D20` (`0.5491` vs `0.5266`). Wrote [RDD2022_30E_COMPARATIVE_EVALUATION.md](./reports/RDD2022_30E_COMPARATIVE_EVALUATION.md). **`models/road_damage.pt` NOT promoted pending review.**
  - `2026-12-24` *(RDD2022 Real-World MP4 Qualitative Validation)*: Verified SHA-256 of both 30e checkpoints and ran identical `conf=0.25, iou=0.50, imgsz=640` MPS inference on `1,595` frames across 4 local MP4s via `scripts/eval_rdd2022_real_videos.py`. Visually inspected side-by-side frames: both detected real Bengaluru pothole (`rad_pothole_dashcam f=6`, `D40 0.52` vs RAD `exp02` `0` hits), ROI-50% tracked close-up pothole `97.1%` of frames (`vs 20.6%` Full) at `150–244 FPS` (`vs 95–160 FPS`) but missed upper pothole (`y<h/2`); single-frame motorcycle/cabin-floor FPs had `0%` persistence (filterable by `TemporalValidator`). Noted `bad_road_15min` `f=1800–2099` is interior cabin. Wrote [RDD2022_REAL_VIDEO_EVALUATION.md](./reports/RDD2022_REAL_VIDEO_EVALUATION.md). **No weights promoted.**
  - `2026-12-24` *(ROI Coverage & Real `TemporalValidator` Eval)*: Formally excluded `bad_road_15min.mp4` (12/12 full-video grid frames confirmed interior cabin/driver view), evaluating strictly the `3` genuine exterior videos (`1,295` frames) across `Full`, `ROI-50%`, `ROI-60% (roi50_pt*)`, and `ROI-60% (full_pt*)` through **real production `ByteTrackEngine` + `TemporalValidator(5, 15, 3.0s)`** (plus diagnostic `3/5`) via `scripts/eval_rdd2022_roi_coverage_temporal.py`. Found: (1) **prod `(5/15)` dropped real Bengaluru potholes at 12 FPS** (`full=0, roi50=0, roi60_roiwt=0` vs diagnostic `3/5` confirming `2/5/3` with `0` corridor FPs); (2) **unretrained ROI-60% collapsed on close-up potholes** (`331 → 26 → 0`); (3) **nested `IoS≥0.70` boxes on ROI weights only** (`0` on `full_pt`). Wrote [RDD2022_ROI_COVERAGE_TEMPORAL_VALIDATION.md](./reports/RDD2022_ROI_COVERAGE_TEMPORAL_VALIDATION.md). **Zero promotion, training, or prod config edits.**
  - `2026-12-24` *(Edge AI Reliability — Opt-In FPS-Aware `TemporalValidator` & IoS Suppression)*: Implemented backward-compatible `mode="time_aware"` (`min_track_age_seconds=0.40`, discontinuity/clock-reset & `timestamp=0.0` fixes, `disappearance_gaps`) in `edge/validation/temporal_validator.py`, isolated `ContainmentSuppressor` (`IoS=0.70, IoU=0.65`, class-scoped deterministic ranking) in `edge/validation/containment_suppressor.py`, and opt-in defaults in `edge/config/settings.py` (**`edge/main.py` untouched; prod defaults preserved**). Tests: `30/30` targeted (`18` new + `12` P0-05) & **`79/81` Edge suite** (only 2 pre-existing missing V2/V3 `.pt` fails). Real-video regression (`1,295` exterior frames): `time_aware_5_040s_ios` kept `min_consecutive=5`, recovered real `12 FPS` potholes (`full: 0→2`, `roi50: 0→1`), suppressed real nested ROI boxes (`44→43`, `331→330`), kept `0` corridor FPs, `< 2.5 µs/frame` overhead. Wrote [EDGE_TEMPORAL_VALIDATION_IMPROVEMENT.md](./reports/EDGE_TEMPORAL_VALIDATION_IMPROVEMENT.md).
  - `2026-12-24` *(Edge Phase 2 — Experimental Pipeline Integration)*: Wired opt-in `temporal_validator_mode` & `nested_suppression_enabled` (pre-tracking, defects only) + optional `frame_timestamp` kwarg + additive event metadata + Pydantic `@model_validator` into `edge/main.py` & `edge/config/settings.py` (**legacy prod defaults unchanged**). Edge suite: **`88/90` pass** (`9/9` new integration tests; 2 fails proven missing V2/V3 `.pt` files). 4-way A/B test (`1,295` exterior frames) confirmed `time_aware` + IoS overhead `< 5 µs/frame` and **uncovered #1 downstream blocker: `ConfidenceFusionEngine` (`track_age_frames/30.0`, threshold `60.0`) rejected ALL `24/24` real-video runs (`top fused_score = 58.77` on real Bengaluru `0.67` pothole)**. Wrote [EDGE_EXPERIMENTAL_PIPELINE_INTEGRATION.md](./reports/EDGE_EXPERIMENTAL_PIPELINE_INTEGRATION.md).
  - `2026-12-24` *(Edge Phase 3 — Opt-In Time-Aware `ConfidenceFusionEngine`)*: Added `consecutive_duration_seconds` to `TemporalValidator`, implemented opt-in `mode="time_aware"` (saturation `1.0s / 0.333s` matching `30 FPS` legacy; clean frame fallback; fixed `NaN→1.0` clamp bug; `calculate_breakdown()`) in `edge/validation/confidence_fusion.py`, added validated opt-in settings (`legacy_frames` default, `60/80` unchanged), and wired into `edge/main.py`. Edge suite: **`100/102` pass** (`12/12` new Phase 3 tests incl. 4-way matrix; 2 pre-existing missing V2/V3 `.pt`). Real-video A/B (**no threshold lowering**): `time_tv__time_fusion` cleanly accepted genuine `12 FPS` potholes (`full`: `58.77→69.10 HUMAN_REVIEW`, `roi50`: `52.34→62.67 HUMAN_REVIEW`) with **`0` corridor FPs** (`1.1–3.3 µs/f`). Decision: **Experimental integration successful; further calibration data required.** Wrote [EDGE_CONFIDENCE_FUSION_PHASE3.md](./reports/EDGE_CONFIDENCE_FUSION_PHASE3.md).

### Weekly Summary Template *(Category #10)*
- **Period:** `2026-12-18` → `2026-12-24`
- **SIH Software/COCO Verified:** `0/22` → **`6/22` (`27.3%`)** | **Strict ML+HW:** `0/22` (`0.0%`)
- **Automated Checks:** Backend `151/152` (1 skip), Edge `61/63` (2 missing-wt), FE unit `23/23`, Playwright `5/5`, AST `218/218`.
- **Top Blockers:** `RDD2022` acquisition/ROI training, `postgis.yml` GH Actions run, Docker CLI, live hardware.

---

## 31. SIH Demonstration Readiness *(Category #8)*

| Demo Step | Real vs. Mock / Simulated | Procedure | Evidence | Readiness |
|---|---|---|---|---|
| 1. Auth & RBAC (`/login`, `/admin`, `/authorities`) | **REAL** (JWT + Postgres) | Log in `ADMIN`, `AUTHORITY`, `VIEWER` | Playwright `5/5` + `test_auth_security` (`17/17`) | **READY** |
| 2. Vehicle/Person Video AI (`models/yolov8n.pt`) | **REAL pretrained COCO** (local MP4, not live bus) | Run `FrameInferenceEngine` on `rad_pothole_dashcam.mp4` | `test_milestone2_real_ai_e2e.py` (`260` dets) | **READY** *(label as recorded MP4 + COCO)* |
| 3. Live Pothole / Defect Detection | **NOT READY** (`exp02` too weak) | Pending `RDD2022` training | `models/runs/exp02/` (`0` hits `>=0.50`) | **BLOCKED** |
| 4. GPS + 500m Road Chunk Mapping & Heatmap (`/map`) | **REAL DB/API** (Haversine; `SIMULATED` GPS) | Open `/map`, toggle `Congestion Heatmap` & `500m Road Chunks` | Playwright `/map` XSS+layers PASS | **READY** *(disclose Haversine + sim GPS)* |
| 5. Evidence Upload, Issue Lifecycle & 3-Bus Consensus | **REAL backend/DB** (synthetic detections in `F01`) | `/issues` thumbnails → `/authorities` assign → `/verification` 3× `CLEAR` | `test_evidence_upload` (`7/7`), `test_sprint_f01` (`1/1`) | **READY** *(disclose synthetic trigger)* |
| 6. Analytics, Fleet & Diagnostics (`/analytics`, `/traffic`, `/fleet`, `/system`) | **REAL backend/DB** (`DEGRADED` AI honest badge) | Navigate dashboard views | Playwright E2E + `test_sprint_phase_b` | **READY** |

---

## 32. Next Recommended Actions (Dependency Order)

1. **Commit & push verified uncommitted work** *(excluding user's PDF rename & `labels.cache`)* once approved → triggers `.github/workflows/ci.yml` + `.github/workflows/postgis.yml` live against `postgis/postgis:16-3.4`.
2. **Obtain explicit training approval for prepared `RDD2022` India subset** (`data/rdd2022_processed/rdd2022_india.yaml`, `5,392`/`1,157`/`1,157` split, `6,831` boxes) — note `D10` rarity (`68` boxes) and vertical box distribution (`98.43%` in bottom 50%) before selecting full-frame vs lower-road ROI & image size (`640`/`720`). *(Also recommend adding `data/rdd2022_raw/` & `data/rdd2022_processed/` to `.gitignore` before any Git commit.)*
3. **Train lower-road ROI `road_damage.pt`** (after approval) on Apple M4 MPS → validate against `mAP@50 >= 0.50` + real MP4s → promote only if justified.
4. **Update presentation (`Team ID`, `YOLOv8n` vs `YOLOv11`, P4 mitigation layout, scope extra features)** to align 100% with verified implementation.
5. **Provision Docker runtime (optional local Colima/Docker Desktop)** to run live `docker compose build` + `up`.
6. **Add missing SIH detectors** (`OR-05..08`, `OR-13`, `OR-14` plate bbox detector + OCR eval).

---

## 33. Open Questions Requiring Team Confirmation

1. **Road Chunk Granularity (`ADR-004`):** Confirm whether the authoritative spec is **`500m`** (currently implemented & tested, `206` Pune chunks) or **`~100m`** (earlier `MASTER-PROJECT-CONTEXT.txt` draft). PDF mentions neither.
2. **Official Team ID & Roster:** Provide the SIH Team ID (blank on Page 1) and team member names/roles for Section 1.1.
3. **Deadlines & Demo Date:** Provide target milestone dates for Section 27 (currently `TBD`).
4. **Presentation Alignment:** Will Slide 3 (`YOLOv11`) and Slide 6 (`LSTM & Random Forest`) be updated to match `YOLOv8n` + `MobileNetV3`, or do you want to implement those separately?
5. **Next Edge / AI Phase Decision** *(Phase 3 opt-in time-aware `ConfidenceFusionEngine` verified `2026-12-24`, `100/102` Edge pass)*: Review [EDGE_CONFIDENCE_FUSION_PHASE3.md](./reports/EDGE_CONFIDENCE_FUSION_PHASE3.md) — real `12 FPS` potholes now clear `60.0` (`69.10`/`62.67 HUMAN_REVIEW`) w/ `0` corridor FPs without lowering thresholds. Next options: (a) train dedicated `ROI-60%` / `60–80e` RDD2022 model (`mAP@50 ≥ 0.50`), (b) collect labeled multi-condition exterior bus event video for statistical fusion calibration, or (c) run live GitHub Actions `postgis.yml` after commit/push approval.
6. **Git Commit/Push:** Authorize committing & pushing current uncommitted changes so `.github/workflows/postgis.yml` executes live in GitHub Actions.
