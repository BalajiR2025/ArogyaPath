"""SQLAlchemy models for per-key-alias daily LLM quota tracking and privacy-safe call logs."""

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class LLMDailyUsage(Base):
    """Per-provider, per-key-alias daily request, failure, and cooldown state (no prompt/key stored)."""

    __tablename__ = "llm_daily_usage"
    __table_args__ = (
        UniqueConstraint("provider", "key_alias", "usage_date", name="uq_llm_daily_provider_key_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    key_alias: Mapped[str] = mapped_column(String(64), nullable=False, default="default", index=True)
    usage_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failure_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="healthy")
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(256), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class LLMCallLog(Base):
    """Privacy-safe per-call log: stores only provider, key alias, model, latency, and outcome."""

    __tablename__ = "llm_call_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    key_alias: Mapped[str] = mapped_column(String(64), nullable=False, default="default", index=True)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    outcome: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )
