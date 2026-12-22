# SINGULARITY — COMPLETE SIH 2026 COMPLIANCE & WEBSITE IMPLEMENTATION GAP ANALYSIS

**Project:** UrbanSense AI — AI-Powered Mobile Urban Intelligence Platform Using Public Transport Fleet  
**Problem Statement ID:** SIH26124 (Bharat Electronics Limited — Software)  
**Team:** SINGULARITY  
**Primary Reference Sources:**  
- `doc/Problem-Statement-Title-AI-Powered-Mobile-Urban-Intelligence-Platform-Using-Publ.txt`  
- `doc/SIHPresentation_SINGULARITY.pptx (1).pdf` (8 slides)  
- `doc/SINGULARITY-–-MASTER-PROJECT-CONTEXT.txt`  
- `README.md`, `doc/ARCHITECTURE.md`, `doc/CURRENT_STATE.md`, `doc/FINAL_IMPLEMENTATION_PLAN.md`, `API_FRONTEND_CONTRACT_AUDIT.md`  
**Audit Date:** 2026-12-18  
**Audit Mode:** Strictly non-destructive, read-only inspection of source code, schemas, configs, models, and static checks.

---

## 1. Executive Summary

Team SINGULARITY has built a substantial three-tier prototype (**Next.js 16 + FastAPI + PostgreSQL + Edge Python pipeline**) covering fleet management, spatial clustering, issue lifecycle management, multi-bus verification, 500m road chunking, and analytics. However, comparing the repository **strictly against the official SIH26124 problem statement** and **our 8-slide SIH presentation** reveals major gaps between what is claimed/visualized and what actually executes end-to-end:

1. **Zero Trained Model Weights & Disconnected Classifiers:** A recursive scan of the repository found **0 model weight files** (`.pt`, `.pth`, `.onnx`, `.engine`, `.weights`, `.h5`, `.tflite`, `.bin`). `edge/main.py` backs off every 30s when `yolov8n.pt` / `road_damage.pt` are absent, and `edge/docker-entrypoint.sh` exits with code 1. The V2/V3/V4 road-issue classifiers (`edge/inference/issue_classifier*.py`) are not imported or called in `edge/main.py`, and V4 remains `EXPERIMENTAL` after failing its own `DAMAGED_ROAD` recall gate (`49.09% < 65%`).
2. **Broken Edge Detection-to-Event Pipeline:** `TemporalValidator` emits each confirmed `track_id` **once** (`cand.is_confirmed = True`), and `edge/main.py:502` passes that single emission into `EventEngine.process_detection()`, which requires `min_observations = 2` within `3.0s`. Single confirmed defect tracks are therefore dropped before becoming events. `ByteTrack` is also uninstalled (`# bytetrack` in `edge/requirements-ml.txt:16`), and its `_absorb_bytetrack()` bridge resets `bt_map = {}` every frame.
3. **Missing Core SIH26124 Hazard & Incident Models:** **Waterlogging**, **missing road dividers**, **missing/damaged zebra crossings**, **hit-and-run**, and **collision** detection have **zero AI models, classes, or detection logic** in `edge/` (they exist only as dictionary keys in backend `DEPARTMENT_ROUTING` / `DEFICIENCY_CATEGORIES` / `INCIDENT_TYPES`).
4. **PPT Claims Missing from Codebase:** Promised presentation features **YOLOv11** (repo references YOLOv8n), **Cabin overcrowding detection** (person-counting threshold model missing; `/api/stream/status` fabricates `inside_passengers` via `math.sin`), **Illegal dumping detection** + **Sanitation department** (completely absent), **Congestion-aware repair prioritization** (absent), **Video stabilization** (absent), and **Edge storage/stream encryption** (absent).
5. **Simulated & Mutating Website Views:** `/command-center` plays 5 hardcoded local MP4s with a static CSS bounding box (`"POTHOLE 0.88 (76.4cm)"`); `/` masks empty API data with `DEFAULT_DEMO_*` and hardcodes `FLEET_STATUS`; and `/live` has a `useEffect` dependency loop (`app/live/page.tsx:333-353`) that auto-creates synthetic `POTHOLE` events in the backend every `1.5s` when opened.
6. **PostGIS Inactive & Critical Security Flaws:** PostGIS migration `3a4b5c6d7e8f` checks `pg_extension` *before* `CREATE EXTENSION IF NOT EXISTS postgis`, and `issue_service.py` never writes or queries `geog` columns. On security, `frontend/lib/api.ts:51` bundles `NEXT_PUBLIC_EDGE_API_KEY` into client JS and sends `X-API-Key` on every request (`deps.py` evaluates it before JWT), `/api/chunks/{id}/dispatch` and `/api/demo/continuous/{start,stop}` have zero authentication, `DEMO_MODE=true` (enabled in `render.yaml`) bypasses JWT as `admin`, and Leaflet popups on `/map` have Stored XSS.

### Separate Completion Snapshot (Strict Part 8 Metrics)

- **Official SIH26124 Requirement Completion:** **0.0% Fully Implemented & Verified** (`0 / 22`), **81.8% Partially Implemented** (`18 / 22`), **18.2% Not Implemented** (`4 / 22`). *(Separate weighted progress estimate: **37.5%** — see Section 18A for methodology.)*
- **PPT Claims Completion:** **14.3% Fully Demonstrated** (`4 / 28`), **53.6% Partially Demonstrated** (`15 / 28`), **3.6% Visually Represented Only** (`1 / 28`), **28.6% Missing** (`8 / 28`).
- **Website Functional Completion (Code & Runtime Audit):** **0.0% Runtime-Verified Fully Functional** (no live server/DB in audit env), **20.0% Code-Complete / Unverified at Runtime** (`5 / 25`), **36.0% Partially Functional** (`9 / 25`), **28.0% Broken by Verified Code Bugs** (`7 / 25`), **16.0% Mocked / Simulated** (`4 / 25`).

---

## 2. Official SIH Problem Statement Analysis

Extracted strictly from `doc/Problem-Statement-Title-AI-Powered-Mobile-Urban-Intelligence-Platform-Using-Publ.txt` (SIH26124, Bharat Electronics Limited, Software). Optional team innovations are excluded from this list.

### Reference List A: Official SIH26124 Requirements (22 Distinct Requirements)

| ID | Category | Official Requirement (Verbatim Basis in PS 26124) |
|---|---|---|
| **OR-01** | Camera & Video | Analyze video streams from multiple bus-mounted cameras covering **front, rear, sides, and passenger cabin** |
| **OR-02** | Edge AI | Edge-AI onboard processing framework minimizing bandwidth through intelligent local video processing |
| **OR-03** | Road Infrastructure | Detect **potholes** |
| **OR-04** | Road Infrastructure | Detect **damaged roads** |
| **OR-05** | Road Infrastructure | Detect **missing road dividers** |
| **OR-06** | Road Infrastructure | Detect **missing or damaged zebra crossings** |
| **OR-07** | Road Infrastructure | Detect **damaged or missing traffic signboards** |
| **OR-08** | Road Infrastructure | Detect **waterlogging** and other road hazards |
| **OR-09** | Traffic Intelligence | **Vehicle detection, classification, and counting** |
| **OR-10** | Traffic Intelligence | **Vehicle density estimation** and **traffic bottleneck / congestion identification** |
| **OR-11** | Pedestrian & Safety | Detect **vulnerable pedestrian situations** such as **school children crossing roads** |
| **OR-12** | Pedestrian & Safety | Detect **rash driving** incidents |
| **OR-13** | Pedestrian & Safety | Detect **hit-and-run** incidents |
| **OR-14** | Pedestrian & Safety | Detect & **track offending vehicle** and extract **registration number (OCR) with confidence score** |
| **OR-15** | Security & Telemetry | Attach **timestamp and GPS location** to alerts/evidence and **securely share alerts** with central command |
| **OR-16** | Central Platform | Aggregate information across the **entire bus fleet** |
| **OR-17** | Central Platform | Visualize events on a **GIS map** and provide **road condition maps** |
| **OR-18** | Central Platform | Generate **traffic congestion heat maps** |
| **OR-19** | Central Platform | **Identify infrastructure deficiencies** |
| **OR-20** | Central Platform | Analyse **origin–destination (OD) traffic patterns** |
| **OR-21** | Central Platform | **Estimate route delays** |
| **OR-22** | Central Platform | Provide **actionable insights**, **authority alerts**, and **incident reports** for proactive road maintenance, traffic management, and public safety |

*(Note: Official metadata on `Problem-Statement-...txt:12` and PPT Slide 1 lists `Theme: Fitness & Sports`, an apparent portal metadata quirk on the SIH problem listing.)*

---

## 3. PPT Analysis — All Eight Slides

Extracted from `doc/SIHPresentation_SINGULARITY.pptx (1).pdf` (all 8 slides visually and textually inspected).

### Slide-by-Slide Extraction

1. **Slide 1 — Title Page:** Problem Statement ID `SIH26124`, Title `AI-Powered Mobile Urban Intelligence Platform Using Public Transport Fleet`, Theme `Fitness & Sports`, PS Category `Software`, Team Name `SINGULARITY` (Team ID blank).
2. **Slide 2 — Idea Title & Solution:**
   - Pipeline: `Existing Bus Cameras -> Edge AI on Bus (real-time video analysis) -> AI Detection (Potholes/damaged roads, Waterlogging, Road infrastructure defects, Vehicle detection & counting, Traffic congestion) -> GPS + Event Data (Location, Timestamp, Bus ID, Detection type, Confidence score) -> Central Urban Intelligence Platform (GIS Dashboard -> Alerts -> Road & Traffic Map)`.
   - 5 uniqueness pillars: Buses as Mobile Sensors, Edge AI (lower bandwidth), AI + GPS + GIS, Fleet-wide Intelligence, Road + Traffic in One Platform.
3. **Slide 3 — Technical Approach:**
   - **Edge Flow:** `Bus Camera + GPS Module -> Edge AI Device -> Frame Extraction -> YOLOv11 (Object Detection) -> ByteTrack (Object Tracking) -> Temporal Validation -> (Invalid -> Discard / Valid -> Evidence Generation [Image + GPS + Severity Score]) -> Event Upload Queue (4G/5G) -> PostgreSQL`.
   - **Backend & Loop:** `FastAPI Backend (WebSocket) -> Real-time Updates (WebSocket) + Dashboard (Next.js) + Analytics (Recharts + Leaflet.js)` and `Issue Management -> Authority Assignment -> Departments (Road Maintenance, Sanitation, Electrical Dept., Water Dept.) -> Repair Action -> Multi-Bus Verification -> Issue Still Exists? (Yes -> Authority Assignment / No -> Issue Resolved)`.
   - **Tech Stack Box:** Frontend (`Next.js 16, React.js, Tailwind CSS, Leaflet.js, Recharts`), Backend (`FastAPI (Python), JWT Authentication, WebSockets`), Database (`PostgreSQL`), AI/ML (`YOLOv11, ByteTrack, PaddleOCR, OpenCV`), Hardware (`Bus-mounted CCTV Camera, GPS Module, 4G/5G Connectivity, Central Cloud Server`), Docker, TypeScript, Git/GitHub.
4. **Slide 4 — Feasibility and Viability:** Technical, Infrastructure, Operational, and Scalability feasibility; 4 challenges (`Weather and Lightning`, `Camera Vibration`, `Network Connectivity`, `False Positives`). **Defect in PDF:** The `MITIGATION STRATEGIES` column box on Slide 4 is completely blank.
5. **Slide 5 — Impact and Benefits:** Improved Road Safety, Faster road defect detection, Unified Platform, Scalable city-wide Monitoring, Real-time Monitoring and Reporting, Better Maintenance Planning (repeat-verified, severity-ranked), **Repair Prioritization** (higher priority for issues causing high traffic congestion), **Cabin overcrowding detection** (cabin camera person-counting threshold in real time), **Illegal dumping detection** (garbage overflow & illegal dumping spots for civic bodies).
6. **Slide 6 — Research and References:** Cites 4 works: Road Defect Detection using **LSTM & Random Forest**, Road Defect Detection using Smartphones (Sensors, 2024), **Improved YOLOv8s** (Scientific Reports, 2024), Road Defect Detection System (JCSSR).
7. **Slide 7 — Smart Bus – Urban Intelligence Platform (numbered `@SIH Idea submission 2`):** Alternate visual workflow diagram (`Bus Cameras + GPS -> Real-Time Video Stream -> Edge AI Analysis -> AI Detection -> GPS + Event Data -> Central Intelligence Platform -> GIS Dashboard -> Automated Alerts -> Authorities / Operations Center`) and the same 5 uniqueness pillars as Slide 2.
8. **Slide 8 — Key Challenges & Mitigation Strategy (unstyled draft slide):** Repeats the 4 challenges (`Weather & lighting variations`, `Camera vibration & false detections`, `Limited edge computing resources`, `Network connectivity & data security`) and specifies 5 mitigations: **Diverse datasets + data augmentation**, **Video stabilization + multi-frame validation**, **Lightweight AI models for edge devices**, **Local storage + auto-sync when online**, **Encryption + confidence thresholds**.

