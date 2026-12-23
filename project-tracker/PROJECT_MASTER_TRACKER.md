# PROJECT MASTER TRACKER — SINGULARITY (SIH 2026)

> **Single Source of Truth:** Maintained per Master Instruction Parts 8, 9, 16, and 17. Every status reflects verified repository evidence only. Never mark unexecuted tests as `PASSED` or mocked/static UIs as `DONE`.

---

## 1. Project Information

| Field | Value |
|---|---|
| **Project Name** | UrbanSense AI — Mobile Urban Intelligence Platform |
| **Team Name** | SINGULARITY |
| **SIH Problem Statement ID** | SIH26124 (Bharat Electronics Limited — Software) |
| **Official Problem Statement Title** | AI-Powered Mobile Urban Intelligence Platform Using Public Transport Fleet |
| **Current Branch** | `main` |
| **Current Commit Hash** | `aa616d0` + uncommitted local Sprint 2 changes *(awaiting user commit/push authorization)* |
| **Last Updated** | `2026-12-23` |
| **Current Project Phase** | Phase 8 — Deep Master Execution Sprint Complete locally (held uncommitted for user review/approval) |
| **Overall Project Status** | **PROTOTYPE / PRE-ALPHA (SOFTWARE LAYERS + PLAYWRIGHT E2E VERIFIED: `150/58/23/5` PASS; ML WEIGHTS, POSTGIS BINARIES & DOCKER CLI REMAIN BLOCKED)** |
| **Current Development Focus** | Added unified severity-weighted `road_health`, `bus_number` lookup on `/api/buses/{id}` & `/api/verification`, bounded `SlidingWindowLimiter`, `X-Request-ID`, `metadata_json.classification` schema validation, `RoadChunk` historical/inspection/traffic-density metrics, congestion-weighted repair priority, `FrameStabilizer`, `InferenceMode` provenance, Edge auto-`CLEAR` reporter, `/map` Congestion Heatmap (`OR-18`) + `0`-error Map ESLint cleanup, and CI Edge/FE test steps |

---

## 2. Overall Project Status (113 Tracked Features Across All Modules)

| Metric | Count | % of 113 |
|---|---:|---:|
| **Total tracked requirements/features** | **113** | 100.0% |
| `DONE — TESTED` | **58** | 51.3% |
| `DONE — TESTED 100%` | **6** | 5.3% |
| `DONE — NOT TESTED` | **3** | 2.7% |
| `PARTIALLY IMPLEMENTED` | **32** | 28.3% |
| `MOCKED / SIMULATED` | **0** | 0.0% |
| `PLANNED / NOT STARTED` | **5** | 4.4% |
| `BLOCKED` | **9** | 8.0% |
| `FAILED` | **0** | 0.0% |
| `DEPRECATED` | **0** | 0.0% |
| `NOT APPLICABLE` | **0** | 0.0% |

> **Reconciliation Note — `MOCKED / SIMULATED = 0` vs Explicit Demo / Simulation / Synthetic Harnesses:**
> `MOCKED / SIMULATED = 0` means **zero silent, unlabeled, or deceptive production mocks** (incomplete features without real `.pt` weights, PostGIS binaries, or live cameras are classified honestly as `PARTIALLY IMPLEMENTED` or `BLOCKED`, never as `DONE`). Deliberately labeled, non-production simulation and synthetic test paths remain separated as follows:
> - **Gated Demo & Preview Paths:** `/demo` & `ContinuousSensingService` (`/api/demo/continuous/*`, gated by `ADMIN` + `DEMO_MODE=true` + non-production); `/api/stream/{status,fleet}` (`is_demo_allowed` gated); `/command-center` (`SAMPLE RECORDED PREVIEW` playing local MP4s with static overlays removed, awaiting live camera RTSP/MJPEG -> `FE-FRONT-009` / `FE-AUTH-001` stay `PARTIALLY IMPLEMENTED`).
> - **Explicit GPS Simulation / Fallback:** `SimulatedGPSProvider` (`edge/gps/simulated.py`) supplies development/degraded-fallback telemetry when physical NMEA/phone GPS is unavailable (marked `DEGRADED -> SIMULATED fallback` in `edge_state`, never claiming hardware GPS precision).
> - **Synthetic Test Harnesses (Not Real AI):** `test_sprint_f01_camera_to_dashboard.py` (`InferenceMode.SYNTHETIC_TEST_DETECTION` over real MP4 frames), `test_real_inference.py` / `test_classification_v2/v4.py`, and mocked `cv2.VideoCapture` unit tests (`edge/tests/test_sprint_edge_phase_cd_reliability.py`). None of these count toward the strict `0/22` ML+HW official SIH completion score.

