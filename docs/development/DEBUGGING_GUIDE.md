# Debugging Guide

> **Purpose:** Practical inspection techniques for diagnosing backend, Edge AI, DB, and frontend issues safely.

## 1. Backend & Database Inspection (Read-Only)
```bash
# Check API health, spatial backend & model availability
curl -s http://localhost:8000/api/system/health | python3 -m json.tool
curl -s http://localhost:8000/api/system/spatial | python3 -m json.tool
curl -s http://localhost:8000/api/system/models | python3 -m json.tool

# Check DB revision, extensions & row counts (read-only)
psql -h 127.0.0.1 -p 5432 -U urbansense -d urbansense \
  -c "SELECT * FROM alembic_version;" \
  -c "SELECT extname, extversion FROM pg_extension;" \
  -c "SELECT 'events' t, count(*) FROM events UNION ALL SELECT 'issues', count(*) FROM issues UNION ALL SELECT 'incidents', count(*) FROM incidents UNION ALL SELECT 'road_chunks', count(*) FROM road_chunks;"

# Inspect stuck DB connections / locks
psql -h 127.0.0.1 -p 5432 -U urbansense -d urbansense \
  -c "SELECT pid, state, wait_event_type, left(query, 80) FROM pg_stat_activity WHERE datname='urbansense';"
```

## 2. Diagnosing the `DEBUG=true` Pipe Stall (`AUD-005`)
If a scripted uvicorn subprocess freezes on `GET /api/chunks/summary`, `echo=settings.debug` emitted ~136 KB for the 206-chunk `pg_insert` into an unread 64 KB pipe. Launch scripted uvicorn with `DEBUG=false` or `stdout=subprocess.DEVNULL`.

## 3. Debugging Edge AI Inference
Check model loading and MPS speed without touching the database:
```bash
.venv/bin/python - <<'EOF'
from edge.edge_state import EdgeStateTracker
from edge.inference.yoloframe import FrameInferenceEngine
e = FrameInferenceEngine("models/yolov8n.pt", "models/road_damage.pt", 0.35, 0.50, EdgeStateTracker())
print(e.availability())
EOF
```
Check offline queue & captured evidence:
```bash
ls -lh data/events_queue.json
ls data/evidence | wc -l
```

## 4. Debugging Frontend / Auth / WebSockets
- Auth token is stored in browser `localStorage` under `urbansense_token` (`frontend/lib/api.ts`).
- WebSocket handshake closes with `1008` if JWT is placed in query string or missing within `5.0s` of open.
- Check live HTTP responses quickly: `curl -s -o /dev/null -w "%{http_code}\n" http://localhost:3000/map`.
