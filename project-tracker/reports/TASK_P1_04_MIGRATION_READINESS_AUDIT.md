# MIGRATION GRAPH & POSTGIS READINESS AUDIT — TASK-P1-04 FOLLOW-UP

**Audit Date:** `2026-12-22`  
**Audit Type:** Verification-Only (Zero Application Code Modified)  
**Target Environment:** Local macOS Host (`PostgreSQL 16.16 (Homebrew)`) + Repository (`main @ 8ed7324` + uncommitted working tree)

---

## Summary Verdict

| Audit Area | Verification Status | Outcome / Finding |
|---|---|---|
| **1. Alembic Migration Graph** | **VERIFIED** | Single head `a1b2c3d4e5f6`, single base `191f9df4f7fe`, 10-revision strictly linear chain, zero branches, all `upgrade`/`downgrade` callables intact. |
| **2. Database State (`urbansense` & `urbansense_test`)** | **VERIFIED** | `urbansense` at `a1b2c3d4e5f6 (head)` (`20` tables, `ix_issues_metadata_chunk_id` present, `road_chunks` table created with `0` rows at idle); `urbansense_test` schema managed by `Base.metadata.create_all()` (`19` tables, `alembic_version=NONE`, truncated between tests). Existing data preserved (`0` rows dropped). |
| **3. PostGIS Extension & Schema Objects** | **BLOCKED (ABSENT ON HOST)** | `postgis` binaries are NOT installed for local `PostgreSQL 16.16` (`pg_available_extensions` empty; `/opt/homebrew/share/postgresql@16/extension/*postgis*` missing). No `geography`/`geometry` columns, GiST indexes, or triggers exist on either DB locally. **Live PostGIS runtime remains `BLOCKED` / `NOT RUN` (not claimed tested).** |
| **4. Application Fallback (`spatial.py`, `issue_service.py`)** | **VERIFIED** | `postgis_available()` probes `SELECT PostGIS_Version()` safely; when `False`, `spatial_engine` returns `"haversine"` and `/api/system/spatial` reports `"engine": "haversine_fallback", "postgis_installed": false`. `distance_m_async()`, `within_m()`, `sync_geog_point()`, and `find_nearby_issues_postgis()` do NOT swallow SQL execution errors as Haversine fallback. |

---

## 1. Migration Graph Audit

### Exact Commands Executed
```bash
.venv/bin/alembic -c backend/alembic.ini heads --verbose
.venv/bin/alembic -c backend/alembic.ini current --verbose
.venv/bin/alembic -c backend/alembic.ini history --verbose
```

### Observed Outputs & Link Verification
- **Heads:** `['a1b2c3d4e5f6']` (single head — zero conflicting branches).
- **Base:** `['191f9df4f7fe']`.
- **Current DB Revision (`urbansense`):** `a1b2c3d4e5f6 (head)`.

| Order | Revision | `down_revision` | Migration File | `upgrade` / `downgrade` | Notes |
|---:|---|---|---|---|---|
| 1 | `191f9df4f7fe` | `None` (`<base>`) | `191f9df4f7fe_initial_schema.py` | `True` / `True` | Core initial schema |
| 2 | `2a3b4c5d6e7f` | `191f9df4f7fe` | `2a3b4c5d6e7f_add_audit_logs.py` | `True` / `True` | `audit_logs` + `events` uniqueness |
| 3 | `3a4b5c6d7e8f` | `2a3b4c5d6e7f` | `3a4b5c6d7e8f_postgis_geometry_columns.py` | `True` / `True` | **Fixed:** inspects `pg_available_extensions` before `CREATE EXTENSION IF NOT EXISTS postgis`; creates `geog`, GiST indexes, and `urbansense_sync_geog` triggers when binaries exist |
| 4 | `4b2c3d4e5f6a` | `3a4b5c6d7e8f` | `4b2c3d4e5f6a_add_sensing_sessions.py` | `True` / `True` | `sensing_sessions` table |
| 5 | `5a6b7c8d9e0f` | `4b2c3d4e5f6a` | `5a6b7c8d9e0f_add_incident_metadata.py` | `True` / `True` | `incidents.metadata_json` |
| 6 | `6a7b8c9d0e1f` | `5a6b7c8d9e0f` | `6a7b8c9d0e1f_add_ward_accuracy_resolutions.py` | `True` / `True` | `ward`, `gps_accuracy`, `issue_resolutions` |
| 7 | `7a8b9c0d1e2f` | `6a7b8c9d0e1f` | `7a8b9c0d1e2f_add_consensus_and_fusion_fields.py` | `True` / `True` | Consensus + fusion fields |
| 8 | `8a9b0c1d2e3f` | `7a8b9c0d1e2f` | `8a9b0c1d2e3f_add_classification_metadata.py` | `True` / `True` | `classification_json` on issues/events |
| 9 | `9b0c1d2e3f4a` | `8a9b0c1d2e3f` | `9b0c1d2e3f4a_add_v4_classifier_metadata.py` | `True` / `True` | `classifier_model_version` + indexes |
| 10 | `a1b2c3d4e5f6` | `9b0c1d2e3f4a` | `a1b2c3d4e5f6_postgis_spatial_and_road_chunks.py` | `True` / `True` | Persisted `road_chunks`, `ix_issues_metadata_chunk_id`, idempotent PostGIS backfill/triggers + `geog_line` |

