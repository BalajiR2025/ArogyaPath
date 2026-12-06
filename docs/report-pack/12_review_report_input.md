# 12 — University Final-Year Project Report Inputs

Structured chapter-by-chapter factual building blocks mapped to standard university engineering project report sections. Every statement traces back to [`facts.json`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json) and the companion files in `docs/report-pack/`.

---

## Chapter 1: Introduction & Objectives
- **Domain Problem:** Patients and Accredited Social Health Activists (ASHAs) in Tamil Nadu need immediate red-flag navigation, capability-matched public/private hospital discovery, and trustworthy government health scheme guidance across English, Tamil, and mixed Tamil-English (*Tanglish*), including on low-connectivity mobile connections [`00_overview.md`].
- **Scope Implemented:**
  - Safety-critical rules-first emergency triage with explicit consent (`I5`) and non-clinical navigation boundaries (no diagnosis, no prescriptions, `108` emergency bypass) [`00_overview.md`], [`03_triage_design.md`].
  - Five-district real facility index (`2166` OSM facilities across Chennai, Chengalpattu, Kancheepuram, Tiruvallur, Ranipet) with strict `verified` / `listed` / `mapped` provenance tiers [`04_data.md`].
  - Grounded government scheme eligibility + citation-enforced Q&A (`cmchis`, `mrmbs`, `pmjay`) and ASHA offline-sync pathway slips (`PDF + QR`) [`02_modules.md`].

## Chapter 2: System Architecture & Technology Stack
- **Architecture Diagrams:** Embed [`fig_system_context.png`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_system_context.png), [`fig_triage_pipeline.png`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_triage_pipeline.png), [`fig_request_sequences.png`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_request_sequences.png), and [`fig_deployment.png`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_deployment.png) [`01_architecture.md`].
- **Exact Versions (`table_stack_versions.tex` / `facts.json:stack`):** Python `3.13.1`, FastAPI `0.141.1`, Pydantic `2.13.4`, SQLAlchemy `2.0.54`, Alembic `1.20.0`, `faiss-cpu 1.16.1`, `sentence-transformers 6.3.0`, APScheduler `3.11.3`, `reportlab 4.1.0`, React `19.3.1`, TypeScript `5.9.3`, Vite `6.4.6`, Tailwind CSS `4.3.5`, Leaflet `1.9.4`, `i18next 24.2.3`, `vite-plugin-pwa 0.21.2`, Postgres `postgres:16-alpine`.

## Chapter 3: Module Design, Algorithms & Database Schema
- **Modules Covered (`02_modules.md`):**
  1. Bilingual Input & Tanglish Lexicon (`48` lexicon pairs, `33` connectors, `21` negation-aware keyword groups).
  2. Emergency Mode (`GET /emergency/nearest`, zero auth/consent barrier, `< 300 ms` SLA, observed `12.32 ms`).
  3. Deterministic Rule Engine (`45` rules, `70`-symptom ontology, `11` clarifying questions, `I1`–`I5` guarantees) [`03_triage_design.md`].
  4. Optional LLM Layer (`redaction.py` PII stripping, `extract_v1.txt`, `escalate_v1.txt`, `normalise_v1.txt`, `rag_v1.txt`, fail-safe `I2`).
  5. Facility Recommender (`need_mapping.yaml` `v2`, `16` capabilities, `10` needs, Haversine ranking + `RED` mapped-tier exclusion fallback).
  6. Scheme Eligibility & Hybrid RAG (`eligibility.py`, `rag.py` with FAISS + BM25, `card.py` PDF/QR).
  7. Pathway Tracker & Offline ASHA Sync (`/cases/{id}/steps`, `/sync/batch`, `slip.pdf`).
  8. Admin & Clinician Governance Portal (`draft -> in_review -> approved -> retired` lifecycle + registration number display + facility verify).
  9. Security, Consent, Retention & SHA-256 Hash-Chained Audit Log (`/admin/audit-log/verify`).
- **Database Schema (`05_api_and_schema.md`):** `16` normalized tables (`consents`, `users`, `households`, `members`, `facilities`, `facility_capabilities`, `rules`, `triage_sessions`, `rule_hits`, `cases`, `pathway_steps`, `reminders`, `schemes`, `scheme_rules`, `scheme_chunks`, `audit_log`), `5` Alembic migrations, `47` FastAPI routes.

## Chapter 4: Verification, Testing & Results
- **Automated Test Evidence (`06_testing.md`):**
  - Backend pytest (`170` passed), Evaluation harness pytest (`7` passed), Frontend ESLint + TypeScript + Vite build (`0` errors), Playwright E2E & `axe-core` accessibility suite [`06_testing.md`].
- **Evaluation Tables (`07_evaluation.md`):**
  - Triage `dev` benchmark (`n=150`): `S2` & `S3` achieve `0.9333` RED recall and `0.0267` under-triage vs `S0` `0.7333` RED recall and `0.2667` under-triage (offline simulated LLM).
  - Ablation `S3_A3` demonstrates `I2`/`I3` reduces under-triage by `20.66` percentage points (`0.2333 -> 0.0267`).
  - Facility synthetic routing benchmark (`n=50`): `0.90` Top-1 appropriateness vs `0.20` nearest-first baseline.
- **UI Redesign & Walkthrough (`09_demo_script.md`, `figures/screens/`):** `44` Desktop & Mobile EN/TA screenshots covering patient and staff portals.

## Chapter 5: Limitations, Ethics & Future Work (`PENDING` / `NOT_BUILT` Checklist)
- State clearly all items marked `PENDING` or `NOT_BUILT` in [`08_limitations_and_ethics.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/08_limitations_and_ethics.md):
  1. Clinical approval of `45` draft triage rules (`0/45` approved) and native Tamil sign-off (`70` ontology, `45` rules, `48` Tanglish lexicon, `223` UI keys).
  2. Official CMCHIS/PM-JAY/TN Govt/ABDM manual facility imports & hospital phone/24x7 verification (`2166/2166` facilities currently `mapped`, `3.6%` phone, `0.9%` 24x7).
  3. Real official government PDFs for `schemes/corpus/` (`3` YAML templates still `TO VERIFY`).
  4. Live Gemini evaluation on `dev`, one-shot locked `test` split (`n=150`), human RAG annotation (`0/100`), and IRB-approved human usability study (`usability_sample.csv` is synthetic).
  5. Google Sign-In + `role_allowlist` + `DELETE /me` (`NOT_BUILT`, omitted from `PROJECT_SPEC.md` baseline).
