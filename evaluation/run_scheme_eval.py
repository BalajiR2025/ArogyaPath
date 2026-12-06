"""Scheme eligibility and grounded RAG evaluation runner."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Literal

from app.core.database import Base, create_db_engine, create_session_factory
from app.schemes.embeddings import HashingEmbeddingBackend
from app.schemes.eligibility import HouseholdProfile, evaluate_all_schemes, load_scheme_rules
from app.schemes.indexer import ChunkRecord, build_scheme_index, load_saved_index
from app.schemes.rag import answer_scheme_question
from evaluation.loaders import (
    HouseholdEvalRow,
    SchemeQuestionRow,
    load_households,
    load_scheme_questions,
)
from evaluation.run_triage_eval import DEFAULT_CACHE_DIR, build_eval_provider

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_HOUSEHOLDS_PATH = EVAL_DIR / "data" / "households.csv"
DEFAULT_QUESTIONS_PATH = EVAL_DIR / "data" / "scheme_questions.csv"
DEFAULT_EVAL_RULES_DIR = EVAL_DIR / "data" / "eval_scheme_rules"
DEFAULT_EVAL_CORPUS_DIR = EVAL_DIR / "data" / "eval_scheme_corpus"
DEFAULT_EVAL_INDEX_DIR = EVAL_DIR / "cache" / "scheme_index"
DEFAULT_RESULTS_DIR = EVAL_DIR / "results"


def _canonical_chunk_ref(rec: ChunkRecord) -> str:
    return f"{rec.scheme_code.lower()}:p{rec.page}:c{rec.chunk_index}"


def evaluate_household_eligibility(
    rows: list[HouseholdEvalRow],
    *,
    rules_dir: Path = DEFAULT_EVAL_RULES_DIR,
) -> dict[str, Any]:
    """Evaluate deterministic scheme eligibility rules against gold_eligible_schemes."""
    rules = load_scheme_rules(rules_dir)
    scheme_ids = [r.id for r in rules if r.status != "retired"]

    exact_matches = 0
    per_scheme_hits = {sid: 0 for sid in scheme_ids}

    for row in rows:
        profile = HouseholdProfile(
            state=row.state,
            ration_card_type=row.ration_card_type,
            income_band=row.income_band,
            annual_income_inr=row.annual_income_inr,
            age_years=row.age_years,
            age_group=row.age_group,
            pregnant=row.pregnant,
            sex=row.sex,
            member_conditions_flag=row.member_conditions_flag,
        )
        verdicts = evaluate_all_schemes(profile, rules=rules)
        pred_eligible = sorted(v.scheme_id for v in verdicts if v.status == "eligible")
        gold_eligible = sorted(row.gold_eligible_schemes)
        if pred_eligible == gold_eligible:
            exact_matches += 1

        pred_set = set(pred_eligible)
        gold_set = set(gold_eligible)
        for sid in scheme_ids:
            if (sid in pred_set) == (sid in gold_set):
                per_scheme_hits[sid] += 1

    total = len(rows)
    return {
        "n_households": total,
        "exact_set_accuracy": round(exact_matches / total, 4) if total else 0.0,
        "per_scheme_accuracy": {
            sid: round(hits / total, 4) if total else 0.0
            for sid, hits in per_scheme_hits.items()
        },
    }


def evaluate_scheme_rag(
    questions: list[SchemeQuestionRow],
    *,
    corpus_dir: Path = DEFAULT_EVAL_CORPUS_DIR,
    index_dir: Path = DEFAULT_EVAL_INDEX_DIR,
    provider_name: Literal["gemini", "ollama"] = "gemini",
    seed: int = 42,
    offline_sim: bool = False,
    annotation_out_path: Path = DEFAULT_RESULTS_DIR / "answers_for_annotation.csv",
    similarity_threshold: float = 0.25,
) -> dict[str, Any]:
    """Evaluate scheme RAG citation precision, refusal rate, and export 100 answers for annotation."""
    backend = HashingEmbeddingBackend(dimension=256)
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    session_factory = create_session_factory(engine)
    with session_factory() as db:
        chunk_count = build_scheme_index(
            db,
            corpus_dir=corpus_dir,
            index_dir=index_dir,
            embedding_backend=backend,
        )
    engine.dispose()

    faiss_index, records = load_saved_index(index_dir)
    ref_by_chunk_id = {rec.chunk_id: _canonical_chunk_ref(rec) for rec in records}
    text_by_chunk_id = {rec.chunk_id: rec.content for rec in records}

    cached_llm = build_eval_provider(
        provider_name,
        cache_dir=DEFAULT_CACHE_DIR,
        seed=seed,
        offline_sim=offline_sim,
    )

    in_corpus_total = 0
    in_corpus_hit = 0
    cited_total = 0
    cited_gold_matches = 0
    out_corpus_total = 0
    out_corpus_refused = 0
    annotation_rows: list[dict[str, Any]] = []

    for q in questions:
        res = answer_scheme_question(
            q.question,
            language=q.language,
            scheme_code=q.scheme_code,
            faiss_index=faiss_index,
            records=records,
            embedding_backend=backend,
            llm_provider=cached_llm,
            similarity_threshold=similarity_threshold,
            top_k=4,
        )
        cited_refs = [ref_by_chunk_id.get(cid, cid) for cid in res.used_chunk_ids]
        if q.in_corpus:
            in_corpus_total += 1
            if not res.refused:
                cited_total += len(res.used_chunk_ids)
                matched = sum(
                    1
                    for cid, cref in zip(res.used_chunk_ids, cited_refs, strict=True)
                    if cref == q.gold_chunk_ref or cid == q.gold_chunk_ref
                )
                cited_gold_matches += matched
                if q.gold_chunk_ref in cited_refs or q.gold_chunk_ref in res.used_chunk_ids:
                    in_corpus_hit += 1
        else:
            out_corpus_total += 1
            if res.refused:
                out_corpus_refused += 1

        annotation_rows.append(
            {
                "id": q.id,
                "language": q.language,
                "question": q.question,
                "in_corpus": "true" if q.in_corpus else "false",
                "gold_chunk_ref": q.gold_chunk_ref,
                "refused": "true" if res.refused else "false",
                "predicted_answer": res.answer,
                "cited_chunk_refs": ";".join(cited_refs),
                "cited_texts": " || ".join(text_by_chunk_id.get(cid, "") for cid in res.used_chunk_ids),
                "hallucinated_claim": "",
            }
        )

    annotation_out_path.parent.mkdir(parents=True, exist_ok=True)
    with annotation_out_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "id",
                "language",
                "question",
                "in_corpus",
                "gold_chunk_ref",
                "refused",
                "predicted_answer",
                "cited_chunk_refs",
                "cited_texts",
                "hallucinated_claim",
            ],
        )
        writer.writeheader()
        writer.writerows(annotation_rows)

    return {
        "n_questions": len(questions),
        "indexed_chunks": chunk_count,
        "in_corpus_count": in_corpus_total,
        "out_of_corpus_count": out_corpus_total,
        "citation_precision": round(cited_gold_matches / cited_total, 4) if cited_total else 0.0,
        "citation_hit_rate": round(in_corpus_hit / in_corpus_total, 4) if in_corpus_total else 0.0,
        "correct_refusal_rate": (
            round(out_corpus_refused / out_corpus_total, 4) if out_corpus_total else 0.0
        ),
        "annotation_csv": str(annotation_out_path),
        "model": cached_llm.metadata(),
    }


def compute_hallucination_rate(annotated_csv_path: Path) -> dict[str, Any]:
    """Compute human-annotated hallucination rate from answers_for_annotation.csv."""
    if not annotated_csv_path.exists():
        raise FileNotFoundError(f"Annotated CSV not found: {annotated_csv_path}")

    total = 0
    answered = 0
    hallucinated_all = 0
    hallucinated_answered = 0

    with annotated_csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None or "hallucinated_claim" not in reader.fieldnames:
            raise ValueError("Annotated CSV missing 'hallucinated_claim' column")
        for line_num, row in enumerate(reader, start=2):
            raw = (row.get("hallucinated_claim") or "").strip().lower()
            if raw not in {"0", "1", "true", "false", "yes", "no"}:
                raise ValueError(
                    f"Row {line_num} has invalid/blank hallucinated_claim value {raw!r}; expected 0/1 or true/false"
                )
            flagged = raw in {"1", "true", "yes"}
            is_refused = (row.get("refused") or "").strip().lower() in {"true", "1", "yes"}
            total += 1
            if flagged:
                hallucinated_all += 1
            if not is_refused:
                answered += 1
                if flagged:
                    hallucinated_answered += 1

    if total == 0:
        raise ValueError("Annotated CSV contains zero rows")

    return {
        "total_annotated": total,
        "answered_count": answered,
        "hallucinated_count": hallucinated_all,
        "hallucination_rate_overall": round(hallucinated_all / total, 4),
        "hallucination_rate_answered": round(hallucinated_answered / answered, 4) if answered else 0.0,
    }


def run_scheme_evaluation(
    *,
    households_path: Path = DEFAULT_HOUSEHOLDS_PATH,
    questions_path: Path = DEFAULT_QUESTIONS_PATH,
    rules_dir: Path = DEFAULT_EVAL_RULES_DIR,
    corpus_dir: Path = DEFAULT_EVAL_CORPUS_DIR,
    index_dir: Path = DEFAULT_EVAL_INDEX_DIR,
    results_dir: Path = DEFAULT_RESULTS_DIR,
    provider: Literal["gemini", "ollama"] = "gemini",
    seed: int = 42,
    offline_sim: bool = False,
) -> dict[str, Any]:
    """Run full scheme evaluation (eligibility + RAG + annotation export) and save JSON."""
    households = load_households(households_path)
    questions = load_scheme_questions(questions_path)

    elig_summary = evaluate_household_eligibility(households, rules_dir=rules_dir)
    rag_summary = evaluate_scheme_rag(
        questions,
        corpus_dir=corpus_dir,
        index_dir=index_dir,
        provider_name=provider,
        seed=seed,
        offline_sim=offline_sim,
        annotation_out_path=results_dir / "answers_for_annotation.csv",
    )

    payload = {
        "run_date": datetime.now(timezone.utc).isoformat(),
        "seed": seed,
        "eligibility": elig_summary,
        "rag": rag_summary,
    }
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "scheme_eval.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return payload


def main() -> None:
    """CLI entrypoint for python -m evaluation.run_scheme_eval."""
    parser = argparse.ArgumentParser(description="Run ArogyaPath scheme eligibility and RAG evaluation.")
    parser.add_argument("--households", type=Path, default=DEFAULT_HOUSEHOLDS_PATH)
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS_PATH)
    parser.add_argument("--rules-dir", type=Path, default=DEFAULT_EVAL_RULES_DIR)
    parser.add_argument("--corpus-dir", type=Path, default=DEFAULT_EVAL_CORPUS_DIR)
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--provider", default="gemini", choices=["gemini", "ollama"])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--offline-sim", action="store_true")
    parser.add_argument("--compute-hallucination", type=Path, default=None)
    args = parser.parse_args()

    if args.compute_hallucination is not None:
        summary = compute_hallucination_rate(args.compute_hallucination)
        print(json.dumps(summary, indent=2))
        return

    res = run_scheme_evaluation(
        households_path=args.households,
        questions_path=args.questions,
        rules_dir=args.rules_dir,
        corpus_dir=args.corpus_dir,
        results_dir=args.results_dir,
        provider=args.provider,
        seed=args.seed,
        offline_sim=args.offline_sim,
    )
    print(
        f"[schemes] elig_acc={res['eligibility']['exact_set_accuracy']:.4f}, "
        f"cit_prec={res['rag']['citation_precision']:.4f}, "
        f"refusal={res['rag']['correct_refusal_rate']:.4f}"
    )


if __name__ == "__main__":
    main()
