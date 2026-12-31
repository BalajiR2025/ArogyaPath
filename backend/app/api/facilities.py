"""Facility recommendation, directory filter, lookup, and sub-300ms emergency nearest endpoints."""

import time

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.facilities.districts import normalise_district
from app.facilities.index import FacilityIndex
from app.facilities.need_mapper import FacilityNeed
from app.facilities.recommender import (
    TIER_PRIORITY,
    RecommendationResponse,
    is_last_verified_stale,
    recommend_facilities,
)
from app.models.facility import Facility, FacilityCapability
from app.schemas.facility import (
    EmergencyNearestResponse,
    FacilityDetailResponse,
    FacilityDirectoryResponse,
)
from app.triage.schemas import TriageLevel

router = APIRouter(tags=["facilities"])


def _get_index(request: Request) -> FacilityIndex:
    """Return the app's in-memory FacilityIndex."""
    index: FacilityIndex | None = getattr(request.app.state, "facility_index", None)
    if index is None:
        index = FacilityIndex()
        request.app.state.facility_index = index
    return index


@router.get("/facilities/recommend", response_model=RecommendationResponse)
def recommend_facilities_endpoint(
    request: Request,
    level: TriageLevel = Query(default=TriageLevel.AMBER),
    need: FacilityNeed = Query(default="general"),
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
    scheme: str | None = Query(default=None),
    limit: int = Query(default=5, ge=1, le=10),
    db: Session = Depends(get_db),
) -> RecommendationResponse:
    """Filter facilities by tier (RED: verified/listed), capability, & 24x7; mapped appear below."""
    settings: Settings = request.app.state.settings
    index = _get_index(request)
    records = index.all_records()
    if not records:
        index.refresh_from_db(db)
        records = index.all_records()

    return recommend_facilities(
        records,
        level=level,
        need=need,
        lat=lat,
        lon=lon,
        scheme=scheme,
        road_factor=settings.facility_road_factor,
        avg_speed_kmph=settings.facility_average_speed_kmph,
        osrm_url=settings.osrm_url,
        max_radius_km=settings.facility_max_radius_km,
        stale_days=settings.facility_stale_days,
        limit=limit,
    )


@router.get("/facilities/districts", response_model=list[str])
def list_configured_districts(request: Request) -> list[str]:
    """Return the configured target districts for the directory filter."""
    settings: Settings = request.app.state.settings
    return list(settings.facility_districts)


