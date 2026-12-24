# Pending Tasks

> **Purpose:** Prioritized task queue for incoming developers and AI agents (`2026-12-24`).  
> **Full Acceptance Criteria:** [`../audits/2026-12-24/13_PRIORITIZED_IMPLEMENTATION_ROADMAP.md`](../audits/2026-12-24/13_PRIORITIZED_IMPLEMENTATION_ROADMAP.md)  
> **Rule:** Do not mark a task complete without executing its verification command.

| ID | Priority | Description | Module(s) | Status | Dependencies | Verification Method |
|---|---|---|---|---|---|---|
| `IMP-01` | **P0** | Exclude `data/rdd2022_*/`, `data/rad_dataset/`, `data/evidence/*.jpg` in `.dockerignore` | `.dockerignore` | `NOT STARTED` | None | Inspect `.dockerignore` + dry context listing |
| `IMP-02` | **P0** | Fix Backend Ruff (`499` err) & Frontend ESLint (`10` err) | `backend/`, `frontend/` | `NOT STARTED` | None | Exact `ci.yml` Ruff & `npm run lint` exit `0` |
| `IMP-03` | **P0** | Authenticate `/data/evidence` & gate `GET /api/incidents` | `backend/app/`, `frontend/lib/api.ts` | `NOT STARTED` | None | Unauth `curl` `401` + Playwright test #2 |
| `IMP-04` | **P0** | Commit & execute `.github/workflows/postgis.yml` on GitHub Actions | `.github/workflows/postgis.yml` | `BLOCKED` | Push to GitHub | Green Actions run, `live_postgis` NOT skipped |
| `IMP-05` | **P0** | Advance `RDD2022` road-defect model to `mAP@50 >= 0.50` / promotion decision | `scripts/run_rdd2022_experiment.py`, `models/` | `BLOCKED` | **Explicit training approval** | Unified `720×720` eval JSON + MP4 check |
| `IMP-06` | P1 | Replace `echo=settings.debug` w/ `SQL_ECHO=false`, seed chunks outside GET, clean missing-weight log | `backend/app/database/session.py`, `road_chunking_service.py`, `yoloframe.py` | `NOT STARTED` | None | Piped `DEBUG=true` uvicorn test |
| `IMP-07` | P1 | Calibrate pedestrian-risk & rash-driving heuristics and cooldowns | `edge/main.py` | `NOT STARTED` | None | Replay `rad_pothole_dashcam.mp4` (`<=3`/min) |
| `IMP-08` | P1 | Reconcile PPT (`YOLOv8n`, `Team ID`, Slide 4 box, cabin crowd/dumping) & `500m` ADR | `doc/*.pptx`, `docs/decisions/` | `NOT STARTED` | Team sign-off | Visual PDF check |
| `IMP-09` | P1 | Remove full `.env` mount from `edge`, add `ALLOW_DEGRADED_EDGE`, plan Render evidence storage | `docker-compose.yml`, `edge/docker-entrypoint.sh`, `render.yaml` | `NOT STARTED` | Cloud creds (Render) | Static check + Docker build |
| `IMP-10` | P1 | Add plate bbox detector + enable PaddleOCR eval | `edge/ocr/provider.py`, `edge/requirements-ml.txt` | `NOT STARTED` | Plate weights | Edge OCR test on sample plate crop |
| `IMP-11` | P2 | Gate/remove `Math.random()` ping button in `fleet/page.tsx` | `frontend/app/fleet/page.tsx` | `NOT STARTED` | None | `npm run lint` + Playwright |
| `IMP-12` | P2 | Waterlogging, missing divider, zebra crossing & broken sign detectors | `models/`, `edge/detection/` | `NOT STARTED` | Datasets | Eval JSON + Edge tests |
| `IMP-13` | P2 | Hit-and-run collision heuristic + pre/post clip buffer | `edge/main.py`, `edge/evidence/` | `NOT STARTED` | None | Edge unit + replay test |
| `IMP-14` | P2 | Install `byte_tracker` + concurrent multi-RTSP worker pool | `edge/tracking/`, `edge/camera/` | `NOT STARTED` | None | Multi-stream bench test |
| `IMP-15` | P2 | School-zone geofencing for vulnerable pedestrian alerts | `backend/app/services/`, `edge/` | `NOT STARTED` | Geofence data | Backend/Edge tests |
| `IMP-16` | P2 | Migrate JWT from `localStorage` to `HttpOnly` cookie (`BUG-008`) | `backend/app/api/auth.py`, `frontend/lib/api.ts` | `NOT STARTED` | None | Auth + Playwright E2E |
| `IMP-17` | P2 | Replace global `torch.load(weights_only=False)` monkeypatch | `edge/inference/yoloframe.py` | `NOT STARTED` | None | Edge MPS load test |
| `IMP-18` | P2 | Add `pytest.mark.skipif` on missing V2/V3 `.pt` tests | `edge/tests/test_classification_v{2,3}.py` | `NOT STARTED` | None | `.venv/bin/pytest edge/tests/` exit `0` |
| `IMP-19` | P3 | Prune unused deps, add `npm test` script, remove LAN IP CORS default, fix Alembic warning | Root/backend/frontend configs | `NOT STARTED` | None | Re-run test suites |
| `IMP-20` | P3 | GTFS route-delay baselines & trip-level OD aggregation | `backend/app/services/analytics` | `NOT STARTED` | GTFS feed | `test_analytics.py` |
| `IMP-21` | P3 | Optional SMTP / FCM authority notification delivery | `backend/app/services/notification_service.py` | `NOT STARTED` | Credentials | Integration test |
| `IMP-22` | P3 | Parameterize UI `"500m"` strings & add `data-scroll-behavior="smooth"` | `frontend/app/` | `NOT STARTED` | None | Playwright + `next build` |
