# 13 — PRIORITIZED IMPLEMENTATION ROADMAP

- **Guiding Principle:** Fix blockers and truthfulness/security gaps FIRST, preserve existing architecture, obtain explicit approval before any GPU training or major refactors.
- **Note:** All effort estimates are rough engineering estimates (not guarantees).

## P0 — Critical (Fix Immediately Before Demo / CI Merge)

| Task ID | Description | SIH Req | Affected Files | Dependencies | Acceptance Criteria | Verification | Est. Effort |
|---|---|---|---|---|---|---|---|
| **`IMP-01`** | Exclude raw ML datasets (`data/rdd2022_*`, `data/rad_dataset/`, `data/evidence/*.jpg`) in `.dockerignore` | `OR-02` | `.dockerignore` | None | Docker build context excludes `~14.8 GB` datasets | Check excluded list w/ dry tar/manifest script | `15 min` |
| **`IMP-02`** | Fix **Backend Ruff (`499` errors)** and **Frontend ESLint (`10` errors)** so GitHub Actions CI passes | Quality | `backend/{app,tests}`, `frontend/{app,components}` | None | `ruff check app tests` exit `0` AND `npm run lint` exit `0` | Run exact `ci.yml` commands locally + push | `2–4 hrs` |
| **`IMP-03`** | Protect `/data/evidence` behind authenticated route (JWT or signed short-lived token) & gate `GET /api/incidents` | `OR-15` | `backend/app/__init__.py`, `api/evidence.py`, `api/incidents.py`, `frontend/lib/api.ts` | None | Unauth `GET /data/evidence/*.jpg` returns `401`; logged-in UI renders thumbnails | `curl` `401` + Playwright test #2 | `3–5 hrs` |
| **`IMP-04`** | **Commit & run `.github/workflows/postgis.yml`** on GitHub Actions to verify live PostGIS runtime | `OR-17` | `.github/workflows/postgis.yml`, `alembic/` | Push branch | All steps green, `live_postgis` NOT skipped | GitHub Actions run URL | `30 min` |
| **`IMP-05`** | **Road-defect model decision & training (APPROVAL REQUIRED):** Evaluate RDD2022 Exp B (`roi50`) + full-frame vs bottom-60% ROI / more epochs / multi-country RDD2022 to cross `mAP@50 >= 0.50` before promoting `models/road_damage.pt` | `OR-03`, `OR-04` | `scripts/run_rdd2022_experiment.py`, `models/road_damage.pt` | **Explicit user training approval** | Held-out test `mAP@50 >= 0.50` + visual MP4 check + ROI `y_offset` integration in Edge | Unified `720×720` eval JSON + M2-style defect E2E | `4–12 hrs` *(mostly GPU)* |

## P1 — High (Core SIH Demo & Reliability)

