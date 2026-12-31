"""Canonical 38 Tamil Nadu districts, spelling aliases, and spatial sanity checks."""

from __future__ import annotations

import math
import re

TN_DISTRICTS: tuple[str, ...] = (
    "Ariyalur",
    "Chengalpattu",
    "Chennai",
    "Coimbatore",
    "Cuddalore",
    "Dharmapuri",
    "Dindigul",
    "Erode",
    "Kallakurichi",
    "Kancheepuram",
    "Kanniyakumari",
    "Karur",
    "Krishnagiri",
    "Madurai",
    "Mayiladuthurai",
    "Nagapattinam",
    "Namakkal",
    "Nilgiris",
    "Perambalur",
    "Pudukkottai",
    "Ramanathapuram",
    "Ranipet",
    "Salem",
    "Sivaganga",
    "Tenkasi",
    "Thanjavur",
    "Theni",
    "Thoothukkudi",
    "Tiruchirappalli",
    "Tirunelveli",
    "Tirupathur",
    "Tiruppur",
    "Tiruvallur",
    "Tiruvannamalai",
    "Tiruvarur",
    "Vellore",
    "Villupuram",
    "Virudhunagar",
)

SERVICE_DISTRICTS_DEFAULT: list[str] = [
    "Chennai",
    "Tiruvallur",
    "Kancheepuram",
    "Chengalpattu",
    "Ranipet",
    "Vellore",
    "Tirupathur",
    "Tiruvannamalai",
    "Villupuram",
    "Kallakurichi",
    "Cuddalore",
    "Krishnagiri",
    "Dharmapuri",
    "Salem",
    "Namakkal",
    "Erode",
    "Tiruppur",
    "Coimbatore",
    "Nilgiris",
    "Perambalur",
]

TN_DISTRICT_ALIASES: dict[str, str] = {
    **{d.lower(): d for d in TN_DISTRICTS},
    "kanchipuram": "Kancheepuram",
    "kanchi": "Kancheepuram",
    "thiruvallur": "Tiruvallur",
    "tiruvallore": "Tiruvallur",
    "tirupattur": "Tirupathur",
    "thirupathur": "Tirupathur",
    "thirupattur": "Tirupathur",
    "viluppuram": "Villupuram",
    "villupuram": "Villupuram",
    "thiruvannamalai": "Tiruvannamalai",
    "tiruvannamali": "Tiruvannamalai",
    "kanyakumari": "Kanniyakumari",
    "thoothukudi": "Thoothukkudi",
    "tuticorin": "Thoothukkudi",
    "trichy": "Tiruchirappalli",
    "tiruchirapalli": "Tiruchirappalli",
    "trichirappalli": "Tiruchirappalli",
    "the nilgiris": "Nilgiris",
    "nilgiri": "Nilgiris",
    "sivagangai": "Sivaganga",
    "thiruvarur": "Tiruvarur",
    "virudunagar": "Virudhunagar",
    "madras": "Chennai",
    "chengalpet": "Chengalpattu",
    "chingleput": "Chengalpattu",
    "vellore district": "Vellore",
}

# Approximate centroids (lat, lon) for the 20 northern service districts for point-in-district sanity checks.
SERVICE_DISTRICT_CENTROIDS: dict[str, tuple[float, float]] = {
    "Chennai": (13.0827, 80.2707),
    "Tiruvallur": (13.1438, 79.9089),
    "Kancheepuram": (12.8342, 79.7036),
    "Chengalpattu": (12.6921, 79.9760),
    "Ranipet": (12.9277, 79.3330),
    "Vellore": (12.9165, 79.1325),
    "Tirupathur": (12.4950, 78.5678),
    "Tiruvannamalai": (12.2253, 79.0747),
    "Villupuram": (11.9401, 79.4861),
    "Kallakurichi": (11.7384, 78.9639),
    "Cuddalore": (11.7480, 79.7714),
    "Krishnagiri": (12.5186, 78.2137),
    "Dharmapuri": (12.1211, 78.1582),
    "Salem": (11.6643, 78.1460),
    "Namakkal": (11.2189, 78.1674),
    "Erode": (11.3410, 77.7172),
    "Tiruppur": (11.1085, 77.3411),
    "Coimbatore": (11.0168, 76.9558),
    "Nilgiris": (11.4916, 76.7337),
    "Perambalur": (11.2342, 78.8807),
}

# Tamil Nadu geographic bounding box
TN_LAT_MIN = 8.05
TN_LAT_MAX = 13.60
TN_LON_MIN = 76.20
TN_LON_MAX = 80.40


def normalise_district(raw: str | None) -> str | None:
    """Map a district string or spelling variant to one of the 38 canonical TN districts."""
    if not raw:
        return None
    cleaned = re.sub(r"\s+", " ", raw.strip()).lower()
    cleaned = re.sub(r"\s+district$", "", cleaned).strip()
    return TN_DISTRICT_ALIASES.get(cleaned)


def is_within_tamil_nadu(lat: float, lon: float) -> bool:
    """Return True if (lat, lon) lies inside the Tamil Nadu bounding box."""
    return TN_LAT_MIN <= lat <= TN_LAT_MAX and TN_LON_MIN <= lon <= TN_LON_MAX


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def check_point_in_district(
    lat: float,
    lon: float,
    canonical_district: str | None,
    *,
    max_radius_km: float = 115.0,
) -> tuple[bool, float | None]:
    """Sanity-check that coordinates lie within max_radius_km of the district centroid."""
    if not is_within_tamil_nadu(lat, lon):
        return False, None
    if not canonical_district or canonical_district not in SERVICE_DISTRICT_CENTROIDS:
        return True, None
    c_lat, c_lon = SERVICE_DISTRICT_CENTROIDS[canonical_district]
    dist_km = round(_haversine_km(lat, lon, c_lat, c_lon), 2)
    return dist_km <= max_radius_km, dist_km
