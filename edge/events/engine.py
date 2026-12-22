from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from edge.gps.base import GPSData
from edge.inference.result import InferenceResult
from edge.utils.logger import log


@dataclass
class Event:
    event_id: str
    event_type: str
    bus_id: str
    camera_id: str
    severity: str
    confidence: float
    latitude: float
    longitude: float
    source: str = "EDGE_AI"
    evidence_url: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "bus_id": self.bus_id,
            "camera_id": self.camera_id,
            "severity": self.severity,
            "confidence": self.confidence,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "source": self.source,
            "evidence_url": self.evidence_url,
            "metadata_json": self.metadata,
            "timestamp": self.timestamp,
        }


class EventEngine:
    """Emits infrastructure events from temporally-confirmed real detections.

    Design (real-inference only):
    * Temporal confirmation — an event is emitted only when the same class is
      observed across ``min_observations`` frames within ``temporal_window``.
    * Tracking-aware dedup — a road defect that keeps producing detections is
      reported once per cluster/period; stable track IDs prevent duplicate
      emergencies for the same physical object.

    There is no mocked event source. All events derive from Detection objects
    produced by the real inference engine.
    """

    SEVERITY_ORDER = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
    DEFAULT_SEVERITY_MAP = {
        "pothole": "HIGH",
        "longitudinal_crack": "MEDIUM",
        "transverse_crack": "MEDIUM",
        "alligator_crack": "HIGH",
        "edge_break": "HIGH",
        "rutting": "MEDIUM",
        "surface_wear": "LOW",
        "road_crack": "LOW",
        "patch_failure": "MEDIUM",
        "utility_cover_damage": "CRITICAL",
    }

    def __init__(
        self,
        bus_id: str,
        camera_id: str,
        min_confidence: float = 0.5,
        temporal_window: float = 3.0,
        min_observations: int = 2,
        cluster_distance_meters: float = 50.0,
    ) -> None:
        self.bus_id = bus_id
        self.camera_id = camera_id
        self.min_confidence = min_confidence
        self.temporal_window = temporal_window
        self.min_observations = min_observations
        self.cluster_distance_meters = cluster_distance_meters
        # class -> list of observations (confidence, timestamp, area_ratio).
        self._pending: dict[tuple[str, int | None], list[dict[str, Any]]] = {}
        # (class_name, track_id) -> last emission time (cooldown so persistent
        # defects aren't re-reported repeatedly without suppressing distinct tracks).
        self._last_emit: dict[tuple[str, int | None], float] = {}
        self._event_counter = 0

    def process_detection(
        self,
        detection: InferenceResult,
        gps: GPSData | None,
        frame_width: int = 640,
        frame_height: int = 480,
        bus_count: int = 1,
        existing_severity: str | None = None,
        *,
        temporally_confirmed: bool = False,
        observation_count: int | None = None,
        confirmed_confidence: float | None = None,
        timestamp: float | None = None,
    ) -> Event | None:
        effective_conf = (
            confirmed_confidence
            if (temporally_confirmed and confirmed_confidence is not None)
            else detection.confidence
        )
        if effective_conf < self.min_confidence:
            return None

        key: tuple[str, int | None] = (detection.class_name, detection.track_id)
        now = timestamp if timestamp is not None else time.time()

        # Cooldown: do not re-emit the same (class, track_id) until temporal_window
        # elapses since its last emission. Separate track IDs remain independent.
        last_emit = self._last_emit.get(key)
        if last_emit is not None and (now - last_emit) < self.temporal_window:
            self._pending[key] = []
            return None

        if temporally_confirmed:
            avg_conf = effective_conf
            obs_count = max(1, int(observation_count)) if observation_count is not None else 1
            max_area_ratio = detection.area / (frame_width * frame_height)
        else:
            observations = self._pending.setdefault(key, [])
            observations.append(
                {
                    "confidence": detection.confidence,
                    "timestamp": now,
                    "bbox": detection.bbox,
                    "area": detection.area,
                }
            )

            cutoff = now - self.temporal_window
            self._pending[key] = [o for o in observations if o["timestamp"] > cutoff]

            if len(self._pending[key]) < self.min_observations:
                return None

            batch = self._pending[key]
            avg_conf = sum(o["confidence"] for o in batch) / len(batch)
            obs_count = len(batch)
            max_area_ratio = max(
                (o["area"] / (frame_width * frame_height)) for o in batch
            )

        severity = self.score_severity(
            class_name=detection.class_name,
            confidence=avg_conf,
            area_ratio=max_area_ratio,
            observation_count=obs_count,
            bus_count=bus_count,
            existing_severity=existing_severity,
        )

        self._event_counter += 1
        event_id = f"EVT-{int(now)}-{self._event_counter:04d}-{uuid.uuid4().hex[:8].upper()}"
        lat = gps.latitude if gps else 0.0
        lon = gps.longitude if gps else 0.0

        event = Event(
            event_id=event_id,
            event_type=detection.class_name.upper(),
            bus_id=self.bus_id,
            camera_id=self.camera_id,
            severity=severity,
            confidence=avg_conf,
            latitude=lat,
            longitude=lon,
            metadata={
                "observations": obs_count,
                "bbox": detection.bbox,
                "track_id": detection.track_id,
                "source_model": getattr(detection, "source_model", "mock"),
                "gps_source": gps.source if gps else "UNKNOWN",
                "area_ratio": round(max_area_ratio, 4),
            },
        )

        self._pending[key] = []
        self._last_emit[key] = now
        log.info(
            "[EVENT] %s confirmed (conf=%.2f, sev=%s, obs=%d, track=%s)",
            event.event_type,
            avg_conf,
            severity,
            obs_count,
            detection.track_id,
        )
        return event

    def score_severity(
        self,
        class_name: str,
        confidence: float,
        area_ratio: float,
        observation_count: int,
        bus_count: int = 1,
        existing_severity: str | None = None,
    ) -> str:
        # The class's base severity is the floor — a confirmed real detection of
        # e.g. a pothole should never be downgraded below HIGH just because the
        # defect box is small. Confidence, coverage and observation count can
        # only raise (never lower) the severity.
        base = self.DEFAULT_SEVERITY_MAP.get(class_name, "MEDIUM")
        if existing_severity in self.SEVERITY_ORDER and (
            self.SEVERITY_ORDER[existing_severity] > self.SEVERITY_ORDER[base]
        ):
            # A backend-confirmed open issue already raised the bar for this
            # location (e.g. reported by another bus); never downgrade it.
            base = existing_severity
        level = self.SEVERITY_ORDER.get(base, 1)

        if confidence >= 0.92:
            level = min(level + 1, 3)
        if area_ratio > 0.15:
            level = min(level + 1, 3)
        if observation_count >= 4:
            level = min(level + 1, 3)
        # Cross-bus confirmation: multiple distinct buses reporting the same
        # location is strong evidence the defect is real and severe.
        if bus_count >= 2:
            level = min(level + 1, 3)
        if bus_count >= 3:
            level = min(level + 1, 3)

        return {0: "LOW", 1: "MEDIUM", 2: "HIGH", 3: "CRITICAL"}[level]
