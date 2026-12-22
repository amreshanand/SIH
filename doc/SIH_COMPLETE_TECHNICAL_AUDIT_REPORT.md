# COMPLETE TECHNICAL AUDIT REPORT — SIH 2026 SINGULARITY (UrbanSense AI)

**Project:** AI-Powered Mobile Urban Intelligence Platform Using Public Transport Fleet (UrbanSense AI)  
**Problem Statement ID:** SIH26124  
**Team:** SINGULARITY  
**Repository Audited:** `/Users/arpit/Desktop/SIH/SIH` (branch `main`, HEAD `8ed7324`)  
**Audit Date:** 2026-12-18  
**Audit Mode:** Strictly read-only, non-destructive source, config, schema, model, and static verification  

---

## 1. Executive Summary

UrbanSense AI implements a conceptually strong three-tier urban sensing architecture: an **Edge AI pipeline** (`edge/`) running on buses, a **FastAPI + PostgreSQL backend** (`backend/`) managing spatial clustering, authority assignment, and multi-bus verification, and a **Next.js 16 + Leaflet Command Center** (`frontend/`).

However, **an end-to-end source-level audit reveals a large gap between architectural documentation and actual runtime reality**:

1. **Zero Trained Model Weights on Disk & Unwired Classifiers:** A recursive scan of the repository found **0 model weight files** (`.pt`, `.pth`, `.onnx`, `.engine`, `.weights`, `.h5`, `.tflite`, `.bin`). Neither `models/yolov8n.pt` nor `models/road_damage.pt` nor the V2/V3/V4 classification weights exist in the repo. Furthermore, V2/V3/V4 image classifiers (`edge/inference/issue_classifier*.py`, `roi_extractor.py`) are **not imported or invoked anywhere** in `edge/main.py`, and V4 itself failed its own deployment safety gate (`DAMAGED_ROAD` recall `49.09%` vs `>= 65%` threshold in `models/classification/v4/V4_DEPLOYMENT_DECISION.md:10`).
2. **Broken Edge Detection-to-Event Link (Double-Gating Bug):** In `edge/main.py:476-506`, `TemporalValidator` emits each confirmed `track_id` **exactly once** (`cand.is_confirmed = True`), and passes that single emission to `EventEngine.process_detection()`, which requires `min_observations = 2` within `3.0s`. Consequently, **a single confirmed road-defect track never emits an event on its own**.
3. **ByteTrack & Road Segmentation Fallbacks:** `bytetrack` is commented out in `edge/requirements-ml.txt:16` (falling back to class-blind IoU matching), and even if installed, `_absorb_bytetrack()` (`edge/tracking/bytetrack_engine.py:305-336`) resets `bt_map = {}` on every call, breaking track ID persistence. `RoadSegmenter` runs with `enable_seg_model=False` (`edge/main.py:138`), using a static trapezoid + HSV asphalt mask.
4. **PostGIS Is Never Actually Used at Runtime:** Although `docker-compose.yml` uses `postgis/postgis:16-3.4` and migration `3a4b5c6d7e8f` defines `geog geography(Point, 4326)` columns, `3a4b5c6d7e8f_postgis_geometry_columns.py:42-51` checks `pg_extension` *before* `CREATE EXTENSION IF NOT EXISTS postgis` (making extension creation unreachable on fresh DBs), ORM models define zero `Geography`/`Geometry` columns, and `issue_service.py:90` reads `use_postgis = await postgis_available(db)` and **never uses it**, always executing Python Haversine clustering.
5. **Critical Security & Auth Flaws:**
   - `frontend/lib/api.ts:51` bundles `NEXT_PUBLIC_EDGE_API_KEY` (default `"urbansense-edge-key-change-me"`) into client JS and injects `X-API-Key` on every frontend API call; `backend/app/api/deps.py:119-121` checks `X-API-Key` *before* JWT, letting any unauthenticated browser visitor impersonate `"edge"`.
   - `POST /api/chunks/{chunk_id}/dispatch` (`backend/app/api/chunks.py:87-156`) and `POST /api/demo/continuous/{start,stop}` (`backend/app/api/demo.py:491-502`) have **zero authentication**.
   - `PATCH /api/issues/{id}` and `POST /api/issues/{id}/assign` (`backend/app/api/issues.py:262,319`) only require `require_auth`, allowing `VIEWER` users to assign/mutate issues; `PATCH /api/notifications/{id}/read` (`backend/app/api/notifications.py:38-54`) lacks an ownership filter (IDOR).
   - `app/map/page.tsx:269-481` interpolates unescaped backend strings into Leaflet HTML popups (Stored XSS risk), paired with JWTs stored in `localStorage`.
   - `render.yaml:13-24` deploys with `DEMO_MODE=true` (which bypasses JWT verification as `admin` in `deps.py:45-81`), `PRODUCTION=false`, default `EDGE_API_KEY`, and `CORS_ORIGINS="*"`.
6. **Frontend Live/Command-Center Simulation & Data Mutation:** `/command-center` plays 5 hardcoded local MP4s with a static CSS bounding box (`"POTHOLE 0.88 (76.4cm)"`), `/` hardcodes `FLEET_STATUS` and masks empty API results with `DEFAULT_DEMO_*`, and `/live` triggers a `useEffect` loop (`app/live/page.tsx:336-353`) that auto-creates `POTHOLE` events in the backend every `1.5s` whenever visited.
7. **Deployment & CI Blockers:** `.dockerignore:10` excludes `models/`, breaking `Dockerfile.edge:21` (`COPY models/ ./models/`). `.github/workflows/ci.yml:53` runs `from backend.app.api.router import ...` inside `working-directory: backend` without `PYTHONPATH=..`, and `ci.yml:34` sets `JWT_SECRET_KEY` instead of `SECRET_KEY`. `scripts/seed_demo.py` is actually a bash script causing a Python `SyntaxError`.

**Overall Readiness Assessment:** **4.4 / 10 (Functional Prototype / Demo Platform — NOT Production-Ready)**.

---

## 2. Project Overview

| Attribute | Value |
|---|---|
| **Platform Name** | UrbanSense AI |
| **Problem Statement** | SIH26124 — AI-Powered Mobile Urban Intelligence Platform Using Public Transport Fleet |
| **Team** | SINGULARITY |
| **Core Stack** | Python 3.12, FastAPI, SQLAlchemy 2 (Async/asyncpg), Alembic, PostgreSQL 16 (+ optional PostGIS 3.4), Next.js 16.3.3, React 19.2.8, TypeScript 5, Tailwind CSS v4, Leaflet 1.9.4, Recharts 3.10.1, OpenCV, Ultralytics YOLOv8, PyTorch, PaddleOCR/EasyOCR |
| **Target Lifecycle** | `DETECT -> REPORT -> ASSIGN -> ACT -> VERIFY -> RESOLVE -> REOPEN` |
| **Primary Geographic Focus (Current Code)** | Hardcoded Pune metropolitan corridors (`road_chunking_service.py:65-175`, `data/gps/pune_route.json`, `seed/demo_data.py`, `app/map/page.tsx:125`) |

---

## 3. Repository Structure Analysis

### 3.1 Top-Level Directory & File Purpose

| Path | Purpose | Audit Observations |
|---|---|---|
| `backend/` | FastAPI REST + WebSocket API, SQLAlchemy models, Alembic migrations, services, pytest suite | Well-organized layered layout (`api/`, `schemas/`, `models/`, `services/`, `core/`, `database/`, `websocket/`). Contains 10+ unused imports and several dead/divergent helpers. |
| `frontend/` | Next.js 16 App Router dashboard (20 `page.tsx` routes), Leaflet GIS, Recharts analytics | `node_modules/` not installed in workspace; `public/videos/` (127 MB) and `public/evidence/` (40 files, 37 unreferenced) bloat repo/Docker image. |
| `edge/` | Bus onboard CV pipeline (`main.py`), camera sources, GPS providers, ByteTrack/IoU tracker, OCR, validation, upload queue, MJPEG server | `edge/main.py` rewrites the older mock pipeline, leaving legacy mock modules (`vehicle_detector.py`, `vehicle_tracker.py`) and unused `model_mode` settings behind. |
| `models/` | Training scripts, dataset manifests, V1–V4 classification research & evaluation reports | **Contains 0 actual `.pt`/`.onnx` weight files** (all gitignored). Holds extensive V2/V3/V4 experimental markdown/JSON reports and split CSVs. |
| `benchmarks/` | Video benchmark harness (`rad_video_benchmark.py`) and evaluation reports | `benchmark_manifest.json` has placeholder URLs (`?v=sample_pune_potholes`); `reports/evaluation_report.json` comes from synthetic unit test `backend/tests/test_real_world_benchmark.py`. |
| `data/` | Runtime/seed artifacts: `events_queue.json`, `evidence/` (1,582 `.webp` files), `gps/pune_route.json`, `postgis_init/01-postgis.sql`, `rad_dataset/`, `videos/` | Committed runtime state (`data/events_queue.json` is 595 KB of `UPLOADED`/`DEAD_LETTER` IDs; `data/videos/` only holds incomplete `bus_dashcam.f398.mp4.part`). |
| `scripts/` | Setup, model download, dataset prep, `judge_demo.py`, `test_full_flow.py`, `seed_demo.py` | `scripts/seed_demo.py` is a bash script with a `.py` extension (`SyntaxError` line 4). `judge_demo.py` prints hardcoded benchmark numbers. |
| Root docs & DevOps | `README.md`, `ARCHITECTURE.md`, `CURRENT_STATE.md`, `FINAL_IMPLEMENTATION_PLAN.md`, `API_FRONTEND_CONTRACT_AUDIT.md`, `Dockerfile.*`, `docker-compose.yml`, `render.yaml`, `.github/workflows/ci.yml` | Documentation spans multiple iterations (`CURRENT_STATE.md` & `FINAL_IMPLEMENTATION_PLAN.md` predate V2/V3/V4 classifiers and edge refactor; `ARCHITECTURE.md` contradicts `.env.example` and code). |

### 3.2 Duplicate, Unused, Obsolete, or Misplaced Files

1. **Misplaced bash script as Python:** `scripts/seed_demo.py:1-30` contains bash (`SCRIPT_DIR="$(cd ...)"`), causing `SyntaxError` if invoked with `python`.
2. **Incomplete download committed/present in workspace:** `data/videos/bus_dashcam.f398.mp4.part` (103 MB partial download).
3. **Committed runtime queue & 1,582 evidence thumbnails:** `data/events_queue.json` (594,987 bytes) and `data/evidence/EVT-BUS-001-*.webp` (1,582 files).
4. **Unreferenced frontend media assets:** 37 of 40 files in `frontend/public/evidence/` (including `bus_preview.mp4`, 3.3 MB), plus `logo-badge.png`, `logo-dark-mode.png`, `logo-original.png`, `logo-transparent.png`, `app/favicon.ico`, `app/icon.png`, and Next.js template SVGs.
5. **Legacy/superseded Edge & Model code:**
   - `edge/detection/vehicle_detector.py` (`MockDetector`, `VehicleDetector`), `edge/tracking/vehicle_tracker.py` (`MockTracker`, `VehicleTracker`), `edge/detection/road_defect.py` (`MockRoadDefectDetector`) — superseded by `edge/inference/yoloframe.py` and `edge/tracking/bytetrack_engine.py`, not imported by `edge/main.py`.
   - `edge/inference/issue_classifier.py` (V2), `issue_classifier_v3.py` (V3), `issue_classifier_v4.py` (V4), `roi_extractor.py` — never imported by `edge/main.py` or any runtime entrypoint.
   - `models/classification/` contains 3 generations (`src/` V1/V2, `v3/`, `v4/`) with overlapping training/eval scripts and no weights.
