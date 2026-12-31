"""Validated CSV importer for real district facilities and test fixtures."""

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Literal, Sequence

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import create_db_engine, create_session_factory
from app.facilities.districts import (
    check_point_in_district,
    is_within_tamil_nadu,
    normalise_district,
)
from app.facilities.manifest_guard import UNKNOWN_SOURCE_LABEL, check_import_manifest
from app.models.facility import Facility, FacilityCapability

ALLOWED_FACILITY_TYPES = {"PHC", "CHC", "taluk", "district", "private", "medical_college"}
ALLOWED_FACILITY_CLASSES = {
    "medical_college",
    "multispeciality_hospital",
    "general_hospital",
    "nursing_home",
    "chc",
    "phc",
    "clinic",
}
ALLOWED_CONFIDENCE_TIERS = {"verified", "listed", "mapped"}
ALLOWED_CAPABILITIES = {
    "emergency",
    "trauma",
    "maternity",
    "cemonc",
    "paediatric",
    "icu",
    "dialysis",
    "blood_bank",
    "ambulance",
    "cardiology",
    "neurology",
    "respiratory",
    "toxicology",
    "surgery",
    "general_medicine",
    "opd_clinic",
}

TYPE_TO_CLASS_DEFAULT: dict[str, str] = {
    "medical_college": "medical_college",
    "district": "general_hospital",
    "taluk": "general_hospital",
    "CHC": "chc",
    "PHC": "phc",
    "private": "multispeciality_hospital",
}

DEFAULT_DISTRICTS_CSV = Path(__file__).resolve().parent / "seed" / "facilities_districts.csv"
DEFAULT_TEMPLATE_CSV = DEFAULT_DISTRICTS_CSV


def _slugify(value: str) -> str:
    """Convert a facility name + district into a URL-safe slug prefix."""
    cleaned = re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")
    return cleaned[:64]


def _facility_code(row: "FacilityCSVRow") -> str:
    """Build a deterministic <=64-char unique code disambiguating branches by coordinates."""
    prefix = _slugify(f"{row.district}_{row.name}")[:53]
    digest = hashlib.sha1(
        f"{row.district.strip().lower()}|{row.name.strip().lower()}|{row.lat:.5f}|{row.lon:.5f}".encode(
            "utf-8"
        )
    ).hexdigest()[:10]
    return f"{prefix}_{digest}" if prefix else digest


def _parse_semicolon_list(raw: str) -> list[str]:
    """Parse a semicolon-separated string into trimmed, deduplicated items."""
    items: list[str] = []
    for part in raw.split(";"):
        token = part.strip()
        if token and token not in items:
            items.append(token)
    return items


def _parse_utc_dt(value: object) -> datetime:
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Datetime value is empty")
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    elif isinstance(value, datetime):
        dt = value
    else:
        raise ValueError("Invalid datetime value")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_strict_tier(
    *,
    requested_tier: str | None,
    verified_by: str | None,
    verified_at: datetime | None,
    now: datetime | None = None,
) -> Literal["verified", "listed", "mapped"]:
    """Enforce verified (only with verified_by and verified_at <= 90 days), listed, or mapped."""
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    if verified_by and verified_by.strip() and verified_at is not None:
        vat = verified_at if verified_at.tzinfo else verified_at.replace(tzinfo=timezone.utc)
        if (ref - vat.astimezone(timezone.utc)) <= timedelta(days=90):
            return "verified"
    if requested_tier == "listed":
        return "listed"
    return "mapped"


