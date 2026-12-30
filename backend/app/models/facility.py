"""Facility and capability ORM models."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, new_uuid, utc_now


class Facility(Base):
    """Health facility metadata with verification timestamp and coordinates."""

    __tablename__ = "facilities"
    __table_args__ = (
        Index("ix_facilities_lat_lon", "lat", "lon"),
        Index("ix_facilities_district_major_class", "district", "is_major", "facility_class"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    facility_type: Mapped[str] = mapped_column(String(48), nullable=False)
    facility_class: Mapped[str] = mapped_column(
        String(32), default="clinic", nullable=False, index=True
    )
    confidence_tier: Mapped[str] = mapped_column(
        String(16), default="mapped", nullable=False, index=True
    )
    district: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    pincode: Mapped[str | None] = mapped_column(String(12), nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    is_24x7: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_major: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    accepts_108: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    schemes_supported_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    sources_json: Mapped[list[dict[str, str]] | None] = mapped_column(JSON, nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    hospital_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    hospital_reported_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    verified_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_verified: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class FacilityCapability(Base):
    """Capability availability entry for a health facility."""

    __tablename__ = "facility_capabilities"
    __table_args__ = (
        UniqueConstraint("facility_id", "capability_code", name="uq_facility_capability"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    facility_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("facilities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    capability_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_verified: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
