"""ABDM Health Facility Registry (HFR) importer (manual CSV or credentialed official API only)."""

import csv
from datetime import datetime, timezone
import os
from pathlib import Path
from typing import Any

from scripts.collect_facilities.schema import (
    RawFacilityCandidate,
    SourceRecord,
    map_specialities_to_capabilities,
)

ABDM_TERMS_NOTE = (
    "Anonymous bulk scraping of facility.abdm.gov.in is prohibited by NHA/ABDM Terms and HDMP. "
    "Only credentialed HFR API access (ABDM_CLIENT_ID / ABDM_CLIENT_SECRET) or manual "
    "official exports placed in data/raw/abdm_hfr_*.csv are permitted."
)


def parse_abdm_hfr_files(
    raw_dir: Path,
    *,
    allowed_districts: set[str],
) -> list[RawFacilityCandidate]:
    """Parse manual HFR exports from data/raw/abdm_hfr_*.csv if present."""
    if not raw_dir.exists():
        return []

    candidates: list[RawFacilityCandidate] = []
    now_iso = datetime.now(timezone.utc).isoformat()
    for path in sorted(raw_dir.glob("abdm_hfr_*.csv")):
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


def has_abdm_api_credentials() -> bool:
    """Return True only when official ABDM HFR client credentials are configured in env."""
    return bool(os.environ.get("ABDM_CLIENT_ID", "").strip()) and bool(
        os.environ.get("ABDM_CLIENT_SECRET", "").strip()
    )


def _row_to_candidate(
    row: dict[str, Any],
    *,
    allowed_districts: set[str],
    retrieved_at: str,
) -> RawFacilityCandidate | None:
    name = str(row.get("facility_name") or row.get("name") or "").strip()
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

    spec_str = str(row.get("specialities") or row.get("capabilities") or "")
    caps = map_specialities_to_capabilities(
        [s.strip() for s in spec_str.replace(",", ";").split(";") if s.strip()]
    )
    open_24 = str(row.get("open_24x7") or "").strip().lower() in {"true", "1", "yes"}
    src_url = str(row.get("source_url") or "https://facility.abdm.gov.in/").strip()

    return RawFacilityCandidate(
        name=name[:160],
        facility_class="general_hospital" if caps else "clinic",
        facility_type="private",
        district=district,
        address=str(row.get("address") or "").strip(),
        pincode=str(row.get("pincode") or "").strip()[:12],
        phone=str(row.get("phone") or "").strip()[:32],
        lat=lat,
        lon=lon,
        open_24x7=open_24,
        capabilities=caps,
        schemes_accepted=[],
        sources=[
            SourceRecord(
                name="ABDM Health Facility Registry (Manual Import)",
                url=src_url,
                retrieved_at=retrieved_at,
            )
        ],
        official_list_named_speciality=bool(caps),
        last_verified=datetime.fromisoformat(retrieved_at),
    )
