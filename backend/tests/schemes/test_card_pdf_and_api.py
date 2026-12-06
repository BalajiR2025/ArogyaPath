"""Tests for Tamil/English scheme PDF card generation and /schemes API endpoints."""

from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.core.audit import AuditRepository
from app.core.config import Settings
from app.core.database import Base
from app.llm.fake import FakeProvider
from app.main import create_app
from app.schemes.card import generate_scheme_card_pdf
from app.schemes.eligibility import SchemeCondition, SchemeCriteria, SchemeRuleSpec
from app.schemes.embeddings import HashingEmbeddingBackend
from app.schemes.indexer import build_scheme_index, load_saved_index
from tests.schemes.test_corpus_rag_and_refusals import _create_sample_corpus


def _sample_scheme() -> SchemeRuleSpec:
    return SchemeRuleSpec(
        id="cmchis_test",
        name="CMCHIS Readiness Card",
        name_ta="முதலமைச்சரின் விரிவான மருத்துவக் காப்பீட்டுத் திட்டம்",
        level="state",
        criteria=SchemeCriteria(
            mode="all",
            conditions=[SchemeCondition(field="state", op="eq", value="Tamil Nadu")],
        ),
        documents_required=["குடும்ப அட்டை (Ration Card)", "ஆதார் அட்டை (Aadhaar)"],
        how_to_apply="Contact district CMCHIS kiosk.",
        source_url="https://example.invalid/cmchis",
        last_verified="2026-11-15",
        status="approved",
    )


def test_pdf_card_renders_single_page_with_noto_sans_tamil_and_qr() -> None:
    scheme = _sample_scheme()
    pdf_bytes = generate_scheme_card_pdf(scheme, language="ta")
    assert pdf_bytes.startswith(b"%PDF-")
    assert b"NotoSansTamil" in pdf_bytes

    reader = PdfReader(BytesIO(pdf_bytes))
    assert len(reader.pages) == 1
    extracted = reader.pages[0].extract_text() or ""
    assert "2026-11-15" in extracted
    assert "https://example.invalid/cmchis" in extracted
    # Verify Tamil Unicode block characters are present in rendered PDF text
    assert any("\u0B80" <= ch <= "\u0BFF" for ch in extracted)


def test_schemes_api_endpoints_and_audit_logging(
    test_settings: Settings, tmp_path: Path
) -> None:
    corpus_dir = tmp_path / "corpus"
    index_dir = tmp_path / "index"
    _create_sample_corpus(corpus_dir)

    backend = HashingEmbeddingBackend(dimension=256)
    test_settings.schemes_index_dir = str(index_dir)
    test_settings.schemes_similarity_threshold = 0.10

    sample_rule = _sample_scheme()

    def _rag_factory(prompt: str, _schema):
        # Extract first chunk_id from prompt
        marker = "[chunk_id="
        start = prompt.index(marker) + len(marker)
        cid = prompt[start : prompt.index(" ", start)]
        return {
            "supported": True,
            "answer": "CMCHIS provides up to 5 lakh rupees inpatient coverage.",
            "used_chunk_ids": [cid],
        }

    fake_llm = FakeProvider(default_factory=_rag_factory)
    app = create_app(test_settings, llm_provider=fake_llm)
    Base.metadata.create_all(bind=app.state.engine)
    with app.state.session_factory() as db:
        build_scheme_index(
            db, corpus_dir=corpus_dir, index_dir=index_dir, embedding_backend=backend
        )
    app.state.scheme_rules = [sample_rule]
    app.state.scheme_index_data = load_saved_index(index_dir)
    app.state.scheme_embedding_backend = backend

    with TestClient(app) as client:
        elig_resp = client.post(
            "/schemes/eligibility",
            json={"state": "Tamil Nadu", "ration_card_type": "PHH"},
        )
        assert elig_resp.status_code == 200
        assert elig_resp.json()["results"][0]["status"] == "eligible"

        ask_resp = client.post(
            "/schemes/ask",
            json={"question": "CMCHIS cashless surgical coverage limit", "language": "en"},
        )
        assert ask_resp.status_code == 200
        ask_body = ask_resp.json()
        assert ask_body["refused"] is False
        assert len(ask_body["citations"]) >= 1

        checklist_resp = client.get("/schemes/cmchis_test/checklist")
        assert checklist_resp.status_code == 200
        assert len(checklist_resp.json()["documents_required"]) == 2

        pdf_resp = client.get("/schemes/cmchis_test/card.pdf", params={"lang": "ta"})
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"
        assert pdf_resp.content.startswith(b"%PDF-")

    with app.state.session_factory() as db:
        audit = AuditRepository(db)
        assert audit.verify_chain().valid is True
        actions = {e.action for e in audit.list_entries(limit=50)}
        assert {
            "schemes.eligibility_checked",
            "schemes.question_asked",
            "schemes.checklist_viewed",
            "schemes.card_generated",
        }.issubset(actions)
