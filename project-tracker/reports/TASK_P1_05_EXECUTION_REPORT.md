# TASK-P1-05 EXECUTION REPORT — WebSocket Security, Edge MJPEG Hardening & Frontend Sync

- **Task ID:** `TASK-P1-05`
- **Project:** SINGULARITY — UrbanSense AI (SIH26124)
- **Date:** `2026-12-22`
- **Branch / Base Commit:** `main @ 8ed7324` (with uncommitted workspace changes preserved)
- **Overall Status:** **CORE WS / MJPEG SECURITY, CONNECTION RELIABILITY & FRONTEND SYNC VERIFIED (`DONE — TESTED` on unit, HTTP/ASGI, and Postgres integration suites; live browser Playwright UI & live bus camera streaming remain pending; `BUG-020` and `HttpOnly` JWT migration deferred outside this task)**

---

## 1. Files Inspected

- Backend WebSocket & app lifecycle: `backend/app/websocket/handlers.py`, `backend/app/websocket/manager.py`, `backend/app/__init__.py`, `backend/app/api/deps.py`, `backend/app/core/config.py`, `backend/app/services/notification_service.py`
- Backend producers & streaming: `backend/app/api/events.py`, `backend/app/api/verification.py`, `backend/app/services/verification_service.py`, `backend/app/api/demo.py`, `backend/app/api/streaming.py`
- Edge streaming & config: `edge/streaming/server.py`, `edge/config/settings.py`, `edge/main.py`
- Frontend WS & pages: `frontend/hooks/useWebSocket.ts`, `frontend/lib/api.ts`, `frontend/app/page.tsx`, `frontend/app/live/page.tsx`, `frontend/app/command-center/page.tsx`, `frontend/app/issues/page.tsx`, `frontend/components/layout/NotificationBell.tsx`

---

## 2. Bugs Confirmed (`BUG-016`, `BUG-021`)

1. **`BUG-016` (HIGH — Real-Time / Security):**
   - All 4 WebSocket endpoints (`/api/ws/events`, `/api/ws/camera/{camera_id}`, `/api/ws/buses`, `/api/ws/notifications`) accepted anonymous connections with zero credential verification and no role/user channel scoping.
   - `ConnectionManager.broadcast()` iterated shared `active_connections[channel]` lists across `await` calls without an `asyncio.Lock`, risking concurrent mutation errors, dead-socket exceptions, empty channel key leaks, and unclosed sockets on shutdown.
   - `POST /api/events` appended a duplicate `issue_updated` broadcast even when `issue_service.py` already queued it; `POST /api/verification` broadcasted even when verification returned `status == "deduplicated"`.
   - `GET /api/stream/camera` had no authentication dependency.
   - Edge `:8001` MJPEG server (`edge/streaming/server.py`) served streams unauthenticated with `Access-Control-Allow-Origin: *` and lacked an explicit `threading.Event` shutdown loop signal.
2. **`BUG-021` (MEDIUM — Frontend Synchronization):**
   - `frontend/hooks/useWebSocket.ts` forced `state = "live"` whenever its HTTP fallback timer succeeded, even while WebSocket was disconnected.
   - Fallback polling always called `/api/events` regardless of channel (`buses`, `notifications`, `events`) and ignored reconnect deduplication / `1008` policy halts.
   - `frontend/app/page.tsx` tied KPI stats refreshes to `[messages.length, refreshStats]`, freezing updates once the capped `MAX_MESSAGES = 100` array filled up.

---

## 3. Files Created / Modified