### Reference List B: Features and Technical Claims Presented in PPT (28 Claims)
1. **PPT-01 (S2/S3/S7):** Existing bus camera multi-feed Edge AI video analysis
2. **PPT-02 (S2/S7):** Potholes & damaged road detection
3. **PPT-03 (S2/S7):** Waterlogging detection
4. **PPT-04 (S2/S7):** Road infrastructure defects detection
5. **PPT-05 (S2/S7):** Vehicle detection & counting
6. **PPT-06 (S2/S7):** Traffic congestion detection & insights
7. **PPT-07 (S2/S3/S7):** GPS + Timestamp + Bus ID + Type + Confidence enrichment
8. **PPT-08 (S3):** **YOLOv11** object detection
9. **PPT-09 (S3):** **ByteTrack** object tracking
10. **PPT-10 (S3):** **PaddleOCR** license plate / text extraction
11. **PPT-11 (S3/S8):** Temporal / multi-frame validation (false-positive reduction)
12. **PPT-12 (S3):** Evidence generation (Image + GPS + Severity Score)
13. **PPT-13 (S3/S8):** Event upload queue (4G/5G) with local storage + auto-sync when online
14. **PPT-14 (S3):** FastAPI backend with JWT authentication & WebSockets
15. **PPT-15 (S3):** PostgreSQL persistence
16. **PPT-16 (S3):** Next.js 16 + React + Tailwind + Leaflet.js + Recharts dashboard
17. **PPT-17 (S3):** Issue management & Authority assignment
18. **PPT-18 (S3):** Department routing to **Road Maintenance, Sanitation, Electrical Dept., Water Dept.**
19. **PPT-19 (S3/S5):** Repair action + **Multi-Bus Verification** loop (`Issue Resolved` / reopen)
20. **PPT-20 (S5):** **Repair Prioritization** weighted by traffic congestion impact
21. **PPT-21 (S5):** **Cabin overcrowding detection** (cabin camera person-counting threshold)
22. **PPT-22 (S5):** **Illegal dumping detection** (garbage overflow for civic bodies)
23. **PPT-23 (S5):** Early hazard & pedestrian-risk alerts
24. **PPT-24 (S6):** Research-aligned lightweight models (`Improved YOLOv8s` / `LSTM & Random Forest`)
25. **PPT-25 (S8):** Diverse datasets + data augmentation
26. **PPT-26 (S8):** **Video stabilization** against bus camera vibration
27. **PPT-27 (S8):** **Encryption** for network connectivity & data security
28. **PPT-28 (S3):** Docker containerization & Git/GitHub CI

### Reference List C: Additional Features & Innovations Introduced by Team SINGULARITY
*(Features beyond minimum SIH26124 baseline, from PPT, Master Context, and codebase)*
1. **Road Chunking & Linear Referencing** (proposed as ~100m chunks in `MASTER-PROJECT-CONTEXT.txt:189`; implemented as 500m chunks in `road_chunking_service.py:183`).
2. **Closed-Loop Multi-Bus Post-Repair Verification & Auto-Reopen** (`verification_service.py`, `consensus_engine.py`).
3. **Multi-Stage Edge Validation Fusion** (`RoadSegmenter` ROI overlap + `AreaValidator` + `TemporalValidator` + `ConfidenceFusionEngine`).
4. **Auxiliary Image Classification Lifecycle (V2 / V3 / V4 + Human Review Loop)** (`edge/inference/issue_classifier*.py`, `POST /api/issues/{id}/classification-review`).
5. **Cabin Overcrowding Detection** (PPT Slide 5).
6. **Illegal Dumping / Garbage Overflow Detection** (PPT Slide 5).
7. **Congestion-Weighted Repair Prioritization** (PPT Slide 5).
8. **21-Step Deterministic SIH Judge Demo & Continuous Sensing Simulator** (`api/demo.py`, `/demo`, `scripts/judge_demo.py`).
9. **Immutable Change Audit Trail & Resolution History** (`audit_logs`, `issue_resolutions`, `/audit-logs`).

---

## 4. Existing Website Overview

The Next.js `16.3.3` App Router (`frontend/app/`) renders **20 routes** inside a shared `RootLayout` (`app/layout.tsx:26-65`) that displays `<Sidebar />` and `<TopHeader />` on every route (including `/login`), with **no `middleware.ts`** and **no server-side authentication checks**. Neither `localhost:3000` nor `localhost:8000` was running during inspection, and `frontend/node_modules` is not installed in the workspace.

**Navigation & Pages (`frontend/app/`):**
- **Operations & Monitoring:** `/` (Operations Overview), `/command-center` (Multi-Cam Fleet Command Center), `/live` (Live Dashcam & Auto-Sensing Console), `/fleet` (Fleet Telemetry & Bus Registry), `/map` (GIS Map & 500m Road Chunks).
- **Issue & Verification Workflows:** `/issues` (Defect Registry & Batch Chunk Dispatch), `/issues/[id]` (Defect Detail, Evidence, Lifecycle, V2–V4 Human Review), `/consensus` (Multi-Bus Consensus Pipeline), `/verification` (Multi-Bus Verification Console), `/authorities` (Departmental Dispatch Triage).
- **Safety & Analytics:** `/incidents` (Safety Incident Registry), `/incidents/[id]` (Incident Detail & OCR Frame), `/traffic` (Traffic Congestion Charts), `/analytics` (Road Health, OD Matrix, Delays, Chunks, Classification Summary).
- **Administration & Diagnostics:** `/admin` (User & Role Management), `/audit-logs` (Audit Log Viewer), `/settings` (Runtime Config & Demo Controls), `/system` (Health, Capabilities, Spatial & Model Diagnostics), `/demo` (21-Step SIH Lifecycle Harness), `/login` (Login & Persona Selector).

---

## 5. Complete Website Feature Inventory

*(Table 3 in Section 23 summarizes all 25 website features with API/DB/data/status mapping.)*

- **Database-backed pages with real read/write workflows (code-complete, runtime unverified in this env):** `/login`, `/admin`, `/audit-logs`, `/incidents`, `/incidents/[id]`, `/issues/[id]`, `/verification`, `/consensus`, `/fleet`, `/analytics`, `/authorities`, `/system`, `/settings`, `/demo`.
- **Hybrid / Simulated pages:** `/` (falls back to `DEFAULT_DEMO_*` when empty, hardcodes `FLEET_STATUS` radar), `/command-center` (hardcoded 5 local MP4s + static CSS bbox `"POTHOLE 0.88"`), `/live` (cycles 5 local MP4s, 3 static images, and auto-emits synthetic Pune potholes every `1.5s`).
- **Broken or partially broken integrations:** `/issues` (list API omits `evidence_urls`, `DETECTED`/`CONFIRMED` filter tabs always `0`), `/map` (missing `zoom` dependency in clustering `useEffect`, Stored XSS in popups, no heatmap layer), `NotificationBell` (triggers re-fetch via `/api/events` fallback poller when WS is down; `PATCH /read` lacks ownership check).

---

## 6. Official Requirement Compliance Matrix

*(See Section 23, **Table 1: Official SIH Compliance** for the complete 22-row matrix.)*

---

## 7. PPT vs Website Comparison

*(See Section 23, **Table 2: PPT vs Website** for the complete 28-row slide-by-slide comparison.)*

---

## 8. Frontend Audit

- **Framework & Tooling:** Next.js `16.3.3` (`output: "standalone"`, `next.config.ts:4`), React `19.2.8`, TypeScript `5` (`strict: true`), Tailwind CSS v4, Leaflet `1.9.4`, Recharts `3.10.1`. `react-leaflet` (`^5.0.0` in `package.json:17`) is installed but completely unused.
- **Authentication & Secrets (`frontend/lib/api.ts:2-52, 81-124`):**
  - Stores JWT and user JSON in `localStorage` (`"urbansense_token"`, `"urbansense_user"`).
  - **Critical:** `fetchAPI` (`lib/api.ts:51`) injects `X-API-Key: process.env.NEXT_PUBLIC_EDGE_API_KEY || "urbansense-edge-key-change-me"` on every request (`auth !== false`), exposing the edge device secret in client JS and overriding JWT identity on backend `edge_or_user` routes.
  - On `401` (`lib/api.ts:81-84`), clears `localStorage` without dispatching `"auth-changed"`, leaving `UserProfileChip` stale.
  - `app/login/page.tsx:17-48` and `components/layout/UserProfileChip.tsx:7-12` embed plaintext demo passwords in the client bundle.
- **GIS / Leaflet (`frontend/app/map/page.tsx:88-521`):**
  - Imperative `L.map`, `L.polyline`, `L.divIcon`, `L.circleMarker` render live API routes, buses, events, issues, and 206 road chunks.
  - **Bugs:** `zoom` is missing from the marker-layer `useEffect` dependency array (`:521`), breaking zoom-based re-clustering; every 5s `getBusLocations` poll tears down and recreates all markers/chunks; **no spatial heatmap layer exists on `/map`**; raw HTML string interpolation in popups/tooltips (`:269-481`) creates a **Stored XSS** vulnerability.
- **Evidence Image Path Bug (`frontend/lib/api.ts:5-12`):** `getEvidenceImageUrl("/evidence/...")` rewrites relative paths to `${API_BASE}/evidence/...`, while FastAPI serves static files at `/data/evidence` (`backend/app/__init__.py:152`), causing 404s on `/issues`, `/issues/[id]`, `/incidents/[id]`, and `/verification`.
- **Auto-Mutation Loop (`frontend/app/live/page.tsx:333-353`):** `ingestPotholeEvent` depends on `[sequenceIndex]`, tearing down and restarting `initialTimer` (`1500ms`) after every event and flooding `POST /api/events` every `1.5s`.
- **Error/Loading/Empty States & Styling:** `/analytics`, `/authorities`, `/incidents`, `/map`, `/command-center`, `/live`, and `/` swallow API errors with `.catch(() => {})` or `console.warn`. `components/ui/Card.tsx:87` uses purged dynamic Tailwind class ``via-${color}-500/40``; 8 files use invalid `py-0.2`; 9 explicit `any` usages exist in `map/page.tsx` and `live/page.tsx`.
- **Bloated Assets:** `frontend/public/videos/` holds **127 MB** of local MP4s; `frontend/public/evidence/` contains 40 files where **37 are unreferenced** (`bus_preview.mp4` etc.).

---

## 9. Backend Audit

- **Structure (`backend/app/`):** Clean modular FastAPI (`api/` 17 routers, `services/` 14 modules, `models/` 11 files / 18 tables, `schemas/` 9 files, `core/` 5 files, `websocket/` 2 files). Internal AST cycle scan found **0 circular imports**.
- **Auth & RBAC Gaps:**
  - `POST /api/chunks/{chunk_id}/dispatch` (`api/chunks.py:87-156`) has **no authentication**.
  - `POST /api/demo/continuous/{start,stop}` and `GET /api/demo/status,continuous/status` (`api/demo.py:438-508`) have **no authentication and no `demo_guard`**.
  - `POST /api/demo/step` & `/run` (`api/demo.py:454,470`) omit `demo_guard`.
  - `PATCH /api/issues/{id}` and `POST /api/issues/{id}/assign` (`api/issues.py:262,319`) only require `require_auth`, allowing `VIEWER` users to mutate/assign issues.
  - `PATCH /api/notifications/{id}/read` (`api/notifications.py:38-54`) omits `Notification.user_id == _user.id` (IDOR).
  - `get_current_user()` (`api/deps.py:45-81`) authenticates missing, expired, or forged JWTs as `admin` when `DEMO_MODE=true`.
  - `app/__init__.py:72` seeds default accounts (`admin`, 5 `authority_*`, `viewer1`) on startup even when `PRODUCTION=true` and `DEMO_MODE=false`.
