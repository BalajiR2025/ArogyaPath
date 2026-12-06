"""Deterministic fact-pack extractor for ArogyaPath.

Introspects backend code, YAML rules/ontology/keywords, SQLAlchemy models,
FastAPI routes, frontend lockfiles/i18n, datasets, and evaluation results to emit
`docs/report-pack/facts.json` plus matching CSV and LaTeX (`booktabs`) tables.

Makes zero changes to application code, clinical rules, or datasets.
"""

from __future__ import annotations

from collections import Counter
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from typing import Any

import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
FRONTEND_DIR = REPO_ROOT / "frontend"
EVAL_DIR = REPO_ROOT / "evaluation"
FIGURES_DIR = SCRIPT_DIR / "figures"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.routing import APIRoute  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.core.database import Base  # noqa: E402
from app.facilities.importer import ALLOWED_CAPABILITIES  # noqa: E402
from app.facilities.need_mapper import load_need_mapping  # noqa: E402
from app.main import create_app  # noqa: E402
from app.triage.loader import load_keywords, load_ontology, load_rules  # noqa: E402
from app.triage.normalise import load_tanglish_lexicon  # noqa: E402
from app.triage.questions import QUESTION_BANK  # noqa: E402
import app.models  # noqa: F401, E402


def _tex_escape(value: object) -> str:
    """Escape LaTeX special characters for booktabs tables."""
    text = str(value)
    replacements = (
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
        ("~", r"\textasciitilde{}"),
        ("^", r"\textasciicircum{}"),
    )
    for src, dst in replacements:
        text = text.replace(src, dst)
    return text


def _write_csv_and_tex(
    stem: str,
    headers: list[str],
    rows: list[list[object]],
    caption: str,
    label: str,
    col_spec: str | None = None,
) -> dict[str, str]:
    """Write matching CSV and LaTeX booktabs tables under figures/."""
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = FIGURES_DIR / f"{stem}.csv"
    tex_path = FIGURES_DIR / f"{stem}.tex"

    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        for row in rows:
            writer.writerow(row)

    spec = col_spec or ("l" * len(headers))
    lines = [
        r"\begin{table}[htbp]",
        r"\centering",
        rf"\caption{{{_tex_escape(caption)}}}",
        rf"\label{{{label}}}",
        rf"\begin{{tabular}}{{{spec}}}",
        r"\toprule",
        " & ".join(_tex_escape(h) for h in headers) + r" \\",
        r"\midrule",
    ]
    for row in rows:
        lines.append(" & ".join(_tex_escape(c) for c in row) + r" \\")
    lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}", ""])
    tex_path.write_text("\n".join(lines), encoding="utf-8")

    return {
        "csv": csv_path.relative_to(REPO_ROOT).as_posix(),
        "tex": tex_path.relative_to(REPO_ROOT).as_posix(),
    }


def _extract_stack() -> dict[str, Any]:
    req_path = BACKEND_DIR / "requirements.txt"
    python_deps: dict[str, str] = {}
    for line in req_path.read_text(encoding="utf-8").splitlines():
        cleaned = line.strip()
        if not cleaned or cleaned.startswith("#"):
            continue
        if "==" in cleaned:
            pkg, ver = cleaned.split("==", 1)
            python_deps[pkg.strip()] = ver.strip()
        else:
            python_deps[cleaned] = "unpinned"

    pkg_json = json.loads((FRONTEND_DIR / "package.json").read_text(encoding="utf-8"))
    lock_json = json.loads((FRONTEND_DIR / "package-lock.json").read_text(encoding="utf-8"))
    lock_pkgs = lock_json.get("packages", {})

    def _resolved_node_ver(name: str, declared: str) -> dict[str, str]:
        entry = lock_pkgs.get(f"node_modules/{name}", {})
        return {
            "declared": declared,
            "locked": str(entry.get("version", "unknown")),
        }

    node_deps = {
        k: _resolved_node_ver(k, v) for k, v in pkg_json.get("dependencies", {}).items()
    }
    node_dev_deps = {
        k: _resolved_node_ver(k, v) for k, v in pkg_json.get("devDependencies", {}).items()
    }

    compose_yaml = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    postgres_image = compose_yaml.get("services", {}).get("postgres", {}).get("image", "unknown")

    alembic_dir = BACKEND_DIR / "alembic" / "versions"
    migrations = sorted(p.stem for p in alembic_dir.glob("*.py"))

    return {
        "python_runtime": sys.version.split()[0],
        "python_packages": python_deps,
        "frontend_dependencies": node_deps,
        "frontend_dev_dependencies": node_dev_deps,
        "frontend_lock_total_packages": max(0, len(lock_pkgs) - 1),
        "postgres_image": postgres_image,
        "alembic_migrations": migrations,
    }


