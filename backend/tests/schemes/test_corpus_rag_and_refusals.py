"""Tests for corpus PDF/TXT indexing, FAISS persistence, hybrid RAG citations, and refusals."""

from pathlib import Path

from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from app.llm.base import LLMTimeoutError
from app.llm.fake import FakeProvider, FakeStep
from app.models.scheme import SchemeChunk
from app.schemes.embeddings import HashingEmbeddingBackend
from app.schemes.indexer import build_scheme_index, load_saved_index
from app.schemes.rag import answer_scheme_question


def _create_sample_corpus(corpus_dir: Path) -> None:
    corpus_dir.mkdir(parents=True, exist_ok=True)
    # 1. Text file
    (corpus_dir / "cmchis_faq.txt").write_text(
        "# Coverage Details\n"
        "CMCHIS provides cashless inpatient surgical coverage up to 5 lakh rupees per family per year at empanelled hospitals.\n\n"
        "# Helpline\n"
        "Beneficiaries can call 1800-425-3993 for CMCHIS hospital empanelment help.\n",
        encoding="utf-8",
    )
    # 2. One-page PDF file
    pdf_path = corpus_dir / "mrmbs_guide.pdf"
    c = canvas.Canvas(str(pdf_path))
    c.drawString(50, 750, "MRMBS Maternity Benefit Guide")
    c.drawString(50, 720, "Antenatal registration requires PICME number at the nearest Primary Health Centre.")
    c.showPage()
    c.save()

    (corpus_dir / "manifest.yaml").write_text(
        "documents:\n"
        "  - filename: cmchis_faq.txt\n"
        "    scheme_code: cmchis\n"
        "    scheme_name: CMCHIS\n"
        "    scheme_level: state\n"
        "    language: en\n"
        "    doc_title: CMCHIS Official FAQ (Synthetic Test)\n"
        "    source_url: https://example.invalid/cmchis-faq\n"
        "    last_verified: 2026-11-15T00:00:00Z\n"
        "  - filename: mrmbs_guide.pdf\n"
        "    scheme_code: mrmbs\n"
        "    scheme_name: MRMBS\n"
        "    scheme_level: state\n"
        "    language: en\n"
        "    doc_title: MRMBS PDF Guide (Synthetic Test)\n"
        "    source_url: https://example.invalid/mrmbs-guide\n"
        "    last_verified: 2026-11-10T00:00:00Z\n",
        encoding="utf-8",
    )


def test_corpus_ingest_faiss_save_reload_and_rag_citations_and_refusals(
    db_session: Session, tmp_path: Path
) -> None:
    corpus_dir = tmp_path / "corpus"
    index_dir = tmp_path / "index"
    _create_sample_corpus(corpus_dir)

    backend = HashingEmbeddingBackend(dimension=256)
    count = build_scheme_index(
        db_session,
        corpus_dir=corpus_dir,
        index_dir=index_dir,
        embedding_backend=backend,
    )
    assert count >= 3
    assert (index_dir / "schemes.faiss").exists()
    assert (index_dir / "chunks_meta.json").exists()
    assert db_session.query(SchemeChunk).count() == count

    faiss_idx, records = load_saved_index(index_dir)
    assert len(records) == count
    cmchis_chunk_id = next(r.chunk_id for r in records if "5 lakh" in r.content)

    # 1. Grounded question -> answer includes >= 1 citation
    fake_grounded = FakeProvider(
        [
            {
                "supported": True,
                "answer": "CMCHIS provides cashless inpatient surgical coverage up to 5 lakh rupees per family per year.",
                "used_chunk_ids": [cmchis_chunk_id],
            }
        ]
    )
    ans = answer_scheme_question(
        "What is the CMCHIS cashless surgical coverage limit?",
        language="en",
        faiss_index=faiss_idx,
        records=records,
        embedding_backend=backend,
        llm_provider=fake_grounded,
        similarity_threshold=0.10,
    )
    assert ans.refused is False
    assert len(ans.citations) >= 1
    assert ans.citations[0].doc_title == "CMCHIS Official FAQ (Synthetic Test)"
    assert ans.citations[0].source_url == "https://example.invalid/cmchis-faq"
    assert ans.citations[0].page == 1

    # 2. Off-topic question -> refused below similarity threshold without calling LLM
    fake_unused = FakeProvider([])
    off_topic = answer_scheme_question(
        "quantum entanglement astronomy telescope recipe",
        language="en",
        faiss_index=faiss_idx,
        records=records,
        embedding_backend=backend,
        llm_provider=fake_unused,
        similarity_threshold=0.25,
    )
    assert off_topic.refused is True
    assert fake_unused.call_count == 0
    assert "could not find" in off_topic.answer.lower()
    assert "104" in off_topic.answer

    # 3. In-domain words but answer NOT in corpus -> LLM says supported=false -> refusal (no guess)
    fake_unsupported = FakeProvider(
        [{"supported": False, "answer": "", "used_chunk_ids": []}]
    )
    not_in_corpus = answer_scheme_question(
        "Does CMCHIS cover cosmetic hair transplant surgery?",
        language="ta",
        faiss_index=faiss_idx,
        records=records,
        embedding_backend=backend,
        llm_provider=fake_unsupported,
        similarity_threshold=0.05,
    )
    assert not_in_corpus.refused is True
    assert not_in_corpus.citations == []
    assert "104" in not_in_corpus.helpline

    # 4. LLM timeout -> fail closed with refusal
    fake_timeout = FakeProvider([FakeStep(error=LLMTimeoutError("timed out"))])
    timeout_resp = answer_scheme_question(
        "What is the CMCHIS cashless surgical coverage limit?",
        language="en",
        faiss_index=faiss_idx,
        records=records,
        embedding_backend=backend,
        llm_provider=fake_timeout,
        similarity_threshold=0.10,
    )
    assert timeout_resp.refused is True