- **Verified Backend Runtime Bugs:**
  1. `ContinuousSensingService` (`services/continuous_sensing.py:173-175`) omits required `evidence_url` in `process_verification()` -> `TypeError` every 5th cycle when open issues exist; `:108` assigns string `"PUNE-BRT-1"` to UUID `Bus.route_id`; `:181` reads non-existent `"detection_result"` key.
  2. `api/chunks.py:125-129` mutates `issue_model.metadata_json` in place without reassignment/`flag_modified`, dropping `work_order_id`, `dispatched_at`, and `chunk_id` on commit.
  3. `api/issues.py:103-105` filters `chunk_id` in Python *after* SQL `.offset().limit()`, breaking pagination and `total`.
  4. `api/events.py:126` & `api/incidents.py:38` crash with HTTP 500 `IntegrityError` on duplicate `event_id`/`incident_id`.
  5. `issue_service.py:127` checks `issue_meta.get("bus")` which is never persisted; `:209-218` has a TOCTOU race on `RS-2026-XXXXXX` ID generation; `:313` passes `UUID` `bus_id` to `notification_service.py:47` (`bus_id: str`).
  6. `api/streaming.py:92-104` (`/camera`) returns HTTP 501 stub; `/status` (`:158`) fabricates `inside_passengers` with `math.sin`; `/fleet` (`:231-352`) returns hardcoded `DEMO_FLEET` when DB counts are 0.
  7. `api/analytics.py:24-60` and `services/insights.py:116-133` compute conflicting `road_health` formulas; `api/chunks.py:101-111` (`TRAFFIC_ENGINEERING`) and `issue_service.py:60-63` (`TRAFFIC_INFRASTRUCTURE`) use conflicting department names.

---

## 10. Edge AI Audit

- **Models & Weights (`models/`, `edge/inference/`):**
  - **0 weight files** exist on disk. `FrameInferenceEngine` (`edge/inference/yoloframe.py:148-169`) enters a 30s backoff loop returning `[]`; `edge/docker-entrypoint.sh:10-20` exits `1`.
  - `models/training/selection_report.json:20-33` shows `yolov8n` RAD training achieved **`precision: 0.0, recall: 0.0, mAP_50: 0.00301`** on `RoadDamages`.
  - V2 (`95.98%` Kaggle, collapsed to `16.44%` recall on RAD Indian dashcams), V3 (`44.41%` distractor FP rate), and V4 (`89.42%` ROI acc, `0.8695` Macro-F1, **failed `DAMAGED_ROAD` recall `49.09% < 65%`** -> `EXPERIMENTAL`) are **not imported or called in `edge/main.py`**.
- **Pipeline Bugs (`edge/main.py`, `edge/tracking/`, `edge/gps/`, `edge/events/`):**
  - **Double-Gating Bug (`edge/main.py:476-506`):** `TemporalValidator` emits each confirmed `track_id` once; `EventEngine.process_detection()` requires `min_observations=2` within `3.0s`, discarding single confirmed defect tracks.
  - **ByteTrack Broken (`edge/tracking/bytetrack_engine.py:160-180, 305-336`):** `bytetrack` is commented out in `requirements-ml.txt:16`; IoU fallback ignores `class_name` on mixed vehicles+defects; `_absorb_bytetrack()` creates a local `bt_map = {}` every frame, breaking track persistence.
  - **Road Segmentation (`edge/main.py:138`):** Hardcodes `enable_seg_model=False`, relying solely on a trapezoid + HSV asphalt heuristic (`road_segmenter.py:83-111`).
  - **Incident & OCR Limits (`edge/main.py:526-619`):** `PEDESTRIAN_RISK` uses `< 100px` 2D distance; `RASH_DRIVING` uses 2D pixel speed spike; `HIT_AND_RUN`/`COLLISION` have zero detection logic; OCR is disabled by default and crops the whole vehicle bbox (no plate detector).
  - **GPS & Evidence Queue:** `PhoneGPSProvider` & `SimulatedGPSProvider` leave `GPSData.fixed=False`, breaking `RouteHistory.recent(only_fixed=True)`; binary evidence `.jpg`/`.webp` files are saved locally (`data/evidence/`) and **never uploaded to the backend**; `upload_queue.mark_failed()` drops exhausted items without appending to `_dead_letters`; `_states` grows unboundedly (`data/events_queue.json` is 595 KB).
  - **Unsecured Stream:** `edge/streaming/server.py` binds `0.0.0.0:8001` with wildcard CORS `*` and zero authentication.

---

## 11. Database and GIS Audit

- **PostgreSQL Schema (`backend/app/models/*`, 18 tables):** Linear 9-revision Alembic chain (`191f9df4f7fe` -> `9b0c1d2e3f4a`), incompatible with SQLite (`postgresql.UUID`, `postgresql.JSONB`, pool settings).
- **Schema Defects:**
  - **Zero `ondelete` cascades** on any foreign key.
  - **Dead tables:** `evidence` and `vehicle_tracks` are never written or queried anywhere in `api/` or `services/`.
  - **Model-migration drift:** `events.track_id` (`Integer` vs `BigInteger`), `gps_points.timestamp` (`String(50)` instead of `DateTime`), `sensing_sessions.bus_id` (`String(64)` with no FK to `buses.id`), duplicate unique indexes (`ix_events_event_id_unique`, `ix_incidents_incident_id_unique`).
  - **Startup Race:** `backend/app/__init__.py:81` runs `Base.metadata.create_all` + `seed_demo_data` in background concurrently with `backend/docker-entrypoint.sh:6` backgrounding `alembic upgrade head`.
- **GIS / PostGIS Reality:**
  - Migration `3a4b5c6d7e8f_postgis_geometry_columns.py:42-51` runs `if not _postgis_installed(bind): return` *before* `CREATE EXTENSION IF NOT EXISTS postgis`—skipping `geog` column and GiST index creation on fresh databases unless `01-postgis.sql` pre-enabled it.
  - Zero ORM models declare `GeoAlchemy2` columns; `issue_service.py:90` reads `use_postgis` and **never uses it**, performing degree-bbox filtering + Python `haversine_meters()`. `geog` columns are never populated on inserts.
  - `GET /api/system/health` (`health.py:199`) queries `SELECT PostGIS_Version()` directly on `db` rather than an isolated connection.

---

## 12. Real-Time Communication Audit

- **Backend WebSockets (`backend/app/websocket/{handlers,manager}.py`):**
  - 4 channels (`/api/ws/events`, `/api/ws/camera/{camera_id}`, `/api/ws/buses`, `/api/ws/notifications`) with **zero authentication**.
  - `ConnectionManager` is single-process in-memory (no Redis pub/sub), lacks `asyncio.Lock` or copy during `broadcast()`, and leaks empty channel keys in `disconnect()`.
  - Double broadcasts on `POST /api/events` (`events.py:210` + `issue_service.py:199,295`) and `POST /api/verification` (broadcasts even on `"deduplicated"`).
  - Conflicting `buses` payload shapes (`api/buses.py:201` sends `{"type": "telemetry", "data": {...}}` vs `continuous_sensing.py:145` flat `{"type": "bus_telemetry", ...}`).
- **Frontend (`frontend/hooks/useWebSocket.ts`):**
  - 15s ping/45s stale watchdog and exponential backoff (`1s..30s` + jitter) are implemented.
  - **Bug (`:124-157`):** Fallback HTTP poller always polls `GET /api/events?limit=20` regardless of channel (`buses`, `notifications`, `events`) and **forces WS `state` to `"live"`** even when disconnected.
  - **Bug (`app/page.tsx:211-213`):** Stats refresh effect triggers on `[messages.length]`, which freezes permanently once the 100-message cap (`useWebSocket.ts:90`) is reached.

---

## 13. Road Chunking Audit

Comparing `doc/SINGULARITY-–-MASTER-PROJECT-CONTEXT.txt:185-202` (~100m segments) against `backend/app/services/road_chunking_service.py:1-426`, `backend/app/api/chunks.py:1-204`, and `frontend/app/map/page.tsx:394-517`:

| Checklist Item | Status & Evidence |
|---|---|
| Road chunking implemented? | **PARTIAL** — Implemented in Python (`RoadChunkService`, `road_chunking_service.py:178-426`), but uses **500m** segments (`chunk_size_m=500.0`, line 183) rather than the proposed **100m** granularity. |
| Road segments generated & persisted? | **PARTIAL (In-Memory Only)** — Generates 206 chunks at import time from hardcoded Pune `CORRIDOR_WAYPOINTS` (`:65-175`); **no `road_chunks` table exists in PostgreSQL/PostGIS**. |
| Unique segment IDs maintained? | **YES (Static)** — Generates deterministic IDs `CHK-FCR-001`, `CHK-KOT-001`, `CHK-STN-001`, `CHK-KAT-001`, `CHK-PCM-001`, `CHK-ARP-001` (`:235`). |
| Events/GPS mapped to segments? | **PARTIAL (Flawed Snapping)** — `issue_service.py:161,224` calls `assign_chunk(lat, lon)`, which snaps **every** coordinate globally to the nearest Pune segment (`min_distance`, `:271-298`) with no max-distance threshold. |
| Multiple bus detections update same segment? | **YES (Indirectly via Issues)** — Multiple bus observations merge into `Issue`s, and `get_all_chunks_with_metrics` aggregates active `Issue`s per chunk (`:300-381`). |
| Road-condition scores & defect frequency calculated? | **YES (Dynamic Heuristic)** — Computes dynamic PCI `100 - (crit*25 + high*15 + med*8 + low*4)` (`:337-338`), status (`EXCELLENT`/`GOOD`/`FAIR`/`POOR`), and `issue_types` counts (`:349-354`). |
| Traffic density, inspection history, maintenance priority? | **MISSING / BROKEN** — **Traffic density** and **last inspection timestamp** are NOT tracked per chunk (`MASTER-PROJECT-CONTEXT.txt:196-197`); maintenance priority is only static PCI severity; `POST /api/chunks/{id}/dispatch` has no auth and loses `work_order_id`/`chunk_id` due to JSONB in-place mutation (`chunks.py:125-129`). |
| Visualized on GIS dashboard? | **YES** — `frontend/app/map/page.tsx:394-517` draws color-coded chunk polylines, defect-count pills, tooltips, and Chunk Manifest modal (affected by Stored XSS in HTML popups). |

---

## 14. Multi-Bus Verification Audit

Audited across `backend/app/services/issue_service.py`, `consensus_engine.py`, `verification_service.py`, and `geo_validation_service.py`:

- **Pre-Repair Multi-Bus Consensus (`consensus_engine.py:40-106`, `issue_service.py:144`):**
  - **Implemented (Code-Complete):** Distinct buses reporting an active issue within `cluster_distance_meters` (`50m`) increment `unique_bus_count`, append to `distinct_buses_observed` JSONB, boost confidence asymptotically (`GeoValidationService.boost_confidence`), and transition `DETECTED` (1 bus) -> `CONFIRMED` (2 buses) -> `HIGH_CONFIDENCE` (3+ buses), writing `AuditLog` entries.
  - **Bug:** Same-bus 30m track merge (`issue_service.py:127`) checks `issue_meta.get("bus")` which is never written.
- **Post-Repair Multi-Bus Verification (`verification_service.py:16-160`):**
  - **Implemented & Unit-Tested (`test_verification.py`):** `POST /api/verification` enforces 30s per-bus dedup (`observation_dedup_window_seconds`), optional `verification_separation_seconds` (`0` default), SQL `COUNT(DISTINCT bus_id)`, auto-resolves at `3` distinct `CLEAR` buses (`RESOLVED_VERIFIED`), and auto-reopens `RESOLVED` issues at `2` distinct `DETECTED` buses (`REOPENED`).
  - **Gaps & Architectural Splits:**
    1. **No Spatial Proximity Validation:** `verification_service.py` accepts `latitude`/`longitude` on `VerificationCreate` and stores them on `VerificationRecord`, **but never verifies that the verifying bus is actually near the `Issue` coordinates** (a bus 50 km away can resolve an issue).
    2. **Unrestricted Pre-Repair Auto-Resolve:** `verification_service.py:111` allows resolving issues still in `OPEN`/`DETECTED`/`ASSIGNED`, not just `PENDING_VERIFICATION`.
    3. **Dead Duplicate Logic:** `MultiBusConsensusEngine.evaluate_post_repair_verification()` (`consensus_engine.py:108-158`) is dead code never called by any endpoint.
    4. **Real-World Edge Triggering Unverified:** Edge (`edge/main.py`) has **no automated `CLEAR` verification reporter**—there is no logic in `edge/main.py` that checks open issues near the bus GPS and emits `POST /api/verification` (`CLEAR`) when no defect is seen!

