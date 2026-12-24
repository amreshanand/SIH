# Installation Guide

> **Purpose:** Install the exact runtime dependencies for SINGULARITY / UrbanSense AI on macOS or Linux.  
> **Last Verified:** `2026-12-24` (Apple M4, macOS `27.2.0`, Python `3.12.16`, Node `v26.13.1`, PostgreSQL `16.16`).

## 1. Prerequisites
- **Python `3.12`** (note: macOS system `/usr/bin/python3` is `3.9.6` — use Homebrew `python3.12`)
- **Node.js `22+`** and **npm**
- **PostgreSQL `16`** (optional: PostGIS `3.4` extension — falls back cleanly to Haversine when absent)
- **ffmpeg** (recommended for video handling / RTSP utilities)
- **Docker** *(optional; not required for local development)*

On macOS with Homebrew:
```bash
brew install python@3.12 node postgresql@16 ffmpeg
```

## 2. Python Virtual Environment (Backend + Edge)
```bash
cd /Users/arpit/Desktop/SIH/SIH
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip

# Backend runtime
pip install -r backend/requirements.txt

# Edge base dependencies (no PyTorch)
pip install -r edge/requirements.txt

# Edge ML stack (PyTorch + Ultralytics; optional paddleocr/easyocr commented out)
pip install -r edge/requirements-ml.txt

# Developer QA tools (pytest, asyncio, ruff)
pip install pytest pytest-asyncio httpx ruff
```

Verify Apple M4 MPS / CUDA availability:
```bash
.venv/bin/python -c "import torch; print(torch.__version__, 'cuda:', torch.cuda.is_available(), 'mps:', getattr(torch.backends, 'mps', None) and torch.backends.mps.is_available())"
```

## 3. Frontend Dependencies
```bash
cd frontend
npm ci
# Optional: install Playwright Chromium for E2E tests
npx playwright install chromium
```

## 4. Database Setup (PostgreSQL 16)
Create the application and isolated test databases (do **not** drop existing databases):
```bash
# Start PostgreSQL if stopped
brew services start postgresql@16

# Verify connectivity
pg_isready -h 127.0.0.1 -p 5432

# Only on a fresh PostgreSQL instance:
# createuser -s urbansense
# psql -U postgres -c "ALTER USER urbansense WITH PASSWORD '<your-password>';"
# createdb -O urbansense urbansense
# createdb -O urbansense urbansense_test
```

## 5. Model Weights
- **`models/yolov8n.pt`** (`6.3 MB`, COCO pretrained) is used for vehicle and pedestrian detection.
- **`models/road_damage.pt`** is **intentionally absent / unpromoted**. Do not copy experimental checkpoints into `models/road_damage.pt` without approval.
- See [`../ai-ml/MODEL_INVENTORY.md`](../ai-ml/MODEL_INVENTORY.md).
