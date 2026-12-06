"""Tests for evaluation loaders, metrics, bootstrap CIs, McNemar, guard, runners, and tables."""

import csv
import json
from pathlib import Path

import pytest
from sklearn.metrics import cohen_kappa_score

from app.llm.base import LLMProvider, TModel
from evaluation.cache import CachedLLMProvider
from evaluation.guard import (
    TestSplitGuardError,
    log_dev_run,
    sha256_file,
    verify_test_split_allowed,
)
from evaluation.loaders import (
    DatasetValidationError,
    load_facility_scenarios,
    load_households,
    load_scheme_questions,
    load_vignettes,
)
from evaluation.make_tables import generate_all_tables_and_figures
from evaluation.metrics import (
    bootstrap_ci,
    cohens_kappa,
    latency_stats,
    macro_f1,
    mcnemar_red_test,
    over_triage_rate,
    red_recall,
    under_triage_rate,
    weighted_cohens_kappa,
)
from evaluation.run_facility_eval import run_facility_evaluation
from evaluation.run_scheme_eval import (
    compute_hallucination_rate,
    evaluate_household_eligibility,
)
from evaluation.run_triage_eval import DEFAULT_VIGNETTES_PATH, run_triage_evaluation
from evaluation.run_usability_eval import analyze_usability_csv, compute_sus_score


class _CountingDummyProvider(LLMProvider):
    provider_name = "dummy"

    def __init__(self) -> None:
        super().__init__(temperature=0.0, max_retries=0)
        self.calls = 0

    def _call_raw(self, prompt: str, schema: type[TModel], timeout: float) -> str:
        self.calls += 1
        return json.dumps({"level": "RED", "reason": "dummy"})


def test_metrics_against_hand_computed_values() -> None:
    """Verify RED recall, under/over-triage, macro-F1, weighted kappa, latency, and McNemar."""
    y_true = ["RED", "RED", "AMBER", "GREEN", "GREEN"]
    y_pred = ["RED", "AMBER", "RED", "GREEN", "AMBER"]

    assert red_recall(y_true, y_pred) == pytest.approx(0.5)
    assert under_triage_rate(y_true, y_pred) == pytest.approx(0.2)
    assert over_triage_rate(y_true, y_pred) == pytest.approx(0.4)
    # RED F1 = 1/2, AMBER F1 = 0, GREEN F1 = 2/3 => macro F1 = 7/18
    assert macro_f1(y_true, y_pred) == pytest.approx(7.0 / 18.0)

    expected_unweighted = float(
        cohen_kappa_score(y_true, y_pred, labels=["GREEN", "AMBER", "RED"])
    )
    expected_weighted = float(
        cohen_kappa_score(y_true, y_pred, labels=["GREEN", "AMBER", "RED"], weights="quadratic")
    )
    assert cohens_kappa(y_true, y_pred) == pytest.approx(expected_unweighted, abs=1e-9)
    assert weighted_cohens_kappa(y_true, y_pred) == pytest.approx(expected_weighted, abs=1e-9)

    med_ms, p95_ms = latency_stats([10.0, 20.0, 30.0, 40.0, 100.0])
    assert med_ms == pytest.approx(30.0)
    assert p95_ms == pytest.approx(88.0)

    # Exact binomial McNemar on 6 discordant RED cases: p = 2 * (0.5 ** 6) = 0.03125
    mc_true = ["RED"] * 6
    mc_a = ["RED"] * 6
    mc_b = ["AMBER"] * 6
    mc = mcnemar_red_test(mc_true, mc_a, mc_b)
    assert mc.method == "exact_binomial"
    assert mc.n10_a_only == 6
    assert mc.n01_b_only == 0
    assert mc.p_value == pytest.approx(0.03125)


