# SINGULARITY — UrbanSense AI

**AI-Powered Mobile Urban Intelligence Platform Using Public Transport Fleet**  
*Smart India Hackathon 2026 · Problem Statement `SIH26124` · Bharat Electronics Limited (Software)*

UrbanSense AI converts existing public transport buses into distributed urban sensing nodes. Onboard Edge AI analyzes bus-mounted camera streams locally, tracks objects, validates repeated detections across frames, attaches GPS coordinates and timestamps, captures evidence images, and uploads compact event payloads to a centralized FastAPI + PostgreSQL platform visualized on a real-time Next.js GIS command center.

> **Truthfulness Notice (`2026-12-24`):** Pretrained COCO vehicle/person detection (`models/yolov8n.pt`) is live-verified on Apple M4 MPS (`46.2 FPS` warm). Custom road-defect weights (`models/road_damage.pt`) are **intentionally unpromoted** pending stronger validation (`RDD2022` India 30-epoch `roi50` test `mAP@50 = 0.3953`). Local PostgreSQL `16.16` runs with **Haversine fallback** (PostGIS extension binaries absent locally). See [`docs/handover/CURRENT_PROJECT_STATE.md`](./docs/handover/CURRENT_PROJECT_STATE.md).

---

## Core Capabilities

| Domain | Current Status | Details |
|---|---|---|
| **Vehicle & Pedestrian Detection** | Verified (COCO pretrained) | `models/yolov8n.pt` (`car`, `bus`, `truck`, `motorcycle`, `bicycle`, `person`) + IoU tracking fallback (`byte_tracker` uninstalled) |
| **Road-Defect Detection** | Blocked / Unpromoted | Pipeline, temporal validation, & confidence fusion ready; `models/road_damage.pt` absent (`RDD2022` 30e `roi50` test `D40 = 0.3727`, `D20 = 0.5266`, `D00 = 0.2866`) |
| **Multi-Bus Verification Loop** | Verified (SW/E2E) | `OPEN → ASSIGNED → IN_PROGRESS → PENDING_VERIFICATION → RESOLVED / REOPENED` (3 independent `CLEAR` → resolve, 2 `DETECTED` → reopen) |
| **500m Road Chunking & GIS** | Verified (Haversine fallback) | `206` Pune corridor segments (`chunk_size_m=500.0` default, configurable to `100m`), PCI scoring, congestion heatmap, XSS-safe Leaflet popups |
| **Centralized API & Realtime** | Verified | FastAPI (`68` OpenAPI paths / `73` HTTP ops + `4` first-frame-auth WebSocket channels), RBAC (`ADMIN`/`AUTHORITY`/`VIEWER`), `X-API-Key` Edge isolation |
| **License Plate OCR / Extra Hazards** | Partial / Not Implemented | `OCR_ENABLED=false` (no plate bbox detector); missing dividers, zebra crossings, hit-and-run, waterlogging model, cabin crowd, illegal dumping not yet built |

---

## Technology Stack (Verified Versions)

| Layer | Technologies |
|---|---|
| **Frontend** | Next.js `16.3.3` (App Router, standalone), React `19.2.8`, TypeScript `5.9.3`, Tailwind CSS v4, Leaflet `1.9.4`, Recharts `3.10.1`, Playwright |
| **Backend** | Python `3.12.16`, FastAPI `0.168.3`, Pydantic `2.14.4`, SQLAlchemy `2.1.10`, Alembic `1.20.1`, `asyncpg`, `psycopg2-binary`, PyJWT `2.15.1`, `bcrypt` `5.1.0` |
| **Database / GIS** | PostgreSQL `16.16` (PostGIS `3.4` ready in migrations/Compose/CI; Haversine fallback locally) |
| **Edge AI / CV** | PyTorch `2.16.0` (Apple M4 MPS supported), Ultralytics `8.4.254` (`YOLOv8n`), OpenCV `4.11.0.86`, NumPy `1.26.4`, Pillow `10.4.0` |
| **Infra & CI** | Dockerfiles & `docker-compose.yml`, Render blueprint (`render.yaml`), GitHub Actions (`.github/workflows/ci.yml`, `postgis.yml`) |

