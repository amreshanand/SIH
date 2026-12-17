# UrbanSense AI

**Turning Every Bus into a Mobile Urban Sensor**

UrbanSense AI transforms public transport buses into mobile urban sensing units. Using onboard Edge AI to analyze multiple camera streams, the system detects road defects, analyzes traffic, identifies incidents, attaches GPS coordinates, and sends actionable intelligence to a centralized command platform.

## Architecture

```
Phone Camera → Edge AI Laptop → YOLO + ByteTrack + OCR → Event Engine
                                                           ↓
                                          GPS + Timestamp + Evidence Image
                                                           ↓
                                                    FastAPI Backend
                                                           ↓
                                                  PostgreSQL/PostGIS
                                                           ↓
                                            ┌──────────────┴──────────────┐
                                            ↓                             ↓
                                     GIS Command Center            Authority Portal
                                     (Map + Dashboard)             (Issue Workflow)
                                            ↓                             ↓
                                       Verification ← ← ← ← ← ← ← ← ← ←
                                            ↓
                                         RESOLVED
```

## Quick Start (Local Development)

### Terminal 1 — Backend
```bash
source .venv/bin/activate && cd backend && python run.py
```

### Terminal 2 — Frontend
```bash
cd frontend && npm run dev
```

### Verification
```bash
curl http://localhost:8000/api/system/health
```

### Optional: Edge AI Sensing (Terminal 3)
```bash
source .venv/bin/activate && python edge/main.py
```

### Optional: Seed Demo Data
```bash
curl -X POST http://localhost:8000/api/demo/seed
```

## Access

| Service | URL |
|---------|-----|
| Dashboard | http://localhost:3000 |
| Backend API | http://localhost:8000 |
| API Docs | http://localhost:8000/docs |

## Configuration

Copy `.env.example` to `.env` and configure:

| Variable | Description | Default |
|----------|-------------|---------|
| `VIDEO_SOURCE` | `phone`, `webcam`, or `file` | `phone` |
| `PHONE_STREAM_URL` | Phone camera MJPEG URL | `http://192.168.1.100:8080/video` |
| `GPS_MODE` | `phone` or `simulated` | `simulated` |
| `MODEL_MODE` | `real` or `mock` | `mock` |
| `DEMO_MODE` | Enable demo mode | `false` |

## Phone Dashcam Setup

1. Install an MJPEG camera app on your phone (e.g., IP Webcam for Android)
2. Start the camera server on your phone
3. Note the IP address and port
4. Set `PHONE_STREAM_URL=http://<phone-ip>:<port>/video` in `.env`
5. Set `VIDEO_SOURCE=phone` in `.env`

## Input Modes

| Mode | Source | Use Case |
|------|--------|----------|
| Phone | Live camera over WiFi | Primary demo |
| Webcam | Laptop built-in camera | Fallback |
| File | Pre-recorded video files | Demo/testing |

## Edge AI Pipeline

```
Frame → Resize → YOLO Detection → Tracking → Event Engine → GPS → Evidence → Backend
```

- **Detection**: YOLOv8n (nano) for vehicles, custom model for road defects
- **Tracking**: ByteTrack for multi-object tracking
- **OCR**: PaddleOCR for number plate recognition
- **GPS**: Phone GPS or simulated route following
- **Evidence**: Annotated images with metadata overlay

## Demo Commands

```bash
# Seed demo data
curl -X POST http://localhost:8000/api/demo/seed

# Create a live event
curl -X POST http://localhost:8000/api/events -H "Content-Type: application/json" -d '{
  "event_id": "EVT-001",
  "event_type": "POTHOLE",
  "bus_id": "<bus-uuid>",
  "severity": "HIGH",
  "confidence": 0.93,
  "latitude": 18.5204,
  "longitude": 73.8567,
  "source": "EDGE_AI"
}'

# Update issue status
curl -X PATCH http://localhost:8000/api/issues/<issue-id> -H "Content-Type: application/json" -d '{"status": "IN_PROGRESS"}'

# Assign issue to authority
curl -X POST http://localhost:8000/api/issues/<issue-id>/assign -H "Content-Type: application/json" -d '{"authority_id": "<user-uuid>"}'

# Verify issue resolution
curl -X POST http://localhost:8000/api/verification -H "Content-Type: application/json" -d '{
  "issue_id": "<issue-uuid>",
  "bus_id": "<bus-uuid>",
  "latitude": 18.5204,
  "longitude": 73.8567,
  "detection_result": "CLEAR",
  "confidence": 0.95
}'
```

