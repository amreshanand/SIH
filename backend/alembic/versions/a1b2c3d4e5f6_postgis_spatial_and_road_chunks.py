"""PostGIS spatial backfill/triggers and persisted road_chunks table.

Revision ID: a1b2c3d4e5f6
Revises: 9b0c1d2e3f4a
Create Date: 2026-12-22

Ensures existing upgraded databases receive:
1. Persisted `road_chunks` table (500m Pune segments, FE-GIS-005).
2. Functional index `ix_issues_metadata_chunk_id` for SQL pre-pagination filtering by `chunk_id`.
3. Corrected idempotent PostGIS extension activation (`CREATE EXTENSION IF NOT EXISTS postgis`
   when `pg_available_extensions` contains `postgis`), `geography(Point, 4326)` / `LineString`
   columns, GiST indexes, and `urbansense_sync_geog()` triggers across all spatial tables.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a1b2c3d4e5f6"
down_revision = "9b0c1d2e3f4a"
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


def _postgis_installed(connection) -> bool:
    row = connection.execute(
        sa.text("SELECT 1 FROM pg_extension WHERE extname = 'postgis'")
    ).fetchone()
    return bool(row)


def _postgis_available(connection) -> bool:
    row = connection.execute(
        sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'postgis'")
    ).fetchone()
    return bool(row)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("road_chunks"):
        op.create_table(
            "road_chunks",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("chunk_id", sa.String(length=32), nullable=False),
            sa.Column("corridor_id", sa.String(length=64), nullable=False),
            sa.Column("corridor_name", sa.String(length=150), nullable=False),
            sa.Column("chunk_name", sa.String(length=150), nullable=False),
            sa.Column("chainage", sa.String(length=64), nullable=False),
            sa.Column("chainage_start_m", sa.Float(), nullable=False),
            sa.Column("chainage_end_m", sa.Float(), nullable=False),
            sa.Column("length_m", sa.Float(), nullable=False),
            sa.Column("start_lat", sa.Float(), nullable=False),
            sa.Column("start_lon", sa.Float(), nullable=False),
            sa.Column("end_lat", sa.Float(), nullable=False),
            sa.Column("end_lon", sa.Float(), nullable=False),
            sa.Column("center_lat", sa.Float(), nullable=False),
            sa.Column("center_lon", sa.Float(), nullable=False),
            sa.Column("ward", sa.String(length=100), nullable=False),
            sa.Column("polyline", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=False,
            ),
        )
        op.create_index("ix_road_chunks_chunk_id", "road_chunks", ["chunk_id"], unique=True)
        op.create_index("ix_road_chunks_corridor_id", "road_chunks", ["corridor_id"])
        op.create_index("ix_road_chunks_ward", "road_chunks", ["ward"])

    # Speed up GET /api/issues?chunk_id=... SQL filtering before LIMIT/OFFSET.
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_issues_metadata_chunk_id "
        "ON issues ((upper(metadata_json ->> 'chunk_id')))"
    )

    if _postgis_installed(bind) or _postgis_available(bind):
        if not _postgis_installed(bind):
            op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        if _postgis_installed(bind):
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
            op.execute(
                "ALTER TABLE road_chunks ADD COLUMN IF NOT EXISTS geog_line "
                "geography(LineString, 4326)"
            )
            op.execute(
                "UPDATE road_chunks SET geog_line = ST_SetSRID("
                "ST_MakeLine(ST_MakePoint(start_lon, start_lat), ST_MakePoint(end_lon, end_lat)), 4326"
                ")::geography WHERE geog_line IS NULL"
            )
            op.execute(
                "CREATE INDEX IF NOT EXISTS ix_road_chunks_geog_line_gist "
                "ON road_chunks USING gist (geog_line)"
            )
    else:
        print(
            "PostGIS extension binaries unavailable on PostgreSQL server — "
            "road_chunks and chunk SQL index applied; PostGIS geog/GiST columns skipped."
        )


def downgrade() -> None:
    bind = op.get_bind()
    op.execute("DROP INDEX IF EXISTS ix_issues_metadata_chunk_id")
    if _postgis_installed(bind):
        op.execute("DROP INDEX IF EXISTS ix_road_chunks_geog_line_gist")
        op.execute("ALTER TABLE road_chunks DROP COLUMN IF EXISTS geog_line")
    inspector = sa.inspect(bind)
    if inspector.has_table("road_chunks"):
        op.drop_index("ix_road_chunks_ward", table_name="road_chunks")
        op.drop_index("ix_road_chunks_corridor_id", table_name="road_chunks")
        op.drop_index("ix_road_chunks_chunk_id", table_name="road_chunks")
        op.drop_table("road_chunks")