- **Minor Documentation Observation (Non-Critical):** The module docstring of `3a4b5c6d7e8f_postgis_geometry_columns.py:8-10` still states *"The migration queries the `pg_extension` catalog"*, although the implementation was updated to query `pg_available_extensions` (and `pg_extension`) safely before `CREATE EXTENSION`. No code change required under verification-only rules.

---

## 2. Database State (`urbansense` vs `urbansense_test`)

Inspected directly via SQLAlchemy sync connections against PostgreSQL `16.16`:

| Check | `urbansense` (Dev DB) | `urbansense_test` (Pytest DB) |
|---|---|---|
| **Server Version** | `PostgreSQL 16.16 (Homebrew)` (`aarch64-apple-darwin27.2.0`) | `PostgreSQL 16.16 (Homebrew)` (`aarch64-apple-darwin27.2.0`) |
| **Current `alembic_version`** | `a1b2c3d4e5f6` (`head`) | `NONE` *(schema built via `Base.metadata.create_all()` in `backend/tests/conftest.py`)* |
| **Installed Extensions (`pg_extension`)** | `[('plpgsql', '1.0')]` | `[('plpgsql', '1.0')]` |
| **PostGIS Available (`pg_available_extensions`)** | `[]` | `[]` |
| **`geography`/`geometry` Columns (`information_schema.columns`)** | `[]` | `[]` |
| **GiST Spatial Indexes (`pg_indexes`)** | `[]` | `[]` |
| **`ix_issues_metadata_chunk_id`** | Present (`CREATE INDEX ix_issues_metadata_chunk_id ON public.issues USING btree (upper((metadata_json ->> 'chunk_id'::text)))`) | Absent *(migration-only functional index; `Base.metadata.create_all` builds ORM indexes)* |
| **Database Triggers (`information_schema.triggers`)** | `[]` | `[]` |
| **Public Table Count** | `20` (`alembic_version` + `19` domain tables incl. `road_chunks`) | `19` domain tables incl. `road_chunks` (`alembic_version` absent) |
| **`road_chunks` Row Count (Current Idle DB)** | `0` *(populated on-demand via `ensure_chunks_persisted()` on chunk API calls)* | `0` *(truncated after every test by `_clean` fixture; test runs verified `206` rows inserted)* |
| **Data Preservation** | Verified (`0` existing rows deleted/reset during `a1b2c3d4e5f6` or audit) | Dedicated ephemeral test DB (truncated per test by design) |

**ORM / Migration Code vs Actual Database Objects Distinction:**
- **Present in actual `urbansense` DB:** All `20` tables (`road_chunks` included) and `ix_issues_metadata_chunk_id`.
- **Present in migration/service code ONLY (absent from actual PG 16.16 DB due to missing PostGIS extension binaries):** `geog` (`geography(Point, 4326)`) columns across `SPATIAL_TABLES`, `road_chunks.geog_line` (`geography(LineString, 4326)`), `ix_*_geog_gist` indexes, `urbansense_sync_geog()` function, and `trg_*_sync_geog` triggers.

---

## 3. PostGIS Readiness Assessment

