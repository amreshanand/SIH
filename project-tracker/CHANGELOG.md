# CHANGELOG — SINGULARITY (SIH 2026)

> **Mandatory Rule (Part 16):** Every meaningful project update—feature work, bug fix, schema/API/model change, dependency change, or baseline audit—MUST be logged here before completing a task.

---

## [CHG-2026-12-23-06] — Next Execution Sprint: RDD2022 Research, RAD ROI Analysis, PostGIS CI Workflow, Docker/Optional-Dep Fixes

- **Date & Time:** `2026-12-23`
- **Status:** Uncommitted local changes on `main` above `986b053` (not committed/pushed).
- **Description:**
  - **Dataset Research & RAD Error Analysis (no downloads / no new training):** Verified `exp01` (`csv_best=0.21137` ep 8) and `exp02` (`csv_best=0.08624` ep 20) match saved JSON reports & `.pt` weights. Discovered **`90%+` of RAD `RoadDamages` boxes sit in the bottom 30% of frames** (`yc p10=0.73–0.75, med=0.84–0.87`) and `85.2%` co-occur with vehicles/people; documented RDD2022 (`10.6084/m9.figshare.21431547`, `CC BY 4.0`, `~12.36 GB` zip, India `~7,706` imgs, `D00`/`D10`/`D20`/`D40`) + Figshare 2,000+ FHD pothole (`CC BY 4.0`) & Chitholian 665-img pothole options in `AI_MODEL_INVENTORY.md` without downloading.
  - **Isolated PostGIS CI Workflow (`.github/workflows/postgis.yml`, `.github/workflows/ci.yml`):** Added dedicated `postgis/postgis:16-3.4` workflow checking extension availability, `alembic upgrade/downgrade/upgrade`, `geography` columns, GiST indexes, `ST_Distance`/`ST_DWithin`, and enforcing non-skip on `test_live_postgis_columns_srid_gist_proximity_and_distance`. Fixed `ci.yml:62` `DATABASE_URL` to `postgresql+psycopg2://`. YAML validated locally (`ALL YAML VALID`); remote execution pending push.
  - **Optional Dependencies & Docker Readiness (`edge/requirements-ml.txt`, `models/classification/src/inference.py`):** Commented out `paddleocr>=2.7.0` in `edge/requirements-ml.txt` to match `Dockerfile.edge:15` and `ocr_enabled=False`. Decoupled `IMAGENET_MEAN`/`IMAGENET_STD` from training-only `dataset.py` inside `models/classification/src/inference.py`, eliminating `imagehash`/`matplotlib`/`pandas`/`tqdm` import crashes in V2/V3 tests (`pytest edge/tests`: **`61 passed, 2 failed`** — the 2 failures honestly assert `is_available=True` while V2/V3 `.pt` weights remain absent).

---

## [CHG-2026-12-23-05] — Milestone 2 Real-AI E2E Verification, Eliminated Silent `DEFAULT_DISTRIBUTION` Traffic Fabrication & Compose Hardening

- **Date & Time:** `2026-12-23`
- **Status:** Uncommitted working tree changes on `main` above `986b053` (not committed/pushed; awaiting explicit authorization).
- **Description:**
  - **Real-AI Milestone 2 E2E (`backend/tests/test_milestone2_real_ai_e2e.py`):** Verified genuine `models/yolov8n.pt` (COCO pretrained, Apple M4 MPS) over `rad_pothole_dashcam.mp4` → `ByteTrackEngine` → `RoadSegmenter` → `EvidenceCapture` → authenticated `POST /api/evidence` + `POST /api/events` → PostgreSQL `TrafficRecord` (exact tracked count) → 500m `road_chunks` (`206`) → `GET /api/traffic/heatmap` → post-commit WebSocket broadcast (`1/1 PASSED` in `2.72s`). Explicitly labels GPS as `SIMULATED` and `inference_mode` as `PRETRAINED_MODEL_INFERENCE`.
  - **Traffic Fabrication Bug Fix (`backend/app/services/traffic_service.py`):** Stopped silently inventing `DEFAULT_DISTRIBUTION` (`21` fake vehicles) when events carry no traffic telemetry (`return None`), and honored explicit `metadata_json["vehicle_count"]` instead of blindly summing raw frame counts. Updated 4 tests (`test_event_ingestion.py`, `test_p1_03_ingestion_atomicity.py`, `test_sprint_phase_a_b_contracts.py`, `test_sprint_phase_b_analytics_security.py`) to supply or assert real traffic counts.
  - **Docker Compose Reliability (`docker-compose.yml`):** Fixed `DATABASE_URL_SYNC` to `postgresql+psycopg2://`, added persistent `evidence_data:/app/data/evidence` volume, and switched `edge.depends_on.backend` to `condition: service_healthy`. Validated YAML syntax (`docker-compose.yml YAML OK`); live `docker build` remains blocked (no container runtime installed).
  - **Full Verification:** Backend `pytest` **`151 passed, 1 skipped`** (`60.27s`), Edge `pytest` (incl. V4) **`60 passed`**, core Ruff **`All checks passed!`**, repo AST **`218/218`**, Alembic `heads`/`current` **`a1b2c3d4e5f6`**.

---

## [CHG-2026-12-23-04] — AI/ML Phase: Apple M4 MPS Stack, RAD Leakage Audit, Controlled Experiments (`exp01`/`exp02`) & Real COCO Video Inference

- **Date & Time:** `2026-12-23`
- **Type:** AI/ML Environment / Training Pipeline / Model Evaluation / Real Inference Verification
- **Description:**
  - **Dataset Audit & Portable Config (`data/rad_dataset/rad_data.yaml`, `models/training/rad_train.py`):** Verified `2,878` `1920x1080` frames (`1,965` train / `533` val / `380` test across `162` videos) with `0` cross-split video/MD5 overlap, `0` corrupt images, `0` bad boxes, `55.7%` empty train background frames, and `2` internal train duplicates. Replaced hardcoded path with `path: .`; upgraded `rad_train.py` with portable YAML resolution, `_probe_mps_available()`, F1/per-class/test metrics, `psutil` snapshots, and non-destructive `--no-export-weights` / `--export-report`.
  - **Isolated ML Stack & Pretrained Base (`.venv`, `models/yolov8n.pt`):** Installed `torch==2.16.0`, `torchvision==0.29.2`, `ultralytics==8.4.254` (`numpy==1.26.4`). Confirmed Apple M4 MPS forward/backward + TAL training works cleanly. Downloaded official `yolov8n.pt` (`6.3 MB`, SHA-256 `f59b3d833e2ff32e194b5bb8e08d211dc7c5bdf144b90d2c8412c47ccfc83b36`). Did NOT download the Kaggle classification-only dataset.
  - **Controlled Experiments (Evaluated on unmodified `533` val / `380` test splits):**
    - `smoke_yolov8n_mps` (`1e`, `640px`, `batch=8`, MPS): `mAP@50=0.065`, `RoadDamages=0.0121` (`87.6s`, `2.12 GB`).
    - `exp01_yolov8n_rad_640_15e` (`15e`, `640px`, 6-cls): Val `P=0.568, R=0.326, F1=0.414, mAP@50=0.2112, mAP@50-95=0.1008` (Test `0.1892`); `RoadDamages` Val `0.0813` / Test `0.0494` (`12.14ms` / `82.4 FPS` MPS).
    - `exp02_rad_roaddamages_1cls` (`25e`, `640px`, balanced 1-cls `495` train): peaked ep 20 at Val `mAP@50=0.0863` (`P=0.227, R=0.120, F1=0.157`), Test `mAP@50=0.0687` (`P=0.100, R=0.174, F1=0.127`, `15.84ms` / `63.1 FPS` MPS). **Intentionally NOT promoted to `models/road_damage.pt`**.
  - **Real Inference & Tests:** Verified real `FrameInferenceEngine` + `EdgePipeline` inference on 3 local MP4s: `models/yolov8n.pt` (COCO) detected `260` vehicles/people (`rad_pothole_dashcam.mp4`, avg conf `0.613`) & `162` (`highway_corridor.mp4`, avg conf `0.581`), while `exp02` emitted `0` detections `>=0.50` across all 3 videos and `EdgePipeline._ai_mode_label()` honestly returned `DEGRADED`. `edge/tests` incl. `test_classification_v4.py`: **`60 passed` (`4.67s`)**; `v2/v3` now blocked only on optional `imagehash`. Core Ruff: **`All checks passed!`**.

---

## [CHG-2026-12-23-03] — Tracker Reconciliation, Playwright Chromium E2E Suite (`5/5`), ESLint Debt Reduction (`40 -> 16`) & AI/ML Host Audit

- **Date & Time:** `2026-12-23`
- **Status:** Prepared for review, commit & push on `main` (excluding untouched local presentation PDF rename).
- **Description:**
  - **Simulated/Synthetic Boundary Reconciliation:** Documented zero silent production mocks vs explicitly gated demo/simulation/test harnesses across `PROJECT_MASTER_TRACKER.md` & `FEATURE_IMPLEMENTATION_TRACKER.md`.
  - **Playwright Browser E2E (`frontend/e2e/`, `frontend/playwright.config.ts`, `frontend/package.json`):** Installed `@playwright/test` + Chromium (`v1260`), created isolated `urbansense_test` backend harness (`e2e_backend.py` on `:8002`) + 5 Chromium E2E tests (`app.spec.ts`), verifying `/login`, `/live` (0 synthetic `POST /api/events` + JPEG load), `/map` (inert XSS popup + `Congestion Heatmap` + `500m Chunks`), `/issues`, `/authorities`, `/analytics`, `/traffic`, `/fleet`, `/admin`, `/verification`, `/system`, `/`, and `VIEWER` RBAC enforcement (`5/5 PASSED` in `22.4s`).
  - **ESLint Config (`frontend/eslint.config.mjs`):** Added `.test-build/**`, `playwright-report/**`, and `test-results/**` to `globalIgnores`, reducing repo-wide `npm run lint` problems from `40` to `16` (`10` err, `6` warn; `0` across all 10 edited modules + `e2e/`).
  - **AI/ML & Host Audit (`project-tracker/AI_MODEL_INVENTORY.md`):** Updated stale `MOD-09`/`MOD-11` status notes and added verified host hardware (`Apple M4`, `16 GB` RAM, `323.1 GB` free, Python `3.12.16`), `data/rad_dataset` (`2,878` frames), `rad_data.yaml`/`rad_train.py` config bugs, and un-downloaded `torch`/`ultralytics`/`yolov8n.pt` size/training requirements.
  - **Cleanliness:** Removed transient `backend/benchmarks/` and `e2e_smoke_sample.jpg`; confirmed `ruff check` (`All checks passed!`) & repo AST (`217/217`).