| Scope | File | Change Summary |
|---|---|---|
| Backend WS | `backend/app/websocket/manager.py` | Added `asyncio.Lock`, `register()`, deduplicated active socket lists, safe shallow-copy `broadcast()`, dead-socket & empty-channel pruning, `close_all(code=1001)` |
| Backend WS | `backend/app/websocket/handlers.py` | Added `_authenticate_websocket()` rejecting query tokens (`1008`), validating header or first-frame JSON `{"type":"auth","token"}` within `5.0s` via short-lived `NullPool` DB engine; enforced `VIEWER` denial + non-browser Edge `X-API-Key` isolation on `/ws/camera/{id}` and per-user channel `notifications:{user.id}` on `/ws/notifications` |
| Backend App | `backend/app/__init__.py` | Added `await ws_manager.close_all()` in `lifespan` shutdown |
| Backend Services / API | `backend/app/services/notification_service.py` | Scoped broadcast to `f"notifications:{notif.user_id}"` with `"id"` & `"user_id"` |
| Backend API | `backend/app/api/events.py` | Removed duplicate `issue_updated` append; deduplicated queued WS messages by `(channel, type, entity_id)` |
| Backend API | `backend/app/api/verification.py` | Moved WS broadcast after `if result.get("status") == "deduplicated":` early return |
| Backend API | `backend/app/api/demo.py` | Scoped demo step `NOTIFICATION` broadcast to `f"notifications:{ctx.authority.id}"` |
| Backend API | `backend/app/api/streaming.py` | Guarded `GET /api/stream/camera` with `Depends(require_authority)` |
| Edge Config & Stream | `edge/config/settings.py`, `edge/streaming/server.py`, `edge/main.py` | Added `secret_key` & `cors_origins` settings; rejected query credentials (`400`); validated HS256 `Authorization: Bearer` (`ADMIN`/`AUTHORITY`) or non-browser `X-API-Key`; enforced origin allowlist instead of `*`; added `threading.Event` `_stop_event` shutdown |
| Frontend WS & Home | `frontend/lib/wsClientController.ts` *(new)*, `frontend/hooks/useWebSocket.ts`, `frontend/app/page.tsx` | Extracted `createWSClientController` (first-frame auth JSON, `1008` retry halt until `"auth-changed"`, exponential backoff, honest `"reconnecting"`/`"offline"` during polling, channel-specific pollers, sliding dedup, `messageSeq`, network online/offline listeners, `dispose()`); wired `useWebSocket` with DOM adapter (`last_updated`); switched `app/page.tsx` to `[messageSeq, refreshStats]` |
| Tests | `backend/tests/test_p1_05_websocket_security.py` *(new)*, `edge/tests/test_p1_05_mjpeg_security.py` *(new)*, `frontend/tests/wsSync.test.ts` *(new)* | Added automated ASGI WS/DB tests, live Edge MJPEG HTTP tests, and Node TS WS sync controller regression tests |
| Trackers | `project-tracker/*.md`, `project-tracker/reports/TASK_P1_05_EXECUTION_REPORT.md` *(new)* | Updated tracker metrics, bug/API/QA rows, release readiness, roadmap, and changelog |

---

## 4. Exact Implementation Highlights

1. **No URL Query Credentials:** Both FastAPI WS handlers (`1008`) and Edge `:8001` MJPEG (`400`) explicitly reject `?token=` / `?api_key=` / `?access_token=`. Browser WebSockets authenticate via first-frame JSON `{"type":"auth","token"}` after accept (preserving header support for non-browser CLI/tests), never putting JWTs into URLs or server access logs.
2. **Browser JWT vs Edge Device Key Separation:** Edge `X-API-Key` is accepted only without a browser `Origin` header (`_is_browser_context()`), never grants human/authority WS channels (`/events`, `/buses`, `/notifications`), and cannot override a Bearer JWT.
3. **Honest Degraded States:** `wsClientController` keeps `state` as `"reconnecting"` or `"offline"` during HTTP fallback polling and resets stale timeouts safely, while continuing KPI stats updates via `messageSeq` after the 100-message ring buffer fills.

---

## 5. Tests Executed & Exact Results

*All reported test counts were executed strictly after the final code edit.*

| Suite / Command | Scope & Mode | Result |
|---|---|---|
| `.venv/bin/pytest backend/tests/ -v` | Full backend suite against PostgreSQL 16.16 `urbansense_test` (includes new `test_p1_05_websocket_security.py` `7/7`, `test_websocket.py` `3/3`, `test_verification.py` `5/5`, `test_event_ingestion.py` `7/7`) | **138 passed, 1 skipped** *(skipped: `test_live_postgis_columns_srid_gist_proximity_and_distance` — PostGIS binaries absent on PG 16.16)* |
| `.venv/bin/pytest edge/tests/test_p1_05_mjpeg_security.py edge/tests/test_p1_03_gps_and_ids.py edge/tests/test_evidence_upload_p1_02.py edge/tests/test_temporal_tracking_p0_05.py edge/tests/test_events.py edge/tests/test_edge_hardening.py -v` | Full non-ML Edge suite (real local `ThreadingHTTPServer` MJPEG checks w/ fake JPEG frame + Edge unit tests) | **51 passed, 0 failed** (`test_p1_05_mjpeg_security.py`: `1 passed`) |
| `cd frontend && npx tsc --noEmit && npx eslint lib/wsClientController.ts hooks/useWebSocket.ts app/page.tsx tests/wsSync.test.ts && npx tsc --module commonjs ... tests/*.test.ts && node --test .test-build/tests/*.test.js && npm run build` | Frontend TS check, targeted ESLint, all 4 frontend unit/DOM test suites (`liveFeed`, `mapSecurity`, `evidenceUrl`, `wsSync`), and Next.js production build | `tsc`: **0 errors**; targeted `eslint`: **0 errors** (`1` pre-existing unused-var warning on `app/page.tsx:182`); `node --test`: **17 passed, 0 failed** (`wsSync.test.ts`: `5/5`); `next build`: **22/22 routes built** |
| `.venv/bin/python -c "import ast..."` | Repo-wide Python syntax AST validation (excluding `.venv`, `node_modules`, `.next`) | **210 / 210 `.py` files valid** |
| `.venv/bin/ruff check backend/app/websocket/{manager,handlers}.py backend/app/api/streaming.py backend/app/services/notification_service.py backend/tests/test_p1_05_websocket_security.py edge/streaming/server.py edge/tests/test_p1_05_mjpeg_security.py` | Ruff lint check on touched Python files | **Exit 1 (`39` findings)** — includes pre-existing rules in `streaming.py`/`notification_service.py` (e.g., `UP017`, `B008`, `I001`) plus style/formatting items (`SIM117`, `UP045`, `S110`/`BLE001`) in touched/new files |