| Task ID | Description | SIH Req | Affected Files | Dependencies | Acceptance Criteria | Verification | Est. Effort |
|---|---|---|---|---|---|---|---|
| **`IMP-06`** | Fix `echo=settings.debug` (`SQL_ECHO` flag default `False`) + move 206-chunk seed out of GET handler + clean `road_damage.pt` missing log | `OR-17` | `backend/app/database/session.py`, `road_chunking_service.py`, `edge/inference/yoloframe.py` | None | `GET /api/chunks/summary` works cleanly with `DEBUG=true` & piped stdout; no scary traceback | Live uvicorn pipe test | `1–2 hrs` |
| **`IMP-07`** | **Calibrate pedestrian-risk & rash-driving heuristics** + tune cooldown (prevent 36 alerts in 30s!) | `OR-11`, `OR-12` | `edge/main.py` | None | Reasonable alert rate on `rad_pothole_dashcam.mp4` (`<= 3` events/min) | Replay MP4 w/ Edge tests | `2–4 hrs` |
| **`IMP-08`** | **Reconcile PPT & Tracker:** fix Slide 4 blank Mitigation box, add `Team ID`, change `YOLOv11 → YOLOv8n`, clarify `500m` official chunking, scope cabin crowd / illegal dumping honestly | PPT | `doc/SIHPresentation_*.pptx`, `project-tracker/ARCHITECTURE_DECISIONS.md` | Team decision on `Team ID` & `500m` | Zero unbacked PPT claims | Visual PDF check | `1–2 hrs` |
| **`IMP-09`** | **Least-privilege Edge Compose & Render persistence:** stop mounting `.env` into `edge`, add `ALLOW_DEGRADED_EDGE` flag, configure S3/R2 evidence storage or persistent disk in Render | `OR-02`, `OR-15` | `docker-compose.yml`, `edge/docker-entrypoint.sh`, `render.yaml` | Cloud creds (for Render) | Edge receives only edge keys; survives redeploy w/ evidence intact | Static audit + Docker build on Docker host | `2–3 hrs` |
| **`IMP-10`** | **Add plate bbox detector + enable PaddleOCR** on vehicle crops w/ Indian plate regex & confidence | `OR-14` | `edge/ocr/provider.py`, `edge/requirements-ml.txt`, `.env` | Plate model weights | Reads sample plate crop with confidence score & attaches to incident | Edge OCR unit + sample image test | `4–8 hrs` |

## P2 — Medium (Closing Remaining SIH Gaps)

| Task ID | Description | SIH Req | Affected Files | Est. Effort |
|---|---|---|---|---|
| **`IMP-11`** | Remove/gate `Math.random()` telemetry ping in `frontend/app/fleet/page.tsx:139-142` | Truthfulness | `frontend/app/fleet/page.tsx` | `30 min` |
| **`IMP-12`** | Acquire/train **waterlogging**, **missing divider**, **zebra crossing**, and **broken signboard** detectors | `OR-05..08` | `models/training/`, `edge/detection/` | `2–4 wks` |
| **`IMP-13`** | Implement **hit-and-run** collision/fleeing heuristic + 10s pre/post MP4 evidence ring buffer | `OR-13` | `edge/main.py`, `edge/evidence/` | `1–2 wks` |
| **`IMP-14`** | Install `byte_tracker` (or Ultralytics native ByteTrack) & benchmark multi-camera concurrent RTSP workers | `OR-01`, `OR-14` | `edge/tracking/`, `edge/camera/` | `3–5 days` |
| **`IMP-15`** | Add school-zone geofencing for vulnerable pedestrian alerts | `OR-11` | `backend/app/services/`, `edge/` | `2–3 days` |
| **`IMP-16`** | Migrate JWT storage from `localStorage` to `HttpOnly; SameSite=Lax; Secure` cookie (`BUG-008`) | Security | `backend/app/api/auth.py`, `frontend/lib/api.ts` | `1–2 days` |
| **`IMP-17`** | Replace `torch.load(weights_only=False)` global monkeypatch with safer allowlist / SHA-256 check | Security | `edge/inference/yoloframe.py` | `2–4 hrs` |
| **`IMP-18`** | Skip missing-weight V2/V3 Edge tests honestly (`pytest.mark.skipif`) so `edge/tests` exits `0` | QA | `edge/tests/test_classification_v2/v3.py` | `15 min` |

## P3 — Low (Polish & Production Maturity)

- **`IMP-19`** Prune unused packages (`react-leaflet`, `python-jose`, `passlib`, `geoalchemy2`), add `"test"` script in `frontend/package.json`, remove hardcoded LAN IP default in `cors_origins`, fix Alembic `path_separator` warning.
- **`IMP-20`** Integrate GTFS timetable baselines for route delay estimation (`OR-21`) and trip-level OD aggregation (`OR-20`).
- **`IMP-21`** Add optional SMTP/FCM authority notifications (`OR-22`).
- **`IMP-22`** Parameterize UI `"500m"` labels from API metadata and add `data-scroll-behavior="smooth"` to `<html>`.
