# Phase B Report (`TASK-B01`..`B04`) — PostGIS Readiness, Road Chunking & Backend Hardening

- **Project:** SINGULARITY — UrbanSense AI (`SIH26124`)
- **Date:** `2026-12-23`
- **Status:**
  - `TASK-B01`: `BLOCKED (RUNTIME)` — Local PG `16.16` lacks PostGIS extension binaries (`0` rows in `pg_available_extensions`)
  - `TASK-B02`: `DONE — TESTED` (Code & PG 16 API/chunking behavior verified; PostGIS `geog_line` awaits PostGIS host)
  - `TASK-B03`: `DONE — TESTED`
  - `TASK-B04`: `DONE — TESTED`

---

## 1. `TASK-B01` — PostGIS Runtime Readiness

- Verified PostgreSQL `16.16` on `127.0.0.1:5432` (`urbansense` and `urbansense_test`): `SELECT * FROM pg_available_extensions WHERE name LIKE 'postgis%'` returned **0 rows**.
- Verified Alembic state: single head `a1b2c3d4e5f6 (head)`, current `a1b2c3d4e5f6`.
- `backend/tests/test_p1_04_postgis_and_chunks.py` passes `6/7` non-PostGIS + SQL builder checks and cleanly skips (`BLOCKED`) `test_live_postgis_columns_srid_gist_proximity_and_distance`.

---

## 2. `TASK-B02` — Road Chunking & Spatial Intelligence Refinements (`BUG-025`)

- **500m vs 100m Clarification:** Kept the established `chunk_size_m=500.0` (`206` Pune corridor segments in `RoadChunk`) intact and explicitly documented its difference from the `~100m` master-context concept without silent mutation.
- **Corridor Snap Guard (`backend/app/services/road_chunking_service.py`, `issue_service.py`, `issues.py`):** Added `max_distance_m=500.0` check returning `in_corridor: bool` from `assign_chunk()`. Out-of-corridor events (verified with a Mumbai coordinate ~120 km away) record `in_corridor: False` and `chunk_id: None` instead of corrupting Pune road chunk PCI scores.
- **Chunk Summary, Details & Manifest Fixes (`chunks.py`, `road_chunking_service.py`):**
  - Computed `total_network_km` from actual `sum(c["length_m"]) / 1000.0` instead of hardcoded constant.
  - Added `confidence`, `first_seen`, `last_seen`, and `metadata_json` to `get_chunk_details()` issues.
  - Aligned `get_chunk_manifest()` damaged-surface classification taxonomy (`PATCH_FAILURE`, `SURFACE_WEAR`, etc.) alongside `POTHOLE`.

---

## 3. `TASK-B03` & `TASK-B04` — Schema Validation, `track_id` Parity (`BUG-024`) & Query Safety

- **Schema Hardening (`backend/app/schemas/{bus,incident,verification,event}.py`):** Enforced GPS bounds `[-90, 90]` / `[-180, 180]`, `allow_inf_nan=False`, ISO-8601 UTC normalization on `TelemetryCreate.timestamp`, `Literal[...]` enums, `max_length` constraints, and `fused_score` `0..100` bounds.
- **`BUG-024` Model Drift & Duplicate Bus Guard (`models/event.py`, `api/buses.py`, `api/sensing.py`):**
  - Updated `Event.track_id` ORM column from `Integer` to `BigInteger` matching Alembic `7a8b9c0d1e2f`.
  - Added duplicate `bus_number` `IntegrityError` handling -> HTTP `409`, replaced deprecated `.distinct(col)` queries in `_latest_gps_locations()` / `_latest_event_locations()` with deterministic window-function ranking (`func.row_number().over(...)`).

**Verification:** `backend/tests/test_sprint_phase_a_b_contracts.py` (`4/4 PASSED`), `test_p1_03_ingestion_atomicity.py` (`5/5 PASSED`), `test_p1_04_postgis_and_chunks.py` (`6 passed, 1 skipped`).
