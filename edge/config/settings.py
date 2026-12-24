from __future__ import annotations

from enum import Enum
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings


class VideoSourceType(str, Enum):
    PHONE = "phone"
    WEBCAM = "webcam"
    FILE = "file"
    YOUTUBE = "youtube"
    RTSP = "rtsp"
    OFF = "off"


class GPSMode(str, Enum):
    PHONE = "phone"
    NMEA = "nmea"
    SIMULATED = "simulated"


class CameraPosition(str, Enum):
    FRONT = "FRONT"
    REAR = "REAR"
    LEFT = "LEFT"
    RIGHT = "RIGHT"
    CABIN = "CABIN"


class OCRProviderType(str, Enum):
    PADDLE = "paddle"
    EASYOCR = "easyocr"
    OFF = "off"


class ModelMode(str, Enum):
    REAL = "real"
    MOCK = "mock"


PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    project_name: str = "UrbanSense AI"
    debug: bool = True
    model_mode: ModelMode = ModelMode.REAL
    stabilization_enabled: bool = False
    auto_clear_verification_enabled: bool = True
    clear_verification_radius_m: float = 50.0

    edge_host: str = "0.0.0.0"
    edge_port: int = 8001
    phone_stream_url: str = "http://192.168.1.100:8080/video"
    phone_gps_url: str = "http://192.168.1.100:8080/gps"
    video_source: VideoSourceType = VideoSourceType.PHONE
    video_file_path: str = "data/videos/rad_front.mp4"
    rtsp_front_url: str = ""
    youtube_live_url: str = ""
    youtube_rear_url: str = ""
    youtube_left_url: str = ""
    youtube_right_url: str = ""
    youtube_cabin_url: str = ""

    # Multi-camera architecture (Phase 3).
    # Front is mandatory; rear/left/right/cabin are optional. Each position maps
    # to its own source type + URL so a single bus can fuse up to 5 feeds.
    # Examples: multi_camera_enabled=true, cam_rear_source=rtsp,
    #           cam_rear_url=rtsp://192.168.1.20:554/Streaming/Channels/102
    multi_camera_enabled: bool = False
    cam_front_source: str = ""  # fall back to video_source when empty
    cam_front_url: str = ""
    cam_rear_source: str = "off"
    cam_rear_url: str = ""
    cam_left_source: str = "off"
    cam_left_url: str = ""
    cam_right_source: str = "off"
    cam_right_url: str = ""
    cam_cabin_source: str = "off"
    cam_cabin_url: str = ""

    inference_fps: int = 10
    inference_batch_size: int = 1
    # Models may be pre-exported to onnx / tensorrt / torchscript for speed.
    inference_engine_format: str = ""  # "", onnx, tensorrt, torchscript
    frame_width: int = 640
    frame_height: int = 480

    # Real inference models (MANDATORY — there is no mock mode).
    yolo_model_path: str = "models/yolov8n.pt"
    road_damage_model_path: str = "models/road_damage.pt"
    confidence_threshold: float = 0.4
    road_defect_confidence_threshold: float = 0.5

    # Real OCR (optional; real backends only).
    ocr_enabled: bool = False
    ocr_provider: OCRProviderType = OCRProviderType.OFF

    # Real GPS. "phone" or "nmea" are the production providers; "simulated"
    # is an explicit fallback/dev mode.
    gps_mode: GPSMode = GPSMode.PHONE
    gps_simulated_route: str = "data/gps/pune_route.json"
    gps_update_interval: float = 1.0
    # NMEA receiver settings (used when gps_mode = nmea).
    gps_nmea_device: str = "/dev/ttyUSB0"
    gps_nmea_baudrate: int = 9600
    gps_nmea_host: str = ""
    gps_nmea_port: int | None = None
    # Whether to transparently fall back to the simulated route if the primary
    # real GPS source is unavailable. Honest labeling is preserved (the event
    # carries gps_source=SIMULATED).
    gps_allow_simulated_fallback: bool = True
    # Route history: how many recent fixes to retain per bus (for heatmaps and
    # recovery). Older fixes beyond this are pruned from memory.
    gps_route_history_max: int = 1000
    # Maximum age (seconds) before a NMEA fix is considered stale / unavailable.
    gps_nmea_max_age: float = 5.0

    bus_id: str = "BUS-001"
    camera_position: CameraPosition = CameraPosition.FRONT

    stream_width: int = 640
    stream_height: int = 360
    stream_quality: int = 80

    evidence_dir: str = "data/evidence"
    evidence_retention_days: int = 30
    evidence_archive_enabled: bool = True
    evidence_archive_dir: str = "data/evidence/archive"
    evidence_max_width: int = 1280
    evidence_thumbnail_width: int = 320

    event_min_confidence: float = 0.5
    event_temporal_window: float = 3.0
    event_min_observations: int = 2
    cluster_distance_meters: float = 50.0

    # Temporal validation (defaults preserve exact production legacy behavior;
    # set temporal_validator_mode="time_aware" for experimental FPS-aware validation).
    temporal_validator_mode: str = "legacy_frames"
    temporal_min_consecutive_frames: int = 5
    temporal_min_track_age_frames: int = 15
    temporal_min_track_age_seconds: float = 0.40
    temporal_window_seconds: float = 3.0
    temporal_max_frame_gap_seconds: float = 0.35
    temporal_purge_timeout_seconds: float = 4.0

    # Nested-box / duplicate containment suppression (opt-in experimental — OFF in prod).
    nested_suppression_enabled: bool = False
    nested_suppression_ios_threshold: float = 0.70
    nested_suppression_iou_dup_threshold: float = 0.65

    # Confidence fusion (defaults preserve exact legacy production behavior;
    # set confidence_fusion_mode="time_aware" for experimental FPS-aware scoring).
    confidence_fusion_mode: str = "legacy_frames"
    confidence_fusion_track_age_saturation_seconds: float = 1.0
    confidence_fusion_consecutive_saturation_seconds: float = 1.0 / 3.0
    confidence_fusion_reject_threshold: float = 60.0
    confidence_fusion_review_threshold: float = 80.0

    @model_validator(mode="after")
    def _validate_experimental_edge_settings(self) -> "Settings":
        if self.temporal_validator_mode not in ("legacy_frames", "time_aware"):
            raise ValueError(
                f"Invalid temporal_validator_mode={self.temporal_validator_mode!r}; "
                "expected 'legacy_frames' or 'time_aware'"
            )
        if self.temporal_min_consecutive_frames < 1:
            raise ValueError("temporal_min_consecutive_frames must be >= 1")
        if self.temporal_min_track_age_frames < 1:
            raise ValueError("temporal_min_track_age_frames must be >= 1")
        if self.temporal_window_seconds <= 0:
            raise ValueError("temporal_window_seconds must be > 0")
        if self.temporal_min_track_age_seconds < 0:
            raise ValueError("temporal_min_track_age_seconds must be >= 0")
        if self.temporal_min_track_age_seconds > self.temporal_window_seconds:
            raise ValueError(
                "temporal_min_track_age_seconds must be <= temporal_window_seconds"
            )
        if self.temporal_max_frame_gap_seconds <= 0:
            raise ValueError("temporal_max_frame_gap_seconds must be > 0")
        if self.temporal_purge_timeout_seconds <= 0:
            raise ValueError("temporal_purge_timeout_seconds must be > 0")
        if not (0.0 < self.nested_suppression_ios_threshold <= 1.0):
            raise ValueError("nested_suppression_ios_threshold must be in (0.0, 1.0]")
        if not (0.0 < self.nested_suppression_iou_dup_threshold <= 1.0):
            raise ValueError("nested_suppression_iou_dup_threshold must be in (0.0, 1.0]")
        if self.confidence_fusion_mode not in ("legacy_frames", "time_aware"):
            raise ValueError(
                f"Invalid confidence_fusion_mode={self.confidence_fusion_mode!r}; "
                "expected 'legacy_frames' or 'time_aware'"
            )
        if self.confidence_fusion_track_age_saturation_seconds <= 0.0:
            raise ValueError("confidence_fusion_track_age_saturation_seconds must be > 0")
        if self.confidence_fusion_consecutive_saturation_seconds <= 0.0:
            raise ValueError("confidence_fusion_consecutive_saturation_seconds must be > 0")
        if not (0.0 <= self.confidence_fusion_reject_threshold <= self.confidence_fusion_review_threshold <= 100.0):
            raise ValueError(
                "Fusion thresholds must satisfy 0.0 <= reject <= review <= 100.0"
            )
        return self

    # Rash-driving detection (real, rule-based on tracked motion).
    rash_driving_enabled: bool = True

    traffic_detection_threshold: int = 5
    traffic_congestion_threshold: int = 5

    event_upload_max_retries: int = 5
    event_upload_batch_size: int = 10

    backend_url: str = "http://localhost:8000"
    backend_api_key: str = "urbansense-edge-key-change-me"
    secret_key: str = ""
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    model_config = {
        "env_file": str(PROJECT_ROOT / ".env"),
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    @property
    def project_root(self) -> Path:
        return PROJECT_ROOT

    def resolve_path(self, relative: str) -> Path:
        p = Path(relative)
        if p.is_absolute():
            return p
        return PROJECT_ROOT / p


settings = Settings()
