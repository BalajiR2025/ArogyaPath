"""Deterministic facility filtering, RED tier gating, distance/OSRM ranking, and nearest_first baseline."""

from datetime import datetime, timedelta, timezone
import math
from typing import Literal

import httpx
from pydantic import BaseModel, Field

from app.facilities.index import FacilityRecord
from app.facilities.need_mapper import FacilityNeed, capabilities_for_need
from app.triage.schemas import TriageLevel

EARTH_RADIUS_KM = 6371.0
DEFAULT_ROAD_FACTOR = 1.35
DEFAULT_SPEED_KMPH = 35.0
DEFAULT_MAX_RADIUS_KM = 60.0
DEFAULT_STALE_DAYS = 90

TIER_PRIORITY: dict[str, int] = {"verified": 0, "listed": 1, "mapped": 2}


class FacilityRecommendation(BaseModel):
    """Ranked facility recommendation returned to callers."""

    id: str
    code: str
    name: str
    facility_type: str
    facility_class: str = "clinic"
    confidence_tier: str = "listed"
    district: str
    address: str | None = None
    pincode: str | None = None
    phone: str | None = None
    lat: float
    lon: float
    is_24x7: bool
    is_major: bool = False
    distance_km: float
    estimated_minutes: float
    travel_time_estimated: bool = True
    travel_time_source: Literal["osrm", "estimated"] = "estimated"
    capabilities: list[str]
    schemes_accepted: list[str]
    scheme_matched: bool = False
    sources: list[dict[str, str]] = Field(default_factory=list)
    source_url: str | None = None
    verified_by: str | None = None
    verified_at: datetime | None = None
    last_verified: datetime
    is_stale: bool = False
    call_to_confirm: bool = False
    hospital_reported_note: str | None = None
    hospital_reported_at: datetime | None = None
    capability_matched: bool = True
    reason: str


class RecommendationResponse(BaseModel):
    """Facility recommendation bundle with fallback indicator and mapped call-to-confirm list."""

    level: TriageLevel
    need: FacilityNeed
    required_capabilities: list[str]
    fallback_used: bool = False
    fallback_message: str | None = None
    recommendations: list[FacilityRecommendation] = Field(default_factory=list)
    mapped_call_to_confirm: list[FacilityRecommendation] = Field(default_factory=list)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in kilometers between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_KM * c


def is_last_verified_stale(
    last_verified: datetime,
    *,
    stale_days: int = DEFAULT_STALE_DAYS,
    now: datetime | None = None,
) -> bool:
    """Return True when last_verified is older than stale_days."""
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    verified_utc = (
        last_verified.replace(tzinfo=timezone.utc)
        if last_verified.tzinfo is None
        else last_verified.astimezone(timezone.utc)
    )
    return (ref_now - verified_utc) > timedelta(days=stale_days)


def _query_osrm_route(
    *,
    osrm_url: str,
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    timeout: float = 1.5,
) -> tuple[float, float] | None:
    """Query OSRM driving route for (distance_km, duration_minutes), or None on error."""
    base = osrm_url.strip().rstrip("/")
    if not base:
        return None
    url = f"{base}/route/v1/driving/{from_lon},{from_lat};{to_lon},{to_lat}?overview=false"
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url)
        if resp.status_code >= 400:
            return None
        data = resp.json()
        route = data["routes"][0]
        return round(float(route["distance"]) / 1000.0, 2), round(
            float(route["duration"]) / 60.0, 1
        )
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return None


