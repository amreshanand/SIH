from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BusCreate(BaseModel):
    bus_number: str = Field(min_length=1, max_length=50)
    route_id: Optional[uuid.UUID] = None
    status: Literal["ACTIVE", "INACTIVE", "MAINTENANCE"] = "ACTIVE"


class TelemetryCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    speed: Optional[float] = Field(default=None, ge=0.0)
    heading: Optional[float] = Field(default=None, ge=0.0, le=360.0)
    timestamp: Optional[str] = Field(default=None, max_length=50)

    @field_validator("timestamp")
    @classmethod
    def _normalize_timestamp(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        parsed = datetime.fromisoformat(v.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()


class BusResponse(BaseModel):
    id: uuid.UUID
    bus_number: str
    route_id: Optional[uuid.UUID] = None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class BusLocationResponse(BaseModel):
    """Last-known location for a bus (from its most recent event/GPS fix)."""
    bus_id: str
    bus_number: str
    status: str
    route_id: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    speed: Optional[float] = None
    heading: Optional[float] = None
    last_updated: Optional[str] = None
    source: Optional[str] = None


class CameraResponse(BaseModel):
    id: uuid.UUID
    bus_id: uuid.UUID
    position: str
    status: str
    stream_url: Optional[str] = None

    model_config = {"from_attributes": True}


class RouteCreate(BaseModel):
    route_name: str
    start_stop: str
    end_stop: str
    stops: Optional[Any] = None
    distance_km: Optional[float] = None
    scheduled_duration_min: Optional[int] = None


class RouteResponse(BaseModel):
    id: uuid.UUID
    route_name: str
    start_stop: str
    end_stop: str
    stops: Optional[Any] = None
    distance_km: Optional[float] = None
    scheduled_duration_min: Optional[int] = None
    created_at: datetime

    model_config = {"from_attributes": True}
