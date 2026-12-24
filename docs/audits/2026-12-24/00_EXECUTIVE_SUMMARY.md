# 00 — EXECUTIVE SUMMARY: SINGULARITY (SIH26124) Comprehensive Technical Audit

- **Audit Date:** `2026-12-24`
- **Repository Root:** `/Users/arpit/Desktop/SIH/SIH`
- **Git Branch / HEAD:** `main` @ `986b053` (synced with `origin/main`, plus **30 modified files** and **28 untracked files** preserved untouched)
- **Official Problem Statement:** `SIH26124` — *AI-Powered Mobile Urban Intelligence Platform Using Public Transport Fleet* (Bharat Electronics Limited, Software, Theme: Fitness & Sports)
- **Presentation Reference:** `doc/SIHPresentation_SINGULARITY.pptx (1).pdf` (8 pages: 6 core SIH slides + 2 duplicate/supplemental slides; note `doc/SIHPresentation_SINGULARITY 01.pdf` is deleted in the working tree while still present in Git HEAD at 13.4 MB)

---

## Plain-Language Assessment

**SINGULARITY (UrbanSense AI) is a genuinely engineered, full-stack prototype — NOT a mock shell.** The FastAPI backend, PostgreSQL schema (19 domain tables + `alembic_version`), RBAC/JWT + Edge API-key auth separation, WebSocket broadcasting, Next.js 16 dashboard (20 pages, 22 built routes), DOM-safe Leaflet GIS map, and Playwright browser E2E suite all run and pass live checks. Pretrained COCO vehicle/person detection (`models/yolov8n.pt`) executes live on Apple M4 MPS at **46.2 FPS warm** (`21.7 ms/frame` including IoU tracking and HSV road masking).

However, **it is NOT yet ready to claim full SIH26124 or PPT compliance**:

1. **No promoted road-defect model (`models/road_damage.pt` is intentionally absent).** Two full 30-epoch RDD2022 India YOLOv8n training runs finished on `2026-12-24`, with **Exp B (ROI-50%) reaching held-out test `mAP@50 = 0.3953` (`D40` pothole `0.3727`, `D20` alligator `0.5266`, `D00` longitudinal `0.2866`, `197.4 FPS`)** — a `5.4×` jump over the old `rad_dataset` (`0.0687`), yet still below a production `>= 0.50` gate and not yet promoted.
2. **PostGIS is unavailable on the local PostgreSQL 16.16 instance.** All spatial queries currently run via the explicit Haversine fallback; `.github/workflows/postgis.yml` is written and YAML-valid but has **not yet executed** in GitHub Actions.
3. **Docker cannot be built/verified locally** (no Docker CLI), AND a **critical `.dockerignore` gap** would currently copy **~14.8 GB** of raw training datasets (`data/rdd2022_raw/`, `data/rad_dataset/`, etc.) into both `Dockerfile.backend` and `Dockerfile.edge`.
4. **Both GitHub Actions CI lint gates fail right now:** backend `ruff check app tests` exits `1` (**499 errors**), and frontend `npm run lint` exits `1` (**10 errors, 6 warnings**).
5. **Unauthenticated evidence files & public incident reads:** `GET /data/evidence/<file>.jpg` returns `200` without authentication (verified live on `EVT-BUS-001-096074E8290A.jpg`), and `GET /api/incidents` is public.
6. **Three official SIH requirements have zero detection implementation:** missing road dividers (`OR-05`), missing/damaged zebra crossings (`OR-06`), and hit-and-run investigation (`OR-13`).
7. **Major PPT mismatches:** Slide 3 claims **YOLOv11** (code uses **YOLOv8n**), Slide 5 claims **cabin overcrowding** & **illegal dumping** (absent/demo-gated), Slide 3 lists **Sanitation** & **Electrical** departments (missing in backend routing), and Slide 4's Mitigation Strategies box is visually blank (text moved to Page 8).
8. **Live runtime bug caught:** `DEBUG=true` causes SQLAlchemy `echo=True` to emit **~136 KB** on a single `ensure_chunks_persisted` `pg_insert` of 206 chunks (3,914 bind parameters), which blocked a piped `stdout` and froze the uvicorn event loop in testing.

---

## Snapshot Metrics (Measured Live `2026-12-24`)

| Metric | Result | Exit Code |
|---|---|---|
| Backend `pytest` (`urbansense_test`, 25 files) | **`151 passed, 1 skipped`** (PostGIS skip) | `0` |
| Edge `pytest` (all 11 files) | **`100 passed, 2 failed`** (missing V2/V3 `.pt` files) | `1` |
| Frontend unit & contract tests (CI tsc+node cmd) | **`23 passed, 0 failed`** | `0` |
| Frontend Playwright Chromium E2E (`app.spec.ts`) | **`5 passed, 0 failed`** (`22.0s`) | `0` |
| Frontend `tsc --noEmit` / `next build` | `0` TS errors / **`22/22` routes built** | `0` / `0` |
| Frontend `eslint` (`npm run lint`) | **`16 problems (10 errors, 6 warnings)`** | `1` |
| Backend Ruff (`ci.yml` exact cmd) | **`499 errors`** (`343` autofixable) | `1` |
| Edge Ruff (`ci.yml` core rules) | **`All checks passed!`** | `0` |
| YAML syntax (6 config/workflow/data files) | **`6/6 valid`** | `0` |
| Live Next.js `:3000` route probe | **`18/18` routes HTTP `200`** | `0` |
| Live FastAPI `:8012` GET probe | **`100%` HTTP `200` (`3.4–68.1 ms`)** | `0` |
| Live unauth mutation/private guards | **`10/10` HTTP `401`** | `0` |
| Live `GET /data/evidence/*.jpg` unauth | **`200 OK` (83,256 bytes — security gap)** | — |
| Live Edge MPS (`yolov8n.pt`, 10 frames) | **`94` real dets, `21.7 ms` warm (`46.2 FPS`)** | `0` |
| SIH26124 Compliance (strict count, 22 reqs) | `6` VERIFIED (`27.3%`), `10` PARTIAL, `3` BLOCKED, `3` NOT IMPL | — |
| SIH26124 Compliance (real HW + defect model) | **`0 / 22` (`0.0%`)** | — |
| SIH26124 Weighted Software Score | **`11.75 / 22` (`53.4%`)** | — |

---

## Immediate Top Priorities

1. **P0 — Exclude raw datasets in `.dockerignore`** (`data/rdd2022_*`, `data/rad_dataset/`) to stop 14.8 GB COPY bloat.
2. **P0 — Fix CI lint failures** (`ruff check app tests` + `npm run lint` 10 errors) so GitHub Actions turns green.
3. **P0 — Require authentication on `/data/evidence` & consider gating `GET /api/incidents`** (plates/pedestrians privacy).
4. **P0 — Decide & execute road-defect model strategy:** evaluate RDD2022 Exp B (`roi50`) + full-frame vs bottom-60% ROI / more epochs before promoting `models/road_damage.pt` (separate training approval required).
5. **P0 — Run `.github/workflows/postgis.yml`** on GitHub Actions (or Docker host) to verify real PostGIS migrations, GiST, and `ST_DWithin`.
6. **P1 — Fix `echo=settings.debug`** logging volume on bulk `pg_insert` and reconcile `edge/docker-entrypoint.sh` DEGRADED vs strict startup behavior.
7. **P1 — Reconcile PPT vs code** (`YOLOv8n` vs `YOLOv11`, blank Page 4 box, missing `Team ID`, `500m` vs `100m` chunking ADR, cabin overcrowding/illegal dumping scope).