---

## 15. Additional Innovations Audit

| Innovation | Status | Audit Summary |
|---|---|---|
| **Road Chunking (500m vs 100m)** | **PARTIALLY IMPLEMENTED** | 206 hardcoded Pune chunks in Python; dynamic PCI score & `/map` layer; missing DB persistence, traffic density per chunk, and auth/JSONB fix on dispatch. |
| **Multi-Bus Consensus & Verification** | **PARTIALLY IMPLEMENTED** | Backend SQL aggregation & lifecycle transitions work (`test_verification.py`); missing GPS proximity check and **no Edge client logic to auto-submit `CLEAR` verifications when passing a known issue**. |
| **Auxiliary Image Classifier (V2–V4)** | **BACKEND ONLY / DISCONNECTED** | V2/V3/V4 training/eval pipelines, DB `classification_json` columns, human-review API, and `/issues/[id]` UI exist, **but weights are missing and `edge/main.py` never runs any classifier**. |
| **Road Segmentation + Confidence Fusion** | **PARTIALLY IMPLEMENTED** | `AreaValidator`, `TemporalValidator`, `ConfidenceFusionEngine` work in isolation, **but neural seg is disabled in `main.py` and `TemporalValidator -> EventEngine` double-gating breaks emissions**. |
| **21-Step SIH Demo & Continuous Sensing** | **MOCKED / BROKEN** | `POST /api/demo/sih` works with `DEMO_MODE=true`; `ContinuousSensingService` has `TypeError` + UUID FK crash (`continuous_sensing.py:108,173`); `/demo/continuous/*` lacks auth. |
| **Cabin Overcrowding & Illegal Dumping** | **PLANNED (PPT Slide 5)** | Zero implementation in Edge/Backend/DB (`inside_passengers` in `streaming.py:158` is `math.sin`). |

---

## 16. Mocked and Hardcoded Data Analysis

1. **Frontend `/` (`app/page.tsx:27-159`):** Hardcodes `DEFAULT_DEMO_STATS`, `DEFAULT_DEMO_ISSUES`, `DEFAULT_DEMO_INCIDENTS`, `DEFAULT_DEMO_EVENTS`, and `FLEET_STATUS` radar (`:152-159, 533-549`). Empty backend responses do not clear default demo arrays (`:190, 194, 198`).
2. **Frontend `/command-center` (`app/command-center/page.tsx:41-47, 100-116, 160`):** Plays 5 hardcoded local MP4 files instead of live streams, overlays a static CSS box `"POTHOLE 0.88 (76.4cm)"`, and hardcodes `"LIVE 24 FPS"`.
3. **Frontend `/live` (`app/live/page.tsx:34-145, 1015`):** Cycles 5 local MP4s, 3 static evidence JPGs, and 5 hardcoded Pune pothole scenarios; hardcodes `"18.5318°N, 73.8428°E"` in the lightbox.
4. **Frontend `/map` & `/analytics` (`map/page.tsx:612,713,719`, `analytics/page.tsx:515,522,529`):** Hardcode `"103.0 km"`, `206`, `"92.5%"` when chunks/summary haven't loaded.
5. **Frontend `/traffic` (`traffic/page.tsx:42`) & `/verification` (`verification/page.tsx:31`):** Default empty hours to `avgConfidence: 85`; hardcode submission confidence `0.95`.
6. **Backend `/api/stream/status` & `/api/stream/fleet` (`api/streaming.py:158-352`):** Fabricates `inside_passengers` using `math.sin()`, generates sinusoidal vehicle counts, and returns `DEMO_FLEET` / `_bus_gps()` / `DEMO_DAILY_EVENTS` when DB tables are empty even when `DEMO_MODE=false`.
7. **Backend `road_chunking_service.py:65-175` & `seed/demo_data.py`:** Hardcodes 6 Pune corridors (`CORRIDOR_WAYPOINTS`) and 7 demo users with static credentials.
8. **Benchmarks & Scripts (`scripts/judge_demo.py:338-347`, `benchmarks/dataset/annotations/benchmark_manifest.json`, `benchmarks/reports/evaluation_report.json`):** `judge_demo.py` prints hardcoded `"94.2%"` precision / `"2.1%"` FPR; `benchmark_manifest.json` uses fake placeholder YouTube URLs (`?v=sample_pune_potholes`); `evaluation_report.json` (`100%` P/R) is generated from hardcoded `InferenceResult` loops in `backend/tests/test_real_world_benchmark.py`.

---

## 17. Broken and Incomplete Features

1. **Edge AI Detection-to-Event Pipeline:** Missing weights + `TemporalValidator` -> `EventEngine` double-gating drops single tracks + `ByteTrack` `_absorb_bytetrack` ID reset + missing binary evidence upload.
2. **PostGIS Spatial Engine:** `3a4b5c6d7e8f` extension check precedes `CREATE EXTENSION`; `geog` columns never populated/queried; `issue_service.py` ignores `use_postgis`.
3. **`ContinuousSensingService`:** `process_verification()` `TypeError` + string `route_id` UUID crash.
4. **Chunk Work-Order Dispatch (`POST /api/chunks/{id}/dispatch`):** Unauthenticated + JSONB in-place mutation silently dropped on commit + hardcoded `old_value={"status": "OPEN"}`.
5. **Issues List Filtering & Thumbnails (`GET /api/issues`, `/issues`):** `chunk_id` filtered after SQL pagination; `evidence_urls` omitted from list; frontend filters `status` on `DETECTED`/`CONFIRMED` (`0` matches); `getEvidenceImageUrl` `/evidence` vs `/data/evidence` 404.
6. **Map Zoom Clustering (`/map`):** Missing `zoom` dependency in `useEffect` (`map/page.tsx:521`).
7. **WebSocket Client & Stats Refresh:** `useWebSocket` fallback poller hits `/api/events` for all channels and fakes `"live"`; `/` stats freeze after 100 WS messages.
8. **Docker Edge Build & CI Smoke:** `.dockerignore:10` blocks `Dockerfile.edge:21`; `ci.yml:34,53` uses wrong `JWT_SECRET_KEY` and lacks `PYTHONPATH=..`; `scripts/seed_demo.py` is bash (`SyntaxError`).

---

## 18. Completion Percentages

Per Part 8, the three completion metrics are computed independently without blending.

### A. Official SIH26124 Requirement Completion (22 Official Requirements)

- **Total applicable official requirements:** `22` (`OR-01` through `OR-22`, excluding team innovations)
- **Fully implemented and verified:** `0`
- **Partially implemented:** `18` (`OR-01`–`OR-04`, `OR-07`, `OR-09`–`OR-12`, `OR-14`–`OR-22`)
- **Frontend only:** `0`
- **Mocked / simulated:** `0`
- **Planned:** `0`
- **Missing (`NOT IMPLEMENTED`):** `4` (`OR-05` Missing dividers, `OR-06` Zebra crossings, `OR-08` Waterlogging, `OR-13` Hit-and-run)
- **Unverified:** `0` (all 22 have verified code-level evidence in the repo)

$$\text{Official SIH Completion} = \frac{0}{22} \times 100 = \mathbf{0.0\%}$$

*Separate Weighted Progress Estimate (informational only):* Assigning `1.0` for `FULLY IMPLEMENTED AND VERIFIED`, `0.50` for substantial backend+frontend+edge `PARTIALLY IMPLEMENTED` (`OR-01, 09, 10, 15, 16, 17, 18, 19, 20, 21, 22` = 11 items -> `5.5`), `0.30` for heavily degraded/unwired `PARTIALLY IMPLEMENTED` (`OR-02, 03, 04, 07, 11, 12, 14` = 7 items -> `2.1`), and `0.0` for `NOT IMPLEMENTED` (4 items) yields `7.6 / 22` = **34.5% weighted engineering progress**.

### B. PPT Claims Completion (28 Claims Across All 8 Slides)

- **Fully demonstrated (code-complete, minor runtime env caveat):** `4` (`PPT-14` FastAPI+JWT+WS, `PPT-15` PostgreSQL, `PPT-16` Next.js/Tailwind/Leaflet/Recharts stack, `PPT-17` Issue management & authority assignment) → **14.3%**
- **Partially demonstrated:** `15` (`PPT-01, 02, 04, 05, 06, 07, 09, 10, 11, 12, 13, 18, 19, 23, 28`) → **53.6%**
- **Visually represented only (`MOCKED` / `PLANNED` on UI/slides):** `1` (`PPT-25` diverse datasets/augmentations exist in `models/classification/v3|v4` research only, or `PPT-08` YOLOv11? Specifically: `PPT-08` YOLOv11 is visually claimed on Slide 3 while code uses YOLOv8n without weights; let's count `PPT-08` under Missing/Replaced or Visually Represented — counting `PPT-08` as Visually Represented Only `1`, and `PPT-03, 20, 21, 22, 24, 26, 27` + Wait: `PPT-25` diverse datasets/augmentations DO exist in `models/classification/v3/augmentations_v3.py` and `v4/build_v4_dataset.py`! Let's classify `PPT-25` as `Partially demonstrated` (16) and `PPT-08` YOLOv11 as `Visually represented only` (1), or keep exact counts: `4` fully demonstrated, `16` partially demonstrated, `1` visually represented only (`PPT-08` YOLOv11), `7` missing (`PPT-03` Waterlogging, `PPT-20` Congestion-based repair priority, `PPT-21` Cabin overcrowding, `PPT-22` Illegal dumping, `PPT-24` LSTM/RF + YOLOv8s production model, `PPT-26` Video stabilization, `PPT-27` Encryption), `0` unverified.)

Let's verify that sum: `4 + 16 + 1 + 7 = 28`!
- **PPT Fully Demonstrated:** `4 / 28` = **14.3%**
- **PPT Partially Demonstrated:** `16 / 28` = **57.1%**
- **PPT Visually Represented Only:** `1 / 28` = **3.6%**
- **PPT Missing:** `7 / 28` = **25.0%**

### C. Website Functional Completion (25 Website Feature Modules)

*(Because no backend/DB/Node runtime was active in this audit environment, no live page could be clicked in a running browser; features with intact code paths are marked `Unverified (runtime)` while features with proven code-level mocks or breaks are marked `Mocked` or `Broken`.)*

- **Total website features inventoried:** `25`
- **Fully functional (runtime-verified):** `0 / 25` = **0.0%**
- **Partially functional:** `9 / 25` = **36.0%** (Fleet Telemetry `/fleet`, Analytics `/analytics`, Authority Triage `/authorities`, Consensus `/consensus`, Verification `/verification`, Issue Detail `/issues/[id]`, System Health `/system`, Settings `/settings`, Demo Harness `/demo`)
- **Mocked / Simulated:** `4 / 25` = **16.0%** (Dashboard Fleet Radar & Fallback `/`, Multi-Cam Feeds `/command-center`, Live Dashcam Sequence `/live` UI, `/api/stream/status` cabin passenger count)
- **Broken (verified code defects):** `7 / 25` = **28.0%** (`/live` 1.5s auto-mutation loop, `/issues` thumbnails & `DETECTED`/`CONFIRMED` filter tabs, `/map` zoom-clustering & XSS & chunk dispatch, Evidence URL `/evidence` vs `/data/evidence` resolver, `useWebSocket` fallback poller faking `"live"`, `/` stats freeze after 100 WS msgs, `NotificationBell` IDOR on `/read`)
- **Unverified (code-complete, runtime not executed):** `5 / 25` = **20.0%** (JWT Login `/login`, Admin User Management `/admin`, Audit Logs `/audit-logs`, Incidents Registry `/incidents`, Incident Detail `/incidents/[id]`)

---

## 19. Missing Features

