"""OpenStreetMap Overpass collector for hospitals, clinics, and doctors (ODbL attributed)."""

from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any

import httpx

from scripts.collect_facilities.schema import (
    FacilityClass,
    RawFacilityCandidate,
    SourceRecord,
    map_specialities_to_capabilities,
)

OSM_COPYRIGHT_URL = "https://www.openstreetmap.org/copyright"
OSM_SOURCE_NAME = "OpenStreetMap (Overpass API) — © OpenStreetMap contributors"

# (south, west, north, east) approximate bounding boxes covering the 20 northern TN districts.
DISTRICT_BBOXES: dict[str, tuple[float, float, float, float]] = {
    "Chennai": (12.90, 80.14, 13.23, 80.33),
    "Tiruvallur": (12.95, 79.60, 13.56, 80.35),
    "Kancheepuram": (12.60, 79.45, 13.08, 80.10),
    "Chengalpattu": (12.35, 79.72, 12.98, 80.28),
    "Ranipet": (12.78, 79.10, 13.25, 79.65),
    "Vellore": (12.70, 78.65, 13.10, 79.25),
    "Tirupathur": (12.30, 78.38, 12.80, 78.80),
    "Tiruvannamalai": (12.00, 78.65, 12.80, 79.65),
    "Villupuram": (11.80, 79.10, 12.45, 80.02),
    "Kallakurichi": (11.55, 78.65, 12.15, 79.35),
    "Cuddalore": (11.25, 78.90, 11.92, 79.88),
    "Krishnagiri": (12.15, 77.50, 12.90, 78.60),
    "Dharmapuri": (11.80, 77.75, 12.50, 78.65),
    "Salem": (11.35, 77.65, 12.05, 78.85),
    "Namakkal": (11.00, 77.80, 11.60, 78.55),
    "Erode": (11.05, 76.85, 11.85, 77.95),
    "Tiruppur": (10.50, 77.05, 11.40, 77.85),
    "Coimbatore": (10.65, 76.65, 11.45, 77.35),
    "Nilgiris": (11.20, 76.22, 11.72, 77.05),
    "Perambalur": (11.08, 78.65, 11.52, 79.22),
}


def build_overpass_query(bbox: tuple[float, float, float, float], timeout_sec: int = 45) -> str:
    """Build a polite Overpass QL query for hospitals, clinics, and doctors in a bounding box."""
    s, w, n, e = bbox
    return (
        f"[out:json][timeout:{timeout_sec}];\n"
        "(\n"
        f'  nwr["amenity"~"^(hospital|clinic|doctors)$"]({s},{w},{n},{e});\n'
        f'  nwr["healthcare"~"^(hospital|clinic|centre|doctor)$"]({s},{w},{n},{e});\n'
        ");\n"
        "out center tags;"
    )


def _classify_osm_facility(tags: dict[str, str]) -> tuple[FacilityClass, str]:
    amenity = tags.get("amenity", "").strip().lower()
    healthcare = tags.get("healthcare", "").strip().lower()
    fac_tag = tags.get("healthcare:speciality", "").strip().lower()
    if amenity == "hospital" or healthcare == "hospital":
        if "medical_college" in tags.get("operator:type", "").lower():
            return "medical_college", "medical_college"
        if "clinic" in healthcare and amenity != "hospital":
            return "clinic", "private"
        return "general_hospital", "district" if "government" in tags.get("operator:type", "").lower() else "private"
    if amenity in {"clinic", "doctors"} or healthcare in {"clinic", "centre", "doctor"}:
        return "clinic", "private"
    if "multispeciality" in fac_tag:
        return "multispeciality_hospital", "private"
    return "clinic", "private"


def _infer_district_from_tags_or_point(
    tags: dict[str, str], lat: float, lon: float, fallback_district: str
) -> str:
    raw_dist = (tags.get("addr:district") or tags.get("addr:state_district") or "").strip().lower()
    aliases = {
        "chennai": "Chennai",
        "tiruvallur": "Tiruvallur",
        "thiruvallur": "Tiruvallur",
        "kancheepuram": "Kancheepuram",
        "kanchipuram": "Kancheepuram",
        "chengalpattu": "Chengalpattu",
        "chengalpet": "Chengalpattu",
        "ranipet": "Ranipet",
        "vellore": "Vellore",
        "tirupathur": "Tirupathur",
        "thirupathur": "Tirupathur",
        "tiruvannamalai": "Tiruvannamalai",
        "thiruvannamalai": "Tiruvannamalai",
        "villupuram": "Villupuram",
        "viluppuram": "Villupuram",
        "kallakurichi": "Kallakurichi",
        "cuddalore": "Cuddalore",
        "krishnagiri": "Krishnagiri",
        "dharmapuri": "Dharmapuri",
        "salem": "Salem",
        "namakkal": "Namakkal",
        "erode": "Erode",
        "tiruppur": "Tiruppur",
        "tirupur": "Tiruppur",
        "coimbatore": "Coimbatore",
        "nilgiris": "Nilgiris",
        "the nilgiris": "Nilgiris",
        "perambalur": "Perambalur",
    }
    for key, canonical in aliases.items():
        if key in raw_dist:
            return canonical
    if fallback_district in DISTRICT_BBOXES:
        s, w, n, e = DISTRICT_BBOXES[fallback_district]
        if s <= lat <= n and w <= lon <= e:
            return fallback_district
    # Check Chennai tighter bbox first before overlapping Tiruvallur/Chengalpattu edges
    for dist_name, (s, w, n, e) in DISTRICT_BBOXES.items():
        if s <= lat <= n and w <= lon <= e:
            return dist_name
    return fallback_district


