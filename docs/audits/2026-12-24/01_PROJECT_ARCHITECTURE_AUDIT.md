# 01 — PROJECT ARCHITECTURE AUDIT

- **Date:** `2026-12-24`
- **Baseline:** `main` @ `986b053` + uncommitted working-tree changes (30 modified, 28 untracked)

## 1. Repository Baseline & Preservation Record

- **Repository root:** `/Users/arpit/Desktop/SIH/SIH` (note outer `/Users/arpit/Desktop/SIH/` is a wrapper folder containing `SIH/`).
- **Host hardware:** Apple M4, 10 cores, 16 GB unified RAM, 308 GB available disk on `/`, macOS Darwin `27.2.0` (`arm64`).
- **Installed runtimes:** `.venv` Python `3.12.16` (torch `2.16.0` w/ **MPS: True**, torchvision `0.29.2`, ultralytics `8.4.254`, FastAPI `0.168.3`, SQLAlchemy `2.1.10`, GeoAlchemy2 `0.21.0`, Alembic `1.20.1`, OpenCV `4.11.0.86`, pytest `9.2.0`, ruff `0.17.8`), Node `v26.13.1`, npm `11.20.0`, Homebrew `postgresql@16` (`16.16`), Homebrew `ffmpeg` (`9.1`).
- **Absent locally:** Docker CLI / Compose, PostGIS extension binaries for Homebrew `postgresql@16`, `byte_tracker` Python package, `paddleocr`, `easyocr`.
- **Pre-existing active processes preserved untouched:**
  - `next dev` (`next-server v16.3.3`) listening on TCP `*:3000` (PID `18950/18951`).
  - `postgresql@16` listening on `127.0.0.1:5432` (PID `20230`, started at ~`15:03` by user terminal `s005`).
  - Live `s005` Edge/Backend activity ingested 37 real `EDGE_AI` events (`BUS-001`, session `SESSION-BUS-001-1798104864-be6945`) into `urbansense` at `15:05–15:06`.
- **Pre-existing working-tree changes preserved untouched:**
  - Deleted in working tree: `doc/SIHPresentation_SINGULARITY 01.pdf` (still in Git HEAD, `13,425,577` bytes).
  - Untracked: `doc/SIHPresentation_SINGULARITY.pptx (1).pdf` (`6.9 MB`, 8 pages).
  - Uncommitted Phase 2/3 Edge fusion, temporal validation, containment suppression, RDD2022 scripts, `traffic_service.py` fake-default fix, `.github/workflows/postgis.yml`, `docker-compose.yml`, and tracker updates.
- **No running training jobs** were found in `ps aux`.

## 2. Actual Five-Layer Architecture (Verified from Source)

```text
[Camera Sources: file / phone MJPEG / webcam / rtsp / youtube] + [GPS: phone / nmea / simulated]
          │
          ▼
[Edge Layer — edge/main.py (EdgePipeline)]
  • CameraFactory + FrameStabilizer (optional)
  • FrameInferenceEngine:
      - models/yolov8n.pt (COCO pretrained, 6.3 MB, Apple M4 MPS verified @ 46.2 FPS warm)
      - models/road_damage.pt (INTENTIONALLY ABSENT -> DEGRADED mode)
  • ContainmentSuppressor (opt-in IoS/IoU, default nested_suppression_enabled=False)
  • ByteTrackEngine (byte_tracker absent -> IoU matcher fallback active)
  • RoadSegmenter (HSV + static trapezoid; neural seg disabled) + AreaValidator
  • TemporalValidator (default mode="legacy_frames"; opt-in "time_aware")
  • ConfidenceFusionEngine (default mode="legacy_frames"; opt-in "time_aware"; gates 60/80)
  • EventEngine -> EvidenceCapture (annotated JPEG + EXIF) -> EventUploadQueue (data/events_queue.json)
  • Optional OCR (edge/ocr/provider.py — ocr_enabled=False)
  • MjpegStreamServer (:8001, Bearer JWT / X-API-Key)
          │  HTTP POST (X-API-Key non-browser device auth)
          ▼
[Backend Layer — backend/app/ (FastAPI, 68 OpenAPI paths / 73 HTTP ops + 4 WS = 77 endpoints)]
  • Auth: HS256 JWT (users) vs X-API-Key (edge), RBAC (ADMIN/AUTHORITY/VIEWER), IDOR guards
  • Middlewares: SecurityHeadersMiddleware (X-Request-ID, nosniff, DENY), AuthRateLimitMiddleware
  • Services: issue, incident, traffic, verification, consensus, road_chunking (500m default),
              spatial (PostGIS w/ Haversine fallback), insights, audit, notification, continuous_sensing
  • Static Mount: /data/evidence (UNAUTHENTICATED — flagged in Security Audit)
          │  SQLAlchemy async (asyncpg) / Alembic sync (psycopg2-binary)
          ▼
[Data Layer — PostgreSQL 16.16 (19 domain tables + alembic_version @ a1b2c3d4e5f6)]
  • Local DB: postgis extension ABSENT -> Haversine fallback active
  • Road chunks: lazily auto-seeded (206 Pune 500m segments) on first GET /api/chunks*
          │  REST + WebSocket (first-frame JWT auth; 4 channels)
          ▼
[Frontend Layer — frontend/ (Next.js 16.3.3 / React 19.2.8 / TS 5.9.3 / Tailwind v4)]
  • 20 page.tsx files (22 built static+dynamic routes)
  • Leaflet 1.9.4 (DOM-safe popups, Congestion Heatmap, 500m chunks) + Recharts 3.10.1
```