*(See Section 23, **Table 4: Missing Features** for full dependency, priority, and implementation details.)*

Summary of missing capabilities:
1. Trained & deployed YOLO weights (`yolov8n.pt`, `road_damage.pt`) + wired V4 classifier.
2. Waterlogging detection model/class.
3. Missing road divider detection model/class.
4. Missing/damaged zebra crossing detection model/class.
5. Hit-and-run & vehicle collision detection logic.
6. Automated Edge license-plate bounding-box detector (before OCR).
7. Binary evidence image upload from Edge to Backend (`POST /api/evidence`).
8. Edge automated `CLEAR` verification submission when passing open issues.
9. Cabin overcrowding detection (PPT Slide 5) & Illegal dumping detection + `SANITATION` routing (PPT Slide 5).
10. Congestion-weighted repair prioritization (PPT Slide 5).
11. GIS congestion heatmap layer on Leaflet `/map`.
12. Video stabilization (PPT Slide 8) & End-to-end encryption / WebSocket auth (PPT Slide 8).
13. True PostGIS spatial persistence (`geog` population + `ST_DWithin` queries) & persistent DB road chunks.
14. Automated frontend tests (Playwright/Vitest) & CI Edge test execution.

---

## 20. Critical Technical Issues

*(See Section 23, **Table 6: Technical Issues** for all 22 numbered issues with exact files, line numbers, severity, and fixes.)*

---

## 21. Prioritized Implementation Roadmap

### Testing & Verification Evidence (Part 11)

#### Safe Checks Executed During This Audit

| Test / Check | Command / Procedure | Result | Details & Limitations |
|---|---|---|---|
| **Python AST Syntax Check (All Repo `.py`)** | `/usr/bin/python3` `ast.parse()` over all 194 `.py` files (excluding `.venv`/`node_modules`/`.git`) | **193 PASS / 1 FAIL** | `scripts/seed_demo.py` failed with `SyntaxError` at line 4 (`SCRIPT_DIR="$(cd ...)"` bash syntax saved as `.py`). |
| **Internal Import Cycle Scan** | AST import graph DFS across `backend/app` and `edge` | **PASS (0 cycles)** | Confirmed zero internal circular dependencies in `backend.app` and `edge`. |
| **Static Unused Import / Exception / Sink Scan** | AST walk across `backend/app` and `edge` | **37 files with unused imports** | `30` files in `backend/app` + `7` files in `edge` contain unused imports (will fail `ci.yml` `ruff check`). `0` bare `except:` and `0` `eval`/`exec`/`os.system`/`shell=True` calls found. |
| **Model Weight File Scan** | `find . -name "*.pt" -o -name "*.pth" -o -name "*.onnx" -o -name "*.engine" -o -name "*.weights" -o -name "*.h5" -o -name "*.tflite" -o -name "*.bin"` | **0 files found** | Proves no trained YOLO or V2/V3/V4 classifier weights exist on disk. |
| **Running Services Check** | `lsof -iTCP -sTCP:LISTEN -P -n` | **None running** | Neither port `3000` (Next.js) nor `8000` (FastAPI) nor `8001` (Edge MJPEG) is active; browser screenshots could not be captured. |

#### Checks That Could Not Run (Environment Constraints)

- **Backend `pytest` suite (13 files) & `alembic upgrade head`:** Could not execute because project Python dependencies (`fastapi`, `sqlalchemy`, `pytest`, `asyncpg`, etc.) and PostgreSQL/PostGIS are not installed on the audit host, and installing packages or modifying the environment is prohibited.
- **Edge `pytest` suite (5 files) & AI inference tests:** Could not execute (`torch`, `ultralytics`, `cv2`, `pytest` not installed; `.pt` weights absent). Note by inspection: `edge/tests/test_classification_v2.py:29-30` and `test_classification_v3.py:25-26` will fail without `.pt` weights.
- **Frontend `npm run lint`, `npx tsc --noEmit`, `npm run build`:** Could not execute because `frontend/node_modules/` is not installed (`sh: eslint: command not found`).
- **Docker Compose build & runtime (`docker compose build` / `up`):** Could not execute (`docker` not installed). Inspection proves `Dockerfile.edge` fails due to `.dockerignore:10` excluding `models/`.

### Dependency-Ordered Implementation Plan

| Task ID | Feature / Fix | Current Status | Required Work | Affected Files / Dirs | Dependencies | Priority | Acceptance Criteria | Testing Method |
|---|---|---|---|---|---|---|---|---|
| **RM-01** | Security & Auth Hardening | Broken (`X-API-Key` leak, unauth `/chunks/dispatch`, `/demo/continuous/*`, `VIEWER` mutations, `DEMO_MODE` bypass, `render.yaml`) | Remove `X-API-Key` from `fetchAPI`; enforce `require_authority` on `/chunks/dispatch` & `/issues` PATCH/assign; enforce `require_admin` + `demo_guard` on `/demo/*`; fix `Notification` IDOR; harden `render.yaml` & `get_current_user` | `frontend/lib/api.ts`, `backend/app/api/{deps,chunks,issues,notifications,demo}.py`, `render.yaml` | None | **P0** | Unauth requests to `/chunks/dispatch`, `/demo/*`, and `VIEWER` issue edits return 401/403; browser never sends `X-API-Key` | `pytest` auth/RBAC tests + `curl` checks |
| **RM-02** | Stop `/live` Auto-Mutation & XSS Sanitization | Broken (`1.5s` event flood; Leaflet XSS) | Gate `/live` auto-sensing behind explicit manual toggle + `DEMO_MODE`; use `useRef` for `sequenceIndex`; escape all HTML in Leaflet popups | `frontend/app/live/page.tsx`, `frontend/app/map/page.tsx` | None | **P0** | Visiting `/live` triggers 0 `POST /api/events`; `<script>`/`onerror` in issue titles renders as escaped text on `/map` | Browser inspection + Playwright XSS test |
| **RM-03** | Fix Edge Double-Gating & ByteTrack Persistence | Broken (`TemporalValidator` -> `EventEngine` drop; `_absorb_bytetrack` reset) | Let `TemporalValidator`-confirmed defects enter `EventEngine` cooldown directly without requiring `min_observations=2`; persist `self._bt_id_map` and enforce `class_name` match in `ByteTrackEngine` | `edge/main.py`, `edge/events/engine.py`, `edge/tracking/bytetrack_engine.py` | None | **P0** | Single confirmed defect track emits 1 `Event`; track IDs persist across frames with `bytetrack` and IoU fallback | `edge/tests/test_events.py` + unit tests |
| **RM-04** | Provision Real YOLO Weights & Wire V4/V2 Classifier | Missing weights (`0` `.pt` files); unwired classifiers | Download `yolov8n.pt`, train/export `road_damage.pt` on Indian dashcam + RDD2022, improve `DAMAGED_ROAD` V4 recall `>= 0.65`, wire `roi_extractor` + classifier adapter in `edge/main.py` | `models/`, `scripts/download_models.sh`, `edge/main.py`, `edge/inference/` | RM-03 | **P0** | Real video frames produce bounding boxes, confidences, and DB events without 30s backoff | `edge/tests/` + `rad_video_benchmark.py` |
| **RM-05** | Binary Evidence Upload & URL Alignment | Missing upload; `/evidence` 404 | Add `POST /api/evidence` multipart upload in FastAPI; upload `.jpg`/`.webp` from Edge; fix `upload_queue.mark_failed()` dead-letter append; unify `/data/evidence` URLs in `getEvidenceImageUrl` | `backend/app/api/events.py`, `edge/main.py`, `edge/events/upload_queue.py`, `frontend/lib/api.ts` | RM-01 | **P0** | Remote frontend displays edge-captured images cleanly with HTTP 200 | API integration test + browser check |
| **RM-06** | Fix Docker Builds, CI & Backend Crashes | Broken (`.dockerignore`, `ci.yml`, `ContinuousSensingService`, `chunks.py` JSONB) | Unblock `models/` in `.dockerignore`; fix `ci.yml` `SECRET_KEY` & `PYTHONPATH=..`; pass `evidence_url` & UUID `route_id` in `continuous_sensing.py`; reassign `metadata_json` in `chunks.py`; handle duplicate `event_id` idempotently; fix `seed_demo.py` | `.dockerignore`, `.github/workflows/ci.yml`, `backend/app/services/continuous_sensing.py`, `backend/app/api/{chunks,events,issues}.py`, `scripts/seed_demo.py` | None | **P0** | `docker compose build` succeeds; CI `ruff` + `pytest` + `edge/tests` + `tsc`/`eslint`/`next build` pass | Docker build + GitHub Actions CI run |
| **RM-07** | Train & Integrate Missing SIH26124 Defect Classes | Not implemented (waterlogging, dividers, zebra crossings, signboards) | Curate/annotate Indian road dataset for waterlogging, missing dividers, damaged/missing zebra crossings, and damaged/missing signboards; train YOLO multi-class detector; map classes in `edge/detection/classes.py` | `models/training/`, `edge/detection/classes.py`, `backend/app/services/issue_service.py` | RM-04 | **P1** | All 6 official road infrastructure categories generate real detections, events, and routed issues | Held-out evaluation (`mAP_50`, recall) + video test |
| **RM-08** | Incident Detection, Plate Detector & Safety Analytics | Partial (missing hit-and-run/collision, naive pedestrian/rash heuristics, full-bbox OCR) | Add dedicated license-plate YOLO detector before PaddleOCR/EasyOCR; add collision/hit-and-run trajectory & sudden-stop/fleeing detection; calibrate pedestrian crossing & rash driving | `edge/main.py`, `edge/ocr/provider.py`, `edge/tracking/` | RM-03, RM-04 | **P1** | Plate crops achieve readable OCR with confidence; hit-and-run/rash driving generate `Incident` records with plates | Benchmark clips + incident integration tests |
| **RM-09** | True PostGIS Activation & Persistent Road Chunks | Partial (`3a4b5c6d7e8f` bug, Haversine fallback, hardcoded 500m Python chunks) | Fix `3a4b5c6d7e8f` extension order; populate `geog` columns on inserts; use `ST_DWithin` in `issue_service.py`; persist configurable 100m/500m road chunks in PostGIS + add distance threshold on `assign_chunk` | `backend/alembic/versions/`, `backend/app/models/`, `backend/app/services/{issue_service,road_chunking_service,spatial}.py` | RM-06 | **P1** | `EXPLAIN ANALYZE` shows GiST index scan on `ST_DWithin`; `/api/system/spatial` reports active `geog` columns | Alembic migration test + Postgres/PostGIS test |
| **RM-10** | Real Traffic Heatmaps, OD Matrix & Route Delays | Partial (no GIS heatmap layer, approximated OD/delays) | Add Leaflet heatmap layer (`leaflet.heat`) on `/map` driven by `/api/traffic/heatmap` & spatial density; improve OD matrix & GTFS/stop-to-stop delay calculations | `frontend/app/map/page.tsx`, `backend/app/api/traffic.py`, `backend/app/services/insights.py` | RM-09 | **P1** | `/map` toggles live congestion heatmap layer; OD & delay views reflect real `TrafficRecord` & `GPSPoint` history | API + Playwright UI test |
| **RM-11** | WebSocket Auth, Concurrency & Frontend Fixes | Partial (no WS auth, polling bugs, `/map` zoom bug, `/issues` tabs) | Add JWT query/header verification on `/api/ws/*`; lock `ConnectionManager.broadcast()`; fix `useWebSocket` per-channel fallback & `/` 100-msg cap; add `zoom` dep to `/map`; fix `/issues` status filters & `evidence_urls` | `backend/app/websocket/`, `frontend/hooks/useWebSocket.ts`, `frontend/app/{page,map/page,issues/page}.tsx` | RM-01 | **P1** | Unauth WS rejected; map re-clusters on zoom; `/issues` tabs and thumbnails work | `test_websocket.py` ASGI test + Playwright |
| **RM-12** | Multi-Bus Edge Auto-Verification & Chunk Metrics | Backend-only clear verification | Add Edge geofence check against active issues to auto-emit `POST /api/verification` (`CLEAR`) when passing; add spatial proximity check in `verification_service.py`; track traffic density & last inspection per chunk | `edge/main.py`, `backend/app/services/{verification_service,road_chunking_service}.py` | RM-04, RM-09 | **P2** | Passing a repaired location with 3 buses auto-resolves the issue; distant verification is rejected | Multi-bus E2E simulation test |
| **RM-13** | PPT Innovations (Cabin, Dumping, Priority, Stabilization, Encryption) | Missing (`PLANNED` in PPT) | Add person-count overcrowding model on cabin feed, illegal-dumping model + `SANITATION` routing, congestion-weighted severity scoring, optical flow/ORB video stabilization, and TLS/encrypted edge queue | `edge/`, `backend/app/services/issue_service.py`, `edge/events/engine.py` | RM-04, RM-10 | **P3** | Cabin crowding & illegal dumping trigger routed alerts; high-congestion defects auto-escalate priority | Unit + bench tests |

