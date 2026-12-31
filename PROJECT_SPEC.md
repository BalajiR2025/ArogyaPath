# ArogyaPath specification
Purpose: care navigation for rural and underserved patients across 20 northern districts of Tamil Nadu (`SERVICE_DISTRICTS` in config). Decision-support research prototype, not a medical device. Synthetic patient data only.
Problem: fragmented systems, language and literacy barriers, low scheme awareness, no guided path from symptom to treatment.
Core idea: a deterministic safety layer decides emergencies; the LLM only extracts symptoms and can only ESCALATE; schemes and facilities come from verified data with sources.

Modules
M1 Input/language: text+voice (Web Speech API ta-IN/en-IN), Tamil/English UI, Tanglish normalisation, TTS read-out.
M2 Emergency Mode: SOS screen, tel:108 link, location share, offline cache, ranked facilities, max 3 taps.
M3 Triage: keyword short-circuit, normalise, LLM extraction into closed ontology JSON, YAML red-flag rules, adaptive clarifying questions (configurable limit, default 8; RED stops questions immediately), escalate-only LLM check, fail-safe defaults.
M4 Facilities: capability table, hard filter on capability, then distance, then scheme coverage, last_verified shown.
M5 Schemes: YAML eligibility rules per scheme (with source_url, last_verified), RAG over official documents with citations, document checklist, printable readiness card.
M6 Pathway: case timeline (triage, transport, admission, claim, discharge, follow-up), reminders, printable slip.
M7 ASHA mode: worker login, households and members, several cases, offline queue and sync.
M8 Admin/clinician portal: rule review, approve, version; facility updates; scheme doc upload.
M9 Safety/privacy/audit: consent, pseudonymous IDs, append-only audit log, disclaimers.
M10 Evaluation harness: gold sets, baselines S0 plain LLM, S1 guideline-prompt LLM, S2 rules only, S3 full system; ablations; metrics; LaTeX tables.

Triage pipeline: capture -> keyword short-circuit (ta/en/Tanglish) -> normalise -> LLM extract (schema-validated) -> rules -> adaptive questions (default max 8; RED stops immediately) -> escalate-only LLM check -> output (level, reasons, rule IDs, action, facilities).
Levels: RED call 108 now; AMBER reach a facility within hours; GREEN home care with warning signs.
Invariants: I1 LLM never lowers level. I2 LLM failure leads to rules+keywords, AMBER minimum. I3 GREEN only if extraction complete, no rule fired, no open question. I4 every result audit-logged with rule IDs and versions. I5 no real patient data.

Stack: React+Vite+TypeScript+Tailwind PWA (i18next, Leaflet/OSM); FastAPI, Pydantic v2, SQLAlchemy 2, Alembic; SQLite dev / PostgreSQL deploy; LLM provider interface (Gemini + Ollama); multilingual sentence-transformers + FAISS; pytest, Hypothesis, Playwright; Docker Compose; GitHub Actions.
Tables: users, consents, households, members, cases, triage_sessions, rule_hits, rules, facilities, facility_capabilities, schemes, scheme_rules, scheme_chunks, pathway_steps, reminders, audit_log.
Tiers: Must F1-F9, Should F10-F15, Stretch F16-F19. Out of scope: real patient data, live bed data, IVR, payments, diagnosis.
Evaluation: 300 triage vignettes (100 Tamil, 100 English, 100 Tanglish), 150 household profiles, 100 scheme questions, 50 facility scenarios, 20-30 usability sessions. Headline metric: RED recall.
