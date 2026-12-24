# Development Guide

> **Purpose:** Day-to-day workflows for modifying Backend, Frontend, Edge AI, and database migrations safely.

## 1. Backend Development (`backend/`)
- Run API with auto-reload: `source .venv/bin/activate && python backend/run.py`.
- All routers mount in `backend/app/api/router.py` under `/api`.
- Add business logic in `backend/app/services/`, keep API handlers thin, validate payloads via Pydantic v2 schemas in `backend/app/schemas/`.
- **Database migrations:**
  ```bash
  cd backend
  ../.venv/bin/alembic revision -m "describe_change"   # inspect generated SQL carefully
  ../.venv/bin/alembic upgrade head
  ../.venv/bin/alembic heads                           # must remain a SINGLE head
  ```
- Keep PostGIS DDL guarded by `_postgis_installed()` / `_postgis_available()` so non-PostGIS dev DBs still migrate cleanly.

## 2. Frontend Development (`frontend/`)
- **Read [`../../frontend/AGENTS.md`](../../frontend/AGENTS.md) first** (Next.js 16 breaking changes).
- Dev server: `cd frontend && npm run dev`.
- All API calls go through `frontend/lib/api.ts` (never call `fetch` directly with hardcoded URLs).
- Map popups/tooltips **must** use DOM-safe helpers in `frontend/lib/mapPopups.ts` + `frontend/lib/sanitize.ts` (no raw HTML injection).
- Real-time updates use `frontend/hooks/useWebSocket.ts` + `frontend/lib/wsClientController.ts` (first-frame JWT auth; never put tokens in query strings).

## 3. Edge AI Development (`edge/`)
- Entrypoint: `python -m edge.main`. Config: `edge/config/settings.py`.
- Keep Phase 2/3 experimental flags (`temporal_validator_mode`, `confidence_fusion_mode`, `nested_suppression_enabled`) opt-in until labeled video-sequence ground truth supports promotion.
- Never silently return fake detections or fake GPS coordinates — always propagate `gps_source`, `ai_mode`, `fusion_mode`, and `InferenceMode`.

## 4. Safe Rules for All Contributors
- Check `git status --short` before starting.
- Preserve `data/`, `models/runs/`, and `project-tracker/reports/RDD2022_LICENSING_RECORD.md`.
- Do not launch GPU training without explicit approval.
