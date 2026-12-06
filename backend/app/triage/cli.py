"""CLI to test deterministic triage rules and questions from the terminal."""

import argparse
import json
from typing import Sequence

from app.triage.engine import evaluate_case
from app.triage.schemas import Features, PresenceState


def _parse_answers(raw_answers: list[str]) -> tuple[dict[str, PresenceState], list[str]]:
    """Parse --answer ontology_id=yes|no pairs into symptom states and asked ids."""
    symptoms: dict[str, PresenceState] = {}
    asked_ids: list[str] = []
    for item in raw_answers:
        if "=" not in item:
            raise ValueError(f"Expected ontology_id=yes|no, got '{item}'")
        key, value = item.split("=", 1)
        norm_val = value.strip().lower()
        if norm_val in {"yes", "y", "true", "1", "present"}:
            symptoms[key.strip()] = PresenceState.PRESENT
        elif norm_val in {"no", "n", "false", "0", "absent"}:
            symptoms[key.strip()] = PresenceState.ABSENT
        else:
            raise ValueError(f"Invalid answer value '{value}'; expected yes or no")
        asked_ids.append(f"q_{key.strip()}")
    return symptoms, asked_ids


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser."""
    parser = argparse.ArgumentParser(description="ArogyaPath deterministic triage CLI")
    parser.add_argument("text", help="Symptom description in English, Tamil, or Tanglish")
    parser.add_argument("--age", type=float, default=None, help="Patient age in years")
    parser.add_argument(
        "--sex",
        choices=["f", "m", "other", "unknown"],
        default="unknown",
        help="Patient sex",
    )
    parser.add_argument("--pregnant", action="store_true", help="Mark patient as pregnant")
    parser.add_argument(
        "--duration-hours", type=float, default=None, help="Symptom duration in hours"
    )
    parser.add_argument(
        "--severity",
        choices=["mild", "moderate", "severe", "unknown"],
        default="unknown",
        help="Reported symptom severity",
    )
    parser.add_argument(
        "--answer",
        action="append",
        default=[],
        help="Clarifying answer as ontology_id=yes|no (repeatable)",
    )
    parser.add_argument(
        "--incomplete",
        action="store_true",
        help="Mark symptom extraction as incomplete",
    )
    parser.add_argument("--json", action="store_true", help="Output JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run deterministic triage on CLI inputs and print level, rule IDs, and questions."""
    parser = build_parser()
    args = parser.parse_args(argv)

    symptoms, asked_ids = _parse_answers(args.answer)
    features = Features(
        age_years=args.age,
        sex=args.sex,
        pregnant=True if args.pregnant else None,
        duration_hours=args.duration_hours,
        severity=args.severity,
        symptoms=symptoms,
        extraction_complete=not args.incomplete,
    )
    result = evaluate_case(
        features,
        raw_text=args.text,
        asked_question_ids=asked_ids,
    )

    if args.json:
        print(result.model_dump_json(indent=2))
        return 0

    rule_ids = [f"{hit.rule_id}@v{hit.version}" for hit in result.rule_hits]
    print(f"Level: {result.level.value}")
    print(f"Rule IDs: {json.dumps(rule_ids)}")
    print(f"Matched Keywords: {json.dumps(result.matched_keyword_ids)}")
    if result.open_questions:
        print("Questions:")
        for idx, q in enumerate(result.open_questions, start=1):
            print(f"  {idx}. [{q.id} -> {q.ontology_id}] {q.question_en}")
    else:
        print("Questions: none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
