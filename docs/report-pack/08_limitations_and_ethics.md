# 08 — Honest Limitations, Safety Boundaries, and Ethics

Every limitation below is verified directly against the current repository state (`facts.json` and configuration defaults).

## 1. Safety Claims NOT Made
- ArogyaPath is a **care-navigation decision-support research prototype**, NOT a cleared or certified medical device (`"Decision support only — not a medical diagnosis"`) `[README.md:L4]`, `[PROJECT_SPEC.md:L2]`.
- It does **not** diagnose illnesses, prescribe medications, triage live vitals from hardware sensors, manage live hospital bed capacity, or automatically dispatch 108 ambulances `[PROJECT_SPEC.md:L24]`, `[docs/ethics-and-limitations.md:L4,L17]`.

## 2. Data, Facility & Clinical Review Gaps (`PENDING`)
- **Zero real patient data (Invariant I5)**: All triage vignettes, households, scheme questions, usability logs, and user accounts are synthetic placeholders `[facts.json:datasets]`, `[docs/ethics-and-limitations.md:L7-L8]`.
- **All `45` triage rules are currently `status: draft`**: Every bundled YAML triage rule (`backend/app/triage/rules/*.yaml`) has `status: draft`, `reviewed_by: null`, and `source: TO VERIFY` (or placeholder guidelines) `[facts.json:triage.rules]`. In production (`ENVIRONMENT=production`), `resolve_allow_draft_rules()` excludes unapproved draft rules, requiring clinician sign-off via `/admin` before rules fire in production `[backend/app/triage/service.py:L44-L90]`.
- **All `2,166` real facilities are currently `confidence_tier: mapped`**: While `2,166` facilities across 5 Tamil Nadu districts were collected via OpenStreetMap Overpass, **0** facilities currently hold `verified` or `listed` status, only **77/2,166 (`3.6%`)** carry phone numbers, and only **20/2,166 (`0.9%`)** explicitly state `24/7` opening hours `[facts.json:datasets.facilities_real]`, `[data/reports/data_quality_report.md]`. Because `RED` primary recommendations require `verified` or `listed` `24x7` facilities, live Chennai emergency queries currently trigger fallback (`fallback_used=True`) and surface OSM hospitals under `mapped_call_to_confirm` until official CMCHIS/PM-JAY/TN Health lists are supplied in `data/raw/` or verified in `/admin` `[verified live API output on 127.0.0.1:8000]`.
- **Facility road travel estimates**: Without a live `OSRM_URL` routing engine, distances use haversine × `1.35` (`facility_road_factor`) at `35 km/h`, which is an approximation `[backend/app/core/config.py:L43-L45]`.
- **Scheme templates unverified (`cannot_tell` in prod)**: Bundled `backend/app/schemes/rules/{cmchis,mrmbs,pmjay}.yaml` use `status: draft` and `op: to_verify`, and `backend/app/schemes/corpus/` contains only `README.md` (`POST /schemes/ask` refuses until official documents are uploaded and indexed) `[facts.json:datasets.schemes]`, `[live API output]`.
- **Unreviewed Tamil translations**: Every Tamil string in `frontend/src/i18n/ta.json` (`223` keys), `ontology.yaml` (`70` items), `tanglish_lexicon.yaml` (`48` mappings), and `rules/*.yaml` (`45` messages) carries `review: "needed"` `[facts.json:triage]`, `[facts.json:datasets.i18n]`.

## 3. Model & Evaluation Limitations (`PENDING`)
- **Offline simulated LLM benchmarks**: Dev-split triage runs (`S0`, `S1`, `S3`, `A1`–`A4`) and Scheme RAG evaluation (`scheme_eval.json`) were recorded under `"model_version": "offline_simulated"`, not a live hosted LLM run `[facts.json:evaluation]`, `[evaluation/results/triage_S3_none_dev.json:L13]`.
- **Holdout test split & human studies unrun**: `evaluation/results/` contains **0** holdout `test`-split runs (`150` `test` vignettes), `0/100` completed human RAG hallucination annotations in `answers_for_annotation.csv`, and usability results (`usability_eval.json`) explicitly set `"synthetic_sample": true` `[facts.json:evaluation]`.

## 4. Privacy, Consent & Retention Architecture
- **Pseudonymous sessions & consent**: Anonymous patient tokens use random `anon_<uuid>` IDs (`120 min` expiry) paired with recorded `Consent(purpose="triage_navigation", text_version, granted)` rows (`403` when missing/withdrawn) `[backend/app/core/consent.py]`, `[backend/tests/test_consent.py]`.
- **Pre-LLM PII redaction**: `redact_pii()` masks emails, phones, 12-digit IDs, addresses, pincodes, and explicit names before sending free text to `LLMProvider` `[backend/app/llm/redaction.py]`.
- **Retention & append-only audit**: `purge_expired_triage_pii()` clears expired `raw_input`, `normalized_input`, and location keys after `TRIAGE_RETENTION_DAYS` (`30` default; `RETENTION_PURGE_ENABLED=false` by default in dev) while preserving anonymized rule/severity metrics `[backend/app/core/retention.py]`, `[backend/app/core/config.py:L80-L81]`.