def test_bootstrap_reproducibility_with_fixed_seed() -> None:
    """Verify identical bootstrap CIs across runs when seed is fixed."""
    y_true = ["RED", "RED", "AMBER", "GREEN", "RED", "AMBER", "GREEN", "RED"]
    y_pred = ["RED", "AMBER", "AMBER", "GREEN", "RED", "RED", "GREEN", "RED"]

    ci1 = bootstrap_ci(y_true, y_pred, red_recall, n_resamples=1000, seed=42)
    ci2 = bootstrap_ci(y_true, y_pred, red_recall, n_resamples=1000, seed=42)
    assert ci1 == ci2
    assert 0.0 <= ci1.ci_low <= ci1.estimate <= ci1.ci_high <= 1.0


def test_loaders_accept_project_datasets_and_reject_bad_files(tmp_path: Path) -> None:
    """Confirm bundled synthetic datasets pass and malformed CSVs fail clearly."""
    eval_data = Path(__file__).resolve().parent.parent / "data"
    assert len(load_vignettes(eval_data / "vignettes.csv")) == 300
    assert len(load_vignettes(eval_data / "vignettes.csv", split="dev")) == 150
    assert len(load_vignettes(eval_data / "vignettes.csv", split="test")) == 150
    assert len(load_households(eval_data / "households.csv")) == 150
    assert len(load_scheme_questions(eval_data / "scheme_questions.csv")) == 100
    assert len(load_facility_scenarios(eval_data / "facility_scenarios.csv")) == 50

    # Missing column in vignettes.csv
    bad_cols = tmp_path / "bad_vignettes.csv"
    bad_cols.write_text("id,language,text\nV1,en,chest pain\n", encoding="utf-8")
    with pytest.raises(DatasetValidationError, match="missing required column"):
        load_vignettes(bad_cols)

    # Male + pregnant=true rejected with line number
    bad_row = tmp_path / "bad_preg.csv"
    bad_row.write_text(
        "id,language,text,age_group,sex,pregnant,gold_level,labeller_1,labeller_2,split,category,hard_case_type\n"
        "V1,en,pain,adult,m,true,RED,RED,RED,dev,other,none\n",
        encoding="utf-8",
    )
    with pytest.raises(DatasetValidationError, match="line 2"):
        load_vignettes(bad_row)

    # Bad latitude in facility_scenarios.csv
    bad_fac = tmp_path / "bad_fac.csv"
    bad_fac.write_text(
        "id,level,need,lat,lon,scheme,gold_ok_facility_ids\n"
        "F1,RED,cardiac,95.0,78.0,CMCHIS,fac_1\n",
        encoding="utf-8",
    )
    with pytest.raises(DatasetValidationError, match="line 2"):
        load_facility_scenarios(bad_fac)


