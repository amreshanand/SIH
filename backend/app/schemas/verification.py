from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class VerificationCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    issue_id: uuid.UUID
    bus_id: uuid.UUID | str = Field(min_length=1, max_length=64)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    detection_result: Literal["CLEAR", "DETECTED"]
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_url: Optional[str] = Field(default=None, max_length=500)


class VerificationResponse(BaseModel):
    id: uuid.UUID
    issue_id: uuid.UUID
    bus_id: uuid.UUID | str = Field(min_length=1, max_length=64)
    timestamp: datetime
    latitude: float
    longitude: float
    detection_result: str
    confidence: float
    evidence_url: Optional[str] = None
    result: str

    model_config = {"from_attributes": True}
