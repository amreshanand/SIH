# Environment Configuration Reference

> **Purpose:** Verified reference of environment variables read from `.env` by `backend/app/core/config.py` and `edge/config/settings.py`.  
> **Security Rule:** Never commit `.env` or print secret values in logs, issues, or reports.

## General & Environment Guards
| Variable | Example / Default | Description |
|---|---|---|
| `PROJECT_NAME` | `UrbanSense AI` | Display name in API/health |
| `ENVIRONMENT` | `development` | `development \| testing \| production` (must match `PRODUCTION`) |
| `PRODUCTION` | `false` | When `true`, rejects `DEMO_MODE=true`, weak secrets, and wildcard CORS |
| `DEBUG` | `true` | Enables uvicorn reload and SQLAlchemy `echo` (**set `false` in prod/pipes**) |
| `DEMO_MODE` | `false` | Gates demo seed/reset & continuous simulated sensing (forbidden in production) |

## Auth, Secrets & CORS
| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | *(required strong)* | HS256 JWT signing key (`openssl rand -hex 32`) |
| `EDGE_API_KEY` | *(required strong)* | Backend expected key for `X-API-Key` device auth |
| `BACKEND_API_KEY` | *(must match `EDGE_API_KEY`)* | Edge client header value sent to backend |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | JWT expiry (minutes) |
| `BOOTSTRAP_ADMIN_USERNAME` / `PASSWORD` | *(empty)* | Optional one-time production admin bootstrap (password >= 12 chars) |
| `CORS_ORIGINS` | `http://localhost:3000,...` | Comma-separated origins (note: remove hardcoded LAN IP default `11.6.3.45` before prod) |

## Database & Spatial
| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://.../urbansense` | Async SQLAlchemy URL (`postgres://` auto-normalized) |
| `DATABASE_URL_SYNC` | `postgresql+psycopg2://.../urbansense` | Sync Alembic URL |
| `SPATIAL_ENGINE` | `auto` | `auto \| postgis \| haversine` |
| `CLUSTER_DISTANCE_METERS` | `50` | Spatial issue merge radius |
| `VERIFICATION_CLEAR_THRESHOLD` | `3` | Distinct buses needed to auto-resolve |
| `VERIFICATION_REOPEN_THRESHOLD` | `2` | Distinct buses needed to reopen |

## Edge Camera, GPS, Models & Validation
| Variable | Default | Notes |
|---|---|---|
| `BUS_ID` | `BUS-001` | Device identifier attached to events |
| `VIDEO_SOURCE` | `phone` | `phone \| webcam \| file \| rtsp \| youtube` |
| `VIDEO_FILE_PATH` | `data/videos/front.mp4` | Used when `VIDEO_SOURCE=file` |
| `PHONE_STREAM_URL` / `PHONE_GPS_URL` | `http://192.168.1.100:8080/...` | MJPEG / GPS receiver endpoints |
| `RTSP_FRONT_URL` | *(empty)* | RTSP URL when `VIDEO_SOURCE=rtsp` |
| `MULTI_CAMERA_ENABLED` | `false` | Enables `CAM_{REAR,LEFT,RIGHT,CABIN}_{SOURCE,URL}` config |
| `GPS_MODE` | `phone` | `phone \| nmea \| simulated` |
| `GPS_ALLOW_SIMULATED_FALLBACK` | `true` | Falls back to route simulation when primary GPS unavailable |
| `YOLO_MODEL_PATH` | `models/yolov8n.pt` | Vehicle & person detector (present) |
| `ROAD_DAMAGE_MODEL_PATH` | `models/road_damage.pt` | Road-defect detector (intentionally absent) |
| `OCR_ENABLED` / `OCR_PROVIDER` | `false` / `off` (`easyocr` in local `.env`) | Keep `false` until plate detector + OCR deps installed |
| `TEMPORAL_VALIDATOR_MODE` | `legacy_frames` | Opt-in: `time_aware` |
| `CONFIDENCE_FUSION_MODE` | `legacy_frames` | Opt-in: `time_aware` (thresholds `60.0 / 80.0` unchanged) |
| `NESTED_SUPPRESSION_ENABLED` | `false` | Opt-in IoS/IoU nested defect suppression |

## Frontend (`NEXT_PUBLIC_*` — baked at build time)
| Variable | Default | Description |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Backend REST origin |
| `NEXT_PUBLIC_WS_URL` | *(derived / Render URL)* | WebSocket origin |
| `NEXT_PUBLIC_DEMO_MODE` | `false` | Must stay `false` in production |