class FacilityCSVRow(BaseModel):
    """Pydantic v2 schema enforcing sources, tier, class, last_verified, and capabilities."""

    name: str = Field(min_length=1, max_length=160)
    type: Literal["PHC", "CHC", "taluk", "district", "private", "medical_college"]
    facility_class: Literal[
        "medical_college",
        "multispeciality_hospital",
        "general_hospital",
        "nursing_home",
        "chc",
        "phc",
        "clinic",
    ] | None = None
    confidence_tier: Literal["verified", "listed", "mapped"] | None = None
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    district: str = Field(min_length=1, max_length=64)
    address: str = ""
    pincode: str = ""
    phone: str = ""
    open_24x7: bool
    is_major: bool = False
    capabilities: list[str] = Field(default_factory=list)
    schemes_accepted: list[str] = Field(default_factory=list)
    sources_json: list[dict[str, str]] = Field(default_factory=list)
    source_url: str = ""
    verified_by: str | None = None
    verified_at: datetime | None = None
    last_verified: datetime

    @field_validator("facility_class", mode="before")
    @classmethod
    def _val_facility_class(cls, value: object) -> object:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return str(value).strip().lower()

    @field_validator("confidence_tier", mode="before")
    @classmethod
    def _val_confidence_tier(cls, value: object) -> object:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return str(value).strip().lower()

    @field_validator("verified_by", mode="before")
    @classmethod
    def _val_verified_by(cls, value: object) -> str | None:
        if value is None:
            return None
        s = str(value).strip()
        return s or None

    @field_validator("verified_at", mode="before")
    @classmethod
    def _val_verified_at(cls, value: object) -> datetime | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return _parse_utc_dt(value)

    @field_validator("last_verified", mode="before")
    @classmethod
    def _validate_last_verified(cls, value: object) -> datetime:
        try:
            return _parse_utc_dt(value)
        except ValueError as exc:
            raise ValueError("last_verified is required") from exc

    @field_validator("capabilities", mode="before")
    @classmethod
    def _validate_capabilities(cls, value: object) -> list[str]:
        caps = _parse_semicolon_list(value) if isinstance(value, str) else list(value or [])  # type: ignore[arg-type]
        unknown = [c for c in caps if c not in ALLOWED_CAPABILITIES]
        if unknown:
            raise ValueError(f"Unsupported facility capabilities: {unknown}")
        return caps

    @field_validator("schemes_accepted", mode="before")
    @classmethod
    def _validate_schemes(cls, value: object) -> list[str]:
        if isinstance(value, str):
            return _parse_semicolon_list(value)
        return list(value or [])  # type: ignore[arg-type]

    @field_validator("sources_json", mode="before")
    @classmethod
    def _validate_sources(cls, value: object) -> list[dict[str, str]]:
        if value is None or (isinstance(value, str) and not value.strip()):
            return []
        parsed: Any = json.loads(value) if isinstance(value, str) else value
        if not isinstance(parsed, list):
            raise ValueError("sources_json must be a JSON array")
        out: list[dict[str, str]] = []
        for entry in parsed:
            if not isinstance(entry, dict):
                raise ValueError("Each source entry must be a JSON object")
            name = str(entry.get("name") or "").strip()
            url = str(entry.get("url") or "").strip()
            retrieved = str(entry.get("retrieved_at") or "").strip()
            if not name or not url or not retrieved:
                raise ValueError("Each source must contain non-empty name, url, and retrieved_at")
            out.append({"name": name, "url": url, "retrieved_at": retrieved})
        return out

    @model_validator(mode="after")
    def _finalize_sources_and_defaults(self) -> "FacilityCSVRow":
        if not self.sources_json:
            cleaned_url = self.source_url.strip()
            if not cleaned_url:
                raise ValueError("Facility row missing required source_url / sources_json")
            self.sources_json = [
                {
                    "name": "Primary Source",
                    "url": cleaned_url,
                    "retrieved_at": self.last_verified.isoformat(),
                }
            ]
        elif not self.source_url.strip():
            self.source_url = self.sources_json[0]["url"]

        if self.facility_class is None:
            self.facility_class = TYPE_TO_CLASS_DEFAULT.get(self.type, "clinic")  # type: ignore[assignment]

        self.confidence_tier = compute_strict_tier(
            requested_tier=self.confidence_tier,
            verified_by=self.verified_by,
            verified_at=self.verified_at,
        )

        canonical = normalise_district(self.district)
        if canonical is None:
            raise ValueError(f"Unmapped Tamil Nadu district: '{self.district}'")
        self.district = canonical

        if not is_within_tamil_nadu(self.lat, self.lon):
            raise ValueError(
                f"Facility '{self.name}' coordinates ({self.lat}, {self.lon}) are outside Tamil Nadu"
            )
        return self


@dataclass(frozen=True, slots=True)
class ImportSummary:
    """Summary counts from importing a facility CSV file."""

    created: int
    updated: int
    total_rows: int


def parse_facility_csv(csv_path: Path) -> list[FacilityCSVRow]:
    """Read and validate every row in a facilities CSV, rejecting missing source metadata."""
    rows: list[FacilityCSVRow] = []
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError(f"CSV file '{csv_path}' is empty")
        for idx, raw_row in enumerate(reader, start=2):
            try:
                rows.append(FacilityCSVRow.model_validate(raw_row))
            except Exception as exc:
                raise ValueError(f"Invalid facility row at line {idx} in {csv_path}: {exc}") from exc
    return rows


