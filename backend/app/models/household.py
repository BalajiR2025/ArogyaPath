"""Synthetic household and member ORM models for ASHA mode."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, new_uuid, utc_now


class Household(Base):
    """Synthetic household profile managed by an ASHA worker."""

    __tablename__ = "households"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    asha_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    district: Mapped[str] = mapped_column(String(64), nullable=False)
    block: Mapped[str | None] = mapped_column(String(64), nullable=True)
    village_or_ward: Mapped[str | None] = mapped_column(String(64), nullable=True)
    income_band: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ration_card_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class Member(Base):
    """Pseudonymous synthetic household member profile."""

    __tablename__ = "members"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    household_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pseudonym: Mapped[str] = mapped_column(String(64), nullable=False)
    age_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sex: Mapped[str | None] = mapped_column(String(16), nullable=True)
    pregnancy_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    chronic_flags_json: Mapped[list[str] | dict[str, Any] | None] = mapped_column(
        JSON, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