def _extract_triage() -> dict[str, Any]:
    ontology = load_ontology()
    body_system_counts = Counter(item.body_system for item in ontology.items)
    ont_ta_review_needed = sum(1 for item in ontology.items if item.label_ta.review == "needed")

    rules = load_rules()
    rules_dir = BACKEND_DIR / "app" / "triage" / "rules"
    rules_by_file: dict[str, int] = {}
    for yfile in sorted(rules_dir.glob("*.yaml")):
        raw = yaml.safe_load(yfile.read_text(encoding="utf-8"))
        rules_by_file[yfile.name] = len(raw.get("rules", [])) if isinstance(raw, dict) else 0

    rules_by_cat = Counter(r.category for r in rules)
    rules_by_level = Counter(r.level.value for r in rules)
    rules_by_status = Counter(r.status for r in rules)
    rules_ta_review_needed = sum(1 for r in rules if r.message_ta.review == "needed")
    rule_appendix = [
        {
            "id": r.id,
            "category": r.category,
            "level": r.level.value,
            "source": r.source,
            "status": r.status,
            "reviewed_by": r.reviewed_by or "None",
            "version": r.version,
        }
        for r in sorted(rules, key=lambda item: (item.category, item.id))
    ]

    keywords = load_keywords()
    kw_by_lang = {"en": 0, "ta": 0, "tanglish": 0}
    kw_by_level: Counter[str] = Counter()
    for grp in keywords.entries:
        kw_by_level[grp.level.value] += 1
        kw_by_lang["en"] += len(grp.phrases_en)
        kw_by_lang["ta"] += len(grp.phrases_ta)
        kw_by_lang["tanglish"] += len(grp.phrases_tanglish)

    lexicon = load_tanglish_lexicon()
    lex_review_needed = sum(1 for m in lexicon.mappings if m.review == "needed")

    need_map = load_need_mapping()

    prompts_dir = BACKEND_DIR / "app" / "llm" / "prompts"
    prompts = [
        {"file": p.name, "lines": len(p.read_text(encoding="utf-8").splitlines())}
        for p in sorted(prompts_dir.glob("*.txt"))
    ]

    return {
        "ontology": {
            "version": ontology.version,
            "total_symptoms": len(ontology.items),
            "by_body_system": dict(sorted(body_system_counts.items())),
            "tamil_review_needed_count": ont_ta_review_needed,
        },
        "rules": {
            "total": len(rules),
            "by_category": dict(sorted(rules_by_cat.items())),
            "by_level": dict(sorted(rules_by_level.items())),
            "by_status": dict(sorted(rules_by_status.items())),
            "by_file": rules_by_file,
            "tamil_review_needed_count": rules_ta_review_needed,
            "appendix": rule_appendix,
        },
        "keywords": {
            "version": keywords.version,
            "entry_count": len(keywords.entries),
            "by_level": dict(sorted(kw_by_level.items())),
            "phrase_counts_by_language": kw_by_lang,
            "total_phrases": sum(kw_by_lang.values()),
            "negation_cues_by_language": {
                "en": len(keywords.negation_cues_en),
                "ta": len(keywords.negation_cues_ta),
                "tanglish": len(keywords.negation_cues_tanglish),
            },
        },
        "tanglish_lexicon": {
            "version": lexicon.version,
            "mapping_count": len(lexicon.mappings),
            "known_connector_count": len(lexicon.known_connectors),
            "review_needed_count": lex_review_needed,
        },
        "clarifying_questions": {
            "total": len(QUESTION_BANK),
            "items": [
                {
                    "id": q.id,
                    "ontology_id": q.ontology_id,
                    "priority": q.priority,
                    "question_en": q.question_en,
                    "question_ta": q.question_ta,
                }
                for q in QUESTION_BANK
            ],
        },
        "need_mapping": {
            "version": need_map.version,
            "allowed_capabilities_count": len(ALLOWED_CAPABILITIES),
            "allowed_capabilities": sorted(ALLOWED_CAPABILITIES),
            "needs_count": len(need_map.need_capabilities),
            "rule_categories_mapped": len(need_map.category_to_need),
            "body_systems_mapped": len(need_map.body_system_to_need),
            "symptoms_mapped": len(need_map.symptom_to_need),
        },
        "llm_prompts": prompts,
    }