*Additional Baseline Risk Counters (from `BUG_AND_ISSUE_TRACKER.md`):*
- **Open Critical Bugs:** `1` fully open (`BUG-001`: missing `.pt` weights & `torch`/`ultralytics`) + `2` partially open/blocked (`BUG-007` static fixed / `docker build` blocked; `BUG-008` Leaflet XSS fixed / `HttpOnly` JWT deferred)
- **Test Execution in Current Environment (`2026-12-23`):** `backend` `pytest` **`150 passed, 1 skipped`** (`test_live_postgis_columns_srid_gist_proximity_and_distance` skipped/`BLOCKED`), non-ML `edge/tests` **`58 passed`**, frontend `node --test` **`23 passed`**, Playwright Chromium E2E **`5 passed` (`22.4s` on `urbansense_test`)**, repo AST **`217/217`**, `ruff check --select F401,F821,F841,E712,I001,W291,W293,F541 backend/app backend/tests edge/ frontend/e2e/` **`All checks passed!`**, `npx tsc --noEmit` **`0` errors**, `next build` **`22/22` routes**, `alembic heads` **`a1b2c3d4e5f6`**; repo-wide `npm run lint` drops from `40` to **`16` pre-existing problems** (`10` err, `6` warn; `0` across all 10 edited/tested FE modules + `e2e/`), while `edge/tests/test_classification_v2/3/4` and `postgis`/`docker` remain **missing/blocked** locally.

---

## 3. Separate Progress Calculations (Part 17)

Per Master Instruction Part 17, official requirement completion and weighted engineering task completion are reported separately and never conflated.

### A. Official SIH26124 Requirement Completion (`22` Official Requirements in `doc/Problem-Statement-...txt`)
- **Fully verified end-to-end with live ML weights & field hardware:** `0 / 22` (**0.0%**)
- **Verified in software/test harness (`DONE — TESTED` across Backend + Edge + FE Unit):** `5 / 22` (**22.7%** — `OR-15`, `OR-16`, `OR-18` spatial congestion heatmap now implemented & tested in API + `/map`, `OR-19`, `OR-22`)
- **Partially implemented / blocked on ML weights or PostGIS:** `14 / 22` (**63.6%**)
- **Not started (`PLANNED / NOT STARTED`):** `3 / 22` (**13.6%** — `OR-05` missing road dividers, `OR-06` zebra crossings, `OR-13` hit-and-run detection)

$$\text{Strict Full-Stack Hardware+ML Official Requirement Completion} = \frac{0}{22} \times 100 = \mathbf{0.0\%}$$

### B. Engineering Task Completion (Weighted Estimate Across 113 Tracked Features)
**Weighting Formula (explicitly informational, NOT a verified pass metric):**
- `DONE — TESTED 100%` = `1.00`, `DONE — TESTED` = `0.90`, `DONE — NOT TESTED` = `0.70`, `PARTIALLY IMPLEMENTED` = `0.40`, `FAILED` = `0.20`, `BLOCKED` = `0.20`, `MOCKED / SIMULATED` = `0.10`, `PLANNED / NOT STARTED` = `0.00`.

$$\text{Weighted Engineering Score} = \frac{(6 \times 1.00) + (58 \times 0.90) + (3 \times 0.70) + (32 \times 0.40) + (0 \times 0.10) + (5 \times 0.00) + (9 \times 0.20) + (0 \times 0.20)}{113} = \frac{74.90}{113} = \mathbf{66.3\%}$$
*(Tested Feature Count Ratio: `(6 + 58) / 113 = 56.6%`)*

---

## 4. Overall Project Health by Domain

