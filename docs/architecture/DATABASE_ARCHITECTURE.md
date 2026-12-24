# Database & GIS Architecture

> **Purpose:** Schema, Alembic migration chain, and PostGIS vs Haversine behavior verified against live PostgreSQL `16.16`.  
> **Last Verified:** `2026-12-24`

## 1. Tables (`20` in `urbansense`: `19` Domain + `alembic_version`)
All domain tables use UUID primary keys (`BaseModel`):
`buses`, `cameras`, `routes`, `gps_points`, `events`, `issues`, `issue_events`, `issue_assignments`, `issue_resolutions`, `incidents`, `vehicle_tracks`, `traffic_records`, `evidence`, `verification_records`, `users`, `notifications`, `audit_logs`, `sensing_sessions`, `road_chunks`, plus `alembic_version`.

Live row snapshot (`2026-12-24 15:08`, reflecting active `s005` Edge run): `events=37`, `incidents=36`, `buses=1`, `sensing_sessions=1`, `road_chunks=0` *(lazily populated with `206` rows on first `GET /api/chunks*`)*.

## 2. Linear Alembic Migration Chain (Single Head)
`191f9df4f7fe` (initial) → `2a3b4c5d6e7f` (audit logs + idempotency) → `3a4b5c6d7e8f` (PostGIS guarded) → `4b2c3d4e5f6a` (sensing sessions) → `5a6b7c8d9e0f` (incident metadata) → `6a7b8c9d0e1f` (ward/resolutions) → `7a8b9c0d1e2f` (consensus/fusion) → `8a9b0c1d2e3f` (classification JSON) → `9b0c1d2e3f4a` (V4 version col) → **`a1b2c3d4e5f6` (head: `road_chunks`, `ix_issues_metadata_chunk_id`, PostGIS triggers/GiST)**.

## 3. PostGIS vs Haversine Fallback (`backend/app/services/spatial.py`)
- Local Homebrew PostgreSQL `16.16` has only `plpgsql 1.0` (**no PostGIS binaries**).
- `postgis_available(db)` probes on a separate connection so a failed probe never aborts the caller transaction.
- When absent, `spatial.py` falls back explicitly to Haversine (reported truthfully by `GET /api/system/spatial` as `"engine": "haversine_fallback"`).
- When PostGIS is present (Docker `postgis/postgis:16-3.4` or CI `.github/workflows/postgis.yml`), migration `a1b2c3d4e5f6` enables `postgis`, adds `geography(Point, 4326)` and `geography(LineString, 4326)` columns, creates GiST indexes, and installs `urbansense_sync_geog()` triggers.

## 4. Known DB Operational Risks
- `backend/app/database/session.py:12` sets `echo=settings.debug`, flooding ~136 KB SQL on the 206-chunk `pg_insert` (`AUD-005`).
- `road_chunks` uses lazy seeding inside `GET /api/chunks*` instead of a migration/CLI seed.
- `render.yaml` uses free Postgres (PostGIS not guaranteed).