---

## [CHG-2026-12-23-02] — Deep Master Execution Sprint (Phases A–H Hardening, Spatial Heatmap, Chunk Metrics, Auto-`CLEAR` & Camera Stabilization)

- **Date & Time:** `2026-12-23`
- **Status:** Uncommitted local changes on `main` (on top of pushed `aa616d0`) — held pending explicit user commit/push authorization.
- **Type:** Multi-Layer Completion Sprint (Backend / GIS / Edge / AI Provenance / Frontend / CI)
- **Description:**
  - **Backend & GIS (`insights.py`, `analytics.py`, `buses.py`, `ratelimit.py`, `security_middleware.py`, `schemas/{event,verification}.py`, `api/verification.py`, `road_chunking_service.py`, `issue_service.py`, `app/__init__.py`):**
    - Unified severity-weighted `road_health` formula across `/api/analytics/road-health` and `/api/analytics/insights`.
    - Added `bus_number` + UUID lookup on `GET /api/buses/{bus_id}`, `/api/buses/{bus_id}/cameras`, and `POST /api/verification` (`404` on unknown bus).
    - Deduplicated `SlidingWindowLimiter` into `ratelimit.py` & `AuthRateLimitMiddleware`, wired `config.py` limits, and bounded `_hits` (`max_keys=10_000`) with stale eviction.
    - Enforced nested `ClassificationEvidence` validation on `EventCreate.metadata_json["classification"]`, added `X-Request-ID` header propagation, and added global unhandled 500 JSON error safety.
    - Implemented per-chunk `historical_defect_count`, `last_inspection_at`, `traffic_sample_count`, `traffic_density_avg`, `congestion_score_avg`, `maintenance_priority_score`, configurable `chunk_size_m` (`500m` default vs `100m`), and congestion-weighted `repair_priority_score` on `Issue.metadata_json`.
  - **Edge & AI Provenance (`edge/camera/stabilizer.py`, `edge/inference/result.py`, `edge/config/settings.py`, `edge/main.py`):**
    - Added `InferenceMode` (`REAL_MODEL_INFERENCE`..`MODEL_UNAVAILABLE`), replaced `ModelMode.MOCK` default with `ModelMode.REAL`, and updated `_build_incident()` to use `_ai_mode_label()`.
    - Implemented `FrameStabilizer` phase-correlation motion smoothing, road-zone check in `_detect_pedestrian_risk`, `ego_gps_speed_kmh` in `_detect_rash_driving`, calibrated `_traffic_density`, and automated `verify_nearby_issues()` `CLEAR` verification reporter.
    - Inspected external `programmerrdai/road-issues-detection-dataset` (`~503 MB`, `9,660` JPGs, `CC0-1.0`, classification-only) and local `data/rad_dataset/` (`2,878` YOLO-labeled frames).
  - **Frontend (`app/map/page.tsx`, `app/authorities/page.tsx`, `app/analytics/page.tsx`, `components/ui/Card.tsx`, `py-0.5` fixes, `tests/sprintUiAndContracts.test.ts`):**
    - Added toggleable `Congestion Heatmap` (`L.circle` density hotspots from `/api/traffic/heatmap` + `issues`) and eliminated all 6 ESLint errors & 4 warnings in `map/page.tsx`.
    - Fixed `authorities/page.tsx` `DETECTED`/`CONFIRMED` `consensus_level` filtering + error banner, `analytics/page.tsx` `loadError` banner, `Card.tsx` purged `via-${color}` `topAccent`, and 12 `py-0.2` typos -> `py-0.5`.
  - **CI & Compose (`.github/workflows/ci.yml`, `docker-compose.yml`):** Commented Linux-specific `/dev/ttyUSB0` hardware mount in `docker-compose.yml` and added `edge` non-ML pytest + `frontend` unit test jobs to `ci.yml`.
- **Post-Final-Edit Verification:**
  - Backend `pytest`: **`150 passed, 1 skipped`** (`test_live_postgis_columns_srid_gist_proximity_and_distance` skipped/`BLOCKED`).
  - Edge non-ML `pytest`: **`58 passed`** (`test_classification_v2/3/4` blocked on `torch`/weights).
  - Frontend: `npx tsc --noEmit` (`0` err), `eslint` across 10 modified modules (`0` err, `0` warn; `40` repo-wide legacy), `node --test` **`23 passed`**, `npm run build` **`22/22` routes**.
  - Core Python Ruff (`F401,F821,F841,E712,I001,W291,W293,F541` on `backend/app backend/tests edge/`): **`All checks passed!`**; AST **`216/216`**; Alembic **`a1b2c3d4e5f6 (head)`**.

---

## [CHG-2026-12-23-01] — Master Execution Sprint (`TASK-A01` .. `TASK-H02`)

- **Date & Time:** `2026-12-23`
- **Commit Hashes:** `f185677`, `3176f8a`, `b0dd9a0`, `fdd8246` + tracker commit (`main`; baseline `4bd22ea`)
- **Type:** Multi-Phase Hardening / Contracts / Edge AI / UI Honesty / End-to-End QA / Compliance Audit
- **Description:**
  - **Phase A (`A01–A03` — Quality, Contracts, Security):** Resolved `69+` Ruff issues (`F401`/`F821`/`E712`/`I001`/`W291`/`W293`) across `backend/app`, `backend/tests`, and `edge/` (added `TYPE_CHECKING` forward refs in `models/bus.py` & `models/event.py`); added `bus_speed` to `GET /api/traffic`, `department` to `POST /api/admin/users` & `frontend/lib/api.ts`, and `consensus_level` filtering + batched `evidence_urls` hydration to `GET /api/issues`; formally documented & deferred `BUG-008` `HttpOnly` JWT cookie migration pending CSRF/CORS redesign.
  - **Phase B (`B01–B04` — PostGIS Readiness, Chunking & Backend Hardening):** Confirmed PG `16.16` lacks PostGIS (`BLOCKED`), kept `a1b2c3d4e5f6` single Alembic head, added `500m` `in_corridor` guard (`BUG-025`) in `road_chunking_service.py` + `issue_service.py`, fixed `chunks/summary` real `length_m` sum, chunk details confidence/timestamps & `manifest` damaged-surface taxonomy, synced `Event.track_id` to `BigInteger` (`BUG-024`), hardened GPS/NaN/Inf/UTC validation across `schemas/{bus,incident,verification,event}.py`, added duplicate `bus_number` `409` handling, and replaced `.distinct(col)` queries with window functions in `buses.py`.
  - **Phase C (`C01–C04` — AI/CV Audit, Availability & Missing SIH Classes):** Verified 0 `.pt`/`.onnx` weights and missing `torch`/`ultralytics`/`byte_tracker` in `.venv`; audited V2/V3/V4 classification evaluation reports (`V4` failed `49.09% < 65%` `DAMAGED_ROAD` recall gate); added `FrameInferenceEngine.availability()` & honest `_ai_mode_label()` (backward-compatible with test stubs via `_inference_availability()`); fixed `BUG-017` in both `edge/detection/classes.py` and `edge/inference/yoloframe.py` so `"waterlogging"`/`"flooding"` survive normalization; authored `TASK_C01_AI_MODEL_AND_INFERENCE_AUDIT.md`.
  - **Phase D (`D01–D03` — Edge Runtime, GPS & Queue):** Bounded `_unique_vehicles` (`2000`) & `_track_motion` (`30s`), emitted `edge_state.snapshot()` + latency + `models` in `_heartbeat_loop` (`FE-EDGE-021`), wired runtime primary↔simulated GPS fallback & recovery provenance (`_gps_source_label`).
  - **Phase E (`E01–E04` — UI Honesty, `BUG-020`, Regression Tests):** Removed `DEFAULT_DEMO_*` / `FLEET_STATUS` mocks (`/`), static `POTHOLE 0.88` / `24 FPS` overlays (`/command-center`), fake `85%` / `103.0 km` / `92.5%` / `206` defaults (`/traffic`, `/analytics`), and gated `/api/stream/{status,fleet}` mocks behind `is_demo_allowed`; fixed `BUG-020` (`/map` `snapPrecision` clustering + `/issues` `REOPENED` + `consensus_level` + `failedThumbs` thumbnails) and `CLEARED` -> `CLEAR` in `verification/page.tsx`; added `sprintUiAndContracts.test.ts`.
  - **Phase F (`F01–F03` — Local MP4 E2E, Proximity Guard & Timeline):** Added GPS proximity check (`_haversine_m`, `422` out-of-range) & append-only `IssueResolution` creation in `verification_service.py`; added `test_conflicting_bus_observations_require_clear_threshold_and_write_timeline` in `test_verification.py`; built `test_sprint_f01_camera_to_dashboard.py` (real `FileVideoSource` decoding MP4 + synthetic pothole injection -> `ByteTrack` -> `TemporalValidator` -> `EvidenceCapture` -> `EventUploadQueue` outage & retry -> `/api/evidence` + `/api/events` -> WS -> Authority assign -> 3-bus `CLEAR` -> `RESOLVED` + timeline).
  - **Phase G–H (`G01–H02` — Deployment, Compliance & Reports):** Documented Docker/Compose, CI, and Render readiness caveats (`TASK_G01_G03_DEPLOYMENT_READINESS_REPORT.md`), mapped all 22 official SIH26124 requirements (`0/22` strict ML+hardware verified, `4/22` software-verified) and 28 PPT claims (`TASK_H01_H02_SIH_COMPLIANCE_AND_PPT_REPORT.md`), updated all trackers, and authored `MASTER_EXECUTION_SPRINT.md` + `SINGULARITY_MASTER_EXECUTION_FINAL_REPORT.md`.
- **Tests Executed (Post-Final-Edit):**
  - Backend `pytest` (`urbansense_test`): **`144 passed, 1 skipped`** (`45.63s`; `test_live_postgis_columns_srid_gist_proximity_and_distance` skipped/`BLOCKED`).
  - Non-ML Edge `pytest`: **`54 passed`** (`0.99s`; `test_classification_v2/3/4` blocked on `torch`).
  - Frontend: `npx tsc --noEmit` (`0` err), `node --test` **`22/22 passed`**, `npm run build` (`22/22` routes), repo `npm run lint` (`52` pre-existing problems; `0` err/`0` warn on 9 non-map modified FE files).
  - Ruff (`F401,F821,F841,E712,I001,W291,W293,F541` on `backend/app backend/tests edge/`): **`All checks passed!`** (`0` err; `scripts/` has `83` legacy findings).
  - Python AST: **`213/213` valid**; Alembic: **`a1b2c3d4e5f6 (head)`**.

---

## [CHG-2026-12-22-04] — Repository Cleanup, Git Hygiene, Multi-Commit Organization & Pre-Push Validation

- **Date & Time:** `2026-12-22 21:55 IST`
- **Commit Hashes:** `2830343`, `6aa9f9c`, `5545be1`, `4971459`, `f23df85`, `00f8133`, `1517669`, `aaacd7a` + tracker commit (`main`)
- **Type:** Maintenance / Formatting / Security / Version Control
- **Description:**
  - **Artifacts & Ignore Hygiene:** Removed accidental empty `86`-byte `backend/package-lock.json`, local `.DS_Store` files (`./.DS_Store`, `doc/.DS_Store`); expanded `.gitignore` to exclude `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `.test-build/`, `test-results/`, `playwright-report/`, `.env.*` (`!.env.example`), and `data/evidence/*.{webp,tmp}`; removed duplicate `CLUSTER_DISTANCE_METERS=50` entry in `.env.example`.
  - **Formatting & Dead Code Cleanup:** Fixed `52` safe `F401`/`I001`/`W291`/`W293` diagnostics across the 63 changed Python files (`all checks passed!` under `F401,F821,I001,W291,W293`), resolved `F821` `"IssueAssignment"` in `backend/app/api/issues.py:13`, removed unused `seg_end_m` in `edge/gps/simulated.py`, cleaned `mint_token` + nested `with` blocks in `test_p1_05_websocket_security.py`, modernized `edge/streaming/server.py`, and removed unused `activeIssues` in `frontend/app/page.tsx`.
  - **Secret & Large-File Audit:** Scanned all 116 candidate changed/untracked paths (0 real secrets or private keys; only test/CI localhost URLs & `.env.example` placeholders). Confirmed `.env` stays untracked/ignored. Verified new `doc/SIHPresentation_SINGULARITY.pptx (1).pdf` (`7.18 MB`) is well below GitHub limits; documented pre-existing tracked media (`bus_dashcam.f398.mp4.part` `103.68 MB` and `frontend/public/videos/*.mp4`) already present in baseline `8ed7324`.
  - **Multi-Commit Organization:** Split working tree cleanly into 8 code/config/doc/test commits (`2830343`..`aaacd7a`) plus this final tracker/report commit before pushing in one normal `git push origin main` (push confirmation recorded strictly after execution).
- **Tests Executed:** Backend `pytest` **`138 passed, 1 skipped`** (PostGIS skipped/blocked on PG 16.16); Edge non-ML `pytest` **`51 passed`**; Python AST **`210/210`**; Alembic head **`a1b2c3d4e5f6`**; Shell/YAML static checks **`OK`**; Frontend `tsc` **`0` errors**, targeted `eslint` **`0` errors** (`2` pre-existing `<img>` warnings), `node --test` **`17 passed`**, `npm run build` **`22/22` routes**.

---

## [CHG-2026-12-22-03] — P1 TASK 5 (`TASK-P1-05`): WebSocket Security, Edge MJPEG Hardening & Frontend Sync

- **Date & Time:** `2026-12-22 15:45 IST`
- **Commit Hash:** Uncommitted working tree on `main` (base `8ed7324`)
- **Type:** Security / Real-Time / Edge / Frontend (`FE-BACK-019`, `FE-EDGE-020`, `FE-FRONT-018`, `BUG-016`, `BUG-021` Fixed & Verified Locally; `BUG-020` & `BUG-008` JWT Cookie Out-of-Scope/Deferred)
- **Description:**
  - **Authenticated Backend WebSockets & Hardened `ConnectionManager` (`handlers.py`, `manager.py`, `__init__.py`):**
    - Rejected query-string credentials (`1008`) on all 4 `/api/ws/*` routes; implemented pre-accept header auth or first-frame JSON `{"type":"auth","token"}` handshake (`_WS_AUTH_TIMEOUT_SECONDS = 5.0`) using a short-lived `NullPool` async engine.
    - Preserved browser JWT vs non-browser `X-API-Key` separation (`VIEWER` denied on `/api/ws/camera/{id}`; Edge key allowed only on non-browser `/api/ws/camera/{id}`); scoped `/api/ws/notifications` to `notifications:{user.id}`.
    - Hardened `ConnectionManager` with `asyncio.Lock`, shallow-copy broadcast iteration, automatic dead-socket & empty-channel cleanup, and `await ws_manager.close_all()` inside FastAPI `lifespan` shutdown.
  - **Removed Duplicate Broadcasts & Secured Camera Stream Descriptor (`events.py`, `verification.py`, `notification_service.py`, `demo.py`, `streaming.py`):**
    - Removed redundant `issue_updated` append in `events.py` (already queued by `issue_service.py`) and deduplicated queued broadcasts by `(channel, type, entity_id)`.
    - Suppressed `WS` broadcast on deduplicated verifications in `verification.py`.
    - Scoped `NotificationService` & `demo.py` notification pushes to `notifications:{user_id}`; guarded `GET /api/stream/camera` with `require_authority`.
  - **Secured Edge `:8001` MJPEG Server (`edge/streaming/server.py`, `edge/config/settings.py`, `edge/main.py`):**
    - Rejected URL query secrets (`400`), enforced HS256 `Authorization: Bearer` (`ADMIN`/`AUTHORITY`) or non-browser `X-API-Key` auth (`401`/`403`), replaced wildcard `*` CORS with configured origin allowlist (`edge_settings.cors_origins`), and added `threading.Event` clean `stop()` shutdown.
  - **Frontend WS Synchronization & Stats Refresh (`wsClientController.ts`, `useWebSocket.ts`, `app/page.tsx`):**
    - Extracted pure TS `createWSClientController` using first-frame `{type:"auth",token}`, halting infinite retries on `1008` until `"auth-changed"`, preserving honest `"connecting" | "live" | "reconnecting" | "offline"` states (HTTP fallback never forces `"live"`), polling channel-specific REST endpoints, deduplicating sliding message IDs, cleaning up on unmount, and Incrementing `messageSeq` for `app/page.tsx` KPI refreshes past 100 messages.
- **Files Created / Modified:**
  - `backend/app/websocket/{manager,handlers}.py`, `backend/app/__init__.py`, `backend/app/services/notification_service.py`, `backend/app/api/{events,verification,demo,streaming}.py`
  - `edge/config/settings.py`, `edge/main.py`, `edge/streaming/server.py`
  - `frontend/lib/wsClientController.ts` *(new)*, `frontend/hooks/useWebSocket.ts`, `frontend/app/page.tsx`
  - `backend/tests/test_p1_05_websocket_security.py` *(new)*, `edge/tests/test_p1_05_mjpeg_security.py` *(new)*, `frontend/tests/wsSync.test.ts` *(new)*
  - `project-tracker/{PROJECT_MASTER_TRACKER,FEATURE_IMPLEMENTATION_TRACKER,BUG_AND_ISSUE_TRACKER,API_AND_DATABASE_TRACKER,TESTING_AND_QA_TRACKER,IMPLEMENTATION_ROADMAP,RELEASE_READINESS,CHANGELOG}.md`, `project-tracker/reports/TASK_P1_05_EXECUTION_REPORT.md` *(new)*
- **Tests Executed:**
  - `.venv/bin/pytest backend/tests/ -v`: **`138 passed, 1 skipped`** (`test_p1_05_websocket_security.py` `7/7`, `test_websocket.py` `3/3`, `test_verification.py` `5/5`, `test_event_ingestion.py` `7/7`; PostGIS test skipped/`BLOCKED` on missing PG@16 PostGIS binaries).
  - `.venv/bin/pytest edge/tests/{test_p1_05_mjpeg_security,test_p1_03_gps_and_ids,test_evidence_upload_p1_02,test_temporal_tracking_p0_05,test_events,test_edge_hardening}.py -v`: **`51 passed`**.
  - `frontend/`: `npx tsc --noEmit` (`0` errors), targeted `npx eslint` (`0` errors, `1` pre-existing warning on `app/page.tsx:182`), `node --test` (`17 passed` across `4` test files incl. `wsSync.test.ts` `5/5`), `npm run build` (`22/22` routes).
  - Python AST check: **`210/210` files valid**; `.venv/bin/ruff check` across 7 touched Python files returned `39` pre-existing/style findings (see report).

---

## [CHG-2026-12-22-02] — P1 TASK 4 (`TASK-P1-04`): PostGIS Migrations, Spatial Queries, Persisted `road_chunks` & Chunk SQL Pagination

- **Date & Time:** `2026-12-22 14:25 IST`
- **Commit Hash:** Uncommitted working tree on `main` (base `8ed7324`)
- **Type:** Database / GIS / Backend (`FE-GIS-005`, `FE-GIS-011` Verified; `FE-GIS-012` / `BUG-009` Code Fixed & Live PostGIS Runtime `BLOCKED`; `BUG-013` Fixed & Verified)
- **Description:**
  - **Fixed PostGIS Migration Ordering & Added Forward Migration (`3a4b5c6d7e8f`, `a1b2c3d4e5f6`):**
    - Updated `backend/alembic/versions/3a4b5c6d7e8f_postgis_geometry_columns.py` to check `pg_available_extensions` before attempting `CREATE EXTENSION IF NOT EXISTS postgis`, add `geography(Point, 4326)` columns + GiST indexes + `urbansense_sync_geog()` triggers on all 6 spatial tables, and support clean downgrades.
    - Created `backend/alembic/versions/a1b2c3d4e5f6_postgis_spatial_and_road_chunks.py` (down_revision `9b0c1d2e3f4a`) adding persisted `road_chunks` (`RoadChunk` ORM model in `backend/app/models/road_chunk.py`), expression index `ix_issues_metadata_chunk_id`, and idempotent PostGIS backfill/triggers/`geog_line` (`LineString, 4326`) when PostGIS binaries are present.
    - Verified `alembic downgrade 9b0c1d2e3f4a` -> `alembic upgrade head` (`a1b2c3d4e5f6`) against live PostgreSQL `16.16`; PostGIS binaries are unavailable on local PG@16 (`postgis 3.7.0_1` Homebrew bottle targets PG@18/@19), so PostGIS extension/GiST runtime remains `BLOCKED`.
  - **Implemented PostGIS Spatial Helpers & Wired `issue_service.py` (`spatial.py`, `issue_service.py`):** Upgraded `distance_m_async` to WGS84 spheroidal `ST_Distance(...::geography)`, added `within_m()`, `sync_geog_point()` (table-whitelisted), and `find_nearby_issues_postgis()` (`ST_DWithin` on GiST-indexed `geog`), wired into `create_or_merge_issue()` with documented Haversine fallback when PostGIS is absent.
  - **Persisted 500m Road Chunks & Fixed SQL Filtering/Pagination (`road_chunking_service.py`, `chunks.py`, `issues.py`):**
    - Added PostgreSQL `pg_insert(...).on_conflict_do_nothing` chunk persistence (`206` 500m Pune segments; preserved `500m` size untouched vs `~100m` doc concept).
    - Moved `chunk_id` filtering in `GET /api/issues` into SQL BEFORE `COUNT(*)`, `ORDER BY created_at DESC, id ASC`, `OFFSET`, and `LIMIT`; added `chunk_id`, `skip`, and `limit` filtering/pagination to `GET /api/chunks` and `_validate_chunk_id()` (`400`/`404`) across `/api/chunks*` and `/api/issues`.
- **Files Created / Modified:**
  - `backend/alembic/versions/3a4b5c6d7e8f_postgis_geometry_columns.py`, `backend/alembic/versions/a1b2c3d4e5f6_postgis_spatial_and_road_chunks.py` *(new)*
  - `backend/app/models/{road_chunk.py (new), __init__.py}`
  - `backend/app/services/{spatial,issue_service,road_chunking_service}.py`, `backend/app/api/{chunks,issues}.py`
  - `backend/tests/test_p1_04_postgis_and_chunks.py` *(new)*
  - `project-tracker/{PROJECT_MASTER_TRACKER,FEATURE_IMPLEMENTATION_TRACKER,BUG_AND_ISSUE_TRACKER,API_AND_DATABASE_TRACKER,TESTING_AND_QA_TRACKER,IMPLEMENTATION_ROADMAP,RELEASE_READINESS,CHANGELOG}.md`, `project-tracker/reports/TASK_P1_04_EXECUTION_REPORT.md` *(new)*
- **Tests Executed:**
  - `.venv/bin/pytest backend/tests/ -v`: **`131 passed, 1 skipped`** (`test_p1_04_postgis_and_chunks.py` `6 passed, 1 skipped` [`BLOCKED: PostGIS extension unavailable on local PG 16.16`]).
  - `.venv/bin/alembic -c backend/alembic.ini downgrade 9b0c1d2e3f4a && upgrade head`: **`PASSED` (`a1b2c3d4e5f6`)**.
  - `.venv/bin/ruff check backend/tests/test_p1_04_postgis_and_chunks.py backend/app/models/road_chunk.py`: **`All checks passed!`**.
  - Repo AST check (`208` `.py` files): **`208 passed`**.
- **Remaining Blockers:** Local PostgreSQL 16.16 lacks `postgis` binaries (`postgis` bottle targets PG@18/@19; Docker CLI not installed), so live PostGIS runtime verification (`ST_DWithin`, `GiST`, `geography(Point, 4326)`) remains `BLOCKED`.

---

## [CHG-2026-12-22-01] — P1 TASK 3 (`TASK-P1-03`): Idempotent Event/Incident Ingestion, GPS Fixed State, Collision-Safe IDs & Atomic Persistence

- **Date & Time:** `2026-12-22 14:15 IST`
- **Commit Hash:** Uncommitted working tree on `main` (base `8ed7324`)
- **Type:** Backend Reliability / Edge GPS & IDs / QA (`FE-BACK-008`, `FE-BACK-022`, `FE-EDGE-013`, `FE-EDGE-014`, `BUG-014`, `BUG-022`, `BUG-023`)
- **Description:**
  - **Idempotent Event & Incident Ingestion (`backend/app/api/events.py`, `incidents.py`):**
    - Added duplicate pre-checks plus `IntegrityError` rollback/re-query recovery returning HTTP `200` with the existing `EventResponse` / `IncidentResponse` for sequential and concurrent retries (`INCIDENT_BAD_FK` cleanly mapped to HTTP `422` rather than leaking 500).
    - Added savepoint (`db.begin_nested()`) protection in `_resolve_bus()` so concurrent first-time bus auto-registration does not fail with `IntegrityError`.
  - **Single-Transaction Atomic Persistence (`backend/app/api/events.py`, `backend/app/services/{traffic,notification,incident,issue}_service.py`):**
    - Added `auto_commit: bool = True` and `pending_broadcasts` support across sub-services so `POST /api/events` executes `Bus`, `Event`, `TrafficRecord`, `AuditLog`, `Issue`/`Incident`/`IssueEvent`/`IssueResolution`, and `Notification` writes inside a single database transaction with single `await db.commit()`, full `rollback()` on failure, and `ws_manager.broadcast()` strictly after commit.
    - Fixed `BUG-023` in `issue_service.py`: checked `distinct_buses_observed` at `:127`, switched `RS-2026` ID generation to collision-safe `uuid.uuid4().hex[:8].upper()`, and passed `bus_str` instead of raw `UUID` into `create_incident_notification()`.
  - **Fixed Permissive Duplicate Test (`backend/tests/test_event_ingestion.py`):** Removed `except Exception: pass` from `test_event_duplicate_id_rejected` and asserted HTTP `200`, unchanged IDs, and DB counts (`Event == 1`, `Issue.observation_count == 1`, `TrafficRecord == 1`, `AuditLog == 1`).
  - **GPS Fixed-State & Validation (`edge/gps/{base,phone_gps,nmea_gps,simulated,route_history}.py`):** Added shared `is_valid_coordinates()`, enforced `fixed=True` on valid fixes (`PhoneGPSProvider` valid HTTP 200 payloads, `NMEAGPSProvider._parse_rmc` active `'A'`, `SimulatedGPSProvider` initialized valid routes without fabricating accuracy/HDOP/satellites), downgraded degraded/stale caches to `fixed=False`, and guarded `RouteHistory.record()` against invalid coordinates.
  - **Collision-Safe Event IDs (`edge/main.py`, `edge/events/engine.py`):** Added `uuid4` hex suffixes to `EdgePipeline._next_event_id()` and `EventEngine.process_detection()`, fitting `String(50)` + `INC-` limits while preserving original `event_id` across queue retries/requeues.
- **Files Created / Modified:**
  - `backend/app/api/{events,incidents}.py`, `backend/app/services/{traffic,notification,incident,issue}_service.py`, `backend/tests/test_event_ingestion.py`, `backend/tests/test_p1_03_ingestion_atomicity.py` *(new)*
  - `edge/gps/{base,phone_gps,nmea_gps,simulated,route_history}.py`, `edge/main.py`, `edge/events/engine.py`, `edge/tests/test_p1_03_gps_and_ids.py` *(new)*
  - `project-tracker/{PROJECT_MASTER_TRACKER,FEATURE_IMPLEMENTATION_TRACKER,BUG_AND_ISSUE_TRACKER,API_AND_DATABASE_TRACKER,TESTING_AND_QA_TRACKER,IMPLEMENTATION_ROADMAP,RELEASE_READINESS,CHANGELOG}.md`, `project-tracker/reports/TASK_P1_03_EXECUTION_REPORT.md` *(new)*
- **Features & Bugs Affected:** `FE-BACK-008` (`40% -> 90%`), `FE-BACK-022` (`40% -> 90%`), `FE-EDGE-013` (`40% -> 90%`), `FE-EDGE-014` (`40% -> 90%`), `BUG-014`, `BUG-022`, `BUG-023` (`OPEN -> FIXED & VERIFIED`).
- **Tests Executed:**
  - `.venv/bin/pytest backend/tests/ -v`: **`125 passed, 1 warning`** (`test_event_ingestion.py` `7/7`, `test_p1_03_ingestion_atomicity.py` `5/5`, real Postgres 16).
  - `.venv/bin/pytest edge/tests/test_p1_03_gps_and_ids.py edge/tests/test_events.py edge/tests/test_edge_hardening.py edge/tests/test_temporal_tracking_p0_05.py edge/tests/test_evidence_upload_p1_02.py -v`: **`50 passed`** (`test_p1_03_gps_and_ids.py` `7/7`).
  - `.venv/bin/ruff check backend/tests/test_p1_03_ingestion_atomicity.py edge/tests/test_p1_03_gps_and_ids.py edge/gps/base.py edge/gps/route_history.py`: **`All checks passed!`**.
  - Repo AST check (`205` `.py` files): **`205 passed`**.
- **Remaining Limitations:** Live physical NMEA/Phone GPS hardware & YOLO weights remain unavailable (`BUG-001`).

---

## [CHG-2026-12-21-03] — P1 TASK 2 (`TASK-P1-02`): Authenticated Binary Evidence Upload, Edge Queue Dead-Letter Hardening & Frontend Evidence URL Alignment

- **Date & Time:** `2026-12-21 21:35 IST`
- **Commit Hash:** Uncommitted working tree on `main` (base `8ed7324`)
- **Type:** Feature / Security / Reliability (`FE-BACK-012`, `FE-EDGE-015`, `FE-EDGE-017`, `FE-FRONT-007`, `BUG-015`)
- **Description:**
  - **Backend Authenticated Multipart Evidence Upload (`backend/app/api/evidence.py`, `router.py`, `config.py`, `__init__.py`):**
    - Implemented `POST /api/evidence` guarded strictly by `require_edge_device` (`X-API-Key` non-browser only; human JWTs rejected with `401`, browser `Origin`/`Referer` rejected with `403`).
    - Enforced filename traversal/control-char checks (`400`), `.jpg`/`.jpeg`/`.webp` extension whitelist (`415`), MIME whitelist (`415`), bounded read at `settings.evidence_max_upload_bytes` (`10 MiB` default; `413` oversized, `400` empty), JPEG/WebP magic-bytes + `PIL.Image.verify()` container validation, and MIME/extension consistency checks.
    - Wrote uploaded bytes atomically (`tempfile.NamedTemporaryFile` + `os.fsync` + `0o644` + `os.replace`) with server-generated unique names (`ev_{ts}_{uuid12}.{ext}`) into `settings.resolve_path(settings.evidence_dir)` and aligned `/data/evidence` `StaticFiles` mount to that same path.
  - **Edge Capture, Queue & Binary-First Upload Pipeline (`edge/evidence/capture.py`, `edge/events/upload_queue.py`, `edge/main.py`):**
    - Fixed `EvidenceCapture.capture()` to scale & clamp bounding boxes by `scale = self.max_width / w` when resizing HD frames.
    - Updated `EventUploadQueue` so `mark_failed()` moves retry-exhausted records into `_dead_letters` (preserving `_retry_attempts`, `_failed_at`, `_failure_reason`) instead of silently dropping them; added crash recovery for `UPLOADING` states on `_load_from_disk()`; added bounded `_prune_states()` (`max_state_history=2000`) protecting active/dead-letter/retry keys; added `update_event()`, `dead_letters`, deduplicated `requeue_dead_letters()`, and `prepare_event_payload()` stripping `_`-prefixed internal keys.
    - Updated `EdgePipeline._queue_event()`, `_upload_evidence_file()`, `_submit_queued_event()`, and extracted shared `_flush_upload_batch()` so binary JPEG/WebP files upload to `POST /api/evidence` BEFORE `POST /api/events`, local paths never leak into `evidence_url`, and upload failures keep events safely queued/dead-lettered without calling `/api/events`.
  - **Frontend Evidence URL Resolver (`frontend/lib/api.ts`):** Hardened `getEvidenceImageUrl()` via `normalizeApiOrigin()` to prevent duplicate `/api` or `/data/evidence` prefixes, map `/evidence/...` legacy paths and bare filenames onto `${origin}/data/evidence/...`, and reject dangerous schemes (`javascript:`, `data:`, `vbscript:`, `file:`) and `..`/backslash traversal.
- **Files Created / Modified:**
  - `backend/app/api/evidence.py` *(new)*, `backend/app/api/router.py`, `backend/app/core/config.py`, `backend/app/__init__.py`
  - `edge/evidence/capture.py`, `edge/events/upload_queue.py`, `edge/main.py`
  - `frontend/lib/api.ts`
  - `backend/tests/test_evidence_upload.py` *(new)*, `edge/tests/test_evidence_upload_p1_02.py` *(new)*, `frontend/tests/evidenceUrl.test.ts` *(new)*
  - `project-tracker/{PROJECT_MASTER_TRACKER,FEATURE_IMPLEMENTATION_TRACKER,BUG_AND_ISSUE_TRACKER,API_AND_DATABASE_TRACKER,TESTING_AND_QA_TRACKER,IMPLEMENTATION_ROADMAP,RELEASE_READINESS,CHANGELOG}.md`, `project-tracker/reports/TASK_P1_02_EXECUTION_REPORT.md` *(new)*
- **Features & Bugs Affected:** `FE-BACK-012` (`40% -> 90%`), `FE-EDGE-015` (`40% -> 90%`), `FE-EDGE-017` (`40% -> 90%`), `FE-FRONT-007` (`20% -> 90%`), `BUG-015` (`OPEN -> FIXED & VERIFIED (PLAYWRIGHT UI PENDING)`).
- **Tests Executed:**
  - `.venv/bin/pytest backend/tests/ -v`: **`120 passed, 1 warning`** (`test_evidence_upload.py` `7/7`, incl. Postgres E2E + HTTP 200 byte match).
  - `.venv/bin/pytest edge/tests/test_evidence_upload_p1_02.py edge/tests/test_events.py edge/tests/test_edge_hardening.py edge/tests/test_temporal_tracking_p0_05.py -v`: **`43 passed`** (`test_evidence_upload_p1_02.py` `8/8`).
  - Frontend: `npx tsc --noEmit` (`0` errors), `npx eslint lib/api.ts tests/evidenceUrl.test.ts` (`0` errors/warnings), `npm run build` (`22/22` routes), `node --test` (`12/12` passed).
  - `.venv/bin/ruff check backend/app/api/evidence.py backend/tests/test_evidence_upload.py edge/tests/test_evidence_upload_p1_02.py`: **`All checks passed!`**.
  - Repo AST check (`203` `.py` files): **`203 passed`**.
- **Remaining Limitations:** Playwright browser E2E UI verification (`QA-FE-05`) not run; ML Edge tests (`torch`) & live camera weights remain `BLOCKED` (`BUG-001`).

---

## [CHG-2026-12-21-02] — P0 TASK 6 (`TASK-P0-06`): Backend Reliability, Nested JSONB Persistence, Edge `.dockerignore` & `scripts/seed_demo.py`

- **Date & Time:** `2026-12-21 21:05 IST`
- **Commit Hash:** Uncommitted working tree on `main` (base `8ed7324`)
- **Type:** Backend Reliability / DevOps / CLI Safety (`BUG-011` Verified; `BUG-007` Static Fix Verified / Docker Build Blocked; `BUG-013` JSONB Nested Verified; `BUG-019` Seed Script Fixed)
- **Description:**
  - **Fixed `ContinuousSensingService` (`BUG-011`, `backend/app/services/continuous_sensing.py`):**
    - Added `_resolve_route_id()` and updated `_ensure_bus()` to resolve UUIDs or `Route.route_name` values against PostgreSQL `routes`, defaulting safely to `None` on unseeded DBs or invalid strings instead of assigning `"PUNE-BRT-1"` to a UUID foreign key.
    - Updated `_emit_cycle()` verification pass to pass `evidence_url` explicitly (`None` for `"CLEAR"`, `"/evidence/pothole_detected_2.jpg"` for `"DETECTED"`) into `process_verification()`, align WebSocket broadcast keys (`result`, `verification_outcome`, `status`), and avoid counting deduplicated/missing results.
    - Replaced 5-digit millisecond `event_id` modulo with `f"EVT-LIVE-{uuid.uuid4().hex[:10].upper()}"` to prevent unique constraint collisions.
  - **Hardened `chunks.py` JSONB persistence (`backend/app/api/chunks.py`):** Used `copy.deepcopy(issue_model.metadata_json)` when dict-typed so nested structures are preserved safely on update alongside `work_order_id`, `dispatched_at`, and `chunk_id`.
  - **Fixed Edge Docker context (`BUG-007`, `.dockerignore`):** Removed `models/` exclusion so `Dockerfile.edge:21` (`COPY models/ ./models/`) receives model files/code in build context, while preserving secret/venv/cache exclusions and adding `.env.*` (`!.env.example`), `.venv/`, `venv/`, `env/`, and `models/runs/`. (`docker` CLI is not installed locally so container build remains `BLOCKED`.)
  - **Converted `scripts/seed_demo.py` to Python (`BUG-019` seed script portion):** Replaced bash script content with a clean Python 3 CLI (`--mode api|db`, `--dry-run`, `--force`, `--base-url`, `--token`/`--username`/`--password`) enforcing non-production guards (`ENVIRONMENT=production`, `PRODUCTION=true`, `/api/system/health` `production`/`demo_mode` checks). Marked executable (`chmod +x`). Reconciled `BUG-019` as `PARTIALLY FIXED` (leaving unrelated repo-wide Ruff cleanup in `TASK-P1-06`).
  - **Added 8-test PostgreSQL & static/CLI suite:** Created `backend/tests/test_p0_06_reliability.py` and execution report `project-tracker/reports/TASK_P0_06_EXECUTION_REPORT.md`.
- **Files Created / Modified:**
  - `backend/app/services/continuous_sensing.py`, `backend/app/api/chunks.py`, `.dockerignore`, `scripts/seed_demo.py`, `backend/tests/test_p0_06_reliability.py` *(new)*
  - `project-tracker/{PROJECT_MASTER_TRACKER,FEATURE_IMPLEMENTATION_TRACKER,BUG_AND_ISSUE_TRACKER,API_AND_DATABASE_TRACKER,TESTING_AND_QA_TRACKER,IMPLEMENTATION_ROADMAP,RELEASE_READINESS,CHANGELOG}.md`, `project-tracker/reports/TASK_P0_06_EXECUTION_REPORT.md` *(new)*
- **Features & Bugs Affected:** `FE-BACK-013` (`PARTIAL` `40%`, `PASSED`), `FE-BACK-018` (`PARTIAL` `40%`, `PASSED`), `FE-DEP-002` (`FAILED` -> `BLOCKED` `20%`), `BUG-007` (`FIXED (STATIC) — DOCKER BUILD BLOCKED`), `BUG-011` (`FIXED & VERIFIED`), `BUG-013` (`PARTIALLY FIXED`), `BUG-019` (`PARTIALLY FIXED`).
- **Tests Executed:**
  - `.venv/bin/pytest backend/tests/test_p0_06_reliability.py backend/tests/test_chunks_security.py backend/tests/test_demo.py backend/tests/test_verification.py -v`: **`22 passed`** (`15.90s`).
  - `.venv/bin/pytest backend/tests/ -v`: **`113 passed, 1 warning`** (`36.25s`, PostgreSQL 16 `urbansense_test`).
  - `.venv/bin/pytest edge/tests/test_events.py edge/tests/test_edge_hardening.py edge/tests/test_temporal_tracking_p0_05.py -v`: **`35 passed`** (`0.49s`).
  - Repo-wide AST check (`200` `.py` files): **`200 passed, 0 failed`**.
  - `.venv/bin/ruff check scripts/seed_demo.py backend/tests/test_p0_06_reliability.py`: **`All checks passed!`**.
- **Remaining Limitations:** `docker` is not installed locally (actual `docker build -f Dockerfile.edge` is `BLOCKED`); `.pt` weights are still missing (`TASK-P1-01`); `issues.py:103-105` `chunk_id` SQL pagination (`BUG-013`) remains for `TASK-P1-04`.

---

## [CHG-2026-12-21-01] — P0 TASK 5 (`TASK-P0-05`): Fix Edge `TemporalValidator -> EventEngine` Double-Gating (`BUG-002`) & `ByteTrackEngine` Identity Persistence (`BUG-010`)

- **Date & Time:** `2026-12-21 19:58 IST`
- **Commit Hash:** Uncommitted working tree on `main` (base `8ed7324`)
- **Type:** Edge AI Reliability / Bug Fix (`BUG-002` & `BUG-010` Fixed & Unit-Verified; Live Camera / YOLO Weights Blocked on `BUG-001`)
- **Description:**
  - **Fixed `BUG-002` (`TemporalValidator -> EventEngine` double-gating & cross-track suppression):**
    - Updated `EventEngine.process_detection()` in `edge/events/engine.py` with explicit keyword-only `temporally_confirmed: bool = False`, `observation_count: int | None = None`, `confirmed_confidence: float | None = None`, and `timestamp: float | None = None` parameters so already-confirmed `TemporalValidator` detections emit immediately without waiting for a redundant second confirmation pass, while preserving original `min_observations` gating for direct unconfirmed callers (`temporally_confirmed=False`).
    - Changed `EventEngine._pending` and `self._last_emit` keys from `class_name` to `(class_name, track_id)` and fixed `self._last_emit.get(key, 0.0)` timestamp comparison (`last_emit is not None`), enabling independent confirmed tracks of the same class (e.g., two simultaneous potholes) to emit separately while preserving per-track duplicate cooldown and original class-level behavior when `track_id is None`.
    - Updated `EdgePipeline._process_frame()` in `edge/main.py` to match both `track_id` and `class_name` and forward `temporally_confirmed=True`, `observation_count=cand.frame_count`, `confirmed_confidence=cand.average_confidence`, and `timestamp=now`.
  - **Fixed `BUG-010` (`ByteTrackEngine` persistence, class compatibility, expiry & reset):**
    - Persisted `self._bt_id_map: dict[tuple[int, str], int]` on `ByteTrackEngine` in `edge/tracking/bytetrack_engine.py`, replacing the per-frame local `bt_map = {}` in `_absorb_bytetrack()` and removing a stale unused `import time`.
    - Enforced `det.class_name != track.class_name` in `_match_to_existing()` and keyed `_bt_id_map` by `(bt_id, det.class_name)` so overlapping bounding boxes of different classes never inherit each other's internal `track_id` in either IoU fallback or ByteTrack mode.
    - Updated `_prune_lost()` to purge `_bt_id_map` entries associated with expired tracks (`lost >= _max_lost`) without removing active tracks prematurely.
    - Added `ByteTrackEngine.reset()` clearing `_tracks`, `_bt_id_map`, `_cumulative`, `_next_id`, `_bytetrack_failed`, and invoking/clearing `_bytetrack`.
  - **Added 12-test regression suite:** `edge/tests/test_temporal_tracking_p0_05.py` covering Tests 1–11 plus full `EdgePipeline._process_frame()` mock integration (`test_12`), alongside execution report `project-tracker/reports/TASK_P0_05_EXECUTION_REPORT.md`.
- **Files Created / Modified:**
  - `edge/events/engine.py`, `edge/tracking/bytetrack_engine.py`, `edge/main.py`, `edge/tests/test_temporal_tracking_p0_05.py` *(new)*
  - `project-tracker/{PROJECT_MASTER_TRACKER,FEATURE_IMPLEMENTATION_TRACKER,BUG_AND_ISSUE_TRACKER,TESTING_AND_QA_TRACKER,IMPLEMENTATION_ROADMAP,RELEASE_READINESS,CHANGELOG}.md`, `project-tracker/reports/TASK_P0_05_EXECUTION_REPORT.md` *(new)*
- **Features & Bugs Affected:** `FE-EDGE-010` (`FAILED` `20%` -> `DONE — TESTED` `90%`), `FE-EDGE-011` (`PARTIAL` `40%` -> `DONE — TESTED` `90%`), `FE-EDGE-012` (`PARTIAL` `40%` -> `DONE — TESTED` `90%`), `BUG-002` (`FIXED & VERIFIED (UNIT / PIPELINE MOCK)`), `BUG-010` (`FIXED & VERIFIED (UNIT / MOCK-BT & IOU)`).
- **Tests Executed:**
  - `.venv/bin/pytest edge/tests/test_temporal_tracking_p0_05.py -v`: **`12 passed`** (`0.25s`).
  - `.venv/bin/pytest edge/tests/test_events.py edge/tests/test_edge_hardening.py edge/tests/test_temporal_tracking_p0_05.py -v`: **`35 passed`** (`0.26s`).
  - `.venv/bin/pytest edge/tests/ -v`: **`35 collected non-ML`** blocked at collection (`exit 2`, 3 collection errors on `test_classification_v2/3/4.py` due to missing `torch`).
  - `.venv/bin/python -m py_compile` on all 4 `.py` files: **`PASSED` (`exit 0`)**.
  - `.venv/bin/ruff check edge/tests/test_temporal_tracking_p0_05.py`: **`PASSED` (`0` errors)**; `ruff check` on `engine.py`/`bytetrack_engine.py`/`main.py`: **`19` pre-existing errors (`exit 1`), `0` new lint errors in edited hunks**.
- **Remaining Limitations:** Real `byte_tracker` package is not installed in `.venv`; `torch`/`.pt` weights (`yolov8n.pt`, `road_damage.pt`) are absent on disk (`BUG-001`); live camera / hardware inference not performed.

---

## [CHG-2026-12-18-06] — P0 TASK 4 (`TASK-P0-04`): Remove `/live` Synthetic Event Loop & Fix Leaflet Stored XSS

- **Date & Time:** `2026-12-18 21:20 IST`
- **Commit Hash:** Uncommitted working tree on `main` (base `8ed7324`)
- **Type:** Frontend Security / Bug Fix (`BUG-006` Fixed & Verified; `BUG-008` Leaflet XSS Fixed & Verified, JWT `localStorage` Migration Deferred)
- **Description:**
  - **Removed `/live` synthetic DB mutation loop (`BUG-006`):** Deleted `CONTINUOUS_SENSING_SEQUENCE`, `autoSensing` timer loop (`useEffect` resetting on `[sequenceIndex]`), fake `EDGE_AI` `api.createEvent` calls, static CSS bounding-box/FPS hallucination, hardcoded fallback IDs (`RS-2026-000096`), and error-swallowing `workOrderStep` advancement from `frontend/app/live/page.tsx`.
  - **Extracted testable backend live feed controller (`frontend/lib/liveFeedController.ts`):** Consumes strictly real backend `/api/events`, `/api/issues`, `/api/stream/status`, and WebSocket `"events"` messages with explicit loading, empty, error, and WS disconnected states, clean unmount timer/async disposal, and an optional opt-in client-only simulation preview banner that never writes to the backend.
  - **Eliminated Leaflet Stored XSS (`BUG-008`):** Added `frontend/lib/sanitize.ts` (`escapeHtml`, `safeText`, `sanitizeColor`, `safeHref` blocking `javascript:`/`data:`/`vbscript:`/control-char obfuscation/`//` redirects) and `frontend/lib/mapPopups.ts` building DOM elements via `document.createElement`, `.textContent`, `safeHref`, and `addEventListener`. Refactored `frontend/app/map/page.tsx` to eliminate HTML template interpolation and global `window.__dispatchChunk`/`window.__viewChunkManifest`/`onclick=` strings across route tooltips, stop popups, events, issues, buses, road chunks, and manifest modal links.
  - **JWT `localStorage` storage review:** Audited `frontend/lib/api.ts`, `backend/app/api/auth.py`, `backend/app/api/deps.py`, and `backend/app/__init__.py` (`allow_credentials=False`, `HTTPBearer`, separate Render origins). Deferred migration to `HttpOnly; Secure; SameSite` cookies to a dedicated architectural task (`TASK-P1-05`) so CSRF protection, `allow_credentials=True`, refresh/logout endpoints, and WebSocket auth are designed coherently without breaking Bearer auth.
  - **Added frontend regression suites:** Created `frontend/tests/liveFeed.test.ts` (5 tests) and `frontend/tests/mapSecurity.test.ts` (4 tests).
- **Files Created / Modified:**
  - `frontend/lib/sanitize.ts` *(new)*, `frontend/lib/mapPopups.ts` *(new)*, `frontend/lib/liveFeedController.ts` *(new)*
  - `frontend/app/live/page.tsx`, `frontend/app/map/page.tsx`
  - `frontend/tests/liveFeed.test.ts` *(new)*, `frontend/tests/mapSecurity.test.ts` *(new)*
  - `project-tracker/{PROJECT_MASTER_TRACKER,FEATURE_IMPLEMENTATION_TRACKER,BUG_AND_ISSUE_TRACKER,TESTING_AND_QA_TRACKER,API_AND_DATABASE_TRACKER,IMPLEMENTATION_ROADMAP,RELEASE_READINESS,CHANGELOG}.md`
- **Features & Bugs Affected:** `FE-FRONT-004` (`40%`, `PARTIALLY PASSED`), `FE-FRONT-009` (`MOCKED` -> `PARTIALLY IMPLEMENTED` `40%`), `FE-SEC-003` (`FAILED` -> `DONE — TESTED` `90%`), `BUG-006` (`FIXED & VERIFIED`), `BUG-008` (`PARTIALLY FIXED` — Leaflet XSS verified, JWT cookie migration deferred).
- **Tests Executed:**
  - Frontend regression suite (`tsc` compile + `node --test`): **`9 passed, 0 failed`** (`liveFeed.test.ts` 5/5, `mapSecurity.test.ts` 4/4).
  - `cd frontend && npx tsc --noEmit`: **`PASSED`** (`0` errors).
  - `cd frontend && npm run build`: **`PASSED`** (`22/22` routes).
  - `cd frontend && npm run lint`: **`FAILED`** (`31` pre-existing problems: `17` errors, `14` warnings across untouched pages; `0` errors in all TASK 4 modified/created files).
  - Backend `pytest` security/ingestion subset (`test_auth_security.py`, `test_production_auth_config.py`, `test_event_ingestion.py`, `test_chunks_security.py`, `test_notifications_idor.py`, `test_issue_lifecycle.py`, `test_demo.py`): **`58 passed, 1 warning`** in `26.76s`.
- **Remaining Limitations:** Playwright browser E2E (`QA-FE-05`) not run; `/command-center` remains mocked; `localStorage` JWT migration deferred until CSRF + cookie endpoints are implemented; pre-existing ESLint issues across unrelated pages preserved untouched per TASK 4 scope.

---

## [CHG-2026-12-18-05] — TASK 3 Concurrency/Env Hardening, Local Env Setup, Migrations & Full Live/Automated Test Verification

- **Date & Time:** `2026-12-18 20:10 IST`
- **Commit Hash:** Uncommitted working tree on `main` (base `8ed7324`)
- **Type:** Security Verification / Environment Provisioning / Bug Fix / Full Test Execution
- **Description:**
  - Hardened `Settings.model_post_init()` & `validate_config(cfg)` in `backend/app/core/config.py` using `model_fields_set` to reject explicit contradictory `ENVIRONMENT` + `PRODUCTION` combinations (`development+true`, `testing+true`, `production+false`), and fixed SQLAlchemy `2.1.10` sync driver binding by normalizing `database_url_sync` to `postgresql+psycopg2://` (unblocking `alembic` and `conftest.py`).
  - Added PostgreSQL transaction-level advisory lock (`pg_advisory_xact_lock(72612401)`) + `IntegrityError` recovery in `backend/app/seed/admin_bootstrap.py` for concurrent multi-instance startups.
  - Updated `.github/workflows/ci.yml` (`ENVIRONMENT: testing`, `PRODUCTION: "false"`, `DEMO_MODE: "false"`, `SECRET_KEY`, `EDGE_API_KEY`, `PYTHONPATH: ..`) replacing stale `JWT_SECRET_KEY` and `DEMO_MODE: "true"`.
  - Fixed `backend/app/api/chunks.py` `MissingGreenlet` bug caught by `pytest` (cached `user_role`, `user_dept`, `user_id` prior to `await db.rollback()`).
  - Provisioned local environment: `.venv` (Python `3.12.16` with `backend/requirements.txt`, `edge/requirements.txt`, `pytest`, `pytest-asyncio`, `httpx`, `ruff`), Homebrew PostgreSQL `16.16` (`urbansense` + `urbansense_test`), local `.env` with generated random dev secrets, and `frontend/node_modules` (`npm ci`, 402 packages).
  - Executed `alembic upgrade head` (`191f9df4f7fe -> 9b0c1d2e3f4a`, 19 tables), full backend suite (`105/105 PASSED`), non-ML Edge suite (`23/23 PASSED`), `npx tsc --noEmit` (`PASSED`), `npm run build` (`22/22` routes `PASSED`), started local services (`:5432`, `:8000`, standalone `:3000`), and verified full live E2E workflow (`admin_bootstrap`, `/auth/login`, `/auth/register`, `GET /api/chunks`, `Origin`+`X-API-Key` `403`, `POST /api/events` -> PostgreSQL + WebSocket push, RBAC, assignment, lifecycle transitions, notification IDOR `404`, audit logs).
- **Files Modified:**
  - `backend/app/core/config.py`, `backend/app/seed/admin_bootstrap.py`, `backend/app/api/chunks.py`, `.github/workflows/ci.yml`, `backend/tests/test_production_auth_config.py`
  - `project-tracker/{PROJECT_MASTER_TRACKER,FEATURE_IMPLEMENTATION_TRACKER,TECHNOLOGY_STACK_INVENTORY,TESTING_AND_QA_TRACKER,API_AND_DATABASE_TRACKER,BUG_AND_ISSUE_TRACKER,IMPLEMENTATION_ROADMAP,RELEASE_READINESS,CHANGELOG}.md`
  - Local untracked/ignored runtime env created: `.venv/`, `.env`, `frontend/node_modules/`
- **Tests Executed:**
  - `pytest` (full backend `backend/tests/`): **`105 passed, 1 warning`** in `30.77s` (`test_auth_security` 17, `test_chunks_security` 3, `test_notifications_idor` 3, `test_issue_lifecycle` 10, `test_demo` 6, `test_production_auth_config` 12, etc.).
  - `pytest edge/tests/test_events.py edge/tests/test_edge_hardening.py`: **`23 passed`** in `10.68s`.
  - `cd frontend && npx tsc --noEmit`: **`PASSED`** (`0` errors).
  - `cd frontend && npm run build`: **`PASSED`** (`22/22` routes).
  - `cd frontend && npm run lint`: **`FAILED`** (`44` problems: `24` errors, `20` warnings across pre-existing FE files).
  - `cd backend && ../.venv/bin/ruff check app tests`: **`FAILED`** (`536` errors across existing files; `BUG-019`).
  - `edge/tests/test_classification_v2/3/4.py`: **`BLOCKED`** (`No module named 'torch'`, 0 `.pt` weights).
  - `brew install postgis` & Docker builds: **`BLOCKED`** (slow bottle/lock failure on `postgis`; `docker` not installed).
- **Remaining Limitations:** Local Postgres lacks PostGIS extension; `.venv` lacks `torch`/`torchvision`/`ultralytics`; `models/` has 0 `.pt` weights; `data/videos/rad_front.mp4` missing; `TASK-P0-04` (`BUG-006` `/live` loop & `BUG-008` Leaflet XSS) awaits approval.

---

## [CHG-2026-12-18-04] — P0 TASK 3: Harden Production Auth Configuration, Remove Demo Bypass & Secure Admin Provisioning

- **Date & Time:** `2026-12-18 17:58 IST`
- **Commit Hash:** Uncommitted working tree on `main` (base `8ed7324`)
- **Type:** Security / Production Configuration & Provisioning Fix (Code applied; runtime `pytest`/Docker blocked locally)
- **Description:**
  - Removed all `DEMO_MODE` JWT bypasses from `get_current_user()` (`backend/app/api/deps.py`) and added UUID validation on JWT `sub` claims so missing, expired, malformed, or forged tokens return `401` across all environments.
  - Added `ENVIRONMENT` (`development | testing | production`), `BOOTSTRAP_ADMIN_USERNAME`/`BOOTSTRAP_ADMIN_PASSWORD`, and `is_demo_allowed` (`demo_mode and not production`) to `backend/app/core/config.py`; hardened `validate_config()` in production to reject `DEMO_MODE=true`, `ENVIRONMENT=testing`, <32-char or placeholder `SECRET_KEY`/`EDGE_API_KEY`, default `:urbansense@` DB credentials, wildcard/empty `CORS_ORIGINS`, and weak bootstrap credentials without logging secret values.
  - Applied `settings.is_demo_allowed` in `api/demo.py`, `api/events.py`, `api/health.py`, and `app/__init__.py` so `PRODUCTION=true` forbids demo routes, simulated events, and continuous demo sensing.
  - Enforced `min_length=8` password and `min_length=3` username via `RegisterRequest` on `POST /api/auth/register` (`api/auth.py`).
  - Added `backend/app/seed/admin_bootstrap.py` (`ensure_production_admin` + manual CLI), blocked `seed_demo_data()` in production (`demo_data.py`), skipped `create_all` & `seed_demo_data()` in production lifespan (`app/__init__.py`), and made `alembic upgrade head` synchronous in `backend/docker-entrypoint.sh`.
  - Hardened `render.yaml` (`ENVIRONMENT="production"`, `PRODUCTION="true"`, `DEMO_MODE="false"`, explicit `CORS_ORIGINS`, `sync: false` for `EDGE_API_KEY`/`BOOTSTRAP_ADMIN_*`, frontend `NEXT_PUBLIC_DEMO_MODE="false"`), updated `Dockerfile.frontend` and `.env.example`, and gated frontend demo persona quick-login cards behind `NEXT_PUBLIC_DEMO_MODE === "true"`.
  - Added automated test coverage in `backend/tests/test_production_auth_config.py`, `test_auth_security.py`, `test_demo.py`, and isolated `ENVIRONMENT=testing` in `conftest.py`.
- **Files Modified / Added:**
  - `backend/app/core/config.py`, `backend/app/api/deps.py`, `backend/app/api/auth.py`, `backend/app/api/demo.py`, `backend/app/api/events.py`, `backend/app/api/health.py`, `backend/app/seed/admin_bootstrap.py` *(new)*, `backend/app/seed/demo_data.py`, `backend/app/__init__.py`, `backend/docker-entrypoint.sh`
  - `render.yaml`, `Dockerfile.frontend`, `.env.example`, `frontend/app/login/page.tsx`, `frontend/components/layout/UserProfileChip.tsx`
  - `backend/tests/conftest.py`, `backend/tests/test_auth_security.py`, `backend/tests/test_demo.py`, `backend/tests/test_production_auth_config.py` *(new)*
  - `project-tracker/{PROJECT_MASTER_TRACKER,FEATURE_IMPLEMENTATION_TRACKER,BUG_AND_ISSUE_TRACKER,TESTING_AND_QA_TRACKER,API_AND_DATABASE_TRACKER,IMPLEMENTATION_ROADMAP,RELEASE_READINESS,ARCHITECTURE_DECISIONS,CHANGELOG}.md`
- **Features Affected:** `FE-BACK-001`, `FE-BACK-003`, `FE-SEC-001` (`PARTIALLY IMPLEMENTED` -> `DONE — NOT TESTED`), `FE-DEP-001` (`docker-entrypoint.sh` note), `BUG-005`, `BUG-018` (`CODE APPLIED — PENDING RUNTIME TEST`).
- **Dependencies Changed:** None.
- **Tests Executed:**
  - `/usr/bin/python3` AST parse across all 13 TASK 3 Python files (`PASSED`, `13/13` OK), `sh -n backend/docker-entrypoint.sh` (`PASSED`), and secret-placeholder scan in `render.yaml`/`frontend/` (`PASSED`, 0 matches).
  - `pytest` (`test_production_auth_config.py`, `test_auth_security.py`, `test_demo.py`): **NOT RUN / BLOCKED** (no project Python virtualenv/`pytest`, no PostgreSQL, no Docker, no `frontend/node_modules` installed on host).
- **Remaining Limitations:** Runtime `pytest` & Docker startup verification pending local/CI Postgres + Python env; initial production deploy requires setting `EDGE_API_KEY`, `BOOTSTRAP_ADMIN_USERNAME`, and `BOOTSTRAP_ADMIN_PASSWORD` (or running `python -m backend.app.seed.admin_bootstrap`) in Render Dashboard.

---

## [CHG-2026-12-18-03] — P0 TASK 2: Secure Sensitive Endpoints, Enforce RBAC, Department Scope & Notification IDOR Protection

- **Date & Time:** `2026-12-18 17:38 IST`
- **Commit Hash:** Uncommitted working tree on `main` (base `8ed7324`)
- **Type:** Security / Authorization Fix (Code applied; runtime `pytest` blocked on missing local Postgres/venv)
- **Description:**
  - Secured `POST /api/chunks/{chunk_id}/dispatch` (`backend/app/api/chunks.py`) with `require_authority`, regex `chunk_id` validation, `AUTHORITY` department scoping, unified `DEPARTMENT_ROUTING`, JSONB reassignment (`metadata_json`), actual `old_status`, `user_id` audit attribution, and `IssueResolution` logging.
  - Secured `POST /api/demo/continuous/start` (with `interval` `[1.0, 300.0]` validation), `POST /api/demo/continuous/stop`, `POST /api/demo/step`, and `POST /api/demo/run` (`backend/app/api/demo.py`) with `require_admin` + `demo_guard`.
  - Secured `PATCH /api/issues/{issue_id}`, `POST /api/issues/{issue_id}/assign`, and `POST /api/issues/{issue_id}/classification-review` (`backend/app/api/issues.py`, `schemas/issue.py`) with `require_authority`, `_assert_issue_department_scope()`, assignee user/role/department verification, `IssueUpdate` status/severity literals, and single-transaction commits.
  - Blocked `VIEWER` role from mutating dual `edge_or_user` endpoints (`POST /api/events`, `/incidents`, `/buses/{id}/telemetry`, `/verification`) in `backend/app/api/deps.py`.
  - Fixed notification IDOR in `PATCH /api/notifications/{notification_id}/read` (`backend/app/api/notifications.py`) by filtering `Notification.user_id == user.id`.
  - Added negative auth, RBAC, department scope, IDOR, and regression tests in `test_chunks_security.py`, `test_notifications_idor.py`, `test_issue_lifecycle.py`, `test_demo.py`, and `test_auth_security.py`.
- **Files Modified / Added:**
  - `backend/app/api/chunks.py`
  - `backend/app/api/demo.py`
  - `backend/app/api/issues.py`
  - `backend/app/api/notifications.py`
  - `backend/app/api/deps.py`
  - `backend/app/schemas/issue.py`
  - `backend/tests/test_chunks_security.py` (new)
  - `backend/tests/test_notifications_idor.py` (new)
  - `backend/tests/test_issue_lifecycle.py`
  - `backend/tests/test_demo.py`
  - `backend/tests/test_auth_security.py`
  - `project-tracker/{PROJECT_MASTER_TRACKER,FEATURE_IMPLEMENTATION_TRACKER,BUG_AND_ISSUE_TRACKER,TESTING_AND_QA_TRACKER,API_AND_DATABASE_TRACKER,IMPLEMENTATION_ROADMAP,RELEASE_READINESS,CHANGELOG}.md`
- **Features Affected:** `FE-BACK-005` (`FAILED` -> `DONE — NOT TESTED`), `FE-BACK-014` (`PARTIALLY IMPLEMENTED` -> `DONE — NOT TESTED`), `FE-AUTH-004` (`PARTIALLY IMPLEMENTED` -> `DONE — NOT TESTED`), `FE-BACK-015`, `FE-BACK-018`, `BUG-004` & `BUG-012` (`CODE APPLIED — PENDING RUNTIME TEST`), `BUG-013` (partial).
- **Dependencies Changed:** None.
- **Tests Executed:**
  - `/usr/bin/python3` AST parse & unused-import scan on all 11 TASK 2 Python files: **PASSED** (`11/11` AST OK, `0` unused imports).
  - Static AST audit of all mutating decorators in `backend/app/api/*.py`: **PASSED** (`24/24` non-auth mutating routes enforce auth dependencies).
  - `pytest` (`test_chunks_security.py`, `test_notifications_idor.py`, `test_issue_lifecycle.py`, `test_demo.py`, `test_auth_security.py`): **NOT RUN / BLOCKED** (project Python venv and PostgreSQL `urbansense_test` not installed on audit host).
- **Remaining Limitations:** Runtime DB verification of `pytest` assertions awaits a Python virtualenv + PostgreSQL instance; `DEMO_MODE=true` auth bypass (`BUG-005`) and `render.yaml` production defaults remain for `TASK 3`; read-only `GET` endpoints, `/api/ws/*`, and `GET /api/issues?chunk_id=` pagination remain open (`BUG-013`, `BUG-016`).

---

## [CHG-2026-12-18-02] — P0 TASK 1: Remove Exposed Edge Credentials & Enforce Browser/Edge Auth Separation

- **Date & Time:** `2026-12-18 17:25 IST`
- **Commit Hash:** Uncommitted working tree on `main` (base `8ed7324`)
- **Type:** Security Fix (Code applied; runtime `pytest`/`tsc` pending environment dependencies)
- **Description:**
  - Removed `NEXT_PUBLIC_EDGE_API_KEY` / `X-API-Key` injection from browser `fetchAPI` in `frontend/lib/api.ts:46-52` and dispatched `"auth-changed"` on `401` token clear (`:81-85`).
  - Hardened `backend/app/api/deps.py`: added constant-time `hmac.compare_digest` validation (`_verify_edge_api_key`), blocked `X-API-Key` requests carrying browser `Origin`/`Sec-Fetch-Site`/`Sec-Fetch-Mode` headers (`403`), rejected mixed `Authorization` + `X-API-Key` headers (`401`), and introduced `require_edge_device` for device-only endpoints.
  - Switched `backend/app/api/sensing.py` (`/api/sensing/sessions/{start,update,close}`) from `edge_or_user` to `require_edge_device`.
  - Removed `"X-API-Key"` from `CORSMiddleware` `allow_headers` in `backend/app/__init__.py:125`.
  - Documented `EDGE_API_KEY`, `BACKEND_API_KEY`, `PRODUCTION`, and the `NEXT_PUBLIC_*` prohibition in `.env.example` and `doc/ARCHITECTURE.md`.
  - Removed hardcoded default edge key in `backend/tests/test_real_inference.py:22` and added 4 security tests in `backend/tests/test_auth_security.py`.
- **Files Modified:**
  - `frontend/lib/api.ts`
  - `backend/app/api/deps.py`
  - `backend/app/api/sensing.py`
  - `backend/app/__init__.py`
  - `backend/tests/test_real_inference.py`
  - `backend/tests/test_auth_security.py`
  - `.env.example`
  - `doc/ARCHITECTURE.md`
  - `project-tracker/{PROJECT_MASTER_TRACKER,FEATURE_IMPLEMENTATION_TRACKER,BUG_AND_ISSUE_TRACKER,TESTING_AND_QA_TRACKER,API_AND_DATABASE_TRACKER,IMPLEMENTATION_ROADMAP,RELEASE_READINESS,CHANGELOG}.md`
- **Features Affected:** `FE-SEC-002` (`FAILED` -> `DONE — NOT TESTED`), `FE-BACK-004` (`FAILED` -> `DONE — NOT TESTED`), `API-SEN-01..03`, `BUG-003` (`CODE APPLIED — PENDING RUNTIME TEST`).
- **Dependencies Changed:** None.
- **Tests Executed:**
  - `grep` repo scan across `frontend/`, `backend/`, `edge/`, `.env.example`, `docker-compose.yml`, `render.yaml`: **PASSED** (`0` `NEXT_PUBLIC_EDGE_API_KEY` or `X-API-Key` references remain in `frontend/`).
  - `/usr/bin/python3` `ast.parse()` on all 5 modified `.py` files: **PASSED** (`5/5` valid syntax).
  - `pytest tests/test_auth_security.py`: **NOT RUN / BLOCKED** (`/Library/Developer/CommandLineTools/usr/bin/python3: No module named pytest`; project Python venv & Postgres not installed).
  - `tsc` / `eslint` / `next build`: **NOT RUN / BLOCKED** (`frontend/node_modules` not installed).
- **Remaining Limitations:** `render.yaml:22` still contains placeholder `EDGE_API_KEY` alongside `DEMO_MODE=true` (addressed in `TASK 3`); `edge/config/settings.py:147` and `backend/app/core/config.py:41` keep dev defaults guarded by `validate_config()` when `PRODUCTION=true`; `POST /api/events` and `POST /api/verification` dual-consumer role restrictions remain for `TASK 2`; runtime verification awaits Python venv + PostgreSQL + `node_modules`.

---

## [CHG-2026-12-18-01] — Baseline Discovery, Gap Audit & Permanent Project Tracking System Initialization

- **Date & Time:** `2026-12-18 17:15 IST`
- **Commit Hash:** `8ed7324` (`main`)
- **Type:** Documentation / Baseline Audit & Tracking System Setup (Zero application source files modified)
- **Description:**
  - Completed full repository discovery across `backend/`, `frontend/`, `edge/`, `models/`, `benchmarks/`, `scripts/`, `.github/`, Docker/Render configs, and `doc/` (`Problem-Statement-...txt`, `SIHPresentation_SINGULARITY.pptx (1).pdf`, `SINGULARITY-–-MASTER-PROJECT-CONTEXT.txt`, `ARCHITECTURE.md`, `CURRENT_STATE.md`, `FINAL_IMPLEMENTATION_PLAN.md`, `API_FRONTEND_CONTRACT_AUDIT.md`).
  - Established verified baseline metrics (`0/22` official SIH26124 requirements verified end-to-end = `0.0%`; `113` tracked features: `15` `DONE — NOT TESTED`, `68` `PARTIALLY IMPLEMENTED`, `11` `FAILED`, `9` `PLANNED / NOT STARTED`, `7` `BLOCKED`, `3` `MOCKED / SIMULATED`; `25` tracked open bugs).
  - Created `project-tracker/` with 11 synchronized single-source-of-truth documents.
- **Files Created:**
  - `project-tracker/PROJECT_MASTER_TRACKER.md`
  - `project-tracker/FEATURE_IMPLEMENTATION_TRACKER.md`
  - `project-tracker/TECHNOLOGY_STACK_INVENTORY.md`
  - `project-tracker/AI_MODEL_INVENTORY.md`
  - `project-tracker/API_AND_DATABASE_TRACKER.md`
  - `project-tracker/TESTING_AND_QA_TRACKER.md`
  - `project-tracker/BUG_AND_ISSUE_TRACKER.md`
  - `project-tracker/CHANGELOG.md`
  - `project-tracker/ARCHITECTURE_DECISIONS.md`
  - `project-tracker/IMPLEMENTATION_ROADMAP.md`
  - `project-tracker/RELEASE_READINESS.md`
  - *(Prior audit deliverables from earlier phases: `SIH_COMPLETE_TECHNICAL_AUDIT_REPORT.md`, `doc/SINGULARITY_SIH_COMPLETE_GAP_ANALYSIS.md`)*
- **Features Affected:** All `FE-*` domains (baseline status populated; zero code modified).
- **Dependencies Changed:** None.
- **Tests Executed:**
  - Python AST parse over 194 `.py` files -> `193 PASS / 1 FAIL` (`scripts/seed_demo.py:4` bash `SyntaxError`).
  - AST import cycle DFS over `backend.app` & `edge` -> `PASS (0 cycles)`.
  - AST unused import / bare-except / sink scan -> `37` files with unused imports (`30` backend, `7` edge), `0` bare `except:`, `0` unsafe `eval`/`exec`/`shell=True`.
  - Model weight file scan -> `0` `.pt`/`.onnx`/`.weights` files on disk.
  - `lsof` port check -> `0` local servers listening (`3000`/`8000`/`8001`).
  - `pytest`, `alembic`, `ruff`, `eslint`, `tsc`, `next build`, and `docker compose` -> **`NOT RUN` / `BLOCKED`** (project venv, `frontend/node_modules`, PostgreSQL, and Docker not installed in environment).
- **Remaining Limitations:** Application source code has not yet been modified; all P0 security, Edge pipeline, PostGIS, and Docker bugs (`BUG-001`–`BUG-025`) remain open.
