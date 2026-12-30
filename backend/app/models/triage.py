"""Case, triage session, safety rules, and rule hits ORM models."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, new_uuid, utc_now


class Case(Base):
    """Care navigation case linked to a pseudonymous subject or member."""

    __tablename__ = "cases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    subject_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    member_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("members.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    current_triage_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="open", nullable=False, index=True)
    recommended_facility_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("facilities.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class TriageSession(Base):
    """Individual triage evaluation run for a case."""

    __tablename__ = "triage_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    raw_input: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_input: Mapped[str | None] = mapped_column(Text, nullable=True)
    language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    extracted_symptoms_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    questions_asked_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    keyword_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    rules_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    llm_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    final_level: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    llm_status: Mapped[str] = mapped_column(String(24), default="ok", nullable=False)
    extraction_complete: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    open_question_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reasons_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class Rule(Base):
    """Versioned deterministic triage rule reviewed and approved by clinicians."""

    __tablename__ = "rules"
    __table_args__ = (
        UniqueConstraint("rule_code", "version", name="uq_rules_code_version"),
        Index("ix_rules_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    yaml_body: Mapped[str] = mapped_column(Text, nullable=False)
    approved_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class RuleHit(Base):
    """Record of a rule firing during a triage session."""

    __tablename__ = "rule_hits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    triage_session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("triage_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rule_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("rules.id", ondelete="SET NULL"), nullable=True, index=True
    )
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_version: Mapped[int] = mapped_column(Integer, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    matched_facts_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ClinicianFeedback(Base):
    """Clinician review feedback recorded against an anonymised triage session."""

    __tablename__ = "clinician_feedback"
    __table_args__ = (
        UniqueConstraint("triage_session_id", "clinician_user_id", name="uq_feedback_session_clinician"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    triage_session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("triage_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    clinician_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    judgment: Mapped[str] = mapped_column(String(32), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class VignetteLabel(Base):
    """Blind clinician label for an evaluation test vignette."""

    __tablename__ = "vignette_labels"
    __table_args__ = (
        UniqueConstraint("vignette_id", "clinician_user_id", name="uq_vignette_label_clinician"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    vignette_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    clinician_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chosen_level: Mapped[str] = mapped_column(String(16), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
