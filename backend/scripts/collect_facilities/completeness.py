"""Major-hospital completeness checklist and OSM/Wikidata missing-item lookup."""

from dataclasses import dataclass
import csv
from pathlib import Path
from typing import Iterable

from scripts.collect_facilities.merge_and_dedupe import MergedFacility, normalize_name, token_similarity
from scripts.collect_facilities.schema import RawFacilityCandidate
from scripts.collect_facilities.tn_govt import parse_tn_govt_files

# Statutory major public hospitals per northern TN district (supplemented by data/raw/ official lists).
STATUTORY_MAJOR_HOSPITALS: dict[str, list[tuple[str, str]]] = {
    "Chennai": [
        ("Rajiv Gandhi Government General Hospital", "medical_college"),
        ("Government Stanley Medical College Hospital", "medical_college"),
        ("Government Kilpauk Medical College Hospital", "medical_college"),
        ("Government Omandurar Medical College Hospital", "medical_college"),
        ("Institute of Child Health and Hospital for Children Egmore", "medical_college"),
    ],
    "Tiruvallur": [
        ("Government Medical College Hospital Tiruvallur", "medical_college"),
        ("Government District Headquarters Hospital Tiruvallur", "district_hq"),
    ],
    "Kancheepuram": [
        ("Government District Headquarters Hospital Kancheepuram", "district_hq"),
    ],
    "Chengalpattu": [
        ("Chengalpattu Medical College Hospital", "medical_college"),
    ],
    "Ranipet": [
        ("Government District Headquarters Hospital Walajapet", "district_hq"),
    ],
    "Vellore": [
        ("Government Vellore Medical College Hospital Adukkamparai", "medical_college"),
        ("Government Pentland Hospital Vellore", "district_hq"),
    ],
    "Tirupathur": [
        ("Government District Headquarters Hospital Tirupathur", "district_hq"),
    ],
    "Tiruvannamalai": [
        ("Government Tiruvannamalai Medical College Hospital", "medical_college"),
    ],
    "Villupuram": [
        ("Government Villupuram Medical College Hospital Mundiyambakkam", "medical_college"),
    ],
    "Kallakurichi": [
        ("Government Medical College Hospital Kallakurichi", "medical_college"),
    ],
    "Cuddalore": [
        ("Government District Headquarters Hospital Cuddalore", "district_hq"),
        ("Government Medical College Hospital Chidambaram", "medical_college"),
    ],
    "Krishnagiri": [
        ("Government Medical College Hospital Krishnagiri", "medical_college"),
        ("Government District Headquarters Hospital Krishnagiri", "district_hq"),
    ],
    "Dharmapuri": [
        ("Government Dharmapuri Medical College Hospital", "medical_college"),
    ],
    "Salem": [
        ("Government Mohan Kumaramangalam Medical College Hospital Salem", "medical_college"),
    ],
    "Namakkal": [
        ("Government Medical College Hospital Namakkal", "medical_college"),
        ("Government District Headquarters Hospital Namakkal", "district_hq"),
    ],
    "Erode": [
        ("Government Erode Medical College Hospital Perundurai", "medical_college"),
        ("Government District Headquarters Hospital Erode", "district_hq"),
    ],
    "Tiruppur": [
        ("Government Medical College Hospital Tiruppur", "medical_college"),
        ("Government District Headquarters Hospital Tiruppur", "district_hq"),
    ],
    "Coimbatore": [
        ("Coimbatore Medical College Hospital", "medical_college"),
        ("Government District Headquarters Hospital Pollachi", "district_hq"),
    ],
    "Nilgiris": [
        ("Government Medical College Hospital Udhagamandalam", "medical_college"),
        ("Government District Headquarters Hospital Ooty", "district_hq"),
    ],
    "Perambalur": [
        ("Government District Headquarters Hospital Perambalur", "district_hq"),
    ],
}


@dataclass(frozen=True, slots=True)
class MissingMajorHospital:
    """Major hospital expected from checklist/official files but absent from merged dataset."""

    district: str
    expected_name: str
    category: str
    lookup_hint: str


