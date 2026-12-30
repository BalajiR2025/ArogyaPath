"""Facility normalization, 100 m deduplication, uncertain review queue, and strict tiers."""

from dataclasses import dataclass
from datetime import datetime, timezone
import re

from pydantic import BaseModel, Field

from app.facilities.recommender import haversine_km
from scripts.collect_facilities.schema import (
    ConfidenceTier,
    FacilityClass,
    RawFacilityCandidate,
    SourceRecord,
    assign_confidence_tier,
)

STOP_TOKENS = frozenset(
    {
        "hospital",
        "hospitals",
        "clinic",
        "clinics",
        "centre",
        "center",
        "medical",
        "healthcare",
        "health",
        "multispeciality",
        "multispecialty",
        "nursing",
        "home",
        "govt",
        "government",
        "pvt",
        "ltd",
        "private",
        "dr",
        "sri",
        "shri",
        "and",
        "the",
    }
)

CLASS_PRIORITY: dict[FacilityClass, int] = {
    "medical_college": 6,
    "multispeciality_hospital": 5,
    "general_hospital": 4,
    "chc": 3,
    "nursing_home": 2,
    "phc": 1,
    "clinic": 0,
}


def normalize_name(name: str) -> str:
    """Normalize a facility name into significant lowercase alphanumeric tokens."""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", name.lower())
    tokens = [tok for tok in cleaned.split() if tok and tok not in STOP_TOKENS]
    return " ".join(tokens) if tokens else re.sub(r"[^a-z0-9]", "", name.lower())


def normalize_address(address: str) -> str:
    """Normalize address text for matching."""
    return " ".join(re.sub(r"[^a-z0-9\s]", " ", address.lower()).split())