---

## 6. Tests Blocked or Not Run (Honest Distinction)

- **Blocked:** `edge/tests/test_classification_v2.py`, `test_classification_v3.py`, `test_classification_v4.py` (`torch` / `.pt` weights absent); `test_live_postgis_columns_srid_gist_proximity_and_distance` (PG 16.16 lacks `postgis` binaries); Docker build/runtime checks (Docker CLI not installed).
- **Not Run:** Live Playwright browser E2E (`QA-FE-05` — no Playwright config/specs exist yet), live physical bus camera/RTSP/phone stream through Edge MJPEG -> browser UI.
- **Unit/Mocked vs Integration:** `wsSync.test.ts` uses an injected `SocketLike` mock and synthetic timers/fetch pollers; `test_p1_05_mjpeg_security.py` exercises a real local TCP HTTP server serving 1-frame JPEG bytes without physical camera hardware; `test_p1_05_websocket_security.py` exercises real FastAPI ASGI TestClient + PostgreSQL 16 `urbansense_test`.

---

## 7. Remaining Security Risks & Deferred Items

1. **`localStorage` JWT Storage (`BUG-008` partial):** Deferred intentionally — migrating safely to `HttpOnly; SameSite; Secure` cookies requires backend CSRF tokens, `allow_credentials=True`, refresh/logout cookie endpoints, and coordinated frontend middleware.
2. **Public/Mocked Read Routes:** `GET /api/stream/status` (`math.sin`) and `GET /api/stream/fleet` (`DEMO_FLEET` fallback) remain unauthenticated/synthetic under `FE-BACK-002` (`API-STR-02..03`); public GET catalog endpoints remain intentionally read-open until tenant auth scoping is requested.
3. **`BUG-020` (`/map` zoom dependency, `/issues` `DETECTED`/`CONFIRMED` filter tabs & thumbnails):** Left untouched outside TASK-P1-05 WS/MJPEG/Sync scope and remains `OPEN`.
4. **Repository Lint Backlog (`BUG-019`):** Pre-existing ESLint (`31` problems) and Ruff issues remain deferred to `TASK-P1-06`.

---

## 8. Updated Feature, Bug & Progress Snapshot

- **Features Updated (`FEATURE_IMPLEMENTATION_TRACKER.md`):** `FE-FRONT-018` (`40% -> 90% DONE — TESTED`), `FE-BACK-019` (`40% -> 90% DONE — TESTED`), `FE-EDGE-020` (`40% -> 90% DONE — TESTED`).
- **Bugs Updated (`BUG_AND_ISSUE_TRACKER.md`):** `BUG-016` -> `FIXED & VERIFIED (UNIT / INTEGRATION; LIVE CAM & PLAYWRIGHT PENDING)`; `BUG-021` -> `FIXED & VERIFIED (UNIT / BUILD; PLAYWRIGHT UI PENDING)`.
- **Updated Weighted Engineering Score (`113` tracked items):** **`57.30 / 113 = 50.7%`** *(up from `49.4%`)*.
- **Updated Official SIH26124 Completion (`22` official requirements):** **`0 / 22 (0.0%)`** *(unchanged — weights, live PostGIS runtime, and live hardware E2E verification remain pending)*.