def estimate_travel_details(
    *,
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    road_factor: float = DEFAULT_ROAD_FACTOR,
    avg_speed_kmph: float = DEFAULT_SPEED_KMPH,
    osrm_url: str = "",
) -> tuple[float, float, float, bool]:
    """Return (straight_km, road_km, minutes, is_estimated) using OSRM if configured, else road factor."""
    straight_km = haversine_km(from_lat, from_lon, to_lat, to_lon)
    if osrm_url.strip():
        osrm_result = _query_osrm_route(
            osrm_url=osrm_url,
            from_lat=from_lat,
            from_lon=from_lon,
            to_lat=to_lat,
            to_lon=to_lon,
        )
        if osrm_result is not None:
            return straight_km, round(osrm_result[0], 2), round(osrm_result[1], 1), False

    road_km = round(straight_km * road_factor, 2)
    minutes = round((road_km / avg_speed_kmph) * 60.0, 1)
    return straight_km, road_km, minutes, True


def estimate_travel(
    *,
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    road_factor: float = DEFAULT_ROAD_FACTOR,
    avg_speed_kmph: float = DEFAULT_SPEED_KMPH,
    osrm_url: str = "",
) -> tuple[float, float, float]:
    """Return (straight_km, road_km, estimated_minutes) using OSRM only if configured."""
    straight_km, road_km, minutes, _ = estimate_travel_details(
        from_lat=from_lat,
        from_lon=from_lon,
        to_lat=to_lat,
        to_lon=to_lon,
        road_factor=road_factor,
        avg_speed_kmph=avg_speed_kmph,
        osrm_url=osrm_url,
    )
    return straight_km, road_km, minutes


def _to_recommendation(
    record: FacilityRecord,
    *,
    road_km: float,
    minutes: float,
    scheme_matched: bool,
    capability_matched: bool,
    is_stale: bool,
    reason: str,
    call_to_confirm: bool = False,
    travel_time_estimated: bool = True,
) -> FacilityRecommendation:
    return FacilityRecommendation(
        id=record.id,
        code=record.code,
        name=record.name,
        facility_type=record.facility_type,
        facility_class=record.facility_class,
        confidence_tier=record.confidence_tier,
        travel_time_estimated=travel_time_estimated,
        travel_time_source="estimated" if travel_time_estimated else "osrm",
        district=record.district,
        address=record.address,
        pincode=record.pincode,
        phone=record.phone,
        lat=record.lat,
        lon=record.lon,
        is_24x7=record.is_24x7,
        distance_km=road_km,
        estimated_minutes=minutes,
        capabilities=sorted(record.capabilities),
        schemes_accepted=sorted(record.schemes_accepted),
        scheme_matched=scheme_matched,
        sources=list(record.sources),
        source_url=record.source_url,
        verified_by=record.verified_by,
        verified_at=record.verified_at,
        last_verified=record.last_verified,
        is_stale=is_stale,
        call_to_confirm=call_to_confirm,
        hospital_reported_note=record.hospital_note,
        hospital_reported_at=record.hospital_reported_at,
        capability_matched=capability_matched,
        reason=reason,
    )


