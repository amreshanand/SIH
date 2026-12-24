# 14 — TEST EXECUTION LOG (EXACT COMMANDS & EXIT CODES)

- **Date:** `2026-12-24`
- **Host:** Apple M4, 10 cores, 16 GB RAM, macOS `27.2.0` (`arm64`), Python `3.12.16` (`.venv`), Node `v26.13.1`, PostgreSQL `16.16`

| # | Suite | Exact Command | Exit Code | Passed | Failed | Skipped | Duration | Notes / Key Output |
|---:|---|---|---:|---:|---:|---:|---:|---|
| 1 | **Edge `pytest` (all 11 files)** | `.venv/bin/pytest edge/tests/ -q --tb=short -rs` | **`1`** | **`100`** | **`2`** | `0` | `4.34s` | `test_classification_v2.py:30` & `test_classification_v3.py:28` fail honestly (`adapter.is_available == False` — missing `.pt` files). Zero regressions. |
| 2 | **Backend `pytest` (25 files)** | `ENVIRONMENT=testing ... DATABASE_URL=.../urbansense_test PYTHONPATH=.. ../.venv/bin/pytest -q --tb=short -rs` | **`0`** | **`151`** | `0` | **`1`** | `56s` | Skipped: `test_p1_04_postgis_and_chunks.py:101` (`BLOCKED: PostGIS extension unavailable on local PostgreSQL 16.16 instance`). Includes `test_milestone2_real_ai_e2e.py`. |
| 3 | **Frontend Unit/Contract (bare node)** | `node --test tests/*.test.ts` | **`1`** | `0` | `5` files | `0` | — | Fails `ERR_MODULE_NOT_FOUND` (extensionless TS imports; not the CI invocation). |
| 4 | **Frontend Unit/Contract (CI cmd)** | `npx tsc --module commonjs --moduleResolution node --target es2022 --esModuleInterop --outDir .test-build tests/*.test.ts && node --test .test-build/tests/*.test.js` | **`0`** | **`23`** | `0` | `0` | `127.8ms` | Cleaned up `.test-build` immediately after run. |
| 5 | **Frontend `npm test`** | `npm test` | **`1`** | — | — | — | — | `npm error Missing script: "test"` |
| 6 | **Frontend TypeScript check** | `npx tsc --noEmit` | **`0`** | PASS | `0` | `0` | — | Zero TypeScript errors |
| 7 | **Frontend Production Build** | `npm run build` | **`0`** | **`22/22` routes** | `0` | `0` | `146ms` gen | Next.js `16.3.3` standalone clean build |
| 8 | **Frontend ESLint** | `npm run lint` | **`1`** | — | **`10` err / `6` warn** | `0` | — | `react-hooks/purity` (`fleet`), `react-hooks/set-state-in-effect` (`settings`, `NotificationBell`, `UserProfileChip`), `@next/next/no-img-element` (`live`). |
| 9 | **Frontend Playwright E2E** | `timeout 120 npm run test:e2e` | **`0`** | **`5`** | `0` | `0` | `22.0s` | Isolated `:3002` + `:8002` + `urbansense_test`, Chromium headless |
| 10 | **Backend Ruff (CI cmd)** | `(cd backend && ../.venv/bin/ruff check app tests --output-format=concise)` | **`1`** | — | **`499` err** | `0` | — | `343` autofixable (`I001`, `UP017`, `UP045`, `BLE001`, `ASYNC230`, etc.). Real exit confirmed w/o pipe (`BE_RUFF_REAL_EXIT=1`). |
| 11 | **Edge Ruff (CI core rules)** | `.venv/bin/ruff check --select F401,F821,F841,E712,I001,W291,W293,F541 edge/` | **`0`** | PASS | `0` | `0` | — | `All checks passed!` |
| 12 | **Backend+Edge Ruff (default)** | `.venv/bin/ruff check backend/app edge/` | **`1`** | — | **`501` err** | `0` | — | `284` autofixable |
| 13 | **YAML Validation (6 files)** | Python `yaml.safe_load` across Compose/Render/CI/Data YAMLs | **`0`** | **`6`** | `0` | `0` | — | All valid |
| 14 | **Alembic Graph** | `alembic heads && alembic history` | **`0`** | `1` head | `0` | `0` | — | Single head `a1b2c3d4e5f6` (10 linear revisions) |
| 15 | **Live `:3000` Route Probe** | `curl -s -o /dev/null -w "%{http_code}"` across 18 routes | **`0`** | **`18/18` HTTP `200`** | `0` | `0` | — | Pre-existing `next dev` |
| 16 | **Live `:8012` API + Auth Probe** | `uvicorn` (`DEBUG=false`) + `httpx` GETs + unauth writes | **`0`** | **`100%`** | `0` | `0` | — | `10/10` unauth guards `401`; `/data/evidence/*.jpg` **`200` unauth**! |
| 17 | **Live `:8010/8011` (`DEBUG=true`)** | `uvicorn` w/ piped stdout + `GET /api/chunks/summary` | **`1`** | — | Timeout | — | `>25s` | Hung due to `136 KB` SQLAlchemy echo filling 64 KB pipe buffer |
| 18 | **Live Edge MPS Smoke** | `FrameInferenceEngine` (`yolov8n.pt`) on `rad_pothole_dashcam.mp4` | **`0`** | `10` frames | `0` | `0` | `14s` | `94` dets, `21.7 ms` warm (`46.2 FPS`), `FileNotFoundError` traceback for absent `road_damage.pt` |
| 19 | **Docker Compose Build / Up** | Not executed | — | — | — | `1` | — | `docker` CLI not installed on host |