@dataclass(frozen=True, slots=True)
class CompletenessReport:
    """Summary of major-hospital completeness across target districts."""

    expected_count: int
    matched_count: int
    recovered_from_wikidata: list[RawFacilityCandidate]
    missing: list[MissingMajorHospital]


def _matches_expected(expected_name: str, candidate_name: str) -> bool:
    exp_norm = normalize_name(expected_name)
    cand_norm = normalize_name(candidate_name)
    if not exp_norm or not cand_norm:
        return False
    if exp_norm in cand_norm or cand_norm in exp_norm:
        return True
    if token_similarity(exp_norm, cand_norm) >= 0.45:
        return True
    # Match distinctive multi-word core (e.g., "stanley", "kilpauk", "rajiv gandhi", "perundurai")
    exp_tokens = [t for t in exp_norm.split() if len(t) >= 5]
    cand_tokens = set(cand_norm.split())
    if exp_tokens and sum(1 for t in exp_tokens if t in cand_tokens) >= min(2, len(exp_tokens)):
        return True
    return False


def build_major_checklist(
    districts: list[str],
    *,
    raw_dir: Path | None = None,
) -> dict[str, list[tuple[str, str]]]:
    """Build expected major hospitals per district from statutory list + data/raw official files."""
    checklist: dict[str, list[tuple[str, str]]] = {
        d: list(STATUTORY_MAJOR_HOSPITALS.get(d, [])) for d in districts
    }
    if raw_dir is not None and raw_dir.exists():
        allowed = set(districts)
        for cand in parse_tn_govt_files(raw_dir, allowed_districts=allowed):
            if cand.facility_class in {"medical_college", "general_hospital", "chc"}:
                existing_names = {n.lower() for n, _ in checklist.setdefault(cand.district, [])}
                if cand.name.lower() not in existing_names:
                    checklist[cand.district].append((cand.name, cand.facility_class))
    return checklist


def check_major_hospital_completeness(
    merged: Iterable[MergedFacility],
    *,
    districts: list[str],
    raw_dir: Path | None = None,
    wikidata_candidates: Iterable[RawFacilityCandidate] = (),
) -> CompletenessReport:
    """Compare merged dataset against expected major hospitals; recover from Wikidata or flag missing."""
    merged_by_district: dict[str, list[MergedFacility]] = {}
    for fac in merged:
        merged_by_district.setdefault(fac.district, []).append(fac)

    wiki_by_district: dict[str, list[RawFacilityCandidate]] = {}
    for cand in wikidata_candidates:
        wiki_by_district.setdefault(cand.district, []).append(cand)

    checklist = build_major_checklist(districts, raw_dir=raw_dir)
    expected_count = 0
    matched_count = 0
    recovered: list[RawFacilityCandidate] = []
    missing: list[MissingMajorHospital] = []

    for dist in districts:
        dist_merged = merged_by_district.get(dist, [])
        dist_wiki = wiki_by_district.get(dist, [])
        for exp_name, category in checklist.get(dist, []):
            expected_count += 1
            if any(_matches_expected(exp_name, fac.name) for fac in dist_merged):
                matched_count += 1
                continue
            wiki_hit = next(
                (w for w in dist_wiki if _matches_expected(exp_name, w.name)),
                None,
            )
            if wiki_hit is not None:
                recovered.append(wiki_hit)
                matched_count += 1
                continue
            missing.append(
                MissingMajorHospital(
                    district=dist,
                    expected_name=exp_name,
                    category=category,
                    lookup_hint=(
                        f'Search OSM/Wikidata or TN Health directory for "{exp_name}, {dist}, Tamil Nadu" '
                        "and add via manual CSV import."
                    ),
                )
            )

    return CompletenessReport(
        expected_count=expected_count,
        matched_count=matched_count,
        recovered_from_wikidata=recovered,
        missing=missing,
    )


def write_missing_major_hospitals_csv(
    missing: list[MissingMajorHospital], out_path: Path
) -> Path:
    """Write missing major hospitals CSV for manual lookup and import."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["district", "expected_name", "category", "lookup_hint"]
        )
        writer.writeheader()
        for item in missing:
            writer.writerow(
                {
                    "district": item.district,
                    "expected_name": item.expected_name,
                    "category": item.category,
                    "lookup_hint": item.lookup_hint,
                }
            )
    return out_path
