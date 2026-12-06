"""Generate booktabs LaTeX tables and color-blind-safe 3.5-inch PDF figures in evaluation/results/."""

import argparse
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from evaluation.metrics import mcnemar_red_test

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_RESULTS_DIR = EVAL_DIR / "results"

# Okabe-Ito color-blind-safe palette
OKABE_BLUE = "#0072B2"
OKABE_VERMILION = "#D55E00"
OKABE_TEAL = "#009E73"


def _latex_escape(text: str) -> str:
    return (
        text.replace("\\", "\\textbackslash{}")
        .replace("_", "\\_")
        .replace("%", "\\%")
        .replace("&", "\\&")
    )


def _fmt_ci(block: dict[str, Any], *, scale: float = 100.0, decimals: int = 1) -> str:
    est = float(block["estimate"]) * scale
    lo = float(block["ci_low"]) * scale
    hi = float(block["ci_high"]) * scale
    return f"{est:.{decimals}f} [{lo:.{decimals}f}, {hi:.{decimals}f}]"


def _load_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _find_triage_result(results_dir: Path, system: str, ablation: str, split: str) -> dict[str, Any] | None:
    return _load_json_if_exists(results_dir / f"triage_{system}_{ablation}_{split}.json")


def build_triage_main_table(results_dir: Path, *, split: str = "dev") -> str:
    """Render booktabs LaTeX table comparing S0, S1, S2, and S3."""
    systems = ["S0", "S1", "S2", "S3"]
    labels = {
        "S0": "S0: Zero-shot LLM",
        "S1": "S1: Guideline LLM",
        "S2": "S2: Rules + Keywords",
        "S3": "S3: ArogyaPath (Full)",
    }
    loaded = {sys_id: _find_triage_result(results_dir, sys_id, "none", split) for sys_id in systems}

    lines = [
        "\\begin{table}[t]",
        "\\centering",
        f"\\caption{{Triage performance on the {split} split (95\\% bootstrap CIs, $B=1000$).}}",
        "\\label{tab:triage_main}",
        "\\small",
        "\\begin{tabular}{lcccccr}",
        "\\toprule",
        "System & RED Recall (\\%) & Under (\\%) & Over (\\%) & Weighted $\\kappa$ & Macro-F1 & p50 / p95 (ms) \\\\",
        "\\midrule",
    ]
    for sys_id in systems:
        res = loaded[sys_id]
        if res is None:
            lines.append(f"{labels[sys_id]} & -- & -- & -- & -- & -- & -- \\\\")
            continue
        ov = res["metrics"]["overall"]
        lines.append(
            f"{labels[sys_id]} & "
            f"{_fmt_ci(ov['red_recall'], scale=100.0, decimals=1)} & "
            f"{float(ov['under_triage_rate']['estimate']) * 100.0:.1f} & "
            f"{float(ov['over_triage_rate']['estimate']) * 100.0:.1f} & "
            f"{float(ov['weighted_kappa']['estimate']):.3f} & "
            f"{float(ov['macro_f1']['estimate']):.3f} & "
            f"{float(ov['latency_median_ms']):.1f} / {float(ov['latency_p95_ms']):.1f} \\\\"
        )

    mcnemar_notes: list[str] = []
    if loaded["S3"] is not None:
        s3_preds = loaded["S3"]["predictions"]
        y_true = [p["gold_level"] for p in s3_preds]
        p_s3 = [p["pred_level"] for p in s3_preds]
        for base_id in ("S0", "S1"):
            if loaded[base_id] is not None:
                p_base = [p["pred_level"] for p in loaded[base_id]["predictions"]]
                mc = mcnemar_red_test(y_true, p_s3, p_base)
                mcnemar_notes.append(f"S3 vs {base_id}: $p={mc.p_value:.4g}$")

    lines.extend(["\\bottomrule", "\\end{tabular}"])
    if mcnemar_notes:
        lines.append(
            f"\\\\[2pt]\\footnotesize{{Paired McNemar RED detection: {'; '.join(mcnemar_notes)}.}}"
        )
    lines.append("\\end{table}")
    return "\n".join(lines) + "\n"