def token_similarity(a: str, b: str) -> float:
    """Jaccard similarity over normalized token sets."""
    ta = set(a.split())
    tb = set(b.split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


class MergedFacility(BaseModel):
    """Deduplicated canonical facility row ready for CSV export and quality reporting."""

    name: str
    facility_class: FacilityClass
    facility_type: str
    confidence_tier: ConfidenceTier
    district: str
    address: str
    pincode: str
    phone: str
    lat: float
    lon: float
    open_24x7: bool
    is_major: bool = False
    capabilities: list[str]
    schemes_accepted: list[str]
    sources: list[SourceRecord]
    verified_by: str | None = None
    verified_at: datetime | None = None
    last_verified: datetime
    official_list_named_speciality: bool = False


@dataclass(frozen=True, slots=True)
class UncertainDuplicatePair:
    """Borderline candidate pair deferred to human review rather than auto-merged."""

    name_a: str
    name_b: str
    district: str
    distance_m: float
    name_similarity: float
    reason: str


@dataclass(frozen=True, slots=True)
class DedupeResult:
    """Output of merge_and_dedupe_facilities."""

    merged: list[MergedFacility]
    merged_duplicate_count: int
    uncertain_pairs: list[UncertainDuplicatePair]


def _should_merge_or_flag(
    existing: MergedFacility, cand: RawFacilityCandidate
) -> tuple[str, float, float]:
    """Return ('merge'|'uncertain'|'distinct', distance_m, name_sim)."""
    dist_km = haversine_km(existing.lat, existing.lon, cand.lat, cand.lon)
    dist_m = dist_km * 1000.0
    na = normalize_name(existing.name)
    nb = normalize_name(cand.name)
    sim = 1.0 if na == nb else token_similarity(na, nb)
    addr_match = bool(
        existing.address
        and cand.address
        and token_similarity(normalize_address(existing.address), normalize_address(cand.address))
        >= 0.6
    )

    if dist_m <= 100.0 and (sim >= 0.6 or addr_match):
        return "merge", dist_m, sim
    if dist_m <= 100.0 and sim >= 0.25:
        return "uncertain", dist_m, sim
    if dist_m <= 300.0 and sim >= 0.85 and existing.district == cand.district:
        return "uncertain", dist_m, sim
    return "distinct", dist_m, sim


def merge_and_dedupe_facilities(
    candidates: list[RawFacilityCandidate],
    *,
    now: datetime | None = None,
) -> DedupeResult:
    """Merge duplicates within 100 m (matching normalized name/address) and flag uncertain pairs."""
    ref_now = now or datetime.now(timezone.utc)
    merged: list[MergedFacility] = []
    by_district: dict[str, list[int]] = {}
    uncertain: list[UncertainDuplicatePair] = []
    merged_count = 0

    for cand in candidates:
        matched_idx: int | None = None
        for idx in by_district.get(cand.district, ()):
            existing = merged[idx]
            decision, dist_m, sim = _should_merge_or_flag(existing, cand)
            if decision == "merge":
                matched_idx = idx
                break
            if decision == "uncertain":
                uncertain.append(
                    UncertainDuplicatePair(
                        name_a=existing.name,
                        name_b=cand.name,
                        district=cand.district,
                        distance_m=round(dist_m, 1),
                        name_similarity=round(sim, 3),
                        reason="Close proximity with partial name/address overlap",
                    )
                )

        if matched_idx is None:
            tier = assign_confidence_tier(
                verified_by=cand.verified_by,
                verified_at=cand.verified_at,
                official_list_named_speciality=cand.official_list_named_speciality,
                now=ref_now,
            )
            new_idx = len(merged)
            merged.append(
                MergedFacility(
                    name=cand.name,
                    facility_class=cand.facility_class,
                    facility_type=cand.facility_type,
                    confidence_tier=tier,
                    district=cand.district,
                    address=cand.address,
                    pincode=cand.pincode,
                    phone=cand.phone,
                    lat=cand.lat,
                    lon=cand.lon,
                    open_24x7=cand.open_24x7,
                    is_major=(
                        cand.is_major
                        or cand.facility_class in {"medical_college", "multispeciality_hospital"}
                        or cand.facility_type == "district"
                    ),
                    capabilities=sorted(set(cand.capabilities)),
                    schemes_accepted=sorted(set(cand.schemes_accepted)),
                    sources=list(cand.sources),
                    verified_by=cand.verified_by,
                    verified_at=cand.verified_at,
                    last_verified=cand.last_verified,
                    official_list_named_speciality=cand.official_list_named_speciality,
                )
            )
            by_district.setdefault(cand.district, []).append(new_idx)
            continue

        merged_count += 1
        cur = merged[matched_idx]
        if CLASS_PRIORITY[cand.facility_class] > CLASS_PRIORITY[cur.facility_class]:
            cur.facility_class = cand.facility_class
            cur.facility_type = cand.facility_type
        cur.is_major = (
            cur.is_major
            or cand.is_major
            or cur.facility_class in {"medical_college", "multispeciality_hospital"}
            or cur.facility_type == "district"
        )
        if not cur.address and cand.address:
            cur.address = cand.address
        if not cur.pincode and cand.pincode:
            cur.pincode = cand.pincode
        if not cur.phone and cand.phone:
            cur.phone = cand.phone
        # Set open_24x7 only if an authoritative source explicitly asserts it
        cur.open_24x7 = cur.open_24x7 or cand.open_24x7
        cur.capabilities = sorted(set(cur.capabilities) | set(cand.capabilities))
        cur.schemes_accepted = sorted(set(cur.schemes_accepted) | set(cand.schemes_accepted))
        seen_urls = {(s.name, s.url) for s in cur.sources}
        for s in cand.sources:
            if (s.name, s.url) not in seen_urls:
                cur.sources.append(s)
                seen_urls.add((s.name, s.url))
        if cand.verified_by and cand.verified_at:
            if cur.verified_at is None or cand.verified_at > cur.verified_at:
                cur.verified_by = cand.verified_by
                cur.verified_at = cand.verified_at
        cur.official_list_named_speciality = (
            cur.official_list_named_speciality or cand.official_list_named_speciality
        )
        if cand.last_verified > cur.last_verified:
            cur.last_verified = cand.last_verified
        cur.confidence_tier = assign_confidence_tier(
            verified_by=cur.verified_by,
            verified_at=cur.verified_at,
            official_list_named_speciality=cur.official_list_named_speciality,
            now=ref_now,
        )

    return DedupeResult(
        merged=merged,
        merged_duplicate_count=merged_count,
        uncertain_pairs=uncertain,
    )
