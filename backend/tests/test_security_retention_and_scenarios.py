"""Tests for security middleware, retention job, /health, /version, demo scenarios, and failure drills."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import secrets

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import Base
from app.core.retention import REDACTED_SENTINEL, purge_expired_triage_pii
from app.core.security_middleware import sanitize_user_text
from app.facilities.importer import import_facilities_csv
from app.facilities.need_mapper import resolve_need
from app.llm.base import LLMProvider, LLMTimeoutError, TModel
from app.main import create_app
from app.models.auth import AuditLog
from app.models.triage import RuleHit, TriageSession
from app.schemes.embeddings import HashingEmbeddingBackend
from app.schemes.indexer import build_scheme_index, load_saved_index


class _BrokenLLMProvider(LLMProvider):
    provider_name = "broken"

    def _call_raw(self, prompt: str, schema: type[TModel], timeout: float) -> str:
        raise LLMTimeoutError("Simulated LLM outage")


def _anon_consent_headers(client: TestClient) -> dict[str, str]:
    auth = client.post("/auth/anonymous")
    assert auth.status_code == 200
    headers = {"Authorization": f"Bearer {auth.json()['access_token']}"}
    c = client.post(
        "/consents",
        headers=headers,
        json={"purpose": "triage_navigation", "text_version": "v1", "granted": True},
    )
    assert c.status_code == 201
    return headers


def test_input_sanitisation_security_headers_health_and_version(
    client: TestClient,
) -> None:
    """Verify control/bidi stripping, security response headers, /health, and /version."""
    dirty = "chest\x00 pain \u202ewith\x1b   sweating\t\tnow"
    assert sanitize_user_text(dirty) == "chest pain with sweating now"

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["service"] == "arogyapath-backend"
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert health.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'self'" in health.headers["content-security-policy"]

    ver = client.get("/version")
    assert ver.status_code == 200
    v_data = ver.json()
    assert v_data["service"] == "arogyapath-backend"
    assert "version" in v_data
    assert "environment" in v_data

    auth = client.post("/auth/anonymous")
    assert auth.status_code == 200
    assert auth.headers["cache-control"] == "no-store"


def test_rate_limiting_and_request_size_limits(tmp_path: Path) -> None:
    """Verify public rate limiter returns 429 and oversized requests return 413."""
    db_file = tmp_path / "sec_limits.db"
    settings = Settings(
        environment="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        jwt_secret=secrets.token_hex(32),
        rate_limit_enabled=True,
        rate_limit_auth_per_minute=2,
        rate_limit_requests_per_minute=10,
        max_request_bytes=256,
        allow_draft_rules=True,
    )
    app = create_app(settings, llm_provider=None)
    Base.metadata.create_all(bind=app.state.engine)
    with TestClient(app) as tc:
        assert tc.post("/auth/anonymous").status_code == 200
        assert tc.post("/auth/anonymous").status_code == 200
        r3 = tc.post("/auth/anonymous")
        assert r3.status_code == 429
        assert "retry-after" in r3.headers

        # Oversized request rejected with 413
        oversized = tc.post(
            "/consents",
            json={"purpose": "x" * 400, "text_version": "v1", "granted": True},
        )
        assert oversized.status_code == 413


def test_triage_retention_purge_clears_raw_text_and_keeps_rule_hits(
    client: TestClient, db_session: Session
) -> None:
    """Retention job clears expired raw_input/location while keeping final_level and rule_hits."""
    hdrs = _anon_consent_headers(client)
    res = client.post(
        "/triage/start",
        headers=hdrs,
        json={"text": "Severe crushing chest pain with cold sweat", "language": "en"},
    )
    assert res.status_code == 201
    sid = res.json()["session_id"]

    # Backdate session to 45 days ago and inject synthetic location key
    row = db_session.get(TriageSession, sid)
    assert row is not None
    row.created_at = datetime.now(timezone.utc) - timedelta(days=45)
    row.extracted_symptoms_json = {
        "symptoms": {"chest_pain": "present"},
        "location": {"lat": 11.12, "lon": 78.65},
    }
    db_session.commit()

    purged = purge_expired_triage_pii(db_session, retention_days=30)
    assert purged == 1
    db_session.expire_all()

    refreshed = db_session.get(TriageSession, sid)
    assert refreshed is not None
    assert refreshed.raw_input == REDACTED_SENTINEL
    assert refreshed.normalized_input is None
    assert "location" not in (refreshed.extracted_symptoms_json or {})
    assert refreshed.final_level == "RED"

    hits = db_session.execute(
        select(RuleHit).where(RuleHit.triage_session_id == sid)
    ).scalars().all()
    assert len(hits) >= 1

    audit_actions = set(db_session.execute(select(AuditLog.action)).scalars().all())
    assert "privacy.retention_purged" in audit_actions


def test_demo_scenarios_a_to_d_and_llm_down_failure_drill(tmp_path: Path) -> None:
    """Verify backend flows for scenarios (a)-(d) plus LLM-down fail-safe (I2)."""
    db_file = tmp_path / "demos.db"
    corpus_dir = Path(__file__).resolve().parents[2] / "evaluation" / "data" / "eval_scheme_corpus"
    index_dir = tmp_path / "scheme_idx"

    settings = Settings(
        environment="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        jwt_secret=secrets.token_hex(32),
        allow_draft_rules=True,
        schemes_index_dir=str(index_dir),
    )
    app = create_app(settings, llm_provider=_BrokenLLMProvider())
    Base.metadata.create_all(bind=app.state.engine)

    with app.state.session_factory() as db:
        synth_csv = Path(__file__).resolve().parent / "fixtures" / "synthetic_facilities_fixture.csv"
        import_facilities_csv(db, synth_csv)
        app.state.facility_index.refresh_from_db(db)
        app.state.scheme_embedding_backend = HashingEmbeddingBackend(dimension=256)
        build_scheme_index(
            db,
            corpus_dir=corpus_dir,
            index_dir=index_dir,
            embedding_backend=app.state.scheme_embedding_backend,
        )
        app.state.scheme_faiss_index, app.state.scheme_chunk_records = load_saved_index(index_dir)

    with TestClient(app) as tc:
        hdrs = _anon_consent_headers(tc)

        # Scenario (a): Tamil chest pain with sweating -> RED + cardiac capability
        r_a = tc.post(
            "/triage/start",
            headers=hdrs,
            json={"text": "கடுமையான நெஞ்சு வலியுடன் வியர்வை கொட்டுகிறது", "language": "ta"},
        )
        assert r_a.status_code == 201
        assert r_a.json()["level"] == "RED"
        fac_a = tc.get(
            "/facilities/recommend",
            params={"level": "RED", "need": "cardiac", "lat": 11.12, "lon": 78.65},
        )
        assert fac_a.status_code == 200
        assert len(fac_a.json()["recommendations"]) >= 1
        assert "icu" in fac_a.json()["recommendations"][0]["capabilities"]

        # Scenario (b): Tanglish child having fits -> RED + child need (paediatric)
        r_b = tc.post(
            "/triage/start",
            headers=hdrs,
            json={
                "text": "kuzhanthaikku valippu varuthu, moochu vida kashtam",
                "language": "tg",
                "age_years": 3,
            },
        )
        assert r_b.status_code == 201
        assert r_b.json()["level"] == "RED"
        need_b = resolve_need(
            rule_categories=["child_under_5"], symptom_ids=["seizures"]
        )
        assert need_b.need == "child"
        fac_b = tc.get(
            "/facilities/recommend",
            params={"level": "RED", "need": "child", "lat": 11.12, "lon": 78.65},
        )
        assert fac_b.status_code == 200
        assert "paediatric" in fac_b.json()["recommendations"][0]["capabilities"]

        # Scenario (c): Bleeding in pregnancy -> RED + maternity capability
        r_c = tc.post(
            "/triage/start",
            headers=hdrs,
            json={
                "text": "pregnant lady ku karpathil rathapokku varuthu",
                "language": "tg",
                "pregnant": True,
                "sex": "f",
            },
        )
        assert r_c.status_code == 201
        assert r_c.json()["level"] == "RED"
        fac_c = tc.get(
            "/facilities/recommend",
            params={"level": "RED", "need": "maternity", "lat": 11.12, "lon": 78.65},
        )
        assert fac_c.status_code == 200
        assert "maternity" in fac_c.json()["recommendations"][0]["capabilities"]

        # Scenario (d): Household scheme eligibility + checklist
        elig = tc.post(
            "/schemes/eligibility",
            json={
                "state": "Tamil Nadu",
                "ration_card_type": "PHH",
                "income_band": "below_72k",
                "pregnant": True,
                "age_years": 25,
            },
        )
        assert elig.status_code == 200
        assert len(elig.json()["results"]) >= 1
        chk = tc.get("/schemes/cmchis/checklist")
        assert chk.status_code == 200
        assert len(chk.json()["documents_required"]) >= 1
        card_pdf = tc.get("/schemes/cmchis/card.pdf")
        assert card_pdf.status_code == 200
        assert card_pdf.content.startswith(b"%PDF-")

        # Failure drill: LLM down on non-keyword text -> AMBER minimum (Invariant I2)
        r_drill = tc.post(
            "/triage/start",
            headers=hdrs,
            json={"text": "Feeling mildly unwell since morning", "language": "en"},
        )
        assert r_drill.status_code == 201
        assert r_drill.json()["level"] == "AMBER"
        assert r_drill.json()["llm_status"] == "timeout"


def test_seed_demo_data_idempotent(
    db_session: Session, tmp_path: Path, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    """Verify `make demo` seeding populates synthetic users, facilities, chunks, and 5 scenarios."""
    from scripts.seed_demo import seed_demo_data

    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "ephemeral-admin-1")
    monkeypatch.setenv("SEED_CLINICIAN_PASSWORD", "ephemeral-clinician-1")
    monkeypatch.setenv("SEED_ASHA_PASSWORD", "ephemeral-asha-1")

    first = seed_demo_data(db_session, index_dir=tmp_path / "demo_idx")
    assert first["users_total"] == 3
    assert first["facilities_total"] >= 5
    assert first["scheme_chunks"] >= 3
    assert first["scenarios_created"] == 5

    second = seed_demo_data(db_session, index_dir=tmp_path / "demo_idx")
    assert second["scenarios_created"] == 0