---

## Architecture Overview

```text
Camera (File / Phone MJPEG / RTSP / Webcam) + GPS (Phone / NMEA / Simulated Fallback)
        │
        ▼
Edge AI Pipeline (edge/main.py)
  YOLOv8n + Optional Road-Damage Model → ByteTrack/IoU → Road Mask & Area Filter
  → TemporalValidator → ConfidenceFusionEngine → EvidenceCapture → Disk Upload Queue
        │  HTTP POST (X-API-Key, non-browser only)
        ▼
FastAPI Backend (backend/app/) ──► PostgreSQL 16 (+ PostGIS when installed)
  JWT Auth / RBAC · Spatial Clustering · 500m Road Chunks · Multi-Bus Verification
        │  REST + WebSocket (first-frame JWT auth)
        ▼
Next.js 16 Command Center (frontend/, :3000)
  20 Pages · Leaflet GIS Map · Congestion Heatmap · Issue & Fleet Workflows
```

See [`docs/architecture/SYSTEM_ARCHITECTURE.md`](./docs/architecture/SYSTEM_ARCHITECTURE.md) and [`docs/architecture/DATA_FLOW.md`](./docs/architecture/DATA_FLOW.md).

---

## Quick Start (Local Development)

### Prerequisites
- Python `3.12` (project uses `.venv/` at repository root)
- Node.js `22+` (`v26.13.1` verified locally) & npm
- PostgreSQL `16` running on `127.0.0.1:5432` with databases `urbansense` and `urbansense_test` (Docker optional and **not** required locally)

### 1. Environment Configuration
```bash
cp .env.example .env
# Generate strong random keys for SECRET_KEY, EDGE_API_KEY, and BACKEND_API_KEY:
# openssl rand -hex 32
```
> Never commit `.env` or share secrets. Full variable reference: [`docs/getting-started/ENVIRONMENT_CONFIGURATION.md`](./docs/getting-started/ENVIRONMENT_CONFIGURATION.md).

### 2. Run Database Migrations
```bash
cd backend
../.venv/bin/alembic upgrade head
```

### 3. Start Backend (`:8000`)
```bash
source .venv/bin/activate
python backend/run.py
# Health: http://localhost:8000/api/system/health | Docs: http://localhost:8000/docs
```

### 4. Start Frontend (`:3000`)
```bash
cd frontend
npm install   # first time only
npm run dev
# Dashboard: http://localhost:3000
```

### 5. Start Edge AI Pipeline (Optional — Terminal 3)
```bash
source .venv/bin/activate
# For local recorded video test without a phone camera:
# Set VIDEO_SOURCE=file VIDEO_FILE_PATH=frontend/public/videos/rad_pothole_dashcam.mp4
python -m edge.main
```

### 6. Phone Dashcam Setup (Optional)
1. Install an MJPEG stream app (e.g., IP Webcam for Android) on the phone.
2. Start the server and note its IP/port.
3. Set `VIDEO_SOURCE=phone`, `PHONE_STREAM_URL=http://<phone-ip>:<port>/video`, and `PHONE_GPS_URL=http://<phone-ip>:<port>/gps` in `.env`.

---

## Testing & Verification

