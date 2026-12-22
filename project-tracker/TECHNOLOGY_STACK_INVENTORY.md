# TECHNOLOGY STACK INVENTORY — SINGULARITY (SIH 2026)

> **Evidence Rule:** Versions below reflect repository lock/dependency files and the verified local development environment setup (`2026-12-18`): Python `.venv` (`3.12.16` with `backend/requirements.txt` + `edge/requirements.txt` + `pytest`/`ruff`), `frontend/node_modules` (Node `v26.13.1`, `npm ci` `402` packages), and Homebrew PostgreSQL `16.16`. **Still absent locally:** Homebrew `postgis`, `torch`/`torchvision`/`ultralytics` (`edge/requirements-ml.txt`), and Docker.

---

## 1. Frontend Stack (`frontend/package.json` & `frontend/package-lock.json`)

| Technology / Library | Version (Lock / Spec) | Category | Used In | Purpose | Actual Usage Evidence | Status |
|---|---|---|---|---|---|---|
| `next` | `16.3.3` | Framework | `frontend/app/**`, `next.config.ts` | App Router SSR/standalone React web app | Imported across layouts/config; `output: "standalone"` (`next.config.ts:4`) | **ACTIVE (Not built locally — no `node_modules`)** |
| `react` / `react-dom` | `19.2.8` | UI Library | `frontend/app/**`, `frontend/components/**`, `hooks/` | Component rendering & hooks | Imported across all 20 pages & components | **ACTIVE (Not installed locally)** |
| `typescript` | `5.9.3` (`^5`) | Language | `frontend/**/*.ts`, `*.tsx`, `tsconfig.json` | Static type checking (`strict: true`) | Configured in `tsconfig.json`; 9 explicit `any` usages in `map`/`live` | **ACTIVE (Not checked locally)** |
| `tailwindcss` / `@tailwindcss/postcss` | `4.3.3` (`^4`) | Styling | `frontend/app/globals.css`, all TSX files | Utility CSS styling | Imported in `globals.css`; dynamic class bug in `Card.tsx:87`, `py-0.2` typos | **ACTIVE** |
| `leaflet` | `1.9.4` (`^1.9.4`) | GIS Map | `frontend/app/map/page.tsx` | Imperative map, polylines, markers, popups | Dynamically imported in `map/page.tsx:121` | **ACTIVE (Zoom & XSS bugs)** |
| `@types/leaflet` | `1.9.22` (`^1.9.22`) | Types | `frontend/app/map/page.tsx:4` | Leaflet TypeScript types | `import type * as Leaflet from "leaflet"` | **ACTIVE** |
| `react-leaflet` | `5.0.0` (`^5.0.0`) | GIS Wrapper | `frontend/package.json:17` | React wrapper for Leaflet | **0 imports anywhere in `frontend/`** | **UNUSED / DUPLICATE** |
| `recharts` | `3.10.1` (`^3.10.1`) | Charts | `frontend/app/traffic/page.tsx`, `app/analytics/page.tsx` | Bar, Line, Donut/Pie charts | Imported and rendered in `/traffic` and `/analytics` | **ACTIVE** |
| `eslint` / `eslint-config-next` | `9.39.5` / `16.3.3` | Linting | `frontend/eslint.config.mjs` | Next.js ESLint rules | Configured for `npm run lint`; `node_modules` missing locally | **ACTIVE (Not run locally)** |
| `@types/node` / `@types/react` / `@types/react-dom` | `20.19.43` / `19.2.18` / `19.2.5` | Dev Types | `frontend/` | Node & React TS definitions | Build/typecheck support | **ACTIVE** |
| Native `fetch` + `WebSocket` | Browser Built-in | API / WS Client | `frontend/lib/api.ts`, `frontend/hooks/useWebSocket.ts` | REST calls & WS subscriptions | Custom `fetchAPI` wrapper + `useWebSocket` hook | **ACTIVE (Auth/poller bugs)** |

---

## 2. Backend Stack (`backend/requirements.txt`)