6. **Unused frontend modules:** `frontend/lib/youtube.ts`, unused `react-leaflet` dependency in `frontend/package.json:17`.

### 3.3 Circular Dependencies & Coupling

- **Internal circular imports:** Static AST DFS over `backend.app` and `edge` found **0 internal import cycles** in either package.
- **Cross-boundary coupling:**
  - `Dockerfile.backend:13` copies `edge/` into the backend image (`COPY edge/ ./edge/`) because `backend/app/api/health.py` and `backend/tests/test_real_world_benchmark.py` reference edge/model paths or edge modules.
  - `backend/app/services/road_chunking_service.py` hardcodes Pune corridor geometry in Python rather than storing corridors/chunks in PostgreSQL/PostGIS.
  - `backend/app/api/issues.py:257-372` and `backend/app/api/chunks.py:87-156` duplicate issue transition & department-routing logic instead of centralizing all transitions in `issue_service.py`.

---

## 4. Existing Architecture

### 4.1 Intended vs. Actual Runtime Architecture

```
[Phone / Webcam / File / RTSP / YouTube]
        │
        ▼ (edge/main.py — EdgePipeline)
[FrameInferenceEngine: YOLOv8n + road_damage.pt] ──(MISSING WEIGHTS -> returns [] + 30s backoff)
        │
        ▼
[RoadSegmenter (static trapezoid+HSV, seg model disabled)] + [ByteTrackEngine (IoU fallback; class-agnostic)]
        │
        ▼
[AreaValidator] ──► [TemporalValidator (1 emit/track)] ──► [EventEngine (needs 2 emits/3s -> DROPS SINGLE TRACKS!)]
        │                                                            │
        │ (V2/V3/V4 classifiers NOT wired)                           ▼
        │                                                  [EvidenceCapture (.jpg/.webp local disk only)]
        │                                                            │
        ▼                                                            ▼
[MjpegStreamServer :8001 (no auth)]                        [EventUploadQueue -> data/events_queue.json]
                                                                     │ HTTP POST /api/events (X-API-Key)
                                                                     ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ FASTAPI BACKEND (backend/app/__init__.py)                                                        │
│  • 17 API routers under /api + /health + / + /data/evidence static mount                        │
│  • 4 WebSocket channels (/api/ws/{events,camera/{id},buses,notifications}) — NO AUTH             │
│  • Issue clustering (Python Haversine; PostGIS geog columns unused)                              │
│  • Multi-bus verification (3 CLEAR -> RESOLVED; 2 DETECTED -> REOPENED)                          │
│  • ContinuousSensingService (synthetic loop when DEMO_MODE=true or /demo/continuous/start)       │
└───────────────────────────────────────┬──────────────────────────────────────────────────────────┘
                                        │ asyncpg (PostgreSQL 16; SQLite incompatible)
                                        ▼
                           [18 SQLAlchemy Tables + 9 Alembic Migrations]
                                        │ REST + WebSocket
                                        ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ NEXT.JS 16 FRONTEND (20 App Router routes, port 3000)                                            │
│  • Sends hardcoded/env NEXT_PUBLIC_EDGE_API_KEY on every request                                 │
│  • /live auto-ingests synthetic events; /command-center plays local MP4s + static CSS bbox       │
│  • /map renders Leaflet markers, routes, and 500m chunks (stored XSS in HTML popups)             │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 5. Backend Audit

### 5.1 API Route Inventory & Auth Coverage

FastAPI mounts `api_router` under `/api` (`backend/app/api/router.py:25-44`) plus `health_router` and root routes (`backend/app/__init__.py:128-152`):

- **Health & System (`app/__init__.py`, `api/health.py`):** `GET /health`, `GET /`, `GET /api/system/spatial`, `GET /api/system/models`, `GET /api/system/health` (all unauthenticated).
- **Auth (`api/auth.py`):** `POST /api/auth/login`, `POST /api/auth/register` (unauthenticated; rate-limited via `AuthRateLimitMiddleware`).
- **Admin (`api/admin.py`):** `GET /api/admin/users`, `POST /api/admin/users`, `PATCH /api/admin/users/{user_id}/role`, `GET /api/admin/audit-logs` (`require_admin`).
- **Events (`api/events.py`):** `POST /api/events` (`edge_or_user` + `rate_limit_events`), `GET /api/events`, `GET /api/events/{event_id}` (unauthenticated GETs).
- **Issues (`api/issues.py`):** `GET /api/issues`, `GET /api/issues/{issue_id}`, `GET /api/issues/{issue_id}/timeline`, `GET /api/issues/{issue_id}/resolution-history` (unauthenticated); `PATCH /api/issues/{issue_id}`, `POST /api/issues/{issue_id}/assign` (`require_auth` — allows `VIEWER`!); `POST /api/issues/{issue_id}/classification-review` (`require_authority`).
- **Road Chunks (`api/chunks.py`):** `GET /api/chunks`, `GET /api/chunks/summary`, `GET /api/chunks/{chunk_id}`, `GET /api/chunks/{chunk_id}/manifest`, **`POST /api/chunks/{chunk_id}/dispatch` (NO AUTH!)**.
- **Incidents (`api/incidents.py`):** `POST /api/incidents` (`edge_or_user`), `GET /api/incidents`, `GET /api/incidents/{incident_id}`.
- **Buses & Routes (`api/buses.py`):** `POST /api/buses` (`require_admin`), `POST /api/buses/routes` (`require_admin`), `POST /api/buses/{bus_id}/telemetry` (`edge_or_user`), `GET /api/buses`, `/locations`, `/{bus_id}`, `/{bus_id}/location`, `/{bus_id}/cameras`, `/routes/all`.
- **Verification (`api/verification.py`):** `POST /api/verification` (`edge_or_user` + `rate_limit_verification`), `GET /api/verification/issue/{issue_id}`.
- **Notifications (`api/notifications.py`):** `GET /api/notifications`, `PATCH /api/notifications/{notification_id}/read` (missing `user_id` ownership check!), `POST /api/notifications/read-all` (`require_auth`).
- **Dashboard, Traffic, Analytics, Authorities:** `GET /api/dashboard/stats`, `GET /api/traffic`, `GET /api/traffic/heatmap`, `GET /api/analytics/{insights,road-health,route-performance,od-matrix,route-delays,infrastructure,defect-trends,classification-summary}`, `GET /api/authorities` (all unauthenticated).
- **Streaming & Sensing (`api/streaming.py`, `api/sensing.py`):** `GET /api/stream/{camera,status,fleet}` (unauthenticated; `camera` returns 501 stub; `status` and `fleet` fall back to synthetic math/demo data); `POST /api/sensing/sessions/{start,update,close}` (`edge_or_user`), `GET /api/sensing/sessions[/active]`.
- **Demo (`api/demo.py`):** `POST /api/demo/{seed,reset,sih}` (`require_admin` + `demo_guard`); `POST /api/demo/{step,run}` (`require_admin`, missing `demo_guard`); **`GET /api/demo/status` & `POST /api/demo/continuous/{start,stop}` & `GET /api/demo/continuous/status` (NO AUTH, NO `demo_guard`!)**.

### 5.2 Backend Findings (Bugs, Broken Logic, & Divergences)

1. **Guaranteed `TypeError` & FK Crash in `ContinuousSensingService`:**
   - `backend/app/services/continuous_sensing.py:173-175` calls `process_verification(..., confidence=0.92, db=db)` without required argument `evidence_url` (`verification_service.py:23`), throwing `TypeError` every 5th cycle when an open issue exists.
   - `continuous_sensing.py:108` constructs `Bus(bus_number=bus_number, status="ACTIVE", route_id="PUNE-BRT-1")`, passing string `"PUNE-BRT-1"` to a `UUID` FK column (`models/bus.py:49-51`), crashing on unseeded DBs.
   - `continuous_sensing.py:181` reads `verify_res.get("detection_result")`, which `process_verification()` never returns (`verification_service.py:154-160`).
2. **Lost JSONB Update in Chunk Dispatch (`backend/app/api/chunks.py:125-129`):** Mutating `issue_model.metadata_json["work_order_id"] = ...` in place without reassigning the dict or calling `flag_modified` fails to mark the SQLAlchemy JSONB column dirty when `metadata_json` is already non-empty, silently losing `work_order_id`, `dispatched_at`, and `chunk_id` on commit. Line `137` also hardcodes `old_value={"status": "OPEN"}` regardless of actual prior status.
3. **Broken `chunk_id` Pagination (`backend/app/api/issues.py:103-105`):** Filters `chunk_id` in Python *after* SQL `.offset(skip).limit(limit)` and `count_q`, producing incorrect `total` counts and truncated/empty pages.
4. **Unhandled `IntegrityError` (HTTP 500) on Duplicate Event/Incident/Issue IDs:**
   - `POST /api/events` (`events.py:126-127`) and `POST /api/incidents` (`incidents.py:38-40`) insert unique slugs (`event_id`, `incident_id`) without pre-check or `IntegrityError` catch.
   - `continuous_sensing.py:190-191` and `api/demo.py:227-229` generate 5-digit `event_id` suffixes via `int(time.time() * 1000) % 100000`, colliding under bursts.
   - `issue_service.py:209-218` generates sequential `RS-2026-XXXXXX` IDs via count/check-then-insert (TOCTOU race under concurrent requests).
5. **Broken 30m Same-Track Merge Check (`backend/app/services/issue_service.py:127`):** Checks `issue_meta.get("bus") == bus_str`, but `"bus"` is never written to `Issue.metadata_json` (only `distinct_buses_observed` is updated at line 238).
6. **Multi-Commit Transaction Fragility (`backend/app/api/events.py`):** A single `POST /api/events` performs 4+ separate `db.commit()` calls (`events.py:127`, `traffic_service.py:111`, `events.py:170`, `issue_service.py:196/292` or `incident_service.py:77`, plus per-user commits in `notification_service.py:28`). `events.py:171-173` catches audit exceptions without `rollback()`, risking a poisoned session for subsequent issue creation.
7. **Startup Schema/Seed Race (`backend/app/__init__.py:64-81`):** Launches `asyncio.create_task(_init_database())` calling `Base.metadata.create_all` and `seed_demo_data(db)` in the background while Uvicorn begins accepting traffic—simultaneously racing with `backend/docker-entrypoint.sh:6` which backgrounds `alembic upgrade head`. Also, `seed_demo_data(db)` runs automatically even when `demo_mode=False` and `production=True`.
8. **Conflicting Domain Logic & Untyped Outputs:**
   - Department routing differs between `api/chunks.py:101-111` (`TRAFFIC_ENGINEERING`) and `services/issue_service.py:45-68` (`TRAFFIC_INFRASTRUCTURE`).
   - Road health scoring differs between `api/analytics.py:24-60` (severity-weighted) and `services/insights.py:116-133` (unweighted).
   - `issue_service.py:313` passes `event.bus_id` (a `UUID`) into `notification_service.py:47` (`bus_id: str`), rendering `"Detected by <UUID>"` in notifications.
   - `api/events.py:97` skips validating `metadata_json["classification"]` if `payload.classification is None`, yet `EventResponse` / `IssueResponse` validates it on output—malformed client JSON can cause `ResponseValidationError` (500).
   - `api/buses.py:117-127,209-216` only accept UUIDs for `bus_id`, whereas `get_bus_location` (`:130-148`) and `events.py` accept `bus_number` too.
9. **Stubbed & Simulated Endpoints:** `GET /api/stream/camera` (`streaming.py:92-104`) returns HTTP 501; `GET /api/stream/status` (`:158-228`) uses `math.sin`/`math.cos` for vehicle counts; `GET /api/stream/fleet` (`:231-352`) returns hardcoded `DEMO_FLEET` even when `demo_mode=False`.

---

## 6. Frontend Audit

### 6.1 Routing, Shell & Auth State

- **20 App Router pages** (`frontend/app/*/page.tsx`) wrapped in `app/layout.tsx:26-65`, which renders `<Sidebar />` and `<TopHeader />` on **all** pages including `/login`.
- **No `middleware.ts` and no server-side session checks.** Only `/admin` (`admin/page.tsx:36`) and `/verification` (`verification/page.tsx:175-184`, any role including `VIEWER`) gate actions client-side. `/audit-logs`, `/demo`, `/settings`, `/map` dispatch, and `/issues/[id]` mutations expose UI without route-level guards.
- **`lib/api.ts:81-84` 401 bug:** On `401`, `fetchAPI` clears `localStorage` but fails to dispatch `"auth-changed"`, leaving `UserProfileChip`, `AdminPage`, and `SettingsPage` showing stale logged-in state.

### 6.2 Live Backend Data vs. Hardcoded/Mock/Simulated Behavior

| Route | Data Reality | Exact Evidence |
|---|---|---|
| `/` (`app/page.tsx`) | **Hybrid / Masked Fallback** | Initializes with `DEFAULT_DEMO_STATS/ISSUES/INCIDENTS/EVENTS` (`:27-150`), never overwrites them if API returns `[]` (`:190,194,198`). **`FLEET_STATUS` radar (`:152-159, 533-549`) is 100% hardcoded.** |
| `/command-center` | **Mostly Simulated** | Fetches `getFleet()` (`:195-200`) and WS alerts (`:173`), but **all 5 videos are hardcoded local MP4s** (`LOCAL_CAMERA_VIDEOS`, `:41-47`), ignoring backend `bus.cameras` URLs; `FRONT` renders a static CSS box `"POTHOLE 0.88 (76.4cm)"` (`:100-116`); aux tiles hardcode `"LIVE 24 FPS"` (`:160`). |
| `/live` (`app/live/page.tsx`) | **Synthetic Auto-Mutator** | Cycles 5 local MP4s (`:34-60`), 3 static images (`:62-81`), and 5 hardcoded Pune pothole scenarios (`:84-145`). Auto-fires `api.createEvent` on mount and timer (`:336-353`). Due to `ingestPotholeEvent` depending on `[sequenceIndex]` (`:333`), every event resets the `useEffect` and re-triggers the `1500ms` `initialTimer`, **flooding the backend every 1.5s** instead of `sensingIntervalSec`. Swallows `400` from `updateIssue` (`:372-375`) and forces `workOrderStep` anyway. Hardcodes `"18.5318°N, 73.8428°E"` in lightbox (`:1015`). |
| `/fleet`, `/map`, `/issues`, `/issues/[id]`, `/incidents`, `/incidents/[id]`, `/traffic`, `/analytics`, `/consensus`, `/verification`, `/authorities`, `/admin`, `/audit-logs`, `/settings`, `/system`, `/demo` | **Live API** (with caveats) | `/map` and `/analytics` fall back to `"103.0 km"`, `206`, `"92.5%"` when chunks haven't loaded. `/issues` and `/authorities` filter on `status === "DETECTED"` / `"CONFIRMED"` (`issues/page.tsx:230-239`, `authorities/page.tsx:10-19`), which are `consensus_level` values, not `IssueStatus` values, so tabs show `(0)`. `/issues` reads `issue.evidence_urls` from `GET /api/issues`, which never populates it (`backend/app/api/issues.py:48-107`), so every card falls back to `"RAD-SNAP"`. `/traffic` defaults empty hours to `avgConfidence: 85` (`traffic/page.tsx:42`). `/verification` hardcodes confidence `0.95` (`verification/page.tsx:31`). |

### 6.3 API Client, Evidence URLs, GIS Map & Code Quality Bugs

1. **Client-Side Edge API Key Injection (`frontend/lib/api.ts:51`):** `fetchAPI` injects `X-API-Key: process.env.NEXT_PUBLIC_EDGE_API_KEY || "urbansense-edge-key-change-me"` on every authenticated call, exposing the edge secret and overriding JWT identity on `edge_or_user` backend endpoints.
2. **Broken Evidence URL Resolution (`frontend/lib/api.ts:5-12`):** `getEvidenceImageUrl("/evidence/...")` rewrites relative paths to `${API_BASE}/evidence/...`, but FastAPI serves static files at `/data/evidence` (`backend/app/__init__.py:152`), causing 404s.
3. **GIS Map Bugs (`frontend/app/map/page.tsx`):**
   - `zoom` / `snapPrecision` is omitted from the marker-layer `useEffect` dependency array (`:521`), so zooming does not re-cluster markers until another state updates.
   - Tears down and rebuilds all markers and 206 chunk polylines every 5s when `getBusLocations` polls, even when viewing another layer.
   - No heatmap layer on `/map` and no evidence thumbnails in popups/manifest modal.
4. **Loading/Error/Empty States:** `/analytics`, `/authorities`, `/incidents`, `/map`, `/command-center`, `/live`, and `/` catch API failures with `.catch(() => {})` or `console.warn` without showing error banners.
5. **TypeScript & Tailwind Issues:** 8+ explicit `any` usages (`app/map/page.tsx:105,191,197,202,206,207,344,1106,1195`, `app/live/page.tsx:328`), dynamic Tailwind class `via-${color}-500/40` (`components/ui/Card.tsx:87`, purged in Tailwind v4), invalid `py-0.2` across 8 files, and `hover:bg-slate-850` (`UserProfileChip.tsx:76`).
6. **Dead Code:** `frontend/lib/youtube.ts`, `react-leaflet` (`package.json:17`), `api.getInsights`, `api.getIssueTimeline`, `api.getBusLocation`, `status` state in `app/live/page.tsx:148`, `buses` state in `app/map/page.tsx:97`.

---

## 7. Edge AI and Computer Vision Audit

### 7.1 Pipeline Stage Verification (`edge/main.py` — `EdgePipeline`)

| # | Pipeline Stage | Status | Implementation & Verification Notes |
|---|---|---|---|
| 1 | **Camera Input** | **FULLY IMPLEMENTED** | `CameraFactory` (`edge/camera/factory.py:18-109`) supports `phone` (MJPEG), `webcam`, `file` (loops infinitely on EOF in `file_video.py:32-34`), `rtsp`, `youtube` (`yt_dlp`/`streamlink`). Multi-cam reads sequentially in one async loop (`main.py:397-398`). Default `video_file_path="data/videos/rad_front.mp4"` is missing; `data/videos/` only has `bus_dashcam.f398.mp4.part`. |
| 2 | **Frame Extraction** | **FULLY IMPLEMENTED** | Reads BGR frame, resizes to `640x480`, paces at `1 / inference_fps` (`10 FPS` default, `main.py:404`). |
| 3 | **YOLO Detection** | **PARTIALLY IMPLEMENTED** | `FrameInferenceEngine` (`edge/inference/yoloframe.py:43-297`) loads `yolov8n.pt` + `road_damage.pt` via `ultralytics`. **Weights do not exist on disk.** `_ModelHandle._load_or_backoff()` backs off 30s and returns `[]`; `docker-entrypoint.sh:10-20` exits with code 1. `inference_engine_format` (`settings.py:84`) is never used. |
| 4 | **Image Classifiers (V2/V3/V4 + ROI)** | **NOT IMPLEMENTED in pipeline** | `issue_classifier.py`, `issue_classifier_v3.py`, `issue_classifier_v4.py`, `roi_extractor.py` have **zero imports/calls** in `edge/main.py`, and their `.pt` checkpoints are absent from disk. |
| 5 | **Road Segmentation** | **PARTIALLY IMPLEMENTED** | `edge/main.py:138` passes `enable_seg_model=False, model_path=None`. Always uses heuristic trapezoid (`horizon_y=0.48*h`) + HSV asphalt thresholding (`road_segmenter.py:83-111`). |
| 6 | **Vehicle Detection & Tracking (ByteTrack)** | **PARTIALLY IMPLEMENTED** | `bytetrack` is commented out in `edge/requirements-ml.txt:16`, so `ByteTrackEngine` falls back to IoU (`>= 0.3`). `_match_to_existing()` (`bytetrack_engine.py:160-180`) ignores `class_name` while `main.py:433` passes `vehicles + defects` together. If `BYTETracker` were installed, `_absorb_bytetrack()` (`305-336`) initializes `bt_map = {}` locally on every frame, **breaking track ID persistence**. |
| 7 | **OCR (PaddleOCR/EasyOCR)** | **PARTIALLY IMPLEMENTED** | Disabled by default (`ocr_enabled=False`, `ocr_provider=OFF`). Only runs inside `_build_incident()` (`main.py:619`), cropping the entire vehicle bbox (`provider.py:43-49`) with no license-plate detector. |
| 8 | **Temporal Validation & Confidence Fusion** | **PARTIALLY IMPLEMENTED (Broken link)** | `AreaValidator` + `ConfidenceFusionEngine` (`60/80` thresholds) + `TemporalValidator` (`min_consecutive_frames=5`, `min_track_age_frames=15`) work individually, **but `TemporalValidator` emits once per track (`cand.is_confirmed=True`), and `main.py:502` feeds that into `EventEngine` (`min_observations=2` within `3.0s`)**, dropping single confirmed tracks! Also `historical_observations=1` is hardcoded (`main.py:493`). |
| 9 | **Evidence Capture** | **FULLY IMPLEMENTED** | Saves annotated `.jpg` + `.webp` thumbnail with EXIF GPS (`edge/evidence/capture.py:30-200`) and 30-day archival. Minor bug: downscaling `annotated` (`capture.py:64-71`) when `w > 1280` happens before drawing `bbox` without scaling `bbox`. |
| 10 | **GPS + Bus ID + Timestamp** | **FULLY IMPLEMENTED** | `PhoneGPSProvider`, `NMEAGPSProvider`, and `SimulatedGPSProvider` (`data/gps/pune_route.json`). Bug: `PhoneGPSProvider` (`phone_gps.py:59-65`) and `SimulatedGPSProvider` (`simulated.py:123-129`) leave `GPSData.fixed=False`, causing `RouteHistory.recent(only_fixed=True)` (`main.py:823`) to return `[]`. `_next_event_id` uses `int(time.time())`, risking 1s collisions on incidents. |
| 11 | **Event Queue & Backend Upload** | **PARTIALLY IMPLEMENTED** | `EventUploadQueue` persists JSON atomically (`events_queue.json`), uses stepped backoff `[1,2,5,10,30]s` with jitter. **Bugs:** `mark_failed()` drops retry-exhausted items instead of adding to `_dead_letters`; `_states` grows unboundedly (595 KB); **binary evidence JPEG/WebP files are never uploaded** (`evidence_url` sends local path `data/evidence/EVT-...jpg`). |
| 12 | **MJPEG Streaming Server** | **FULLY IMPLEMENTED** | `edge/streaming/server.py` serves MJPEG on `0.0.0.0:8001` with **no authentication** and wildcard CORS `*`. |

### 7.2 ML Training, Evaluation & Deployment Reality

- **9-Class YOLO Training (`models/training/selection_report.json:20-33`):** `yolov8n` evaluated on RAD achieved `precision: 0.0`, `recall: 0.0`, `mAP_50: 0.00301` on `RoadDamages` (`overall mAP_50: 0.112`); `yolov8s` validation metrics are `null`.
- **V2 Classifier (`models/classification/MODEL_V2_EVALUATION.json`, `MODEL_V3_AUDIT.md`):** Achieved `95.98%` on clean Kaggle split, but Kaggle pavement images were 100% grayscale while signs/parking were 99% RGB. On real Indian dashcam frames (`data/rad_dataset`), V2 collapsed to **`16.44%` raw pavement recall**, misclassifying `81.51%` (`119/146`) as `Illegal Parking Issues`, and `84.33%` clean-road FP on V4 test data (`V4_EVALUATION_RESULTS.json:1249-1260`).
- **V3 Classifier (`models/classification/v3/MODEL_V3_EVALUATION.json`):** Reduced `Illegal Parking` FP on RAD `RoadDamages` to `2.53%` raw / `0.0%` gated, **but suffered `44.41%` gated pavement false-positive rate on clean traffic distractors** (50% on speed bumps) due to no `CLEAN_ROAD` class. Status: `EXPERIMENTAL`.
- **V4 Classifier (`models/classification/v4/V4_DEPLOYMENT_DECISION.md`, `V4_EVALUATION_RESULTS.json`):** Video-disjoint dataset (`2,668` total, `378` held-out test) with Union-Find dHash/source_group anti-leakage. ROI-based `mobilenet_v3_large` achieved `89.42%` accuracy, `0.8695` Macro-F1, `8.21%` raw (`2.99%` gated) clean-road FP, `2.22%` raw speed-breaker FP, `6.32 ms` CPU latency—**but FAILED Gate 2 (`Worst Class Recall >= 0.65`) with `DAMAGED_ROAD` recall `49.09%` (`27/55`)**, so status remains **`EXPERIMENTAL`**.

---

## 8. Database and GIS Audit

### 8.1 Engine, Schema & Migrations

- **Database Engine (`backend/app/database/session.py:10-21`):** Async SQLAlchemy (`asyncpg`), `pool_size=5`, `max_overflow=10`. Hard-coded to PostgreSQL (`postgresql.UUID`, `postgresql.JSONB` across all 18 models and migrations)—**incompatible with SQLite**.
- **Tables (18 total in `backend/app/models/*`):** `users`, `notifications`, `routes`, `buses`, `cameras`, `gps_points`, `events`, `issues`, `issue_events`, `issue_assignments`, `issue_resolutions`, `incidents`, `vehicle_tracks`, `traffic_records`, `evidence`, `verification_records`, `audit_logs`, `sensing_sessions`.
- **Alembic Chain (9 linear revisions, `191f9df4f7fe` -> `9b0c1d2e3f4a`):** Unbroken single head.
- **Schema Integrity & Drift Defects:**
  1. **Zero `ondelete` cascades** or ORM `cascade` rules on any foreign key (`models/*.py`), risking FK errors on deletes.
  2. **Unused dead tables:** `evidence` (`models/evidence.py`) and `vehicle_tracks` (`models/vehicle_track.py`) are never instantiated or queried by any API or service.
  3. **`sensing_sessions.bus_id`** (`models/sensing.py:21`) is `String(64)` with no FK to `buses.id`; `updated_at` nullability differs from `4b2c3d4e5f6a:38`.
  4. **`gps_points.timestamp`** (`models/bus.py:87`) is `String(50)` instead of `DateTime(timezone=True)`, causing lexicographical `max()` comparison in `api/buses.py:34`.
  5. **Model vs. migration drift:** `events.track_id` is `Integer` in `models/event.py:69` vs `BigInteger` in `7a8b9c0d1e2f:31`; duplicate unique indexes (`ix_events_event_id_unique`, `ix_incidents_incident_id_unique`) exist in migrations but not models; `issues.consensus_level` index name mismatch (`ix_issues_consensus_level` vs `ix_issues_consensus`).

### 8.2 GIS & PostGIS Flow Verification

- **PostGIS Extension Trap (`backend/alembic/versions/3a4b5c6d7e8f_postgis_geometry_columns.py:41-52`):** `upgrade()` runs `if not _postgis_installed(bind): return` *before* `op.execute("CREATE EXTENSION IF NOT EXISTS postgis")`. Unless an external script (like `01-postgis.sql`) already ran `CREATE EXTENSION postgis` in that database, the migration exits early and creates zero `geog` columns or GiST indexes.
- **PostGIS Columns Unused (`backend/app/services/issue_service.py:90-124`):**
  - No SQLAlchemy model declares `geoalchemy2.Geography` or `Geometry` (even though `geoalchemy2` is in `requirements.txt:9`).
  - `issue_service.py:90` checks `use_postgis = await postgis_available(db)` and never uses `use_postgis`, always running degree bbox filtering + Python `haversine_meters()`.
  - `geog` columns are never populated on `Event`/`Issue`/`Incident`/`GPSPoint`/`TrafficRecord`/`VerificationRecord` inserts.
- **Hardcoded City Geometry:** `road_chunking_service.py:65-175` hardcodes 6 Pune corridors (`206` chunks) in Python memory; events outside Pune do not map to any road chunk.

---

## 9. Real-Time Communication Audit

- **WebSocket Channels (`backend/app/websocket/handlers.py:20-61`):** `/api/ws/events`, `/api/ws/camera/{camera_id}`, `/api/ws/buses`, `/api/ws/notifications`.
- **Authentication:** **None** on any WebSocket channel. Any anonymous client can connect to `/api/ws/notifications` or `/api/ws/events`.
- **`ConnectionManager` (`backend/app/websocket/manager.py:9-43`):**
  - Single-process in-memory `dict[str, list[WebSocket]]` (no Redis pub/sub; breaks if scaled beyond 1 Uvicorn worker).
  - **Concurrency hazard:** `broadcast()` iterates `self.active_connections[channel]` across `await conn.send_json(message)` without an `asyncio.Lock` or shallow copy, risking `ValueError` or missed deliveries if `disconnect()` mutates the list concurrently.
  - **Memory leak:** `disconnect()` never deletes empty channel keys (e.g. dynamic `camera:{camera_id}`). `handlers.py` only catches `WebSocketDisconnect`, not general exceptions in `receive_text()`.
- **Payload & Broadcast Bugs:**
  - Double broadcasts: `POST /api/events` + `issue_service.create_or_merge_issue()` emit duplicate `issue_updated` events; `POST /api/verification` emits `"verification"` even on `"deduplicated"` responses.
  - Conflicting schemas on `buses` channel: `api/buses.py:201` emits `{"type": "telemetry", "data": {...}}` while `continuous_sensing.py:145` emits flat `{"type": "bus_telemetry", ...}`.
- **Frontend WS Client (`frontend/hooks/useWebSocket.ts:13-157`):**
  - Implements 15s ping/45s stale check and exponential backoff (`1s..30s` + jitter).
  - **Fallback Poller Bug (`:124-157`):** Regardless of channel (`"buses"`, `"notifications"`, `"events"`), the fallback poller hits `GET /api/events?limit=20` every 4s and **forces WS `state` to `"live"`** even when the WebSocket is disconnected.
  - **Stale Refresh Bug (`frontend/app/page.tsx:211-213`):** `useEffect` triggers `refreshStats()` on `[messages.length]`, which stops firing permanently once `messages` hits its 100-item cap (`useWebSocket.ts:90`).

---

## 10. DevOps and Deployment Audit

| Artifact | Findings & Deployment Blockers |
|---|---|
| **`.dockerignore:10` + `Dockerfile.edge:21`** | **BUILD BLOCKER:** `.dockerignore` excludes `models/`, while `Dockerfile.edge:21` runs `COPY models/ ./models/`. `docker build -f Dockerfile.edge .` fails immediately. |
| **`Dockerfile.edge` + `edge/docker-entrypoint.sh`** | `edge/requirements-ml.txt:20` uncomments `paddleocr>=2.7.0` (heavy PaddlePaddle build, contradicting `Dockerfile.edge:15` comment). Entrypoint aborts (`exit 1`) because `yolov8n.pt` and `road_damage.pt` are missing. |
| **`docker-compose.yml:85,95`** | Mounts host `/dev/ttyUSB0:/dev/ttyUSB0` unconditionally (fails on macOS or Linux hosts without USB GPS hardware). Sets `edge` memory limit to `1G` (tight for PyTorch + Ultralytics + PaddleOCR) and uses `condition: service_started` for `backend`. |
| **`backend/docker-entrypoint.sh:6` + `app/__init__.py:81`** | Backgrounds `alembic upgrade head` concurrently with `uvicorn` (which also runs `Base.metadata.create_all` in background), creating migration/DDL startup races and masking Alembic failures (`\|\| echo ...`). |
| **`Dockerfile.backend:26`** | Healthcheck hits `/health` (shallow static check `{"status": "ok"}`, does not verify DB connectivity—unlike `/api/system/health`). |
| **`render.yaml:13-45`** | **INSECURE DEFAULTS:** Sets `DEMO_MODE="true"`, `PRODUCTION="false"`, `EDGE_API_KEY="urbansense-edge-key-change-me"`, `CORS_ORIGINS="*"`. Uses plain PostgreSQL free plan (no PostGIS). Sets `NEXT_PUBLIC_WS_URL="https://..."`. |
| **`.github/workflows/ci.yml:34,53`** | Line 34 sets `JWT_SECRET_KEY: ci-secret-key`, which backend ignores (`config.py:21` reads `SECRET_KEY`). Line 53 runs `python -c "from backend.app.api.router import api_router..."` inside `working-directory: backend` without `PYTHONPATH=..`, causing `ModuleNotFoundError`. CI runs **0 edge tests** (`edge/tests/*`). |
| **`scripts/setup.sh`** | Does not install `edge/requirements.txt` or `edge/requirements-ml.txt`; `scripts/seed_demo.py` is a bash script with `.py` extension. |

---

## 11. Security Audit

*(All sensitive credential patterns redacted.)*

1. **CRITICAL — Frontend-Embedded Edge API Key & Auth Precedence (`frontend/lib/api.ts:51`, `backend/app/api/deps.py:118-122`):** `fetchAPI` unconditionally sends `X-API-Key` using `NEXT_PUBLIC_EDGE_API_KEY` (default `"urbansense-edge-key-change-me"`), and `edge_or_user` evaluates `X-API-Key` before JWT. Anyone can call `POST /api/events`, `/api/incidents`, `/api/verification`, `/api/buses/{id}/telemetry`, `/api/sensing/sessions/*` unauthenticated as `"edge"`.
2. **CRITICAL — Unauthenticated State-Mutating Endpoints:**
   - `POST /api/chunks/{chunk_id}/dispatch` (`backend/app/api/chunks.py:87-156`) has no auth dependency—anyone can mass-assign issues and write audit logs.
   - `POST /api/demo/continuous/start` and `/stop` (`backend/app/api/demo.py:491-502`) have neither auth nor `demo_guard`.
3. **CRITICAL — Demo Mode Total Auth Bypass (`backend/app/api/deps.py:45-81`):** When `DEMO_MODE=true` (including `render.yaml:14`), missing, expired, or forged JWTs silently authenticate as `admin`.
4. **HIGH — Broken RBAC on Issue Workflow (`backend/app/api/issues.py:262,319`):** `PATCH /api/issues/{id}` and `POST /api/issues/{id}/assign` only check `require_auth`, allowing self-registered `VIEWER` accounts (`api/auth.py:64`) to mutate/assign issues.
5. **HIGH — IDOR on Notifications (`backend/app/api/notifications.py:38-54`):** `PATCH /api/notifications/{id}/read` filters by `Notification.id` without `Notification.user_id == _user.id`.
6. **HIGH — Stored XSS in Leaflet Map Popups (`frontend/app/map/page.tsx:269-481`) + `localStorage` JWT (`frontend/lib/api.ts:2,108`):** Raw HTML template strings interpolate backend-supplied `metadata_json?.title`, `chunk_name`, `stop.name`, `issue_id`, `bus_number`, etc., directly into `bindPopup`/`bindTooltip`/`divIcon`. Paired with JWT storage in `localStorage`, an injected string can exfiltrate admin/authority tokens.
7. **HIGH — Hardcoded Default Passwords & Unconditional Seeding:** `backend/app/seed/demo_data.py:242-250` creates 7 default accounts (`admin`, 5 `authority_*`, `viewer1` with static passwords redacted here) automatically via `app/__init__.py:72` even when `PRODUCTION=true` and `DEMO_MODE=false`. The same credentials are hardcoded in plaintext in `frontend/app/login/page.tsx:17-48` and `frontend/components/layout/UserProfileChip.tsx:7-12`.
8. **HIGH — Unauthenticated WebSockets & MJPEG Stream:** All 4 `/api/ws/*` endpoints and `edge/streaming/server.py` (`0.0.0.0:8001`, `Access-Control-Allow-Origin: *`) lack authentication.
9. **MEDIUM — Weak Registration Policy & Rate Limiter Defects:**
   - `POST /api/auth/register` (`auth.py:14-16,54`) allows 1-character passwords (`min_length=1`), unlike `/api/admin/users` (`min_length=8`).
   - `AuthRateLimitMiddleware` (`security_middleware.py:31-71`) ignores `settings.login_rate_limit_per_minute` and duplicates `ratelimit.py`; both leak unbounded per-IP dicts and trust `request.client.host` without proxy handling.
   - `deps.py:120` uses `==` instead of `hmac.compare_digest` for `edge_api_key`.
   - `validate_config()` (`config.py:133-148`) does not reject default `urbansense:urbansense` DB credentials in `PRODUCTION=true`.
   - `evidence_url` and stream URLs have no scheme allowlist; `/data/evidence` is served publicly without auth.
   - `backend/requirements.txt:11` uses `passlib[bcrypt]` alongside direct `bcrypt` in `security.py` (which truncates passwords at 72 bytes); `python-jose` is listed unused.
   - **SQL Injection:** No raw SQL string concatenation in API queries (`text()` calls are static/parameterized; `3a4b5c6d7e8f` uses hardcoded `SPATIAL_TABLES` list).

---

## 12. Performance and Reliability Audit

- **Edge Video & AI Latency:**
  - Multi-camera processing in `edge/main.py:397-398` iterates cameras sequentially on the main thread; `INFERENCE_BATCH_SIZE` and `INFERENCE_ENGINE_FORMAT` (`edge/config/settings.py:82-84`) are never used in `edge/main.py`.
  - When weights are missing, `_ModelHandle` backs off 30s (`yoloframe.py:163`), avoiding tight crash loops, while `FileVideoSource.read()` loops forever on EOF (`file_video.py:32-34`).
  - `edge/events/upload_queue.py:136-151` rewrites the entire `data/events_queue.json` (currently 595 KB and growing unboundedly due to `_states` never being pruned) synchronously on disk on every enqueue/state update.
- **Backend Database & Clustering:**
  - `issue_service.py:110-124` pulls candidate `Issue` rows within a degree bbox and runs Python Haversine in memory instead of PostGIS `ST_DWithin` + GiST index.
  - `api/analytics.py:121-232` fetches all `Issue` rows with classification JSON into Python memory to aggregate summary counts.
  - `api/events.py` issues 4+ separate `COMMIT` round-trips per ingested event (`Event`, `TrafficRecord`, `AuditLog`, `Issue`, plus `N` commits in `notification_service.py`).
  - `road_chunking_service.get_all_chunks_with_metrics` loads all active `Issue` rows (`status.notin_(["RESOLVED"])`) and computes point-to-segment distance across 206 chunks on every `/api/chunks` and `/api/issues` list request.
- **WebSocket & Frontend:**
  - `ConnectionManager.broadcast()` (`manager.py:25-34`) sends JSON sequentially per client (`await conn.send_json`) rather than `asyncio.gather(..., return_exceptions=True)`.
  - Frontend `/command-center` embeds 5 simultaneous `<video autoPlay loop>` streams totaling 127 MB; `/map` fetches 1,000 events + 1,000 issues and rebuilds all Leaflet markers + 206 chunk polylines every 5s; `/issues` re-fetches 500 issues on every WS message; `/live` auto-emits events every 1.5s due to the `useEffect` bug.

---

## 13. Testing and Code Quality Audit

### 13.1 Execution Environment & What Could / Could Not Be Executed

| Check | Outcome | Reason / Evidence |
|---|---|---|
| Python AST parse across entire repo | **EXECUTED — 193/194 PASS, 1 FAIL** | Ran `/usr/bin/python3` AST check over 194 `.py` files. `scripts/seed_demo.py` failed with `SyntaxError` at line 4 (`SCRIPT_DIR=...` bash syntax). |
| Python internal import-cycle scan | **EXECUTED — PASS (0 cycles)** | AST import graph over `backend/app` and `edge` found 0 circular dependencies. |
| Python unused imports / bare excepts / risky calls | **EXECUTED** | Found **30 files in `backend/app/`** and **7 files in `edge/`** with unused imports (will fail `ci.yml` `ruff check`). Found 0 bare `except:` and 0 `eval`/`exec`/`os.system`/`shell=True` calls in `backend/app` and `edge`. |
| Model weight scan (`*.pt`, `*.onnx`, etc.) | **EXECUTED — 0 files found** | Confirmed no trained weights exist in the workspace. |
| `pytest` (backend & edge suites) | **NOT EXECUTED** | Project Python dependencies (`fastapi`, `sqlalchemy`, `pytest`, `torch`, `ultralytics`, etc.) and PostgreSQL/PostGIS are not installed on the host machine (and modifying the environment is prohibited by audit rules). |
| `alembic upgrade head` | **NOT EXECUTED** | PostgreSQL/Alembic not installed/running in audit environment. |
| Frontend `eslint` / `tsc --noEmit` / `next build` | **NOT EXECUTED** | `frontend/node_modules/` is not installed (`sh: eslint: command not found`). |
| `docker compose build` / `up` | **NOT EXECUTED** | `docker` daemon/CLI is not installed on the audit host. |

### 13.2 Test Suite Inspection (`backend/tests/*` & `edge/tests/*`)

- **Backend tests (13 files):**
  - `conftest.py:85-96` uses `Base.metadata.create_all`, **bypassing Alembic migrations** completely.
  - `test_event_ingestion.py:98-105` (`test_duplicate_event_id_rejected`) wraps the duplicate check in `try ... except Exception: pass`, masking real `IntegrityError` 500 crashes.
  - `test_phase0_health.py` mocks `get_db` (`AsyncMock`) and uses empty tempfiles for model paths.
  - `test_websocket.py` uses a `FakeWebSocket` mock; real ASGI WebSocket routing is untested.
  - `test_real_world_benchmark.py` runs Edge validation classes on **hardcoded synthetic `InferenceResult` objects** and overwrites `benchmarks/reports/{confusion_matrix.csv,evaluation_report.json}` with `100%` scores.
  - **Untested routers (0% coverage):** `chunks.py`, `sensing.py`, `streaming.py`, `traffic.py`, `notifications.py`, `authorities.py`, `dashboard.py`, plus `spatial.py` PostGIS paths.
- **Edge tests (5 files):**
  - `edge/tests/test_classification_v2.py:29-30` and `test_classification_v3.py:25-26` fail if weights are missing (`assert adapter.is_available`); `test_classification_v4.py:45-62` builds a dummy untrained checkpoint if missing.
  - `test_events.py` and `test_edge_hardening.py` test `EventEngine`, `EventUploadQueue`, `RoadSegmenter`, `ByteTrackEngine` (IoU fallback), and GPS providers using synthetic inputs.
  - **Not in CI:** `.github/workflows/ci.yml` never runs `edge/tests/`.
- **Frontend tests:** **0** unit, component, or E2E (Playwright) tests exist.

---

## 14. End-to-End Data Flow Verification

| Step | Stage | Status | Source Files | Actual Execution & Verification / Gaps |
|---|---|---|---|---|
| 1 | Bus camera provides video | **PARTIAL** | `edge/camera/factory.py`, `file_video.py`, `phone_stream.py`, `rtsp.py`, `youtube.py` | Code implemented; default `data/videos/rad_front.mp4` missing (only `.part` exists); `PhoneStreamSource` needs live LAN phone. |
| 2 | Edge receives video stream | **IMPLEMENTED** | `edge/main.py:391-417` | Reads & resizes frames at `inference_fps`; multi-cam runs sequentially. |
| 3 | Frames extracted & processed | **IMPLEMENTED** | `edge/main.py:400-417` | BGR frames extracted; unverified in runtime due to missing weights/video. |
| 4 | AI models detect defects & vehicles | **BLOCKED / MISSING WEIGHTS** | `edge/inference/yoloframe.py`, `edge/segmentation/road_segmenter.py`, `edge/inference/issue_classifier*.py` | **0 weight files on disk** (`yolov8n.pt`, `road_damage.pt`, V2/V3/V4 `.pt` missing). `RoadSegmenter` uses heuristic trapezoid+HSV. V2/V3/V4 classifiers are not wired to `main.py`. |
| 5 | Tracking & validation performed | **BROKEN LINK** | `edge/tracking/bytetrack_engine.py`, `edge/validation/*.py`, `edge/events/engine.py`, `edge/main.py:431-516` | `bytetrack` uninstalled (IoU fallback ignores class; `_absorb_bytetrack` breaks IDs). **`TemporalValidator` emits 1/track -> `EventEngine` requires 2/3s**, dropping single-track defects! |
| 6 | GPS, timestamp & bus ID attached | **PARTIAL** | `edge/gps/*.py`, `edge/main.py:236-300,621-643` | Works with `SimulatedGPSProvider` fallback, but `GPSData.fixed` stays `False` in `PhoneGPS`/`Simulated`, breaking `RouteHistory.recent(only_fixed=True)`. |
| 7 | Event generated with details & confidence | **PARTIAL** | `edge/events/engine.py`, `edge/evidence/capture.py` | Generates `Event` + local `.jpg`/`.webp` if triggered; `evidence_url` holds local disk path, never uploaded. |
| 8 | Event enters upload queue | **PARTIAL** | `edge/events/upload_queue.py` | Crash-safe atomic JSON persistence; `mark_failed()` drops exhausted items from `_dead_letters`; `_states` grows unboundedly. |
| 9 | Backend receives & validates event | **PARTIAL** | `backend/app/api/events.py`, `schemas/event.py` | Works for valid JSON (`test_event_ingestion.py`), but crashes 500 on duplicate `event_id` and accepts browser-leaked `X-API-Key`. |
| 10 | Stored in PostgreSQL / PostGIS | **PARTIAL (No PostGIS)** | `backend/app/models/*`, `services/issue_service.py` | Persists to PostgreSQL tables, **but PostGIS `geog` columns are never populated or queried**; clustering uses Python Haversine. |
| 11 | WebSocket distributes updates | **PARTIAL** | `backend/app/websocket/{handlers,manager}.py` | Broadcasts unauthenticated JSON; suffers double broadcasts and non-locked list iteration. |
| 12 | Frontend receives event | **PARTIAL** | `frontend/hooks/useWebSocket.ts` | Receives `/api/ws/events`; fallback poller forces `"live"` state on `/api/events`; `/` stops updating stats after 100 WS msgs. |
| 13 | GIS dashboard displays location | **PARTIAL** | `frontend/app/map/page.tsx` | Renders Leaflet markers & 500m Pune chunks from backend API, with zoom-clustering bug and Stored XSS in HTML popups. |
| 14 | Authorities review & manage incident | **PARTIAL** | `backend/app/api/issues.py`, `verification_service.py`, `frontend/app/issues/[id]/page.tsx` | Lifecycle + multi-bus verification logic implemented, but `VIEWER` role can assign/mutate issues and `/chunks/{id}/dispatch` has zero auth. |
| 15 | Fleet data contributes to analytics | **PARTIAL** | `backend/app/api/analytics.py`, `services/insights.py`, `frontend/app/analytics/page.tsx` | Real SQL aggregations exist (`analytics.py`, `insights.py`), but `road-health` formulas diverge, `traffic` returns synthetic fallback on `/stream/*`, and `/` hardcodes `FLEET_STATUS`. |

---

## 15. SIH26124 Requirement Compliance Matrix

| Requirement | Origin | Status | Basis in Repository |
|---|---|---|---|
| Multiple bus camera inputs | SIH26124 Official | **PARTIALLY IMPLEMENTED** | `CameraFactory` (`edge/camera/factory.py`) supports multi-cam specs, but sequential single-thread loop in `edge/main.py:397-398`; `/command-center` hardcodes 5 local MP4s. |
| Edge AI processing | SIH26124 Official | **PARTIALLY IMPLEMENTED** | `EdgePipeline` (`edge/main.py`) & `FrameInferenceEngine` implemented, but **0 model weights exist on disk** and `TemporalValidator -> EventEngine` double-gating drops single tracks. |
| Road defect detection (potholes/damaged roads) | SIH26124 Official | **PARTIALLY IMPLEMENTED** | 9-class YOLO normalization (`edge/detection/classes.py`) implemented, but `road_damage.pt` missing (`rad_train` `mAP_50=0.003` on `RoadDamages`); V2/V3/V4 classifiers unwired & `EXPERIMENTAL`. |
| Waterlogging & road hazards detection | SIH26124 Official | **NOT IMPLEMENTED** | No waterlogging class in `classes.py`, `V2/V3/V4` taxonomies, or `road_damage.pt` training pipeline. |
| Missing road dividers / zebra crossings | SIH26124 Official | **NOT IMPLEMENTED** | Zero classes, models, or heuristics for missing road dividers or damaged/missing zebra crossings anywhere in `edge/` or `models/`. |
| Damaged/missing traffic signboards | SIH26124 Official | **PARTIALLY IMPLEMENTED** | Exists as class `Broken Road Sign Issues` / `BROKEN_ROAD_SIGN` in standalone V2/V3/V4 classifiers (`edge/inference/issue_classifier*.py`), **not wired into `edge/main.py`**, and weights missing. |
| Vehicle detection and counting | SIH26124 Official | **PARTIALLY IMPLEMENTED** | `yolov8n.pt` COCO vehicle classes defined (`classes.py:7-16`), but weights absent; `/api/stream/status` falls back to `math.sin`/`math.cos` counts. |
| Traffic congestion analysis | SIH26124 Official | **PARTIALLY IMPLEMENTED** | `edge/main.py:665-696` counts vehicles vs threshold; `traffic_service.py` computes congestion scores; `/traffic` displays Recharts; unverified with real video. |
| Vulnerable pedestrian detection | SIH26124 Official | **PARTIALLY IMPLEMENTED** | Pixel-distance `< 100px` heuristic (`edge/main.py:526-552`) is resolution-dependent and uncalibrated; no depth/TTC/trajectory risk model. |
| Rash driving & hit-and-run incidents | SIH26124 Official | **PARTIALLY IMPLEMENTED** | `RASH_DRIVING` uses raw bbox pixel speed (`> 120 px/s` for 3 frames, `main.py:554-601`). **`HIT_AND_RUN` and `COLLISION` have zero detection logic** in `edge/main.py` (only listed in `INCIDENT_TYPES`). |
| Vehicle tracking | SIH26124 Official | **PARTIALLY IMPLEMENTED** | `ByteTrackEngine` (`edge/tracking/bytetrack_engine.py`) falls back to class-blind IoU because `bytetrack` is uninstalled; `_absorb_bytetrack` has a track-ID reset bug. |
| Number plate recognition (ANPR/OCR) | SIH26124 Official | **PARTIALLY IMPLEMENTED** | `PaddleOCR`/`EasyOCR` wrappers exist (`edge/ocr/provider.py`), disabled by default, crop full vehicle bbox without a plate detector, and `easyocr` is commented out in `requirements-ml.txt`. |
| GPS event mapping | SIH26124 Official | **PARTIALLY IMPLEMENTED** | Phone/NMEA/Simulated GPS + Pune map markers work, but PostGIS `geog` columns are inactive and `GPSData.fixed` bug breaks `RouteHistory`. |
| Centralized command platform | SIH26124 Official | **PARTIALLY IMPLEMENTED** | 17 FastAPI routers + 20 Next.js pages exist, marred by auth/RBAC gaps and simulated `/command-center` & `/live` feeds. |
| GIS dashboard | SIH26124 Official | **PARTIALLY IMPLEMENTED** | Leaflet map (`/map`) renders events, issues, buses, routes, and 500m chunks, with zoom-cluster bug and Stored XSS in popups. |
| Congestion heatmaps | SIH26124 Official | **PARTIALLY IMPLEMENTED** | `GET /api/traffic/heatmap` aggregates `TrafficRecord` by `road_segment`, rendered as Recharts bar/line charts on `/traffic`, **not as a spatial heatmap layer on `/map`**. |
| Fleet-wide analytics | SIH26124 Official | **PARTIALLY IMPLEMENTED** | `/api/analytics/*` and `/analytics` page compute defect trends, road health, and summaries; `/` hardcodes `FLEET_STATUS`. |
| Origin-destination (OD) analysis | Team-Proposed Feature | **PARTIALLY IMPLEMENTED** | `insights.od_matrix()` (`backend/app/services/insights.py:136-181`) computes corridor-pair transit flow from `TrafficRecord` + `Route` stops (not true passenger/vehicle OD tracking). |
| Route delay estimation | Team-Proposed Feature | **PARTIALLY IMPLEMENTED** | `insights.route_delays()` (`insights.py:184-215`) estimates delay minutes from `TrafficRecord.average_speed` vs route distance. |
| Multi-bus automated verification loop | Team-Proposed Feature | **FULLY IMPLEMENTED** (backend logic) | `verification_service.py` enforces 30s per-bus dedup, `COUNT(DISTINCT bus_id)` auto-resolve (3 `CLEAR`) and auto-reopen (2 `DETECTED`), verified by `test_verification.py` (unverified end-to-end from real Edge). |
| 500m Road Chunking & Linear Referencing | Team-Proposed Feature | **PARTIALLY IMPLEMENTED** | `road_chunking_service.py` computes 206 Pune chunks & health scores, but chunks are hardcoded in Python and `POST /chunks/{id}/dispatch` has no auth + JSONB dirty-flag bug. |
| Secure incident reporting & RBAC | SIH26124 Official | **PARTIALLY IMPLEMENTED** | JWT + bcrypt + AuditLog implemented, but undermined by client-embedded `X-API-Key`, unauthenticated `/chunks/dispatch`, `VIEWER` mutation on `/issues`, and `DEMO_MODE` bypass. |
| Authority alerts & incident management | SIH26124 Official | **PARTIALLY IMPLEMENTED** | In-app notifications + `/authorities` + `/issues/[id]` implemented; SMTP/FCM email/push (`notification_provider`) is unimplemented (`config.py:98` unused); notification IDOR bug. |

---

## 16. Implemented vs. Partially Implemented vs. Missing Features

- **Fully Implemented (Code-Complete):** JWT/bcrypt authentication core (`auth.py`, `security.py`), multi-bus verification state transitions (`verification_service.py`), issue state machine (`VALID_TRANSITIONS`), audit logging service (`audit_service.py`), `EvidenceCapture` image annotation + EXIF (`capture.py`), `CameraFactory` source adapters, `MjpegStreamServer` (unsecured).
- **Partially Implemented:** Real-time YOLO/ByteTrack/OCR Edge pipeline (weights missing, double-gating bug, ByteTrack reset bug), PostGIS spatial layer (guarded migration bug, unused `geog` columns), Next.js dashboard (live APIs mixed with hardcoded `/command-center`, `/`, and auto-mutating `/live`), analytics & OD/delay insights, Docker/CI pipelines.
- **Missing / Not Implemented:** Waterlogging detection, missing road divider detection, damaged/missing zebra crossing detection, hit-and-run & collision detection logic, binary evidence upload from Edge to Backend, WebSocket authentication, external push/email notifications (`SMTP`/FCM), automated license-plate bounding-box detector, frontend automated tests, production-ready trained road-defect detector & V4 classifier (`DAMAGED_ROAD` recall < 65%).

---

## 17. Critical Bugs and Technical Issues

| Issue ID | Severity | File & Exact Location | Description | Why It Matters | Verification / Evidence | Recommended Solution | Priority |
|---|---|---|---|---|---|---|---|
| **AUD-001** | **CRITICAL** | `models/`, `edge/inference/yoloframe.py:148-169`, `edge/docker-entrypoint.sh:10-20` | Zero `.pt`/`.onnx` model weights exist in repo; V2/V3/V4 classifiers (`edge/inference/issue_classifier*.py`) are not even imported by `edge/main.py`. | Edge AI detects nothing at runtime (30s backoff loop) and `Dockerfile.edge` fails on startup. | Recursive scan of `/Users/arpit/Desktop/SIH/SIH` found 0 weight files; `grep` confirms 0 imports of `issue_classifier*` in `edge/main.py`. | Host/fetch verified weights via artifact registry or `download_models.sh`, wire V2/V4 classifier adapter behind `roi_extractor.py` in `edge/main.py` after retraining `DAMAGED_ROAD`. | **P0** |
| **AUD-002** | **CRITICAL** | `edge/main.py:476-506`, `edge/validation/temporal_validator.py:157-159`, `edge/events/engine.py:123-124` | `TemporalValidator` emits each confirmed `track_id` once; `edge/main.py:502` feeds that single emission to `EventEngine`, which requires `min_observations=2` within `3.0s`. | Every single confirmed road defect track is silently dropped and never becomes an `Event`. | Code inspection of `temporal_validator.py:157-159` and `engine.py:123-124`. | Bypass `EventEngine`'s multi-observation gate for already-`TemporalValidator`-confirmed defects (use `EventEngine` only for cooldown/dedup), or pass per-frame observations directly. | **P0** |
| **AUD-003** | **CRITICAL** | `frontend/lib/api.ts:51`, `backend/app/api/deps.py:118-122` | Frontend bundles `NEXT_PUBLIC_EDGE_API_KEY` (default `"urbansense-edge-key-change-me"`) and sends `X-API-Key` on every request; `edge_or_user` checks `X-API-Key` before JWT. | Any unauthenticated browser user can forge events, incidents, verifications, and telemetry as `"edge"`, and logged-in users are misattributed in audit logs. | `lib/api.ts:51` + `deps.py:119-121`. | Remove `X-API-Key` from frontend browser `fetchAPI`; authenticate browser calls strictly via Bearer JWT (`require_authority`/`require_auth`), and enforce per-bus `EDGE_API_KEY` only on device endpoints. | **P0** |
| **AUD-004** | **CRITICAL** | `backend/app/api/chunks.py:87-156`, `backend/app/api/demo.py:491-502` | `POST /api/chunks/{chunk_id}/dispatch` and `POST /api/demo/continuous/{start,stop}` have zero authentication or `demo_guard`. | Anonymous callers can mass-assign issues and trigger infinite synthetic database write loops in production. | `chunks.py:87-91`, `demo.py:491-502`. | Add `Depends(require_authority)` to `/chunks/{chunk_id}/dispatch` and `Depends(require_admin)` + `demo_guard` to all `/demo/*` endpoints. | **P0** |
| **AUD-005** | **CRITICAL** | `.dockerignore:10`, `Dockerfile.edge:21` | `.dockerignore` excludes `models/`, breaking `COPY models/ ./models/` in `Dockerfile.edge`. | `docker build -f Dockerfile.edge .` fails immediately. | Direct inspection of `.dockerignore:10` and `Dockerfile.edge:21`. | Remove `models/` from `.dockerignore` (keep `*.pt`/`*.onnx` excluded if weights are downloaded separately, or allow `models/classification/`). | **P0** |
| **AUD-006** | **CRITICAL** | `backend/app/api/deps.py:45-81`, `render.yaml:13-24`, `backend/app/__init__.py:72` | `DEMO_MODE=true` bypasses all JWT checks as `admin`; `render.yaml` ships `DEMO_MODE=true`, `PRODUCTION=false`, `CORS_ORIGINS="*"`; `_init_database()` seeds default users regardless of `PRODUCTION`. | Public Render deployment exposes unauthenticated `admin` access and default credentials. | `deps.py:45-81`, `render.yaml:13-24`, `app/__init__.py:72`. | Set `PRODUCTION=true`, `DEMO_MODE=false` in `render.yaml`; disable `seed_demo_data()` when `PRODUCTION=true` or `DEMO_MODE=false`; never auto-auth malformed Bearer tokens. | **P0** |
| **AUD-007** | **CRITICAL** | `frontend/app/live/page.tsx:333-353` | `ingestPotholeEvent` depends on `[sequenceIndex]`, resetting the `useEffect` on every event and firing `initialTimer` (`1500ms`) repeatedly. | Opening `/live` auto-mutates the production/backend DB with synthetic `POTHOLE` events every 1.5s. | `app/live/page.tsx:320,333-353`. | Gate synthetic auto-sensing behind explicit `DEMO_MODE` + manual start, and use a `useRef` for `sequenceIndex` inside `setInterval`. | **P0** |
| **AUD-008** | **HIGH** | `backend/alembic/versions/3a4b5c6d7e8f_postgis_geometry_columns.py:41-52`, `backend/app/services/issue_service.py:90-124` | Migration checks `_postgis_installed()` before `CREATE EXTENSION IF NOT EXISTS postgis`; `issue_service.py` checks `postgis_available` and ignores it, never writing/querying `geog` columns. | PostGIS spatial indexing and `ST_DWithin` queries are completely dead; clustering runs O(n) Python Haversine. | `3a4b5c6d7e8f:42-51`, `issue_service.py:90,110-124`. | Run `CREATE EXTENSION IF NOT EXISTS postgis` (or check `pg_available_extensions`) before checking `pg_extension`; populate `geog` on inserts and query via `ST_DWithin`. | **P1** |
| **AUD-009** | **HIGH** | `edge/tracking/bytetrack_engine.py:160-180,305-336`, `edge/main.py:433` | `bytetrack` is uninstalled; IoU fallback ignores `class_name` across mixed vehicles+defects; `_absorb_bytetrack()` creates a local `bt_map = {}` every frame. | Track IDs drift across classes in IoU mode, and ByteTrack mode breaks persistent tracking completely. | `bytetrack_engine.py:160-180,305-336`, `requirements-ml.txt:16`. | Persist `self._bt_id_map` on `ByteTrackEngine` and enforce `track.class_name == det.class_name` (or track vehicles and defects separately). | **P1** |
| **AUD-010** | **HIGH** | `backend/app/services/continuous_sensing.py:108,173-181,190` | `process_verification()` called without required `evidence_url` (`TypeError`); `Bus(route_id="PUNE-BRT-1")` assigns string to UUID FK; 5-digit modulo `event_id` collides. | Continuous sensing crashes every 5th cycle when issues exist and crashes on unseeded DBs. | `continuous_sensing.py:108,173-175,190-191`. | Pass `evidence_url=None`, resolve `Route.id` UUID dynamically, and use UUID/nanosecond-unique `event_id`s. | **P1** |
| **AUD-011** | **HIGH** | `frontend/app/map/page.tsx:269-481`, `frontend/lib/api.ts:2,108` | Unescaped backend strings interpolated into Leaflet HTML popups/tooltips; JWT stored in `localStorage`. | Stored XSS via malicious issue/chunk/stop metadata can steal JWTs. | `map/page.tsx:269-481`, `lib/api.ts:2`. | Escape all interpolated strings (`escapeHtml`) or build DOM nodes via `textContent`; move JWT to `HttpOnly` cookie or sanitize inputs strictly. | **P1** |
| **AUD-012** | **HIGH** | `backend/app/api/issues.py:262,319`, `backend/app/api/notifications.py:38-54` | `PATCH /issues/{id}` & `POST /issues/{id}/assign` allow `VIEWER` role (`require_auth`); `PATCH /notifications/{id}/read` lacks `user_id` check. | Any self-registered `VIEWER` can reassign/resolve issues and mark other users' notifications read. | `issues.py:262,319`, `notifications.py:38-54`. | Change `/issues/{id}` and `/assign` to `require_authority`; filter `Notification` query by `Notification.user_id == _user.id`. | **P1** |
| **AUD-013** | **HIGH** | `backend/app/api/chunks.py:125-129`, `backend/app/api/issues.py:103-105` | In-place mutation of `metadata_json` is not persisted by SQLAlchemy; `GET /issues?chunk_id=` filters after SQL `limit`/`offset`. | Chunk work-order metadata (`work_order_id`) silently drops on commit; chunk-filtered pagination returns wrong totals/empty pages. | `chunks.py:125-129`, `issues.py:103-105`. | Reassign `issue_model.metadata_json = {**meta, ...}` (or `flag_modified`); compute chunk mapping in SQL/before pagination. | **P1** |
| **AUD-014** | **HIGH** | `backend/app/api/events.py:126`, `backend/app/api/incidents.py:38`, `backend/tests/test_event_ingestion.py:98-105` | Duplicate `event_id`/`incident_id` raises unhandled `IntegrityError` (500); test swallows all exceptions with `except Exception: pass`. | Retried edge uploads with same `event_id` crash with 500 instead of idempotent 200/409, causing dead-letter loss. | `events.py:126`, `incidents.py:38`, `test_event_ingestion.py:98-105`. | Return existing `Event` idempotently (or 409) on duplicate `event_id`; fix test assertion to check HTTP status explicitly. | **P1** |
| **AUD-015** | **HIGH** | `edge/main.py:728`, `edge/events/upload_queue.py:83-88`, `frontend/lib/api.ts:5-12` | Edge never uploads binary evidence files (`evidence_url` sends local path `data/evidence/...`); `upload_queue.mark_failed()` drops exhausted items without adding to `_dead_letters`; `getEvidenceImageUrl("/evidence/...")` points to non-existent `/evidence` on backend. | Remote dashboard cannot view real edge-captured evidence images; failed edge events are lost permanently. | `edge/main.py:728`, `upload_queue.py:83-88`, `frontend/lib/api.ts:5-12`, `backend/app/__init__.py:152`. | Add multipart evidence upload endpoint (`POST /api/evidence`) or embed base64/presigned upload in Edge; append to `_dead_letters` in `mark_failed()`; standardize `/data/evidence` URLs. | **P1** |
| **AUD-016** | **HIGH** | `backend/app/websocket/handlers.py`, `backend/app/websocket/manager.py:19-34`, `edge/streaming/server.py:55-64` | All 4 `/api/ws/*` endpoints and MJPEG server `:8001` have 0 auth; `ConnectionManager.broadcast()` lacks lock/copy and leaks empty channel keys. | Unauthorized telemetry/notification eavesdropping; concurrent WS disconnect/broadcast exceptions. | `handlers.py:20-61`, `manager.py:19-34`, `server.py:55-64`. | Enforce JWT/token validation on WS handshake and MJPEG stream; protect `active_connections` with `asyncio.Lock` and iterate over a list copy. | **P1** |
| **AUD-017** | **MEDIUM** | `.github/workflows/ci.yml:34,53`, `scripts/seed_demo.py:4` | CI passes `JWT_SECRET_KEY` instead of `SECRET_KEY`; import smoke runs without `PYTHONPATH=..`; `seed_demo.py` is bash (`SyntaxError`); 37 unused-import findings across `backend/app` & `edge`. | CI smoke test & `ruff check` fail; `seed_demo.py` fails under Python. | `ci.yml:34,53`, `seed_demo.py:4`, AST check output. | Fix `ci.yml` env/PYTHONPATH and add `edge/tests` job; rename `seed_demo.py` to `.sh`; clean unused imports. | **P1** |
| **AUD-018** | **MEDIUM** | `backend/app/__init__.py:64-81`, `backend/docker-entrypoint.sh:6` | App background-runs `create_all` + `seed_demo_data` concurrently with backgrounded `alembic upgrade head`. | Startup race conditions and masked migration errors. | `app/__init__.py:64-81`, `docker-entrypoint.sh:6`. | Run `alembic upgrade head` synchronously (blocking) in `docker-entrypoint.sh` before `exec uvicorn`; remove `create_all` from production lifespan. | **P1** |
| **AUD-019** | **MEDIUM** | `edge/gps/phone_gps.py:59-65`, `edge/gps/simulated.py:123-129`, `edge/main.py:823` | `PhoneGPSProvider` and `SimulatedGPSProvider` leave `GPSData.fixed=False`. | `RouteHistory.recent(only_fixed=True)` returns `[]`, losing route breadcrumb history. | `phone_gps.py:59-65`, `simulated.py:123-129`, `route_history.py:44-49`. | Set `fixed=True` when valid coordinates are parsed/interpolated. | **P2** |
| **AUD-020** | **MEDIUM** | `frontend/hooks/useWebSocket.ts:124-157`, `frontend/app/page.tsx:211-213`, `frontend/app/map/page.tsx:521` | WS fallback always polls `/api/events` and forces state `"live"`; `/` stops refreshing stats after 100 WS messages; `/map` doesn't re-cluster on zoom. | Misleading WS status indicators, frozen KPI updates after 100 events, stale map clusters. | `useWebSocket.ts:124-157`, `app/page.tsx:211-213`, `app/map/page.tsx:521`. | Separate fallback polling per channel without faking `"live"` WS state; trigger stats refresh via `onMessage` callback; add `zoom` to map layer `useEffect` deps. | **P2** |
| **AUD-021** | **MEDIUM** | `backend/app/services/issue_service.py:127`, `backend/app/api/issues.py:48-107`, `frontend/app/issues/page.tsx:230-239,409` | `issue_service` checks nonexistent `metadata_json["bus"]`; `GET /issues` omits `evidence_urls`; frontend filters `status` by `"DETECTED"`/`"CONFIRMED"` (`consensus_level` values). | Broken same-bus 30m merge, missing evidence thumbnails on `/issues`, always-zero filter tabs. | `issue_service.py:127`, `api/issues.py:48-107`, `issues/page.tsx:230-239`. | Use `distinct_buses_observed` in `issue_service`; populate primary `evidence_urls` in `GET /issues`; filter frontend by `consensus_level` or valid `IssueStatus`. | **P2** |
| **AUD-022** | **LOW** | `backend/app/models/bus.py:87`, `backend/app/models/event.py:69`, `backend/alembic/versions/*` | `GPSPoint.timestamp` stored as `String(50)`; `events.track_id` Integer vs BigInteger drift; duplicate unique indexes in migrations; 0 `ondelete` cascades. | Wrong chronological sorting on `GPSPoint` strings; schema drift on `alembic check`. | `models/bus.py:87`, `models/event.py:69`, `7a8b9c0d1e2f:31`. | Add Alembic migration converting `gps_points.timestamp` to `DateTime(timezone=True)`, align `track_id` to `BigInteger`, and add FK `ondelete` rules. | **P3** |

---

## 18. Deployment Readiness

**Status: NOT READY FOR PRODUCTION DEPLOYMENT**

- **Container builds broken:** `Dockerfile.edge` fails to build due to `.dockerignore` excluding `models/`; `docker-compose.yml` unconditionally bind-mounts `/dev/ttyUSB0`.
- **Edge container crashes on boot:** `edge/docker-entrypoint.sh` exits immediately because `models/yolov8n.pt` and `models/road_damage.pt` are missing.
- **Render deployment insecure:** `render.yaml` sets `DEMO_MODE=true`, `PRODUCTION=false`, `EDGE_API_KEY="urbansense-edge-key-change-me"`, `CORS_ORIGINS="*"`, and uses non-PostGIS PostgreSQL.
- **Media bloat:** `frontend/public/videos/` (127 MB) + `data/evidence/` (1,582 files) + `data/videos/bus_dashcam.f398.mp4.part` (103 MB) inflate container contexts and deployments.
- **Unverified runtime stack:** Neither `docker compose`, `alembic`, `pytest`, nor `next build` could be executed in this audit environment due to missing runtime tools/dependencies.

---

## 19. Technical Risks

1. **AI Model Domain Collapse & Class Coverage Gap:** V2 failed on Indian dashcam footage (`16.44%` recall), V3 had `44.41%` false positives on clean traffic, V4 failed `DAMAGED_ROAD` recall (`49.09%`), and `yolov8n` RAD training had `mAP_50=0.003` on `RoadDamages`. Live bus deployment risks severe false positives/missed detections without dedicated Indian dashcam object-detection training.
2. **Scope vs. Implementation Gap for SIH26124:** Key problem-statement hazards (waterlogging, missing dividers, damaged/missing zebra crossings, hit-and-run, collision) currently have zero detection models or heuristics.
3. **Demo-vs-Production Confusion:** Frontend (`/`, `/command-center`, `/live`) and backend (`/api/stream/*`, `DEMO_MODE` auto-admin fallback) blur synthetic demo data with real telemetry, risking judge skepticism or unintended DB pollution during live evaluation.
4. **Security & Privacy Exposure:** Unauthenticated WS/MJPEG streams, client-bundled `X-API-Key`, Stored XSS in Leaflet popups, and raw unmasked license-plate/frame storage present compliance and security risks.

---

## 20. Recommended Improvements

1. **Fix Security & Auth Boundaries First:** Strip `X-API-Key` from `frontend/lib/api.ts`, authenticate `/chunks/{id}/dispatch` and `/demo/*`, restrict `/issues` mutations to `AUTHORITY`/`ADMIN`, fix notification IDOR, disable `DEMO_MODE` auto-admin on malformed tokens, sanitize Leaflet HTML popups, and add token auth to WebSockets.
2. **Fix Edge Pipeline Logic & Ship Real Weights:** Resolve the `TemporalValidator -> EventEngine` double-gating bug, fix `ByteTrackEngine._absorb_bytetrack` ID persistence and class matching, wire `roi_extractor` + `issue_classifier_v4` (after improving `DAMAGED_ROAD` recall), implement multipart evidence upload to backend, and set `GPSData.fixed=True`.
3. **Activate True PostGIS Spatial Operations:** Fix `3a4b5c6d7e8f` extension ordering, add `GeoAlchemy2` `Geography(Point, 4326)` columns on models, populate `geog` on inserts, and switch `issue_service.py` clustering + heatmap endpoints to `ST_DWithin` / spatial grid queries.
4. **Make Frontend Truthful & Bug-Free:** Stop `/live` from auto-mutating the backend, replace `/command-center` hardcoded MP4s and static CSS bbox with live MJPEG/WebRTC or honest demo badges, add `zoom` to `/map` clustering deps, and fix `useWebSocket` fallback polling.
5. **Harden DevOps & CI:** Fix `.dockerignore`, run synchronous `alembic upgrade head` in `backend/docker-entrypoint.sh`, remove `/dev/ttyUSB0` hard mount from `docker-compose.yml` (use `devices` or compose override), fix `ci.yml` (`SECRET_KEY`, `PYTHONPATH=..`, `edge/tests`), and prune committed runtime artifacts (`data/events_queue.json`, `.part` video, unused `public/evidence/`).

---

## 21. Prioritized Implementation Roadmap

| Phase | Timeline | Objectives |
|---|---|---|
| **Phase 1: Security & Critical Bug Hotfixes (P0)** | Days 1–2 | Remove `X-API-Key` from frontend (`AUD-003`); lock down `/chunks/dispatch`, `/demo/*`, `/issues/*`, `/notifications/*` (`AUD-004`, `AUD-012`); fix `render.yaml` & `DEMO_MODE` auth bypass (`AUD-006`); stop `/live` auto-ingestion loop (`AUD-007`); fix `.dockerignore` (`AUD-005`) and `ContinuousSensingService` crash (`AUD-010`); escape Leaflet XSS (`AUD-011`). |
| **Phase 2: Edge AI Pipeline & Evidence Upload (P0/P1)** | Days 3–6 | Fix `TemporalValidator -> EventEngine` double-gating (`AUD-002`); fix `ByteTrackEngine` (`AUD-009`); acquire/train `yolov8n.pt` + `road_damage.pt` (`AUD-001`); add `POST /api/evidence` binary upload and align `getEvidenceImageUrl` (`AUD-015`); fix `GPSData.fixed` (`AUD-019`) and `upload_queue.mark_failed()`. |
| **Phase 3: PostGIS, DB Integrity & WebSockets (P1)** | Days 7–9 | Fix `3a4b5c6d7e8f` + populate/query PostGIS `geog` columns (`AUD-008`); fix `chunks.py` JSONB mutation & `issues.py` pagination (`AUD-013`); make `POST /api/events` idempotent (`AUD-014`); lock `ConnectionManager` + add WS auth (`AUD-016`); sync Alembic startup (`AUD-018`). |
| **Phase 4: Frontend Polish, SIH26124 Gaps & CI/Testing (P1/P2)** | Days 10–14 | Fix WS fallback & `/map` zoom clustering (`AUD-020`); add spatial heatmap layer on `/map`; align `ci.yml` (`AUD-017`), clean unused imports, add Alembic/PostGIS/chunk/Playwright tests; expand detection models/heuristics for waterlogging, missing road signs/dividers/zebra crossings, and hit-and-run/collision telemetry. |

---

## 22. Final Project Readiness Assessment

| Assessment Dimension | Score (/10) | Evidence-Based Justification |
|---|---|---|
| **Architecture Quality** | **6.5 / 10** | Clean three-tier separation and 0 internal import cycles, but weakened by cross-layer coupling (`Dockerfile.backend` copies `edge/`), hardcoded Pune geometry in Python, and unimplemented PostGIS abstraction. |
| **Backend Completeness** | **6.0 / 10** | 17 API routers and rich domain services (lifecycle, consensus, insights, audit), but marred by `ContinuousSensingService` `TypeError`/FK crashes, lost JSONB updates, broken `chunk_id` pagination, and stubbed `/stream/*`. |
| **Frontend Completeness** | **5.5 / 10** | 20 feature-rich pages with Leaflet & Recharts, but `/command-center` and `/` rely on hardcoded/mock media & radar, `/live` has an auto-mutation loop bug, and error/loading states are inconsistent. |
| **AI / ML Implementation** | **2.5 / 10** | Thorough research/anti-leakage discipline in V3/V4 scripts, **but 0 weight files exist on disk**, `yolov8n` RAD `RoadDamages` `mAP_50` was `0.003`, V2 collapsed on real dashcam, V4 failed `DAMAGED_ROAD` recall (`49.09%`), and V2–V4 are disconnected from `edge/main.py`. |
| **Edge Processing** | **4.0 / 10** | Solid camera/GPS/evidence/queue architecture, **but broken by `TemporalValidator -> EventEngine` double-gating**, uninstalled/buggy ByteTrack bridge, disabled seg model, missing binary evidence upload, and unauthenticated `:8001` stream. |
| **Database & GIS** | **4.5 / 10** | Well-structured 18-table relational schema and unbroken 9-step Alembic chain, **but PostGIS migration skips extension creation**, `geog` columns are never written/queried, `GPSPoint.timestamp` is a string, and 0 `ondelete` cascades exist. |
| **Real-Time Communication** | **5.0 / 10** | 4 WS channels and frontend exponential-backoff client exist, **but WS has 0 auth**, `ConnectionManager` has concurrency/leak hazards, double broadcasts occur, and fallback polling fakes `"live"` status. |
| **Security** | **2.5 / 10** | Has bcrypt, HS256 JWT, RBAC helpers, and security headers, **but critically compromised** by client-bundled `X-API-Key` precedence, unauthenticated `/chunks/dispatch` & `/demo/continuous/*`, `VIEWER` issue mutations, notification IDOR, `DEMO_MODE` bypass, and Leaflet Stored XSS. |
| **Performance** | **4.5 / 10** | Async SQLAlchemy and frame-rate pacing exist, but hindered by Python Haversine/chunk scans, multi-commit ingestion, unbounded `events_queue.json`, 127 MB frontend video bundle, and `/live` 1.5s flood bug. |
| **Testing** | **4.5 / 10** | 13 backend + 5 edge test files cover basic flows/auth/verification, **but tests could not run here**, `conftest.py` bypasses Alembic, `test_event_ingestion.py` swallows errors, 7 routers + PostGIS have 0% coverage, edge tests are excluded from CI, and frontend has 0 tests. |
| **Deployment Readiness** | **3.0 / 10** | Dockerfiles/Compose/Render/CI exist, **but `Dockerfile.edge` fails to build (`.dockerignore`)**, entrypoint fails without weights, `docker-compose` hard-mounts `/dev/ttyUSB0`, `ci.yml` has wrong `JWT_SECRET_KEY` & missing `PYTHONPATH`, and `render.yaml` deploys insecure demo defaults. |
| **SIH26124 Compliance** | **4.0 / 10** | Strong coverage of road-defect lifecycle, multi-bus verification, and GIS concepts, **but missing core SIH26124 detections** (waterlogging, missing dividers, zebra crossings, hit-and-run/collision) and lacking runnable trained weights. |
| **OVERALL READINESS** | **4.4 / 10** | **Strong architectural prototype and hackathon demo, NOT production-ready.** Requires immediate P0 security hardening, Edge weight provisioning, pipeline bug fixes, and true PostGIS/Docker verification before pilot deployment. |