def build_triage_by_language_table(results_dir: Path, *, split: str = "dev") -> str:
    """Render per-language breakdown (ta, en, tanglish) plus inter-annotator kappa."""
    systems = ["S0", "S1", "S2", "S3"]
    lang_names = {"ta": "Tamil", "en": "English", "tanglish": "Tanglish"}
    loaded = {sys_id: _find_triage_result(results_dir, sys_id, "none", split) for sys_id in systems}

    lines = [
        "\\begin{table}[t]",
        "\\centering",
        f"\\caption{{Per-language triage RED recall (\\%) and weighted $\\kappa$ ({split} split).}}",
        "\\label{tab:triage_lang}",
        "\\small",
        "\\begin{tabular}{llcccc}",
        "\\toprule",
        "Language & System & RED Recall (\\%) & Under (\\%) & Over (\\%) & Weighted $\\kappa$ \\\\",
        "\\midrule",
    ]
    kappa_note = ""
    for lang_key in ("ta", "en", "tanglish"):
        for idx, sys_id in enumerate(systems):
            res = loaded[sys_id]
            lang_col = lang_names[lang_key] if idx == 0 else ""
            if res is None or lang_key not in res["metrics"].get("by_language", {}):
                lines.append(f"{lang_col} & {sys_id} & -- & -- & -- & -- \\\\")
                continue
            if not kappa_note and res["metrics"].get("inter_annotator"):
                ia = res["metrics"]["inter_annotator"]
                kappa_note = (
                    f"Inter-annotator agreement (labeller\\_1 vs labeller\\_2): "
                    f"$\\kappa={ia['unweighted_kappa']:.3f}$ (weighted $\\kappa={ia['weighted_kappa']:.3f}$)."
                )
            blk = res["metrics"]["by_language"][lang_key]
            lines.append(
                f"{lang_col} & {sys_id} & "
                f"{float(blk['red_recall']['estimate']) * 100.0:.1f} & "
                f"{float(blk['under_triage_rate']['estimate']) * 100.0:.1f} & "
                f"{float(blk['over_triage_rate']['estimate']) * 100.0:.1f} & "
                f"{float(blk['weighted_kappa']['estimate']):.3f} \\\\"
            )
        if lang_key != "tanglish":
            lines.append("\\midrule")
    lines.extend(["\\bottomrule", "\\end{tabular}"])
    if kappa_note:
        lines.append(f"\\\\[2pt]\\footnotesize{{{kappa_note}}}")
    lines.append("\\end{table}")
    return "\n".join(lines) + "\n"


def build_ablation_table(results_dir: Path, *, split: str = "dev") -> str:
    """Render ablation booktabs table comparing S3 against A1, A2, A3, and A4."""
    variants = [
        ("none", "S3: Full System"),
        ("A1", "A1: w/o Keyword Short-Circuit"),
        ("A2", "A2: w/o Escalate-Only Check"),
        ("A3", "A3: w/o Clarifying Questions"),
        ("A4", "A4: w/o Tanglish Normalisation"),
    ]
    full_res = _find_triage_result(results_dir, "S3", "none", split)
    full_red = (
        float(full_res["metrics"]["overall"]["red_recall"]["estimate"]) * 100.0
        if full_res is not None
        else None
    )

    lines = [
        "\\begin{table}[t]",
        "\\centering",
        f"\\caption{{S3 ablation study on the {split} split.}}",
        "\\label{tab:ablation}",
        "\\small",
        "\\begin{tabular}{lccccc}",
        "\\toprule",
        "Variant & RED Recall (\\%) & $\\Delta$ RED (pp) & Under (\\%) & Over (\\%) & Weighted $\\kappa$ \\\\",
        "\\midrule",
    ]
    for ab_id, label in variants:
        res = _find_triage_result(results_dir, "S3", ab_id, split)
        if res is None:
            lines.append(f"{label} & -- & -- & -- & -- & -- \\\\")
            continue
        ov = res["metrics"]["overall"]
        red_pct = float(ov["red_recall"]["estimate"]) * 100.0
        delta = (red_pct - full_red) if (full_red is not None and ab_id != "none") else 0.0
        delta_str = "--" if ab_id == "none" else f"{delta:+.1f}"
        lines.append(
            f"{label} & "
            f"{red_pct:.1f} & "
            f"{delta_str} & "
            f"{float(ov['under_triage_rate']['estimate']) * 100.0:.1f} & "
            f"{float(ov['over_triage_rate']['estimate']) * 100.0:.1f} & "
            f"{float(ov['weighted_kappa']['estimate']):.3f} \\\\"
        )
    lines.extend(["\\bottomrule", "\\end{tabular}", "\\end{table}"])
    return "\n".join(lines) + "\n"


