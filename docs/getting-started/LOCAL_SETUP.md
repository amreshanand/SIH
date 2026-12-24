# Local Setup & Startup Guide

> **Purpose:** Start PostgreSQL, FastAPI backend, Next.js frontend, and Edge AI locally and verify health.  
> **Last Verified:** `2026-12-24`

## 1. Configure `.env`
```bash
cp .env.example .env
# Generate unique random values for SECRET_KEY, EDGE_API_KEY, and BACKEND_API_KEY:
openssl rand -hex 32
```
Ensure `EDGE_API_KEY` and `BACKEND_API_KEY` match, and `DATABASE_URL` points to your local `urbansense` database. See [`ENVIRONMENT_CONFIGURATION.md`](./ENVIRONMENT_CONFIGURATION.md).

## 2. Apply Migrations
```bash
cd backend
../.venv/bin/alembic upgrade head
../.venv/bin/alembic current   # expected: a1b2c3d4e5f6 (head)
```

## 3. Start Backend (`http://localhost:8000`)
```bash
source .venv/bin/activate
python backend/run.py
```
Verify:
```bash
curl http://localhost:8000/health
curl http://localhost:8000/api/system/health
curl http://localhost:8000/api/system/spatial
curl http://localhost:8000/api/system/models
```
Interactive OpenAPI docs: `http://localhost:8000/docs`.

> **Note:** On local runs with `DEBUG=true`, SQLAlchemy `echo=True` prints large SQL statements (especially the 206-chunk `pg_insert`). If launching uvicorn with a piped stdout in scripts, set `DEBUG=false` (`AUD-005`).

## 4. Start Frontend (`http://localhost:3000`)
In a second terminal:
```bash
cd frontend
npm run dev
```
Key pages: `/` (Dashboard), `/login`, `/map` (GIS + Heatmap + 500m Chunks), `/issues`, `/incidents`, `/traffic`, `/analytics`, `/fleet`, `/live`, `/verification`, `/admin`.

## 5. Start Edge AI Pipeline (Optional — Terminal 3)
To test safely against a local recorded dashcam MP4:
```bash
source .venv/bin/activate
VIDEO_SOURCE=file \
VIDEO_FILE_PATH=frontend/public/videos/rad_pothole_dashcam.mp4 \
GPS_MODE=simulated \
python -m edge.main
```
Expected truthful behavior:
- Loads `models/yolov8n.pt` (Apple M4 MPS if available).
- Logs a `FileNotFoundError` for absent `models/road_damage.pt` and reports AI status as **`DEGRADED`** (normal while road-defect weights remain unpromoted).
- Falls back to IoU tracker (`byte_tracker` uninstalled).

## 6. Optional Demo Seeding
Only when `DEMO_MODE=true` in non-production (`PRODUCTION=false`), an `ADMIN` user can call `POST /api/demo/seed` or run `scripts/seed_demo.py`.