## Issue Lifecycle

```
OPEN → ASSIGNED → IN_PROGRESS → PENDING_VERIFICATION → RESOLVED
  ↑                                                           ↓
  └──────────────────── REOPENED ← ← ← ← ← ← ← ← ← ← ← ← ←
```

## Spatial Clustering

Multiple buses detecting the same issue are automatically merged into a single issue using configurable distance thresholds (default: 50m). This prevents duplicate complaints.

## Features

- **Real-time GPS tracking** of fleet vehicles
- **AI-powered detection** of road defects, traffic congestion, pedestrian risk
- **Evidence capture** with annotated images and metadata
- **Authority routing** based on issue type (road maintenance, drainage, traffic police)
- **Automatic verification** — future bus observations verify if issues are resolved
- **Duplicate prevention** — spatial clustering prevents duplicate issues
- **WebSocket real-time updates** — dashboard receives live alerts
- **Privacy-first** — video processed at edge, only metadata sent to server

## Image Classification Lifecycle (Separate from 9-Class YOLO)

UrbanSense AI runs an auxiliary image-level classifier alongside—but decoupled from—its primary 9-class YOLOv8 road-damage detector and ByteTrack tracker:

| Model Version | Taxonomy | Architecture | Deployment Status | Primary Role |
| :--- | :--- | :--- | :--- | :--- |
| **`v2.0.0`** | 4 classes (pothole, damaged road, broken sign, illegal parking) | `mobilenet_v3_large` | **`PRODUCTION_BASELINE`** | Active calibrated production classifier |
| **`v3.0.0-experimental`** | 4 classes (multi-domain Kaggle + RAD) | `mobilenet_v3_small` | `EXPERIMENTAL` | Shadow domain-generalization baseline |
| **`v4.0.0`** | 5 classes (`POTHOLE`, `DAMAGED_ROAD`, `BROKEN_ROAD_SIGN`, `ILLEGAL_PARKING`, **`CLEAN_ROAD`**) + `OUT_OF_SCOPE`/`UNKNOWN` | `mobilenet_v3_large` (ROI) | **`EXPERIMENTAL`** *(clean-road FP `8.21%`, speed-breaker FP `2.22%`, `Macro-F1 0.8695`; held experimental because `DAMAGED_ROAD` recall `49.09%` < `65%` gate)* | YOLO ROI pipeline (`edge/inference/roi_extractor.py` + `edge/inference/issue_classifier_v4.py`) |

Reproducible V4 pipeline commands (`models/classification/.venv`):

```bash
python -m models.classification.v4.source_v4_data
python -m models.classification.v4.extract_frames_v4
python -m models.classification.v4.build_v4_dataset
python -m models.classification.v4.train_v4
python -m models.classification.v4.evaluate_v4
```

## Tech Stack

| Component | Technology |
|-----------|-----------|
| Edge AI | Python, OpenCV, YOLOv8, ByteTrack, PaddleOCR |
| Backend | Python, FastAPI, SQLAlchemy, Pydantic |
| Database | PostgreSQL, PostGIS |
| Frontend | Next.js, React, TypeScript, Tailwind CSS |
| Streaming | MJPEG WebSocket |
| Deployment | Docker Compose |

## Project Structure

```
urbansense-ai/
├── edge/          # Edge AI pipeline (runs on laptop)
├── backend/       # FastAPI backend + database
├── frontend/      # Next.js dashboard
├── models/        # AI model weights
├── data/          # Videos, GPS routes, evidence
├── scripts/       # Setup, seeding, model download
└── docker-compose.yml
```

## License

SIH 2026 Prototype — Educational use only.

---

**"A public transport bus becomes a mobile AI sensor that detects urban problems, understands their location and severity, informs the responsible authority, and continuously verifies whether the city actually fixed them."**
