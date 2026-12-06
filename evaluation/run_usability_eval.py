"""Usability task-timing and SUS score aggregation script (non-PII CSV)."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import numpy as np

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_USABILITY_CSV = EVAL_DIR / "data" / "usability_sample.csv"
DEFAULT_RESULTS_DIR = EVAL_DIR / "results"

DISALLOWED_PII_COLUMNS = {"name", "patient_name", "phone", "mobile", "email", "aadhaar", "address"}


def compute_sus_score(answers: list[int]) -> float:
    """Compute standard 0-100 Brooke System Usability Scale (SUS) score from 10 Likert items (1..5)."""
    if len(answers) != 10:
        raise ValueError(f"Expected 10 SUS items, got {len(answers)}")
    if any(a < 1 or a > 5 for a in answers):
        raise ValueError("All SUS item scores must be integers in [1, 5]")
    odd_contrib = sum(answers[idx] - 1 for idx in range(0, 10, 2))
    even_contrib = sum(5 - answers[idx] for idx in range(1, 10, 2))
    return round(float((odd_contrib + even_contrib) * 2.5), 2)


def analyze_usability_csv(csv_path: Path) -> dict[str, Any]:
    """Validate non-PII usability study CSV and compute mean time and SUS score per condition."""
    if not csv_path.exists():
        raise FileNotFoundError(f"Usability CSV not found: {csv_path}")

    by_condition: dict[str, list[tuple[float, float]]] = {}
    is_synthetic = False

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError(f"Usability CSV '{csv_path}' is empty")
        cols = {c.strip().lower() for c in reader.fieldnames if c}
        pii_hits = cols & DISALLOWED_PII_COLUMNS
        if pii_hits:
            raise ValueError(f"Disallowed PII columns present in usability CSV: {sorted(pii_hits)}")
        required = {"condition", "duration_sec"}
        missing = required - cols
        if missing:
            raise ValueError(f"Usability CSV missing required columns: {sorted(missing)}")

        for line_num, row in enumerate(reader, start=2):
            cond = (row.get("condition") or "").strip()
            if not cond:
                raise ValueError(f"Missing condition at line {line_num}")
            dur = float((row.get("duration_sec") or "").strip())
            if dur < 0:
                raise ValueError(f"Negative duration_sec at line {line_num}")

            if all(f"sus_q{i}" in cols for i in range(1, 11)):
                q_vals = [int(float((row.get(f"sus_q{i}") or "").strip())) for i in range(1, 11)]
                sus = compute_sus_score(q_vals)
            elif "sus_score" in cols:
                sus = float((row.get("sus_score") or "").strip())
            else:
                raise ValueError("Usability CSV must include sus_q1..sus_q10 or sus_score")

            if (row.get("synthetic_sample") or "").strip().lower() in {"true", "1"}:
                is_synthetic = True
            by_condition.setdefault(cond, []).append((dur, sus))

    if not by_condition:
        raise ValueError("Usability CSV contains zero sessions")

    conditions_summary: dict[str, Any] = {}
    for cond, pairs in sorted(by_condition.items()):
        durs = np.asarray([p[0] for p in pairs], dtype=np.float64)
        suses = np.asarray([p[1] for p in pairs], dtype=np.float64)
        conditions_summary[cond] = {
            "n": len(pairs),
            "mean_duration_sec": round(float(np.mean(durs)), 2),
            "sd_duration_sec": round(float(np.std(durs, ddof=1)) if len(durs) > 1 else 0.0, 2),
            "mean_sus_score": round(float(np.mean(suses)), 2),
            "sd_sus_score": round(float(np.std(suses, ddof=1)) if len(suses) > 1 else 0.0, 2),
        }

    return {
        "run_date": datetime.now(timezone.utc).isoformat(),
        "input_csv": str(csv_path),
        "synthetic_sample": is_synthetic,
        "conditions": conditions_summary,
    }


def run_usability_evaluation(
    *,
    input_csv: Path = DEFAULT_USABILITY_CSV,
    results_dir: Path = DEFAULT_RESULTS_DIR,
) -> dict[str, Any]:
    """Analyze usability study CSV and write evaluation/results/usability_eval.json."""
    summary = analyze_usability_csv(input_csv)
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "usability_eval.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return summary


def main() -> None:
    """CLI entrypoint for python -m evaluation.run_usability_eval."""
    parser = argparse.ArgumentParser(description="Analyze non-PII usability timing and SUS CSV.")
    parser.add_argument("--input", type=Path, default=DEFAULT_USABILITY_CSV)
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    args = parser.parse_args()

    res = run_usability_evaluation(input_csv=args.input, results_dir=args.results_dir)
    for cond, stats in res["conditions"].items():
        print(
            f"[usability {cond}] n={stats['n']}, "
            f"mean_time={stats['mean_duration_sec']:.1f}s, "
            f"mean_SUS={stats['mean_sus_score']:.1f}"
        )


if __name__ == "__main__":
    main()
