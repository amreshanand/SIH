# Phase A Report (`TASK-A01`, `TASK-A02`, `TASK-A03`) — Lint Cleanup, Contract Audit & Security Assessment

- **Project:** SINGULARITY — UrbanSense AI (`SIH26124`)
- **Date:** `2026-12-23`
- **Status:**
  - `TASK-A01` (Lint & Quality Cleanup): `PARTIALLY IMPLEMENTED` (Backend/tests/edge target rules `0` errors; legacy `scripts/` & repo-wide ESLint documented)
  - `TASK-A02` (API & DB Contract Audit): `DONE — TESTED`
  - `TASK-A03` (Security Completion Assessment): `PARTIAL / DEFERRED` (`BUG-008` cookie migration deferred with documented architecture plan)

---

## 1. `TASK-A01` — Quality & Lint Cleanup

- Resolved `F821` undefined forward-reference names in `backend/app/models/bus.py` & `backend/app/models/event.py` using `TYPE_CHECKING` imports (`Bus`, `Camera`, `Event`).
- Resolved `E712` boolean comparison in `backend/app/api/notifications.py` (`Notification.read.is_(False)`), unused variables/queries in `demo.py`, `issues.py`, `insights.py`, and cleaned `69` `F401`/`I001`/`W291`/`W293` diagnostics across `backend/app/`, `backend/tests/`, and `edge/`.
- **Verified Post-Edit:**
  - `.venv/bin/ruff check --select F401,F821,F841,E712,I001,W291,W293,F541 backend/app backend/tests edge/` -> **`All checks passed!` (`0` errors)**.
  - Python AST across repo -> **`213/213` `.py` files valid**.
  - **Open Legacy Debt:** `scripts/` still contains `83` non-runtime Ruff formatting/unused-import issues (`compile_rad_video.py`, `judge_demo.py`, `test_full_flow.py`), and `frontend/` `npm run lint` reports `52` pre-existing problems (`41` errors, `11` warnings, mainly `@typescript-eslint/no-explicit-any` and `react-hooks/set-state-in-effect` on `map/page.tsx` and untouched pages; all other edited TS/TSX files have `0` errors).

---

## 2. `TASK-A02` — API & Database Contract Alignment

Audited all `17` backend routers against `frontend/lib/api.ts` and `frontend/types/index.ts`, fixing every confirmed runtime/contract mismatch:
1. **`GET /api/traffic` (`backend/app/api/traffic.py`):** Added missing `"bus_speed": r.bus_speed` in serialized traffic records.
2. **`POST /api/admin/users` (`backend/app/api/admin.py` + `frontend/lib/api.ts`):** Added `department: Optional[str] = Field(default=None, max_length=100)` to `UserCreateRequest`, persisted it on creation, and wired `createUser()` in `frontend/lib/api.ts`.
3. **`GET /api/issues` (`backend/app/api/issues.py`):** Added `consensus_level` query filter with case normalization, batched `IssueEvent`/`Event.evidence_url` hydration so list responses return real `evidence_urls` thumbnails without N+1 queries.
4. **Type Alignment (`frontend/types/index.ts`):** Synchronized `Event`, `RoadChunk`, `Notification`, `SystemHealth`, `Insights`, `FleetBus`, `FleetStatus`, `StreamStatus`.

---

## 3. `TASK-A03` — Security Completion & `BUG-008` Cookie Assessment

- **Verified Intact Controls:** Browser `X-API-Key` removal & non-browser `require_edge_device` separation (`test_auth_security.py`), `require_authority`/`require_admin` RBAC + notification ownership IDOR checks, `DEMO_MODE` non-bypass in production (`test_production_auth_config.py`), authenticated `/api/ws/*` & Edge `:8001` MJPEG (`test_p1_05_websocket_security.py`), and DOM-safe Leaflet builders (`mapPopups.ts` + `sanitize.ts`).
- **Explicit Architectural Assessment (`BUG-008` `localStorage` -> `HttpOnly` JWT Cookie):**
  - Migrating JWTs out of `localStorage` safely across separate origins (`localhost:3000` ↔ `localhost:8000` and separate `.onrender.com` hostnames) requires `allow_credentials=True`, same-site/cross-site cookie attributes, CSRF double-submit or origin verification on state-changing routes, cookie clearing on `/api/auth/logout`, and keeping non-browser Edge `X-API-Key` & Swagger Bearer workflows intact.
  - Marked `BUG-008` JWT cookie migration **DEFERRED** to avoid introducing a fragile partial cookie implementation.

**Verification:** `backend/tests/test_sprint_phase_a_b_contracts.py` (`4/4 PASSED`), `backend/tests/` (`144 passed, 1 skipped`), `npx tsc --noEmit` (`0` errors).