| Domain | Verified Status | Summary Basis |
|---|---|---|
| **Frontend** | `PARTIALLY IMPLEMENTED` | `npm ci`, `npx tsc --noEmit` (`0` errors), `npm run build` (`22/22` routes), and `node --test` (`12/12`: `/live`, `/map` XSS, `getEvidenceImageUrl`) verified; `eslint` has `31` pre-existing problems (`0` in P1-02/TASK 4 files); `/command-center` & `/` mocks remain. |
| **Backend** | `PARTIALLY IMPLEMENTED` | `138/139` `pytest` tests (`1` PostGIS `BLOCKED` skip) + live E2E REST/DB/WS workflow passed; authenticated `/api/ws/*` + `ConnectionManager` async lock/cleanup, `require_authority` on `/api/stream/camera`, idempotent `200` dup ingestion, single-tx atomic rollback, `POST /api/evidence`, `ContinuousSensingService`, & `chunks.py` nested JSONB verified; `/stream/status` `math.sin` & `/stream/fleet` remain (`FE-BACK-002`). |
| **Database** | `PARTIALLY IMPLEMENTED` | PostgreSQL `16.16` running on `:5432`; all 10 Alembic revisions applied & downgrade/upgrade verified (`a1b2c3d4e5f6`, 19 tables incl. `road_chunks` w/ 206 chunks); PostGIS binaries unavailable locally (`postgis 3.7.0_1` targets PG@18/@19). |
| **GIS** | `BLOCKED` | `GET /api/chunks` (`206` persisted 500m chunks + post-filter pagination), `GET /api/issues?chunk_id` SQL pre-pagination & `400`/`404` checks PASSED; `3a4b5c6d7e8f` & `spatial.py` `ST_DWithin`/`ST_Distance` fixed & SQL-tested, but live PostGIS runtime is **BLOCKED** (extension unavailable on PG@16). `/map` `zoom` dep remains for `TASK-P1-05`. |
| **Edge AI** | `BLOCKED` | Base `edge/requirements.txt` installed (`cv2 4.11.0`, `numpy 1.26.4`); `23/23` non-ML edge tests & `EdgePipeline` init verified, but `torch`/`ultralytics` missing in `.venv`, **0 `.pt` weights on disk**, and no camera/video MP4 (`rad_front.mp4` missing). |
| **Computer Vision** | `PARTIALLY IMPLEMENTED` | OpenCV preprocessing & heuristic trapezoid+HSV `RoadSegmenter` exist, but `enable_seg_model=False`, V4 failed `DAMAGED_ROAD` recall (`49.09% < 65%`), and `yolov8n` RAD `mAP_50` was `0.003`. |
| **Object Tracking** | `DONE — TESTED` | `ByteTrackEngine._bt_id_map`, class-safe matching, lost-track mapping purge, `reset()`, & IoU fallback fixed and verified (`test_temporal_tracking_p0_05.py` `test_06..test_11` + `test_events.py` + `test_edge_hardening.py` PASSED); `bytetrack` pkg remains uninstalled (`FE-EDGE-009` / `requirements-ml.txt`). |
| **GPS** | `DONE — TESTED` | `PhoneGPSProvider`, `NMEAGPSProvider`, `SimulatedGPSProvider`, & `RouteHistory` fixed & verified (`is_valid_coordinates()`, `fixed=True` only on valid active fixes, degraded/stale copies forced `fixed=False`, simulated precision unfabricated; `test_p1_03_gps_and_ids.py` `7/7` PASSED; live bus hardware field verification pending). |
| **OCR** | `PARTIALLY IMPLEMENTED` | `PaddleOCR`/`EasyOCR` wrappers exist (`edge/ocr/provider.py`), disabled by default (`ocr_enabled=False`), `easyocr` commented out, and no license-plate bbox detector precedes OCR. |
| **Real-Time Communication** | `DONE — TESTED` | All 4 `/api/ws/*` channels enforce header or first-frame JSON `{type:"auth",token}` without URL tokens, separate browser JWT vs non-browser `X-API-Key`, scope `/ws/notifications` per user & block `VIEWER` on `/ws/camera/{id}`, lock & prune `ConnectionManager`, remove dup `issue_updated`/dedup broadcasts, harden `:8001` MJPEG auth+CORS, & use honest per-channel fallback/`messageSeq` on FE (`test_p1_05_websocket_security.py` `7/7`, `test_websocket.py` `3/3`, `test_p1_05_mjpeg_security.py` `1/1`, `wsSync.test.ts` `5/5`); Playwright browser UI & live camera pending. |
| **Authentication** | `DONE — TESTED` | Browser `X-API-Key` leak removed, `DEMO_MODE` JWT bypass removed from `deps.py`, `validate_config()` & `render.yaml` hardened, `admin_bootstrap.py` advisory-locked, `DEMO_PERSONAS` gated behind `NEXT_PUBLIC_DEMO_MODE`; verified via `test_auth_security.py` (`17/17`), `test_production_auth_config.py` (`12/12`), and live E2E. |
| **Security** | `PARTIALLY IMPLEMENTED` | `BUG-003` (backend/build), `BUG-004`, `BUG-005` (local/test), `BUG-012`, & Leaflet XSS (`BUG-008` partial) fixed & verified; `localStorage` JWT migration (deferred w/ architectural justification), unauth WS/MJPEG (`BUG-016`), & unauth read GETs remain. |
| **Deployment** | `FAILED` | `render.yaml`, `ci.yml`, `.dockerignore` (`models/` unblocked & secrets excluded), and `scripts/seed_demo.py` fixed & verified (`200/200` AST); **Docker CLI not installed locally** (`docker build` blocked) & `ruff check` fails on untouched repo files. |
| **Testing** | `PARTIALLY IMPLEMENTED` | `.venv` + Postgres `urbansense_test` + `frontend/node_modules` active: Backend **`138/139` (1 PostGIS `BLOCKED` skip)**, non-ML Edge **`51/51`**, Frontend **`17/17`** unit/DOM (`tsc` & `next build` PASS, targeted `eslint` `0` errors); repo-wide `eslint` (`31`) & `ruff` fail on pre-existing/touched lint items; ML Edge (`torch`) blocked; Playwright pending. |
| **Documentation** | `PARTIALLY IMPLEMENTED` | Rich docs (`ARCHITECTURE.md`, `CURRENT_STATE.md`, `doc/SINGULARITY_SIH_COMPLETE_GAP_ANALYSIS.md`), but older docs claim `model_mode=mock` or completed fixes that regressed or remain unverified. |