| Technology / Library | Version Specifier | Category | Used In | Purpose | Actual Usage Evidence | Status |
|---|---|---|---|---|---|---|
| Python | `3.12` (Docker/CI); host `/usr/bin/python3` is `3.9.6`, `/opt/homebrew/bin/python3` is `3.15.2` | Runtime | `backend/`, `edge/`, `models/`, `scripts/` | Application runtime | `Dockerfile.backend:1`, `.github/workflows/ci.yml:40` | **ACTIVE** |
| `fastapi` | `>=0.110.0,<1.0.0` | Web Framework | `backend/app/**` | REST API, DI, OpenAPI, WebSockets, StaticFiles | Imported across `app/__init__.py` & all 17 `api/*.py` routers | **ACTIVE** |
| `uvicorn[standard]` | `>=0.29.0,<1.0.0` | ASGI Server | `backend/run.py`, `backend/docker-entrypoint.sh` | Runs FastAPI ASGI app | `uvicorn.run(...)` in `run.py:17`, `exec python -m uvicorn` | **ACTIVE** |
| `pydantic` | `>=2.6.0,<3.0.0` | Validation | `backend/app/schemas/*.py`, `edge/` | Request/response schemas | `BaseModel`, `field_validator` across `schemas/*` | **ACTIVE** |
| `pydantic-settings` | `>=2.2.0,<3.0.0` | Config | `backend/app/core/config.py`, `edge/config/settings.py` | `.env` configuration | `BaseSettings` in `config.py:12` & `settings.py` | **ACTIVE** |
| `sqlalchemy[asyncio]` | `>=2.0.29,<3.0.0` | ORM | `backend/app/database/`, `models/`, `services/`, `api/` | Async DB ORM & queries | `create_async_engine`, `AsyncSession`, `Mapped` | **ACTIVE** |
| `asyncpg` | `>=0.29.0,<1.0.0` | Async DB Driver | `DATABASE_URL` (`postgresql+asyncpg://`) | PostgreSQL async driver | Configured in `config.py:25` & `docker-compose.yml:34` | **ACTIVE** |
| `psycopg2-binary` | `>=2.9.9,<3.0.0` | Sync DB Driver | `backend/alembic/env.py`, `backend/tests/conftest.py` | Sync engine for Alembic & test setup | Used via `settings.database_url_sync` | **ACTIVE** |
| `alembic` | `>=1.13.0,<2.0.0` | Migrations | `backend/alembic/`, `docker-entrypoint.sh`, `ci.yml` | Schema version migrations | 9 revisions in `backend/alembic/versions/` | **ACTIVE (Not run locally)** |
| `geoalchemy2` | `>=0.15.0,<1.0.0` | GIS ORM | `backend/requirements.txt:9` | Spatial `Geography`/`Geometry` columns | **0 imports in `backend/app/`**; migration uses raw SQL | **UNUSED** |
| `pyjwt` | `>=2.8.0,<3.0.0` | Auth / JWT | `backend/app/api/auth.py`, `backend/app/api/deps.py` | HS256 JWT encode/decode | `import jwt` in `auth.py` & `deps.py` | **ACTIVE** |
| `python-jose[cryptography]` | `>=3.3.0,<4.0.0` | Auth / JWT | `backend/requirements.txt:10` | Duplicate JWT library | **0 imports in `backend/app/`** | **UNUSED / DUPLICATE** |
| `passlib[bcrypt]` / `bcrypt` | `>=1.7.4,<2.0.0` | Password Hash | `backend/app/core/security.py` | Bcrypt password hashing | `security.py` imports `bcrypt` directly (`passlib` unused; unpinned `bcrypt` compat risk) | **PARTIAL / COMPAT RISK** |
| `python-multipart` | `>=0.0.9` | File Upload | `backend/requirements.txt:12` | Multipart form/file parsing | **0 upload endpoints exist in `backend/app/`** | **UNUSED** |
| `httpx` | `>=0.27.0,<1.0.0` | HTTP Client | `backend/tests/*.py`, `edge/` | AsyncClient in tests; Edge HTTP uploads | **Unused in `backend/app/` runtime**; active in tests & `edge/` | **TEST / EDGE ONLY** |
| `websockets` | `>=12.0,<14.0` | WebSockets | `uvicorn[standard]` WS runtime | WebSocket protocol support | Underlying ASGI WS support for `handlers.py` | **ACTIVE (Runtime Dep)** |
| `python-dotenv` | `>=1.0.1` | Env | `backend/`, `edge/` | `.env` loading | Used by settings/scripts | **ACTIVE** |
| `pytest`, `pytest-asyncio`, `ruff` | CI-installed (`ci.yml:47`) | QA / Lint | `backend/tests/`, `backend/pytest.ini`, `ci.yml` | Backend tests & linting | Missing from `backend/requirements.txt` (installed in CI step) | **CI / DEV ONLY (Not installed locally)** |

---

## 3. Database & GIS Stack

| Technology / Library | Version | Category | Used In | Purpose | Actual Usage Evidence | Status |
|---|---|---|---|---|---|---|
| PostgreSQL | `16` (`postgis/postgis:16-3.4`) | RDBMS | `docker-compose.yml:3`, `ci.yml:20` | Primary relational database | 18 tables; uses PostgreSQL `UUID` & `JSONB` | **ACTIVE (Not running locally)** |
| PostGIS | `3.4` (`postgis/postgis:16-3.4`) | Spatial Extension | `data/postgis_init/01-postgis.sql`, `3a4b5c6d7e8f` | Geospatial `geography(Point,4326)` + GiST | Migration checks `pg_extension` before `CREATE EXTENSION`; `geog` columns never populated/queried | **CONFIGURED — INACTIVE AT RUNTIME** |

