# Testing Guide

> **Purpose:** Reproducible commands and expected results for every test suite in the repository.  
> **Last Verified:** `2026-12-24` (full log: [`../audits/2026-12-24/14_TEST_EXECUTION_LOG.md`](../audits/2026-12-24/14_TEST_EXECUTION_LOG.md)).

## 1. Backend `pytest` (`25` files — isolated `urbansense_test`)
```bash
cd backend
ENVIRONMENT=testing PRODUCTION=false DEMO_MODE=false \
  DATABASE_URL=postgresql+asyncpg://urbansense:urbansense@127.0.0.1:5432/urbansense_test \
  DATABASE_URL_SYNC=postgresql+psycopg2://urbansense:urbansense@127.0.0.1:5432/urbansense_test \
  SECRET_KEY=ci-test-secret-key-not-for-production-use-only \
  EDGE_API_KEY=ci-test-edge-key-not-for-production-use-only \
  PYTHONPATH=.. ../.venv/bin/pytest -q --tb=short -rs
```
- **Latest result:** **`151 passed, 1 skipped`** (`exit 0`, `56s`).
- **Expected skip locally:** `test_p1_04_postgis_and_chunks.py:101` (PostGIS absent on local PG `16.16`).
- **Includes:** `test_milestone2_real_ai_e2e.py` (real `models/yolov8n.pt` COCO video → backend → 500m chunk → WS).
- **Safety:** `backend/tests/conftest.py` always rewrites `DATABASE_URL` to `urbansense_test` and truncates tables per test.

## 2. Edge `pytest` (`11` files)
```bash
.venv/bin/pytest edge/tests/ -q --tb=short -rs
```
- **Latest result:** **`100 passed, 2 failed`** (`exit 1`, `4.34s`).
- **Expected 2 fails:** `test_classification_v2.py:30` & `test_classification_v3.py:28` (honestly assert `is_available` on absent `.pt` files).
- **Non-ML CI subset (`.github/workflows/ci.yml`):** excludes `test_classification_v{2,3,4}.py`.

## 3. Frontend Typecheck, Unit Tests, Lint & Build
```bash
cd frontend
npx tsc --noEmit                                 # 0 errors (exit 0)
npx tsc --module commonjs --moduleResolution node --target es2022 --esModuleInterop --outDir .test-build tests/*.test.ts \
  && node --test .test-build/tests/*.test.js \
  && rm -rf .test-build                          # 23 passed (exit 0)
npm run lint                                     # CURRENTLY 10 err, 6 warn (exit 1 — AUD-003)
npm run build                                    # 22/22 routes (exit 0)
```

## 4. Frontend Playwright E2E (Chromium)
```bash
cd frontend
npm run test:e2e
```
- **Latest result:** **`5 passed, 0 failed`** (`exit 0`, `22.0s`).
- Spawns isolated `e2e/e2e_backend.py` (`:8002`, `urbansense_test`) + `next dev` (`:3002`) — safe alongside `:3000`/`:8000`.

## 5. Static Linting & YAML
```bash
# Edge CI Ruff (passes — exit 0)
.venv/bin/ruff check --select F401,F821,F841,E712,I001,W291,W293,F541 edge/

# Backend CI Ruff (CURRENTLY 499 errors — exit 1 — AUD-002)
cd backend && ../.venv/bin/ruff check app tests --output-format=concise
```
