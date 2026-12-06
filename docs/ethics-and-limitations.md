# Ethics, Clinical Governance, and Limitations

## 1. Research Prototype — Not a Medical Device
ArogyaPath is a care-navigation decision-support research prototype. It does **not** diagnose medical conditions, prescribe medication, or replace clinical assessment by a doctor, nurse, or emergency responder (`108` / `104`). Every UI screen displays an explicit emergency disclaimer.

## 2. Synthetic Data Only (Invariant I5)
- Zero real patient records, Aadhaar numbers, phone numbers, or clinical histories exist in this repository.
- All bundled facility rows, triage vignettes, household profiles, ASHA households, and usability sample logs use synthetic placeholders and `.invalid` URLs.
- Free-text patient inputs are scrubbed for phone/email/ID patterns (`app/llm/redaction.py`) prior to outbound LLM calls, and expired `raw_input` / location metadata in `triage_sessions` can be purged via `purge_expired_triage_pii()` after `TRIAGE_RETENTION_DAYS`.

## 3. Clinical & Translation Review Status
- **Triage Rules (`backend/app/triage/rules/*.yaml`)**: All **45** initial YAML triage rules currently carry `status: draft` and `reviewed_by: null`. In `production` mode (`ENVIRONMENT=production`), `ALLOW_DRAFT_RULES` is always ignored and unapproved rules will not fire until reviewed and approved by an authenticated `clinician` user via `/admin`.
- **Scheme Eligibility Rules (`backend/app/schemes/rules/*.yaml`)**: Bundled `cmchis.yaml`, `mrmbs.yaml`, and `pmjay.yaml` use explicit `TO VERIFY` placeholders (`status: draft`) so unverified rules deterministically yield `cannot_tell` rather than guessing eligibility.
- **Tamil Localization (`frontend/src/i18n/ta.json` & `ontology.yaml`)**: Every Tamil UI string, ontology label/synonym, and rule translation carries `review: "needed"` until audited by a native-speaking Tamil clinician.

## 4. Facility Data & Scope Limitations
- **Static Directory & Staleness**: Facility locations, `is_24x7` flags, and capabilities come from CSV imports or signed hospital self-report tokens (`hospital_reported_at`). ArogyaPath does **not** connect to real-time hospital bed-management APIs or dispatch ambulances directly. Verification timestamps older than `facility_stale_days` (default `90`) trigger explicit stale badges (`amber`/`red`).
- **Travel Estimation**: Without an external OSRM server (`OSRM_URL`), road distances are estimated using haversine distance multiplied by `facility_road_factor` (`1.35`) at `35 km/h`. Actual rural road/traffic times may differ.
- **LLM Limitations**: Zero-shot LLMs degrade on Romanised Tamil (Tanglish) and negated danger signs; ArogyaPath mitigates this with deterministic keyword matching, lexicon normalisation, closed-ontology extraction, and fail-safe `AMBER` minimums on LLM failure.