def _infer_auth_requirement(route: APIRoute) -> str:
    """Inspect route dependencies to determine auth / RBAC gate."""
    roles_found: list[str] = []
    has_consent = False
    has_principal = False

    def _walk(dependant: Any) -> None:
        nonlocal has_consent, has_principal
        call = getattr(dependant, "call", None)
        if call is not None:
            qual = getattr(call, "__qualname__", "") or ""
            mod = getattr(call, "__module__", "") or ""
            closure_vars = getattr(call, "__closure__", None) or ()
            for cell in closure_vars:
                val = cell.cell_contents
                if isinstance(val, (tuple, set, list, frozenset)):
                    for item in val:
                        if hasattr(item, "value") and item.__class__.__name__ == "Role":
                            if item.value not in roles_found:
                                roles_found.append(item.value)
            if "require_consent" in qual or mod == "app.core.consent":
                has_consent = True
            if "get_current_principal" in qual or "require_roles" in qual:
                has_principal = True
        for sub in getattr(dependant, "dependencies", []) or []:
            _walk(sub)

    _walk(route.dependant)
    if has_consent:
        return "Bearer JWT + recorded triage_navigation consent"
    if roles_found:
        return f"Bearer JWT (roles: {', '.join(sorted(roles_found))})"
    if has_principal:
        return "Bearer JWT (any authenticated principal)"
    if "/hospital-update/" in route.path:
        return "Signed hospital-update token"
    if "/cases/{case_id}/timeline" in route.path or "/cases/{case_id}/slip.pdf" in route.path:
        return "Bearer JWT (owner/ASHA/clinician/admin) or signed share_token"
    return "Public (no auth required)"


def _extract_api_and_schema() -> dict[str, Any]:
    dummy_settings = Settings(
        environment="test",
        database_url="sqlite:///:memory:",
        jwt_secret="introspection-only-not-used-for-tokens",
        retention_purge_enabled=False,
        reminder_scheduler_enabled=False,
    )
    app = create_app(dummy_settings, llm_provider=None)

    api_routes: list[tuple[str, APIRoute]] = []

    def _collect_routes(route_list: list[Any], prefix: str = "") -> None:
        for route in route_list:
            if isinstance(route, APIRoute):
                api_routes.append((prefix, route))
            elif hasattr(route, "original_router"):
                ctx_prefix = getattr(getattr(route, "include_context", None), "prefix", "") or ""
                _collect_routes(list(route.original_router.routes), f"{prefix}{ctx_prefix}")
            elif hasattr(route, "routes"):
                _collect_routes(list(route.routes), prefix)

    _collect_routes(list(app.routes))

    endpoints: list[dict[str, str]] = []
    for ctx_prefix, route in api_routes:
        full_path = route.path if route.path.startswith(ctx_prefix) else f"{ctx_prefix}{route.path}"
        methods = sorted(m for m in (route.methods or set()) if m not in {"HEAD", "OPTIONS"})
        doc = (route.endpoint.__doc__ or "").strip().splitlines()[0] if route.endpoint.__doc__ else ""
        endpoints.append(
            {
                "method": ", ".join(methods),
                "path": full_path,
                "auth": _infer_auth_requirement(route),
                "purpose": doc or route.summary or route.name,
            }
        )
    endpoints.sort(key=lambda e: (e["path"], e["method"]))

    tables: list[dict[str, Any]] = []
    for table in Base.metadata.sorted_tables:
        cols = []
        for col in table.columns:
            fks = [fk.target_fullname for fk in col.foreign_keys]
            cols.append(
                {
                    "name": col.name,
                    "type": str(col.type),
                    "nullable": col.nullable,
                    "primary_key": col.primary_key,
                    "foreign_keys": fks,
                }
            )
        indexes = sorted(idx.name for idx in table.indexes if idx.name)
        tables.append(
            {
                "name": table.name,
                "column_count": len(cols),
                "columns": cols,
                "indexes": indexes,
            }
        )

    return {
        "endpoint_count": len(endpoints),
        "endpoints": endpoints,
        "table_count": len(tables),
        "tables": tables,
    }


