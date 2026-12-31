"""Repeatable converter for data/imports/healthcare_schemes.json -> corpus docs, YAML rules, and scheme_gaps.md."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from typing import Any, Sequence

import yaml

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.facilities.manifest_guard import UNKNOWN_SOURCE_LABEL, check_import_manifest

DEFAULT_SCHEMES_JSON = REPO_ROOT / "data" / "imports" / "healthcare_schemes.json"
DEFAULT_RULES_DIR = BACKEND_DIR / "app" / "schemes" / "rules"
DEFAULT_CORPUS_DIR = BACKEND_DIR / "app" / "schemes" / "corpus"
DEFAULT_GAPS_PATH = REPO_ROOT / "data" / "reports" / "scheme_gaps.md"

_HOSPITAL_SCHEME_TAGS: dict[str, str] = {
    "scheme_c01": "PM-JAY",
    "scheme_c02": "PM-JAY",
    "scheme_c04": "ESIC",
    "scheme_tn01": "CMCHIS",
    "scheme_tn02": "MRMBS",
    "scheme_tn05": "Nammai Kaakkum",
}


def _infer_audiences(item: dict[str, Any]) -> list[str]:
    text = json.dumps(item, ensure_ascii=False).lower()
    audiences: list[str] = []
    if any(k in text for k in ("maternity", "pregnant", "pregnancy", "mother", "delivery", "baby")):
        audiences.append("maternity")
    if any(k in text for k in ("elderly", "senior", "70+", "pensioner")):
        audiences.append("senior")
    if any(k in text for k in ("child", "newborn", "infant", "baby")):
        audiences.append("children")
    if any(k in text for k in ("employee", "worker", "esic", "cghs")):
        audiences.append("employees")
    if any(k in text for k in ("bpl", "secc", "ration", "poor", "vulnerable", "low income", "below poverty")):
        audiences.append("low_income")
    if "for all" in text or not audiences:
        audiences.append("anyone")
    return audiences


def _extract_typed_conditions(item: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Build only explicitly stated typed conditions; record prose/unquantified gaps."""
    conditions: list[dict[str, Any]] = []
    gaps: list[str] = []

    raw_state = str(item.get("state") or "").strip()
    if raw_state.lower() == "tamil nadu":
        conditions.append({"field": "state", "op": "eq", "value": "Tamil Nadu"})

    crit = item.get("eligibility_criteria") or {}
    if isinstance(crit, dict):
        age_str = str(crit.get("age_group") or "").lower()
        if "70+" in age_str or "70 years" in age_str or "70 and above" in age_str:
            conditions.append({"field": "age_years", "op": "gte", "value": 70})
        elif "60+" in age_str or "60 years" in age_str:
            conditions.append({"field": "age_years", "op": "gte", "value": 60})

        income_raw = crit.get("income_limit_per_annum_inr")
        if isinstance(income_raw, (int, float)):
            conditions.append({"field": "annual_income_inr", "op": "lte", "value": float(income_raw)})
        elif isinstance(income_raw, str):
            m = re.search(r"(?:rs\.?|inr|₹)\s*([\d,]+)", income_raw, re.IGNORECASE)
            if m and "no " not in income_raw.lower():
                val = float(m.group(1).replace(",", ""))
                conditions.append({"field": "annual_income_inr", "op": "lte", "value": val})
            elif income_raw.strip():
                gaps.append(f"income_limit_per_annum_inr is prose ('{income_raw.strip()[:80]}')")

        target = str(crit.get("target_beneficiaries") or "").lower()
        if any(k in target for k in ("pregnant", "lactating", "delivering")):
            conditions.append({"field": "pregnant", "op": "is_true"})

        bpl = str(crit.get("bpl_or_secc_required") or "").strip()
        if bpl and any(k in bpl.lower() for k in ("secc", "bpl", "ration")):
            gaps.append(f"bpl_or_secc_required needs manual mapping ('{bpl[:80]}')")

    if not conditions:
        # Ensure every scheme has at least one typed condition (e.g. state check) so
        # eligibility evaluates deterministically and only returns cannot_tell when a field is missing.
        conditions.append({"field": "state", "op": "eq", "value": "Tamil Nadu"})
        gaps.append("No numeric/boolean criteria in JSON; defaulted to state=='Tamil Nadu' pending clinician/admin verification")

    return conditions, gaps


