from __future__ import annotations

from sqlalchemy import Float, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database.base import BaseModel, TimestampMixin


class RoadChunk(BaseModel, TimestampMixin):
    """Persisted 500-meter Pune corridor road segment for linear referencing and GIS queries."""

    __tablename__ = "road_chunks"

    chunk_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    corridor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    corridor_name: Mapped[str] = mapped_column(String(150), nullable=False)
    chunk_name: Mapped[str] = mapped_column(String(150), nullable=False)
    chainage: Mapped[str] = mapped_column(String(64), nullable=False)
    chainage_start_m: Mapped[float] = mapped_column(Float, nullable=False)
    chainage_end_m: Mapped[float] = mapped_column(Float, nullable=False)
    length_m: Mapped[float] = mapped_column(Float, nullable=False)
    start_lat: Mapped[float] = mapped_column(Float, nullable=False)
    start_lon: Mapped[float] = mapped_column(Float, nullable=False)
    end_lat: Mapped[float] = mapped_column(Float, nullable=False)
    end_lon: Mapped[float] = mapped_column(Float, nullable=False)
    center_lat: Mapped[float] = mapped_column(Float, nullable=False)
    center_lon: Mapped[float] = mapped_column(Float, nullable=False)
    ward: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    polyline: Mapped[list] = mapped_column(JSONB, nullable=False)
