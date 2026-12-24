# Infrastructure & CI/CD

> **Purpose:** Reference of Dockerfiles, networks, ports, volumes, and GitHub Actions workflows.  
> **Last Verified:** `2026-12-24` (YAML validated `6/6`; Docker builds not run locally).

## 1. Service Ports & Artifacts
| Component | Port | Config / Build File |
|---|---|---|
| Frontend (`Next.js 16`) | `3000` | `Dockerfile.frontend`, `render.yaml` |
| Backend (`FastAPI`) | `8000` (`10000` Render) | `Dockerfile.backend`, `backend/docker-entrypoint.sh` |
| Edge MJPEG Stream | `8001` | `Dockerfile.edge`, `edge/docker-entrypoint.sh` |
| PostgreSQL (`16`) | `5432` | `docker-compose.yml` (`postgis/postgis:16-3.4`) |
| Persistent Volumes | — | `postgres_data`, `evidence_data` |
| Networks | — | `backend-net`, `demo-network` |

## 2. GitHub Actions Workflows (`.github/workflows/`)
| Workflow | Status | What It Checks |
|---|---|---|
| `ci.yml` | **Failing BE & FE lint (`AUD-002`, `AUD-003`)** | Backend (Ruff `app tests`, import smoke, Alembic upgrade, `pytest` w/ `postgis/postgis:16-3.4`), Edge (core Ruff, non-ML `pytest`), Frontend (ESLint, `tsc`, unit tests, `next build`) |
| `postgis.yml` | **Untracked / Not yet run (`BUG-009`)** | Dedicated `postgis/postgis:16-3.4` verification: extension check, `alembic upgrade -> downgrade -> upgrade`, `geography` columns, GiST indexes, `ST_Distance`/`ST_DWithin`, non-skip assertion on `live_postgis` test |

## 3. Secrets & Production Guards (`backend/app/core/config.py`)
When `PRODUCTION=true` (or `ENVIRONMENT=production`):
- Rejects `DEMO_MODE=true`.
- Rejects default/weak `SECRET_KEY` and `EDGE_API_KEY`.
- Requires explicit `DATABASE_URL` and strong `BOOTSTRAP_ADMIN_*` (if set, min 12 chars).
- Rejects conflicting `ENVIRONMENT` vs `PRODUCTION` flags.
