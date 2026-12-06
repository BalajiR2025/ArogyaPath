# 00 — ArogyaPath Overview

## Purpose
ArogyaPath is a bilingual (Tamil and English, with Romanised Tanglish input normalisation) care-navigation decision-support **research prototype** designed for rural and underserved patients in Tamil Nadu `[PROJECT_SPEC.md:L2]`, `[README.md:L3-L4]`. It helps patients, families, and ASHA field workers check symptom urgency under deterministic safety guards, reach nearby 24x7 capable hospitals, check government health insurance eligibility, and track referral steps `[PROJECT_SPEC.md:L3-L16]`.

## Problem Statement
Rural patients often face fragmented care navigation across four barriers `[PROJECT_SPEC.md:L3]`:
1. Difficulty distinguishing urgent red-flag symptoms from routine complaints across Tamil, English, and Romanised Tanglish `[PROJECT_SPEC.md:L3,L7]`, `[docs/architecture.md:L3]`.
2. Routing by raw distance rather than 24x7 status and emergency/speciality capability (`cemonc`, `icu`, `paediatric`, `cardiology`, etc.) `[PROJECT_SPEC.md:L10]`, `[backend/app/facilities/recommender.py]`.
3. Low awareness of public health schemes (`CMCHIS`, `MRMBS`, `PM-JAY`) and required documents `[PROJECT_SPEC.md:L11]`, `[backend/app/schemes/]`.
4. Disconnected follow-up between triage, ambulance/hospital transport, admission, claim initiation, discharge, and follow-up reminders `[PROJECT_SPEC.md:L12]`, `[backend/app/pathway/state_machine.py]`.

## What the System Does (Plain Words)
- **One-Tap Emergency Mode**: Immediately surfaces a `tel:108` ambulance call button, SMS GPS coordinate sharing, symptom-need reranking, a Leaflet OpenStreetMap view, and offline-cached 24x7 hospitals without requiring login or consent `[frontend/src/pages/EmergencyPage.tsx]`, `[backend/app/api/facilities.py:emergency_nearest]`.
- **Consent-Gated Bilingual Symptom Triage**: Accepts typed or Web Speech voice input in Tamil, English, or Tanglish; enforces negation-aware keyword short-circuits, lexicon normalisation, closed-ontology (`70` symptoms) schema-validated LLM extraction, `45` YAML rules, up to `3` yes/no clarifying questions, an escalate-only LLM check, and audit logging (`I1`–`I4`) `[facts.json:triage]`, `[backend/app/triage/service.py]`.
- **Facility Directory & Recommender**: Filters by clinical capability, 24x7 operation, confidence tier (`verified`, `listed`, `mapped`), distance, and scheme match; restricts primary `RED` recommendations to `verified`/`listed` facilities while placing `mapped` OSM facilities under `mapped_call_to_confirm` `[backend/app/facilities/recommender.py]`, `[frontend/src/pages/FindHospitalsPage.tsx]`.
- **Government Schemes Navigator**: Evaluates household eligibility via deterministic YAML rules (`cannot_tell` when criteria are unverified), answers questions using hybrid BM25 + FAISS RAG with citations or helpline refusal, and generates PDF checklists/cards `[backend/app/schemes/eligibility.py]`, `[backend/app/schemes/rag.py]`, `[backend/app/schemes/card.py]`.
- **Pathway, ASHA Offline Mode & Admin Portal**: Tracks a 9-state case timeline with discharge reminders and bilingual referral slip PDFs; provides ASHA workers an IndexedDB offline queue (`POST /sync/batch`); and gives clinicians/admins rule versioning, diffing, dry-run testing, facility verification, scheme indexing, and SHA-256 hash-chain audit inspection `[backend/app/pathway/]`, `[backend/app/api/asha.py]`, `[backend/app/api/admin*.py]`.

## What the System Does NOT Do
- **Not a medical device / no clinical diagnosis or prescriptions** (`"Decision support only — not a medical diagnosis"`) `[PROJECT_SPEC.md:L2]`, `[docs/ethics-and-limitations.md:L4]`.
- **No real patient data (Invariant I5)**: Zero real PII, medical records, or Aadhaar storage in repo or test datasets `[README.md:L14]`, `[facts.json:datasets]`.
- **No live hospital bed-availability feeds or ambulance dispatch APIs**: Facility bed notes depend on CSV imports or signed self-report links `[PROJECT_SPEC.md:L24]`, `[docs/ethics-and-limitations.md:L17]`.
- **No online payment, billing claims submission, or automated IVR phone bot** `[PROJECT_SPEC.md:L24]`.

## Current Build & Readiness Status

