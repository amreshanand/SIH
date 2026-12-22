#!/bin/sh
set -e

PORT="${PORT:-8000}"

echo "[docker] Running database migrations..."
(cd /app/backend && alembic upgrade head)

echo "[docker] Starting backend on 0.0.0.0:${PORT} ..."
exec python -m uvicorn backend.run:app --host 0.0.0.0 --port "${PORT}"

