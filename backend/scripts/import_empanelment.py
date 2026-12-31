"""Repeatable converter for data/imports/empanelment_registry.csv + OSM merge + Nominatim geocoding."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable, Sequence

import httpx
import yaml

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.facilities.districts import (
    check_point_in_district,
    is_within_tamil_nadu,
    normalise_district,
)
from app.facilities.importer import ALLOWED_CAPABILITIES
from app.facilities.manifest_guard import UNKNOWN_SOURCE_LABEL, check_import_manifest
from app.facilities.recommender import haversine_km

DEFAULT_IMPORT_CSV = REPO_ROOT / "data" / "imports" / "empanelment_registry.csv"
DEFAULT_OSM_CSV = BACKEND_DIR / "app" / "facilities" / "seed" / "facilities_districts.csv"
DEFAULT_SCHEME_MAP = REPO_ROOT / "data" / "mappings" / "scheme_names.yaml"
DEFAULT_SPEC_MAP = REPO_ROOT / "data" / "mappings" / "specialty_to_capability.yaml"
DEFAULT_GEOCODE_CACHE = REPO_ROOT / "data" / "raw" / "cache" / "nominatim_cache.json"
DEFAULT_REPORT_PATH = REPO_ROOT / "data" / "reports" / "data_quality_report.md"
DEFAULT_UNCERTAIN_PATH = REPO_ROOT / "data" / "reports" / "uncertain_duplicates.csv"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

PINCODE_RE = re.compile(r"\b(6\d{5})\b")
_STOPWORDS = frozenset({"hospital", "hospitals", "clinic", "clinics", "centre", "center", "pvt", "ltd", "private", "govt", "government", "medical", "care", "multi", "speciality", "multispeciality", "tn"})


def load_scheme_mapping(path: Path = DEFAULT_SCHEME_MAP) -> dict[str, str]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {str(k).strip().lower(): str(v).strip() for k, v in (raw.get("schemes") or {}).items()}


def load_specialty_mapping(path: Path = DEFAULT_SPEC_MAP) -> dict[str, list[str] | None]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, list[str] | None] = {}
    for k, v in (raw.get("specialties") or {}).items():
        key = str(k).strip().lower()
        if v is None:
            out[key] = None
        else:
            caps = [str(c).strip() for c in v if str(c).strip() in ALLOWED_CAPABILITIES]
            out[key] = caps or None
    return out


def normalise_facility_name(name: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", name.lower())
    filtered = [t for t in tokens if t not in _STOPWORDS]
    return " ".join(filtered) if filtered else " ".join(tokens)


def map_hospital_type(raw_type: str) -> tuple[str, str]:
    val = (raw_type or "").strip().lower()
    if val in {"govt", "public", "goi", "government"}:
        return "district", "general_hospital"
    if val in {"pvt", "private"}:
        return "private", "multispeciality_hospital"
    return "private", "clinic"


def extract_pincode(address: str) -> str:
    m = PINCODE_RE.search(address or "")
    return m.group(1) if m else ""


def geocode_missing_coordinates(
    rows: list[dict[str, Any]],
    *,
    cache_path: Path = DEFAULT_GEOCODE_CACHE,
    contact_email: str = "arogyapath-research@example.org",
    user_agent: str = "ArogyaPathResearch/0.1",
    max_requests: int = 0,
    http_get: Callable[..., httpx.Response] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[int, int, int]:
    """Geocode rows lacking coordinates via Nominatim (<=1 req/s, cached, TN-bounded)."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache: dict[str, dict[str, Any]] = {}
    if cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))

    before_count = sum(1 for r in rows if r.get("lat") is not None and r.get("lon") is not None)
    requests_made = 0
    low_confidence = 0
    last_req_ts = 0.0
    ua = f"{user_agent} (contact: {contact_email})"

    for row in rows:
        # Never overwrite an existing coordinate
        if row.get("lat") is not None and row.get("lon") is not None:
            continue

        query = ", ".join(p for p in [row.get("name", ""), row.get("address", ""), row.get("district", ""), "Tamil Nadu", "India"] if p)
        cached = cache.get(query)
        if cached is None:
            if max_requests >= 0 and requests_made >= max_requests:
                continue
            elapsed = time.monotonic() - last_req_ts
            if last_req_ts > 0 and elapsed < 1.05:
                sleep_fn(1.05 - elapsed)
            params = {"q": query, "format": "jsonv2", "limit": "1", "countrycodes": "in"}
            headers = {"User-Agent": ua}
            try:
                if http_get is not None:
                    resp = http_get(NOMINATIM_URL, params=params, headers=headers, timeout=8.0)
                else:
                    with httpx.Client(timeout=8.0) as client:
                        resp = client.get(NOMINATIM_URL, params=params, headers=headers)
                last_req_ts = time.monotonic()
                requests_made += 1
                if resp.status_code == 200 and resp.json():
                    hit = resp.json()[0]
                    cached = {
                        "lat": float(hit["lat"]),
                        "lon": float(hit["lon"]),
                        "importance": float(hit.get("importance") or 0.0),
                    }
                else:
                    cached = {"lat": None, "lon": None, "importance": 0.0}
            except Exception:
                cached = {"lat": None, "lon": None, "importance": 0.0}
            cache[query] = cached

        lat = cached.get("lat")
        lon = cached.get("lon")
        if lat is None or lon is None:
            continue
        if not is_within_tamil_nadu(lat, lon):
            continue
        ok_dist, _ = check_point_in_district(lat, lon, row.get("district"))
        if not ok_dist:
            continue
        row["lat"] = round(float(lat), 6)
        row["lon"] = round(float(lon), 6)
        if float(cached.get("importance") or 0.0) < 0.35:
            row["geocode_low_confidence"] = True
            low_confidence += 1

    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    after_count = sum(1 for r in rows if r.get("lat") is not None and r.get("lon") is not None)
    return before_count, after_count, low_confidence