---

## 22. Final SIH Readiness Assessment

- **What Works Well Today:** Clean FastAPI/Next.js codebase structure, comprehensive 18-table relational schema + 9-step Alembic chain, strong multi-bus consensus & verification SQL logic (`COUNT(DISTINCT bus_id)`, auto-resolve/reopen), thorough anti-leakage methodology in V3/V4 classification research scripts, and rich UI visualizations across 20 pages.
- **What Prevents SIH26124 Compliance & Production Readiness:**
  1. **Edge AI cannot currently run real inference out of the box** (missing weights + double-gating bug + missing 4 core SIH26124 defect/incident detectors).
  2. **The PPT promises 7 capabilities missing from the code** (YOLOv11, waterlogging, cabin overcrowding, illegal dumping + Sanitation dept, congestion-weighted priority, video stabilization, encryption).
  3. **Critical security & truthfulness flaws** (`X-API-Key` frontend leak, unauthenticated chunk dispatch & demo loop, `/live` auto-mutation, `/command-center` hardcoded MP4s, `DEMO_MODE` admin bypass, Leaflet Stored XSS) undermine credibility in live judging and deployment.

**Readiness Verdict:** **Prototype / Demo Stage — NOT SIH-Complete or Production-Ready.** Completing **Phase P0 (`RM-01`–`RM-06`)** and **Phase P1 (`RM-07`–`RM-11`)** from Section 21 is required to achieve genuine end-to-end SIH26124 compliance.

---

## Appendix A: Complete Part 9 Audit Tables

### Table 1: Official SIH Compliance (SIH26124)

| ID | Official requirement | Frontend | Backend | AI/Edge | Database | Status | Evidence |
|---|---|---|---|---|---|---|---|
| **OR-01** | Multiple bus cameras (front, rear, sides, cabin) | `/command-center` hardcodes 5 MP4s | `cameras` CRUD + `/stream/fleet` | `CameraFactory` supports multi-cam; sequential loop in `main.py:397` | `cameras` table | **PARTIALLY IMPLEMENTED** | `edge/camera/factory.py:18-109`, `app/command-center/page.tsx:41-47` |
| **OR-02** | Edge-AI onboard processing minimizing bandwidth | `/system`, `/live` | `POST /api/events`, `sensing_sessions` | `EdgePipeline` + `FrameInferenceEngine` (0 weights on disk; double-gating bug) | `events`, `sensing_sessions` | **PARTIALLY IMPLEMENTED** | `edge/main.py:476-506`, `edge/inference/yoloframe.py:148-169` |
| **OR-03** | Pothole detection | `/issues`, `/map`, `/live` | `events.py`, `issue_service.py` | `classes.py` (`pothole`); **weights missing**, `rad_train` `mAP_50=0.003` | `events`, `issues` | **PARTIALLY IMPLEMENTED** | `models/training/selection_report.json:20-33`, `edge/detection/classes.py` |
| **OR-04** | Damaged road detection | `/issues`, `/analytics` | `events.py`, `DEPARTMENT_ROUTING` | 7 crack/wear classes + V4 `DAMAGED_ROAD` (`49.09%` recall, unwired, no weights) | `events`, `issues` | **PARTIALLY IMPLEMENTED** | `models/classification/v4/V4_DEPLOYMENT_DECISION.md:10` |
| **OR-05** | Missing road divider detection | String label only | `DEPARTMENT_ROUTING["MISSING_DIVIDER"]` | **None** | String `event_type`/`issue_type` | **NOT IMPLEMENTED** | `backend/app/services/issue_service.py:62`, `insights.py:196` |
| **OR-06** | Missing / damaged zebra crossing detection | String label only | `DEPARTMENT_ROUTING["MISSING_CROSSING"]` | **None** | String `event_type`/`issue_type` | **NOT IMPLEMENTED** | `backend/app/services/issue_service.py:61`, `insights.py:195` |
| **OR-07** | Damaged / missing traffic signboard detection | `/issues/[id]` V2–V4 panel | `classification_json` + `DEPARTMENT_ROUTING` | `BROKEN_ROAD_SIGN` in standalone V2/V3/V4 classifiers (unwired, no weights); no missing-sign model | `events.classification_json` | **PARTIALLY IMPLEMENTED** | `edge/inference/issue_classifier_v4.py`, `edge/main.py` (0 imports) |
| **OR-08** | Waterlogging & road hazards detection | String label only | `DEPARTMENT_ROUTING["WATERLOGGING"]` | **None** | String `event_type`/`issue_type` | **NOT IMPLEMENTED** | `backend/app/services/issue_service.py:59`, `insights.py:192` |
| **OR-09** | Vehicle detection, classification & counting | `/command-center`, `/traffic` | `/api/stream/status` (`math.sin` fallback) | COCO vehicle classes + `ByteTrackEngine` counts (`yolov8n.pt` missing) | `traffic_records` | **PARTIALLY IMPLEMENTED** | `edge/detection/classes.py:7-16`, `api/streaming.py:158` |
| **OR-10** | Vehicle density & congestion / bottleneck ID | `/traffic` Recharts | `traffic_service.py`, `/api/traffic` | `edge/main.py:665-696` count vs threshold (weights missing) | `traffic_records` | **PARTIALLY IMPLEMENTED** | `edge/main.py`, `backend/app/services/traffic_service.py` |
| **OR-11** | Vulnerable pedestrian situations (e.g., school children) | `/incidents` | `incident_service.py` (`PEDESTRIAN_RISK`) | Naive `< 100px` 2D distance (`main.py:526-552`); no school-child model | `incidents` | **PARTIALLY IMPLEMENTED** | `edge/main.py:526-552` |
| **OR-12** | Rash driving detection | `/incidents` | `incidents.py`, `incident_service.py` | 2D pixel speed spike (`main.py:554-601`), uncalibrated | `incidents` | **PARTIALLY IMPLEMENTED** | `edge/main.py:554-601` |
| **OR-13** | Hit-and-run incident detection | Listed in filter/types | `INCIDENT_EVENT_TYPES` string only | **Zero detection logic** (`main.py` never creates `HIT_AND_RUN`/`COLLISION`) | `incidents` | **NOT IMPLEMENTED** | `edge/main.py:56`, `issue_service.py:70` |
| **OR-14** | Vehicle tracking & number plate OCR + confidence | `/incidents/[id]` plate panel | `incidents.py` (`plate_text`, `plate_confidence`) | `bytetrack` uninstalled (IoU fallback, `_absorb_bytetrack` bug); OCR off by default, full-vehicle crop | `incidents`, `vehicle_tracks` (unused) | **PARTIALLY IMPLEMENTED** | `edge/tracking/bytetrack_engine.py:305`, `edge/ocr/provider.py:43` |
| **OR-15** | GPS + timestamp evidence & secure central alerts | `/issues/[id]`, `/incidents/[id]` | `POST /api/events` (`X-API-Key` leaked in FE) | `EvidenceCapture` local only (no binary upload); `GPSData.fixed=False` bug | `events`, `incidents`, `evidence` (unused) | **PARTIALLY IMPLEMENTED** | `edge/main.py:728`, `frontend/lib/api.ts:51`, `deps.py:118` |
| **OR-16** | Multi-bus fleet aggregation | `/fleet`, `/` (hardcoded radar) | `buses.py`, `issue_service.py`, `consensus_engine.py` | `bus_id` attached; `ContinuousSensingService` crashes | `buses`, `gps_points`, `issues` | **PARTIALLY IMPLEMENTED** | `backend/app/services/continuous_sensing.py:108,173` |
| **OR-17** | GIS map & road condition visualization | `/map` (zoom bug, Stored XSS) | `issues.py`, `chunks.py` | GPS attached | `Float` lat/lon (**PostGIS `geog` unused**) | **PARTIALLY IMPLEMENTED** | `frontend/app/map/page.tsx:269-521`, `3a4b5c6d7e8f:42-51` |
| **OR-18** | Traffic congestion heatmaps | `/traffic` Recharts (**none on `/map`**) | `GET /api/traffic/heatmap` | `TrafficRecord` created per congestion event | `traffic_records` | **PARTIALLY IMPLEMENTED** | `backend/app/api/traffic.py:54-81`, `app/map/page.tsx` |
| **OR-19** | Infrastructure deficiency identification | `/analytics` card | `insights.infrastructure_health()` | Relies on missing divider/crossing/waterlogging detectors | `issues` | **PARTIALLY IMPLEMENTED** | `backend/app/services/insights.py:188-207,342` |
| **OR-20** | Origin–destination (OD) traffic analysis | `/analytics` OD table | `insights.od_matrix()` (corridor vehicle sums, labeled `ESTIMATED`) | Vehicle counts per event | `routes`, `traffic_records` | **PARTIALLY IMPLEMENTED** | `backend/app/services/insights.py:288-339` |
| **OR-21** | Route delay estimation | `/analytics` route delay cards | `insights.route_delays()` (`ESTIMATED` from congestion/speed) | Traffic speed/congestion | `routes`, `traffic_records` | **PARTIALLY IMPLEMENTED** | `backend/app/services/insights.py:220-285` |
| **OR-22** | Actionable insights, authority alerts & incident reports | `/authorities`, `/analytics`, `NotificationBell` | `insights.py`, `notifications.py` (IDOR), `issues.py` (`VIEWER` auth bug) | Event alerts | `notifications`, `issue_assignments`, `audit_logs` | **PARTIALLY IMPLEMENTED** | `api/notifications.py:38`, `api/issues.py:262,319` |

### Table 2: PPT vs Website (All 8 Slides)

