"""Triage evaluation runner for systems S0-S3 and ablations A1-A4."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.llm.base import DEFAULT_TIMEOUT_SECONDS, LLMError, LLMProvider
from app.llm.escalate import run_escalate_only_check
from app.llm.extraction import extract_symptoms
from app.llm.gemini import GeminiProvider
from app.llm.ollama import OllamaProvider
from app.llm.router import LLMRouterProvider, load_providers_config
from app.triage.engine import evaluate_rules
from app.triage.keywords import apply_keyword_matches, match_keywords
from app.triage.loader import load_rules
from app.triage.normalise import normalise_input
from app.triage.questions import enforce_green_invariant, select_next_questions
from app.triage.schemas import Features, PresenceState, TriageLevel, max_level
from evaluation.cache import CachedLLMProvider
from evaluation.guard import (
    DEFAULT_DEV_LOG_PATH,
    compute_artifacts_fingerprint,
    log_dev_run,
    sha256_file,
    verify_test_split_allowed,
)
from evaluation.loaders import VignetteRow, load_vignettes
from evaluation.metrics import compute_triage_report
from evaluation.triage_sim import SimulatedEvalLLMProvider

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_VIGNETTES_PATH = EVAL_DIR / "data" / "vignettes.csv"
DEFAULT_CACHE_DIR = EVAL_DIR / "cache" / "llm"
DEFAULT_RESULTS_DIR = EVAL_DIR / "results"
PROMPTS_DIR = EVAL_DIR / "prompts"

SystemId = Literal["S0", "S1", "S2", "S3"]
AblationId = Literal["none", "A1", "A2", "A3", "A4"]


class ZeroShotTriageOutput(BaseModel):
    """Schema for S0 zero-shot and S1 guideline-prompt triage baselines."""

    model_config = ConfigDict(extra="ignore")

    level: TriageLevel
    reason: str = Field(default="")


def build_eval_provider(
    provider_name: str,
    *,
    cache_dir: Path,
    seed: int,
    offline_sim: bool = False,
    pin_model: str = "",
) -> CachedLLMProvider:
    """Instantiate a pinned provider (no failover) wrapped with disk-backed prompt-hash caching."""
    settings = get_settings()
    if offline_sim:
        sim = SimulatedEvalLLMProvider(model=pin_model or f"sim-{provider_name}-v1")
        sim.provider_name = provider_name
        return CachedLLMProvider(
            sim,
            cache_dir=cache_dir,
            model_name=sim.model,
            model_version="offline_simulated",
            seed=seed,
        )

    if provider_name == "gemini" and not pin_model:
        inner: LLMProvider = GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            max_retries=settings.llm_max_retries,
        )
        model_name = settings.gemini_model
    elif provider_name == "ollama":
        inner = OllamaProvider(
            base_url=settings.ollama_url,
            model=pin_model or settings.ollama_model,
            max_retries=settings.llm_max_retries,
        )
        model_name = pin_model or settings.ollama_model
    else:
        configs = load_providers_config(settings.llm_providers_config or None)
        matched = next((c for c in configs if c.name.lower() == provider_name.lower()), None)
        if matched is None:
            raise ValueError(f"Unknown pinned provider '{provider_name}' in providers.yaml")
        model_name = pin_model or matched.model
        inner = LLMRouterProvider(
            configs=configs,
            settings=settings,
            pinned_provider=matched.name,
            pinned_model=model_name,
            max_retries=settings.llm_max_retries,
        )

    return CachedLLMProvider(
        inner,
        cache_dir=cache_dir,
        model_name=model_name,
        model_version="live_pinned",
        seed=seed,
    )


def _render_baseline_prompt(template_name: str, row: VignetteRow) -> str:
    template = (PROMPTS_DIR / template_name).read_text(encoding="utf-8")
    pregnant_str = str(row.pregnant).lower() if row.pregnant is not None else "unknown"
    return (
        template.replace("{age_group}", row.age_group)
        .replace("{sex}", row.sex)
        .replace("{pregnant}", pregnant_str)
        .replace("{user_text}", row.text)
    )


def evaluate_single_vignette(
    row: VignetteRow,
    *,
    system: SystemId,
    ablation: AblationId,
    llm_provider: CachedLLMProvider | None,
    rules: list[Any],
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Run S0, S1, S2, or S3 (+ ablation A1-A4) on one vignette and return prediction record."""
    t_start = time.perf_counter()

    if system in {"S0", "S1"}:
        if llm_provider is None:
            raise ValueError(f"System {system} requires an LLMProvider")
        tmpl = "s0_zero_shot.txt" if system == "S0" else "s1_guideline.txt"
        prompt = _render_baseline_prompt(tmpl, row)
        llm_failed = False
        try:
            out = llm_provider.generate_json(prompt, ZeroShotTriageOutput, timeout=timeout)
            pred_level = out.level
        except LLMError:
            llm_failed = True
            pred_level = TriageLevel.AMBER
        elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        return {
            "id": row.id,
            "language": row.language,
            "split": row.split,
            "category": row.category,
            "hard_case_type": row.hard_case_type,
            "gold_level": row.gold_level.value,
            "labeller_1": row.labeller_1.value,
            "labeller_2": row.labeller_2.value,
            "pred_level": pred_level.value,
            "questions_asked": [],
            "llm_failed": llm_failed,
            "latency_ms": elapsed_ms,
        }

    # S2 (rules + keywords only) or S3 (full system + optional ablations A1..A4)
    effective_llm = None if system == "S2" else llm_provider
    base_features = Features(
        age_years=row.default_age_years(),
        sex=row.sex,
        pregnant=row.pregnant,
        extraction_complete=True,
    )

    # 1. Keyword short-circuit (removed under ablation A1)
    if system == "S3" and ablation == "A1":
        keywords_level = TriageLevel.GREEN
        kw_features = base_features
    else:
        kw_res = match_keywords(row.text)
        keywords_level = kw_res.level
        kw_features = base_features.model_copy(
            update={"symptoms": apply_keyword_matches(base_features.symptoms, kw_res)}
        )

    if keywords_level == TriageLevel.RED and not (system == "S3" and ablation == "A1"):
        elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        return {
            "id": row.id,
            "language": row.language,
            "split": row.split,
            "category": row.category,
            "hard_case_type": row.hard_case_type,
            "gold_level": row.gold_level.value,
            "labeller_1": row.labeller_1.value,
            "labeller_2": row.labeller_2.value,
            "pred_level": TriageLevel.RED.value,
            "questions_asked": [],
            "llm_failed": False,
            "latency_ms": elapsed_ms,
        }

    # 2. Normalisation (skipped under ablation A4)
    llm_failed = False
    normalised_text = row.text
    if system == "S3" and ablation != "A4":
        norm_res = normalise_input(row.text, llm_provider=effective_llm, timeout=timeout)
        normalised_text = norm_res.normalised_text
        if norm_res.llm_error is not None:
            llm_failed = True
        elif norm_res.used_llm_fallback:
            # Also match keywords on newly normalised text (preserving normal S3 flow)
            norm_kw = match_keywords(normalised_text)
            keywords_level = max_level(keywords_level, norm_kw.level)
            kw_features = kw_features.model_copy(
                update={"symptoms": apply_keyword_matches(kw_features.symptoms, norm_kw)}
            )

    # Wait: even offline lexicon normalisation in A4 vs S3 affects extraction & keyword cues!
    if system == "S3" and ablation != "A4":
        norm_kw = match_keywords(normalised_text)
        keywords_level = max_level(keywords_level, norm_kw.level)
        kw_features = kw_features.model_copy(
            update={"symptoms": apply_keyword_matches(kw_features.symptoms, norm_kw)}
        )

    # 3. LLM extraction
    merged_features = kw_features
    if effective_llm is not None and not llm_failed:
        try:
            ext_res = extract_symptoms(normalised_text, llm_provider=effective_llm, timeout=timeout)
            combined = dict(kw_features.symptoms)
            for sid, state in ext_res.symptoms.items():
                if combined.get(sid) == PresenceState.PRESENT:
                    continue
                if combined.get(sid, PresenceState.UNKNOWN) == PresenceState.UNKNOWN:
                    combined[sid] = state
            merged_features = kw_features.model_copy(
                update={
                    "symptoms": combined,
                    "duration_hours": ext_res.duration_hours,
                    "severity": ext_res.severity,
                }
            )
        except LLMError:
            llm_failed = True
            merged_features = kw_features

    # 4. Deterministic rules
    kw_rules_level, _, _ = evaluate_rules(kw_features, rules=rules, allow_drafts=True)
    rules_level, rule_hits, _ = evaluate_rules(merged_features, rules=rules, allow_drafts=True)
    det_level = max_level(rules_level, keywords_level)

    # 5. Clarifying questions (removed / answered unknown under ablation A3)
    if system == "S3" and ablation == "A3":
        open_questions = []
    else:
        def _probe(candidate: Features) -> TriageLevel:
            lvl, _, _ = evaluate_rules(candidate, rules=rules, allow_drafts=True)
            return max_level(lvl, keywords_level)

        open_questions = select_next_questions(
            kw_features if llm_failed else merged_features,
            current_level=max_level(kw_rules_level, keywords_level) if llm_failed else det_level,
            asked_question_ids=[],
            level_probe=_probe,
        )

    # 6. Escalate-only LLM check (removed under ablation A2)
    escalation_level: TriageLevel | None = None
    if (
        effective_llm is not None
        and not llm_failed
        and det_level != TriageLevel.RED
        and not (system == "S3" and ablation == "A2")
    ):
        try:
            esc = run_escalate_only_check(
                row.text,
                features=merged_features,
                current_level=det_level,
                current_rule_hits=rule_hits,
                llm_provider=effective_llm,
                rules=rules,
                timeout=timeout,
            )
            escalation_level = esc.escalation_level
        except LLMError:
            llm_failed = True
            escalation_level = None

    # 7. Safety invariants I1-I3
    if llm_failed:
        final_level = max_level(kw_rules_level, keywords_level, TriageLevel.AMBER)
    else:
        combined_level = max_level(rules_level, keywords_level, escalation_level)
        final_level = enforce_green_invariant(
            base_level=combined_level,
            extraction_complete=merged_features.extraction_complete,
            open_questions=open_questions,
        )

    elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
    return {
        "id": row.id,
        "language": row.language,
        "split": row.split,
        "category": row.category,
        "hard_case_type": row.hard_case_type,
        "gold_level": row.gold_level.value,
        "labeller_1": row.labeller_1.value,
        "labeller_2": row.labeller_2.value,
        "pred_level": final_level.value,
        "questions_asked": [q.id for q in open_questions],
        "llm_failed": llm_failed,
        "latency_ms": elapsed_ms,
    }


