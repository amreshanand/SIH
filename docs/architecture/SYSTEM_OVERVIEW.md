# System Overview

> **Purpose:** Concise introduction to SINGULARITY / UrbanSense AI for new team members and evaluators.  
> **Last Verified:** `2026-12-24`

SINGULARITY (`SIH26124`) transforms existing public transport buses into mobile urban sensing units. Instead of streaming raw HD video continuously over cellular links, an onboard **Edge AI pipeline** detects defects, vehicles, and pedestrian hazards locally, validates detections across frames, enriches confirmed events with GPS + timestamps + evidence JPEGs, and uploads compact payloads to a centralized **FastAPI + PostgreSQL** backend powering a **Next.js 16 GIS command center**.

## Five Conceptual Layers
1. **Bus Camera & GPS Layer** — Existing CCTV/RTSP, phone MJPEG, webcam, or local MP4 video paired with phone/NMEA/simulated GPS.
2. **Edge AI Processing Layer (`edge/`)** — Inference (`YOLOv8n` COCO active; `road_damage.pt` pending), tracking (`ByteTrack`/IoU fallback), road-mask & area filtering, temporal validation, confidence fusion, evidence capture, and disk-backed upload queue.
3. **Centralized Backend Layer (`backend/`)** — FastAPI REST API (`68` paths / `73` HTTP ops), WebSocket manager (`4` channels), JWT vs `X-API-Key` auth, idempotent event ingestion, spatial issue clustering, department routing, and multi-bus verification.
4. **Database & GIS Layer (PostgreSQL `16.16`)** — `19` domain tables + `alembic_version`, `500m` Pune road chunks (`206` segments), PostGIS migrations ready with Haversine runtime fallback.
5. **Frontend Authority Portal (`frontend/`)** — Next.js `16.3.3` dashboard (`20` pages), Leaflet GIS map with congestion heatmap & 500m chunk explorer, Recharts analytics, incident/issue workflows, and fleet monitoring.

## Closed-Loop Governance Model
`DETECT → REPORT → ASSIGN → ACT → VERIFY (by other buses) → RESOLVE / REOPEN`

Multiple independent buses passing the same location automatically confirm clearance (`3 CLEAR → RESOLVED`) or detect recurrence (`2 DETECTED → REOPENED`).
