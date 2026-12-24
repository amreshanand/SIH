# AGENTS.md — AI Coding Agent Instructions for SINGULARITY (UrbanSense AI)

> **Purpose:** Authoritative operating guide for any AI coding agent working inside `/Users/arpit/Desktop/SIH/SIH`.  
> **Last Verified:** `2026-12-24` against branch `main` @ `986b053` (+ uncommitted working-tree changes).  
> **Frontend-specific note:** Always obey [`frontend/AGENTS.md`](./frontend/AGENTS.md) before editing Next.js 16 code (do **not** remove its `next dev`-managed block).

---

## 1. Project Identity & Purpose

- **Team:** SINGULARITY | **Platform:** UrbanSense AI | **SIH PS:** `SIH26124` (Bharat Electronics Limited, Software).
- **Mission:** Convert public transport buses into mobile urban sensing units using onboard Edge AI (camera + GPS), a centralized FastAPI + PostgreSQL/PostGIS backend, and a Next.js 16 GIS command center.
- **Core Honesty Rule:** Never claim mock, planned, unpromoted, or simulated functionality is production-verified. Always distinguish `models/yolov8n.pt` (active COCO pretrained) from `models/road_damage.pt` (intentionally **absent/unpromoted**).

---

## 2. Repository Map & Important Source Files

| Directory / File | Purpose | Key Entrypoints |
|---|---|---|
| `backend/` | FastAPI ASGI backend, SQLAlchemy async ORM, Alembic migrations, pytest | `backend/run.py`, `backend/app/__init__.py`, `backend/app/api/router.py`, `backend/app/core/config.py`, `backend/app/api/deps.py`, `backend/app/services/{spatial,road_chunking_service,issue_service,traffic_service,verification_service}.py`, `backend/app/websocket/handlers.py` |
| `frontend/` | Next.js `16.3.3` App Router dashboard (`20` `page.tsx`, `22` built routes) | `frontend/lib/api.ts`, `frontend/hooks/useWebSocket.ts`, `frontend/lib/mapPopups.ts`, `frontend/lib/sanitize.ts`, `frontend/app/map/page.tsx`, `frontend/e2e/app.spec.ts` |
| `edge/` | Onboard Edge AI pipeline (camera, GPS, YOLO, tracking, validation, upload queue) | `edge/main.py`, `edge/config/settings.py`, `edge/inference/yoloframe.py`, `edge/tracking/bytetrack_engine.py`, `edge/validation/{temporal_validator,confidence_fusion,containment_suppressor,area_validator}.py`, `edge/evidence/capture.py`, `edge/ocr/provider.py` |
| `models/` | Weights & training code | `models/yolov8n.pt` (COCO active), `models/training/{rad_train,rdd2022_train}.py`, `models/classification/` (offline V1–V4 MobileNetV3 research; **0 `.pt` weights on disk**) |
| `data/` | Local datasets, queue, GPS routes, evidence | `data/rdd2022_raw/` (13 GB), `data/rdd2022_processed/`, `data/rdd2022_exp_*_3cls/`, `data/rad_dataset/`, `data/events_queue.json`, `data/evidence/` |
| `scripts/` | Utility, seeding, RDD2022 prep & eval scripts | `scripts/prepare_rdd2022_india.py`, `scripts/run_rdd2022_experiment.py`, `scripts/evaluate_rdd2022_30e_test.py`, `scripts/seed_demo.py` |
| `docs/` | Consolidated developer, architecture, handover & audit docs | `docs/README.md`, `docs/handover/CURRENT_PROJECT_STATE.md`, `docs/audits/2026-12-24/README.md` |
| `doc/` & `project-tracker/` | **Preserved** official PS, 8-page PPT PDF, legacy audits & sprint task logs | `project-tracker/reports/RDD2022_LICENSING_RECORD.md` *(referenced by `scripts/prepare_rdd2022_india.py:827`)* |
| `.github/workflows/` | GitHub Actions CI | `ci.yml`, `postgis.yml` (untracked, unrun) |

---

## 3. Verified Tech Stack & Versions

- **Python `.venv`:** `3.12.16`, `torch==2.16.0` (**Apple M4 MPS: True**), `torchvision==0.29.2`, `ultralytics==8.4.254`, `fastapi==0.168.3`, `pydantic==2.14.4`, `sqlalchemy==2.1.10`, `alembic==1.20.1`, `asyncpg==0.32.0`, `psycopg2-binary==2.9.13`, `PyJWT==2.15.1`, `bcrypt==5.1.0`, `opencv-python==4.11.0.86`, `pytest==9.2.0`, `ruff==0.17.8`.
- **Frontend (`frontend/package.json`):** `next@16.3.3`, `react@19.2.8`, `typescript@5.9.3`, `tailwindcss@^4`, `leaflet@1.9.4`, `recharts@3.10.1`, `@playwright/test@^1.66.1`.
- **Database:** Homebrew PostgreSQL `16.16` on `127.0.0.1:5432` (**NO PostGIS extension binaries locally** → Haversine fallback active).
- **Absent locally:** Docker CLI, `byte_tracker`, `paddleocr`, `easyocr`.

---

## 4. How Layers Connect (Critical Contracts)

1. **Auth Separation (`backend/app/api/deps.py`):**
   - Browser users authenticate via **Bearer HS256 JWT** (`ADMIN`, `AUTHORITY`, `VIEWER`).
   - Edge devices authenticate via **`X-API-Key`** (matches `EDGE_API_KEY` on backend, `BACKEND_API_KEY` on edge). Browser `Origin` / `Sec-Fetch-*` headers are **blocked** from using `X-API-Key`; mixed headers return `401`.