@dataclass
class ConversionResult:
    """Output of converting empanelment_registry.csv and merging with OSM facilities."""

    merged_rows: list[dict[str, Any]]
    uncertain_pairs: list[dict[str, Any]]
    unmapped_specialties: Counter[str] = field(default_factory=Counter)
    unmapped_schemes: Counter[str] = field(default_factory=Counter)
    unmapped_districts: Counter[str] = field(default_factory=Counter)
    out_of_service_area_count: int = 0
    coords_before_geocode: int = 0
    coords_after_geocode: int = 0
    low_confidence_geocodes: int = 0
    used_unknown_source: bool = False


def convert_and_merge_empanelment(
    *,
    import_csv: Path = DEFAULT_IMPORT_CSV,
    osm_csv: Path = DEFAULT_OSM_CSV,
    scheme_map_path: Path = DEFAULT_SCHEME_MAP,
    spec_map_path: Path = DEFAULT_SPEC_MAP,
    manifest_path: Path | None = None,
    allow_unknown_source: bool = False,
    allowed_districts: set[str] | None = None,
    geocode: bool = False,
    max_geocode: int = 0,
    geocode_cache: Path = DEFAULT_GEOCODE_CACHE,
    http_get: Callable[..., httpx.Response] | None = None,
) -> ConversionResult:
    """Convert empanelment CSV, validate provenance, geocode optional gaps, and merge with OSM."""
    manifest_res = check_import_manifest(
        import_csv,
        allow_unknown_source=allow_unknown_source,
        manifest_path=manifest_path,
    )
    scheme_map = load_scheme_mapping(scheme_map_path)
    spec_map = load_specialty_mapping(spec_map_path)

    settings = get_settings()
    service_set = allowed_districts or set(settings.service_districts)

    source_name = UNKNOWN_SOURCE_LABEL if manifest_res.use_unknown_source_label else manifest_res.source_name
    source_url = UNKNOWN_SOURCE_LABEL if manifest_res.use_unknown_source_label else manifest_res.source_url
    retrieved_dt = datetime.now(timezone.utc).isoformat()

    res = ConversionResult(
        merged_rows=[],
        uncertain_pairs=[],
        used_unknown_source=manifest_res.use_unknown_source_label,
    )

    empanelled_rows: list[dict[str, Any]] = []
    with import_csv.open("r", encoding="utf-8-sig", newline="") as fh:
        for raw in csv.DictReader(fh):
            name = (raw.get("name") or "").strip()
            if not name:
                continue
            raw_dist = (raw.get("district") or "").strip()
            canon_dist = normalise_district(raw_dist)
            if canon_dist is None:
                res.unmapped_districts[raw_dist or "<empty>"] += 1
                continue
            if service_set and canon_dist not in service_set:
                res.out_of_service_area_count += 1
                continue

            lat_s = (raw.get("lat") or "").strip()
            lon_s = (raw.get("lon") or "").strip()
            lat = float(lat_s) if lat_s else None
            lon = float(lon_s) if lon_s else None
            if lat is not None and lon is not None and not is_within_tamil_nadu(lat, lon):
                lat, lon = None, None

            mapped_schemes: list[str] = []
            for tok in re.split(r"[;|,]", raw.get("schemes_accepted") or ""):
                t = tok.strip().lower()
                if not t:
                    continue
                canon_s = scheme_map.get(t)
                if canon_s is None:
                    res.unmapped_schemes[tok.strip()] += 1
                elif canon_s not in mapped_schemes:
                    mapped_schemes.append(canon_s)

            mapped_caps: list[str] = []
            for tok in re.split(r"[;|,]", raw.get("capabilities") or ""):
                t = tok.strip().lower()
                if not t:
                    continue
                if t not in spec_map or spec_map[t] is None:
                    res.unmapped_specialties[tok.strip()] += 1
                    continue
                for cap in spec_map[t] or []:
                    if cap not in mapped_caps:
                        mapped_caps.append(cap)

            ftype, fclass = map_hospital_type(raw.get("hospital_type") or "")
            addr = (raw.get("address") or "").strip()
            empanelled_rows.append(
                {
                    "name": name,
                    "norm_name": normalise_facility_name(name),
                    "type": ftype,
                    "facility_class": fclass,
                    "confidence_tier": "listed",
                    "lat": lat,
                    "lon": lon,
                    "district": canon_dist,
                    "address": addr,
                    "pincode": extract_pincode(addr),
                    "phone": (raw.get("phone") or "").strip(),
                    "open_24x7": True if "emergency" in mapped_caps else False,
                    "is_major": fclass in {"medical_college", "multispeciality_hospital"},
                    "capabilities": mapped_caps,
                    "schemes_accepted": mapped_schemes,
                    "sources_json": [
                        {"name": source_name, "url": source_url, "retrieved_at": retrieved_dt}
                    ],
                    "source_url": source_url,
                    "last_verified": retrieved_dt,
                }
            )

    res.coords_before_geocode = sum(
        1 for r in empanelled_rows if r["lat"] is not None and r["lon"] is not None
    )
    if geocode:
        b, a, low = geocode_missing_coordinates(
            empanelled_rows,
            cache_path=geocode_cache,
            contact_email=settings.nominatim_contact_email,
            user_agent=settings.collector_user_agent,
            max_requests=max_geocode,
            http_get=http_get,
        )
        res.coords_before_geocode = b
        res.coords_after_geocode = a
        res.low_confidence_geocodes = low
    else:
        res.coords_after_geocode = res.coords_before_geocode

    # Load existing OSM facilities (mapped fallback)
    osm_rows: list[dict[str, Any]] = []
    if osm_csv.exists():
        with osm_csv.open("r", encoding="utf-8", newline="") as fh:
            for raw in csv.DictReader(fh):
                dist = normalise_district(raw.get("district")) or (raw.get("district") or "").strip()
                osm_rows.append(
                    {
                        "name": (raw.get("name") or "").strip(),
                        "norm_name": normalise_facility_name(raw.get("name") or ""),
                        "type": (raw.get("type") or "private").strip(),
                        "facility_class": (raw.get("facility_class") or "clinic").strip(),
                        "confidence_tier": (raw.get("confidence_tier") or "mapped").strip(),
                        "lat": float(raw["lat"]) if raw.get("lat") else None,
                        "lon": float(raw["lon"]) if raw.get("lon") else None,
                        "district": dist,
                        "address": (raw.get("address") or "").strip(),
                        "pincode": (raw.get("pincode") or "").strip(),
                        "phone": (raw.get("phone") or "").strip(),
                        "open_24x7": str(raw.get("open_24x7", "")).lower() in {"true", "1", "yes"},
                        "is_major": str(raw.get("is_major", "")).lower() in {"true", "1", "yes"},
                        "capabilities": [c.strip() for c in (raw.get("capabilities") or "").split(";") if c.strip()],
                        "schemes_accepted": [s.strip() for s in (raw.get("schemes_accepted") or "").split(";") if s.strip()],
                        "sources_json": json.loads(raw["sources_json"]) if raw.get("sources_json") else [],
                        "source_url": (raw.get("source_url") or "").strip(),
                        "last_verified": (raw.get("last_verified") or retrieved_dt).strip(),
                    }
                )

    # Index OSM rows by district for fast matching
    osm_by_dist: dict[str, list[int]] = {}
    for idx, o in enumerate(osm_rows):
        osm_by_dist.setdefault(o["district"], []).append(idx)

    matched_osm_indices: set[int] = set()
    merged: list[dict[str, Any]] = []

    for emp in empanelled_rows:
        best_idx: int | None = None
        for idx in osm_by_dist.get(emp["district"], []):
            if idx in matched_osm_indices:
                continue
            osm = osm_rows[idx]
            name_exact = emp["norm_name"] == osm["norm_name"]
            dist_km: float | None = None
            if emp["lat"] is not None and emp["lon"] is not None and osm["lat"] is not None and osm["lon"] is not None:
                dist_km = haversine_km(emp["lat"], emp["lon"], osm["lat"], osm["lon"])

            if name_exact and (dist_km is None or dist_km <= 0.5):
                best_idx = idx
                break
            if dist_km is not None and dist_km <= 0.15 and (
                emp["norm_name"] in osm["norm_name"] or osm["norm_name"] in emp["norm_name"]
            ):
                best_idx = idx
                break
            if dist_km is not None and dist_km <= 0.10:
                res.uncertain_pairs.append(
                    {
                        "district": emp["district"],
                        "empanelled_name": emp["name"],
                        "osm_name": osm["name"],
                        "distance_m": round(dist_km * 1000, 1),
                    }
                )

        if best_idx is not None:
            matched_osm_indices.add(best_idx)
            osm = osm_rows[best_idx]
            # Empanelled wins on schemes, capabilities, phone, address, tier='listed';
            # OSM keeps coordinates if available.
            merged_row = dict(emp)
            if osm["lat"] is not None and osm["lon"] is not None:
                merged_row["lat"] = osm["lat"]
                merged_row["lon"] = osm["lon"]
            merged_row["phone"] = emp["phone"] or osm["phone"]
            merged_row["address"] = emp["address"] or osm["address"]
            merged_row["pincode"] = emp["pincode"] or osm["pincode"]
            merged_row["sources_json"] = emp["sources_json"] + osm["sources_json"]
            merged.append(merged_row)
        else:
            if emp["lat"] is not None and emp["lon"] is not None:
                merged.append(emp)

    # OSM-only facilities stay in mapped tier as fallback
    for idx, osm in enumerate(osm_rows):
        if idx not in matched_osm_indices and osm["lat"] is not None and osm["lon"] is not None:
            merged.append(osm)

    res.merged_rows = merged
    return res


