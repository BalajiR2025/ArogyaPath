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
from scripts.collect_facilities.empanelment import parse_empanelment_files  # noqa: E402
from scripts.collect_facilities.merge_and_dedupe import (  # noqa: E402
    DedupeResult,
    MergedFacility,
    merge_and_dedupe_facilities,
)
from scripts.collect_facilities.osm_overpass import collect_osm_overpass  # noqa: E402
from scripts.collect_facilities.tn_govt import parse_tn_govt_files  # noqa: E402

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
                    "capabilities": ";".join(fac.capabilities),
                    "schemes_accepted": ";".join(fac.schemes_accepted),
                    "sources_json": json.dumps([s.model_dump() for s in fac.sources], ensure_ascii=False),
                    "source_url": fac.sources[0].url,
                    "verified_by": fac.verified_by or "",
                    "verified_at": fac.verified_at.isoformat() if fac.verified_at else "",
                    "last_verified": fac.last_verified.isoformat(),
                }
            )


def write_reports(result: DedupeResult, reports_dir: Path) -> tuple[Path, Path, Path]:
    """Write data_quality_report.md, verification_queue.csv, and uncertain_duplicates.csv."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    merged = result.merged
    total = len(merged)

    by_district = Counter(f.district for f in merged)
    by_class = Counter(f.facility_class for f in merged)
    by_tier = Counter(f.confidence_tier for f in merged)
    with_phone = sum(1 for f in merged if f.phone.strip())
    with_caps = sum(1 for f in merged if len(f.capabilities) > 0)
    with_24x7 = sum(1 for f in merged if f.open_24x7)

    pct_phone = (100.0 * with_phone / total) if total else 0.0
    pct_caps = (100.0 * with_caps / total) if total else 0.0
    pct_24x7 = (100.0 * with_24x7 / total) if total else 0.0

    report_lines = [
        "# ArogyaPath Facility Data Quality Report",
        "",
        f"**Generated at (UTC):** {datetime.now(timezone.utc).isoformat()}",
        f"**Total canonical facilities:** {total}",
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
        "",
        "## Permitted & Refused Sources",
        "- **Used:** OpenStreetMap via Overpass API (Map data © OpenStreetMap contributors, ODbL); manual official files in `data/raw/` if supplied (CMCHIS, PM-JAY, TN Health DH/CHC/PHC, ABDM HFR).",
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
    queue_path = reports_dir / "verification_queue.csv"
    with queue_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "district",
                "name",
                "facility_class",
                "confidence_tier",
                "phone",
                "address",
                "pincode",
                "open_24x7",
                "capabilities",
                "schemes_accepted",
                "source_url",
            ],
        )
        writer.writeheader()
        for f in queue_rows:
            writer.writerow(
                {
                    "district": f.district,
                    "name": f.name,
                    "facility_class": f.facility_class,
                    "confidence_tier": f.confidence_tier,
                    "phone": f.phone,
                    "address": f.address,
                    "pincode": f.pincode,
                    "open_24x7": "true" if f.open_24x7 else "false",
                    "capabilities": ";".join(f.capabilities),
                    "schemes_accepted": ";".join(f.schemes_accepted),
                    "source_url": f.sources[0].url,
                }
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
) -> DedupeResult:
    """Run Overpass + data/raw parsers, merge/dedupe, write seed CSV and quality reports."""
    settings = get_settings()
    districts = settings.facility_districts
    allowed_set = set(districts)

    candidates = []
    candidates.extend(
        collect_osm_overpass(
            districts,
            cache_dir=raw_dir / "cache",
            overpass_url=settings.overpass_url,
            user_agent=settings.collector_user_agent,
            use_cache=use_cache,
        )
    )
    candidates.extend(parse_empanelment_files(raw_dir, allowed_districts=allowed_set))
    candidates.extend(parse_tn_govt_files(raw_dir, allowed_districts=allowed_set))
    candidates.extend(parse_abdm_hfr_files(raw_dir, allowed_districts=allowed_set))

    result = merge_and_dedupe_facilities(candidates)
    write_facilities_csv(result.merged, out_csv)
    write_reports(result, reports_dir)
    return result


def main() -> int:
    """CLI entrypoint for building the 5-district facility dataset and quality reports."""
    parser = argparse.ArgumentParser(description="Collect and deduplicate Tamil Nadu district facilities.")
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--reports-dir", type=Path, default=DEFAULT_REPORTS_DIR)
    parser.add_argument("--out-csv", type=Path, default=DEFAULT_OUTPUT_CSV)
    parser.add_argument("--refresh-osm", action="store_true", help="Ignore cached Overpass JSON and re-fetch.")
    args = parser.parse_args()

    res = run_collection(
        raw_dir=args.raw_dir,
        reports_dir=args.reports_dir,
        out_csv=args.out_csv,
        use_cache=not args.refresh_osm,
    )
    print(
        f"Collected {len(res.merged)} canonical facilities "
        f"(merged_dupes={res.merged_duplicate_count}, uncertain={len(res.uncertain_pairs)})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