def run_triage_evaluation(
    *,
    system: SystemId,
    ablation: AblationId = "none",
    split: Literal["dev", "test"] = "dev",
    provider: str = "gemini",
    pin_model: str = "",
    seed: int = 42,
    confirm_final: bool = False,
    vignettes_path: Path = DEFAULT_VIGNETTES_PATH,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    results_dir: Path = DEFAULT_RESULTS_DIR,
    dev_log_path: Path = DEFAULT_DEV_LOG_PATH,
    offline_sim: bool = False,
    n_resamples: int = 1000,
) -> dict[str, Any]:
    """Execute triage evaluation, enforce test-split guard, compute metrics, and save result JSON."""
    if system != "S3" and ablation != "none":
        raise ValueError(f"Ablations A1-A4 apply only to system S3, got system={system}, ablation={ablation}")

    artifacts_sha = compute_artifacts_fingerprint()
    if split == "test":
        verify_test_split_allowed(
            dev_log_path,
            confirm_final=confirm_final,
            current_artifacts_sha256=artifacts_sha,
        )

    rows = load_vignettes(vignettes_path, split=split)
    data_sha = sha256_file(vignettes_path)
    rules = load_rules()

    cached_provider: CachedLLMProvider | None = None
    if system != "S2":
        cached_provider = build_eval_provider(
            provider,
            cache_dir=cache_dir,
            seed=seed,
            offline_sim=offline_sim,
            pin_model=pin_model,
        )

    predictions = [
        evaluate_single_vignette(
            row,
            system=system,
            ablation=ablation,
            llm_provider=cached_provider,
            rules=rules,
        )
        for row in rows
    ]

    metrics = compute_triage_report(predictions, n_resamples=n_resamples, seed=seed)
    run_date = datetime.now(timezone.utc).isoformat()
    provider_meta = (
        cached_provider.metadata()
        if cached_provider is not None
        else {
            "provider": "none",
            "model_name": "deterministic_rules_keywords",
            "model_version": "rules_v1",
            "temperature": None,
            "seed": seed,
            "cache_hits": 0,
            "cache_misses": 0,
        }
    )

    results_dir.mkdir(parents=True, exist_ok=True)
    out_file = results_dir / f"triage_{system}_{ablation}_{split}.json"
    result_payload: dict[str, Any] = {
        "system": system,
        "ablation": ablation,
        "split": split,
        "run_date": run_date,
        "seed": seed,
        "data_file": str(vignettes_path),
        "data_sha256": data_sha,
        "artifacts_sha256": artifacts_sha,
        "model": provider_meta,
        "metrics": metrics,
        "predictions": predictions,
    }
    out_file.write_text(json.dumps(result_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    if split == "dev":
        log_dev_run(
            dev_log_path,
            system=system,
            ablation=ablation,
            provider=provider_meta["provider"],
            data_sha256=data_sha,
            artifacts_sha256=artifacts_sha,
            result_file=str(out_file),
        )

    return result_payload


def main() -> None:
    """CLI entrypoint for python -m evaluation.run_triage_eval."""
    parser = argparse.ArgumentParser(description="Run ArogyaPath triage evaluation.")
    parser.add_argument("--system", required=True, choices=["S0", "S1", "S2", "S3"])
    parser.add_argument("--ablation", default="none", choices=["none", "A1", "A2", "A3", "A4"])
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument("--provider", default="gemini")
    parser.add_argument("--pin-model", default="")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--confirm-final", action="store_true")
    parser.add_argument("--vignettes", type=Path, default=DEFAULT_VIGNETTES_PATH)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--offline-sim", action="store_true")
    args = parser.parse_args()

    res = run_triage_evaluation(
        system=args.system,
        ablation=args.ablation,
        split=args.split,
        provider=args.provider,
        pin_model=args.pin_model,
        seed=args.seed,
        confirm_final=args.confirm_final,
        vignettes_path=args.vignettes,
        cache_dir=args.cache_dir,
        results_dir=args.results_dir,
        offline_sim=args.offline_sim,
    )
    overall = res["metrics"]["overall"]
    print(
        f"[{res['system']} ablation={res['ablation']} split={res['split']}] "
        f"RED recall={overall['red_recall']['estimate']:.4f}, "
        f"under={overall['under_triage_rate']['estimate']:.4f}, "
        f"kappa={overall['weighted_kappa']['estimate']:.4f}, "
        f"macro_f1={overall['macro_f1']['estimate']:.4f}"
    )


if __name__ == "__main__":
    main()