def _count_json_leaf_strings(node: Any) -> int:
    if isinstance(node, str):
        return 1
    if isinstance(node, dict):
        if set(node.keys()) == {"value", "review"}:
            return 1
        return sum(_count_json_leaf_strings(v) for v in node.values())
    return 0


def _count_ta_review_needed(node: Any) -> int:
    if isinstance(node, dict):
        if set(node.keys()) == {"value", "review"}:
            return 1 if node.get("review") == "needed" else 0
        return sum(_count_ta_review_needed(v) for v in node.values())
    return 0


def _extract_datasets() -> dict[str, Any]:
    # 1. Real Facilities CSV
    fac_csv = BACKEND_DIR / "app" / "facilities" / "seed" / "facilities_districts.csv"
    with fac_csv.open("r", encoding="utf-8", newline="") as fh:
        fac_rows = list(csv.DictReader(fh))
    fac_by_district = Counter(r["district"] for r in fac_rows)
    fac_by_class = Counter(r["facility_class"] for r in fac_rows)
    fac_by_tier = Counter(r["confidence_tier"] for r in fac_rows)
    fac_24x7 = sum(1 for r in fac_rows if r["open_24x7"].strip().lower() == "true")
    fac_with_phone = sum(1 for r in fac_rows if r["phone"].strip())
    fac_with_caps = sum(1 for r in fac_rows if r["capabilities"].strip())
    fac_dates = sorted({r["last_verified"][:10] for r in fac_rows if r.get("last_verified")})

    # Synthetic test fixture
    synth_fac_csv = BACKEND_DIR / "tests" / "fixtures" / "synthetic_facilities_fixture.csv"
    with synth_fac_csv.open("r", encoding="utf-8", newline="") as fh:
        synth_fac_rows = list(csv.DictReader(fh))

    # Verification queue & uncertain duplicates
    queue_csv = REPO_ROOT / "data" / "reports" / "verification_queue.csv"
    uncertain_csv = REPO_ROOT / "data" / "reports" / "uncertain_duplicates.csv"
    with queue_csv.open("r", encoding="utf-8", newline="") as fh:
        queue_count = sum(1 for _ in csv.DictReader(fh))
    with uncertain_csv.open("r", encoding="utf-8", newline="") as fh:
        uncertain_count = sum(1 for _ in csv.DictReader(fh))

    dq_text = (REPO_ROOT / "data" / "reports" / "data_quality_report.md").read_text(encoding="utf-8")
    merged_match = re.search(r"Merged duplicates \(<= 100 m\):\*\*\s*(\d+)", dq_text)
    merged_dupes = int(merged_match.group(1)) if merged_match else 0

    # 2. Schemes YAML & Corpus
    prod_scheme_rules = []
    for yfile in sorted((BACKEND_DIR / "app" / "schemes" / "rules").glob("*.yaml")):
        raw = yaml.safe_load(yfile.read_text(encoding="utf-8"))
        for sc in raw.get("schemes", []):
            prod_scheme_rules.append(
                {
                    "id": sc.get("id"),
                    "name": sc.get("name"),
                    "level": sc.get("level"),
                    "status": sc.get("status"),
                    "source_url": sc.get("source_url"),
                    "last_verified": sc.get("last_verified"),
                }
            )
    chunks_meta = json.loads(
        (BACKEND_DIR / "app" / "schemes" / "index_data" / "chunks_meta.json").read_text(
            encoding="utf-8"
        )
    )
    eval_manifest = yaml.safe_load(
        (EVAL_DIR / "data" / "eval_scheme_corpus" / "manifest.yaml").read_text(encoding="utf-8")
    )

    # 3. Evaluation CSVs
    with (EVAL_DIR / "data" / "vignettes.csv").open("r", encoding="utf-8", newline="") as fh:
        vig_rows = list(csv.DictReader(fh))
    vig_by_lang = Counter(r["language"] for r in vig_rows)
    vig_by_level = Counter(r["gold_level"] for r in vig_rows)
    vig_by_split = Counter(r["split"] for r in vig_rows)
    vig_l1_eq_gold = sum(1 for r in vig_rows if r["labeller_1"] == r["gold_level"])
    vig_l2_eq_gold = sum(1 for r in vig_rows if r["labeller_2"] == r["gold_level"])
    vig_l1_eq_l2 = sum(1 for r in vig_rows if r["labeller_1"] == r["labeller_2"])

    with (EVAL_DIR / "data" / "vignettes_dev.csv").open("r", encoding="utf-8", newline="") as fh:
        vig_dev_count = sum(1 for _ in csv.DictReader(fh))

    with (EVAL_DIR / "data" / "households.csv").open("r", encoding="utf-8", newline="") as fh:
        hh_rows = list(csv.DictReader(fh))

    with (EVAL_DIR / "data" / "scheme_questions.csv").open("r", encoding="utf-8", newline="") as fh:
        sq_rows = list(csv.DictReader(fh))
    sq_by_lang = Counter(r["language"] for r in sq_rows)
    sq_in_corpus = Counter(r["in_corpus"].strip().lower() for r in sq_rows)

    with (EVAL_DIR / "data" / "facility_scenarios.csv").open("r", encoding="utf-8", newline="") as fh:
        fs_rows = list(csv.DictReader(fh))
    fs_by_level = Counter(r["level"] for r in fs_rows)
    fs_by_need = Counter(r["need"] for r in fs_rows)

    with (EVAL_DIR / "data" / "usability_sample.csv").open("r", encoding="utf-8", newline="") as fh:
        us_rows = list(csv.DictReader(fh))
    us_by_cond = Counter(r["condition"] for r in us_rows)

    # 4. Frontend i18n
    en_i18n = json.loads((FRONTEND_DIR / "src" / "i18n" / "en.json").read_text(encoding="utf-8"))
    ta_i18n = json.loads((FRONTEND_DIR / "src" / "i18n" / "ta.json").read_text(encoding="utf-8"))

    # 5. Docs screens
    screens = sorted(p.name for p in (REPO_ROOT / "docs" / "screens").glob("*.png"))

    return {
        "facilities_real": {
            "csv_path": fac_csv.relative_to(REPO_ROOT).as_posix(),
            "total": len(fac_rows),
            "merged_duplicates_100m": merged_dupes,
            "verification_queue_rows": queue_count,
            "uncertain_duplicate_pairs": uncertain_count,
            "by_district": dict(sorted(fac_by_district.items())),
            "by_class": dict(sorted(fac_by_class.items())),
            "by_tier": dict(sorted(fac_by_tier.items())),
            "open_24x7_count": fac_24x7,
            "with_phone_count": fac_with_phone,
            "with_capabilities_count": fac_with_caps,
            "retrieval_dates": fac_dates,
            "source": "OpenStreetMap via Overpass API (Map data © OpenStreetMap contributors, ODbL)",
        },
        "facilities_synthetic_test_fixture": {
            "csv_path": synth_fac_csv.relative_to(REPO_ROOT).as_posix(),
            "total": len(synth_fac_rows),
        },
        "schemes": {
            "production_rule_templates": prod_scheme_rules,
            "indexed_chunks_count": len(chunks_meta),
            "eval_corpus_documents": eval_manifest.get("documents", []),
        },
        "vignettes": {
            "total": len(vig_rows),
            "dev_subset_file_rows": vig_dev_count,
            "by_language": dict(sorted(vig_by_lang.items())),
            "by_gold_level": dict(sorted(vig_by_level.items())),
            "by_split": dict(sorted(vig_by_split.items())),
            "labeller_1_matches_gold": vig_l1_eq_gold,
            "labeller_2_matches_gold": vig_l2_eq_gold,
            "labeller_1_equals_labeller_2": vig_l1_eq_l2,
        },
        "households": {
            "total": len(hh_rows),
            "by_ration_card": dict(sorted(Counter(r["ration_card_type"] for r in hh_rows).items())),
            "pregnant_true": sum(1 for r in hh_rows if r["pregnant"].strip().lower() == "true"),
        },
        "scheme_questions": {
            "total": len(sq_rows),
            "by_language": dict(sorted(sq_by_lang.items())),
            "by_in_corpus": dict(sorted(sq_in_corpus.items())),
        },
        "facility_scenarios": {
            "total": len(fs_rows),
            "by_level": dict(sorted(fs_by_level.items())),
            "by_need": dict(sorted(fs_by_need.items())),
        },
        "usability_sample": {
            "total": len(us_rows),
            "by_condition": dict(sorted(us_by_cond.items())),
        },
        "i18n": {
            "en_keys_count": _count_json_leaf_strings(en_i18n),
            "ta_keys_count": _count_json_leaf_strings(ta_i18n),
            "ta_review_needed_count": _count_ta_review_needed(ta_i18n),
        },
        "screenshots_in_docs_screens": len(screens),
    }


def _extract_evaluation_results() -> dict[str, Any]:
    res_dir = EVAL_DIR / "results"
    triage_runs: dict[str, Any] = {}
    for jf in sorted(res_dir.glob("triage_*.json")):
        data = json.loads(jf.read_text(encoding="utf-8"))
        key = jf.stem.replace("triage_", "")
        ov = data["metrics"]["overall"]
        by_lang = data["metrics"]["by_language"]
        triage_runs[key] = {
            "file": jf.relative_to(REPO_ROOT).as_posix(),
            "system": data["system"],
            "ablation": data["ablation"],
            "split": data["split"],
            "model_name": data["model"]["model_name"],
            "model_version": data["model"]["model_version"],
            "n": ov["n"],
            "n_red": ov["n_red"],
            "red_recall": ov["red_recall"],
            "under_triage_rate": ov["under_triage_rate"],
            "over_triage_rate": ov["over_triage_rate"],
            "weighted_kappa": ov["weighted_kappa"],
            "macro_f1": ov["macro_f1"],
            "latency_median_ms": ov["latency_median_ms"],
            "latency_p95_ms": ov["latency_p95_ms"],
            "by_language": {
                lang: {
                    "n": metrics["n"],
                    "red_recall": metrics["red_recall"]["estimate"],
                    "under_triage_rate": metrics["under_triage_rate"]["estimate"],
                    "weighted_kappa": metrics["weighted_kappa"]["estimate"],
                    "macro_f1": metrics["macro_f1"]["estimate"],
                }
                for lang, metrics in by_lang.items()
            },
        }

    test_split_runs = [jf.name for jf in sorted(res_dir.glob("triage_*_test.json"))]

    scheme_eval = json.loads((res_dir / "scheme_eval.json").read_text(encoding="utf-8"))
    with (res_dir / "answers_for_annotation.csv").open("r", encoding="utf-8", newline="") as fh:
        ann_rows = list(csv.DictReader(fh))
    ann_filled = sum(1 for r in ann_rows if (r.get("hallucinated_claim") or "").strip())

    facility_eval = json.loads((res_dir / "facility_eval.json").read_text(encoding="utf-8"))
    usability_eval = json.loads((res_dir / "usability_eval.json").read_text(encoding="utf-8"))
    dev_log = json.loads((res_dir / "dev_run_log.json").read_text(encoding="utf-8"))

    return {
        "triage_dev_runs": triage_runs,
        "triage_test_split_runs_present": test_split_runs,
        "dev_run_log_entries": len(dev_log),
        "scheme_eval": scheme_eval,
        "scheme_annotations_total": len(ann_rows),
        "scheme_annotations_completed": ann_filled,
        "facility_eval": facility_eval,
        "usability_eval": usability_eval,
        "generated_latex_tables": sorted(p.name for p in res_dir.glob("*.tex")),
        "generated_figures": sorted(p.name for p in res_dir.glob("*.pdf")),
    }


