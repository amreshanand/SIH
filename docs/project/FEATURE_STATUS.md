# Feature Status Overview

> **Purpose:** Scannable high-level status of SINGULARITY capabilities (`2026-12-24`).  
> **Granular Feature Table (`113` rows):** [`../../project-tracker/FEATURE_IMPLEMENTATION_TRACKER.md`](../../project-tracker/FEATURE_IMPLEMENTATION_TRACKER.md)

- **Working & Verified (Software / Pretrained Scope):**
  - FastAPI backend (`68` OpenAPI paths / `73` HTTP ops + `4` WS channels), JWT/RBAC + `X-API-Key` isolation, security headers, binary evidence upload validation.
  - Next.js 16 dashboard (`20` pages, `22/22` built), DOM-safe Leaflet map, Congestion Heatmap, `500m` road chunks (`206` Pune segments), Recharts analytics, Playwright E2E (`5/5`).
  - Real `models/yolov8n.pt` (COCO) vehicle/person detection on Apple M4 MPS (`46.2 FPS` warm), M2 real-AI E2E, opt-in Phase 2/3 temporal/fusion validation.
  - Closed-loop multi-bus verification (`3 CLEAR → RESOLVED`, `2 DETECTED → REOPENED`).
- **Partially Working:** Multi-camera RTSP concurrency, IoU tracker fallback (`byte_tracker` absent), density/pedestrian/rash heuristics (need calibration), OD & route delays (no GTFS), OCR wrapper (`OCR_ENABLED=false`), Docker/Render deployment configs.
- **Blocked:** `models/road_damage.pt` (unpromoted — awaiting training approval), live PostGIS runtime locally (`postgis.yml` not yet run), Docker builds locally (no Docker CLI).
- **Not Implemented:** Missing road dividers, missing/damaged zebra crossings, hit-and-run investigation, waterlogging model, cabin overcrowding, illegal dumping, `SANITATION` / `ELECTRICAL` departments.
