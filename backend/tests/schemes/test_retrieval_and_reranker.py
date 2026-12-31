"""Tests for ONNX embeddings, cross-encoder reranker, disk budget, retrieval metrics, and citations."""

import csv
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np

from app.schemes.embeddings import get_embedding_backend
from app.schemes.indexer import load_saved_index
from app.schemes.rag import answer_scheme_question, retrieve_hybrid_chunks
from app.schemes.reranker import rerank_candidates


def test_onnx_models_and_index_within_1gb_disk_budget() -> None:
    backend_dir = Path(__file__).resolve().parents[2]
    models_dir = backend_dir / "app" / "schemes" / "models"
    index_dir = backend_dir / "app" / "schemes" / "index_data"

    total_bytes = 0
    for d in (models_dir, index_dir):
        if d.exists():
            total_bytes += sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
    # Must stay strictly under 1 GB (1024 MB)
    assert total_bytes < 1024 * 1024 * 1024


def test_reranker_reorders_candidates_by_cross_encoder_score() -> None:
    fake_ce = MagicMock()
    # Second candidate gets highest cross-encoder score
    fake_ce.score_pairs.return_value = [0.10, 0.98, 0.40, 0.05]

    candidates = [
        ("c1", 0.90, "irrelevant text"),
        ("c2", 0.50, "exact cmchis coverage 5 lakh"),
        ("c3", 0.60, "partial match"),
        ("c4", 0.40, "other"),
    ]
    reranked = rerank_candidates("cmchis coverage", candidates, top_k=3, reranker=fake_ce)
    assert [item for item, _ in reranked] == ["c2", "c3", "c1"]


def test_scheme_retrieval_metrics_above_thresholds() -> None:
    backend_dir = Path(__file__).resolve().parents[2]
    dev_csv = backend_dir.parent / "evaluation" / "data" / "scheme_questions_dev.csv"
    rows = list(csv.DictReader(dev_csv.open(encoding="utf-8")))
    in_scope = [
        r
        for r in rows
        if r.get("expected_scheme") and r["expected_scheme"].upper() not in {"OUT_OF_SCOPE", "NONE", ""}
    ]
    assert len(in_scope) >= 50

    embed = get_embedding_backend("onnx")
    idx, recs = load_saved_index(backend_dir / "app" / "schemes" / "index_data")

    equiv = {
        "scheme_tn01": "cmchis",
        "scheme_c01": "pmjay",
        "scheme_c02": "pmjay",
        "scheme_tn02": "mrmbs",
        "scheme_c04": "esic",
    }
    r3 = r5 = 0
    mrr = 0.0
    for r in in_scope:
        chunks, _ = retrieve_hybrid_chunks(
            r["question"],
            faiss_index=idx,
            records=recs,
            embedding_backend=embed,
            top_k=5,
            use_reranker=True,
        )
        codes = [equiv.get(c[0].scheme_code, c[0].scheme_code) for c in chunks]
        exp = r["expected_scheme"]
        if exp in codes[:3]:
            r3 += 1
        if exp in codes[:5]:
            r5 += 1
        for rank, c in enumerate(codes, start=1):
            if c == exp:
                mrr += 1.0 / rank
                break

    n = len(in_scope)
    assert (r3 / n) >= 0.85
    assert (r5 / n) >= 0.90
    assert (mrr / n) >= 0.75


def test_extractive_fallback_citations_and_out_of_scope_refusal() -> None:
    backend_dir = Path(__file__).resolve().parents[2]
    embed = get_embedding_backend("onnx")
    idx, recs = load_saved_index(backend_dir / "app" / "schemes" / "index_data")

    ok = answer_scheme_question(
        "What does CMCHIS cover?",
        language="en",
        faiss_index=idx,
        records=recs,
        embedding_backend=embed,
        llm_provider=None,
        similarity_threshold=0.40,
        helpline="104",
        extractive_fallback=True,
    )
    assert ok.refused is False
    assert ok.extractive is True
    assert len(ok.citations) >= 1

    oos = answer_scheme_question(
        "How do I renew my driving license in Madurai?",
        language="en",
        faiss_index=idx,
        records=recs,
        embedding_backend=embed,
        llm_provider=None,
        similarity_threshold=0.40,
        helpline="104",
        extractive_fallback=True,
    )
    assert oos.refused is True
    assert len(oos.closest_schemes) >= 1