---

## 5. Tracker Index

- [FEATURE_IMPLEMENTATION_TRACKER.md](./FEATURE_IMPLEMENTATION_TRACKER.md) — 113 granular feature entries (`FE-FRONT-*`, `FE-BACK-*`, `FE-EDGE-*`, `FE-GIS-*`, `FE-AI-*`, `FE-AUTH-*`, `FE-SEC-*`, `FE-DEP-*`)
- [TECHNOLOGY_STACK_INVENTORY.md](./TECHNOLOGY_STACK_INVENTORY.md) — Every library, exact version/specifier, module usage, and unused/missing audit
- [AI_MODEL_INVENTORY.md](./AI_MODEL_INVENTORY.md) — All detection, classification, segmentation, tracking, and OCR models & evaluation truth
- [API_AND_DATABASE_TRACKER.md](./API_AND_DATABASE_TRACKER.md) — All REST/WS endpoints, schemas, auth rules, and all 18 SQLAlchemy tables + 9 Alembic revisions
- [TESTING_AND_QA_TRACKER.md](./TESTING_AND_QA_TRACKER.md) — Frontend, backend, edge, database, and deployment test cases & execution status
- [BUG_AND_ISSUE_TRACKER.md](./BUG_AND_ISSUE_TRACKER.md) — All 25 discovered bugs (`BUG-001`–`BUG-025`) with file/line references and root causes
- [CHANGELOG.md](./CHANGELOG.md) — Mandatory audit & engineering change log
- [ARCHITECTURE_DECISIONS.md](./ARCHITECTURE_DECISIONS.md) — ADRs preserving the 5-layer stack, Road Chunking, Multi-Bus Verification, and security boundaries
- [IMPLEMENTATION_ROADMAP.md](./IMPLEMENTATION_ROADMAP.md) — Dependency-ordered P0 → P1 → P2 → P3 execution plan
- [RELEASE_READINESS.md](./RELEASE_READINESS.md) — Go/No-Go release gate checklist
