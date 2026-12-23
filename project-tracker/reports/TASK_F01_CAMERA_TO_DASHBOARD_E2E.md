# TASK-F01 / F02 / F03 — Camera-to-Dashboard End-to-End, Verification & Failure Recovery Report

- **Project:** SINGULARITY — UrbanSense AI (`SIH26124`)
- **Tasks Covered:** `TASK-F01` (Local Video-to-Dashboard E2E), `TASK-F02` (Multi-Bus Verification Proximity & Conflict Logic), `TASK-F03` (Outage & Upload Retry Recovery)
- **Date:** `2026-12-23`
- **Status:** `DONE — TESTED (CONTROLLED LOCAL VIDEO + SYNTHETIC DETECTIONS)` — Live `.pt` YOLO inference and physical camera hardware remain `BLOCKED` (`BUG-001`).

---

## 1. Honest Scope Statement

Because `torch`, `ultralytics`, and `.pt` weights are absent in the local environment (`BUG-001`), end-to-end verification in `backend/tests/test_sprint_f01_camera_to_dashboard.py` deliberately uses:
1. **Real local MP4 video decoding:** `FileVideoSource` + `cv2.VideoCapture` reading `frontend/public/videos/road_pothole_inspection.mp4` (`360x640`, `340` frames, `25.0` fps) across 20 sequential frames.
2. **Explicit synthetic detection injection (`_NoYolo`):** Injects normalized `InferenceResult(class_name="pothole", confidence=0.92, bbox=(220, 210, 380, 310), source_model="synthetic-f01-test")` onto real decoded video frames.
3. **Real downstream pipeline:** `ByteTrackEngine` (IoU persistence) → `RoadSegmenter` (perspective/HSV road check) → `AreaValidator` → `TemporalValidator` (15-frame confirmation) → `ConfidenceFusionEngine` → `EventEngine` → `EvidenceCapture` (real JPEG + WebP encoding) → `EventUploadQueue` (disk-persisted JSON) → simulated network outage retry → real FastAPI ASGI HTTP client (`POST /api/evidence` + `POST /api/events`) → PostgreSQL `16.16` (`urbansense_test`) → `/data/evidence/{file}` HTTP 200 byte delivery → post-commit `ws_manager.broadcast("events", ...)` → `AUTHORITY` `POST /api/issues/{id}/assign` → 3 independent municipal buses `POST /api/verification` (`CLEAR`) → `Issue.status == "RESOLVED"` + `IssueResolution` timeline row.

---

## 2. Code Fixes Supporting F01–F03

- **GPS Verification Proximity Guard (`backend/app/services/verification_service.py`, `backend/app/api/verification.py`):**
  - Enforced proximity check using `backend.app.services.spatial._haversine_m` against `max(250.0, cluster_distance_meters * 5.0)`. Out-of-range verification submissions return `rejected_out_of_range` (`HTTP 422`) and write 0 database rows (`test_sprint_phase_a_b_contracts.py`).
- **Verification Timeline Completeness (`backend/app/services/verification_service.py`):**
  - Added append-only `IssueResolution` creation (`FLEET_VERIFIED_RESOLVE` / `FLEET_VERIFIED_REOPEN` / `FLEET_CONFIRMED`) whenever multi-bus verification transitions an `Issue.status`, ensuring `GET /api/issues/{id}/timeline` stays synchronized with `Issue.status`.

---

## 3. Executed Tests & Verified Assertions

1. `backend/tests/test_sprint_f01_camera_to_dashboard.py::test_f01_local_video_pipeline_failure_recovery_and_authority_lifecycle`: **`PASSED`**
   - Verified `FileVideoSource.open()` & 20-frame processing produces `1` confirmed `POTHOLE` track & `1` queued event with real `.jpg` + `.webp` evidence.
   - Verified transient `httpx.ConnectError` outage marks item `FAILED` with backoff without dropping queue item or fabricating `evidence_url`.
   - Verified retry succeeds after outage recovery (`POST /api/evidence` -> `201`, `POST /api/events` -> `201`, `/data/evidence/...` -> `200`, `Issue.evidence_urls` hydrated in `GET /api/issues`).
   - Verified post-commit `new_event` WebSocket broadcast, `ROAD_MAINTENANCE` authority assignment (`201`), 3-bus `CLEAR` verification -> `RESOLVED`, and `IssueResolution(to_status="RESOLVED")`.
2. `backend/tests/test_verification.py`: **`6/6 PASSED`**
   - Includes new `test_conflicting_bus_observations_require_clear_threshold_and_write_timeline`: 1 `DETECTED` + 2 `CLEAR` buses stay non-resolved below threshold `3`; 3rd distinct `CLEAR` bus transitions to `RESOLVED` and persists `IssueResolution`.
3. `backend/tests/test_sprint_phase_a_b_contracts.py`: **`4/4 PASSED`** (includes >5km verification rejection `422` + `0` DB rows written).