---

## 4. Edge AI / CV / ML Stack (`edge/requirements*.txt`, `models/classification/requirements.txt`)

| Technology / Library | Version Specifier | Category | Used In | Purpose | Actual Usage Evidence | Status |
|---|---|---|---|---|---|---|
| `opencv-python-headless` | `>=4.9.0,<5.0.0` | Computer Vision | `edge/camera/`, `evidence/`, `segmentation/`, `main.py` | Video capture, resize, HSV mask, annotation | Imported across `edge/` | **ACTIVE (Not installed locally)** |
| `numpy` | `>=1.26.0,<2.0.0` (edge); `2.5.5` (cls reqs) | Array Math | `edge/`, `models/classification/` | Image arrays, IoU math, masks | Imported across `edge/` & `models/` | **ACTIVE** |
| `Pillow` | `>=10.2.0,<11.0.0` (edge); `13.0.0` (cls reqs) | Imaging | `edge/evidence/capture.py`, `models/classification/` | EXIF GPS tagging & dataset transforms | `capture.py:178-200` | **ACTIVE** |
| `ultralytics` | `>=8.1.0,<9.0.0` | Object Detection | `edge/inference/yoloframe.py`, `models/training/` | YOLOv8 model inference & training | Loaded in `yoloframe.py`; **no `.pt` weights on disk** | **CODE PRESENT — WEIGHTS MISSING** |
| `torch` / `torchvision` | `>=2.1.0` / `>=0.16.0` (edge); `2.16.0` / `0.29.2` (cls) | Deep Learning | `edge/inference/`, `models/classification/` | PyTorch runtime & MobileNetV3 classifiers | Used in `yoloframe.py` & `issue_classifier*.py`; classifiers unwired from `main.py` | **PARTIAL / UNWIRED** |
| `bytetrack` (`byte_tracker`) | Commented out (`# bytetrack`) | Object Tracking | `edge/tracking/bytetrack_engine.py:113-129` | Multi-object tracking | Commented out in `edge/requirements-ml.txt:16`; falls back to class-blind IoU; `_absorb_bytetrack` buggy | **NOT INSTALLED / FALLBACK BUGGY** |
| `paddleocr` | `>=2.7.0` | OCR | `edge/ocr/provider.py`, `edge/requirements-ml.txt:20` | License plate OCR | Disabled by default (`ocr_enabled=False`); full-vehicle crop only | **INSTALLED IN ML REQ — DISABLED BY DEFAULT** |
| `easyocr` | Commented out (`>=1.7.0`) | OCR | `edge/ocr/provider.py`, `.env.example:93` | Alternate OCR backend | `.env.example:93` sets `OCR_PROVIDER=easyocr`, while `requirements-ml.txt:21` comments it out! | **CONFIG MISMATCH / NOT INSTALLED** |
| `scikit-learn`, `pandas`, `scipy`, `matplotlib`, `seaborn`, `PyYAML`, `tqdm`, `ImageHash` | Pinned in `models/classification/requirements.txt` | ML Research | `models/classification/**` | Dataset dedup (dHash), training, metrics, charts | Active in offline V2–V4 training/eval scripts | **TRAINING / RESEARCH ONLY** |

---

## 5. Infrastructure & DevOps Stack

| Technology / Tool | Config File | Purpose | Actual Evidence & Gaps | Status |
|---|---|---|---|---|
| Docker & Docker Compose | `Dockerfile.{backend,edge,frontend}`, `docker-compose.yml`, `.dockerignore` | Multi-container stack | `.dockerignore:10` breaks `Dockerfile.edge:21`; `docker-compose.yml:85` hard-mounts `/dev/ttyUSB0`; Docker not installed locally | **BROKEN BUILD CONFIG** |
| GitHub Actions | `.github/workflows/ci.yml` | Backend & Frontend CI | `ci.yml:34` sets `JWT_SECRET_KEY` instead of `SECRET_KEY`; `ci.yml:53` lacks `PYTHONPATH=..`; skips `edge/tests` | **BROKEN CI STEPS** |
| Render | `render.yaml` | Cloud blueprint (web + DB) | Ships `DEMO_MODE="true"`, `PRODUCTION="false"`, `CORS_ORIGINS="*"`, plain Postgres (no PostGIS) | **INSECURE CONFIG** |
| `yt_dlp` / `streamlink` | Optional in `edge/camera/youtube.py:18,35` | YouTube stream extraction | Not listed in `edge/requirements*.txt` | **UNDECLARED OPTIONAL DEP** |