def test_test_split_guard_blocks_unconfirmed_and_stale_dev_runs(tmp_path: Path) -> None:
    """Test-split guard must block --split test without --confirm-final or stale dev fingerprint."""
    dev_log = tmp_path / "dev_run_log.json"
    results_dir = tmp_path / "results"
    cache_dir = tmp_path / "cache"

    # Unconfirmed -> blocked
    with pytest.raises(TestSplitGuardError, match="confirm-final"):
        run_triage_evaluation(
            system="S2",
            split="test",
            confirm_final=False,
            results_dir=results_dir,
            cache_dir=cache_dir,
            dev_log_path=dev_log,
            n_resamples=50,
        )

    # Confirmed but no dev run logged -> blocked
    with pytest.raises(TestSplitGuardError, match="no dev run"):
        verify_test_split_allowed(
            dev_log, confirm_final=True, current_artifacts_sha256="abc123"
        )

    # Dev run followed by rule/prompt change -> blocked
    log_dev_run(
        dev_log,
        system="S2",
        ablation="none",
        provider="none",
        data_sha256="d1",
        artifacts_sha256="old_fingerprint_000",
        result_file="dev.json",
    )
    with pytest.raises(TestSplitGuardError, match="changed after the last dev run"):
        verify_test_split_allowed(
            dev_log, confirm_final=True, current_artifacts_sha256="new_fingerprint_999"
        )

    # Log real dev run on a tiny dev subset, then test split succeeds & records SHA-256
    mini_csv = tmp_path / "mini_vignettes.csv"
    lines = DEFAULT_VIGNETTES_PATH.read_text(encoding="utf-8").splitlines()
    # Header + 3 dev + 3 test lines
    dev_lines = [ln for ln in lines[1:] if ",dev," in ln][:3]
    test_lines = [ln for ln in lines[1:] if ",test," in ln][:3]
    mini_csv.write_text("\n".join([lines[0], *dev_lines, *test_lines]) + "\n", encoding="utf-8")

    run_triage_evaluation(
        system="S2",
        split="dev",
        vignettes_path=mini_csv,
        results_dir=results_dir,
        cache_dir=cache_dir,
        dev_log_path=dev_log,
        n_resamples=50,
    )
    test_res = run_triage_evaluation(
        system="S2",
        split="test",
        confirm_final=True,
        vignettes_path=mini_csv,
        results_dir=results_dir,
        cache_dir=cache_dir,
        dev_log_path=dev_log,
        n_resamples=50,
    )
    assert test_res["data_sha256"] == sha256_file(mini_csv)
    assert len(test_res["artifacts_sha256"]) == 64


def test_disk_llm_cache_hits_and_triage_ablations(tmp_path: Path) -> None:
    """CachedLLMProvider reuses raw responses by prompt hash; S0-S3 and A1-A4 run cleanly."""
    from evaluation.run_triage_eval import ZeroShotTriageOutput

    inner = _CountingDummyProvider()
    cached = CachedLLMProvider(
        inner, cache_dir=tmp_path / "llm_cache", model_name="dummy-v1", seed=7
    )
    r1 = cached.generate_json("Test chest pain prompt", ZeroShotTriageOutput)
    r2 = cached.generate_json("Test chest pain prompt", ZeroShotTriageOutput)
    assert r1.level == r2.level
    assert inner.calls == 1
    assert cached.cache_hits == 1
    assert cached.cache_misses == 1

    # Smoke S3 and A4 ablation on 6 dev rows (en + ta + tanglish)
    mini_csv = tmp_path / "mini_dev.csv"
    lines = DEFAULT_VIGNETTES_PATH.read_text(encoding="utf-8").splitlines()
    en_dev = [ln for ln in lines[1:] if ",en," in ln and ",dev," in ln][:2]
    ta_dev = [ln for ln in lines[1:] if ",ta," in ln and ",dev," in ln][:2]
    tg_dev = [ln for ln in lines[1:] if ",tanglish," in ln and ",dev," in ln][:2]
    mini_csv.write_text("\n".join([lines[0], *en_dev, *ta_dev, *tg_dev]) + "\n", encoding="utf-8")

    dev_log = tmp_path / "dev_log.json"
    res_s0 = run_triage_evaluation(
        system="S0",
        ablation="none",
        split="dev",
        vignettes_path=mini_csv,
        results_dir=tmp_path / "res",
        cache_dir=tmp_path / "cache",
        dev_log_path=dev_log,
        offline_sim=True,
        n_resamples=50,
    )
    res_s1 = run_triage_evaluation(
        system="S1",
        ablation="none",
        split="dev",
        vignettes_path=mini_csv,
        results_dir=tmp_path / "res",
        cache_dir=tmp_path / "cache",
        dev_log_path=dev_log,
        offline_sim=True,
        n_resamples=50,
    )
    res_s3 = run_triage_evaluation(
        system="S3",
        ablation="none",
        split="dev",
        vignettes_path=mini_csv,
        results_dir=tmp_path / "res",
        cache_dir=tmp_path / "cache",
        dev_log_path=dev_log,
        offline_sim=True,
        n_resamples=50,
    )
    res_a4 = run_triage_evaluation(
        system="S3",
        ablation="A4",
        split="dev",
        vignettes_path=mini_csv,
        results_dir=tmp_path / "res",
        cache_dir=tmp_path / "cache",
        dev_log_path=dev_log,
        offline_sim=True,
        n_resamples=50,
    )
    assert res_s0["system"] == "S0"
    assert res_s1["system"] == "S1"
    assert res_s3["model"]["temperature"] == 0.0
    assert res_a4["ablation"] == "A4"