| PPT slide | Promised feature | Website page/module | Actual functionality | Status | Gap |
|---|---|---|---|---|---|
| Slide 2/7 | Buses as mobile urban sensors | `/fleet`, `/command-center` | `/fleet` shows real DB buses/GPS; `/command-center` uses local MP4s | **PARTIALLY DEMONSTRATED** | Real bus camera hardware feed not connected |
| Slide 2/7 | Edge AI local video analysis | `/live`, `/system` | `/live` simulates local MP4s + auto-posts; `/system` shows missing weights | **PARTIALLY DEMONSTRATED** | 0 `.pt` weights on disk; double-gating bug |
| Slide 2/7 | Pothole & damaged road detection | `/issues`, `/map`, `/live` | DB/UI CRUD works; `/live` uses static MP4s | **PARTIALLY DEMONSTRATED** | Missing `road_damage.pt`; V4 `DAMAGED_ROAD` recall `49.09%` |
| Slide 2/7 | Waterlogging detection | Label in `/issues`, `/analytics` | Only a routing string key in backend | **MISSING** | No waterlogging dataset, class, or model |
| Slide 2/7 | Road infrastructure defects | `/issues`, `/analytics` | Only `BROKEN_ROAD_SIGN` in unwired classifiers | **PARTIALLY DEMONSTRATED** | Missing dividers/zebra crossings; sign classifier unwired |
| Slide 2/7 | Vehicle detection & counting | `/command-center`, `/traffic` | `/stream/status` uses `math.sin` fallback | **PARTIALLY DEMONSTRATED** | `yolov8n.pt` missing on disk |
| Slide 2/7 | Traffic congestion & insights | `/traffic`, `/analytics` | Real `TrafficRecord` charts & insights | **PARTIALLY DEMONSTRATED** | Needs live edge detections; `/map` lacks heatmap |
| Slide 2/3/7 | GPS + Timestamp + Bus ID + Confidence | `/map`, `/issues/[id]`, `/events` | Stored & shown on map/detail | **PARTIALLY DEMONSTRATED** | `GPSData.fixed=False` bug; Pune-centric chunks |
| Slide 3 | **YOLOv11** object detection | `/system` | Code configures **YOLOv8n** (`yolov8n.pt`), weights absent | **VISUALLY REPRESENTED ONLY** | YOLOv11 not used or present anywhere |
| Slide 3 | **ByteTrack** object tracking | `/command-center`, `edge/tracking/` | Falls back to class-blind IoU; `_absorb_bytetrack` bug | **PARTIALLY DEMONSTRATED** | `bytetrack` commented out in `requirements-ml.txt` |
| Slide 3 | **PaddleOCR** plate extraction | `/incidents`, `/incidents/[id]` | Disabled by default; crops full vehicle bbox | **PARTIALLY DEMONSTRATED** | No license-plate detector; disabled in config |
| Slide 3/8 | Temporal / multi-frame validation | `edge/validation/` | Unit-tested individually | **PARTIALLY DEMONSTRATED** | `TemporalValidator -> EventEngine` double-gating bug |
| Slide 3 | Evidence generation (Image + GPS + Severity) | `/issues/[id]`, `/incidents/[id]` | Local `.jpg`/`.webp` saved by Edge | **PARTIALLY DEMONSTRATED** | Binary files never uploaded to backend; `/evidence` 404 |
| Slide 3/8 | Event upload queue (4G/5G) + auto-sync | `edge/events/upload_queue.py` | Atomic JSON queue + backoff | **PARTIALLY DEMONSTRATED** | `mark_failed()` loses dead-letters; unbounded `_states` |
| Slide 3 | FastAPI + JWT + WebSockets | Backend + all WS pages | Implemented in FastAPI | **FULLY DEMONSTRATED** | *(Security hardening needed: WS auth, `X-API-Key`, RBAC)* |
| Slide 3 | PostgreSQL database | Backend + Docker/Render | 18 tables, 9 Alembic revisions | **FULLY DEMONSTRATED** | *(PostGIS `geog` columns inactive)* |
| Slide 3 | Next.js 16 + Tailwind + Leaflet + Recharts | `frontend/` (20 routes) | Full stack present in `package.json` & pages | **FULLY DEMONSTRATED** | *(Needs `node_modules` install & bug fixes)* |
| Slide 3 | Issue management & authority assignment | `/issues`, `/issues/[id]`, `/authorities` | Lifecycle & assignment endpoints work | **FULLY DEMONSTRATED** | *(RBAC must restrict `VIEWER`; fix chunk dispatch)* |
| Slide 3 | Departments: Road, **Sanitation**, Electrical, Water | `/authorities`, `/issues` | Road, Drainage, Traffic Infra, Electrical, Traffic Police/Mgmt | **PARTIALLY DEMONSTRATED** | **Sanitation** department does not exist |
| Slide 3/5 | Multi-Bus Verification -> Resolved / Reopen | `/verification`, `/consensus` | Backend `verification_service.py` works | **PARTIALLY DEMONSTRATED** | No spatial proximity check; Edge auto-`CLEAR` missing |
| Slide 5 | **Repair Prioritization** by traffic congestion | `/authorities`, `/issues` | Severity uses defect class/conf/obs only | **MISSING** | Congestion score never elevates repair priority |
| Slide 5 | **Cabin overcrowding detection** | `/command-center` (`CABIN` MP4) | `/stream/status` fabricates `inside_passengers` (`math.sin`) | **MISSING** | No person-counting cabin threshold model |
| Slide 5 | **Illegal dumping detection** | None | Zero UI, API, class, or model | **MISSING** | Completely absent from codebase |
| Slide 5 | Early hazard & pedestrian-risk alerts | `/incidents`, `/command-center` | `< 100px` heuristic + WS toast | **PARTIALLY DEMONSTRATED** | Uncalibrated 2D pixel distance |
| Slide 6 | Research models (`YOLOv8s`, `LSTM & Random Forest`) | `models/` | Uses `yolov8n` (failed RAD `mAP=0.003`) & `MobileNetV3` | **MISSING** | No LSTM/RF models; no deployed `yolov8s` weights |
| Slide 8 | Diverse datasets + data augmentation | `models/classification/v3|v4` | Clean V3/V4 dataset pipelines exist | **PARTIALLY DEMONSTRATED** | Models not deployed/wired into Edge runtime |
| Slide 8 | **Video stabilization** | None | Not implemented in `edge/` | **MISSING** | No optical flow / frame stabilization |
| Slide 8 | **Encryption** (network & data security) | HTTPS in `render.yaml` only | Plaintext `events_queue.json`, HTTP MJPEG, `ws://` | **MISSING** | No at-rest queue encryption or TLS enforcement |
| Slide 3 | Docker & Git/GitHub CI | `Dockerfile.*`, `ci.yml` | Files exist | **PARTIALLY DEMONSTRATED** | `.dockerignore` breaks `Dockerfile.edge`; `ci.yml` bugs |

### Table 3: Website Feature Inventory

