# API Documentation

> **Purpose:** Verified overview of FastAPI REST endpoints, WebSocket channels, and authentication boundaries.  
> **Interactive OpenAPI Schema:** Start the backend and visit `http://localhost:8000/docs` or `GET /openapi.json` (**68 OpenAPI paths / 73 HTTP operations + 4 WebSocket channels = 77 total**).  
> **Last Verified:** `2026-12-24` (AST scan + live `:8012` HTTP probe)

## 1. Authentication Model (`backend/app/api/deps.py`)
| Actor | Mechanism | Restrictions |
|---|---|---|
| **Human Users** (`ADMIN`, `AUTHORITY`, `VIEWER`) | `Authorization: Bearer <HS256 JWT>` | Issued by `POST /api/auth/login` (`access_token_expire_minutes`, default `1440`). `VIEWER` cannot mutate. |
| **Edge Devices** (per bus) | `X-API-Key: <EDGE_API_KEY>` | Non-browser only (`Origin` / `Sec-Fetch-*` blocked with `403`). Constant-time `hmac.compare_digest`. |
| **Mixed headers** | Both JWT and `X-API-Key` | Rejected with `401`. |

## 2. REST Endpoint Groups (Prefix `/api` unless noted)
| Group / Router | Auth Level | Key Endpoints |
|---|---|---|
| Root & System (`__init__.py`, `health.py`) | Public | `GET /health`, `GET /`, `GET /api/system/health`, `/api/system/spatial`, `/api/system/models` |
| Auth (`auth.py`) | Public (rate-limited) | `POST /api/auth/login`, `POST /api/auth/register` |
| Admin (`admin.py`) | `ADMIN` | `GET/POST /api/admin/users`, `PATCH /api/admin/users/{id}/role`, `GET /api/admin/audit-logs` |
| Demo (`demo.py`) | `ADMIN` (gated by `DEMO_MODE`) | `POST /api/demo/seed`, `/reset`, `/sih`, etc. |
| Events (`events.py`) | Write: `edge_or_user` · Read: Public | `POST /api/events` (idempotent on `event_id`), `GET /api/events`, `GET /api/events/{id}` |
| Evidence (`evidence.py`) | Upload: `require_edge_device` | `POST /api/evidence` (multipart `.jpg/.jpeg/.webp`, magic bytes + Pillow `verify()`, `10 MB` cap). **Note:** Static `GET /data/evidence/*` is currently unauthenticated (`AUD-004`). |
| Issues (`issues.py`) | Write: `AUTHORITY+` · Read: Public | `GET /api/issues`, `/{id}`, `/{id}/timeline`, `/{id}/resolution-history`, `PATCH /{id}`, `POST /{id}/assign`, `POST /{id}/classification-review` |
| Road Chunks (`chunks.py`) | Write: `AUTHORITY+` · Read: Public | `GET /api/chunks`, `/summary`, `/{chunk_id}`, `/{chunk_id}/manifest`, `POST /{chunk_id}/dispatch` |
| Incidents (`incidents.py`) | Write: `edge_or_user` · Read: **Public (warn `AUD-006`)** | `POST /api/incidents`, `GET /api/incidents`, `GET /api/incidents/{id}` |
| Buses & Routes (`buses.py`) | Admin create · Telemetry `edge_or_user` · Read Public | `GET/POST /api/buses`, `/locations`, `/{id}`, `/{id}/location`, `/{id}/cameras`, `POST /{id}/telemetry`, `GET /api/buses/routes/all`, `POST /api/buses/routes` |
| Verification (`verification.py`) | Write: `edge_or_user` · Read: Public | `POST /api/verification` (3 `CLEAR` → resolve, 2 `DETECTED` → reopen), `GET /api/verification/issue/{issue_id}` |
| Traffic (`traffic.py`) | Public read | `GET /api/traffic`, `GET /api/traffic/heatmap` |
| Analytics (`analytics.py`) | Public read | `GET /api/analytics/{insights,road-health,route-performance,od-matrix,route-delays,infrastructure,defect-trends,classification-summary}` |
| Dashboard & Authorities | Public read | `GET /api/dashboard/stats`, `GET /api/authorities` |
| Notifications (`notifications.py`) | `require_auth` (IDOR-isolated) | `GET /api/notifications`, `PATCH /{id}/read`, `POST /read-all` |
| Sensing Sessions (`sensing.py`) | Write: `require_edge_device` · Read: Public | `POST /api/sensing/sessions/{start,{id}/update,{id}/close}`, `GET /sessions/active`, `GET /sessions` |
| Streaming (`streaming.py`) | `/camera`: `AUTHORITY+` · Status Public | `GET /api/stream/camera`, `/status`, `/fleet` |

## 3. WebSocket Channels (`backend/app/websocket/handlers.py`)
- `/api/ws/events`, `/api/ws/camera/{camera_id}`, `/api/ws/buses`, `/api/ws/notifications`
- **Auth:** Query-string tokens unconditionally rejected (`1008`). Browser clients send first-frame JSON `{ "type": "auth", "token": "<jwt>" }` within `5.0s`; server replies `{ "type": "auth_ok", "role": "..." }`.

## 4. Security Response Headers (Verified Live)
`X-Request-ID`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `X-XSS-Protection: 1; mode=block`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`.
