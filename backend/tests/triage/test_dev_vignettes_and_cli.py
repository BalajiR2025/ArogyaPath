"""Tests for the 60 synthetic dev vignettes and the triage CLI."""

import csv
from pathlib import Path

from app.triage.cli import main as cli_main
from app.triage.engine import evaluate_case
from app.triage.schemas import Features, TriageLevel

VIGNETTES_CSV = Path(__file__).resolve().parents[3] / "evaluation" / "data" / "vignettes_dev.csv"


def _load_vignettes() -> list[dict[str, str]]:
    with VIGNETTES_CSV.open("r", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_dev_vignettes_schema_counts_and_pending_review() -> None:
    rows = _load_vignettes()
    assert len(rows) == 60
    assert sum(1 for r in rows if r["language"] == "en") == 20
    assert sum(1 for r in rows if r["language"] == "ta") == 20
    assert sum(1 for r in rows if r["language"] == "tg") == 20
    assert all(r["doctor_review"] == "pending" for r in rows)
    assert {r["gold_level"] for r in rows} == {"RED", "AMBER", "GREEN"}


def test_every_red_dev_vignette_caught_by_rules_plus_keywords() -> None:
    rows = _load_vignettes()
    red_rows = [r for r in rows if r["gold_level"] == "RED"]
    assert len(red_rows) == 27

    for row in red_rows:
        pregnant = True if row["pregnant"].lower() == "true" else None
        features = Features(
            age_years=float(row["age"]),
            sex=row["sex"],  # type: ignore[arg-type]
            pregnant=pregnant,
            duration_hours=float(row["duration_hours"]),
            severity=row["severity"],  # type: ignore[arg-type]
            extraction_complete=True,
        )
        result = evaluate_case(features, raw_text=row["text"])
        assert result.level == TriageLevel.RED, (
            f"Missed RED vignette {row['id']} ({row['language']}): {row['text']} -> got {result.level}"
        )


def test_green_dev_vignettes_do_not_false_fire_red_or_amber_rules() -> None:
    rows = _load_vignettes()
    green_rows = [r for r in rows if r["gold_level"] == "GREEN"]
    for row in green_rows:
        features = Features(
            age_years=float(row["age"]),
            sex=row["sex"],  # type: ignore[arg-type]
            duration_hours=float(row["duration_hours"]),
            severity=row["severity"],  # type: ignore[arg-type]
            extraction_complete=True,
        )
        result = evaluate_case(features, raw_text=row["text"])
        assert result.rules_level == TriageLevel.GREEN, f"{row['id']} fired rule: {result.rule_hits}"
        assert result.keywords_level == TriageLevel.GREEN, f"{row['id']} fired kw: {result.matched_keyword_ids}"
        # With open clarifying questions, Invariant I3 guarantees AMBER (never GREEN)
        assert result.level == TriageLevel.AMBER


def test_cli_outputs_level_rules_and_questions(capsys) -> None:
    code = cli_main(["severe bleeding", "--age", "4", "--sex", "f"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Level: RED" in out
    assert "BLEED_001@v1" in out

    code_vague = cli_main(["feeling unwell", "--age", "4", "--sex", "f"])
    assert code_vague == 0
    out_vague = capsys.readouterr().out
    assert "Level: AMBER" in out_vague
    assert "Questions:" in out_vague