def _extract_test_inventory() -> dict[str, Any]:
    backend_test_files: dict[str, int] = {}
    for pyf in sorted((BACKEND_DIR / "tests").rglob("test_*.py")):
        count = sum(
            1
            for line in pyf.read_text(encoding="utf-8").splitlines()
            if line.lstrip().startswith("def test_")
        )
        backend_test_files[pyf.relative_to(REPO_ROOT).as_posix()] = count

    eval_test_count = sum(
        1
        for line in (EVAL_DIR / "tests" / "test_evaluation.py").read_text(encoding="utf-8").splitlines()
        if line.lstrip().startswith("def test_")
    )

    frontend_specs: dict[str, int] = {}
    for spec in sorted((FRONTEND_DIR / "tests").glob("*.spec.ts")):
        count = sum(
            1
            for line in spec.read_text(encoding="utf-8").splitlines()
            if re.match(r"^\s*test\(", line)
        )
        frontend_specs[spec.relative_to(REPO_ROOT).as_posix()] = count

    return {
        "backend_test_functions_defined": sum(backend_test_files.values()),
        "backend_test_files": backend_test_files,
        "evaluation_test_functions_defined": eval_test_count,
        "frontend_playwright_tests_defined": sum(frontend_specs.values()),
        "frontend_spec_files": frontend_specs,
    }


