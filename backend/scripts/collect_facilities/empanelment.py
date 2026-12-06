"""Parsers for manually downloaded CMCHIS and PM-JAY empanelment lists placed in data/raw/."""

import csv
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from scripts.collect_facilities.schema import (
    RawFacilityCandidate,
    SourceRecord,
    map_specialities_to_capabilities,
)

NOT_PERMITTED_NOTE = (
    "Automated scraping of pmjay.gov.in and cmchistn.com is not permitted under GIGW, "
    "IT Act, and anti-bot controls. Place manually downloaded official files in data/raw/."
)


def parse_empanelment_files(
    raw_dir: Path,
    *,
    allowed_districts: set[str],
) -> list[RawFacilityCandidate]:
    """Parse cmchis_*.csv/json and pmjay_*.csv/json files from data/raw/ if present."""
    if not raw_dir.exists():
        return []

    candidates: list[RawFacilityCandidate] = []
    now_iso = datetime.now(timezone.utc).isoformat()
    patterns = [
        ("CMCHIS", "cmchis_*.csv", "https://www.cmchistn.com/"),
        ("CMCHIS", "cmchis_*.json", "https://www.cmchistn.com/"),
        ("PMJAY", "pmjay_*.csv", "https://hospitals.pmjay.gov.in/"),
        ("PMJAY", "pmjay_*.json", "https://hospitals.pmjay.gov.in/"),
    ]
    for scheme_code, pattern, default_url in patterns:
        for path in sorted(raw_dir.glob(pattern)):
            rows = _load_rows(path)
            for row in rows:
                cand = _row_to_candidate(
                    row,
                    scheme_code=scheme_code,
                    default_url=default_url,
                    allowed_districts=allowed_districts,
                    retrieved_at=now_iso,
                )
                if cand is not None:
                    candidates.append(cand)
    return candidates


def _load_rows(path: Path) -> list[dict[str, Any]]:
    if path.suffix.lower() == ".json":
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return [dict(r) for r in raw]
        return [dict(r) for r in raw.get("hospitals", [])]
    with path.open("r", encoding="utf-8", newline="") as fh:
        return [dict(r) for r in csv.DictReader(fh)]


def _row_to_candidate(
    row: dict[str, Any],
    *,
    scheme_code: str,
    default_url: str,
    allowed_districts: set[str],
    retrieved_at: str,
) -> RawFacilityCandidate | None:
    name = str(row.get("name") or row.get("hospital_name") or "").strip()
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

    spec_str = str(row.get("specialities") or row.get("specialties") or "")
    raw_specs = [s.strip() for s in spec_str.replace("|", ";").replace(",", ";").split(";") if s.strip()]
    caps = map_specialities_to_capabilities(raw_specs)
    open_24 = str(row.get("open_24x7") or "").strip().lower() in {"true", "1", "yes"}
    src_url = str(row.get("source_url") or default_url).strip()

    return RawFacilityCandidate(
        name=name[:160],
        facility_class="multispeciality_hospital" if len(caps) >= 3 else "general_hospital",
        facility_type="private",
        district=district,
        address=str(row.get("address") or "").strip(),
        pincode=str(row.get("pincode") or "").strip()[:12],
        phone=str(row.get("phone") or "").strip()[:32],
        lat=lat,
        lon=lon,
        open_24x7=open_24,
        capabilities=caps,
        schemes_accepted=[scheme_code],
        sources=[
            SourceRecord(
                name=f"Official {scheme_code} Empanelment List",
                url=src_url,
                retrieved_at=retrieved_at,
            )
        ],
        official_list_named_speciality=bool(caps),
        last_verified=datetime.fromisoformat(retrieved_at),
    )