def write_empanelment_outputs(
    result: ConversionResult,
    *,
    out_csv: Path = DEFAULT_OSM_CSV,
    report_path: Path = DEFAULT_REPORT_PATH,
    uncertain_path: Path = DEFAULT_UNCERTAIN_PATH,
) -> None:
    """Write merged CSV, uncertain_duplicates.csv, and updated data_quality_report.md."""
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "name", "type", "facility_class", "confidence_tier", "lat", "lon", "district",
        "address", "pincode", "phone", "open_24x7", "is_major", "capabilities",
        "schemes_accepted", "sources_json", "source_url", "last_verified",
    ]
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for r in result.merged_rows:
            writer.writerow(
                {
                    "name": r["name"],
                    "type": r["type"],
                    "facility_class": r["facility_class"],
                    "confidence_tier": r["confidence_tier"],
                    "lat": f"{r['lat']:.6f}",
                    "lon": f"{r['lon']:.6f}",
                    "district": r["district"],
                    "address": r["address"],
                    "pincode": r["pincode"],
                    "phone": r["phone"],
                    "open_24x7": str(r["open_24x7"]).lower(),
                    "is_major": str(r["is_major"]).lower(),
                    "capabilities": ";".join(r["capabilities"]),
                    "schemes_accepted": ";".join(r["schemes_accepted"]),
                    "sources_json": json.dumps(r["sources_json"], ensure_ascii=False),
                    "source_url": r["source_url"],
                    "last_verified": r["last_verified"],
                }
            )

    uncertain_path.parent.mkdir(parents=True, exist_ok=True)
    with uncertain_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["district", "empanelled_name", "osm_name", "distance_m"])
        writer.writeheader()
        writer.writerows(result.uncertain_pairs)

    by_dist = Counter(r["district"] for r in result.merged_rows)
    by_tier = Counter(r["confidence_tier"] for r in result.merged_rows)
    by_scheme = Counter(s for r in result.merged_rows for s in r["schemes_accepted"])
    by_cap = Counter(c for r in result.merged_rows for c in r["capabilities"])
    total = len(result.merged_rows)
    with_phone = sum(1 for r in result.merged_rows if r["phone"])

    lines = [
        "# Facility Data Quality Report",
        "",
        f"- Total merged facilities with coordinates: **{total}**",
        f"- Facilities with phone numbers: **{with_phone}** ({(with_phone / total * 100.0) if total else 0:.1f}%)",
        f"- Empanelment rows with coordinates (before / after geocode): **{result.coords_before_geocode} / {result.coords_after_geocode}**",
        f"- Out-of-service-area rows skipped: **{result.out_of_service_area_count}**",
        f"- Uncertain duplicate pairs for review: **{len(result.uncertain_pairs)}**",
    ]
    if result.used_unknown_source:
        lines.append("- **Provenance notice:** Imported with `--allow-unknown-source` — empanelled records labelled **`Source unknown`**.")
    lines.extend(["", "## Counts by Tier"])
    for k, v in sorted(by_tier.items()):
        lines.append(f"- `{k}`: {v}")
    lines.extend(["", "## Counts by Scheme"])
    for k, v in by_scheme.most_common():
        lines.append(f"- `{k}`: {v}")
    lines.extend(["", "## Counts by Capability"])
    for k, v in by_cap.most_common():
        lines.append(f"- `{k}`: {v}")
    lines.extend(["", "## Counts by District"])
    for k, v in sorted(by_dist.items()):
        lines.append(f"- `{k}`: {v}")
    if result.unmapped_specialties:
        lines.extend(["", "## Unmapped Specialties (Never Guessed)"])
        for k, v in result.unmapped_specialties.most_common():
            lines.append(f"- `{k}`: {v}")
    if result.unmapped_schemes:
        lines.extend(["", "## Unmapped Scheme Names"])
        for k, v in result.unmapped_schemes.most_common():
            lines.append(f"- `{k}`: {v}")

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert empanelment CSV, geocode, and merge with OSM facilities.")
    parser.add_argument("--import-csv", type=Path, default=DEFAULT_IMPORT_CSV)
    parser.add_argument("--osm-csv", type=Path, default=DEFAULT_OSM_CSV)
    parser.add_argument("--out-csv", type=Path, default=DEFAULT_OSM_CSV)
    parser.add_argument("--allow-unknown-source", action="store_true")
    parser.add_argument("--geocode", action="store_true")
    parser.add_argument("--max-geocode", type=int, default=20)
    args = parser.parse_args(argv)

    result = convert_and_merge_empanelment(
        import_csv=args.import_csv,
        osm_csv=args.osm_csv,
        allow_unknown_source=args.allow_unknown_source,
        geocode=args.geocode,
        max_geocode=args.max_geocode,
    )
    write_empanelment_outputs(result, out_csv=args.out_csv)
    print(
        f"Merged {len(result.merged_rows)} facilities | "
        f"unmapped_specs={len(result.unmapped_specialties)} | "
        f"uncertain={len(result.uncertain_pairs)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