def recommend_facilities(
    records: list[FacilityRecord] | tuple[FacilityRecord, ...],
    *,
    level: TriageLevel,
    need: FacilityNeed,
    lat: float,
    lon: float,
    scheme: str | None = None,
    required_capabilities: list[str] | None = None,
    road_factor: float = DEFAULT_ROAD_FACTOR,
    avg_speed_kmph: float = DEFAULT_SPEED_KMPH,
    osrm_url: str = "",
    max_radius_km: float = DEFAULT_MAX_RADIUS_KM,
    stale_days: int = DEFAULT_STALE_DAYS,
    limit: int = 5,
    now: datetime | None = None,
) -> RecommendationResponse:
    """Filter by tier (RED: verified/listed only) & capability & 24x7; mapped appear as Call to confirm."""
    req_caps = list(
        required_capabilities if required_capabilities is not None else capabilities_for_need(need)
    )
    req_caps_set = set(req_caps)
    target_scheme = scheme.strip().upper() if scheme and scheme.strip() else None

    qualified_candidates: list[tuple[float, int, int, float, FacilityRecord, float, float, bool]] = []
    mapped_candidates: list[tuple[float, FacilityRecord, float, float, bool]] = []

    for rec in records:
        straight_km = haversine_km(lat, lon, rec.lat, rec.lon)
        if straight_km > max_radius_km:
            continue

        # RED excludes mapped-only facilities from primary recommendations; put matching/emergency mapped below
        if level == TriageLevel.RED and rec.confidence_tier == "mapped":
            if (
                req_caps_set.issubset(rec.capabilities)
                or "emergency" in rec.capabilities
                or rec.facility_class in {"medical_college", "multispeciality_hospital", "general_hospital", "chc"}
            ):
                _, road_km, minutes, is_est = estimate_travel_details(
                    from_lat=lat,
                    from_lon=lon,
                    to_lat=rec.lat,
                    to_lon=rec.lon,
                    road_factor=road_factor,
                    avg_speed_kmph=avg_speed_kmph,
                    osrm_url=osrm_url,
                )
                scheme_hit = bool(
                    target_scheme and target_scheme in {s.upper() for s in rec.schemes_accepted}
                )
                mapped_candidates.append((road_km, rec, road_km, minutes, scheme_hit, is_est))
            continue

        if not req_caps_set.issubset(rec.capabilities):
            continue
        if level == TriageLevel.RED and not rec.is_24x7:
            continue

        _, road_km, minutes, is_est = estimate_travel_details(
            from_lat=lat,
            from_lon=lon,
            to_lat=rec.lat,
            to_lon=rec.lon,
            road_factor=road_factor,
            avg_speed_kmph=avg_speed_kmph,
            osrm_url=osrm_url,
        )
        scheme_hit = bool(
            target_scheme and target_scheme in {s.upper() for s in rec.schemes_accepted}
        )
        qualified_candidates.append(
            (
                round(road_km, 2),
                TIER_PRIORITY.get(rec.confidence_tier, 2),
                0 if scheme_hit else 1,
                road_km,
                rec,
                road_km,
                minutes,
                scheme_hit,
                is_est,
            )
        )

    mapped_candidates.sort(key=lambda item: (item[0], item[1].name))
    mapped_items: list[FacilityRecommendation] = []
    for _, rec, road_km, minutes, scheme_hit, is_est in mapped_candidates[:limit]:
        stale = is_last_verified_stale(rec.last_verified, stale_days=stale_days, now=now)
        est_tag = "estimated" if is_est else "OSRM"
        mapped_items.append(
            _to_recommendation(
                rec,
                road_km=road_km,
                minutes=minutes,
                scheme_matched=scheme_hit,
                capability_matched=req_caps_set.issubset(rec.capabilities),
                is_stale=stale,
                call_to_confirm=True,
                travel_time_estimated=is_est,
                reason=f"Call to confirm — mapped facility ({road_km} km, ~{minutes} min {est_tag})",
            )
        )

    if qualified_candidates:
        qualified_candidates.sort(key=lambda item: (item[0], item[1], item[2], item[3], item[4].name))
        items: list[FacilityRecommendation] = []
        for _, _, _, _, rec, road_km, minutes, scheme_hit, is_est in qualified_candidates[:limit]:
            stale = is_last_verified_stale(rec.last_verified, stale_days=stale_days, now=now)
            caps_str = ", ".join(req_caps) if req_caps else "general care"
            est_tag = "estimated" if is_est else "OSRM"
            parts = [f"Matched {caps_str}", f"tier: {rec.confidence_tier}"]
            if level == TriageLevel.RED:
                parts.append("open 24x7")
            if scheme_hit and target_scheme:
                parts.append(f"accepts {target_scheme}")
            parts.append(f"{road_km} km (~{minutes} min {est_tag})")
            if stale:
                parts.append("verification stale")
            items.append(
                _to_recommendation(
                    rec,
                    road_km=road_km,
                    minutes=minutes,
                    scheme_matched=scheme_hit,
                    capability_matched=True,
                    is_stale=stale,
                    call_to_confirm=(rec.confidence_tier == "mapped"),
                    travel_time_estimated=is_est,
                    reason="; ".join(parts),
                )
            )
        return RecommendationResponse(
            level=level,
            need=need,
            required_capabilities=req_caps,
            fallback_used=False,
            recommendations=items,
            mapped_call_to_confirm=mapped_items if level == TriageLevel.RED else [],
        )

    # Fallback: nearest 24x7 emergency facility (verified/listed preferred)
    emergency_candidates: list[tuple[int, float, FacilityRecord, float, float, bool]] = []
    for rec in records:
        if "emergency" not in rec.capabilities:
            continue
        if level == TriageLevel.RED and (not rec.is_24x7 or rec.confidence_tier == "mapped"):
            continue
        _, road_km, minutes = estimate_travel(
            from_lat=lat,
            from_lon=lon,
            to_lat=rec.lat,
            to_lon=rec.lon,
            road_factor=road_factor,
            avg_speed_kmph=avg_speed_kmph,
            osrm_url=osrm_url,
        )
        scheme_hit = bool(
            target_scheme and target_scheme in {s.upper() for s in rec.schemes_accepted}
        )
        emergency_candidates.append(
            (TIER_PRIORITY.get(rec.confidence_tier, 2), road_km, rec, road_km, minutes, scheme_hit)
        )

    emergency_candidates.sort(key=lambda item: (item[0], item[1], item[2].name))
    caps_label = ", ".join(req_caps) if req_caps else "requested"
    fallback_msg = (
        f"Capability ({caps_label}) could not be matched within {max_radius_km:g} km; "
        "showing nearest 24x7 emergency facility."
    )

    fallback_items: list[FacilityRecommendation] = []
    if emergency_candidates:
        _, _, rec, road_km, minutes, scheme_hit = emergency_candidates[0]
        stale = is_last_verified_stale(rec.last_verified, stale_days=stale_days, now=now)
        fallback_items.append(
            _to_recommendation(
                rec,
                road_km=road_km,
                minutes=minutes,
                scheme_matched=scheme_hit,
                capability_matched=False,
                is_stale=stale,
                call_to_confirm=(rec.confidence_tier == "mapped"),
                reason=f"Capability ({caps_label}) could not be matched; nearest 24x7 emergency facility at {road_km} km (~{minutes} min)",
            )
        )

    return RecommendationResponse(
        level=level,
        need=need,
        required_capabilities=req_caps,
        fallback_used=True,
        fallback_message=fallback_msg,
        recommendations=fallback_items,
        mapped_call_to_confirm=mapped_items,
    )


