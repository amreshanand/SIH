from __future__ import annotations

from pathlib import Path
from typing import Optional

from pydantic import PrivateAttr
from pydantic_settings import BaseSettings

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent


class Settings(BaseSettings):
    # General
    project_name: str = "UrbanSense AI"
    environment: str = "development"  # development | testing | production
    debug: bool = True
    demo_mode: bool = False

    # Initial Production Admin Provisioning (never set defaults here)
    bootstrap_admin_username: str = ""
    bootstrap_admin_password: str = ""
    _env_conflict: Optional[str] = PrivateAttr(default=None)

    # Backend
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    secret_key: str = "change-me-to-a-random-secret-key"
    access_token_expire_minutes: int = 1440

    # Database
    database_url: str = "postgresql+asyncpg://urbansense:urbansense@localhost:5432/urbansense"
    database_url_sync: str = "postgresql+psycopg2://urbansense:urbansense@localhost:5432/urbansense"

    # Spatial
    cluster_distance_meters: int = 50
    min_events_for_issue: int = 1
    verification_clear_threshold: int = 3
    verification_reopen_threshold: int = 2
    observation_dedup_window_seconds: int = 30
    # Minimum seconds between verifications from DISTINCT buses (0 = disabled).
    # Enables an anti-burst guard without slowing the deterministic demo.
    verification_separation_seconds: int = 0
    # auto | postgis | haversine
    spatial_engine: str = "auto"

    # Edge
    edge_api_key: str = "urbansense-edge-key-change-me"

    # Edge / AI capability modes (single source of truth mirrored in .env).
    # UrbanSense is a REAL-inference platform: there is no mock detection mode.
    # These fields are REPORTED to the frontend so it can label data truthfully.
    gps_mode: str = "phone"           # phone | nmea | simulated
    yolo_model_path: str = "models/yolov8n.pt"
    road_damage_model_path: str = "models/road_damage.pt"
    classifier_v2_model_path: str = "models/classification/artifacts/v2/road_issue_classifier_v2.pt"
    classifier_v3_exp_model_path: str = "models/classification/v3/artifacts/road_issue_classifier_v3_exp.pt"
    classifier_v4_model_path: str = "models/classification/v4/artifacts/road_issue_classifier_v4.pt"
    ocr_provider: str = "off"         # paddle | easyocr | off
    ocr_enabled: bool = False
    video_source: str = "phone"       # phone | webcam | file | youtube
    gps_allow_simulated_fallback: bool = True
    rash_driving_enabled: bool = True
    bus_id: str = "BUS-001"
    camera_position: str = "FRONT"    # FRONT | REAR | LEFT | RIGHT | CABIN
    # GPS NMEA receiver settings.
    gps_nmea_device: str = "/dev/ttyUSB0"
    gps_nmea_baudrate: int = 9600
    gps_nmea_host: str = ""
    gps_nmea_port: int | None = None
    # URL of the YouTube live stream the edge pipeline embeds (youtube video source).
    youtube_live_url: str = ""
    youtube_rear_url: str = ""
    youtube_left_url: str = ""
    youtube_right_url: str = ""
    youtube_cabin_url: str = ""

    # Per-camera video configuration surfaced to the Live Command Center.
    front_camera_id: str = "BUS-001-CAM-FRONT"
    front_camera_name: str = "Front Road Camera"
    front_camera_type: str = "OUTSIDE"
    front_stream_url: str = ""
    front_source_mode: str = "LIVE"
    inside_camera_id: str = "BUS-001-CAM-INSIDE"
    inside_camera_name: str = "Inside Cabin Camera"
    inside_camera_type: str = "INSIDE"
    inside_stream_url: str = ""
    inside_source_mode: str = "RECORDED_DEMO"

    # Rate limiting
    login_rate_limit_per_minute: int = 5
    event_rate_limit_per_minute: int = 120

    # CORS
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://11.6.3.45:3000"

    # Production guard
    production: bool = False

    # Evidence
    evidence_dir: str = "data/evidence"
    evidence_retention_days: int = 30
    evidence_max_upload_bytes: int = 10 * 1024 * 1024

    # Notification
    notification_provider: str = "inapp"

    @property
    def is_demo_allowed(self) -> bool:
        """Demo mode is strictly forbidden whenever production mode is active."""
        return bool(self.demo_mode and not self.production)

    @property
    def project_root(self) -> Path:
        return PROJECT_ROOT

    def resolve_path(self, relative: str) -> Path:
        p = Path(relative)
        if p.is_absolute():
            return p
        return PROJECT_ROOT / p

    def model_post_init(self, __context) -> None:
        env_explicit = "environment" in self.model_fields_set
        prod_explicit = "production" in self.model_fields_set
        env_norm = (self.environment or "development").strip().lower()

        if env_explicit and prod_explicit:
            if (env_norm == "production" and not self.production) or (
                env_norm != "production" and self.production
            ):
                self._env_conflict = (
                    f"Conflicting configuration: ENVIRONMENT={env_norm} cannot be combined with PRODUCTION={self.production}."
                )
        elif self.production and not env_explicit and env_norm == "development":
            env_norm = "production"
        elif env_norm == "production" and not prod_explicit:
            self.production = True

        self.environment = env_norm

        # Render and other clouds provide postgres:// or postgresql://
        # asyncpg requires postgresql+asyncpg:// and SQLAlchemy 2.1+ requires
        # postgresql+psycopg2:// to bind psycopg2-binary explicitly.
        url = self.database_url
        if url.startswith("postgres://"):
            self.database_url = url.replace("postgres://", "postgresql+asyncpg://", 1)
            self.database_url_sync = url.replace("postgres://", "postgresql+psycopg2://", 1)
        elif url.startswith("postgresql://") and not url.startswith("postgresql+"):
            self.database_url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
            self.database_url_sync = url.replace("postgresql://", "postgresql+psycopg2://", 1)
        elif url.startswith("postgresql+asyncpg://"):
            sync_val = self.database_url_sync
            if not sync_val or sync_val.startswith("postgresql+psycopg2://"):
                self.database_url_sync = url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)
            elif sync_val.startswith("postgres://"):
                self.database_url_sync = sync_val.replace("postgres://", "postgresql+psycopg2://", 1)
            elif sync_val.startswith("postgresql://") and not sync_val.startswith("postgresql+"):
                self.database_url_sync = sync_val.replace("postgresql://", "postgresql+psycopg2://", 1)
            else:
                self.database_url_sync = url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)
        elif self.database_url_sync.startswith("postgresql://") and not self.database_url_sync.startswith("postgresql+"):
            self.database_url_sync = self.database_url_sync.replace("postgresql://", "postgresql+psycopg2://", 1)

    model_config = {
        "env_file": str(PROJECT_ROOT / ".env"),
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }


settings = Settings()


_WEAK_SECRET_VALUES = {
    "change-me-to-a-random-secret-key",
    "urbansense-edge-key-change-me",
    "test-secret-key-not-for-production",
    "ci-secret-key",
    "secret",
    "changeme",
    "dev-secret",
}

_WEAK_ADMIN_PASSWORDS = {
    "admin",
    "admin123",
    "auth123",
    "view123",
    "password",
    "password123",
    "12345678",
    "123456789012",
    "changeme",
    "changeme1234",
    "qwerty123456",
}


def validate_bootstrap_admin_credentials(username: str, password: str) -> None:
    """Validate optional initial production admin credentials without logging them."""
    uname = (username or "").strip()
    pwd = password or ""
    if not uname and not pwd:
        return
    if len(uname) < 3:
        raise RuntimeError(
            "BOOTSTRAP_ADMIN_USERNAME must be at least 3 characters when provisioning an admin."
        )
    if len(pwd) < 12 or pwd.strip().lower() in _WEAK_ADMIN_PASSWORDS or pwd.strip().lower() == uname.lower():
        raise RuntimeError(
            "BOOTSTRAP_ADMIN_PASSWORD must be at least 12 characters and must not be a weak or demo password."
        )


def validate_config(cfg: Optional[Settings] = None) -> None:
    """Fail fast on insecure, conflicting, or half-configured deploys.

    Development/testing defaults remain usable locally, while PRODUCTION=true
    enforces strong signing secrets, explicit CORS origins, non-default DB
    credentials, and disallows DEMO_MODE.
    """
    target = cfg or settings
    env_norm = (target.environment or "development").strip().lower()
    if target._env_conflict:
        raise RuntimeError(target._env_conflict)
    if env_norm not in {"development", "testing", "production"}:
        raise RuntimeError(
            "Invalid ENVIRONMENT setting; expected 'development', 'testing', or 'production'."
        )
    if target.production and env_norm != "production":
        raise RuntimeError(
            "Conflicting configuration: PRODUCTION=true cannot be combined with a non-production ENVIRONMENT."
        )
    if env_norm == "production" and not target.production:
        raise RuntimeError(
            "Conflicting configuration: ENVIRONMENT=production cannot be combined with PRODUCTION=false."
        )

    if not target.database_url:
        raise RuntimeError("DATABASE_URL is required.")

    effective_prod = bool(target.production or env_norm == "production")
    if effective_prod:
        if target.demo_mode:
            raise RuntimeError(
                "PRODUCTION=true cannot be combined with DEMO_MODE=true."
            )

        secret = (target.secret_key or "").strip()
        if (
            not secret
            or secret in _WEAK_SECRET_VALUES
            or secret.startswith("GENERATE_WITH")
            or len(secret) < 32
        ):
            raise RuntimeError(
                "PRODUCTION=true requires an explicit SECRET_KEY of at least 32 characters."
            )

        edge_key = (target.edge_api_key or "").strip()
        if (
            not edge_key
            or edge_key in _WEAK_SECRET_VALUES
            or edge_key.startswith("GENERATE_WITH")
            or len(edge_key) < 32
        ):
            raise RuntimeError(
                "PRODUCTION=true requires an explicit EDGE_API_KEY of at least 32 characters."
            )

        if ":urbansense@" in target.database_url or ":urbansense@" in target.database_url_sync:
            raise RuntimeError(
                "PRODUCTION=true cannot use default development database credentials in DATABASE_URL."
            )

        origins = [o.strip() for o in (target.cors_origins or "").split(",") if o.strip()]
        if not origins or "*" in origins:
            raise RuntimeError(
                "PRODUCTION=true requires explicit CORS_ORIGINS (wildcard '*' is not permitted)."
            )

        validate_bootstrap_admin_credentials(
            target.bootstrap_admin_username,
            target.bootstrap_admin_password,
        )
