"""Top-level evaluation orchestrator invoked by `make eval`."""

import argparse
from pathlib import Path
from typing import Literal

from app.core.config import get_settings
from evaluation.make_tables import DEFAULT_RESULTS_DIR, generate_all_tables_and_figures
from evaluation.run_facility_eval import run_facility_evaluation
from evaluation.run_scheme_eval import run_scheme_evaluation
from evaluation.run_triage_eval import AblationId, SystemId, run_triage_evaluation
from evaluation.run_usability_eval import run_usability_evaluation


def run_all_dev_evaluations(
    *,
    provider: Literal["gemini", "ollama"] = "gemini",
    seed: int = 42,
    offline_sim: bool | None = None,
    results_dir: Path = DEFAULT_RESULTS_DIR,
) -> list[Path]:
    """Run dev triage baselines, ablations, scheme, facility, usability, and tables/figures."""
    settings = get_settings()
    if offline_sim is None:
        # Automatically fall back to deterministic simulation when no live LLM credentials exist
        use_sim = (provider == "gemini" and not settings.gemini_api_key.strip())
    else:
        use_sim = offline_sim

    mode_label = "offline_simulated" if use_sim else f"live ({provider})"
    print(f"[eval] Running triage evaluation suite on dev split (LLM mode: {mode_label})")

    runs: list[tuple[SystemId, AblationId]] = [
        ("S0", "none"),
        ("S1", "none"),
        ("S2", "none"),
        ("S3", "none"),
        ("S3", "A1"),
        ("S3", "A2"),
        ("S3", "A3"),
        ("S3", "A4"),
    ]
    for sys_id, ab_id in runs:
        run_triage_evaluation(
            system=sys_id,
            ablation=ab_id,
            split="dev",
            provider=provider,
            seed=seed,
            results_dir=results_dir,
            offline_sim=use_sim,
        )

    print("[eval] Running scheme eligibility and RAG evaluation...")
    run_scheme_evaluation(
        results_dir=results_dir,
        provider=provider,
        seed=seed,
        offline_sim=use_sim,
    )

    print("[eval] Running facility recommender evaluation...")
    run_facility_evaluation(results_dir=results_dir)

    print("[eval] Running usability sample aggregation...")
    run_usability_evaluation(results_dir=results_dir)

    print("[eval] Generating LaTeX tables and PDF figures...")
    return generate_all_tables_and_figures(results_dir, split="dev")


def main() -> None:
    """CLI entrypoint for `python -m evaluation.run_eval` (`make eval`)."""
    parser = argparse.ArgumentParser(description="Run full ArogyaPath dev evaluation pipeline.")
    parser.add_argument("--provider", default="gemini", choices=["gemini", "ollama"])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--offline-sim", action="store_true", default=None)
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    args = parser.parse_args()

    artifacts = run_all_dev_evaluations(
        provider=args.provider,
        seed=args.seed,
        offline_sim=args.offline_sim,
        results_dir=args.results_dir,
    )
    print(f"[eval] Generated {len(artifacts)} table/figure artifacts in {args.results_dir}")


if __name__ == "__main__":
    main()
