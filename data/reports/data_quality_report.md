# ArogyaPath Facility Data Quality Report

**Generated at (UTC):** 2026-12-29T10:35:44.431488+00:00
**Total canonical facilities:** 6688
**Major hospitals (`is_major=true`):** 61
**Merged duplicates (<= 100 m):** 3721
**Uncertain pairs for manual review:** 139
**Share with phone number:** 259/6688 (3.9%)
**Share with explicit capabilities:** 3158/6688 (47.2%)
**Share explicitly marked 24x7:** 51/6688 (0.8%)

## Counts by District
| District | Count |
| --- | ---: |
| Chengalpattu | 452 |
| Chennai | 918 |
| Coimbatore | 655 |
| Cuddalore | 253 |
| Dharmapuri | 185 |
| Erode | 527 |
| Kallakurichi | 69 |
| Kancheepuram | 345 |
| Krishnagiri | 372 |
| Namakkal | 194 |
| Nilgiris | 216 |
| Perambalur | 151 |
| Ranipet | 67 |
| Salem | 535 |
| Tirupathur | 125 |
| Tiruppur | 238 |
| Tiruvallur | 505 |
| Tiruvannamalai | 208 |
| Vellore | 290 |
| Villupuram | 383 |

## Counts by Facility Class
| Class | Count |
| --- | ---: |
| clinic | 2867 |
| general_hospital | 3821 |

## Counts by Confidence Tier
| Tier | Count |
| --- | ---: |
| mapped | 6688 |

## Major Hospitals Completeness
- Expected checklist hospitals: 33
- Matched in dataset: 23
- Still missing (see `missing_major_hospitals.csv`): 10

| District | Missing Major Hospitals |
| --- | ---: |
| Chengalpattu | 1 |
| Chennai | 1 |
| Coimbatore | 0 |
| Cuddalore | 1 |
| Dharmapuri | 0 |
| Erode | 0 |
| Kallakurichi | 0 |
| Kancheepuram | 0 |
| Krishnagiri | 0 |
| Namakkal | 2 |
| Nilgiris | 2 |
| Perambalur | 0 |
| Ranipet | 1 |
| Salem | 0 |
| Tirupathur | 1 |
| Tiruppur | 0 |
| Tiruvallur | 1 |
| Tiruvannamalai | 0 |
| Vellore | 0 |
| Villupuram | 0 |

## Permitted & Refused Sources
- **Used:** OpenStreetMap via Overpass API (Map data © OpenStreetMap contributors, ODbL); Wikidata SPARQL (CC0 1.0); manual official files in `data/raw/` if supplied (CMCHIS, PM-JAY, TN Health DH/CHC/PHC, ABDM HFR).
- **Not Permitted / Excluded:** Automated scraping of `pmjay.gov.in`, `cmchistn.com`, `tnhealth.tn.gov.in`, anonymous bulk scraping of `facility.abdm.gov.in`, Google Maps, and paid/aggregator directories.
