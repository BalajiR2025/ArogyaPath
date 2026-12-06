# Data Sources and Verification Inventory

Per project safety policy, bundled seed and evaluation files are synthetic placeholders (`TO VERIFY` or `https://example.invalid/...`) until populated from official Tamil Nadu Health & Family Welfare and National Health Authority publications.

## 1. Health Facility Directory

| Dataset | Purpose | Source URL | `last_verified` | Notes |
| --- | --- | --- | --- | --- |
| `backend/app/facilities/seed/facilities_template.csv` | District pilot facility template (5 facilities: District, Medical College, Taluk, CHC, PHC in Tiruchirappalli) | `https://example.invalid/facilities/synthetic-alpha` ... `synthetic-epsilon` | `2026-10-01T00:00:00Z` – `2026-11-20T00:00:00Z` | Synthetic coordinates, capabilities (`emergency`, `trauma`, `maternity`, `cemonc`, `paediatric`, `icu`, `dialysis`, `blood_bank`, `ambulance`), and scheme tags. Replace via CSV import + `/admin` verification before pilot deployment. |

## 2. Government Health Schemes

| Artifact | Purpose | Source URL | `last_verified` | Status |
| --- | --- | --- | --- | --- |
| `backend/app/schemes/rules/cmchis.yaml` | CMCHIS eligibility template | `TO VERIFY` | `TO VERIFY` | `draft` (`op: to_verify` emits `cannot_tell`) |
| `backend/app/schemes/rules/mrmbs.yaml` | MRMBS maternity eligibility template | `TO VERIFY` | `TO VERIFY` | `draft` (`op: to_verify` emits `cannot_tell`) |
| `backend/app/schemes/rules/pmjay.yaml` | AB-PMJAY eligibility template | `TO VERIFY` | `TO VERIFY` | `draft` (`op: to_verify` emits `cannot_tell`) |
| `backend/app/schemes/corpus/` | Production RAG document folder | Official Tamil Nadu / NHA PDFs uploaded via `/admin` | Per uploaded manifest | Upload `.pdf`/`.txt`/`.md` via `POST /admin/schemes/docs` with official `source_url` and `last_verified` date. |
| `evaluation/data/eval_scheme_rules/*.yaml` | Synthetic eligibility rules for reproducible `make eval` benchmark | `https://example.invalid/eval/cmchis`, `mrmbs`, `pmjay` | `2026-11-15` | `draft` (evaluation benchmark only) |
| `evaluation/data/eval_scheme_corpus/` | Synthetic `.txt` guides for RAG evaluation & `make demo` | `https://example.invalid/eval/cmchis-guide`, `mrmbs-guide`, `pmjay-guide` | `2026-11-15T00:00:00Z` | Synthetic RAG benchmark corpus |

## 3. Clinical Triage Rules & Evaluation Datasets

- **Triage Rules (`backend/app/triage/rules/*.yaml`)**: 8 rule categories (45 synthetic draft rules: `bleeding_injury`, `brain`, `breathing`, `chest_heart`, `child_under_5`, `other`, `poisoning_bites`, `pregnancy`), tagged `source: TO VERIFY`, `status: draft`.
- **Evaluation Vignettes & Scenarios (`evaluation/data/`)**: `vignettes.csv` (300 synthetic vignettes), `households.csv` (150 synthetic profiles), `scheme_questions.csv` (100 questions), `facility_scenarios.csv` (50 Tiruchirappalli scenarios), and `usability_sample.csv` (24 synthetic sessions).
