# System Architecture

> **Purpose:** Verified component-level architecture diagram and module boundaries reflecting actual code as of `2026-12-24`.

```text
┌────────────────────────────────────────────────────────────────────────────┐
│  EDGE LAYER — edge/main.py (EdgePipeline, runs per bus)                    │
│  CameraFactory (file/phone/rtsp/webcam/youtube) + FrameStabilizer (opt.)   │
│  GPS Provider (phone / nmea / simulated fallback w/ provenance)            │
│  FrameInferenceEngine:                                                     │
│    • models/yolov8n.pt (COCO pretrained, Apple M4 MPS verified)            │
│    • models/road_damage.pt (ABSENT / unpromoted -> DEGRADED)               │
│  ContainmentSuppressor (opt-in, off) -> ByteTrackEngine (IoU fallback)     │
│  RoadSegmenter (HSV+trapezoid) + AreaValidator                             │
│  TemporalValidator (legacy_frames default | time_aware opt-in)             │
│  ConfidenceFusionEngine (legacy_frames default | time_aware opt-in; 60/80) │
│  EventEngine -> EvidenceCapture (JPEG/EXIF) -> EventUploadQueue (JSON)     │
│  MjpegStreamServer (:8001, Bearer JWT / X-API-Key)                         │
└────────────────────────────────────┬───────────────────────────────────────┘
                                     │ HTTP POST (X-API-Key, non-browser)
                                     ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  BACKEND LAYER — backend/app/ (FastAPI 0.168.3, port 8000)                 │
│  Middleware: SecurityHeadersMiddleware (X-Request-ID, nosniff, DENY)       │
│              AuthRateLimitMiddleware (SlidingWindowLimiter)                │
│  Auth: HS256 JWT (ADMIN/AUTHORITY/VIEWER) vs X-API-Key (Edge)              │
│  APIs: 20 routers (auth, events, evidence, issues, chunks, incidents,      │
│        buses, verification, traffic, analytics, dashboard, authorities,    │
│        notifications, sensing, streaming, admin, demo, health)             │
│  WS: /api/ws/{events,buses,notifications,camera/{id}} (first-frame auth)   │
│  Static: /data/evidence (NOTE: currently unauthenticated — AUD-004)        │
└────────────────────────────────────┬───────────────────────────────────────┘
                                     │ SQLAlchemy Async (asyncpg)
                                     ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  DATA LAYER — PostgreSQL 16.16 (port 5432, head: a1b2c3d4e5f6)             │
│  19 domain tables + alembic_version · 206 Pune 500m road_chunks (lazy)     │
│  Spatial engine: PostGIS migrations ready / Haversine fallback locally     │
└────────────────────────────────────┬───────────────────────────────────────┘
                                     │ REST + WebSocket
                                     ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  FRONTEND LAYER — frontend/ (Next.js 16.3.3 / React 19, port 3000)         │
│  20 page.tsx routes (22 built) · Leaflet 1.9.4 (XSS-safe popups + heat)    │
│  Recharts 3.10.1 · Tailwind v4 · Playwright Chromium E2E                   │
└────────────────────────────────────────────────────────────────────────────┘
```

## Key Architectural Notes
- **Database engine:** PostgreSQL/PostGIS only (`0` MongoDB references in code).
- **Road chunk granularity:** **`500.0 m`** default (`road_chunking_service.py:191`), configurable via `chunk_size_m`. See [`../decisions/ARCHITECTURE_DECISIONS.md`](../decisions/ARCHITECTURE_DECISIONS.md).
- **Historical architecture doc:** [`../../doc/ARCHITECTURE.md`](../../doc/ARCHITECTURE.md) is preserved for reference (note: its endpoint count & PostGIS notes predate the latest migrations).
