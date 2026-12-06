"""Evaluation metrics, bootstrap CIs, McNemar test, and inter-annotator agreement."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.stats import binomtest, chi2

LEVEL_ORDER: dict[str, int] = {"GREEN": 0, "AMBER": 1, "RED": 2}
TRIAGE_LABELS: tuple[str, ...] = ("RED", "AMBER", "GREEN")
KAPPA_LABELS: tuple[str, ...] = ("GREEN", "AMBER", "RED")


@dataclass(frozen=True, slots=True)
class BootstrapCI:
    """Point estimate and 95% bootstrap confidence interval."""

    estimate: float
    ci_low: float
    ci_high: float
    n_resamples: int
    seed: int


@dataclass(frozen=True, slots=True)
class McNemarResult:
    """Two-sided McNemar test result for paired RED detection."""

    n_red: int
    n10_a_only: int
    n01_b_only: int
    statistic: float | None
    p_value: float
    method: str


def _validate_lengths(a: Sequence[str], b: Sequence[str]) -> None:
    if len(a) != len(b):
        raise ValueError(f"Sequence lengths must match ({len(a)} != {len(b)})")
    if len(a) == 0:
        raise ValueError("Cannot compute metric on empty sequences")


def red_recall(y_true: Sequence[str], y_pred: Sequence[str]) -> float:
    """Compute recall on the RED class: TP_RED / (TP_RED + FN_RED)."""
    _validate_lengths(y_true, y_pred)
    gold_red = [i for i, y in enumerate(y_true) if y == "RED"]
    if not gold_red:
        return 0.0
    tp = sum(1 for i in gold_red if y_pred[i] == "RED")
    return tp / len(gold_red)


def under_triage_rate(y_true: Sequence[str], y_pred: Sequence[str]) -> float:
    """Fraction of predictions strictly lower in severity than gold_level."""
    _validate_lengths(y_true, y_pred)
    under = sum(
        1 for yt, yp in zip(y_true, y_pred, strict=True) if LEVEL_ORDER[yp] < LEVEL_ORDER[yt]
    )
    return under / len(y_true)


def over_triage_rate(y_true: Sequence[str], y_pred: Sequence[str]) -> float:
    """Fraction of predictions strictly higher in severity than gold_level."""
    _validate_lengths(y_true, y_pred)
    over = sum(
        1 for yt, yp in zip(y_true, y_pred, strict=True) if LEVEL_ORDER[yp] > LEVEL_ORDER[yt]
    )
    return over / len(y_true)


def macro_f1(
    y_true: Sequence[str],
    y_pred: Sequence[str],
    *,
    labels: Sequence[str] = TRIAGE_LABELS,
) -> float:
    """Compute unweighted macro-F1 across the specified triage classes."""
    _validate_lengths(y_true, y_pred)
    f1s: list[float] = []
    for lbl in labels:
        tp = sum(1 for yt, yp in zip(y_true, y_pred, strict=True) if yt == lbl and yp == lbl)
        fp = sum(1 for yt, yp in zip(y_true, y_pred, strict=True) if yt != lbl and yp == lbl)
        fn = sum(1 for yt, yp in zip(y_true, y_pred, strict=True) if yt == lbl and yp != lbl)
        denom = (2 * tp) + fp + fn
        f1s.append((2 * tp) / denom if denom > 0 else 0.0)
    return sum(f1s) / len(labels)


def cohens_kappa(
    y1: Sequence[str],
    y2: Sequence[str],
    *,
    labels: Sequence[str] = KAPPA_LABELS,
) -> float:
    """Compute unweighted Cohen's kappa between two label sequences."""
    _validate_lengths(y1, y2)
    n = len(y1)
    idx_map = {lbl: i for i, lbl in enumerate(labels)}
    k = len(labels)
    conf = np.zeros((k, k), dtype=np.float64)
    for a, b in zip(y1, y2, strict=True):
        conf[idx_map[a], idx_map[b]] += 1.0

    p_o = float(np.trace(conf) / n)
    row_marginals = conf.sum(axis=1) / n
    col_marginals = conf.sum(axis=0) / n
    p_e = float(np.sum(row_marginals * col_marginals))
    if np.isclose(1.0 - p_e, 0.0):
        return 1.0 if np.isclose(p_o, 1.0) else 0.0
    return (p_o - p_e) / (1.0 - p_e)


def weighted_cohens_kappa(
    y_true: Sequence[str],
    y_pred: Sequence[str],
    *,
    labels: Sequence[str] = KAPPA_LABELS,
) -> float:
    """Compute quadratic-weighted Cohen's kappa over ordered triage classes."""
    _validate_lengths(y_true, y_pred)
    n = len(y_true)
    k = len(labels)
    idx_map = {lbl: i for i, lbl in enumerate(labels)}
    conf = np.zeros((k, k), dtype=np.float64)
    for yt, yp in zip(y_true, y_pred, strict=True):
        conf[idx_map[yt], idx_map[yp]] += 1.0

    row_sum = conf.sum(axis=1)
    col_sum = conf.sum(axis=0)
    expected = np.outer(row_sum, col_sum) / n

    weights = np.zeros((k, k), dtype=np.float64)
    denom = float((k - 1) ** 2)
    for i in range(k):
        for j in range(k):
            weights[i, j] = ((i - j) ** 2) / denom

    obs_disagree = float(np.sum(weights * conf) / n)
    exp_disagree = float(np.sum(weights * expected) / n)
    if np.isclose(exp_disagree, 0.0):
        return 1.0 if np.isclose(obs_disagree, 0.0) else 0.0
    return 1.0 - (obs_disagree / exp_disagree)


def latency_stats(latencies_ms: Sequence[float]) -> tuple[float, float]:
    """Return (median_ms, p95_ms) from latency observations in milliseconds."""
    if not latencies_ms:
        return (0.0, 0.0)
    arr = np.asarray(latencies_ms, dtype=np.float64)
    return (float(np.median(arr)), float(np.percentile(arr, 95)))


def bootstrap_ci(
    y_true: Sequence[str],
    y_pred: Sequence[str],
    metric_fn: Callable[[Sequence[str], Sequence[str]], float],
    *,
    n_resamples: int = 1000,
    seed: int = 42,
    alpha: float = 0.05,
) -> BootstrapCI:
    """Compute a reproducible percentile bootstrap CI over paired labels."""
    _validate_lengths(y_true, y_pred)
    estimate = float(metric_fn(y_true, y_pred))
    n = len(y_true)
    rng = np.random.Generator(np.random.PCG64(seed))
    yt_arr = list(y_true)
    yp_arr = list(y_pred)

    samples: list[float] = []
    for _ in range(n_resamples):
        idxs = rng.integers(0, n, size=n)
        yt_s = [yt_arr[int(i)] for i in idxs]
        yp_s = [yp_arr[int(i)] for i in idxs]
        samples.append(float(metric_fn(yt_s, yp_s)))

    low_q = 100.0 * (alpha / 2.0)
    high_q = 100.0 * (1.0 - alpha / 2.0)
    ci_low, ci_high = np.percentile(np.asarray(samples, dtype=np.float64), [low_q, high_q])
    return BootstrapCI(
        estimate=estimate,
        ci_low=float(ci_low),
        ci_high=float(ci_high),
        n_resamples=n_resamples,
        seed=seed,
    )


def mcnemar_red_test(
    y_true: Sequence[str],
    pred_a: Sequence[str],
    pred_b: Sequence[str],
) -> McNemarResult:
    """Run paired McNemar test comparing system A vs system B on gold RED detection."""
    _validate_lengths(y_true, pred_a)
    _validate_lengths(y_true, pred_b)

    gold_red_indices = [i for i, yt in enumerate(y_true) if yt == "RED"]
    n10 = 0  # A detected RED, B missed RED
    n01 = 0  # A missed RED, B detected RED
    for i in gold_red_indices:
        a_ok = pred_a[i] == "RED"
        b_ok = pred_b[i] == "RED"
        if a_ok and not b_ok:
            n10 += 1
        elif b_ok and not a_ok:
            n01 += 1

    total_discordant = n10 + n01
    if total_discordant == 0:
        return McNemarResult(
            n_red=len(gold_red_indices),
            n10_a_only=n10,
            n01_b_only=n01,
            statistic=0.0,
            p_value=1.0,
            method="exact_binomial",
        )

    if total_discordant < 25:
        pval = float(binomtest(min(n10, n01), total_discordant, 0.5, alternative="two-sided").pvalue)
        return McNemarResult(
            n_red=len(gold_red_indices),
            n10_a_only=n10,
            n01_b_only=n01,
            statistic=None,
            p_value=pval,
            method="exact_binomial",
        )

    stat = float(((abs(n10 - n01) - 1.0) ** 2) / total_discordant)
    pval = float(chi2.sf(stat, df=1))
    return McNemarResult(
        n_red=len(gold_red_indices),
        n10_a_only=n10,
        n01_b_only=n01,
        statistic=stat,
        p_value=pval,
        method="chi2_cc",
    )


def _metric_block(
    y_true: Sequence[str],
    y_pred: Sequence[str],
    latencies_ms: Sequence[float],
    *,
    n_resamples: int,
    seed: int,
) -> dict[str, Any]:
    med_ms, p95_ms = latency_stats(latencies_ms)
    red_ci = bootstrap_ci(y_true, y_pred, red_recall, n_resamples=n_resamples, seed=seed)
    under_ci = bootstrap_ci(y_true, y_pred, under_triage_rate, n_resamples=n_resamples, seed=seed)
    over_ci = bootstrap_ci(y_true, y_pred, over_triage_rate, n_resamples=n_resamples, seed=seed)
    kappa_ci = bootstrap_ci(
        y_true, y_pred, weighted_cohens_kappa, n_resamples=n_resamples, seed=seed
    )
    f1_ci = bootstrap_ci(y_true, y_pred, macro_f1, n_resamples=n_resamples, seed=seed)
    return {
        "n": len(y_true),
        "n_red": sum(1 for y in y_true if y == "RED"),
        "red_recall": _ci_dict(red_ci),
        "under_triage_rate": _ci_dict(under_ci),
        "over_triage_rate": _ci_dict(over_ci),
        "weighted_kappa": _ci_dict(kappa_ci),
        "macro_f1": _ci_dict(f1_ci),
        "latency_median_ms": round(med_ms, 2),
        "latency_p95_ms": round(p95_ms, 2),
    }


def _ci_dict(ci: BootstrapCI) -> dict[str, float]:
    return {
        "estimate": round(ci.estimate, 4),
        "ci_low": round(ci.ci_low, 4),
        "ci_high": round(ci.ci_high, 4),
    }


def compute_triage_report(
    predictions: Sequence[dict[str, Any]],
    *,
    n_resamples: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Compute full triage metrics overall, per language, and inter-annotator kappa."""
    y_true = [str(p["gold_level"]) for p in predictions]
    y_pred = [str(p["pred_level"]) for p in predictions]
    lats = [float(p["latency_ms"]) for p in predictions]
    l1 = [str(p["labeller_1"]) for p in predictions if p.get("labeller_1")]
    l2 = [str(p["labeller_2"]) for p in predictions if p.get("labeller_2")]

    overall = _metric_block(y_true, y_pred, lats, n_resamples=n_resamples, seed=seed)
    by_language: dict[str, Any] = {}
    for lang in ("ta", "en", "tanglish"):
        subset = [p for p in predictions if p.get("language") == lang]
        if subset:
            by_language[lang] = _metric_block(
                [str(p["gold_level"]) for p in subset],
                [str(p["pred_level"]) for p in subset],
                [float(p["latency_ms"]) for p in subset],
                n_resamples=n_resamples,
                seed=seed,
            )

    inter_annotator: dict[str, float] = {}
    if l1 and len(l1) == len(l2):
        inter_annotator = {
            "unweighted_kappa": round(cohens_kappa(l1, l2), 4),
            "weighted_kappa": round(weighted_cohens_kappa(l1, l2), 4),
            "agreement_rate": round(
                sum(1 for a, b in zip(l1, l2, strict=True) if a == b) / len(l1), 4
            ),
        }

    return {
        "overall": overall,
        "by_language": by_language,
        "inter_annotator": inter_annotator,
    }