def _generate_tables(facts: dict[str, Any]) -> dict[str, dict[str, str]]:
    tables: dict[str, dict[str, str]] = {}

    # 1. Stack versions table
    py_pkgs = facts["stack"]["python_packages"]
    fe_deps = facts["stack"]["frontend_dependencies"]
    stack_rows: list[list[object]] = [
        ["Backend", "Python", facts["stack"]["python_runtime"]],
        ["Backend", "FastAPI", py_pkgs.get("fastapi", "N/A")],
        ["Backend", "Pydantic", py_pkgs.get("pydantic", "N/A")],
        ["Backend", "SQLAlchemy", py_pkgs.get("SQLAlchemy", "N/A")],
        ["Backend", "Alembic", py_pkgs.get("alembic", "N/A")],
        ["Backend", "FAISS (CPU)", py_pkgs.get("faiss-cpu", "N/A")],
        ["Backend", "sentence-transformers", py_pkgs.get("sentence-transformers", "N/A")],
        ["Database", "PostgreSQL (Docker)", facts["stack"]["postgres_image"]],
        ["Frontend", "React", fe_deps.get("react", {}).get("locked", "N/A")],
        ["Frontend", "i18next", fe_deps.get("i18next", {}).get("locked", "N/A")],
        ["Frontend", "Leaflet", fe_deps.get("leaflet", {}).get("locked", "N/A")],
        ["Frontend", "lucide-react", fe_deps.get("lucide-react", {}).get("locked", "N/A")],
    ]
    tables["stack_versions"] = _write_csv_and_tex(
        "table_stack_versions",
        ["Layer", "Component", "Version"],
        stack_rows,
        "Core technology stack versions verified from lockfiles and requirements.",
        "tab:stack_versions",
        "lll",
    )

    # 2. Triage rules summary by category
    cat_counts = facts["triage"]["rules"]["by_category"]
    app_rules = facts["triage"]["rules"]["appendix"]
    summary_rows: list[list[object]] = []
    for cat, total in cat_counts.items():
        red_c = sum(1 for r in app_rules if r["category"] == cat and r["level"] == "RED")
        amb_c = sum(1 for r in app_rules if r["category"] == cat and r["level"] == "AMBER")
        grn_c = sum(1 for r in app_rules if r["category"] == cat and r["level"] == "GREEN")
        dft_c = sum(1 for r in app_rules if r["category"] == cat and r["status"] == "draft")
        summary_rows.append([cat, total, red_c, amb_c, grn_c, dft_c])
    tables["triage_rules_summary"] = _write_csv_and_tex(
        "table_triage_rules_summary",
        ["Category", "Total", "RED", "AMBER", "GREEN", "Draft"],
        summary_rows,
        "Deterministic triage rules by clinical category and severity.",
        "tab:triage_rules_summary",
        "lrrrrr",
    )

    # 3. Complete rules appendix CSV + TeX
    appendix_rows: list[list[object]] = [
        [r["id"], r["category"], r["level"], r["source"], r["status"], r["reviewed_by"]]
        for r in app_rules
    ]
    tables["triage_rules_appendix"] = _write_csv_and_tex(
        "table_triage_rules_appendix",
        ["Rule ID", "Category", "Level", "Source Field", "Status", "Reviewer"],
        appendix_rows,
        "Complete inventory of bundled YAML triage rules.",
        "tab:triage_rules_appendix",
        "llllll",
    )

    # 4. Real Facilities by District
    fac = facts["datasets"]["facilities_real"]
    fac_rows: list[list[object]] = [
        [dist, cnt] for dist, cnt in fac["by_district"].items()
    ]
    fac_rows.append(["Total", fac["total"]])
    tables["facilities_districts"] = _write_csv_and_tex(
        "table_facilities_districts",
        ["District", "Canonical Facilities (OSM Mapped)"],
        fac_rows,
        "Collected health facilities across the five target Tamil Nadu districts.",
        "tab:facilities_districts",
        "lr",
    )

    # 5. Triage dev-split simulated runs
    t_runs = facts["evaluation"]["triage_dev_runs"]
    order = ["S0_none_dev", "S1_none_dev", "S2_none_dev", "S3_none_dev", "S3_A1_dev", "S3_A2_dev", "S3_A3_dev", "S3_A4_dev"]
    eval_rows: list[list[object]] = []
    for key in order:
        if key not in t_runs:
            continue
        r = t_runs[key]
        eval_rows.append(
            [
                f"{r['system']} ({r['ablation']})",
                r["model_version"],
                f"{r['red_recall']['estimate']:.3f}",
                f"{r['under_triage_rate']['estimate']:.3f}",
                f"{r['weighted_kappa']['estimate']:.3f}",
                f"{r['macro_f1']['estimate']:.3f}",
                f"{r['latency_p95_ms']:.2f}",
            ]
        )
    tables["eval_triage_dev"] = _write_csv_and_tex(
        "table_eval_triage_dev",
        ["System (Ablation)", "Model Mode", "RED Recall", "Under-Triage", "Weighted Kappa", "Macro F1", "p95 (ms)"],
        eval_rows,
        "Development-split triage metrics (n=150 synthetic vignettes; LLM arms used offline_simulated mode).",
        "tab:eval_triage_dev",
        "llrrrrr",
    )

    # 6. Subsystems dev benchmarks summary
    se = facts["evaluation"]["scheme_eval"]
    fe = facts["evaluation"]["facility_eval"]
    ue = facts["evaluation"]["usability_eval"]
    sub_rows: list[list[object]] = [
        ["Scheme Eligibility (n=150 synthetic)", "Exact set accuracy", f"{se['eligibility']['exact_set_accuracy']:.3f}", "Synthetic eval YAML"],
        ["Scheme RAG (n=100, in-corpus=80)", "Citation hit / refusal", f"{se['rag']['citation_hit_rate']:.3f} / {se['rag']['correct_refusal_rate']:.3f}", "offline_simulated LLM; hallucination PENDING"],
        ["Facility Recommender (n=50 Trichy)", "Top-1 appropriate (vs nearest)", f"{fe['recommender']['top1_appropriate_rate']:.2f} vs {fe['nearest_first']['top1_appropriate_rate']:.2f}", "Synthetic fixture benchmark"],
        ["Usability Sample (n=12/arm)", "Mean SUS (B vs A)", f"{ue['conditions']['B_arogyapath']['mean_sus_score']:.2f} vs {ue['conditions']['A_baseline']['mean_sus_score']:.2f}", "synthetic_sample=true; human study PENDING"],
    ]
    tables["eval_subsystems"] = _write_csv_and_tex(
        "table_eval_subsystems",
        ["Subsystem Benchmark", "Metric", "Observed Value", "Caveat / Status"],
        sub_rows,
        "Summary of non-triage subsystem evaluation artifacts on synthetic benchmarks.",
        "tab:eval_subsystems",
        "llll",
    )

    return tables


def build_facts() -> dict[str, Any]:
    """Assemble and return the full facts dictionary."""
    facts: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "generator_script": "docs/report-pack/generate_facts.py",
        "stack": _extract_stack(),
        "triage": _extract_triage(),
        "api_and_schema": _extract_api_and_schema(),
        "datasets": _extract_datasets(),
        "evaluation": _extract_evaluation_results(),
        "tests_inventory": _extract_test_inventory(),
    }
    facts["generated_tables"] = _generate_tables(facts)
    return facts


def main() -> int:
    """Write facts.json and generated CSV/TeX tables."""
    facts = build_facts()
    out_json = SCRIPT_DIR / "facts.json"
    out_json.write_text(json.dumps(facts, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {out_json} ({len(facts['api_and_schema']['endpoints'])} endpoints, {len(facts['api_and_schema']['tables'])} tables, {facts['triage']['rules']['total']} rules, {facts['datasets']['facilities_real']['total']} facilities)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
