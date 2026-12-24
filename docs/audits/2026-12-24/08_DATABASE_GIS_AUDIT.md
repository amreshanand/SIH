# 08 — DATABASE & GIS AUDIT

- **Engine Verified Live:** PostgreSQL `16.16` (Homebrew, `aarch64-apple-darwin27.2.0`), running on `127.0.0.1:5432`
- **Active Extensions (`pg_extension`):** **`plpgsql 1.0` ONLY — `postgis` IS NOT INSTALLED locally**

## 1. Schema & Migration Status

- **Alembic Revision Graph:** Strictly linear, **single head `a1b2c3d4e5f6`**, 10 migrations:
  `191f9df4f7fe` → `2a3b4c5d6e7f` → `3a4b5c6d7e8f` → `4b2c3d4e5f6a` → `5a6b7c8d9e0f` → `6a7b8c9d0e1f` → `7a8b9c0d1e2f` → `8a9b0c1d2e3f` → `9b0c1d2e3f4a` → **`a1b2c3d4e5f6` (head)**
- **`urbansense` DB (verified read-only):** At head `a1b2c3d4e5f6`, **20 tables** (`19` domain + `alembic_version`).
  - Live row snapshot (`2026-12-24 15:08`): `events=37`, `incidents=36`, `buses=1` (`BUS-001`), `sensing_sessions=1`, `road_chunks=0` *(lazily seeded to 206 rows on first GET `/api/chunks*`)*.
- **`urbansense_test` DB:** Isolated test DB used by pytest (`Base.metadata.create_all`, truncated per test; no `alembic_version` table).

## 2. PostGIS & Spatial Implementation Audit

- **`backend/app/services/spatial.py`:** Clean runtime detection (`postgis_available(db)` on separate connection so failed probe never aborts caller transaction), explicit `haversine_fallback` reporting via `/api/system/spatial`, parameterized `ST_Distance` / `ST_DWithin`, allowlisted `sync_geog_point` (`_ALLOWED_SPATIAL_TABLES` frozenset — no SQL injection!).
- **Migration `a1b2c3d4e5f6`:** Properly checks `pg_extension` & `pg_available_extensions` before creating `postgis`, `geography(Point,4326)`, `geography(LineString,4326)` on `road_chunks`, GiST indexes, and `urbansense_sync_geog()` triggers — plus `ix_issues_metadata_chunk_id` functional index!
- **Runtime Gap (`BLOCKED`):** Local Homebrew PG `16.16` lacks PostGIS extension binaries (`test_p1_04_postgis_and_chunks.py:101` skipped). `.github/workflows/postgis.yml` (`postgis/postgis:16-3.4`, roundtrip migrations, SRID/GiST/`ST_Distance`/`ST_DWithin`, fail-if-skipped) is YAML-valid but **not yet executed remotely**.

## 3. Road Chunking Audit (`500m` vs `100m`)

- **Default:** `RoadChunkService(chunk_size_m=500.0)` generates **206 Pune corridor segments** in `0.8 ms` from hardcoded `CORRIDOR_WAYPOINTS` (6 corridors).
- **Configurability:** `chunk_size_m=100.0` supported and unit-tested (`test_configurable_100m_chunk_granularity_vs_500m_default`).
- **Discrepancy:** Master Context proposed `~100m`; code/DB/UI implement `500m`; 8-page PPT PDF specifies neither.
- **Note on LineString geometry:** Chunks are straight 2-point segments between interpolated corridor waypoints (no OSM road-network snapping/map-matching or direction-of-travel awareness yet).

## 4. Database Issues Found

1. **`echo=settings.debug` (`session.py:12`):** Logs ~136 KB single-line SQL for the 206-chunk `pg_insert` (3,914 bind params), risking stdout pipe deadlocks in dev.
2. **Eager vs lazy chunk seeding:** `road_chunks` stays empty (`0` rows) until the first `GET /api/chunks*` request; recommend seeding via Alembic/CLI script instead of inside a read GET handler.
3. **Render free Postgres risk:** `render.yaml` provisions plain free PostgreSQL without guaranteed PostGIS.
4. **Alembic warning:** `alembic.ini` emits `DeprecationWarning: No path_separator found in configuration`.
