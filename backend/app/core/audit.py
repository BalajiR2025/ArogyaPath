"""Append-only, SHA-256 hash-chained audit log repository."""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.auth import AuditLog

GENESIS_HASH = "0" * 64


@dataclass(frozen=True, slots=True)
class AuditVerificationResult:
    """Result of verifying the full audit log hash chain."""

    valid: bool
    checked_count: int
    broken_at_id: int | None = None
    reason: str | None = None


def canonicalize_payload(payload: dict[str, Any]) -> str:
    """Serialize an audit payload deterministically into canonical JSON."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _normalize_utc(dt: datetime) -> datetime:
    """Ensure a datetime is timezone-aware in UTC (SQLite returns naive datetimes)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_audit_hash(
    *,
    prev_hash: str,
    actor_id: str,
    actor_role: str,
    action: str,
    created_at: datetime,
    payload_json: str,
) -> str:
    """Compute the SHA-256 chain hash for an audit log row."""
    canonical = (
        f"{prev_hash}|{actor_id}|{actor_role}|{action}|"
        f"{_normalize_utc(created_at).isoformat()}|{payload_json}"
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditRepository:
    """Append-only repository for audit_log (provides no update or delete methods)."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def log(
        self,
        actor: str,
        action: str,
        payload: dict[str, Any],
        *,
        actor_role: str = "system",
        commit: bool = False,
    ) -> AuditLog:
        """Append a new hash-chained entry to audit_log."""
        latest = self._db.execute(
            select(AuditLog).order_by(AuditLog.id.desc()).limit(1)
        ).scalar_one_or_none()
        prev_hash = latest.payload_hash if latest is not None else GENESIS_HASH

        created_at = datetime.now(timezone.utc)
        payload_json = canonicalize_payload(payload)
        payload_hash = compute_audit_hash(
            prev_hash=prev_hash,
            actor_id=actor,
            actor_role=actor_role,
            action=action,
            created_at=created_at,
            payload_json=payload_json,
        )

        entry = AuditLog(
            actor_id=actor,
            actor_role=actor_role,
            action=action,
            payload_json=payload_json,
            prev_hash=prev_hash,
            payload_hash=payload_hash,
            created_at=created_at,
        )
        self._db.add(entry)
        self._db.flush()
        if commit:
            self._db.commit()
        return entry

    def list_entries(self, *, limit: int = 100, offset: int = 0) -> list[AuditLog]:
        """Return audit entries ordered chronologically."""
        stmt = select(AuditLog).order_by(AuditLog.id.asc()).offset(offset).limit(limit)
        return list(self._db.execute(stmt).scalars().all())

    def verify_chain(self) -> AuditVerificationResult:
        """Verify prev_hash linkage and SHA-256 payload hashes across all rows."""
        rows = self._db.execute(select(AuditLog).order_by(AuditLog.id.asc())).scalars().all()
        expected_prev = GENESIS_HASH

        for row in rows:
            if row.prev_hash != expected_prev:
                return AuditVerificationResult(
                    valid=False,
                    checked_count=len(rows),
                    broken_at_id=row.id,
                    reason="prev_hash mismatch",
                )

            recomputed = compute_audit_hash(
                prev_hash=row.prev_hash,
                actor_id=row.actor_id,
                actor_role=row.actor_role,
                action=row.action,
                created_at=row.created_at,
                payload_json=row.payload_json,
            )
            if row.payload_hash != recomputed:
                return AuditVerificationResult(
                    valid=False,
                    checked_count=len(rows),
                    broken_at_id=row.id,
                    reason="payload_hash mismatch",
                )
            expected_prev = row.payload_hash

        return AuditVerificationResult(valid=True, checked_count=len(rows))


def log(
    db: Session,
    actor: str,
    action: str,
    payload: dict[str, Any],
    *,
    actor_role: str = "system",
    commit: bool = False,
) -> AuditLog:
    """Append an audit log entry using AuditRepository."""
    return AuditRepository(db).log(
        actor=actor,
        action=action,
        payload=payload,
        actor_role=actor_role,
        commit=commit,
    )