def build_script_gap_figure(results_dir: Path, *, split: str = "dev") -> Path:
    """Create 3.5-inch single-column color-blind-safe PDF showing Tanglish normalisation script gap."""
    s3 = _find_triage_result(results_dir, "S3", "none", split)
    a4 = _find_triage_result(results_dir, "S3", "A4", split)

    def _get_vals(res: dict[str, Any] | None, lang: str) -> tuple[float, float]:
        if res is None or lang not in res["metrics"].get("by_language", {}):
            return (0.0, 0.0)
        blk = res["metrics"]["by_language"][lang]
        return (
            float(blk["red_recall"]["estimate"]) * 100.0,
            float(blk["weighted_kappa"]["estimate"]) * 100.0,
        )

    tg_norm_red, tg_norm_kap = _get_vals(s3, "tanglish")
    tg_raw_red, tg_raw_kap = _get_vals(a4, "tanglish")
    en_red, en_kap = _get_vals(s3, "en")
    ta_red, ta_kap = _get_vals(s3, "ta")

    plt.rcParams.update(
        {
            "font.size": 8,
            "axes.titlesize": 9,
            "axes.labelsize": 8,
            "xtick.labelsize": 7.5,
            "ytick.labelsize": 8,
            "legend.fontsize": 7.5,
            "pdf.fonttype": 42,
        }
    )
    fig, ax = plt.subplots(figsize=(3.5, 2.35), dpi=300)

    categories = ["English\n(S3)", "Tamil\n(S3)", "Tanglish\n+ Norm (S3)", "Tanglish\nw/o Norm (A4)"]
    red_vals = [en_red, ta_red, tg_norm_red, tg_raw_red]
    kappa_vals = [en_kap, ta_kap, tg_norm_kap, tg_raw_kap]

    x = np.arange(len(categories))
    width = 0.36
    bars1 = ax.bar(
        x - width / 2,
        red_vals,
        width,
        label="RED Recall (%)",
        color=OKABE_BLUE,
        edgecolor="#111827",
        linewidth=0.6,
        hatch="//",
    )
    bars2 = ax.bar(
        x + width / 2,
        kappa_vals,
        width,
        label="Weighted Kappa x100",
        color=OKABE_VERMILION,
        edgecolor="#111827",
        linewidth=0.6,
        hatch="..",
    )

    ax.set_ylabel("Score (%)")
    ax.set_title("Script-Gap Impact of Tanglish Normalisation")
    ax.set_xticks(x)
    ax.set_xticklabels(categories)
    ax.set_ylim(0, 115)
    ax.grid(axis="y", linestyle="--", alpha=0.35, linewidth=0.5)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=False, loc="lower right", ncol=1)

    for bar in (*bars1, *bars2):
        h = bar.get_height()
        ax.annotate(
            f"{h:.0f}",
            xy=(bar.get_x() + bar.get_width() / 2, h),
            xytext=(0, 2),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=6.5,
        )

    out_pdf = results_dir / "fig_script_gap.pdf"
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout(pad=0.6)
    fig.savefig(out_pdf, format="pdf")
    plt.close(fig)
    return out_pdf


def build_scheme_table(results_dir: Path) -> str:
    """Render booktabs LaTeX table for scheme eligibility and RAG evaluation."""
    res = _load_json_if_exists(results_dir / "scheme_eval.json")
    lines = [
        "\\begin{table}[t]",
        "\\centering",
        "\\caption{Scheme eligibility and grounded RAG evaluation.}",
        "\\label{tab:scheme}",
        "\\small",
        "\\begin{tabular}{lc}",
        "\\toprule",
        "Metric & Value \\\\",
        "\\midrule",
    ]
    if res is None:
        lines.append("Scheme evaluation pending & -- \\\\")
    else:
        elig = res["eligibility"]
        rag = res["rag"]
        lines.extend(
            [
                f"Eligibility Exact-Set Accuracy ($n={elig['n_households']}$) & {float(elig['exact_set_accuracy']) * 100.0:.1f}\\% \\\\",
                f"RAG Citation Precision & {float(rag['citation_precision']) * 100.0:.1f}\\% \\\\",
                f"RAG Citation Hit Rate ($n={rag['in_corpus_count']}$) & {float(rag['citation_hit_rate']) * 100.0:.1f}\\% \\\\",
                f"Out-of-Corpus Refusal Rate ($n={rag['out_of_corpus_count']}$) & {float(rag['correct_refusal_rate']) * 100.0:.1f}\\% \\\\",
            ]
        )
        halluc = _load_json_if_exists(results_dir / "hallucination_eval.json")
        if halluc is not None:
            lines.append(
                f"Human-Annotated Hallucination Rate & {float(halluc['hallucination_rate_answered']) * 100.0:.1f}\\% \\\\"
            )
        else:
            lines.append("Human-Annotated Hallucination Rate & Pending annotation \\\\")
    lines.extend(["\\bottomrule", "\\end{tabular}", "\\end{table}"])
    return "\n".join(lines) + "\n"