## 3. Mandatory Architectural Discrepancy Resolutions

| Topic | Master Context | Submitted PPT (8-pg PDF) | Actual Code & DB | Audit Verdict & Recommendation |
|---|---|---|---|---|
| **Road Chunking Size** | `~100m` | Not explicitly stated in current 8-page PDF (neither 100m nor 500m appears) | **`500.0 m` default** (`road_chunking_service.py:191`), `206` Pune chunks, UI hardcoded labels `"500m"` (`map/page.tsx`, `issues/page.tsx`, `analytics/page.tsx`), `chunk_size_m` configurable & unit-tested for `100m` | Standardize officially on **`500 m` for the SIH prototype** (already persisted, labeled, and fast), document `chunk_size_m=100` as future fine-grained config. |
| **Object Detection Model** | "YOLO" | **YOLOv11** (Slide 3) | **`YOLOv8n`** (`ultralytics==8.4.254`, `models/yolov8n.pt`); RDD2022 runs also use `YOLOv8n` | Update PPT Slide 3 to **YOLOv8n** (or actually train/benchmark YOLOv11 if claimed). |
| **Database Engine** | PostgreSQL + PostGIS | PostgreSQL (Slide 3) | **PostgreSQL 16.16** (`0` MongoDB references found anywhere in repo excluding venv/node_modules/data/models) | Consistent: **PostgreSQL/PostGIS only**. Install PostGIS or run `postgis.yml` in CI to close the runtime gap. |
| **OCR Engine** | PaddleOCR | PaddleOCR (Slide 3) | Wrapper supports `paddle`/`easyocr`; **`.env` sets `OCR_PROVIDER=easyocr`**, `OCR_ENABLED=false`, both commented out in `edge/requirements-ml.txt` | Reconcile `.env` with `requirements-ml.txt`; enable only with plate bbox detector. |
| **Legacy Doc Naming** | `SINGULARITY` | `SINGULARITY` | Code, `README.md`, `config.py`, DB name (`urbansense`), containers use **`UrbanSense AI`** | Document clearly as Team `SINGULARITY` / Platform `UrbanSense AI`. |

## 4. Confirmed Strengths & Weaknesses

- **Strengths:** Clean separation of Edge/Backend/Frontend, strict `edge_or_user`/`require_edge_device` auth boundaries, zero MongoDB/stack drift, explicit provenance tracking (`InferenceMode`, `gps_source`, `ai_mode`, `fusion_mode`), idempotent migrations with guarded PostGIS activation.
- **Weaknesses:** Lazy in-request `pg_insert` of 206 chunks with `echo=settings.debug` dumps 136 KB to stdout; `data/evidence/` static mount unauthenticated; `edge/` Docker build expects absent `models/road_damage.pt`; `.dockerignore` misses ~14.8 GB of local datasets.
