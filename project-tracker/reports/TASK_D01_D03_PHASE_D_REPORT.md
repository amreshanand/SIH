# Phase D Report (`TASK-D01`, `TASK-D02`, `TASK-D03`) — Edge Runtime Reliability, GPS & Evidence Queue

- **Project:** SINGULARITY — UrbanSense AI (`SIH26124`)
- **Date:** `2026-12-23`
- **Status:** `DONE — TESTED (UNIT / LOCAL VIDEO HARNESS; LIVE CAMERA & HARDWARE GPS PENDING)`

---

## 1. `TASK-D01` — Edge Runtime Reliability & Heartbeat Observability (`FE-EDGE-021`)

- **Memory Bounds (`edge/main.py`):** Bounded `_unique_vehicles` tracking history to max `2000` entries and pruned stale `_track_motion` buffers older than `30s` to prevent unbounded RAM growth during long transit shifts.
- **Component & Heartbeat Telemetry (`edge/main.py`, `edge/edge_state.py`):**
  - Updated `_heartbeat_loop()` to transmit `edge_state.snapshot()`, `frame_latency_ms`, `inference_latency_ms`, `tracking_latency_ms`, `models` availability dictionary, `ai_mode`, and `gps_source` in sensing session updates (`/api/sensing/sessions/{id}/update`).
  - Ensured `EdgePipeline._inference_availability()` and `_gps_source_label()` gracefully handle minimal unit-test stubs while reporting true unloaded/degraded states at runtime.

---

## 2. `TASK-D02` — Runtime GPS Fallback Provenance & Recovery (`FE-EDGE-013`, `FE-EDGE-014`)

- Updated `EdgePipeline._current_gps()` (`edge/main.py`) so loss of primary Phone/NMEA GPS cleanly switches to `SimulatedGPSProvider` fallback ONLY when `settings.gps_allow_simulated_fallback` is true, marking `edge_state.component("GPS")` degraded (`primary ... failed -> SIMULATED fallback`), and automatically switches back to primary + marks `ONLINE` when primary hardware/phone fix returns.
- Added `_gps_source_label()` reporting `"simulated"` whenever fallback is active instead of claiming primary `"phone"`/`"nmea"` provenance.

---

## 3. `TASK-D03` — Binary Evidence Upload & Queue Recovery (`FE-EDGE-015`, `FE-EDGE-017`)

- Verified `EdgePipeline._queue_event()`, `_upload_evidence_file()`, and `EventUploadQueue` persistence (`_retry_timestamps`, `_dead_letters`, `UPLOADING` crash recovery, bounded `_states`, `_`-key sanitization) through both standalone Edge unit tests and live FastAPI ASGI outage/recovery tests (`TASK-F01` / `TASK-F03`).

**Verification:** `edge/tests/test_sprint_edge_c_d.py` (`3/3 PASSED`), full non-ML Edge suite (`54/54 PASSED`), `backend/tests/test_sprint_f01_camera_to_dashboard.py` (`PASSED`).
