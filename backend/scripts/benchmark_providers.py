"""Per-provider benchmark on 60 dev vignettes (20 Tamil, 20 Tanglish, 20 English)."""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path
import sys
import time
from typing import Sequence

import yaml

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.llm.base import LLMError, LLMInvalidJSONError
from app.llm.extraction import extract_symptoms
from app.llm.redaction import scrub_for_external_llm
from app.llm.router import DEFAULT_PROVIDERS_YAML, LLMRouterProvider, load_providers_config
from app.triage.engine import evaluate_rules
from app.triage.keywords import apply_keyword_matches, match_keywords
from app.triage.loader import load_rules
from app.triage.schemas import Features, TriageLevel, max_level


@dataclass
class ProviderBenchmarkRow:
    provider: str
    model: str
    total: int
    json_valid: int
    acc_ta: float
    acc_tg: float
    acc_en: float
    missed_red_flags: int
    avg_latency_ms: float
    failures: int
    keep_enabled: bool = True


def load_60_dev_vignettes(csv_path: Path) -> list[dict[str, str]]:
    """Select up to 20 Tamil, 20 Tanglish, and 20 English dev vignettes."""
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    by_lang: dict[str, list[dict[str, str]]] = {"ta": [], "tg": [], "en": []}
    for row in rows:
        lang = (row.get("language") or "en").strip().lower()
        if lang in by_lang and len(by_lang[lang]) < 20:
            by_lang[lang].append(row)
    return by_lang["ta"] + by_lang["tg"] + by_lang["en"]


def benchmark_providers(
    *,
    vignettes_path: Path,
    providers_yaml: Path = DEFAULT_PROVIDERS_YAML,
    apply_disable: bool = False,
) -> list[ProviderBenchmarkRow]:
    """Run 60 dev vignettes against each enabled provider (pinned, no failover)."""
    settings = get_settings()
    configs = load_providers_config(providers_yaml)
    vignettes = load_60_dev_vignettes(vignettes_path)
    rules = load_rules()

    results: list[ProviderBenchmarkRow] = []
    for cfg in configs:
        if not cfg.enabled:
            continue
        router = LLMRouterProvider(
            configs=configs,
            settings=settings,
            pinned_provider=cfg.name,
            pinned_model=cfg.model,
            max_retries=0,
        )
        json_valid = 0
        failures = 0
        missed_red = 0
        latencies: list[float] = []
        lang_ok: dict[str, list[int]] = {"ta": [], "tg": [], "en": []}

        for row in vignettes:
            lang = (row.get("language") or "en").strip().lower()
            gold = TriageLevel(row["gold_level"].strip().upper())
            raw_text = scrub_for_external_llm(row["text"])
            kw = match_keywords(raw_text)
            base_features = Features(
                symptoms=apply_keyword_matches({}, kw),
                extraction_complete=True,
            )
            t0 = time.perf_counter()
            try:
                ext = extract_symptoms(
                    raw_text,
                    base_features=base_features,
                    llm_provider=router,
                    timeout=cfg.timeout_seconds,
                )
                json_valid += 1
                lvl, _, _ = evaluate_rules(ext.features, rules=rules, allow_drafts=True)
                pred = max_level(lvl, kw.level)
                hit = 1 if pred == gold else 0
                lang_ok.setdefault(lang, []).append(hit)
                if gold == TriageLevel.RED and pred != TriageLevel.RED:
                    missed_red += 1
            except (LLMError, LLMInvalidJSONError):
                failures += 1
                lang_ok.setdefault(lang, []).append(0)
                if gold == TriageLevel.RED:
                    missed_red += 1
            latencies.append((time.perf_counter() - t0) * 1000.0)

        def _avg(vals: list[int]) -> float:
            return round(sum(vals) / len(vals), 3) if vals else 0.0

        results.append(
            ProviderBenchmarkRow(
                provider=cfg.name,
                model=cfg.model,
                total=len(vignettes),
                json_valid=json_valid,
                acc_ta=_avg(lang_ok["ta"]),
                acc_tg=_avg(lang_ok["tg"]),
                acc_en=_avg(lang_ok["en"]),
                missed_red_flags=missed_red,
                avg_latency_ms=round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
                failures=failures,
            )
        )

    if results:
        min_missed = min(r.missed_red_flags for r in results)
        for r in results:
            if r.missed_red_flags > min_missed or r.acc_ta == 0.0 or r.acc_tg == 0.0:
                r.keep_enabled = False

        if apply_disable:
            raw_doc = yaml.safe_load(providers_yaml.read_text(encoding="utf-8")) or {}
            disabled = {r.provider for r in results if not r.keep_enabled}
            for entry in raw_doc.get("providers", []):
                if entry.get("name") in disabled:
                    entry["enabled"] = False
            providers_yaml.write_text(yaml.safe_dump(raw_doc, sort_keys=False), encoding="utf-8")

    return results


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark enabled LLM providers on 60 dev vignettes")
    parser.add_argument(
        "--vignettes",
        type=Path,
        default=REPO_ROOT / "evaluation" / "data" / "vignettes_dev.csv",
    )
    parser.add_argument("--apply", action="store_true", help="Disable underperforming providers in providers.yaml")
    args = parser.parse_args(argv)

    rows = benchmark_providers(vignettes_path=args.vignettes, apply_disable=args.apply)
    print(
        f"{'Provider':<12} {'Model':<32} {'JSON':<7} {'TA':<6} {'TG':<6} {'EN':<6} {'MissRED':<8} {'Lat(ms)':<8} {'Fail':<5} {'Keep'}"
    )
    for r in rows:
        print(
            f"{r.provider:<12} {r.model:<32} {r.json_valid}/{r.total:<4} "
            f"{r.acc_ta:<6.2f} {r.acc_tg:<6.2f} {r.acc_en:<6.2f} "
            f"{r.missed_red_flags:<8} {r.avg_latency_ms:<8.1f} {r.failures:<5} {r.keep_enabled}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
