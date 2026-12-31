"""Orchestrate real facility collectors, deduplication, seed CSV export, and quality reports."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from scripts.collect_facilities.abdm_hfr import parse_abdm_hfr_files  # noqa: E402
from scripts.collect_facilities.completeness import (  # noqa: E402
    CompletenessReport,
    check_major_hospital_completeness,
    write_missing_major_hospitals_csv,
)
from scripts.collect_facilities.empanelment import parse_empanelment_files  # noqa: E402
from scripts.collect_facilities.merge_and_dedupe import (  # noqa: E402
    DedupeResult,
    MergedFacility,
    merge_and_dedupe_facilities,
)
from scripts.collect_facilities.osm_overpass import collect_osm_overpass  # noqa: E402
from scripts.collect_facilities.tn_govt import parse_tn_govt_files  # noqa: E402
from scripts.collect_facilities.wikidata import collect_wikidata_hospitals  # noqa: E402

DEFAULT_RAW_DIR = REPO_ROOT / "data" / "raw"
DEFAULT_REPORTS_DIR = REPO_ROOT / "data" / "reports"
DEFAULT_OUTPUT_CSV = BACKEND_DIR / "app" / "facilities" / "seed" / "facilities_districts.csv"


def write_facilities_csv(facilities: list[MergedFacility], out_csv: Path) -> None:
    """Write normalized real facilities CSV ready for app.facilities.importer."""
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "name",
        "type",
        "facility_class",
        "confidence_tier",
        "lat",
        "lon",
        "district",
        "address",
        "pincode",
        "phone",
        "open_24x7",
        "is_major",
        "capabilities",
        "schemes_accepted",
        "sources_json",
        "source_url",
        "verified_by",
        "verified_at",
        "last_verified",
    ]
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for fac in sorted(facilities, key=lambda f: (f.district, f.facility_class, f.name)):
            writer.writerow(
                {
                    "name": fac.name,
                    "type": fac.facility_type,
                    "facility_class": fac.facility_class,
                    "confidence_tier": fac.confidence_tier,
                    "lat": f"{fac.lat:.6f}",
                    "lon": f"{fac.lon:.6f}",
                    "district": fac.district,
                    "address": fac.address,
                    "pincode": fac.pincode,
                    "phone": fac.phone,
                    "open_24x7": "true" if fac.open_24x7 else "false",
                    "is_major": "true" if fac.is_major else "false",
                    "capabilities": ";".join(fac.capabilities),
                    "schemes_accepted": ";".join(fac.schemes_accepted),
                    "sources_json": json.dumps([s.model_dump() for s in fac.sources], ensure_ascii=False),
                    "source_url": fac.sources[0].url,
                    "verified_by": fac.verified_by or "",
                    "verified_at": fac.verified_at.isoformat() if fac.verified_at else "",
                    "last_verified": fac.last_verified.isoformat(),
                }
            )


def write_reports(
    result: DedupeResult,
    reports_dir: Path,
    completeness: CompletenessReport | None = None,
) -> tuple[Path, Path, Path]:
    """Write data_quality_report.md, verification_queue.csv (+ per-district), missing_major_hospitals.csv, and uncertain_duplicates.csv."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    merged = result.merged
    total = len(merged)

    by_district = Counter(f.district for f in merged)
    by_class = Counter(f.facility_class for f in merged)
    by_tier = Counter(f.confidence_tier for f in merged)
    major_count = sum(1 for f in merged if f.is_major)
    with_phone = sum(1 for f in merged if f.phone.strip())
    with_caps = sum(1 for f in merged if len(f.capabilities) > 0)
    with_24x7 = sum(1 for f in merged if f.open_24x7)

    pct_phone = (100.0 * with_phone / total) if total else 0.0
    pct_caps = (100.0 * with_caps / total) if total else 0.0
    pct_24x7 = (100.0 * with_24x7 / total) if total else 0.0

    missing_by_dist = Counter(m.district for m in (completeness.missing if completeness else []))
    missing_lines: list[str] = []
    if completeness is not None:
        missing_lines = [
            "",
            "## Major Hospitals Completeness",
            f"- Expected checklist hospitals: {completeness.expected_count}",
            f"- Matched in dataset: {completeness.matched_count}",
            f"- Still missing (see `missing_major_hospitals.csv`): {len(completeness.missing)}",
            "",
            "| District | Missing Major Hospitals |",
            "| --- | ---: |",
            *[
                f"| {d} | {missing_by_dist.get(d, 0)} |"
                for d in sorted(set(by_district.keys()) | set(missing_by_dist.keys()))
            ],
        ]

    report_lines = [
        "# ArogyaPath Facility Data Quality Report",
        "",
        f"**Generated at (UTC):** {datetime.now(timezone.utc).isoformat()}",
        f"**Total canonical facilities:** {total}",
        f"**Major hospitals (`is_major=true`):** {major_count}",
        f"**Merged duplicates (<= 100 m):** {result.merged_duplicate_count}",
        f"**Uncertain pairs for manual review:** {len(result.uncertain_pairs)}",
        f"**Share with phone number:** {with_phone}/{total} ({pct_phone:.1f}%)",
        f"**Share with explicit capabilities:** {with_caps}/{total} ({pct_caps:.1f}%)",
        f"**Share explicitly marked 24x7:** {with_24x7}/{total} ({pct_24x7:.1f}%)",
        "",
        "## Counts by District",
        "| District | Count |",
        "| --- | ---: |",
        *[f"| {d} | {c} |" for d, c in sorted(by_district.items())],
        "",
        "## Counts by Facility Class",
        "| Class | Count |",
        "| --- | ---: |",
        *[f"| {cls} | {c} |" for cls, c in sorted(by_class.items())],
        "",
        "## Counts by Confidence Tier",
        "| Tier | Count |",
        "| --- | ---: |",
        *[f"| {t} | {c} |" for t, c in sorted(by_tier.items())],
        *missing_lines,
        "",
        "## Permitted & Refused Sources",
        "- **Used:** OpenStreetMap via Overpass API (Map data © OpenStreetMap contributors, ODbL); Wikidata SPARQL (CC0 1.0); manual official files in `data/raw/` if supplied (CMCHIS, PM-JAY, TN Health DH/CHC/PHC, ABDM HFR).",
        "- **Not Permitted / Excluded:** Automated scraping of `pmjay.gov.in`, `cmchistn.com`, `tnhealth.tn.gov.in`, anonymous bulk scraping of `facility.abdm.gov.in`, Google Maps, and paid/aggregator directories.",
    ]
    report_path = reports_dir / "data_quality_report.md"
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    # Verification queue: emergency, trauma, maternity hospitals needing phone verification
    queue_rows: list[MergedFacility] = [
        f
        for f in merged
        if f.confidence_tier != "verified"
        and (
            bool({"emergency", "trauma", "maternity", "cemonc"} & set(f.capabilities))
            or f.facility_class in {"medical_college", "multispeciality_hospital", "general_hospital", "chc", "phc"}
        )
    ]
    queue_rows.sort(
        key=lambda f: (
            0 if {"emergency", "trauma", "maternity"} & set(f.capabilities) else 1,
            0 if f.phone else 1,
            f.district,
            f.name,
        )
    )
    queue_fields = [
        "district",
        "name",
        "facility_class",
        "is_major",
        "confidence_tier",
        "phone",
        "address",
        "pincode",
        "open_24x7",
        "capabilities",
        "schemes_accepted",
        "source_url",
    ]

    def _queue_dict(f: MergedFacility) -> dict[str, str]:
        return {
            "district": f.district,
            "name": f.name,
            "facility_class": f.facility_class,
            "is_major": "true" if f.is_major else "false",
            "confidence_tier": f.confidence_tier,
            "phone": f.phone,
            "address": f.address,
            "pincode": f.pincode,
            "open_24x7": "true" if f.open_24x7 else "false",
            "capabilities": ";".join(f.capabilities),
            "schemes_accepted": ";".join(f.schemes_accepted),
            "source_url": f.sources[0].url,
        }

    queue_path = reports_dir / "verification_queue.csv"
    with queue_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=queue_fields)
        writer.writeheader()
        for f in queue_rows:
            writer.writerow(_queue_dict(f))

    # Split verification queue by district for parallel team calling
    per_dist_dir = reports_dir / "verification_queue"
    per_dist_dir.mkdir(parents=True, exist_ok=True)
    by_dist_queue: dict[str, list[MergedFacility]] = {}
    for f in queue_rows:
        by_dist_queue.setdefault(f.district, []).append(f)
    for dist_name, dist_rows in by_dist_queue.items():
        slug = dist_name.lower().replace(" ", "_")
        with (per_dist_dir / f"{slug}.csv").open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=queue_fields)
            writer.writeheader()
            for f in dist_rows:
                writer.writerow(_queue_dict(f))

    if completeness is not None:
        write_missing_major_hospitals_csv(
            completeness.missing, reports_dir / "missing_major_hospitals.csv"
        )

    uncertain_path = reports_dir / "uncertain_duplicates.csv"
    with uncertain_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["district", "name_a", "name_b", "distance_m", "name_similarity", "reason"],
        )
        writer.writeheader()
        for pair in result.uncertain_pairs:
            writer.writerow(
                {
                    "district": pair.district,
                    "name_a": pair.name_a,
                    "name_b": pair.name_b,
                    "distance_m": pair.distance_m,
                    "name_similarity": pair.name_similarity,
                    "reason": pair.reason,
                }
            )

    return report_path, queue_path, uncertain_path


