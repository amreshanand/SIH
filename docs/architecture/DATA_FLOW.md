# Data Flow

> **Purpose:** Step-by-step runtime data flow from video frame capture to authority resolution.  
> **Last Verified:** `2026-12-24`

```text
1. Frame + GPS Acquisition
   CameraFactory.create() reads BGR frame (optional FrameStabilizer).
   GPS provider supplies {lat, lon, speed, heading, accuracy, source, fixed}.

2. Inference & Tracking
   FrameInferenceEngine.infer(frame) -> (vehicles, defects)
     - vehicles/people: models/yolov8n.pt (PRETRAINED_MODEL_INFERENCE)
     - defects: models/road_damage.pt (empty when weights absent)
   [opt-in] ContainmentSuppressor suppresses nested same-class defect boxes (IoS/IoU).
   ByteTrackEngine.process() assigns persistent track IDs (IoU fallback).

3. Cascaded Defect Validation (edge/main.py:550-652)
   Stage 1: RoadSegmenter.is_on_drivable_road() (HSV + trapezoid ROI)
   Stage 2: AreaValidator.validate() (perspective bounds)
   Stage 3: Negative exclusion class filter
   Stage 4: TemporalValidator.update_frame() (legacy_frames | time_aware)
   Stage 5: ConfidenceFusionEngine.evaluate() -> [0, 100] score
            (< 60 REJECT | 60-79.99 HUMAN_REVIEW | >= 80 CONFIRMED_ISSUE)

4. Event, Evidence & Offline Queue
   EventEngine builds Event (uuid4 ID, cooldown, GPS + provenance metadata).
   EvidenceCapture saves annotated JPEG/WebP + EXIF GPS to data/evidence/.
   EventUploadQueue persists payload to data/events_queue.json (retry + backoff).

5. Backend Ingestion (X-API-Key)
   POST /api/evidence -> validates magic bytes / Pillow verify() -> returns URL.
   POST /api/events   -> idempotent check on event_id -> DB insert + Issue merge
                         (50m cluster radius via PostGIS ST_DWithin or Haversine)
                         + TrafficRecord (only if real vehicle telemetry present)
                         + 500m chunk assignment -> post-commit WS broadcast.

6. Authority Lifecycle & Multi-Bus Verification
   PATCH /api/issues/{id} & POST /api/issues/{id}/assign (ADMIN / AUTHORITY)
   POST /api/verification (edge_or_user) -> distinct-bus dedup:
     3 CLEAR    -> auto-RESOLVED
     2 DETECTED -> auto-REOPENED

7. Dashboard Visualization
   Next.js fetches REST APIs + subscribes to WS channels using first-frame JWT auth,
   updating KPIs, Leaflet GIS markers, Congestion Heatmap, and 500m Chunk PCI health.
```

## Incident Paths (Non-Defect)
- **`PEDESTRIAN_RISK`:** Road-zone-aware pixel proximity between tracked `person` and vehicle (`edge/main.py:_detect_pedestrian_risk`).
- **`RASH_DRIVING`:** 2D pixel velocity spike with `ego_gps_speed_kmh` metadata (`edge/main.py:_detect_rash_driving`).
- *Known issue (`AUD-012`):* Both heuristics need perspective calibration & cooldown tuning (live run emitted 36 alerts in ~30s).
