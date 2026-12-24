# 09 — INTEGRATION TEST & LIVE EXECUTION REPORT

- **Date:** `2026-12-24`
- **All executions respected strict non-destructive rules (no DB drops, no killing user processes).**

## 1. Live Service Startup Results

| Service | Port / Mode | Result | Evidence |
|---|---|---|---|
| PostgreSQL `16.16` | `127.0.0.1:5432` | **UP (pre-existing)** | Accepting connections, 20 tables @ `a1b2c3d4e5f6`, **no PostGIS** |
| Frontend (`next dev v16.3.3`) | `*:3000` (pre-existing) | **UP — `18/18` routes `200`** | `/`, `/login`, `/map`, `/issues`, `/incidents`, `/traffic`, `/analytics`, `/fleet`, `/authorities`, `/live`, `/command-center`, `/verification`, `/consensus`, `/admin`, `/audit-logs`, `/settings`, `/system`, `/demo` |
| Backend (`uvicorn`, temp audit instance) | `127.0.0.1:8012` (`DEBUG=false`) | **UP — `100%` probes passed** | `/health`, `/openapi.json` (68 paths/73 ops), `/docs`, `/api/system/*`, `/api/dashboard/stats`, `/api/buses`, `/api/issues`, `/api/incidents`, `/api/traffic*`, `/api/analytics/*`, `/api/stream/*`, `/api/sensing/*`, `/api/authorities` all `200` (`3.4–68.1 ms`) |
| Backend (temp audit w/ `DEBUG=true` + piped stdout) | `127.0.0.1:8010/8011` | **HUNG on `/api/chunks/summary`** | Root cause proven: `echo=settings.debug` dumped 136 KB SQL (`pg_insert` 206 chunks), filling 64 KB macOS pipe buffer and blocking uvicorn's event loop! |
| Edge Inference (in-process MPS smoke) | `models/yolov8n.pt` on MP4 | **PASS (`DEGRADED` — no `road_damage.pt`)** | `94` dets / 10 frames, **`21.7 ms` warm (`46.2 FPS`)**, IoU tracker fallback, HSV road mask |
| Docker Compose Stack | N/A | **BLOCKED** | Docker CLI not installed on host |

## 2. End-to-End Flow Verification Matrix

| Flow | Verification Method | Result | Notes |
|---|---|---|---|
| **Real COCO MP4 → YOLO → ByteTrack/IoU → RoadMask → Evidence JPEG → Backend POST → DB → Chunk → WS** | `backend/tests/test_milestone2_real_ai_e2e.py` (inside `task-91`) | **PASS** | Uses real `models/yolov8n.pt` on `rad_pothole_dashcam.mp4` + `SIMULATED` GPS provenance |
| **Synthetic Defect MP4 → TemporalValidator → Queue → Backend → Issue Lifecycle → Multi-Bus Verify → Resolve** | `backend/tests/test_sprint_f01_camera_to_dashboard.py` (inside `task-91`) | **PASS** | Synthetic defect detections (NOT real `road_damage.pt`) |
| **Live Browser Login → RBAC → `/live` (no fake POST) → `/map` (XSS, Heatmap, 500m Chunks) → `/admin` (VIEWER blocked)** | `npm run test:e2e` (Playwright Chromium, isolated `:3002` + `:8002` + `urbansense_test`) | **`5/5` PASS (`22.0s`)** | Live verified `2026-12-24` |
| **Live `BUS-001` Edge Session (observed pre-existing `s005` run)** | Read-only query on `urbansense` | **ACTIVE** | Created `SESSION-BUS-001-1798104864-be6945`, `37` events, `36` incidents (`PEDESTRIAN_RISK`/`RASH_DRIVING`), `data/events_queue.json` (`75 KB`) |
| **Real Road-Defect (Pothole/Crack) Live Camera → GIS** | Blocked | **BLOCKED** | `models/road_damage.pt` intentionally absent/unpromoted |
| **Physical Bus Camera + Hardware NMEA GPS + 4G/5G Upload** | Blocked | **BLOCKED** | No physical bus hardware attached |
| **PostGIS `ST_DWithin` / GiST End-to-End** | Blocked | **BLOCKED** | Homebrew PG `16.16` lacks PostGIS; `postgis.yml` not yet executed |

## 3. Temporary Process Cleanup

- Both temporary audit uvicorn processes (`:8010`, `:8011`, `:8012`) were cleanly terminated inside `finally:` blocks.
- Temporary frontend `.test-build/` directory created during CI-command unit tests was deleted immediately.
- Pre-existing `:3000` `next dev`, `:5432` PostgreSQL, and `s005` data were left completely untouched.
