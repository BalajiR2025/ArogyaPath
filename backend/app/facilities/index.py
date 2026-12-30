"""In-memory spatial/attribute index for sub-300ms facility & emergency lookups."""

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from threading import RLock

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.facilities.importer import compute_strict_tier
from app.models.facility import Facility, FacilityCapability


@dataclass(frozen=True, slots=True)
class FacilityRecord:
    """Immutable in-memory representation of a facility, capabilities, tier, and sources."""

    id: str
    code: str
    name: str
    facility_type: str
    district: str
    phone: str | None
    lat: float
    lon: float
    is_24x7: bool
    accepts_108: bool
    capabilities: frozenset[str]
    schemes_accepted: frozenset[str]
    source_url: str | None
    last_verified: datetime
    is_major: bool = False
    facility_class: str = "clinic"
    confidence_tier: str = "listed"
    address: str | None = None
    pincode: str | None = None
    sources: tuple[dict[str, str], ...] = ()
    verified_by: str | None = None
    verified_at: datetime | None = None
    hospital_note: str | None = None
    hospital_reported_at: datetime | None = None


def _normalize_utc(dt: datetime) -> datetime:
    """Ensure datetime is UTC-aware for consistent comparisons."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def load_facility_records(db: Session) -> list[FacilityRecord]:
    """Read all facilities and available capabilities from SQLAlchemy into memory."""
    facilities = db.execute(select(Facility)).scalars().all()
    caps_rows = db.execute(
        select(FacilityCapability).where(FacilityCapability.available.is_(True))
    ).scalars().all()

    caps_by_facility: dict[str, set[str]] = {}
    for cap in caps_rows:
        caps_by_facility.setdefault(cap.facility_id, set()).add(cap.capability_code)

    records: list[FacilityRecord] = []
    for fac in facilities:
        raw_sources = fac.sources_json or (
            [{"name": "Primary Source", "url": fac.source_url, "retrieved_at": _normalize_utc(fac.last_verified).isoformat()}]
            if fac.source_url
            else []
        )
        ver_at = _normalize_utc(fac.verified_at) if fac.verified_at is not None else None
        effective_tier = compute_strict_tier(
            requested_tier=fac.confidence_tier,
            verified_by=fac.verified_by,
            verified_at=ver_at,
        )
        records.append(
            FacilityRecord(
                id=fac.id,
                code=fac.code,
                name=fac.name,
                facility_type=fac.facility_type,
                facility_class=fac.facility_class,
                confidence_tier=effective_tier,
                district=fac.district,
                address=fac.address,
                pincode=fac.pincode,
                phone=fac.phone,
                lat=fac.lat,
                lon=fac.lon,
                is_24x7=fac.is_24x7,
                is_major=(
                    bool(getattr(fac, "is_major", False))
                    or fac.facility_class in {"medical_college", "multispeciality_hospital"}
                    or fac.facility_type == "district"
                ),
                accepts_108=fac.accepts_108,
                capabilities=frozenset(caps_by_facility.get(fac.id, set())),
                schemes_accepted=frozenset(fac.schemes_supported_json or []),
                sources=tuple(raw_sources),
                source_url=fac.source_url,
                verified_by=fac.verified_by,
                verified_at=ver_at,
                last_verified=_normalize_utc(fac.last_verified),
                hospital_note=fac.hospital_note,
                hospital_reported_at=(
                    _normalize_utc(fac.hospital_reported_at)
                    if fac.hospital_reported_at is not None
                    else None
                ),
            )
        )
    return records


GRID_CELL_DEG = 0.25


def _grid_cell(lat: float, lon: float) -> tuple[int, int]:
    return int(math.floor(lat / GRID_CELL_DEG)), int(math.floor(lon / GRID_CELL_DEG))


class FacilityIndex:
    """Thread-safe in-memory spatial grid index for fast /emergency/nearest and recommendations."""

    def __init__(self, records: list[FacilityRecord] | None = None) -> None:
        self._lock = RLock()
        self._records: tuple[FacilityRecord, ...] = ()
        self._by_id: dict[str, FacilityRecord] = {}
        self._grid: dict[tuple[int, int], list[FacilityRecord]] = {}
        self.replace(records or [])

    def replace(self, records: list[FacilityRecord]) -> None:
        """Atomically swap the in-memory facility snapshot and spatial grid."""
        grid: dict[tuple[int, int], list[FacilityRecord]] = {}
        for rec in records:
            grid.setdefault(_grid_cell(rec.lat, rec.lon), []).append(rec)
        with self._lock:
            self._records = tuple(records)
            self._by_id = {r.id: r for r in self._records}
            self._grid = grid

    def refresh_from_db(self, db: Session) -> int:
        """Reload facilities from the database into memory and return count."""
        records = load_facility_records(db)
        self.replace(records)
        return len(records)

    def all_records(self) -> tuple[FacilityRecord, ...]:
        """Return the current immutable tuple of facility records."""
        with self._lock:
            return self._records

    def nearby_candidates(
        self, lat: float, lon: float, *, max_radius_km: float = 60.0
    ) -> tuple[FacilityRecord, ...]:
        """Return facilities within nearby spatial grid cells (falling back to all if sparse)."""
        with self._lock:
            if len(self._records) <= 250:
                return self._records
            cx, cy = _grid_cell(lat, lon)
            steps = max(2, math.ceil(max_radius_km / 24.0))
            found: list[FacilityRecord] = []
            for dx in range(-steps, steps + 1):
                for dy in range(-steps, steps + 1):
                    bucket = self._grid.get((cx + dx, cy + dy))
                    if bucket:
                        found.extend(bucket)
            if len(found) >= 15:
                return tuple(found)
            return self._records

    def get(self, facility_id: str) -> FacilityRecord | None:
        """Look up a single facility by ID in O(1) time."""
        with self._lock:
            return self._by_id.get(facility_id)