| Readiness Item | Status | Observed Evidence |
|---|---|---|
| Extension availability (`pg_available_extensions`) | **BLOCKED / UNAVAILABLE** | `[]` on PG `16.16`; Homebrew `postgis 3.7.0_1` cached bottle only provides files for `postgresql@18` & `@19`, and Docker is not installed. |
| PostGIS version (`SELECT PostGIS_Version()`) | **NOT INSTALLED** | Query fails on PG `16.16` (caught by `postgis_available()` probe returning `False`). |
| 6 spatial tables `geog` columns (`events`, `issues`, `incidents`, `gps_points`, `traffic_records`, `verification_records`) | **NOT CREATED LOCALLY (READY IN MIGRATIONS)** | Absent from local `information_schema.columns`; migration DDL in `3a4b5c6d7e8f` and `a1b2c3d4e5f6` creates `geography(Point, 4326)` cleanly when PostGIS binaries exist. |
| `urbansense_sync_geog()` & `trg_*_sync_geog` triggers | **NOT CREATED LOCALLY (READY IN MIGRATIONS)** | Absent from `information_schema.triggers`; defined in both `3a4b5c6d7e8f` and `a1b2c3d4e5f6`. |
| GiST spatial index definitions (`USING gist (geog)` / `geog_line`) | **STATICALLY VALID / NOT EXECUTED ON POSTGIS** | SQL syntax (`CREATE INDEX IF NOT EXISTS ix_{table}_geog_gist ON {table} USING gist (geog)`) verified; live `ST_DWithin` / GiST runtime execution remains **BLOCKED**. |

---

## 4. Application Fallback & Error-Handling Audit (`spatial.py` & `issue_service.py`)

Verified via code inspection and live probe against both `urbansense` and `urbansense_test`:
- **Live Probe Output:**
  - `urbansense`: `postgis_available= False`, `spatial_engine= haversine`, `/api/system/spatial`: `{'engine': 'haversine_fallback', 'postgis_installed': False, 'geometry_tables': [], 'gist_indexes': [], 'cluster_distance_meters': 50, ...}`
  - `urbansense_test`: Identical truthful `"haversine_fallback"` / `postgis_installed=False` report.
- **PostGIS Guarding:**
  - `postgis_available(db)` returns `False` when `settings.spatial_engine == "haversine"`, or checks `SELECT PostGIS_Version()` on a separate connection (`async with db.bind.connect()`) so failed probes never abort caller transactions or falsely report `"postgis"`.
  - In `backend/app/services/issue_service.py:112-151`, `ST_DWithin` (`find_nearby_issues_postgis`) and `sync_geog_point` execute **ONLY** when `use_postgis = await postgis_available(db)` is `True`; otherwise the explicit Haversine branch executes cleanly.
- **No Silent Swallowing of Spatial Query Errors:**
  - Once `postgis_available(db)` is `True`, `distance_m_async()`, `within_m()`, `sync_geog_point()`, and `find_nearby_issues_postgis()` execute PostGIS SQL directly **without** `try/except` fallbacks to Haversine — broken `geog` columns, bad SRIDs, or invalid spatial SQL propagate exceptions rather than masking failures as successful Haversine fallback.
- **Note for Future PostGIS Deployment / CI:**
  - `urbansense_test` (`conftest.py`) builds tables with `Base.metadata.create_all()` instead of Alembic; therefore, any future PostGIS CI/Docker test environment exercising `test_live_postgis_columns_srid_gist_proximity_and_distance` should ensure `alembic upgrade head` (or `ensure_postgis_schema`) has created the `geog` columns/GiST indexes on the target DB before running `find_nearby_issues_postgis` (which requires `geog IS NOT NULL` so GiST index `ix_issues_geog_gist` is used).

---

## 5. Audit Conclusion
- **Migration Graph Safety:** **VERIFIED** (`a1b2c3d4e5f6` single head, intact downgrade/upgrade chain, no critical migration safety issue found).
- **Database Integrity & Fallback Truthfulness:** **VERIFIED** across both `urbansense` and `urbansense_test`.
- **PostGIS Extension & GiST Runtime Execution:** **BLOCKED** locally (not available on Homebrew `postgresql@16` host and Docker absent; `NOT RUN` against PostGIS).