@router.get("/facilities/directory", response_model=FacilityDirectoryResponse)
def list_directory_facilities(
    request: Request,
    district: str | None = Query(default=None),
    facility_class: str | None = Query(default=None),
    speciality: str | None = Query(default=None),
    scheme: str | None = Query(default=None),
    is_24x7: bool | None = Query(default=None),
    is_major: bool | None = Query(default=None),
    confidence_tier: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> FacilityDirectoryResponse:
    """Filter facilities for Find Hospitals (district, class, speciality, scheme, 24x7, major, tier)."""
    settings: Settings = request.app.state.settings
    index = _get_index(request)
    records = index.all_records()
    if not records:
        index.refresh_from_db(db)
        records = index.all_records()

    norm_district = (normalise_district(district) or district.strip()) if district else None
    matched = []
    for rec in records:
        if norm_district and rec.district.lower() != norm_district.lower():
            continue
        if facility_class and rec.facility_class.lower() != facility_class.strip().lower():
            continue
        if speciality and speciality.strip().lower() not in rec.capabilities:
            continue
        if scheme and scheme.strip().upper() not in {s.upper() for s in rec.schemes_accepted}:
            continue
        if is_24x7 is not None and rec.is_24x7 is not is_24x7:
            continue
        if is_major is not None and rec.is_major is not is_major:
            continue
        if confidence_tier and rec.confidence_tier.lower() != confidence_tier.strip().lower():
            continue
        matched.append(rec)

    matched.sort(key=lambda r: (TIER_PRIORITY.get(r.confidence_tier, 2), not r.is_major, r.district, r.name))
    page_items = matched[offset : offset + limit]
    return FacilityDirectoryResponse(
        total=len(matched),
        facilities=[
            FacilityDetailResponse(
                id=rec.id,
                code=rec.code,
                name=rec.name,
                facility_type=rec.facility_type,
                facility_class=rec.facility_class,
                confidence_tier=rec.confidence_tier,
                district=rec.district,
                address=rec.address,
                pincode=rec.pincode,
                phone=rec.phone,
                lat=rec.lat,
                lon=rec.lon,
                is_24x7=rec.is_24x7,
                is_major=rec.is_major,
                accepts_108=rec.accepts_108,
                capabilities=sorted(rec.capabilities),
                schemes_accepted=sorted(rec.schemes_accepted),
                sources=list(rec.sources),
                source_url=rec.source_url,
                verified_by=rec.verified_by,
                verified_at=rec.verified_at,
                last_verified=rec.last_verified,
                is_stale=is_last_verified_stale(
                    rec.last_verified, stale_days=settings.facility_stale_days
                ),
            )
            for rec in page_items
        ],
    )


@router.get("/facilities/{facility_id}", response_model=FacilityDetailResponse)
def get_facility_detail(
    facility_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> FacilityDetailResponse:
    """Return full details, provenance sources, tier, and staleness status for a facility."""
    settings: Settings = request.app.state.settings
    facility = db.get(Facility, facility_id)
    if facility is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Facility not found")

    caps = db.execute(
        select(FacilityCapability.capability_code).where(
            FacilityCapability.facility_id == facility.id,
            FacilityCapability.available.is_(True),
        )
    ).scalars().all()

    return FacilityDetailResponse(
        id=facility.id,
        code=facility.code,
        name=facility.name,
        facility_type=facility.facility_type,
        facility_class=facility.facility_class,
        confidence_tier=facility.confidence_tier,
        district=facility.district,
        address=facility.address,
        pincode=facility.pincode,
        phone=facility.phone,
        lat=facility.lat,
        lon=facility.lon,
        is_24x7=facility.is_24x7,
        is_major=facility.is_major,
        accepts_108=facility.accepts_108,
        capabilities=sorted(caps),
        schemes_accepted=sorted(facility.schemes_supported_json or []),
        sources=list(facility.sources_json or []),
        source_url=facility.source_url,
        verified_by=facility.verified_by,
        verified_at=facility.verified_at,
        last_verified=facility.last_verified,
        is_stale=is_last_verified_stale(
            facility.last_verified, stale_days=settings.facility_stale_days
        ),
    )


@router.get("/emergency/nearest", response_model=EmergencyNearestResponse)
def get_emergency_nearest(
    request: Request,
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
    need: FacilityNeed = Query(default="general"),
    limit: int = Query(default=5, ge=1, le=10),
) -> EmergencyNearestResponse:
    """Return nearest 24x7 emergency-capable facilities from the in-memory index (<300 ms)."""
    start = time.perf_counter()
    settings: Settings = request.app.state.settings
    index = _get_index(request)

    candidates = index.nearby_candidates(
        lat, lon, max_radius_km=settings.facility_max_radius_km
    )
    rec_response = recommend_facilities(
        candidates,
        level=TriageLevel.RED,
        need=need,
        lat=lat,
        lon=lon,
        road_factor=settings.facility_road_factor,
        avg_speed_kmph=settings.facility_average_speed_kmph,
        osrm_url="",  # Never block emergency mode on external routing HTTP calls
        max_radius_km=settings.facility_max_radius_km,
        stale_days=settings.facility_stale_days,
        limit=limit,
    )
    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
    return EmergencyNearestResponse(
        level=TriageLevel.RED,
        need=need,
        fallback_used=rec_response.fallback_used,
        fallback_message=rec_response.fallback_message,
        elapsed_ms=elapsed_ms,
        recommendations=rec_response.recommendations,
        mapped_call_to_confirm=rec_response.mapped_call_to_confirm,
    )
