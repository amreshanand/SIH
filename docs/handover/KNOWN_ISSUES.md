# Known Issues & Risks

> **Purpose:** Concise developer view of open bugs, security gaps, and limitations (`2026-12-24`).  
> **Full Registry:** [`../audits/2026-12-24/12_BUGS_AND_RISKS.md`](../audits/2026-12-24/12_BUGS_AND_RISKS.md) · [`../../project-tracker/BUG_AND_ISSUE_TRACKER.md`](../../project-tracker/BUG_AND_ISSUE_TRACKER.md)

## P0 — Critical
| ID | Area | Issue | Evidence |
|---|---|---|---|
| `AUD-001` | Docker | `.dockerignore` omits `data/rdd2022_*/` (14+ GB) & `data/rad_dataset/` (673 MB) while Dockerfiles run `COPY data/ ./data/` | `~14.8 GB` build context bloat |
| `AUD-002` | CI / BE | `ruff check app tests` fails in `.github/workflows/ci.yml:55` | **`499` errors** (`exit 1`, `343` autofixable) |
| `AUD-003` | CI / FE | `npm run lint` fails in `.github/workflows/ci.yml:111` | **`10` errors, `6` warnings** (`exit 1`) |
| `AUD-004` | Security | `/data/evidence` static mount has no authentication | Live `GET /data/evidence/*.jpg` → `200` unauth |
| `BUG-001` | AI / ML | `models/road_damage.pt` intentionally absent/unpromoted | RDD2022 `roi50` 30e test `mAP@50 = 0.3953` (`D40 = 0.3727`) |
| `BUG-009` | GIS / DB | PostGIS extension absent locally; `postgis.yml` untracked & unrun | `1` skipped pytest on PG `16.16` |

## P1 — High
| ID | Area | Issue |
|---|---|---|
| `AUD-005` | Backend | `echo=settings.debug` (`session.py:12`) emits ~136 KB SQL for 206-chunk `pg_insert`, stalling piped uvicorn |
| `AUD-006` | Security | `GET /api/incidents` & `/{id}` are public (may expose plates/GPS/timestamps) |
| `AUD-007` | Security | `edge/inference/yoloframe.py:72–77` globally monkeypatches `torch.load(weights_only=False)` |
| `AUD-008` | Docker | `edge/docker-entrypoint.sh:16` hard-exits `1` when `models/road_damage.pt` is absent |
| `AUD-009` | Security | `docker-compose.yml:90` mounts full `.env` into `edge` container |
| `AUD-010` | Cloud | `render.yaml` free Postgres lacks guaranteed PostGIS; free web disk is ephemeral |
| `AUD-011` | Frontend | `frontend/app/fleet/page.tsx:139–142` uses `Math.random()` for synthetic telemetry ping button |
| `AUD-012` | Edge AI | Uncalibrated pedestrian-risk / rash-driving rules fired 36 incidents in ~30s during live `BUS-001` run |
| `BUG-008` | Security | JWT stored in browser `localStorage` (deferred `HttpOnly` cookie migration) |

## P2–P3 — Medium / Low
- `AUD-013`: `.env` sets `OCR_PROVIDER=easyocr` (`OCR_ENABLED=false`) while `paddleocr` & `easyocr` are commented out in `edge/requirements-ml.txt`.
- `AUD-014`: Scary `FileNotFoundError` traceback printed on cold start for missing optional `road_damage.pt`.
- `AUD-015`: 2 permanent Edge pytest fails (`test_classification_v2/v3.py`) asserting `is_available` on missing `.pt` weights.
- `AUD-016`: PPT discrepancies (`YOLOv11` vs `YOLOv8n`, blank Slide 4 Mitigation box, blank `Team ID`, unbuilt cabin crowd & illegal dumping).
- `AUD-017`: Unused packages (`react-leaflet`, `python-jose`, `passlib`, `geoalchemy2`), missing `npm test` script, hardcoded LAN IP default in `cors_origins`, Alembic `path_separator` warning.
