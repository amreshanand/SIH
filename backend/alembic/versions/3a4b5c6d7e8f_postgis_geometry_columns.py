"""postgis geometry columns (guarded)

Revision ID: 3a4b5c6d7e8f
Revises: 2a3b4c5d6e7f
Create Date: 2026-08-27

Adds optional GEOGRAPHY(Point,4326) columns and GiST indexes to spatial
entities WHEN the PostGIS extension is available. The migration queries the
pg_extension catalog; if PostGIS is not installed it logs a notice and adds
nothing (the application keeps using the haversine fallback), so upgrading on
a plain database never fails.
"""
import sqlalchemy as sa
from alembic import op

revision = '3a4b5c6d7e8f'
down_revision = '2a3b4c5d6e7f'
branch_labels = None
depends_on = None

SPATIAL_TABLES = [
    "events",
    "issues",
    "incidents",
    "gps_points",
    "traffic_records",
    "verification_records",
]


def _postgis_installed(connection) -> bool:
    try:
        row = connection.execute(
            sa.text("SELECT 1 FROM pg_extension WHERE extname = 'postgis'")
        ).fetchone()
        return bool(row)
    except Exception:
        return False


def _postgis_available(connection) -> bool:
    try:
        row = connection.execute(
            sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'postgis'")
        ).fetchone()
        return bool(row)
    except Exception:
        return False


_SYNC_TRIGGER_FN_SQL = """
CREATE OR REPLACE FUNCTION urbansense_sync_geog() RETURNS trigger AS $$
BEGIN
    IF NEW.latitude IS NOT NULL AND NEW.longitude IS NOT NULL THEN
        NEW.geog := ST_SetSRID(ST_MakePoint(NEW.longitude, NEW.latitude), 4326)::geography;
    ELSE
        NEW.geog := NULL;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


def upgrade() -> None:
    bind = op.get_bind()
    # Check extension catalog availability BEFORE attempting CREATE EXTENSION so
    # fresh PostGIS-capable databases enable PostGIS automatically instead of
    # skipping when CREATE EXTENSION hasn't been executed externally yet.
    if not _postgis_installed(bind) and not _postgis_available(bind):
        print(
            "PostGIS extension binaries unavailable on this PostgreSQL server — "
            "skipping geog columns (runtime Haversine fallback active)."
        )
        return

    if not _postgis_installed(bind):
        op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        if not _postgis_installed(bind):
            print("PostGIS extension could not be enabled at migration time.")
            return

    op.execute(_SYNC_TRIGGER_FN_SQL)

    for table in SPATIAL_TABLES:
        op.execute(
            f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS geog "
            "geography(Point, 4326)"
        )
        op.execute(
            f"UPDATE {table} SET geog = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography "
            "WHERE geog IS NULL AND longitude IS NOT NULL AND latitude IS NOT NULL"
        )
        op.execute(
            f"CREATE INDEX IF NOT EXISTS ix_{table}_geog_gist ON {table} USING gist (geog)"
        )
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_sync_geog ON {table}")
        op.execute(
            f"CREATE TRIGGER trg_{table}_sync_geog "
            f"BEFORE INSERT OR UPDATE OF latitude, longitude ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION urbansense_sync_geog()"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if not _postgis_installed(bind):
        return
    for table in reversed(SPATIAL_TABLES):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_sync_geog ON {table}")
        op.execute(f"DROP INDEX IF EXISTS ix_{table}_geog_gist")
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS geog")
    op.execute("DROP FUNCTION IF EXISTS urbansense_sync_geog()")
