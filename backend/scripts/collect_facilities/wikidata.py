"""Wikidata SPARQL collector for Tamil Nadu hospitals with coordinates (CC0 open licence)."""

from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any

import httpx

from scripts.collect_facilities.osm_overpass import DISTRICT_BBOXES, _infer_district_from_tags_or_point
from scripts.collect_facilities.schema import (
    FacilityClass,
    RawFacilityCandidate,
    SourceRecord,
)

WIKIDATA_SPARQL_URL = "https://query.wikidata.org/sparql"
WIKIDATA_SOURCE_NAME = "Wikidata (CC0)"
WIKIDATA_LICENSE_NOTE = "CC0 1.0 Universal Public Domain Dedication"

POINT_RE = re.compile(r"Point\(\s*([-0-9.]+)\s+([-0-9.]+)\s*\)")

SPARQL_QUERY = """
SELECT ?item ?itemLabel ?coord ?districtLabel ?website WHERE {
  ?item wdt:P31/wdt:P279* wd:Q16917 .
  ?item wdt:P131* wd:Q1445 .
  ?item wdt:P625 ?coord .
  OPTIONAL { ?item wdt:P131 ?district . }
  OPTIONAL { ?item wdt:P856 ?website . }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,ta". }
}
LIMIT 1500
""".strip()


def _parse_point(wkt: str) -> tuple[float, float] | None:
    m = POINT_RE.search(wkt or "")
    if not m:
        return None
    lon = float(m.group(1))
    lat = float(m.group(2))
    return lat, lon


def _classify_wikidata_hospital(name: str) -> tuple[FacilityClass, str, bool]:
    low = name.lower()
    if "medical college" in low:
        return "medical_college", "medical_college", True
    if "district headquarters" in low or "headquarters hospital" in low:
        return "general_hospital", "district", True
    return "general_hospital", "private", False


def collect_wikidata_hospitals(
    districts: list[str],
    *,
    cache_dir: Path,
    user_agent: str,
    refresh: bool = False,
) -> tuple[list[RawFacilityCandidate], bool]:
    """Fetch Tamil Nadu hospitals with coordinates from Wikidata SPARQL (cached)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / "wikidata_hospitals.json"
    now_iso = datetime.now(timezone.utc).isoformat()
    payload: dict[str, Any] | None = None

    if cache_file.exists() and not refresh:
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
    else:
        try:
            with httpx.Client(
                timeout=httpx.Timeout(45.0, connect=15.0),
                headers={
                    "User-Agent": user_agent,
                    "Accept": "application/sparql-results+json",
                },
            ) as client:
                resp = client.get(WIKIDATA_SPARQL_URL, params={"query": SPARQL_QUERY})
                resp.raise_for_status()
                payload = resp.json()
                cache_file.write_text(json.dumps(payload), encoding="utf-8")
        except Exception:
            if cache_file.exists():
                payload = json.loads(cache_file.read_text(encoding="utf-8"))
            else:
                return [], False

    target_set = {d.strip().lower(): d for d in districts}
    bindings = (payload or {}).get("results", {}).get("bindings", [])
    candidates: list[RawFacilityCandidate] = []
    seen_uris: set[str] = set()

    for row in bindings:
        uri = (row.get("item") or {}).get("value", "")
        name = ((row.get("itemLabel") or {}).get("value") or "").strip()
        coord_str = (row.get("coord") or {}).get("value", "")
        dist_label = ((row.get("districtLabel") or {}).get("value") or "").strip()
        if not uri or uri in seen_uris or not name or name.startswith("Q"):
            continue
        parsed = _parse_point(coord_str)
        if parsed is None:
            continue
        lat, lon = parsed

        # Infer district from label or bounding boxes
        matched_dist = _infer_district_from_tags_or_point(
            {"addr:district": dist_label}, lat, lon, ""
        )
        if matched_dist.lower() not in target_set:
            # Check bbox directly
            found = None
            for d in districts:
                bbox = DISTRICT_BBOXES.get(d)
                if bbox and bbox[0] <= lat <= bbox[2] and bbox[1] <= lon <= bbox[3]:
                    found = d
                    break
            if not found:
                continue
            matched_dist = found
        else:
            matched_dist = target_set[matched_dist.lower()]

        seen_uris.add(uri)
        f_class, f_type, is_major = _classify_wikidata_hospital(name)
        candidates.append(
            RawFacilityCandidate(
                name=name[:160],
                facility_class=f_class,
                facility_type=f_type,
                district=matched_dist,
                lat=lat,
                lon=lon,
                open_24x7=False,
                is_major=is_major,
                capabilities=[],
                schemes_accepted=[],
                sources=[
                    SourceRecord(
                        name=WIKIDATA_SOURCE_NAME,
                        url=uri,
                        retrieved_at=now_iso,
                    )
                ],
                official_list_named_speciality=False,
                last_verified=datetime.now(timezone.utc),
            )
        )

    return candidates, True
