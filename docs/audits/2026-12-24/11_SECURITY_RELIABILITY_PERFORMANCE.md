# 11 — SECURITY, RELIABILITY & PERFORMANCE AUDIT

- **Date:** `2026-12-24`
- **No secrets, passwords, tokens, or API keys are printed in this report.**

## 1. Security Audit

| Check | Status | Evidence |
|---|---|---|
| Hardcoded secrets / key patterns scan | **PASS** | `0` matches for `sk-*`, `AKIA*`, `BEGIN * PRIVATE KEY`, `ghp_*` in source; `.env` has strong 64-char non-default `SECRET_KEY`, `EDGE_API_KEY`, `BACKEND_API_KEY`. |
| Unauthenticated mutation/private endpoint guards | **PASS** | **`10/10` live `401`** (`POST /events`, `POST /evidence`, `POST /issues/{id}/assign`, `PATCH /issues/{id}`, `POST /chunks/{id}/dispatch`, `GET /admin/users`, `POST /demo/seed`, `POST /verification`, `POST /incidents`, `GET /notifications`). |
| Edge vs User credential isolation | **PASS** | `require_edge_device` rejects JWTs and browser Origin/`Sec-Fetch-*` headers; `edge_or_user` rejects mixed headers; constant-time `hmac.compare_digest`. |
| Password hashing | **PASS** | Direct `bcrypt` (`backend/app/core/security.py`), silent 72-byte truncation (standard bcrypt behavior — note `admin.py` allows `max_length=256`). |
| WebSocket authentication | **PASS** | Query-string creds unconditionally rejected; first-frame JSON auth w/ 5s timeout & `WS_1008_POLICY_VIOLATION`. |
| Upload validation (`POST /api/evidence`) | **PASS** | Extension allowlist, traversal guard, MIME check, magic bytes, Pillow `verify()`, `10 MB` cap. |
| SQL injection | **PASS** | `0` unsafe `text(f"...")` found; `sync_geog_point()` strictly allowlisted by `_ALLOWED_SPATIAL_TABLES` frozenset. |
| Frontend XSS (Leaflet popups) | **PASS** | `mapPopups.ts` + `sanitize.ts` keep payloads in `textContent`; verified by unit tests & Playwright test #3. |
| Security HTTP headers | **PASS** | Live verified: `X-Request-ID`, `nosniff`, `DENY`, `no-store`, `no-referrer`, `X-XSS-Protection`. |
| **Unauthenticated `/data/evidence/*` static mount** | **FAIL (P0)** | Verified live: `GET /data/evidence/EVT-BUS-001-096074E8290A.jpg` → **`200` (83,256 bytes)** with **no auth**. May expose plates/faces! |
| **Public read access to `GET /api/incidents`** | **WARN (P1)** | Returns safety incidents (including `plate_text` / GPS / timestamps) without JWT. |
| **JWT stored in `localStorage`** | **WARN (P1)** | `frontend/lib/api.ts:2,107` — XSS-stealable if injection ever appears; `HttpOnly` cookie migration deferred (`BUG-008`). |
| **Global `torch.load(weights_only=False)` monkeypatch** | **WARN (P1)** | `edge/inference/yoloframe.py:72–77` — arbitrary code execution risk if untrusted `.pt` loaded. |
| **Edge container receives full `.env`** | **WARN (P1)** | `docker-compose.yml:90` leaks backend `SECRET_KEY`/`DATABASE_URL` into edge container env. |
| **Hardcoded LAN IP in default CORS** | **LOW (P3)** | `backend/app/core/config.py:92` contains `http://11.6.3.45:3000`. |
| **Unencrypted local queue / JPEGs** | **LOW (P2)** | `data/events_queue.json` & `data/evidence/` stored plaintext on disk (vs PPT P8 "Encryption" claim). |

## 2. Reliability Audit

- **Verified Strong:** Atomic idempotent event ingestion (`test_p1_03`), disk-backed `EventUploadQueue` w/ retry/dead-letter, GPS fallback provenance & recovery, bounded `_unique_vehicles` (`2000` cap) & `_track_motion` stale cleanup, WS reconnect backoff & deduplication, `postgis_available()` separate-connection probe (never aborts caller tx), `SlidingWindowLimiter` rate limiting.
- **Weaknesses Found:**
  1. **`echo=settings.debug` event-loop stall (`session.py:12`):** 136 KB SQL echo for 206-chunk `pg_insert` froze uvicorn on piped stdout during audit.
  2. **Lazy chunk seeding inside GET handler:** First `GET /api/chunks*` writes 206 rows inside a read endpoint.
  3. **Scary `FileNotFoundError` traceback** printed on missing optional `road_damage.pt` (`yoloframe.py:81`).
  4. **Noisy uncalibrated `s005` Edge alerts:** 36 incidents fired in ~30 seconds during live `BUS-001` run.
  5. **Ephemeral cloud disk on Render free tier** (`data/evidence/` lost on redeploy).

## 3. Performance Measurements (Live Measured `2026-12-24`, Apple M4 16 GB)

| Operation | Measured Value | Notes |
|---|---|---|
| FastAPI `/health`, `/api/system/*`, `/api/dashboard/stats` | **`3.4 – 18.3 ms`** | Localhost, `DEBUG=false` |
| FastAPI `/openapi.json` | `68.1 ms` | 68 paths / 73 ops |
| FastAPI `/api/traffic*`, `/api/analytics/*`, `/api/buses`, `/api/issues`, `/api/incidents` | **`3.5 – 6.7 ms`** | Small dataset (`37` events, `36` incidents) |
| FastAPI `/api/stream/status`, `/api/stream/fleet` | `20.0 – 26.1 ms` | Live DB query |
| `RoadChunkService()` init (206 Pune 500m chunks) | **`0.8 ms`** | In-memory generation |
| Edge `yolov8n.pt` MPS cold first frame (incl. load + shader compile) | `9,144.4 ms` | One-time startup cost |
| **Edge `yolov8n.pt` + IoU + HSV road mask warm avg (`n=9`)** | **`21.7 ms` (`46.2 FPS`)** | `rad_pothole_dashcam.mp4` (`640×480`) |
| Edge process RSS memory | `237.3 MB → 593.9 MB` (`+356.7 MB`) | Single YOLOv8n + PyTorch MPS |
| RDD2022 Exp A (`full`) / Exp B (`roi50`) test eval speed (recorded JSON) | `110.2 FPS` / **`197.4 FPS`** | Batch 16 on Apple M4 MPS (`1,157` imgs) |
| Next.js `next build` static page generation | `146 ms` (`22/22` routes) | Next.js `16.3.3` |
