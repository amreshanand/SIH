# 10 — DEPLOYMENT & DEVOPS AUDIT

- **Date:** `2026-12-24`
- **YAML Validation:** **`6/6` files valid** (`docker-compose.yml`, `render.yaml`, `.github/workflows/ci.yml`, `.github/workflows/postgis.yml`, `data/rad_dataset/rad_data.yaml`, `data/rdd2022_processed/rdd2022_india.yaml`)
- **Local Docker Runtime:** **Absent** (`docker` / `docker-compose` / `podman` / `colima` not installed) — image builds NOT executed.

## 1. Critical Deployment Blockers Found

| # | File | Issue | Severity | Impact |
|---|---|---|---|---|
| **D1** | `.dockerignore` + `Dockerfile.backend:14` + `Dockerfile.edge:22` | Both Dockerfiles run `COPY data/ ./data/`, while `.dockerignore` **omits `data/rdd2022_raw/` (13 GB), `data/rad_dataset/` (673 MB), `data/rdd2022_exp_full_3cls/` (526 MB), `data/rdd2022_exp_roi50_3cls/` (436 MB), `data/rdd2022_processed/` (145 MB)**! | **P0** | Building either image attempts to send/copy **~14.8 GB** of training datasets into the build context! |
| **D2** | `.github/workflows/ci.yml:55` | Backend CI runs `ruff check app tests --output-format=concise` → **`499 errors` (exit `1`)**. | **P0** | Backend GitHub Actions CI job currently **FAILS**. |
| **D3** | `.github/workflows/ci.yml:111` | Frontend CI runs `npm run lint` → **`10 errors, 6 warnings` (exit `1`)**. | **P0** | Frontend GitHub Actions CI job currently **FAILS**. |
| **D4** | `edge/docker-entrypoint.sh:16-20` | Container exits `1` if `/app/models/road_damage.pt` is absent. | **P1** | `urbansense-edge` container **cannot boot** with current intentionally unpromoted defect weights unless an opt-in degraded flag or promoted weights exist. |
| **D5** | `docker-compose.yml:90` | `edge` service mounts full `env_file: .env` (which contains `DATABASE_URL` and `SECRET_KEY`). | **P1** | Violates least privilege for an onboard edge device container. |
| **D6** | `render.yaml` | Uses `plan: free` PostgreSQL (plain PG, **not guaranteed PostGIS**) and `plan: free` web service (**ephemeral disk** — `data/evidence/` uploads vanish on restart/redeploy!). | **P1** | Evidence loss & PostGIS absence in cloud deployment. |
| **D7** | `.github/workflows/postgis.yml` | Correctly configured (`postgis/postgis:16-3.4`, roundtrip migrations, SRID/GiST/`ST_DWithin`, fail-if-skipped), **but untracked & never run yet**. | **P1** | PostGIS runtime remains unverified. |

## 2. Positive Deployment Practices Verified

- `Dockerfile.backend` uses `/health` healthcheck (verified endpoint exists at `backend/app/__init__.py:169`), non-root `appuser`, and `alembic upgrade head` in `backend/docker-entrypoint.sh`.
- `Dockerfile.edge` runs as non-root `edgeuser`; optional `paddleocr` properly commented out in `edge/requirements-ml.txt`.
- `Dockerfile.frontend` uses multi-stage `node:22-slim`, `output: "standalone"`, non-root `appuser`, and bakes `NEXT_PUBLIC_*` build ARGs.
- `docker-compose.yml` uses `postgis/postgis:16-3.4`, `postgresql+psycopg2://` for sync URL, `evidence_data` volume, `service_healthy` dependencies, memory limits, and comments out Linux `/dev/ttyUSB0` for macOS/CI portability.
- `render.yaml` enforces `PRODUCTION="true"`, `DEMO_MODE="false"`, `DEBUG="false"`, `generateValue: true` for `SECRET_KEY`, and `sync: false` for `EDGE_API_KEY` / bootstrap admin creds.
- `.env` is properly `.gitignore`d and not committed; strong 64-char non-default local keys verified without exposing values.
