"""Calibrate scheme retrieval threshold and compute Recall@3, Recall@5, and refusal rate."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.schemes.embeddings import get_sentence_transformer_backend  # noqa: E402
from app.schemes.indexer import load_saved_index  # noqa: E402
from app.schemes.rag import answer_scheme_question, retrieve_hybrid_chunks  # noqa: E402


def main() -> None:
    settings = get_settings()
    index_dir = ROOT / "backend" / "app" / "schemes" / "index_data"
    faiss_idx, records = load_saved_index(index_dir)
    backend = get_sentence_transformer_backend(settings.schemes_embedding_model)

    dev_csv = ROOT / "evaluation" / "data" / "scheme_questions_dev.csv"
    with dev_csv.open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    in_scope = [r for r in rows if r["in_corpus"].strip().lower() == "true"]
    out_scope = [r for r in rows if r["in_corpus"].strip().lower() == "false"]

    r_at_3 = 0
    r_at_5 = 0
    in_scores: list[float] = []
    out_scores: list[float] = []

    for r in in_scope:
        lang = "ta" if r["language"] == "ta" else "en"
        top5, best_sim = retrieve_hybrid_chunks(
            r["question"],
            faiss_index=faiss_idx,
            records=records,
            embedding_backend=backend,
            top_k=5,
        )
        codes5 = [rec.scheme_code.lower() for rec, _, _ in top5]
        expected = r["expected_scheme"].strip().lower()
        if expected in codes5[:3]:
            r_at_3 += 1
        if expected in codes5[:5]:
            r_at_5 += 1
        best_hyb = max((h for _, _, h in top5), default=0.0)
        in_scores.append(best_hyb)

    for r in out_scope:
        top5, best_sim = retrieve_hybrid_chunks(
            r["question"],
            faiss_index=faiss_idx,
            records=records,
            embedding_backend=backend,
            top_k=5,
        )
        best_hyb = max((h for _, _, h in top5), default=0.0)
        out_scores.append(best_hyb)

    sweep: list[dict[str, object]] = []
    for thr in (0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50):
        in_answered = sum(1 for s in in_scores if s >= thr)
        out_refused = sum(1 for s in out_scores if s < thr)
        sweep.append(
            {
                "threshold": thr,
                "in_scope_answered_rate": round(in_answered / len(in_scope), 4),
                "out_of_scope_refusal_rate": round(out_refused / len(out_scope), 4),
            }
        )

    # Verify end-to-end extractive fallback (LLM off) at calibrated threshold
    chosen_thr = settings.schemes_similarity_threshold
    extractive_ok = 0
    for r in in_scope:
        lang = "ta" if r["language"] == "ta" else "en"
        ans = answer_scheme_question(
            r["question"],
            language=lang,
            faiss_index=faiss_idx,
            records=records,
            embedding_backend=backend,
            llm_provider=None,
            similarity_threshold=chosen_thr,
            extractive_fallback=True,
        )
        if not ans.refused and ans.citations:
            extractive_ok += 1

    out_refused_final = 0
    for r in out_scope:
        lang = "ta" if r["language"] == "ta" else "en"
        ans = answer_scheme_question(
            r["question"],
            language=lang,
            faiss_index=faiss_idx,
            records=records,
            embedding_backend=backend,
            llm_provider=None,
            similarity_threshold=chosen_thr,
            extractive_fallback=True,
        )
        if ans.refused:
            out_refused_final += 1

    summary = {
        "total_questions": len(rows),
        "in_scope_count": len(in_scope),
        "out_of_scope_count": len(out_scope),
        "recall_at_3": round(r_at_3 / len(in_scope), 4),
        "recall_at_5": round(r_at_5 / len(in_scope), 4),
        "in_score_min": round(min(in_scores), 4),
        "out_score_max": round(max(out_scores), 4),
        "chosen_threshold": chosen_thr,
        "extractive_answered_with_citations_rate": round(extractive_ok / len(in_scope), 4),
        "out_of_scope_refusal_rate": round(out_refused_final / len(out_scope), 4),
        "threshold_sweep": sweep,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