def run_collection(
    *,
    raw_dir: Path = DEFAULT_RAW_DIR,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
    out_csv: Path = DEFAULT_OUTPUT_CSV,
    use_cache: bool = True,
    allow_unknown_source: bool = False,
) -> DedupeResult:
    """Run Overpass + Wikidata + data/raw parsers, merge/dedupe, check completeness, write CSV & reports."""
    from app.facilities.manifest_guard import check_import_manifest

    imports_dir = REPO_ROOT / "data" / "imports"
    unknown_source_files: list[str] = []
    if imports_dir.exists():
        for f in sorted(imports_dir.iterdir()):
            if f.is_file() and f.name not in {"MANIFEST.yaml", "README.md"}:
                chk = check_import_manifest(f, allow_unknown_source=allow_unknown_source)
                if chk.use_unknown_source_label:
                    unknown_source_files.append(f.name)

    settings = get_settings()
    districts = settings.facility_districts
    allowed_set = set(districts)

    candidates = []
    candidates.extend(
        collect_osm_overpass(
            districts,
            cache_dir=raw_dir / "cache",
            user_agent=settings.collector_user_agent,
            use_cache=use_cache,
        )
    )
    wiki_candidates, _ = collect_wikidata_hospitals(
        districts,
        cache_dir=raw_dir / "cache",
        user_agent=settings.collector_user_agent,
        refresh=not use_cache,
    )
    candidates.extend(wiki_candidates)
    candidates.extend(parse_empanelment_files(raw_dir, allowed_districts=allowed_set))
    candidates.extend(parse_tn_govt_files(raw_dir, allowed_districts=allowed_set))
    candidates.extend(parse_abdm_hfr_files(raw_dir, allowed_districts=allowed_set))

    result = merge_and_dedupe_facilities(candidates)
    completeness = check_major_hospital_completeness(
        result.merged,
        districts=districts,
        raw_dir=raw_dir,
        wikidata_candidates=wiki_candidates,
    )
    write_facilities_csv(result.merged, out_csv)
    write_reports(result, reports_dir, completeness=completeness)
    if unknown_source_files:
        report_path = reports_dir / "data_quality_report.md"
        if report_path.exists():
            note = (
                "\n## Unverified Imports (`--allow-unknown-source`)\n"
                f"- Files imported without completed `MANIFEST.yaml` (labelled **Source unknown**): "
                f"{', '.join(unknown_source_files)}\n"
            )
            report_path.write_text(report_path.read_text(encoding="utf-8") + note, encoding="utf-8")
    return result


def main() -> int:
    """CLI entrypoint for building the 20-district facility dataset and quality reports."""
    parser = argparse.ArgumentParser(description="Collect and deduplicate Tamil Nadu district facilities.")
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--reports-dir", type=Path, default=DEFAULT_REPORTS_DIR)
    parser.add_argument("--out-csv", type=Path, default=DEFAULT_OUTPUT_CSV)
    parser.add_argument("--refresh-osm", action="store_true", help="Ignore cached Overpass JSON and re-fetch.")
    parser.add_argument(
        "--allow-unknown-source",
        action="store_true",
        help="Allow running when data/imports/MANIFEST.yaml has TO FILL fields (labels records 'Source unknown').",
    )
    args = parser.parse_args()

    res = run_collection(
        raw_dir=args.raw_dir,
        reports_dir=args.reports_dir,
        out_csv=args.out_csv,
        use_cache=not args.refresh_osm,
        allow_unknown_source=args.allow_unknown_source,
    )
    print(
        f"Collected {len(res.merged)} canonical facilities "
        f"(merged_dupes={res.merged_duplicate_count}, uncertain={len(res.uncertain_pairs)})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