def test_scheme_eligibility_and_hallucination_rate_computation(tmp_path: Path) -> None:
    """Eligibility achieves 100% on synthetic households and hallucination parser computes rates."""
    eval_data = Path(__file__).resolve().parent.parent / "data"
    rows = load_households(eval_data / "households.csv")
    summary = evaluate_household_eligibility(rows, rules_dir=eval_data / "eval_scheme_rules")
    assert summary["exact_set_accuracy"] == pytest.approx(1.0)

    ann_csv = tmp_path / "answers_for_annotation.csv"
    with ann_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["id", "refused", "hallucinated_claim"],
        )
        writer.writeheader()
        writer.writerow({"id": "SQ_1", "refused": "false", "hallucinated_claim": "0"})
        writer.writerow({"id": "SQ_2", "refused": "false", "hallucinated_claim": "1"})
        writer.writerow({"id": "SQ_3", "refused": "true", "hallucinated_claim": "0"})
    halluc = compute_hallucination_rate(ann_csv)
    assert halluc["hallucination_rate_answered"] == pytest.approx(0.5)
    assert halluc["hallucination_rate_overall"] == pytest.approx(1.0 / 3.0, abs=1e-4)

    # Blank annotation must fail explicitly
    blank_csv = tmp_path / "blank_ann.csv"
    blank_csv.write_text("id,refused,hallucinated_claim\nSQ_1,false,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid/blank"):
        compute_hallucination_rate(blank_csv)


def test_facility_eval_usability_and_make_tables(tmp_path: Path) -> None:
    """Verify facility eval beats nearest_first, usability rejects PII, and tables/PDF are built."""
    res_dir = tmp_path / "results"
    fac = run_facility_evaluation(results_dir=res_dir)
    assert fac["recommender"]["top1_appropriate_rate"] > fac["nearest_first"]["top1_appropriate_rate"]

    # SUS computation check
    assert compute_sus_score([5, 1, 5, 1, 5, 1, 5, 1, 5, 1]) == pytest.approx(100.0)
    assert compute_sus_score([3] * 10) == pytest.approx(50.0)

    # Reject PII column in usability CSV
    pii_csv = tmp_path / "pii_study.csv"
    pii_csv.write_text(
        "condition,duration_sec,sus_score,phone\nB_arogyapath,18.2,85.0,9999999999\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Disallowed PII"):
        analyze_usability_csv(pii_csv)

    # Valid usability summary + LaTeX tables + 3.5in PDF figure
    eval_data = Path(__file__).resolve().parent.parent / "data"
    usability_summary = analyze_usability_csv(eval_data / "usability_sample.csv")
    (res_dir / "usability_eval.json").write_text(
        json.dumps(usability_summary), encoding="utf-8"
    )
    outputs = generate_all_tables_and_figures(res_dir, split="dev")
    names = {p.name for p in outputs}
    assert {
        "table_triage_main.tex",
        "table_triage_by_language.tex",
        "table_ablation.tex",
        "table_scheme.tex",
        "table_facility.tex",
        "table_usability.tex",
        "fig_script_gap.pdf",
    }.issubset(names)
    pdf_bytes = (res_dir / "fig_script_gap.pdf").read_bytes()
    assert pdf_bytes.startswith(b"%PDF-")
    assert "\\toprule" in (res_dir / "table_facility.tex").read_text(encoding="utf-8")