def build_facility_table(results_dir: Path) -> str:
    """Render booktabs LaTeX table comparing facility recommender vs nearest_first."""
    res = _load_json_if_exists(results_dir / "facility_eval.json")
    lines = [
        "\\begin{table}[t]",
        "\\centering",
        "\\caption{Facility routing accuracy and travel-distance tradeoff ($n=50$ scenarios).}",
        "\\label{tab:facility}",
        "\\small",
        "\\begin{tabular}{lccc}",
        "\\toprule",
        "Method & Top-1 Appropriate (\\%) & Top-3 Appropriate (\\%) & Extra Distance Mean / Med (km) \\\\",
        "\\midrule",
    ]
    if res is None:
        lines.append("Pending & -- & -- & -- \\\\")
    else:
        rec = res["recommender"]
        nf = res["nearest_first"]
        ed = res["extra_distance_km"]
        lines.append(
            f"Baseline nearest\\_first & "
            f"{float(nf['top1_appropriate_rate']) * 100.0:.1f} & "
            f"{float(nf['top3_appropriate_rate']) * 100.0:.1f} & 0.0 / 0.0 \\\\"
        )
        lines.append(
            f"ArogyaPath Recommender & "
            f"{float(rec['top1_appropriate_rate']) * 100.0:.1f} & "
            f"{float(rec['top3_appropriate_rate']) * 100.0:.1f} & "
            f"{float(ed['mean']):.2f} / {float(ed['median']):.2f} \\\\"
        )
    lines.extend(["\\bottomrule", "\\end{tabular}", "\\end{table}"])
    return "\n".join(lines) + "\n"


def build_usability_table(results_dir: Path) -> str:
    """Render booktabs LaTeX table for usability task completion time and SUS score."""
    res = _load_json_if_exists(results_dir / "usability_eval.json")
    is_synth = bool(res and res.get("synthetic_sample"))
    caption_suffix = " (synthetic sample)" if is_synth else ""
    lines = [
        "\\begin{table}[t]",
        "\\centering",
        f"\\caption{{Usability task completion time and SUS score per condition{caption_suffix}.}}",
        "\\label{tab:usability}",
        "\\small",
        "\\begin{tabular}{lccc}",
        "\\toprule",
        "Condition & $n$ & Mean Time $\\pm$ SD (s) & Mean SUS $\\pm$ SD \\\\",
        "\\midrule",
    ]
    if res is None:
        lines.append("Pending & -- & -- & -- \\\\")
    else:
        for cond, stats in res["conditions"].items():
            lines.append(
                f"{_latex_escape(cond)} & "
                f"{stats['n']} & "
                f"{float(stats['mean_duration_sec']):.1f} $\\pm$ {float(stats['sd_duration_sec']):.1f} & "
                f"{float(stats['mean_sus_score']):.1f} $\\pm$ {float(stats['sd_sus_score']):.1f} \\\\"
            )
    lines.extend(["\\bottomrule", "\\end{tabular}", "\\end{table}"])
    return "\n".join(lines) + "\n"


def generate_all_tables_and_figures(
    results_dir: Path = DEFAULT_RESULTS_DIR,
    *,
    split: str = "dev",
) -> list[Path]:
    """Write all 6 LaTeX tables and the 3.5-inch script-gap PDF into evaluation/results/."""
    results_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []

    table_specs = [
        ("table_triage_main.tex", build_triage_main_table(results_dir, split=split)),
        ("table_triage_by_language.tex", build_triage_by_language_table(results_dir, split=split)),
        ("table_ablation.tex", build_ablation_table(results_dir, split=split)),
        ("table_scheme.tex", build_scheme_table(results_dir)),
        ("table_facility.tex", build_facility_table(results_dir)),
        ("table_usability.tex", build_usability_table(results_dir)),
    ]
    for filename, tex_body in table_specs:
        path = results_dir / filename
        path.write_text(tex_body, encoding="utf-8")
        outputs.append(path)

    outputs.append(build_script_gap_figure(results_dir, split=split))
    return outputs


def main() -> None:
    """CLI entrypoint for python -m evaluation.make_tables."""
    parser = argparse.ArgumentParser(description="Build LaTeX tables and PDF figures from evaluation results.")
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    args = parser.parse_args()

    created = generate_all_tables_and_figures(args.results_dir, split=args.split)
    for path in created:
        print(f"Wrote {path}")


if __name__ == "__main__":
    main()
