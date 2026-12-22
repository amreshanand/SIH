from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from backend.app.schemas.classification import ClassificationEvidence


class IssueResponse(BaseModel):
    id: uuid.UUID
    issue_id: str
    issue_type: str
    severity: str
    confidence: float
    latitude: float
    longitude: float
    first_seen: datetime
    last_seen: datetime
    observation_count: int
    affected_road: Optional[str] = None
    department: Optional[str] = None
    status: str
    ward: Optional[str] = None
    consensus_level: Optional[str] = "DETECTED"
    fused_confidence_score: Optional[float] = 0.0
    unique_bus_count: Optional[int] = 1
    distinct_buses_observed: Optional[list[str]] = []
    road_mask_overlap_ratio: Optional[float] = None
    track_age_frames: Optional[int] = None
    metadata_json: Optional[dict[str, Any]] = None
    classification: Optional[ClassificationEvidence] = None
    evidence_urls: Optional[list[str]] = []
    chunk_id: Optional[str] = None
    chunk_name: Optional[str] = None
    chunk_chainage: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class IssueListResponse(BaseModel):
    issues: list[IssueResponse]
    total: int


class IssueUpdate(BaseModel):
    status: Optional[
        Literal[
            "OPEN",
            "DETECTED",
            "CONFIRMED",
            "ASSIGNED",
            "IN_PROGRESS",
            "PENDING_VERIFICATION",
            "RESOLVED",
            "REOPENED",
        ]
    ] = None
    severity: Optional[Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]] = None
    department: Optional[str] = Field(default=None, min_length=1, max_length=100)
    affected_road: Optional[str] = Field(default=None, min_length=1, max_length=255)


class IssueAssignmentCreate(BaseModel):
    authority_id: uuid.UUID
    notes: Optional[str] = Field(default=None, max_length=1000)


class IssueAssignmentResponse(BaseModel):
    id: uuid.UUID
    issue_id: uuid.UUID
    authority_id: uuid.UUID
    notes: Optional[str] = None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