def nearest_first(
    records: list[FacilityRecord] | tuple[FacilityRecord, ...],
    *,
    lat: float,
    lon: float,
    road_factor: float = DEFAULT_ROAD_FACTOR,
    avg_speed_kmph: float = DEFAULT_SPEED_KMPH,
    stale_days: int = DEFAULT_STALE_DAYS,
    limit: int = 5,
    now: datetime | None = None,
) -> list[FacilityRecommendation]:
    """Evaluation baseline: rank facilities strictly by distance without capability or 24x7 filters."""
    scored: list[tuple[float, FacilityRecord, float]] = []
    for rec in records:
        straight_km = haversine_km(lat, lon, rec.lat, rec.lon)
        road_km = round(straight_km * road_factor, 2)
        minutes = round((road_km / avg_speed_kmph) * 60.0, 1)
        scored.append((road_km, rec, minutes))

    scored.sort(key=lambda item: (item[0], item[1].name))
    return [
        _to_recommendation(
            rec,
            road_km=road_km,
            minutes=minutes,
            scheme_matched=False,
            capability_matched=True,
            is_stale=is_last_verified_stale(rec.last_verified, stale_days=stale_days, now=now),
            reason=f"Baseline nearest-first ({road_km} km, ~{minutes} min)",
        )
        for road_km, rec, minutes in scored[:limit]
    ]
