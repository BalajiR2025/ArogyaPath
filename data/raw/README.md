# Manual Official Facility Lists (`data/raw/`)

Place manually downloaded official facility files here before re-running:
```bash
cd backend && python scripts/collect_facilities/build_dataset.py
```

Supported file patterns (CSV or JSON with columns `name`, `district`, `lat`, `lon`, `specialities`, `phone`, `address`, `pincode`, `open_24x7`, `source_url`):
- `cmchis_*.csv` / `cmchis_*.json` — Tamil Nadu CMCHIS empanelled hospitals (`cmchistn.com`)
- `pmjay_*.csv` / `pmjay_*.json` — AB-PMJAY empanelled hospitals (`hospitals.pmjay.gov.in`)
- `tn_hospitals_*.csv`, `tn_chc_*.csv`, `tn_phc_*.csv` — Tamil Nadu Health DH / Taluk / CHC / PHC directories
- `abdm_hfr_*.csv` — Official ABDM Health Facility Registry exports (`facility.abdm.gov.in`)

Cached Overpass extracts are stored in `data/raw/cache/`.
