# 12 — BUGS, DEFECTS & RISKS REGISTRY

- **Date:** `2026-12-24`
- **Combines newly discovered audit findings (`AUD-*`) with active legacy tracker bugs (`BUG-*`).**

## Active / Open Findings (Ranked by Severity)

| ID | Severity | Area | Location | Issue & Direct Evidence | Recommended Fix |
|---|---|---|---|---|---|
| **`AUD-001`** | **P0** | DevOps / Docker | `.dockerignore`, `Dockerfile.{backend,edge}` | `COPY data/ ./data/` with **no `.dockerignore` rule** for `data/rdd2022_raw/` (13 GB), `data/rad_dataset/` (673 MB), `data/rdd2022_exp_*` (962 MB), `data/rdd2022_processed/` (145 MB) → **~14.8 GB build bloat!** | Add `data/rdd2022_*/`, `data/rad_dataset/`, `data/evidence/*.jpg` (keep `.gitkeep`) to `.dockerignore`. |
| **`AUD-002`** | **P0** | CI / Backend | `.github/workflows/ci.yml:55` | `ruff check app tests --output-format=concise` fails with **`499 errors`** (`exit 1`, `343` autofixable). | Fix lint errors or scope CI rule set deliberately (`ruff check --fix` in scoped PR). |
| **`AUD-003`** | **P0** | CI / Frontend | `.github/workflows/ci.yml:111`, `frontend/` | `npm run lint` fails with **`16 problems (10 errors, 6 warnings)`** (`exit 1`). | Fix 10 React Compiler/Hooks ESLint errors (`fleet`, `settings`, `NotificationBell`, `UserProfileChip`, etc.). |
| **`AUD-004`** | **P0** | Security | `backend/app/__init__.py:194` | `/data/evidence` mounted unauthenticated via `StaticFiles`; live probe returned **`200` (83,256 bytes)** with no token. | Replace with authenticated `GET /api/evidence/{filename}` (JWT/signed URL + traversal check). |
| **`BUG-001`** | **P0** | AI / ML | `models/road_damage.pt` (absent) | No promoted road-defect model. RDD2022 Exp B (`roi50`, 30e) hit `0.3953` test `mAP@50` (`D40=0.3727`), still below `0.50` gate. | Request explicit approval for extended/multi-country training or interim beta promotion. |
| **`BUG-009`** | **P0** | GIS / DB | Local PG `16.16`, `.github/workflows/postgis.yml` | Local PG lacks PostGIS extension (`1` skipped pytest); `postgis.yml` untracked & never run yet. | Commit & run `postgis.yml` in GH Actions; optionally install PostGIS locally via Docker. |
| **`AUD-005`** | **P1** | Backend / Reliab. | `backend/app/database/session.py:12` | `echo=settings.debug` prints **136 KB** single-line SQL for 206-chunk `pg_insert`, stalling uvicorn on piped stdout during audit. | Default `echo=False` (add explicit `SQL_ECHO` flag) and move chunk seeding out of GET. |
| **`AUD-006`** | **P1** | Security | `backend/app/api/incidents.py` | `GET /api/incidents` & `GET /api/incidents/{id}` are public (may expose plates/GPS/timestamps). | Require `require_auth` on incident endpoints (update frontend auth flow). |
| **`AUD-007`** | **P1** | Security | `edge/inference/yoloframe.py:72–77` | Global `torch.load` monkeypatch forces `weights_only=False`. | Restrict allowlisted globals via `torch.serialization.safe_globals` or verify checkpoint SHA-256. |
| **`AUD-008`** | **P1** | Edge / Docker | `edge/docker-entrypoint.sh:16` | Hard-fails container boot when `models/road_damage.pt` is absent. | Add explicit `ALLOW_DEGRADED_EDGE=true` opt-in or promote `road_damage.pt`. |
| **`AUD-009`** | **P1** | Docker / Sec. | `docker-compose.yml:90` | `edge` mounts entire `.env` (contains backend `SECRET_KEY` & `DATABASE_URL`). | Pass only explicit edge env vars (`BACKEND_URL`, `BACKEND_API_KEY`, `GPS_*`, `VIDEO_*`). |
| **`AUD-010`** | **P1** | Cloud / Render | `render.yaml` | Free Postgres lacks guaranteed PostGIS; free web service has ephemeral disk (evidence files lost on redeploy). | Upgrade DB / add S3-compatible object storage (R2/S3) before public prod demo. |
| **`AUD-011`** | **P1** | Frontend / Mock | `frontend/app/fleet/page.tsx:139–142` | `handleSendTelemetryPing` uses `Math.random()` to post fake lat/lon/speed/heading. | Gate behind `DEMO_MODE` with explicit label or remove synthetic button. |
| **`AUD-012`** | **P1** | Edge / AI | `edge/main.py` (`s005` live run) | Uncalibrated rash-driving / pedestrian-risk rules generated **36 incidents in ~30s**. | Add perspective scaling, ego-speed check, and tune cooldown before live judge demo. |
| **`BUG-008`** | **P1** | Security | `frontend/lib/api.ts:2,107` | JWT stored in `localStorage` (deferred `HttpOnly` cookie migration). | Migrate to `HttpOnly; SameSite=Lax; Secure` cookies post-SIH. |
| **`AUD-013`** | **P2** | Config / OCR | `.env`, `edge/requirements-ml.txt` | `.env` sets `OCR_PROVIDER=easyocr` (`OCR_ENABLED=false`) while both `paddleocr` & `easyocr` are commented out in ML reqs. | Reconcile provider choice + add plate bbox detector before OCR. |
| **`AUD-014`** | **P2** | Edge / Logging | `edge/inference/yoloframe.py:81` | Logs scary `FileNotFoundError` traceback every cold start when optional `road_damage.pt` is absent. | Check `os.path.exists(self.model_path)` before calling `YOLO()` and log single clean warning. |
| **`AUD-015`** | **P2** | Tests / Edge | `edge/tests/test_classification_v2/v3.py` | **2 permanent test failures** asserting `is_available` on missing `.pt` weights (`exit 1`). | Mark `@pytest.mark.skipif` when optional V2/V3 artifacts are absent. |
| **`AUD-016`** | **P2** | Docs / PPT | `doc/SIHPresentation_SINGULARITY.pptx (1).pdf` | Blank Slide 4 Mitigation box, blank `Team ID`, `YOLOv11` vs `YOLOv8n`, cabin crowd/illegal dumping unbuilt, old PDF deleted in git tree. | Clean & align PPT prior to SIH submission. |
| **`AUD-017`** | **P3** | Hygiene | `backend/requirements.txt`, `frontend/package.json` | Unused `react-leaflet`, `python-jose`, `passlib`, `geoalchemy2`; missing `npm test` script; hardcoded LAN IP in `cors_origins`; Alembic `path_separator` warning. | Prune unused deps, add `"test"` script, remove LAN IP default. |

## Pre-Existing Bugs Verified Fixed (Spot-Checked)
- `traffic_service.py` silent fake `DEFAULT_DISTRIBUTION` (removed in working tree).
- `ConfidenceFusionEngine` `NaN -> 1.0` clamp bug (fixed with `_safe_clamp()`).
- Leaflet popup XSS (`mapPopups.ts` / `sanitize.ts` verified via Playwright #3).
- `/live` synthetic event emission on mount (removed, verified via Playwright #2).
- `health.py` / `streaming.py` missing Settings fields (fixed, live `200`).
