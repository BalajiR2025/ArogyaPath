"""Tests for government/private scheme catalog, filters, extractive fallback, Tamil/Tanglish RAG, and refused logs."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import Base
from app.core.security import Role, create_access_token, hash_password
from app.llm.base import LLMTimeoutError
from app.llm.fake import FakeProvider, FakeStep
from app.main import create_app
from app.models.auth import User
from app.schemes.embeddings import HashingEmbeddingBackend
from app.schemes.indexer import build_scheme_index, load_saved_index
from app.schemes.rag import answer_scheme_question


def test_scheme_catalog_sector_and_audience_filters_and_no_scores(client: TestClient) -> None:
    all_resp = client.get("/schemes/catalog")
    assert all_resp.status_code == 200
    data = all_resp.json()
    assert "not financial" in data["info_notice_en"].lower()
    sectors = {item["scheme_sector"] for item in data["items"]}
    assert sectors == {"government", "private"}
    for item in data["items"]:
        assert "score" not in item
        assert "rank" not in item

    priv_resp = client.get("/schemes/catalog", params={"sector": "private"})
    assert priv_resp.status_code == 200
    priv_items = priv_resp.json()["items"]
    assert len(priv_items) >= 3
    assert all(it["scheme_sector"] == "private" for it in priv_items)
    assert any(it["id"] == "arogya_sanjeevani" for it in priv_items)

    gov_maternity = client.get(
        "/schemes/catalog", params={"sector": "government", "audience": "maternity"}
    )
    assert gov_maternity.status_code == 200
    assert any(it["id"] == "mrmbs" for it in gov_maternity.json()["items"])

    priv_senior = client.get(
        "/schemes/catalog", params={"sector": "private", "audience": "senior"}
    )
    assert priv_senior.status_code == 200
    assert any(it["id"] == "star_senior_red_carpet" for it in priv_senior.json()["items"])


def test_extractive_fallback_with_llm_off_and_error_always_cites(
    db_session: Session, tmp_path: Path
) -> None:
    corpus_dir = tmp_path / "corpus"
    index_dir = tmp_path / "index"
    corpus_dir.mkdir(parents=True, exist_ok=True)
    (corpus_dir / "cmchis.txt").write_text(
        "# CMCHIS Coverage\n"
        "CMCHIS provides cashless hospitalisation cover up to Rs 5 lakh per family per year in Tamil Nadu.\n",
        encoding="utf-8",
    )
    (corpus_dir / "manifest.yaml").write_text(
        "documents:\n"
        "  - filename: cmchis.txt\n"
        "    scheme_code: cmchis\n"
        "    scheme_name: CMCHIS\n"
        "    scheme_level: state\n"
        "    language: en\n"
        "    doc_title: CMCHIS Official Note\n"
        "    source_url: https://www.cmchistn.com/\n"
        "    last_verified: 2026-12-29T00:00:00Z\n",
        encoding="utf-8",
    )

    backend = HashingEmbeddingBackend(dimension=256)
    build_scheme_index(db_session, corpus_dir=corpus_dir, index_dir=index_dir, embedding_backend=backend)
    faiss_idx, records = load_saved_index(index_dir)

    # 1. LLM off -> extractive answer with citations
    off_resp = answer_scheme_question(
        "What does CMCHIS cover in Tamil Nadu?",
        language="en",
        faiss_index=faiss_idx,
        records=records,
        embedding_backend=backend,
        llm_provider=None,
        similarity_threshold=0.10,
        extractive_fallback=True,
    )
    assert off_resp.refused is False
    assert off_resp.extractive is True
    assert len(off_resp.citations) >= 1
    assert "5 lakh" in off_resp.answer.lower()

    # 2. LLM error -> extractive fallback with citations
    err_resp = answer_scheme_question(
        "What does CMCHIS cover in Tamil Nadu?",
        language="en",
        faiss_index=faiss_idx,
        records=records,
        embedding_backend=backend,
        llm_provider=FakeProvider([FakeStep(error=LLMTimeoutError("timeout"))]),
        similarity_threshold=0.10,
        extractive_fallback=True,
    )
    assert err_resp.refused is False
    assert err_resp.extractive is True
    assert len(err_resp.citations) >= 1


def test_real_multilingual_index_tamil_tanglish_and_refused_log(
    test_settings: Settings,
) -> None:
    app = create_app(test_settings, llm_provider=None)
    Base.metadata.create_all(bind=app.state.engine)
    db_sess = app.state.session_factory()
    try:
        db_sess.add(
            User(
                id="admin-test",
                username="admin-test",
                email="admin-test@example.invalid",
                password_hash=hash_password("TestAdminPass123!"),
                role=Role.ADMIN.value,
                is_active=True,
            )
        )
        db_sess.commit()
    finally:
        db_sess.close()

    admin_tok = create_access_token(
        subject_id="admin-test",
        subject_type="staff",
        role=Role.ADMIN,
        secret=test_settings.jwt_secret,
        algorithm=test_settings.jwt_algorithm,
        expires_minutes=15,
    )

    with TestClient(app) as client:
        login_resp = client.post(
            "/auth/login",
            json={"username": "admin-test", "password": "TestAdminPass123!"},
        )
        assert login_resp.status_code == 200, login_resp.text
        admin_tok = login_resp.json()["access_token"]
        # Tamil query -> CMCHIS
        ta_resp = client.post(
            "/schemes/ask",
            json={"question": "CMCHIS திட்டத்தில் எவ்வளவு காப்பீடு கிடைக்கும்?", "language": "ta"},
        )
        assert ta_resp.status_code == 200
        ta_data = ta_resp.json()
        assert ta_data["refused"] is False
        assert len(ta_data["citations"]) >= 1
        assert any(
            "cmchis" in c["source_url"].lower() or "cmchis" in c["doc_title"].lower()
            for c in ta_data["citations"]
        )

        # Tanglish query -> MRMBS
        tanglish_resp = client.post(
            "/schemes/ask",
            json={"question": "muthulakshmi reddy magaperu thittam evalavu panam?", "language": "en"},
        )
        assert tanglish_resp.status_code == 200
        tl_data = tanglish_resp.json()
        assert tl_data["refused"] is False
        assert len(tl_data["citations"]) >= 1
        assert any("picme" in c["source_url"].lower() or "mrmbs" in c["doc_title"].lower() for c in tl_data["citations"])

        # Out-of-scope query -> refused + closest 3 schemes + logged for admin (PII redacted)
        oos_resp = client.post(
            "/schemes/ask",
            json={"question": "How do I get a passport renewed in Chennai? Call 9876543210", "language": "en"},
        )
        assert oos_resp.status_code == 200
        oos_data = oos_resp.json()
        assert oos_data["refused"] is True
        assert len(oos_data["closest_schemes"]) == 3
        assert len(oos_data["suggested_questions"]) >= 1

        # Admin sees refused question without personal phone number
        refused_list = client.get(
            "/admin/schemes/refused-questions",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        assert refused_list.status_code == 200
        rows = refused_list.json()
        assert len(rows) >= 1
        assert "9876543210" not in rows[0]["question"]
        assert "passport" in rows[0]["question"].lower()
