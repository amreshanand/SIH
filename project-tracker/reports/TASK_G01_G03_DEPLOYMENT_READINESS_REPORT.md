# Phase G Report (`TASK-G01`..`G03`) — Docker, CI/CD & Production Deployment Readiness

- **Project:** SINGULARITY — UrbanSense AI (`SIH26124`)
- **Date:** `2026-12-23`
- **Status:** `PARTIAL / BLOCKED (DOCKER CLI ABSENT & RENDER DEPLOY MANUAL)`

---

## 1. `TASK-G01` — Docker & Compose Static/Runtime Audit

| File | Verified Static State | Caveat / Blocker |
|---|---|---|
| `.dockerignore` | Unblocks `models/`; excludes `.env`, `.env.*`, `!.env.example`, `.venv/`, `models/runs/` | Verified by `test_p0_06_reliability.py` |
| `Dockerfile.backend` | `python:3.12-slim`, `libgl1`, copies `backend/`, `edge/`, `data/`, runs `alembic upgrade head` via `docker-entrypoint.sh`, exposes `8000` | `HEALTHCHECK` hits `/health` (shallow liveness) rather than `/api/system/health`; Docker image build **BLOCKED** (Docker CLI not installed) |
| `Dockerfile.edge` | `python:3.12-slim`, OpenCV system libs, `edge/requirements.txt` + `requirements-ml.txt`, copies `edge/`, `models/`, `data/`, exits `1` when weights absent | Image build **BLOCKED** (Docker CLI absent & `.pt` weights absent) |
| `Dockerfile.frontend` | Multi-stage `node:22-slim`, standalone Next.js build, non-root `appuser`, Render API/WS build ARGs with `NEXT_PUBLIC_DEMO_MODE=false` | Image build **BLOCKED** (Docker CLI absent); local `npm run build` passed `22/22` routes |
| `docker-compose.yml` | Uses `postgis/postgis:16-3.4` + `./data/postgis_init` + healthcheck + `backend`, `frontend`, `edge` | Line 85 hard-mounts Linux `/dev/ttyUSB0:/dev/ttyUSB0` on `edge` service (fails on macOS/hosts without USB GPS unless overridden); edge `1G` RAM limit is tight if PyTorch/YOLO are enabled |

---

## 2. `TASK-G02` — CI/CD Pipeline (`ci.yml`) Alignment

- Verified `.github/workflows/ci.yml`:
  - Backend job runs `postgis/postgis:16-3.4` service, `ENVIRONMENT=testing`, `DEMO_MODE=false`, `PYTHONPATH: ..`, `ruff check app tests`, import smoke check (`from backend.app.api.router import api_router`), `alembic upgrade head`, and `pytest -q --maxfail=1`.
  - **Gap:** CI currently runs `ruff check app tests` (`--maxfail=1` pytest) without an `edge/` non-ML pytest step or Playwright E2E, and legacy `scripts/*.py` + repo-wide `frontend/` `npm run lint` (`52` pre-existing ESLint problems) remain uncleaned outside changed modules. Note: `ruff check --select F401,F821,F841,E712,I001,W291,W293,F541 backend/app backend/tests edge/` passes with `0` errors locally.

---

## 3. `TASK-G03` — Render & Production Deployment Readiness (`render.yaml`)

- **Verified Secure Blueprint Defaults (`render.yaml`):**
  - Backend: `ENVIRONMENT=production`, `PRODUCTION=true`, `DEMO_MODE=false`, `DEBUG=false`, `SECRET_KEY` auto-generated (`generateValue: true`), `EDGE_API_KEY` + `BOOTSTRAP_ADMIN_USERNAME` + `BOOTSTRAP_ADMIN_PASSWORD` marked `sync: false`, `CORS_ORIGINS=https://urbansense-frontend.onrender.com`.
  - Frontend: `NEXT_PUBLIC_DEMO_MODE=false`, HTTPS API & WS URLs.
- **Operational Production Caveats:**
  1. Render `plan: free` PostgreSQL does not guarantee pre-installed PostGIS (spatial engine will safely fall back to Haversine unless PostGIS extension is enabled on a paid/PostGIS DB).
  2. Render `plan: free` web containers use ephemeral filesystems, so `/data/evidence` uploaded JPEGs/WebPs do not persist across container restarts/redeploys unless backed by a persistent disk or object store.
  3. Manual dashboard entry of `EDGE_API_KEY`, `BOOTSTRAP_ADMIN_USERNAME`, and `BOOTSTRAP_ADMIN_PASSWORD` is mandatory before first Render boot (`admin_bootstrap.py` fails closed if missing).