| Suite | Command | Latest Verified (`2026-12-24`) |
|---|---|---|
| **Backend `pytest`** | `cd backend && ENVIRONMENT=testing DATABASE_URL=postgresql+asyncpg://urbansense:urbansense@127.0.0.1:5432/urbansense_test PYTHONPATH=.. ../.venv/bin/pytest -q -rs` | **`151 passed, 1 skipped`** (`exit 0`, PostGIS skip) |
| **Edge `pytest`** | `.venv/bin/pytest edge/tests/ -q -rs` | **`100 passed, 2 failed`** (`exit 1`, missing V2/V3 `.pt`) |
| **Frontend unit tests** | `cd frontend && npx tsc --module commonjs --moduleResolution node --target es2022 --esModuleInterop --outDir .test-build tests/*.test.ts && node --test .test-build/tests/*.test.js` | **`23 passed, 0 failed`** (`exit 0`) |
| **Playwright E2E** | `cd frontend && npm run test:e2e` | **`5 passed, 0 failed`** (`exit 0`, isolated `:3002`/`:8002`) |
| **Frontend build / types** | `cd frontend && npx tsc --noEmit && npm run build` | `0` TS errors / **`22/22` routes** (`exit 0`) |
| **Lint (known CI failures)** | `cd backend && ../.venv/bin/ruff check app tests` · `cd frontend && npm run lint` | BE `499` err (`exit 1`) · FE `10` err / `6` warn (`exit 1`) |

Full details: [`docs/development/TESTING_GUIDE.md`](./docs/development/TESTING_GUIDE.md) and [`docs/audits/2026-12-24/14_TEST_EXECUTION_LOG.md`](./docs/audits/2026-12-24/14_TEST_EXECUTION_LOG.md).

---

## Repository Layout

```text
SIH/
├── README.md, AGENTS.md, CONTRIBUTING.md, CHANGELOG.md
├── .env.example, .gitignore, .dockerignore, docker-compose.yml, render.yaml
├── Dockerfile.{backend,edge,frontend}
├── docs/                  # Organized developer, architecture, handover & audit docs
├── backend/               # FastAPI server, Alembic migrations (10), pytest suite (25 files)
├── frontend/              # Next.js 16 dashboard (20 pages), unit tests & Playwright E2E
├── edge/                  # Edge AI pipeline, camera/GPS, tracking, validation & tests (11 files)
├── models/                # Pretrained yolov8n.pt, training scripts, classification V1-V4 research
├── data/                  # Datasets (gitignored RDD2022 & RAD), evidence, queue, GPS routes
├── scripts/               # Seed, setup, RDD2022 preparation, evaluation & demo scripts
├── benchmarks/            # Video benchmark script & historical reports (note: eval JSON is synthetic)
├── doc/                   # Official SIH problem statement, 8-page PPT PDF & legacy docs (preserved)
└── project-tracker/       # Historical sprint trackers, task reports & full CHANGELOG (preserved)
```

---

## Documentation Index

- **Master Docs Portal:** [`docs/README.md`](./docs/README.md)
- **For New Developers:** [`docs/handover/HANDOVER_GUIDE.md`](./docs/handover/HANDOVER_GUIDE.md) · [`docs/handover/CURRENT_PROJECT_STATE.md`](./docs/handover/CURRENT_PROJECT_STATE.md)
- **For AI Coding Agents:** [`AGENTS.md`](./AGENTS.md) · [`docs/handover/AI_AGENT_CONTEXT.md`](./docs/handover/AI_AGENT_CONTEXT.md)
- **Latest Complete Technical Audit (`2026-12-24`):** [`docs/audits/2026-12-24/README.md`](./docs/audits/2026-12-24/README.md)
- **Pending Tasks & Roadmap:** [`docs/handover/PENDING_TASKS.md`](./docs/handover/PENDING_TASKS.md) · [`docs/project/ROADMAP.md`](./docs/project/ROADMAP.md)
- **Models & Datasets:** [`docs/ai-ml/MODEL_INVENTORY.md`](./docs/ai-ml/MODEL_INVENTORY.md) · [`docs/ai-ml/DATASET_DOCUMENTATION.md`](./docs/ai-ml/DATASET_DOCUMENTATION.md)

## License

SIH 2026 Prototype — Educational / hackathon use. See dataset licensing notices in [`docs/ai-ml/DATASET_DOCUMENTATION.md`](./docs/ai-ml/DATASET_DOCUMENTATION.md) (`RDD2022` derivatives adopt strict `CC BY-SA 4.0` attribution/share-alike policy).