def import_facilities_csv(
    db: Session,
    csv_path: Path = DEFAULT_DISTRICTS_CSV,
    *,
    allow_unknown_source: bool = False,
    manifest_path: Path | None = None,
) -> ImportSummary:
    """Validate and upsert facilities and their capabilities into the database."""
    manifest_res = check_import_manifest(
        csv_path,
        allow_unknown_source=allow_unknown_source,
        manifest_path=manifest_path,
    )
    validated_rows = parse_facility_csv(csv_path)
    if manifest_res.use_unknown_source_label:
        for row in validated_rows:
            row.source_url = UNKNOWN_SOURCE_LABEL
            row.sources_json = [
                {
                    "name": UNKNOWN_SOURCE_LABEL,
                    "url": UNKNOWN_SOURCE_LABEL,
                    "retrieved_at": row.last_verified.isoformat(),
                }
            ]
    created = 0
    updated = 0

    for row in validated_rows:
        code = _facility_code(row)
        existing = db.execute(select(Facility).where(Facility.code == code)).scalar_one_or_none()
        resolved_tier = row.confidence_tier or "mapped"
        resolved_class = row.facility_class or "clinic"

        if existing is None:
            facility = Facility(
                code=code,
                name=row.name.strip(),
                facility_type=row.type,
                facility_class=resolved_class,
                confidence_tier=resolved_tier,
                district=row.district.strip(),
                address=row.address.strip() or None,
                pincode=row.pincode.strip() or None,
                phone=row.phone.strip() or None,
                lat=row.lat,
                lon=row.lon,
                is_24x7=row.open_24x7,
                is_major=(
                    row.is_major
                    or resolved_class in {"medical_college", "multispeciality_hospital"}
                    or row.type == "district"
                ),
                accepts_108=row.open_24x7,
                schemes_supported_json=row.schemes_accepted,
                sources_json=row.sources_json,
                source_url=row.source_url,
                verified_by=row.verified_by,
                verified_at=row.verified_at,
                last_verified=row.last_verified,
            )
            db.add(facility)
            db.flush()
            created += 1
        else:
            facility = existing
            facility.name = row.name.strip()
            facility.facility_type = row.type
            facility.facility_class = resolved_class
            facility.confidence_tier = resolved_tier
            facility.district = row.district.strip()
            facility.address = row.address.strip() or None
            facility.pincode = row.pincode.strip() or None
            facility.phone = row.phone.strip() or None
            facility.lat = row.lat
            facility.lon = row.lon
            facility.is_24x7 = row.open_24x7
            facility.is_major = (
                row.is_major
                or resolved_class in {"medical_college", "multispeciality_hospital"}
                or row.type == "district"
            )
            facility.accepts_108 = row.open_24x7
            facility.schemes_supported_json = row.schemes_accepted
            facility.sources_json = row.sources_json
            facility.source_url = row.source_url
            facility.verified_by = row.verified_by
            facility.verified_at = row.verified_at
            facility.last_verified = row.last_verified
            db.execute(
                delete(FacilityCapability).where(FacilityCapability.facility_id == facility.id)
            )
            updated += 1

        for cap in row.capabilities:
            db.add(
                FacilityCapability(
                    facility_id=facility.id,
                    capability_code=cap,
                    available=True,
                    last_verified=row.last_verified,
                )
            )

    db.commit()
    return ImportSummary(created=created, updated=updated, total_rows=len(validated_rows))


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint to import a facilities CSV file into the configured database."""
    parser = argparse.ArgumentParser(description="Import validated facilities CSV")
    parser.add_argument(
        "csv_path",
        nargs="?",
        default=str(DEFAULT_DISTRICTS_CSV),
        help="Path to facilities CSV (defaults to facilities_districts.csv)",
    )
    parser.add_argument(
        "--allow-unknown-source",
        action="store_true",
        help="Allow importing from data/imports/ with unfilled MANIFEST.yaml (labels rows 'Source unknown')",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as db:
            summary = import_facilities_csv(
                db,
                Path(args.csv_path),
                allow_unknown_source=args.allow_unknown_source,
            )
            print(
                f"Imported {summary.total_rows} rows (created={summary.created}, updated={summary.updated})"
            )
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
