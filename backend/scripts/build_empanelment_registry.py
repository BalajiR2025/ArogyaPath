"""Rebuild data/imports/empanelment_registry.csv from the official empanelment files.

Sources (manually downloaded official lists — automated scraping of the portals is
not permitted, see scripts/collect_facilities/empanelment.py):

- hospitals/cmchis.csv          -> CMCHIS empanelled hospitals (specialty booleans)
- hospitals/namaikaakum 48.csv  -> Nammai Kaakkum 48 empanelled hospitals (has lat/lon)
- hospitals/pmjay hospitals.xls -> PM-JAY empanelled hospitals (speciality codes M*/S*)

PM-JAY speciality codes are portal-specific; the mapping below was derived
empirically from this dataset (token enrichment per code) and cross-checked
against the PM-JAY HEM user guide.
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
HOSPITALS_DIR = REPO_ROOT / "hospitals"
OUT_CSV = REPO_ROOT / "data" / "imports" / "empanelment_registry.csv"

SCHEME_CMCHIS = "cmchis"
SCHEME_NAMAI = "namai_kaakum"
SCHEME_PMJAY = "pmjay"

# PM-JAY portal speciality code -> capability tokens (see specialty_to_capability.yaml)
PMJAY_CODE_TO_TOKENS: dict[str, list[str]] = {
    "M1": ["emergency_room"],
    "M2": ["paediatrics"],
    "M3": ["neonatology"],
    "M4": ["paediatric_cancer"],
    "M5": ["medical_oncology"],
    "M6": ["radiation_oncology", "surgical_oncology"],
    "M7": ["emergency_room"],
    "M8": ["mental_health"],
    "S1": ["general_surgery"],
    "S2": ["ent"],
    "S3": ["ophthalmology", "ophthalmology_surgeries"],
    "S4": ["obstetrics_gynaecology"],
    "S5": ["orthopaedics"],
    "S6": ["polytrauma"],
    "S7": ["urology"],
    "S8": ["neurosurgery"],
    "S9": ["interventional_neuroradiology", "neurosurgery"],
    "S10": ["burns", "plastic_surgery"],
    "S11": ["plastic_surgery"],
    "S12": ["cardiology"],
    "S13": ["cardiothoracic_surgery", "cardiology"],
    "S14": ["paediatric_surgery"],
    "S15": ["surgical_oncology"],
    "S16": ["oral_maxillofacial"],
}

# CMCHIS boolean specialty columns -> capability tokens (column name is the token).
CMCHIS_SKIP_COLS = {
    "s_no", "tpa", "entity_code", "hospital_name", "address", "district",
    "subentities", "single_multi", "pvt_govt", "directrate", "edc", "edc_date",
    "year", "grade",
}

OUT_FIELDS = [
    "name", "district", "lat", "lon", "address", "phone", "hospital_type",
    "grade_level", "capabilities", "schemes_accepted", "sources",
]

_WS_RE = re.compile(r"\s+")
_NONALNUM_RE = re.compile(r"[^a-z0-9]+")


def norm_key(name: str, district: str) -> str:
    n = _NONALNUM_RE.sub(" ", name.lower()).strip()
    d = _NONALNUM_RE.sub(" ", norm_district(district).lower()).strip()
    return f"{n}|{d}"


def norm_district(district: object) -> str:
    """Title-case district, folding obvious spelling variants seen in the files."""
    d = _WS_RE.sub(" ", str(district or "").strip())
    fixes = {
        "the nilgiris": "Nilgiris", "nilgiris": "Nilgiris",
        "maiyladuthurai": "Mayiladuthurai", "tuticorin": "Tuticorin",
        "tiruchirapalli": "Tiruchirappalli", "tiruppur": "Tiruppur",
        "kallakurichi": "Kallakurichi", "tirupattur": "Tirupattur",
        "tirupathur": "Tirupathur", "tenkasi": "Tenkasi",
    }
    return fixes.get(d.lower(), d.title() if d else d)


def clean_coord(raw: object) -> str:
    """Return a plain decimal coordinate string or '' if missing/invalid."""
    s = str(raw or "").strip().strip("'").strip()
    if not s or s.lower() == "nan":
        return ""
    try:
        v = float(s)
    except ValueError:
        return ""
    return s if -90.0 <= v <= 180.0 else ""


def norm_hospital_type(raw: object) -> str:
    v = str(raw or "").strip().lower()
    if v in {"pvt", "private", "goi-private"}:
        return "Pvt"
    if v in {"govt", "public", "goi"}:
        return "Govt"
    return str(raw or "").strip()


def parse_codes(raw: object) -> list[str]:
    return sorted(set(re.findall(r"[MS]\d+(?:\.\d+)?", str(raw or ""))))


def load_cmchis(path: Path) -> list[dict]:
    df = pd.read_csv(path, encoding="utf-8-sig", dtype=str).fillna("")
    out = []
    for _, r in df.iterrows():
        name = str(r.get("hospital_name") or "").strip()
        district = norm_district(r.get("district"))
        if not name or not district:
            continue
        caps = sorted(
            col for col in df.columns
            if col not in CMCHIS_SKIP_COLS
            and str(r.get(col) or "").strip().lower() == "true"
        )
        out.append({
            "name": name, "district": district,
            "lat": "", "lon": "",
            "address": str(r.get("address") or "").strip(),
            "phone": "",
            "hospital_type": norm_hospital_type(r.get("pvt_govt")),
            "grade_level": str(r.get("grade") or "").strip(),
            "capabilities": ";".join(caps),
            "schemes_accepted": SCHEME_CMCHIS,
            "sources": "cmchis_empanelment",
            "_entity": str(r.get("entity_code") or "").strip(),
        })
    return out


def load_namai(path: Path) -> list[dict]:
    df = pd.read_csv(path, encoding="utf-8-sig", dtype=str).fillna("")
    out = []
    for _, r in df.iterrows():
        name = str(r.get("hospital_name") or "").strip()
        district = norm_district(r.get("district"))
        if not name or not district:
            continue
        out.append({
            "name": name, "district": district,
            "lat": clean_coord(r.get("latitude")),
            "lon": clean_coord(r.get("longitude")),
            "address": "",
            "phone": "",
            "hospital_type": norm_hospital_type(r.get("directorate")),
            "grade_level": str(r.get("level") or "").strip(),
            "capabilities": "",
            "schemes_accepted": SCHEME_NAMAI,
            "sources": "namai_kaakum",
            "_entity": str(r.get("entity_code") or "").strip(),
        })
    return out


def load_pmjay(path: Path) -> list[dict]:
    df = pd.read_excel(path, header=0, dtype=str).fillna("")
    df.columns = [str(c).strip() for c in df.columns]
    name_col = next((c for c in df.columns if "hospital name" in c.lower()), None)
    if name_col is None:
        raise ValueError(f"PM-JAY file missing Hospital Name column: {list(df.columns)}")
    out = []
    for _, r in df.iterrows():
        name = str(r.get(name_col) or "").strip()
        district = norm_district(r.get("District"))
        if not name or not district or district == "-Na":
            continue
        codes = parse_codes(r.get("Current Specialities") or r.get("Specialities Selected"))
        caps = sorted({t for c in codes for t in PMJAY_CODE_TO_TOKENS.get(c, [])})
        phone = re.sub(r"\D", "", str(r.get("Hospital Contact") or ""))[:10]
        out.append({
            "name": name, "district": district,
            "lat": "", "lon": "",
            "address": "",
            "phone": phone,
            "hospital_type": norm_hospital_type(r.get("Hospital Type")),
            "grade_level": "",
            "capabilities": ";".join(caps),
            "schemes_accepted": SCHEME_PMJAY,
            "sources": "pmjay_empanelment",
            "_entity": str(r.get("Hospital Id") or "").strip(),
        })
    return out


def merge_rows(all_rows: list[dict]) -> list[dict]:
    """Merge records for the same hospital across the three scheme lists."""
    by_key: dict[str, dict] = {}
    for row in all_rows:
        key = norm_key(row["name"], row["district"])
        cur = by_key.get(key)
        if cur is None:
            by_key[key] = dict(row)
            continue
        # union schemes/sources/capabilities; prefer non-empty scalar fields
        cur["schemes_accepted"] = ";".join(sorted(set(cur["schemes_accepted"].split(";")) | set(row["schemes_accepted"].split(";"))))
        cur["sources"] = ";".join(sorted(set(cur["sources"].split(";")) | set(row["sources"].split(";"))))
        cur_caps = set(filter(None, cur["capabilities"].split(";")))
        cur_caps |= set(filter(None, row["capabilities"].split(";")))
        cur["capabilities"] = ";".join(sorted(cur_caps))
        for f in ("lat", "lon", "address", "phone", "hospital_type", "grade_level"):
            if not cur[f] and row[f]:
                cur[f] = row[f]
        # prefer Pvt/Govt from cmchis (most granular), then keep existing
        if row["sources"] == "cmchis_empanelment" and row["hospital_type"]:
            cur["hospital_type"] = row["hospital_type"]
    return list(by_key.values())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--hospitals-dir", type=Path, default=HOSPITALS_DIR)
    ap.add_argument("--out", type=Path, default=OUT_CSV)
    ap.add_argument(
        "--enrich-from",
        type=Path,
        default=None,
        help="Optional previous registry CSV; fills empty fields and unions capabilities "
        "for rows matching on name+district (preserves enrichment from earlier builds).",
    )
    args = ap.parse_args()

    rows: list[dict] = []
    rows += load_cmchis(args.hospitals_dir / "cmchis.csv")
    rows += load_namai(args.hospitals_dir / "namaikaakum 48.csv")
    rows += load_pmjay(args.hospitals_dir / "pmjay hospitals.xls")

    merged = merge_rows(rows)

    if args.enrich_from and args.enrich_from.exists():
        with args.enrich_from.open(encoding="utf-8-sig", newline="") as fh:
            old_rows = list(csv.DictReader(fh))
        old_by_key = {norm_key(r["name"], r["district"]): r for r in old_rows}
        enriched = 0
        for r in merged:
            old = old_by_key.get(norm_key(r["name"], r["district"]))
            if not old:
                continue
            for f in ("lat", "lon", "address", "phone", "hospital_type", "grade_level"):
                if not r[f] and old.get(f):
                    r[f] = old[f]
            caps = set(filter(None, r["capabilities"].split(";")))
            caps |= set(filter(None, (old.get("capabilities") or "").split(";")))
            r["capabilities"] = ";".join(sorted(caps))
            enriched += 1
        print(f"enriched {enriched}/{len(merged)} rows from {args.enrich_from}")

    merged.sort(key=lambda r: (r["district"], r["name"].lower()))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=OUT_FIELDS)
        w.writeheader()
        for r in merged:
            w.writerow({k: r[k] for k in OUT_FIELDS})

    from collections import Counter
    sch = Counter(s for r in merged for s in r["schemes_accepted"].split(";"))
    print(f"source rows={len(rows)} merged={len(merged)} -> {args.out}")
    print("schemes:", dict(sch))
    print("with_phone:", sum(1 for r in merged if r["phone"]),
          "with_coords:", sum(1 for r in merged if r["lat"] and r["lon"]),
          "with_caps:", sum(1 for r in merged if r["capabilities"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