def parse_overpass_elements(
    elements: list[dict[str, Any]],
    *,
    fallback_district: str,
    retrieved_at: str,
) -> list[RawFacilityCandidate]:
    """Convert raw Overpass JSON elements into validated RawFacilityCandidate entries."""
    out: list[RawFacilityCandidate] = []
    retrieved_dt = datetime.fromisoformat(retrieved_at.replace("Z", "+00:00"))
    for el in elements:
        tags = el.get("tags") or {}
        name = str(tags.get("name") or tags.get("name:en") or "").strip()
        if not name:
            continue

        lat = el.get("lat") if "lat" in el else (el.get("center") or {}).get("lat")
        lon = el.get("lon") if "lon" in el else (el.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue

        fclass, ftype = _classify_osm_facility(tags)
        opening_hours = str(tags.get("opening_hours") or "").strip()
        is_24x7 = "24/7" in opening_hours

        # Extract capabilities ONLY from explicit structured OSM tags, never from facility name
        raw_specs: list[str] = []
        if str(tags.get("emergency") or "").strip().lower() == "yes":
            raw_specs.append("emergency")
        spec_tag = str(tags.get("healthcare:speciality") or "")
        if spec_tag:
            raw_specs.extend(part.strip() for part in spec_tag.replace(";", ",").split(","))
        if fclass == "clinic" and not raw_specs:
            raw_specs.append("opd_clinic")
        caps = map_specialities_to_capabilities(raw_specs)

        addr_parts = [
            tags.get("addr:housenumber", ""),
            tags.get("addr:street", ""),
            tags.get("addr:suburb", "") or tags.get("addr:city", ""),
        ]
        address = ", ".join(p.strip() for p in addr_parts if p and p.strip())
        if not address:
            address = str(tags.get("addr:full") or "").strip()
        pincode = str(tags.get("addr:postcode") or "").strip()[:12]
        phone = str(tags.get("phone") or tags.get("contact:phone") or "").strip()[:32]
        district = _infer_district_from_tags_or_point(tags, float(lat), float(lon), fallback_district)

        osm_type = str(el.get("type") or "node")
        osm_id = el.get("id")
        osm_url = (
            f"https://www.openstreetmap.org/{osm_type}/{osm_id}"
            if osm_id is not None
            else OSM_COPYRIGHT_URL
        )

        out.append(
            RawFacilityCandidate(
                name=name[:160],
                facility_class=fclass,
                facility_type=ftype,
                district=district,
                address=address,
                pincode=pincode,
                phone=phone,
                lat=float(lat),
                lon=float(lon),
                open_24x7=is_24x7,
                capabilities=caps,
                schemes_accepted=[],
                sources=[
                    SourceRecord(
                        name=OSM_SOURCE_NAME,
                        url=osm_url,
                        retrieved_at=retrieved_at,
                    )
                ],
                official_list_named_speciality=False,
                last_verified=retrieved_dt,
            )
        )
    return out


def collect_osm_overpass(
    districts: list[str],
    *,
    cache_dir: Path,
    overpass_url: str = "https://overpass-api.de/api/interpreter",
    user_agent: str = "ArogyaPathResearch/0.1 (non-commercial research prototype)",
    timeout_seconds: float = 45.0,
    pause_seconds: float = 2.0,
    use_cache: bool = True,
) -> list[RawFacilityCandidate]:
    """Query Overpass API politely per district with disk caching."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    candidates: list[RawFacilityCandidate] = []
    headers = {"User-Agent": user_agent, "Accept": "application/json"}

    for idx, district in enumerate(districts):
        bbox = DISTRICT_BBOXES.get(district)
        if bbox is None:
            raise ValueError(f"No bounding box configured for district '{district}'")

        slug = district.lower().replace(" ", "_")
        cache_file = cache_dir / f"overpass_{slug}.json"
        payload: dict[str, Any]
        if use_cache and cache_file.exists():
            payload = json.loads(cache_file.read_text(encoding="utf-8"))
        else:
            query = build_overpass_query(bbox, timeout_sec=int(timeout_seconds))
            if idx > 0 and pause_seconds > 0:
                time.sleep(pause_seconds)
            endpoints = [overpass_url]
            raw_json: dict[str, Any] | None = None
            last_exc: Exception | None = None
            for attempt in range(4):
                target_url = endpoints[attempt % len(endpoints)]
                try:
                    with httpx.Client(timeout=timeout_seconds + 15.0, headers=headers) as client:
                        resp = client.post(target_url, data={"data": query})
                        resp.raise_for_status()
                        parsed = resp.json()
                        if not isinstance(parsed, dict) or "elements" not in parsed:
                            raise ValueError("Missing 'elements' in Overpass response")
                        raw_json = parsed
                        break
                except (httpx.HTTPStatusError, httpx.TimeoutException, httpx.TransportError, ValueError) as exc:
                    last_exc = exc
                    time.sleep(3.0 * (attempt + 1))
            if raw_json is None:
                assert last_exc is not None
                raise last_exc
            payload = {
                "district": district,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "elements": raw_json.get("elements", []),
            }
            cache_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

        retrieved_at = str(payload.get("retrieved_at") or datetime.now(timezone.utc).isoformat())
        candidates.extend(
            parse_overpass_elements(
                payload.get("elements", []),
                fallback_district=district,
                retrieved_at=retrieved_at,
            )
        )
    return candidates
