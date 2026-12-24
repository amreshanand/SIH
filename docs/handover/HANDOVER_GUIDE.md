# Developer Handover Guide

> **Purpose:** Complete step-by-step guide so a new developer can take over SINGULARITY / UrbanSense AI independently.  
> **Last Verified:** `2026-12-24`

## 1. Understand the Project (30 minutes)
1. Read [`../../README.md`](../../README.md) and [`../architecture/SYSTEM_OVERVIEW.md`](../architecture/SYSTEM_OVERVIEW.md).
2. Read [`CURRENT_PROJECT_STATE.md`](./CURRENT_PROJECT_STATE.md) so you know what actually works vs what is blocked/unbuilt.
3. Review [`../audits/2026-12-24/00_EXECUTIVE_SUMMARY.md`](../audits/2026-12-24/00_EXECUTIVE_SUMMARY.md) and [`../decisions/ARCHITECTURE_DECISIONS.md`](../decisions/ARCHITECTURE_DECISIONS.md).
4. Inspect the official SIH26124 reference files preserved in `doc/`.

## 2. Configure the Environment
- Copy `.env.example` → `.env` and populate strong random values for `SECRET_KEY`, `EDGE_API_KEY`, and `BACKEND_API_KEY` (`EDGE_API_KEY` must match `BACKEND_API_KEY`).
- Full variable table: [`../getting-started/ENVIRONMENT_CONFIGURATION.md`](../getting-started/ENVIRONMENT_CONFIGURATION.md).
- Activate Python `3.12` venv: `source .venv/bin/activate`.

## 3. Start the Database
- Start Homebrew PostgreSQL `16.16`: `brew services start postgresql@16` (verify via `pg_isready -h 127.0.0.1 -p 5432`).
- Check Alembic revision: `cd backend && ../.venv/bin/alembic current` (expected head: `a1b2c3d4e5f6`).
- Local PostgreSQL has **no PostGIS** — Haversine fallback is automatic and expected locally.

## 4. Start the Backend (`:8000`)
```bash
source .venv/bin/activate
python backend/run.py
```
Verify `http://localhost:8000/api/system/health` and `http://localhost:8000/docs`. Note: set `DEBUG=false` if running under a piped script (`AUD-005`).

## 5. Start the Frontend (`:3000`)
```bash
cd frontend
npm run dev
```
Open `http://localhost:3000`. All 20 pages build cleanly (`next build 22/22`). Before modifying UI code, read [`../../frontend/AGENTS.md`](../../frontend/AGENTS.md).

## 6. Start Edge AI (Safe Local Video Mode)
```bash
source .venv/bin/activate
VIDEO_SOURCE=file VIDEO_FILE_PATH=frontend/public/videos/rad_pothole_dashcam.mp4 GPS_MODE=simulated python -m edge.main
```
Expected truthful state: `models/yolov8n.pt` loads (MPS `46.2 FPS` warm), `models/road_damage.pt` is absent (`DEGRADED` mode), IoU tracker fallback activates.

## 7. Run All Safe Tests
Follow [`../development/TESTING_GUIDE.md`](../development/TESTING_GUIDE.md):
- Backend `pytest` (`urbansense_test`): `151 passed, 1 skipped` (`exit 0`).
- Edge `pytest`: `100 passed, 2 failed` (`exit 1` — missing V2/V3 `.pt` files).
- Frontend unit tests (CI cmd): `23 passed` (`exit 0`).
- Playwright Chromium E2E: `5 passed` (`exit 0`, isolated `:8002`/`:3002`).

## 8. Understand Model & Dataset Dependencies
- Active model: `models/yolov8n.pt` (`6.3 MB`).
- Unpromoted road-defect model: `models/road_damage.pt` is **intentionally absent**. Do **not** copy experimental checkpoints there without approval.
- Large local datasets in `data/` (`13 GB` `rdd2022_raw/`, `673 MB` `rad_dataset/`) are gitignored — read [`../ai-ml/DATASET_DOCUMENTATION.md`](../ai-ml/DATASET_DOCUMENTATION.md) before running any script.
- **Do not cite** `benchmarks/reports/evaluation_report.json` (synthetic fixture).

## 9. Find Current Bugs & Security Risks
Check [`KNOWN_ISSUES.md`](./KNOWN_ISSUES.md) (top P0s: `.dockerignore` 14.8 GB bloat, failing BE Ruff / FE ESLint CI checks, unauthenticated `/data/evidence`, unpromoted `road_damage.pt`, missing local PostGIS).

## 10. Continue Pending Work
Work down [`PENDING_TASKS.md`](./PENDING_TASKS.md) starting with **`IMP-01` → `IMP-02` → `IMP-03` → `IMP-06`** (no GPU training required), then push & execute **`IMP-04` (`postgis.yml`)**. Ask for explicit team approval before **`IMP-05`** (new RDD2022 training or model promotion).
