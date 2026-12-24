# Deployment Guide

> **Purpose:** Document container and cloud deployment configuration plus critical blockers that must be resolved before deploying.  
> **Status (`2026-12-24`):** **NOT DEPLOYMENT-READY** — Docker CLI unavailable locally, `.dockerignore` leaks 14.8 GB, both CI lint jobs fail, Render free tier lacks PostGIS & persistent disk.

## 1. Pre-Deployment Checklist (Must Fix First)
- [ ] **`AUD-001`:** Add `data/rdd2022_*/`, `data/rad_dataset/`, `data/evidence/*.jpg` to `.dockerignore` (currently `Dockerfile.backend:14` and `Dockerfile.edge:22` copy **~14.8 GB** of datasets!).
- [ ] **`AUD-002` / `AUD-003`:** Fix Backend Ruff (`499` err) and Frontend ESLint (`10` err) so GitHub Actions CI passes.
- [ ] **`AUD-004` / `AUD-006`:** Authenticate `/data/evidence` and gate `GET /api/incidents`.
- [ ] **`AUD-008`:** Promote `models/road_damage.pt` **or** add explicit `ALLOW_DEGRADED_EDGE` opt-in in `edge/docker-entrypoint.sh`.
- [ ] **`AUD-009`:** Replace `env_file: .env` on the `edge` Compose service with minimal edge-only env vars.
- [ ] **`BUG-009`:** Run `.github/workflows/postgis.yml` in GitHub Actions to verify PostGIS end-to-end.

## 2. Docker Compose (Once `.dockerignore` & Docker Host Are Ready)
`docker-compose.yml` defines 4 services:
- `postgres` (`postgis/postgis:16-3.4`, initializes PostGIS via `data/postgis_init/`)
- `backend` (`Dockerfile.backend`, runs `alembic upgrade head` via `backend/docker-entrypoint.sh`, `/health` healthcheck, `evidence_data` volume)
- `frontend` (`Dockerfile.frontend`, multi-stage `node:22-slim` standalone, bakes `NEXT_PUBLIC_*` build args)
- `edge` (`Dockerfile.edge`, non-root `edgeuser`, depends on healthy `backend`)

```bash
docker compose config     # validate resolved config
docker compose up --build # run on a host with Docker installed
```

## 3. Render Cloud Blueprint (`render.yaml`)
- Provisions `urbansense-backend` (`PRODUCTION=true`, `DEMO_MODE=false`, `DEBUG=false`, auto-generated `SECRET_KEY`, `sync: false` for `EDGE_API_KEY` & bootstrap admin creds), `urbansense-frontend`, and `urbansense-db`.
- **Important limitations (`AUD-010`):** Render `plan: free` PostgreSQL is **not guaranteed to include PostGIS**, and free web services have **ephemeral disks** (`data/evidence/` uploads vanish on restart/redeploy). Attach S3/R2 object storage or a persistent disk before any public production demo.
