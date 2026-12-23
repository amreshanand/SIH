from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class IncidentCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    incident_id: str = Field(min_length=1, max_length=50)
    incident_type: str = Field(min_length=1, max_length=50)
    bus_id: uuid.UUID
    camera_id: Optional[uuid.UUID] = None
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "HIGH"
    confidence: float = Field(ge=0.0, le=1.0)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    plate_text: Optional[str] = Field(default=None, max_length=30)
    plate_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    evidence_url: Optional[str] = Field(default=None, max_length=500)
    vehicle_track_id: Optional[uuid.UUID] = None


class IncidentResponse(BaseModel):
    id: uuid.UUID
    incident_id: str
    incident_type: str
    bus_id: uuid.UUID
    camera_id: Optional[uuid.UUID] = None
    severity: str
    confidence: float
    latitude: float
    longitude: float
    plate_text: Optional[str] = None
    plate_confidence: Optional[float] = None
    evidence_url: Optional[str] = None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class IncidentListResponse(BaseModel):
    incidents: list[IncidentResponse]
    total: int
