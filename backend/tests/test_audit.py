"""Tests for append-only audit log, hash chaining, DB triggers, and tamper detection."""

from datetime import datetime, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import GENESIS_HASH, AuditRepository, compute_audit_hash
from app.core.database import Base, create_db_engine, create_session_factory
from app.models.auth import AuditLog


def test_audit_repository_has_no_update_or_delete() -> None:
    assert not hasattr(AuditRepository, "update")
    assert not hasattr(AuditRepository, "delete")
    assert not hasattr(AuditRepository, "remove")


def test_audit_chain_verifies_and_links_hashes(db_session: Session) -> None:
    repo = AuditRepository(db_session)
    e1 = repo.log("actor_1", "triage.started", {"case_id": "c1"}, actor_role="patient")
    e2 = repo.log(
        "actor_1",
        "triage.completed",
        {"rule_ids": ["R001"], "rule_versions": [1], "level": "RED"},
        actor_role="system",
        commit=True,
    )

    assert e1.prev_hash == GENESIS_HASH
    assert e2.prev_hash == e1.payload_hash
    assert len(e1.payload_hash) == 64

    status = repo.verify_chain()
    assert status.valid is True
    assert status.checked_count == 2
    assert status.broken_at_id is None


def test_database_trigger_blocks_update_and_delete_on_audit_log(db_session: Session) -> None:
    repo = AuditRepository(db_session)
    entry = repo.log("actor_1", "consent.recorded", {"granted": True}, commit=True)

    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(
            text("UPDATE audit_log SET action = 'tampered' WHERE id = :id"),
            {"id": entry.id},
        )
        db_session.commit()
    db_session.rollback()

    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(
            text("DELETE FROM audit_log WHERE id = :id"),
            {"id": entry.id},
        )
        db_session.commit()
    db_session.rollback()


def test_audit_chain_detects_payload_and_link_tampering(tmp_path) -> None:
    # Simulate an attacker bypassing triggers on an untriggered DB copy to verify hash detection.
    db_url = f"sqlite:///{(tmp_path / 'tamper.db').as_posix()}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(bind=engine)
    session_factory = create_session_factory(engine)

    with session_factory() as session:
        repo = AuditRepository(session)
        e1 = repo.log("u1", "rule.approved", {"rule_code": "R1", "version": 1})
        e2 = repo.log("u1", "rule.approved", {"rule_code": "R2", "version": 1}, commit=True)
        e1_id, e2_id = e1.id, e2.id
        assert repo.verify_chain().valid is True

        # Drop trigger solely in test to simulate offline DB file tampering
        session.execute(text("DROP TRIGGER trg_audit_log_no_update;"))
        session.execute(
            text("UPDATE audit_log SET payload_json = :payload WHERE id = :id"),
            {"payload": '{"tampered":true}', "id": e1_id},
        )
        session.commit()
        session.expire_all()

        result = repo.verify_chain()
        assert result.valid is False
        assert result.broken_at_id == e1_id
        assert result.reason == "payload_hash mismatch"

        # Now recompute e1's hash without updating e2.prev_hash -> link mismatch at e2
        row1 = session.get(AuditLog, e1_id)
        assert row1 is not None
        new_h1 = compute_audit_hash(
            prev_hash=row1.prev_hash,
            actor_id=row1.actor_id,
            actor_role=row1.actor_role,
            action=row1.action,
            created_at=row1.created_at or datetime.now(timezone.utc),
            payload_json=row1.payload_json,
        )
        session.execute(
            text("UPDATE audit_log SET payload_hash = :h WHERE id = :id"),
            {"h": new_h1, "id": e1_id},
        )
        session.commit()
        session.expire_all()

        result2 = repo.verify_chain()
        assert result2.valid is False
        assert result2.broken_at_id == e2_id
        assert result2.reason == "prev_hash mismatch"

    engine.dispose()
