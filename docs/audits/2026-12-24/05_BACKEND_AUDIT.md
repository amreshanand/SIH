# 05 — BACKEND AUDIT

- **Framework:** FastAPI `0.168.3`, Pydantic v2 (`2.14.4`), SQLAlchemy `2.1.10` (`asyncpg` + `psycopg2-binary`), PyJWT `2.15.1`, native `bcrypt` `5.1.0`
- **Routes Verified (AST + OpenAPI):** **68 OpenAPI paths / 73 HTTP operations** + **4 WebSocket channels** = **77 total endpoints** (`20` router files under `backend/app/api/` + `health.py` + `websocket/handlers.py`).

## Verification Executed (`2026-12-24`)

- **Backend `pytest` (isolated `urbansense_test`):** **`151 passed, 1 skipped`** in `56s` (`exit 0`). Skip: `test_p1_04_postgis_and_chunks.py:101` (`PostGIS extension unavailable`).
- **Live HTTP probe (`:8012`, `DEBUG=false`):** All probed endpoints (`health`, `openapi.json`, `docs`, `system/*`, `dashboard/stats`, `buses`, `issues`, `incidents`, `traffic*`, `analytics/*`, `stream/*`, `sensing/*`, `authorities`) returned **`200`** in **`3.4–68.1 ms`**.
- **Unauthenticated mutation/private guard probe:** **`10/10` returned `401`** (`POST /events`, `POST /issues/{id}/assign`, `PATCH /issues/{id}`, `POST /chunks/{id}/dispatch`, `GET /admin/users`, `POST /demo/seed`, `POST /evidence`, `POST /verification`, `POST /incidents`, `GET /notifications`).
- **Security headers verified live:** `X-Request-ID`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `X-XSS-Protection: 1; mode=block`.
- **Ruff (`ci.yml` exact command `ruff check app tests --output-format=concise`):** **`499 errors`** (`343` autofixable, **exit `1`**) — **fails CI!**

## Auth & Access-Control Summary (75 Decorated Routes)

- **Protected Mutations:** All write routes use `require_admin`, `require_authority`, `require_edge_device` (`X-API-Key` non-browser only), or `edge_or_user` (rejects mixed headers and blocks `X-API-Key` from browser Origin/`Sec-Fetch-*` headers!).
- **WebSockets (`handlers.py`):** Query-string tokens unconditionally rejected; supports header auth (non-browser) or explicit **first-frame JSON `{type: "auth", token}`** with `5.0s` timeout and `WS_1008_POLICY_VIOLATION` close.
- **Evidence Upload (`backend/app/api/evidence.py`):** Strong validation — extension allowlist (`.jpg/.jpeg/.webp`), traversal check, MIME check, magic bytes, Pillow `verify()`, configurable byte cap (`10 MB`).
- **Public Read Exposure (Audit Finding):** `GET /api/incidents`, `GET /api/incidents/{id}`, `GET /api/events`, `GET /api/issues`, `GET /api/buses`, `GET /api/authorities`, `GET /api/analytics/*`, `GET /api/chunks/*`, `GET /api/traffic/*`, and **`/data/evidence/*` StaticFiles** are all unauthenticated!

## Key Backend Findings

1. **`echo=settings.debug` bulk-insert stdout flood (`database/session.py:12`):** `ensure_chunks_persisted()` emits a ~136 KB SQLAlchemy echo line (3,914 bind params for 206 chunks), blocking piped stdout and freezing the uvicorn event loop when stdout is not drained.
2. **Unauthenticated `/data/evidence` (`backend/app/__init__.py:194`):** Verified live `GET /data/evidence/EVT-BUS-001-096074E8290A.jpg` → **`200` (83,256 bytes)** with no token.
3. **Unused duplicate packages in `backend/requirements.txt`:** `python-jose`, `passlib` (direct `bcrypt` used), `geoalchemy2` (0 imports; raw SQL used).
4. **Hardcoded LAN IP in default `cors_origins` (`config.py:92`):** `http://11.6.3.45:3000`.
5. **Working-tree fix verified:** `backend/app/services/traffic_service.py` no longer fabricates `DEFAULT_DISTRIBUTION` when an event carries no traffic telemetry (returns `None` honestly).
6. **Department routing gap:** `issue_service.py:52` has `ROAD_MAINTENANCE`, `DRAINAGE`, `TRAFFIC_INFRASTRUCTURE`, `TRAFFIC_POLICE` (no `SANITATION` or `ELECTRICAL`).
7. **Live `s005` DB activity observed:** `urbansense` currently holds `37` events, `36` incidents, `1` bus (`BUS-001`), `1` sensing session (`SESSION-BUS-001-1798104864-be6945`), and `0` `road_chunks` (lazily seeded on first GET `/api/chunks*`).