| Component / Capability | Status | Evidence |
| --- | --- | --- |
| Core Backend API (`47` endpoints, `16` DB tables, `5` Alembic migrations) | **BUILT & TESTED** | `[facts.json:api_and_schema]`, `[backend/tests/:170 passed]` |
| Safety Invariants `I1`–`I5` & SHA-256 Append-Only Audit Chain | **BUILT & TESTED** | `[docs/safety-case.md]`, `[backend/tests/triage/]`, `[backend/tests/test_audit.py]` |
| Modern Hospital-Grade Bilingual PWA (`11` routes, offline SW, `0` axe violations, Lighthouse A11y `100` / Perf `98`) | **BUILT & TESTED** | `[frontend/src/]`, `[frontend/tests/:17 passed]`, `[docs/screens/:44 PNGs]` |
| Real 5-District Facility Collection (`2,166` OSM facilities across Chennai, Tiruvallur, Kancheepuram, Chengalpattu, Ranipet) | **BUILT (OSM `mapped` only)** | `[backend/app/facilities/seed/facilities_districts.csv]`, `[data/reports/data_quality_report.md]` |
| Triage Rule Clinical Approval (`45` rules currently `status: draft`, `reviewed_by: null`) | **PENDING** | `[facts.json:triage.rules]`, `[docs/ethics-and-limitations.md:L12]` |
| Official Scheme Rules & Uploaded Scheme PDFs (`cmchis/mrmbs/pmjay.yaml` use `TO VERIFY`, `status: draft`) | **PENDING** | `[facts.json:datasets.schemes]`, `[backend/app/schemes/rules/*.yaml]` |
| Tamil Native Clinical Translation Audit (`223` UI + `70` ontology + `45` rule + `48` lexicon strings marked `review: needed`) | **PENDING** | `[facts.json:triage]`, `[facts.json:datasets.i18n]` |
| Doctor-Labelled Holdout Test Evaluation (`150` `test` vignettes unrun), Live Gemini Benchmark & Real Human Usability Study | **PENDING** | `[facts.json:evaluation]`, `[evaluation/results/usability_eval.json]` |

## Deviations from `PROJECT_SPEC.md`
1. **Real 5-District OSM Facilities (`2,166` rows) instead of single synthetic pilot district**: While `PROJECT_SPEC.md:L2` specified one synthetic pilot district, default facility seeding was upgraded to `2,166` real OpenStreetMap facilities collected via Overpass across `5` districts (`Chennai`, `Tiruvallur`, `Kancheepuram`, `Chengalpattu`, `Ranipet`) with `confidence_tier`, `facility_class`, `pincode`, `sources_json`, `verified_by`, and `verified_at` (`alembic` `0004`) `[backend/app/core/config.py:L48-L56]`, `[backend/app/facilities/seed/facilities_districts.csv]`, keeping the 5-row synthetic facility set strictly as a test fixture `[backend/tests/fixtures/synthetic_facilities_fixture.csv]`.
2. **Extended Capability Taxonomy (`16` instead of `9`) & Need Mapper v2**: Expanded facility capabilities to include `cardiology`, `neurology`, `respiratory`, `toxicology`, `surgery`, `general_medicine`, and `opd_clinic`, mapping all `8` triage rule categories and `10` ontology body systems in `need_mapping.yaml` v2 `[facts.json:triage.need_mapping]`, `[backend/app/facilities/need_mapping.yaml]`.
3. **Clinician `registration_number` & Public `/trust-summary` Endpoint**: Added `users.registration_number` (`alembic` `0005`) and `GET /trust-summary` so Home truthfully displays `"Rules reviewed by <name, registration_number>"` only when registered clinician approvals exist (`"Clinical review in progress"` otherwise) `[backend/app/main.py:L184-L214]`, `[backend/app/models/auth.py:L58]`.
4. **Google OAuth Sign-In NOT Built (Password RBAC + Quiet `/signin` Router Page)**: Staff login uses PBKDF2-HMAC-SHA256 username/password JWT authentication (`/auth/login`) plus anonymous patient sessions (`/auth/anonymous`); Google OAuth ID-token sign-in was planned in discussion but deliberately excluded (`NOT_BUILT`) `[backend/app/api/auth.py]`, `[frontend/src/pages/SignInPage.tsx]`.
5. **Hospital Self-Update Link, Usability `/study` Route & Find Hospitals UI**: Added beyond the original must-list: signed token hospital self-reporting (`/hospital-update?token=...`), `/study` SUS capture page, `/hospitals` filtered directory, `/my-cases` empty state, and `lucide-react` hospital UI redesign `[frontend/src/pages/HospitalUpdatePage.tsx]`, `[frontend/src/pages/StudyPage.tsx]`, `[frontend/src/pages/FindHospitalsPage.tsx]`.
