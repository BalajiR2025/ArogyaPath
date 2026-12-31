"""Tests for vector-space canary integrity, explicit backend, reranker reporting, and single decision score."""

import csv
import logging
from pathlib import Path
import secrets

from fastapi.testclient import TestClient
import numpy as np
import pytest

from app.core.config import Settings
from app.core.database import Base, create_db_engine, create_session_factory
from app.main import create_app
from app.schemes.embeddings import (
    HashingEmbeddingBackend,
    LightweightMultilingualBackend,
    get_embedding_backend,
)
from app.schemes.indexer import ChunkRecord, build_scheme_index, load_saved_index, verify_index_compatibility
from app.schemes.rag import answer_scheme_question, retrieve_hybrid_chunks_with_meta
from app.schemes.reranker import OnnxCrossEncoderReranker


class _Different384Backend:
    backend_id = "onnx"
    model_name = "different-model"
    model_sha256 = "different"
    dimension = 384

    def encode(self, texts: list[str]) -> np.ndarray:
        rng = np.random.default_rng(12345)
        mat = rng.normal(size=(len(texts), 384)).astype(np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        return mat / np.clip(norms, 1e-9, None)


class _FakeReranker:
    def __init__(self, score: float = 0.90) -> None:
        self._score = score

    def score_pairs(self, query_en: str, passages: list[str]) -> list[float]:
        return [self._score for _ in passages]


def _seed_small_index(tmp_path: Path, backend) -> Path:
    db_path = tmp_path / "vec_test.db"
    corpus_dir = tmp_path / "corpus"
    index_dir = tmp_path / "index"
    corpus_dir.mkdir(parents=True, exist_ok=True)
    (corpus_dir / "cmchis.txt").write_text(
        "Chief Minister Comprehensive Health Insurance Scheme (CMCHIS) provides cashless surgical care up to Rs 5 lakh per family per year.",
        encoding="utf-8",
    )
    (corpus_dir / "manifest.yaml").write_text(
        """documents:
  - filename: cmchis.txt
    scheme_code: cmchis
    scheme_name: CMCHIS
    scheme_level: state
    language: en
    doc_title: CMCHIS Official Note
    source_url: https://www.cmchistn.com/
    last_verified: 2026-12-01T00:00:00Z
""",
        encoding="utf-8",
    )
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(bind=engine)
    sf = create_session_factory(engine)
    with sf() as db:
        count = build_scheme_index(
            db, corpus_dir=corpus_dir, index_dir=index_dir, embedding_backend=backend
        )
        assert count >= 1
    engine.dispose()
    return index_dir


def test_canary_check_passes_with_right_backend_and_fails_with_wrong_one(tmp_path: Path) -> None:
    right = LightweightMultilingualBackend(dimension=384)
    index_dir = _seed_small_index(tmp_path, right)

    ok, msg = verify_index_compatibility(index_dir, right)
    assert ok is True, msg

    # Wrong backend ID
    wrong_id = HashingEmbeddingBackend(dimension=256)
    ok2, msg2 = verify_index_compatibility(index_dir, wrong_id)
    assert ok2 is False
    assert "mismatch" in msg2.lower()

    # Even with same 384 dimension & same backend_id, canary vectors catch vector-space mismatch
    wrong_vecs = _Different384Backend()
    # Force index_meta backend_id to "onnx" to test canary check specifically
    import json

    meta_path = index_dir / "index_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["embedding_backend"] = "onnx"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    ok3, msg3 = verify_index_compatibility(index_dir, wrong_vecs)
    assert ok3 is False
    assert "canary" in msg3.lower()


def test_backend_mismatch_triggers_bm25_only_with_error_no_silent_fallback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Build index with hashing(256) while app is configured with embedding_backend="lightweight"
    index_dir = _seed_small_index(tmp_path, HashingEmbeddingBackend(dimension=256))
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'vec_test.db').as_posix()}",
        jwt_secret=secrets.token_hex(32),
        llm_provider="none",
        allow_external_llm=False,
        embedding_backend="lightweight",
        schemes_index_dir=str(index_dir),
        schemes_reranker_enabled=False,
        schemes_similarity_threshold=0.1,
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        health = client.get("/health").json()
        assert health["semantic_search_available"] is False
        assert "mismatch" in (health["semantic_search_error"] or "").lower()

        res = client.post(
            "/schemes/ask",
            json={"question": "What does CMCHIS cover?", "language": "en"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["retrieval_mode"] == "bm25_only"
        assert body["retrieval_notice"] == "Keyword search only"
        assert body["refused"] is False
    out = capsys.readouterr().out
    assert "semantic_search_unavailable" in out


def test_missing_reranker_reported_in_health_and_ask_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    backend = LightweightMultilingualBackend(dimension=384)
    index_dir = _seed_small_index(tmp_path, backend)

    monkeypatch.setattr(
        "app.main.get_reranker_status",
        lambda: (None, "ONNX reranker model files not found"),
    )
    monkeypatch.setattr("app.schemes.reranker.get_onnx_reranker", lambda: None)

    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'vec_test.db').as_posix()}",
        jwt_secret=secrets.token_hex(32),
        llm_provider="none",
        allow_external_llm=False,
        embedding_backend="lightweight",
        schemes_index_dir=str(index_dir),
        schemes_reranker_enabled=True,
        schemes_similarity_threshold=0.1,
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        health = client.get("/health").json()
        assert health["reranker_available"] is False
        assert "not found" in (health["reranker_error"] or "").lower()

        res = client.post(
            "/schemes/ask",
            json={"question": "CMCHIS cashless surgical care", "language": "en"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["reranker_used"] is False
        assert "Reranker unavailable" in (body["retrieval_notice"] or "")
    out = capsys.readouterr().out
    assert "reranker_unavailable" in out


def test_confidence_equals_decision_score_and_separate_debug_fields(tmp_path: Path) -> None:
    backend = LightweightMultilingualBackend(dimension=384)
    index_dir = _seed_small_index(tmp_path, backend)
    faiss_idx, records = load_saved_index(index_dir)

    fake_rr = _FakeReranker(score=0.90)
    top_items, decision_score, meta = retrieve_hybrid_chunks_with_meta(
        "CMCHIS surgical care",
        faiss_index=faiss_idx,
        records=records,
        embedding_backend=backend,
        top_k=3,
        use_reranker=True,
        reranker=fake_rr,  # type: ignore[arg-type]
        semantic_available=True,
    )
    assert top_items
    # Fused score = 0.6 * 0.90 + 0.4 * base_hybrid -> must exceed 0.54
    assert decision_score >= 0.54

    resp_ok = answer_scheme_question(
        "CMCHIS surgical care",
        language="en",
        faiss_index=faiss_idx,
        records=records,
        embedding_backend=backend,
        llm_provider=None,
        similarity_threshold=0.45,
        extractive_fallback=True,
        use_reranker=True,
        reranker=fake_rr,  # type: ignore[arg-type]
        semantic_available=True,
    )
    assert resp_ok.refused is False
    assert resp_ok.confidence == decision_score
    assert resp_ok.best_similarity == resp_ok.confidence
    assert resp_ok.reranker_used is True
    assert resp_ok.semantic_score == meta["semantic_score"]
    assert resp_ok.keyword_score == meta["keyword_score"]

    # High threshold above fused confidence must refuse using that same confidence score
    resp_ref = answer_scheme_question(
        "CMCHIS surgical care",
        language="en",
        faiss_index=faiss_idx,
        records=records,
        embedding_backend=backend,
        llm_provider=None,
        similarity_threshold=min(0.99, decision_score + 0.05),
        extractive_fallback=True,
        use_reranker=True,
        reranker=fake_rr,  # type: ignore[arg-type]
        semantic_available=True,
    )
    assert resp_ref.refused is True
    assert resp_ref.confidence == decision_score


def test_retrieval_metrics_stay_above_thresholds() -> None:
    backend_dir = Path(__file__).resolve().parents[2]
    dev_csv = backend_dir.parent / "evaluation" / "data" / "scheme_questions_dev.csv"
    if not dev_csv.exists():
        pytest.skip("scheme_questions_dev.csv not present")

    faiss_idx, records = load_saved_index()
    emb = get_embedding_backend("onnx")
    rows = list(csv.DictReader(dev_csv.open(encoding="utf-8")))
    in_scope = [r for r in rows if r.get("in_scope", "true").lower() in {"true", "1", "yes"}]
    assert len(in_scope) >= 60

    r5_hybrid = 0
    for r in in_scope:
        hits, _, _ = retrieve_hybrid_chunks_with_meta(
            r["question"],
            faiss_index=faiss_idx,
            records=records,
            embedding_backend=emb,
            top_k=5,
            use_reranker=False,
            semantic_available=True,
        )
        target = r["expected_scheme"].strip().lower()
        if target in [h[0].scheme_code.strip().lower() for h in hits]:
            r5_hybrid += 1

    recall_at_5 = r5_hybrid / len(in_scope)
    assert recall_at_5 >= 0.75, f"Hybrid Recall@5 dropped to {recall_at_5:.3f}"