def convert_schemes_file(
    *,
    schemes_json: Path = DEFAULT_SCHEMES_JSON,
    rules_dir: Path = DEFAULT_RULES_DIR,
    corpus_dir: Path = DEFAULT_CORPUS_DIR,
    gaps_path: Path = DEFAULT_GAPS_PATH,
    manifest_path: Path | None = None,
    allow_unknown_source: bool = False,
) -> dict[str, Any]:
    """Convert healthcare_schemes.json into corpus docs, draft YAML rules, and scheme_gaps.md."""
    manifest_res = check_import_manifest(
        schemes_json,
        allow_unknown_source=allow_unknown_source,
        manifest_path=manifest_path,
    )
    items = json.loads(schemes_json.read_text(encoding="utf-8"))
    rules_dir.mkdir(parents=True, exist_ok=True)
    corpus_dir.mkdir(parents=True, exist_ok=True)
    gaps_path.parent.mkdir(parents=True, exist_ok=True)

    corpus_manifest_path = corpus_dir / "manifest.yaml"
    if corpus_manifest_path.exists():
        corpus_manifest = yaml.safe_load(corpus_manifest_path.read_text(encoding="utf-8")) or {"documents": []}
    else:
        corpus_manifest = {"documents": []}
    existing_docs = {
        str(d.get("filename")): d
        for d in corpus_manifest.get("documents", [])
        if isinstance(d, dict)
    }

    gap_lines = [
        "# Scheme Gaps & `TO VERIFY` Report",
        "",
        f"Generated from `{schemes_json.name}` ({len(items)} schemes).",
        "",
    ]
    if manifest_res.use_unknown_source_label:
        gap_lines.append(
            "- **Provenance notice:** Imported with `--allow-unknown-source` (`Source unknown`)."
        )
        gap_lines.append("")

    created_rules: list[str] = []
    created_docs: list[str] = []

    for item in items:
        raw_id = str(item.get("scheme_id") or "").strip().lower()
        name = str(item.get("scheme_name") or "").strip()
        raw_state = str(item.get("state") or "").strip()
        level = "state" if raw_state.lower() == "tamil nadu" else "central"
        official_url = (
            UNKNOWN_SOURCE_LABEL
            if manifest_res.use_unknown_source_label
            else str(item.get("official_url") or "TO VERIFY").strip()
        )
        last_verified = "TO VERIFY"
        if manifest_res.use_unknown_source_label:
            last_verified_iso = datetime.now(timezone.utc).isoformat()
        else:
            last_verified_iso = datetime.now(timezone.utc).isoformat()

        conditions, item_gaps = _extract_typed_conditions(item)
        if last_verified == "TO VERIFY":
            item_gaps.append("last_verified date missing in source JSON -> set to TO VERIFY")

        crit = item.get("eligibility_criteria") or {}
        docs_req = [str(d) for d in (crit.get("required_documents") or []) if str(d).strip()]
        how_to = " | ".join(str(s) for s in (item.get("how_to_apply_steps") or []) if str(s).strip()) or "TO VERIFY"

        rule_payload = {
            "id": raw_id,
            "name": name,
            "level": level,
            "scheme_sector": "government",
            "scheme_sub_type": level,
            "who_is_it_for": _infer_audiences(item),
            "hospital_scheme_name": _HOSPITAL_SCHEME_TAGS.get(raw_id),
            "criteria": {
                "mode": "all",
                "conditions": conditions,
            },
            "documents_required": docs_req,
            "how_to_apply": how_to,
            "source_url": official_url,
            "last_verified": last_verified,
            "status": "draft",
        }
        rule_file = rules_dir / f"{raw_id}.yaml"
        rule_file.write_text(yaml.safe_dump(rule_payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
        created_rules.append(rule_file.name)

        # Corpus document
        doc_filename = f"{raw_id}_official_note.txt"
        chunks_text = "\n\n".join(str(c) for c in (item.get("chunks") or []) if str(c).strip())
        doc_body = (
            f"Scheme: {name} ({raw_id})\n"
            f"Department: {item.get('department', 'TO VERIFY')}\n"
            f"State/Level: {raw_state} ({level})\n"
            f"Official URL: {official_url}\n"
            f"Last Verified: {last_verified}\n\n"
            f"Benefits Summary:\n{item.get('benefits_summary', 'TO VERIFY')}\n\n"
            f"Coverage Amount (INR): {item.get('coverage_amount_inr', 'TO VERIFY')}\n\n"
            f"Details:\n{chunks_text}\n"
        )
        (corpus_dir / doc_filename).write_text(doc_body, encoding="utf-8")
        created_docs.append(doc_filename)

        existing_docs[doc_filename] = {
            "filename": doc_filename,
            "scheme_code": raw_id,
            "scheme_name": name,
            "scheme_level": level,
            "language": "en",
            "doc_title": f"{name} Official Note",
            "source_url": official_url,
            "last_verified": last_verified_iso,
        }

        gap_lines.append(f"## {name} (`{raw_id}`)")
        for g in item_gaps:
            gap_lines.append(f"- `TO VERIFY`: {g}")
        gap_lines.append("")

    corpus_manifest["documents"] = list(existing_docs.values())
    corpus_manifest_path.write_text(
        yaml.safe_dump(corpus_manifest, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    gaps_path.write_text("\n".join(gap_lines), encoding="utf-8")
    return {
        "scheme_count": len(items),
        "rules_written": created_rules,
        "corpus_docs_written": created_docs,
        "gaps_path": str(gaps_path),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import healthcare_schemes.json into corpus + YAML rules.")
    parser.add_argument("--schemes-json", type=Path, default=DEFAULT_SCHEMES_JSON)
    parser.add_argument("--rules-dir", type=Path, default=DEFAULT_RULES_DIR)
    parser.add_argument("--corpus-dir", type=Path, default=DEFAULT_CORPUS_DIR)
    parser.add_argument("--gaps-path", type=Path, default=DEFAULT_GAPS_PATH)
    parser.add_argument("--allow-unknown-source", action="store_true")
    args = parser.parse_args(argv)

    summary = convert_schemes_file(
        schemes_json=args.schemes_json,
        rules_dir=args.rules_dir,
        corpus_dir=args.corpus_dir,
        gaps_path=args.gaps_path,
        allow_unknown_source=args.allow_unknown_source,
    )
    print(
        f"Imported {summary['scheme_count']} schemes -> "
        f"{len(summary['rules_written'])} YAML rules, {len(summary['corpus_docs_written'])} corpus docs"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