| Feature | Page/component | API | Database | Actual data | Status |
|---|---|---|---|---|---|
| Operations Overview & KPIs | `/` (`app/page.tsx`) | `GET /api/dashboard/stats`, `/events`, `/issues`, `/incidents` | `buses`, `events`, `issues`, `incidents` | Hybrid (`DEFAULT_DEMO_*` fallback + hardcoded `FLEET_STATUS`) | **MOCKED / SIMULATED** (partial live overlay; stats freeze after 100 WS msgs) |
| Multi-Cam Command Center | `/command-center` | `GET /api/stream/fleet`, WS `events` | `buses`, `sensing_sessions` | Local MP4s + static CSS bbox `"POTHOLE 0.88"` | **MOCKED / SIMULATED** |
| Live Dashcam & Auto-Sensing | `/live` | `POST /api/events`, `PATCH /api/issues/{id}`, `/stream/status` | `events`, `issues` | Synthetic Pune sequence; **auto-emits every 1.5s** | **BROKEN** (auto-mutation loop + mocked media) |
| Fleet Registry & Telemetry | `/fleet` | `GET/POST /api/buses`, `/telemetry`, WS `buses` | `buses`, `routes`, `gps_points` | Live DB + jittered manual ping button | **PARTIALLY IMPLEMENTED** (`GPSPoint.timestamp` string sort) |
| GIS Map & 500m Chunks | `/map` | `GET /events`, `/issues`, `/chunks`, `POST /chunks/{id}/dispatch` | `events`, `issues`, `buses`, `routes` | Live API + hardcoded Pune chunks | **BROKEN** (zoom-cluster bug, Stored XSS, unauth dispatch, lost JSONB, no heatmap) |
| Road Defect Registry | `/issues` | `GET /api/issues`, `POST /chunks/{id}/dispatch` | `issues` | Live DB | **BROKEN** (`evidence_urls` omitted from list, `DETECTED`/`CONFIRMED` filter tabs always `0`, `chunk_id` pagination broken) |
| Defect Detail & V2–V4 Review | `/issues/[id]` | `GET /issues/{id}`, `PATCH /issues/{id}`, `POST /assign`, `/classification-review` | `issues`, `issue_events`, `issue_resolutions`, `audit_logs` | Live DB | **PARTIALLY IMPLEMENTED** (`VIEWER` can mutate/assign; `getEvidenceImageUrl` `/evidence` 404) |
| Consensus Pipeline View | `/consensus` | `GET /api/issues` | `issues` | Live DB + static stage copy | **PARTIALLY IMPLEMENTED** |
| Multi-Bus Verification Console | `/verification` | `POST /api/verification`, `GET /verification/issue/{id}` | `verification_records`, `issues` | Live DB (hardcodes `confidence=0.95`) | **PARTIALLY IMPLEMENTED** (allows `VIEWER`, no GPS proximity check) |
| Authority Dispatch Triage | `/authorities` | `GET /api/issues` | `issues` | Live DB | **PARTIALLY IMPLEMENTED** (`DETECTED`/`CONFIRMED` tabs show `0`) |
| Safety Incident Registry | `/incidents` | `GET /api/incidents` | `incidents` | Live DB | **UNVERIFIED** (code wired; runtime unexecuted) |
| Incident Detail & OCR | `/incidents/[id]` | `GET /api/incidents/{id}` | `incidents` | Live DB | **UNVERIFIED** (`getEvidenceImageUrl` `/evidence` 404 if relative `/evidence`) |
| Traffic Congestion Charts | `/traffic` | `GET /api/traffic`, `/heatmap`, `/events` | `traffic_records`, `events` | Live DB (defaults empty hours to `85%`) | **PARTIALLY IMPLEMENTED** |
| Analytics, OD & Route Delays | `/analytics` | `GET /api/analytics/*`, `/chunks/*` | `issues`, `events`, `traffic_records`, `routes` | Live DB (fallback `"103.0 km"`/`206`) | **PARTIALLY IMPLEMENTED** (conflicting `road_health` formulas) |
| Admin User & Role Mgmt | `/admin` | `GET/POST /api/admin/users`, `PATCH /role` | `users`, `audit_logs` | Live DB | **UNVERIFIED** (code wired; runtime unexecuted) |
| Audit Logs Viewer | `/audit-logs` | `GET /api/admin/audit-logs` | `audit_logs`, `users` | Live DB | **UNVERIFIED** (no UI route guard for non-admins) |
| System Health & Models | `/system` | `GET /api/system/{health,spatial,models}` | `pg_extension` / DB check | Live system checks | **PARTIALLY IMPLEMENTED** (`SystemHealth` TS type omits fields; `capabilities` overstates `REAL`) |
| Settings & Demo Trigger | `/settings` | `GET /system/health`, `POST /api/demo/{seed,reset,sih}` | All tables | Live DB | **PARTIALLY IMPLEMENTED** |
| 21-Step Demo Harness | `/demo` | `POST /api/demo/{seed,reset,step,run,sih}`, WS `events` | All tables | Deterministic seeded data | **PARTIALLY IMPLEMENTED** (`/step` & `/run` lack `demo_guard`) |
| Login & Persona Switcher | `/login`, `UserProfileChip` | `POST /api/auth/login` | `users` | Live DB (`seed_demo_data` accounts) | **UNVERIFIED** (plaintext passwords in client bundle) |
| Notification Bell | `NotificationBell.tsx` | `GET /notifications`, `PATCH /read`, `POST /read-all`, WS `notifications` | `notifications` | Live DB | **BROKEN** (IDOR on `/read`; WS fallback polls `/api/events`) |
| WebSocket Real-Time Hook | `useWebSocket.ts` | `WS /api/ws/{events,buses,notifications}` | N/A | Live WS + broken fallback | **BROKEN** (no WS auth; fallback polls `/api/events` & forces `"live"`) |
| Evidence Image Resolver | `getEvidenceImageUrl()` | `/data/evidence` StaticFiles | `events.evidence_url` | Local files | **BROKEN** (`/evidence/...` maps to missing backend `/evidence`) |
| Auth Header Injector | `fetchAPI()` | All API endpoints | N/A | Browser `localStorage` | **BROKEN** (injects `X-API-Key` on all requests; 401 doesn't emit `"auth-changed"`) |
| Edge MJPEG Stream Server | `edge/streaming/server.py` | `:8001/stream` (unwired in FE) | N/A | Raw camera frames | **BACKEND ONLY** (no auth, wildcard CORS, unconsumed by `/command-center`) |

### Table 4: Missing Features

| Feature | Source requirement | Why required | Dependencies | Priority | Recommended implementation |
|---|---|---|---|---|---|
| Trained YOLO & Road-Damage Weights | OR-02, OR-03, OR-04, OR-09 | Without `.pt` files Edge detects nothing and Docker crashes | Annotated RDD2022 + Indian dashcam dataset | **P0** | Download `yolov8n.pt`, train/export `road_damage.pt`, wire V4 ROI classifier (`DAMAGED_ROAD` recall `>= 0.65`) |
| Binary Evidence Upload API | OR-15, PPT S3 | Remote command dashboard cannot inspect local edge disk images | `POST /api/evidence`, `UploadQueue` | **P0** | Add authenticated multipart upload endpoint returning `/data/evidence/...` URL |
| Waterlogging Detection | OR-08, PPT S2/S7 | Explicit official SIH road-hazard requirement | Labeled monsoon road dataset + YOLO/seg model | **P1** | Train waterlogging segmentation/detection class and map to `WATERLOGGING -> DRAINAGE` |
| Missing Road Divider Detection | OR-05 | Explicit official SIH infrastructure requirement | Labeled Indian road geometry dataset | **P1** | Train lane/divider presence detector or CV lane-gap detector |
| Missing / Damaged Zebra Crossing | OR-06 | Explicit official SIH infrastructure requirement | Crosswalk dataset + YOLO/seg class | **P1** | Train crosswalk wear/missing detector at intersections |
| Hit-and-Run & Collision Detection | OR-13 | Explicit official SIH safety requirement | Multi-object tracking + trajectory anomaly | **P1** | Implement sudden deceleration/impact + fleeing-vehicle tracking trigger in `edge/main.py` |
| Dedicated License Plate Detector | OR-14 | Full-vehicle OCR fails at road distances | Plate bounding-box YOLO model + PaddleOCR | **P1** | Run two-stage vehicle -> plate crop -> PaddleOCR pipeline |
| True PostGIS Queries & DB Chunks | OR-17, PPT S3/S5 | Enables indexed city-scale clustering & arbitrary corridors | Fixed `3a4b5c6d7e8f` migration, `GeoAlchemy2` | **P1** | Persist `geog` on inserts, query via `ST_DWithin`, store road chunks in DB |
| Leaflet GIS Heatmap Layer | OR-18, PPT S2 | Congestion heatmap currently only exists as Recharts bar chart | `leaflet.heat` + `/api/traffic/heatmap` | **P1** | Add toggleable congestion/defect density heatmap layer on `/map` |
| Automated Frontend & CI Edge Tests | Quality / DevOps | Zero frontend/E2E coverage; CI skips Edge tests | Playwright / Vitest / `ci.yml` | **P1** | Add `edge/tests` job to `ci.yml` and Playwright smoke suite for critical UI flows |
| Edge Auto-`CLEAR` Verification | PPT S3/S5 | Closes multi-bus verification loop without manual UI clicks | Edge GPS + `GET /api/issues` active radius | **P2** | Poll nearby open issues in Edge; emit `POST /api/verification` (`CLEAR`) when clear |
| Congestion-Weighted Repair Priority | PPT S5 | Prioritizes repairs on high-traffic bottlenecks | `TrafficRecord` + `issue_service.py` | **P2** | Multiply/elevate issue priority score using corridor congestion score |
| Cabin Overcrowding Detection | PPT S5 | Cabin camera passenger density alerting | Cabin feed + person-counting YOLO + threshold | **P3** | Run person count on `CABIN` camera feed and emit real counts to `/api/sensing` |
| Illegal Dumping Detection | PPT S5 | Garbage overflow alerting + `SANITATION` routing | Trash/dumping dataset + `SANITATION` dept | **P3** | Add dumping class + `SANITATION` department mapping |
| Video Stabilization & Encryption | PPT S8 | Mitigates bus vibration; protects data in transit/rest | OpenCV ORB/ECC + TLS + queue encryption | **P3** | Add optional frame stabilization; enforce WSS/HTTPS and encrypted edge storage |

### Table 5: Extra Innovations

| Innovation | Official requirement or extra | Existing implementation | Value | Recommendation |
|---|---|---|---|---|
| Road Chunking (500m vs 100m) | Extra (Master Context / PPT) | `road_chunking_service.py` (206 Pune chunks, PCI score, `/map` overlay) | High — turns point defects into actionable maintenance segments | Move chunks into PostgreSQL/PostGIS, add 100m option, fix dispatch auth & JSONB update |
| Multi-Bus Consensus & Auto-Verify | Extra (PPT S3/S5) | `consensus_engine.py` + `verification_service.py` (3 CLEAR resolve, 2 DETECTED reopen) | Very High — core differentiator preventing single-bus false positives | Add GPS proximity check on verification and Edge auto-`CLEAR` client |
| Auxiliary V2–V4 Classifiers & Human Review | Extra (Codebase) | `issue_classifier*.py` + `POST /issues/{id}/classification-review` + `/issues/[id]` UI | High — decouples 4/5-class triage from 9-class YOLO | Fix `DAMAGED_ROAD` recall (`>= 65%`), export weights, and wire into `edge/main.py` |
| Multi-Stage Edge Fusion | Extra (Codebase) | `RoadSegmenter` + `AreaValidator` + `TemporalValidator` + `ConfidenceFusionEngine` | High — cuts non-road false positives | Fix `TemporalValidator -> EventEngine` double-gating bug |
| 21-Step SIH Judge Demo | Extra (Codebase) | `api/demo.py` + `/demo` + `judge_demo.py` | Medium — helpful for hackathon presentation | Enforce `demo_guard` strictly so it cannot mutate production DBs |
| Cabin Overcrowding & Illegal Dumping | Extra (PPT S5) | Not implemented (`inside_passengers` mocked) | Medium — expands municipal value | Implement only after all P0/P1 official SIH26124 features work |

### Table 6: Technical Issues

| Issue | File and line | Severity | Description | Recommended fix |
|---|---|---|---|---|
| **ISS-01** | `models/`, `edge/inference/yoloframe.py:148-169`, `edge/docker-entrypoint.sh:10-20` | **CRITICAL** | Zero `.pt`/`.onnx` model weights exist on disk; V2–V4 classifiers not imported in `edge/main.py` | Provision `yolov8n.pt` + trained `road_damage.pt`; wire V4 ROI classifier after retraining |
| **ISS-02** | `edge/main.py:476-506`, `edge/validation/temporal_validator.py:157-159`, `edge/events/engine.py:123-124` | **CRITICAL** | `TemporalValidator` emits 1/track -> `EventEngine` requires 2 within 3s, dropping single defect tracks | Bypass `min_observations` in `EventEngine` for `TemporalValidator`-confirmed detections |
| **ISS-03** | `frontend/lib/api.ts:51`, `backend/app/api/deps.py:118-122` | **CRITICAL** | Frontend bundles `NEXT_PUBLIC_EDGE_API_KEY` and sends `X-API-Key` on all calls before JWT | Remove `X-API-Key` from frontend `fetchAPI`; enforce JWT on user routes, `X-API-Key` on edge routes |
| **ISS-04** | `backend/app/api/chunks.py:87-156`, `backend/app/api/demo.py:491-502` | **CRITICAL** | Zero auth on `POST /chunks/{id}/dispatch` and `POST /demo/continuous/{start,stop}` | Add `require_authority` to dispatch and `require_admin` + `demo_guard` to all `/demo/*` |
| **ISS-05** | `backend/app/api/deps.py:45-81`, `render.yaml:13-24`, `backend/app/__init__.py:72` | **CRITICAL** | `DEMO_MODE=true` auto-auths any request/forged token as `admin`; `render.yaml` enables `DEMO_MODE=true` | Set `PRODUCTION=true`, `DEMO_MODE=false` in `render.yaml`; skip seeding in production |
| **ISS-06** | `frontend/app/live/page.tsx:333-353` | **CRITICAL** | `useEffect` resets on `sequenceIndex` change, auto-creating `POTHOLE` events every `1.5s` | Disable auto-ingest by default and decouple `sequenceIndex` via `useRef` |
| **ISS-07** | `.dockerignore:10`, `Dockerfile.edge:21` | **CRITICAL** | `.dockerignore` excludes `models/`, breaking `Dockerfile.edge` `COPY models/ ./models/` | Remove `models/` exclusion from `.dockerignore` |
| **ISS-08** | `backend/alembic/versions/3a4b5c6d7e8f_postgis_geometry_columns.py:41-52`, `backend/app/services/issue_service.py:90-124` | **HIGH** | Migration checks `pg_extension` before `CREATE EXTENSION postgis`; `issue_service` ignores `use_postgis` | Check `pg_available_extensions` / create extension first; populate & query `geog` via `ST_DWithin` |
| **ISS-09** | `edge/tracking/bytetrack_engine.py:160-180,305-336` | **HIGH** | `bytetrack` uninstalled; IoU ignores `class_name`; `_absorb_bytetrack` resets `bt_map = {}` every frame | Persist `self._bt_id_map` and enforce `class_name` equality |
| **ISS-10** | `backend/app/services/continuous_sensing.py:108,173-181,190` | **HIGH** | Missing `evidence_url` causes `TypeError`; string `route_id` crashes UUID FK | Pass `evidence_url=None`, query `Route.id` UUID, use unique `event_id` |
| **ISS-11** | `frontend/app/map/page.tsx:269-481`, `frontend/lib/api.ts:2,108` | **HIGH** | Stored XSS via unescaped HTML strings in Leaflet popups + JWT in `localStorage` | Escape HTML / build DOM nodes safely; move tokens to `HttpOnly` cookies |
| **ISS-12** | `backend/app/api/issues.py:262,319`, `backend/app/api/notifications.py:38-54` | **HIGH** | `VIEWER` can patch/assign issues; `PATCH /notifications/{id}/read` lacks `user_id` check | Use `require_authority` on issues; filter notification update by `_user.id` |
| **ISS-13** | `backend/app/api/chunks.py:125-129`, `backend/app/api/issues.py:103-105` | **HIGH** | In-place `metadata_json` mutation lost on commit; `chunk_id` filtered after SQL `limit`/`offset` | Reassign dict / `flag_modified`; filter `chunk_id` before pagination |
| **ISS-14** | `backend/app/api/events.py:126`, `backend/app/api/incidents.py:38`, `backend/tests/test_event_ingestion.py:98-105` | **HIGH** | Duplicate `event_id`/`incident_id` raises unhandled 500 `IntegrityError`; test swallows exception | Handle duplicate `event_id` idempotently (200/409); assert HTTP status in test |
| **ISS-15** | `edge/main.py:728`, `edge/events/upload_queue.py:83-88`, `frontend/lib/api.ts:5-12` | **HIGH** | Binary evidence not uploaded; `mark_failed()` drops exhausted items; `/evidence` vs `/data/evidence` 404 | Add `POST /api/evidence`; append to `_dead_letters` in `mark_failed()`; standardize `/data/evidence` |
| **ISS-16** | `backend/app/websocket/{handlers,manager}.py`, `edge/streaming/server.py:55-64` | **HIGH** | Zero WS/MJPEG auth; `ConnectionManager` lacks lock & leaks keys; double broadcasts | Require JWT on WS & MJPEG; lock `active_connections`; deduplicate broadcasts |
| **ISS-17** | `.github/workflows/ci.yml:34,53`, `scripts/seed_demo.py:4` | **MEDIUM** | CI sets `JWT_SECRET_KEY` instead of `SECRET_KEY`, missing `PYTHONPATH=..`; `seed_demo.py` is bash | Fix `ci.yml` env & `PYTHONPATH`, add `edge/tests`, rename `seed_demo.py` to `.sh` |
| **ISS-18** | `backend/app/__init__.py:64-81`, `backend/docker-entrypoint.sh:6` | **MEDIUM** | Backgrounded `create_all` races with backgrounded `alembic upgrade head` | Run `alembic upgrade head` synchronously before `exec uvicorn` |
| **ISS-19** | `edge/gps/phone_gps.py:59-65`, `edge/gps/simulated.py:123-129` | **MEDIUM** | `GPSData.fixed` stays `False`, breaking `RouteHistory.recent(only_fixed=True)` | Set `fixed=True` when valid coordinates are obtained |
| **ISS-20** | `frontend/hooks/useWebSocket.ts:124-157`, `frontend/app/page.tsx:211-213`, `frontend/app/map/page.tsx:521` | **MEDIUM** | Fallback poller fakes `"live"` via `/api/events`; `/` freezes after 100 WS msgs; `/map` misses `zoom` dep | Poll per-channel without faking `"live"`; trigger refresh in `onMessage`; add `zoom` dep |
| **ISS-21** | `frontend/app/issues/page.tsx:230-239,409`, `backend/app/api/issues.py:48-107` | **MEDIUM** | `GET /issues` omits `evidence_urls`; frontend filters `status` on `DETECTED`/`CONFIRMED` (`0`) | Populate primary `evidence_urls` in list; filter by `consensus_level` or valid `IssueStatus` |
| **ISS-22** | `backend/app/models/bus.py:87`, `backend/app/models/event.py:69`, `backend/app/services/verification_service.py` | **LOW** | `GPSPoint.timestamp` is `String(50)`; `track_id` Integer/BigInteger drift; no GPS check in verification | Migrate `timestamp` to `DateTime`, align `track_id`, enforce GPS radius on verification |

*(End of Audit Report)*
