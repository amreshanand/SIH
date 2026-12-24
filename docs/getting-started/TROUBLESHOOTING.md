# Troubleshooting Guide

> **Purpose:** Fast resolutions for verified local, database, Edge AI, and test issues.  
> **Last Updated:** `2026-12-24`

| Symptom | Root Cause | Resolution |
|---|---|---|
| `docker: command not found` | Docker CLI not installed on this macOS host | Run PostgreSQL, backend, frontend, and edge natively via `.venv` & `npm`. See [`LOCAL_SETUP.md`](./LOCAL_SETUP.md). |
| `PostGIS extension unavailable` / 1 skipped pytest | Homebrew `postgresql@16` lacks PostGIS extension binaries | Expected locally; `spatial.py` automatically falls back to Haversine. Real PostGIS is verified via `.github/workflows/postgis.yml` (Docker/GH Actions). |
| `FileNotFoundError: 'models/road_damage.pt'` traceback on Edge start | Optional road-defect weights are intentionally unpromoted (`AUD-014`) | Expected until `models/road_damage.pt` is approved & promoted. Vehicle/person detection continues in `DEGRADED` mode. |
| `ByteTrack not available — using IoU matcher` | `byte_tracker` package is not installed | Expected; IoU matcher preserves persistent track IDs. |
| `GET /api/chunks/summary` hangs when launching uvicorn in a script | `DEBUG=true` enables SQLAlchemy `echo=True`, emitting ~136 KB for 206-chunk `pg_insert` and filling a 64 KB stdout pipe (`AUD-005`) | Pass `DEBUG=false` or redirect stdout/stderr instead of leaving an unread pipe. |
| `node --test tests/*.test.ts` fails with `ERR_MODULE_NOT_FOUND` | Bare Node doesn't resolve extensionless TS imports | Use the CI compile command: `npx tsc --module commonjs --moduleResolution node --target es2022 --esModuleInterop --outDir .test-build tests/*.test.ts && node --test .test-build/tests/*.test.js && rm -rf .test-build`. |
| `npm test` prints `Missing script: "test"` | `frontend/package.json` defines `test:e2e` but no `test` script | Use the command above for unit tests or `npm run test:e2e` for Playwright. |
| `edge/tests` exits `1` with 2 failures (`v2` / `v3`) | `test_classification_v2.py:30` & `v3.py:28` assert `is_available` on missing `.pt` weights | Expected honest failures (`100 passed, 2 failed`); zero regression in active pipeline. |
| `python3` resolves to `3.9.6` on macOS | System Apple Python precedes Homebrew | Always invoke `.venv/bin/python` or `python3.12`. |
| `docker compose build` attempts massive upload | `.dockerignore` does not exclude `data/rdd2022_*` or `data/rad_dataset/` (**~14.8 GB**, `AUD-001`) | Do not build Docker images until `.dockerignore` excludes raw datasets. |
