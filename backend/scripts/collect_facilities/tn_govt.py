"""Parser for official Tamil Nadu Government Hospital, CHC, and PHC files placed in data/raw/."""

import csv
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.collect_facilities.schema import (
    FacilityClass,
    RawFacilityCandidate,
    SourceRecord,
    map_specialities_to_capabilities,
)

NOT_PERMITTED_NOTE = (
    "Mass automated crawling of tnhealth.tn.gov.in / nhm.tn.gov.in portals is disallowed "
    "under GIGW and IT Act rules. Place manually saved official CSVs in data/raw/."
)

CLASS_MAP: dict[str, tuple[FacilityClass, str]] = {
    "medical_college": ("medical_college", "medical_college"),
    "district": ("general_hospital", "district"),
    "general_hospital": ("general_hospital", "district"),
    "taluk": ("general_hospital", "taluk"),
    "chc": ("chc", "CHC"),
    "phc": ("phc", "PHC"),
}


def parse_tn_govt_files(
    raw_dir: Path,
    *,
    allowed_districts: set[str],
) -> list[RawFacilityCandidate]:
    """Parse tn_hospitals_*.csv, tn_chc_*.csv, and tn_phc_*.csv from data/raw/."""
    if not raw_dir.exists():
        return []

    candidates: list[RawFacilityCandidate] = []
    now_iso = datetime.now(timezone.utc).isoformat()
    for pattern in ("tn_hospitals_*.csv", "tn_chc_*.csv", "tn_phc_*.csv"):
        for path in sorted(raw_dir.glob(pattern)):
            with path.open("r", encoding="utf-8", newline="") as fh:
                for row in csv.DictReader(fh):
                    cand = _row_to_candidate(
                        row,
                        allowed_districts=allowed_districts,
                        retrieved_at=now_iso,
                    )
                    if cand is not None:
                        candidates.append(cand)
    return candidates


def _row_to_candidate(
    row: dict[str, Any],
    *,
    allowed_districts: set[str],
    retrieved_at: str,
) -> RawFacilityCandidate | None:
    name = str(row.get("name") or "").strip()
    district = str(row.get("district") or "").strip()
    if not name or district not in allowed_districts:
        return None
    try:
        lat = float(row.get("lat") or 0.0)
        lon = float(row.get("lon") or 0.0)
    except ValueError:
        return None
    if lat == 0.0 and lon == 0.0:
        return None

    raw_kind = str(row.get("facility_class") or row.get("type") or "phc").strip().lower()
    fclass, ftype = CLASS_MAP.get(raw_kind, ("general_hospital", "district"))
    spec_str = str(row.get("specialities") or row.get("capabilities") or "")
    caps = map_specialities_to_capabilities(
        [s.strip() for s in spec_str.replace(",", ";").split(";") if s.strip()]
    )
    open_24 = str(row.get("open_24x7") or "").strip().lower() in {"true", "1", "yes"}
    src_url = str(row.get("source_url") or "https://www.tnhealth.tn.gov.in/").strip()

    return RawFacilityCandidate(
        name=name[:160],
        facility_class=fclass,
        facility_type=ftype,
        district=district,
        address=str(row.get("address") or "").strip(),
        pincode=str(row.get("pincode") or "").strip()[:12],
        phone=str(row.get("phone") or "").strip()[:32],
        lat=lat,
        lon=lon,
        open_24x7=open_24,
        capabilities=caps,
        schemes_accepted=["CMCHIS"],
        sources=[
            SourceRecord(
                name="Tamil Nadu Health & Family Welfare Directory",
                url=src_url,
                retrieved_at=retrieved_at,
            )
        ],
        official_list_named_speciality=bool(caps),
        last_verified=datetime.fromisoformat(retrieved_at),
    )