2. **WebSockets (`backend/app/websocket/handlers.py`):**
   - Query-string tokens are unconditionally rejected. Browser clients send first-frame JSON `{ "type": "auth", "token": "<jwt>" }` within `5.0s`.
3. **Evidence & Events:**
   - Edge captures JPEG/WebP locally → uploads binary via `POST /api/evidence` (validates ext, MIME, magic bytes, Pillow `verify()`, `10 MB` cap) → posts metadata to `POST /api/events` (idempotent on `event_id`).
   - *Known security gap (`AUD-004`):* `/data/evidence` static mount is currently unauthenticated.
4. **Spatial & Road Chunking:**
   - Default chunk granularity is **`500.0 m`** (`206` Pune segments in `road_chunks`, `chunk_size_m` configurable to `100.0`).
   - `spatial.py` probes `postgis_available(db)` on a separate connection and falls back cleanly to Haversine.
5. **Edge Phase 2/3 Opt-In Defaults (DO NOT change casually):**
   - `temporal_validator_mode="legacy_frames"`
   - `confidence_fusion_mode="legacy_frames"` (thresholds `60.0 / 80.0`, score range `[0, 100]` required by backend schema)
   - `nested_suppression_enabled=False`

---

## 5. Standard Commands (Verified)

### Database Migrations (`backend/alembic/`, single head `a1b2c3d4e5f6`)
```bash
cd backend
../.venv/bin/alembic current
../.venv/bin/alembic heads
../.venv/bin/alembic upgrade head
```

### Tests & Checks
```bash
# Backend pytest (uses isolated urbansense_test — NEVER point pytest at urbansense)
cd backend && ENVIRONMENT=testing PRODUCTION=false DEMO_MODE=false \
  DATABASE_URL=postgresql+asyncpg://urbansense:urbansense@127.0.0.1:5432/urbansense_test \
  DATABASE_URL_SYNC=postgresql+psycopg2://urbansense:urbansense@127.0.0.1:5432/urbansense_test \
  PYTHONPATH=.. ../.venv/bin/pytest -q -rs

# Edge pytest (100 pass, 2 expected fails until V2/V3 .pt weights exist)
.venv/bin/pytest edge/tests/ -q -rs

# Edge CI Ruff (passes)
.venv/bin/ruff check --select F401,F821,F841,E712,I001,W291,W293,F541 edge/

# Backend CI Ruff (currently 499 pre-existing errors)
cd backend && ../.venv/bin/ruff check app tests --output-format=concise

# Frontend typecheck, unit tests (CI cmd), lint (10 pre-existing errors), build, E2E
cd frontend
npx tsc --noEmit
npx tsc --module commonjs --moduleResolution node --target es2022 --esModuleInterop --outDir .test-build tests/*.test.ts && node --test .test-build/tests/*.test.js && rm -rf .test-build
npm run lint
npm run build
npm run test:e2e   # runs isolated :8002 + :3002 + urbansense_test
```

---

## 6. Strict Safety & Preservation Rules

1. **Inspect before editing:** Always run `git status --short` and `git diff --stat` first. Respect uncommitted user work (e.g., `doc/SIHPresentation_SINGULARITY.pptx (1).pdf`, RDD2022 scripts, Phase 2/3 Edge changes).
2. **Never run destructive commands:** No `git reset --hard`, `git clean -fd`, `git checkout -- .`, force-push, `DROP DATABASE`, `TRUNCATE` on `urbansense`, or deleting datasets/checkpoints.
3. **Never commit or push** without explicit user authorization.
4. **Never start expensive ML training or promote `models/road_damage.pt`** without explicit approval.
5. **Never print secrets** from `.env` (`SECRET_KEY`, `EDGE_API_KEY`, `BACKEND_API_KEY`, passwords, tokens).
6. **Do not cite `benchmarks/reports/evaluation_report.json`** (contains synthetic `100%` results).
7. **Do not touch `project-tracker/reports/RDD2022_LICENSING_RECORD.md` path** (referenced by `scripts/prepare_rdd2022_india.py:827`).
8. **Pipe warning with `DEBUG=true`:** SQLAlchemy `echo=settings.debug` prints ~136 KB for the 206-chunk `pg_insert` and can freeze uvicorn if stdout is a small unread pipe (`AUD-005`). Pass `DEBUG=false` or drain stdout when spawning uvicorn in scripts.
9. **After modifying code:** Re-run the affected test suite, update [`docs/handover/CURRENT_PROJECT_STATE.md`](./docs/handover/CURRENT_PROJECT_STATE.md) / [`docs/handover/PENDING_TASKS.md`](./docs/handover/PENDING_TASKS.md), and append to [`CHANGELOG.md`](./CHANGELOG.md) + `project-tracker/CHANGELOG.md`.

---

## 7. Current Top Known Limitations / Bugs
See [`docs/handover/KNOWN_ISSUES.md`](./docs/handover/KNOWN_ISSUES.md) (`AUD-001` `.dockerignore` missing 14.8 GB dataset exclusions, `AUD-002` BE Ruff 499 err, `AUD-003` FE ESLint 10 err, `AUD-004` `/data/evidence` unauth, `BUG-001` `road_damage.pt` unpromoted, `BUG-009` no local PostGIS, `AUD-005` `echo=settings.debug`, `AUD-006` public `GET /api/incidents`, `AUD-007` `torch.load(weights_only=False)` patch).
