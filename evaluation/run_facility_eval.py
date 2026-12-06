"""Facility recommender vs nearest_first evaluation runner."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import numpy as np

from app.facilities.importer import _slugify, parse_facility_csv
from app.facilities.index import FacilityRecord
from app.facilities.recommender import nearest_first, recommend_facilities
from evaluation.loaders import FacilityScenarioRow, load_facility_scenarios

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_EVAL_FACILITIES_CSV = (
    EVAL_DIR.parent / "backend" / "tests" / "fixtures" / "synthetic_facilities_fixture.csv"
)
DEFAULT_SCENARIOS_PATH = EVAL_DIR / "data" / "facility_scenarios.csv"
DEFAULT_RESULTS_DIR = EVAL_DIR / "results"


def load_facility_records_from_csv(
    csv_path: Path = DEFAULT_EVAL_FACILITIES_CSV,
) -> list[FacilityRecord]:
    """Load synthetic facility benchmark fixture into in-memory FacilityRecord entries."""
    rows = parse_facility_csv(csv_path)
    records: list[FacilityRecord] = []
    for row in rows:
        code = _slugify(f"{row.district}_{row.name}")
        records.append(
            FacilityRecord(
                id=code,
                code=code,
                name=row.name.strip(),
                facility_type=row.type,
                facility_class=row.facility_class or "clinic",
                confidence_tier=row.confidence_tier or "listed",
                district=row.district.strip(),
                phone=row.phone.strip() or None,
                lat=row.lat,
                lon=row.lon,
                is_24x7=row.open_24x7,
                accepts_108=row.open_24x7,
                capabilities=frozenset(row.capabilities),
                schemes_accepted=frozenset(row.schemes_accepted),
                source_url=row.source_url,
                last_verified=row.last_verified,
            )
        )
    return records


def evaluate_facility_scenarios(
    scenarios: list[FacilityScenarioRow],
    records: list[FacilityRecord],
) -> dict[str, Any]:
    """Compare capability-aware recommend_facilities against nearest_first baseline."""
    rec_top1_ok = 0
    rec_top3_ok = 0
    nf_top1_ok = 0
    nf_top3_ok = 0
    extra_distances: list[float] = []
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)

    for scen in scenarios:
        gold = set(scen.gold_ok_facility_ids)
        rec_resp = recommend_facilities(
            records,
            level=scen.level,
            need=scen.need,
            lat=scen.lat,
            lon=scen.lon,
            scheme=scen.scheme,
            limit=5,
            now=now,
        )
        nf_list = nearest_first(records, lat=scen.lat, lon=scen.lon, limit=5, now=now)

        rec_ids = [item.code for item in rec_resp.recommendations]
        rec_uuids = [item.id for item in rec_resp.recommendations]
        nf_ids = [item.code for item in nf_list]
        nf_uuids = [item.id for item in nf_list]

        if rec_ids and (rec_ids[0] in gold or rec_uuids[0] in gold):
            rec_top1_ok += 1
        if any(cid in gold or uid in gold for cid, uid in zip(rec_ids[:3], rec_uuids[:3], strict=True)):
            rec_top3_ok += 1

        if nf_ids and (nf_ids[0] in gold or nf_uuids[0] in gold):
            nf_top1_ok += 1
        if any(cid in gold or uid in gold for cid, uid in zip(nf_ids[:3], nf_uuids[:3], strict=True)):
            nf_top3_ok += 1

        if rec_resp.recommendations and nf_list:
            extra_distances.append(
                round(rec_resp.recommendations[0].distance_km - nf_list[0].distance_km, 3)
            )

    n = len(scenarios)
    arr = np.asarray(extra_distances, dtype=np.float64) if extra_distances else np.asarray([0.0])
    return {
        "n_scenarios": n,
        "recommender": {
            "top1_appropriate_rate": round(rec_top1_ok / n, 4) if n else 0.0,
            "top3_appropriate_rate": round(rec_top3_ok / n, 4) if n else 0.0,
        },
        "nearest_first": {
            "top1_appropriate_rate": round(nf_top1_ok / n, 4) if n else 0.0,
            "top3_appropriate_rate": round(nf_top3_ok / n, 4) if n else 0.0,
        },
        "extra_distance_km": {
            "mean": round(float(np.mean(arr)), 2),
            "median": round(float(np.median(arr)), 2),
            "max": round(float(np.max(arr)), 2),
        },
    }


def run_facility_evaluation(
    *,
    scenarios_path: Path = DEFAULT_SCENARIOS_PATH,
    facilities_csv: Path = DEFAULT_EVAL_FACILITIES_CSV,
    results_dir: Path = DEFAULT_RESULTS_DIR,
) -> dict[str, Any]:
    """Run facility scenario evaluation and persist evaluation/results/facility_eval.json."""
    scenarios = load_facility_scenarios(scenarios_path)
    records = load_facility_records_from_csv(facilities_csv)
    summary = evaluate_facility_scenarios(scenarios, records)
    payload = {
        "run_date": datetime.now(timezone.utc).isoformat(),
        **summary,
    }
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "facility_eval.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    return payload


def main() -> None:
    """CLI entrypoint for python -m evaluation.run_facility_eval."""
    parser = argparse.ArgumentParser(description="Evaluate facility recommender vs nearest_first baseline.")
    parser.add_argument("--scenarios", type=Path, default=DEFAULT_SCENARIOS_PATH)
    parser.add_argument("--facilities-csv", type=Path, default=DEFAULT_TEMPLATE_CSV)
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    args = parser.parse_args()

    res = run_facility_evaluation(
        scenarios_path=args.scenarios,
        facilities_csv=args.facilities_csv,
        results_dir=args.results_dir,
    )
    print(
        f"[facility] recommender top1={res['recommender']['top1_appropriate_rate']:.4f}, "
        f"nearest_first top1={res['nearest_first']['top1_appropriate_rate']:.4f}, "
        f"extra_dist_mean={res['extra_distance_km']['mean']:.2f} km"
    )


if __name__ == "__main__":
    main()
