# 11 — Structured IEEE Conference Paper Inputs

This document extracts ready-to-draft IEEE paper inputs directly from [`facts.json`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json), [`00_overview.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/00_overview.md), [`03_triage_design.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/03_triage_design.md), and [`07_evaluation.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/07_evaluation.md). All figures/tables referenced below are already generated in [`figures/`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/).

---

## 1. Candidate Problem Statement & Contributions
- **Problem:** Bilingual patients in Tamil Nadu frequently describe acute symptoms in Tamil script or Romanized Tamil-English code-mixing (*Tanglish*, e.g., `"en appa ku nenju vali"`, `"kuzhanthaikku fits varuthu"`). On the synthetic `dev` benchmark (`n=150`), a simulated zero-shot LLM baseline (`S0`) achieved `0.4000` RED recall on Tanglish versus `1.0000` on Tamil and `0.8000` on English, with `0.2667` overall under-triage [`facts.json:evaluation.triage_dev_runs.S0_none_dev`]. Furthermore, distance-only hospital selection selected an appropriate capability-matched facility only `20%` of the time (`top-1`) on synthetic emergency routing scenarios [`facts.json:evaluation.facility_eval`].
- **Implemented Architectural Contributions (Software-Verified):**
  1. **Rules-First Bilingual Triage Pipeline with Formal Safety Invariants (`I1`–`I5`):** A negation-aware, spacing-tolerant keyword layer (`21` entries, `180` phrases across EN/TA/Tanglish) + `48`-term Tanglish normalizer + `45`-rule deterministic engine over a `70`-symptom closed ontology + escalate-only LLM guard (`LLMEscalationSchema` cannot lower labels or output severity levels) + anti-false-reassurance guard (`I3`) [`facts.json:triage`], [`03_triage_design.md`].
  2. **Provenance-Strict Public Facility Navigation Across 5 TN Districts:** `2166` OpenStreetMap-sourced facilities across Chennai (`921`), Chengalpattu (`398`), Kancheepuram (`353`), Tiruvallur (`269`), and Ranipet (`225`), deduplicated within `100 m` (`1944` merges) without inferring clinical capabilities from hospital names (`mapped: 2166`, `verified: 0`, `open_24x7: 20`) and sub-`300 ms` in-memory `GET /emergency/nearest` (`12.32 ms` live API check) [`facts.json:datasets.facilities_real`], [`04_data.md`], [`09_demo_script.md`].
  3. **Grounded Hybrid Scheme Navigator & Refusal-Aware RAG:** Deterministic YAML eligibility evaluator + FAISS/BM25 RAG returning citations + page numbers or an explicit non-answering refusal (`correct_refusal_rate: 0.95` on synthetic corpus) [`facts.json:evaluation.scheme_eval`].
  4. **Offline-First ASHA Continuum & Tamper-Evident Audit:** IndexedDB/local queue + idempotent `POST /sync/batch`, bilingual PDF/QR referral slips, and SHA-256 hash-chained `audit_log` across `47` API endpoints and `16` relational tables [`facts.json:api_and_schema`], [`02_modules.md`].

---

## 2. Draft Methodology & Experimental Setup Notes (Strict Honesty)
- **Software Verification Status:** Full backend unit/integration suite (`170` passed), evaluation self-checks (`7` passed), Hypothesis property tests (`75` randomized state-transition checks), and Playwright E2E + `axe-core` accessibility tests are green [`06_testing.md`].
- **What Must Be Disclosed in Experimental Setup / Limitations:**
  - All `dev` LLM results (`S0`, `S1`, `S3`, `S3_A1..A4`, `RAG`) used deterministic offline simulation (`sim-gemini-v1` / `offline_simulated`); live `GEMINI_API_KEY` runs and the `150`-case `test` split are **PENDING** [`07_evaluation.md`].
  - All `45` triage YAML rules are currently `draft` (`source: "TO VERIFY"`, `reviewed_by: null`); `70/70` ontology Tamil labels, `48/48` lexicon rows, and `223/223` i18n strings carry `review: "needed"` [**PENDING**] [`facts.json:triage`, `datasets.i18n`].
  - Facility capability routing evaluation (`n=50`, `0.90` vs `0.20` Top-1) ran against synthetic Trichy capability fixtures rather than the unverified (`mapped`-only) 5-district OSM seed [`04_data.md`], [`07_evaluation.md`].
  - Scheme Q&A human faithfulness annotations (`0/100`), real scheme PDFs (`0` in production `corpus/`), and real human SUS usability testing (`usability_sample.csv` has `synthetic_sample: true`) are **PENDING** [`07_evaluation.md`].

---

## 3. Ready-Made Figures & LaTeX Tables Index
| Asset Path | Paper Role |
|---|---|
| [`figures/fig_system_context.png`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_system_context.png) (`.svg`) | System Context diagram (Patient, ASHA, Clinician, Admin, Offline Storage, FastAPI, Postgres, Gemini) |
| [`figures/fig_triage_pipeline.png`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_triage_pipeline.png) (`.svg`) | Safety-gated hybrid triage pipeline (`I1`–`I3`) |
| [`figures/fig_request_sequences.png`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_request_sequences.png) (`.svg`) | Zero-gate Emergency 108 vs Consent-gated Triage & Refusal-aware Scheme sequences |
| [`figures/fig_deployment.png`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/fig_deployment.png) (`.svg`) | Docker Compose & PWA deployment architecture |
| [`evaluation/results/fig_script_gap.pdf`](file:///b:/Semester-8/Project/arogyapath/evaluation/results/fig_script_gap.pdf) | Per-language RED recall gap (`en` / `ta` / `tanglish`) across `S0`–`S3` |
| [`figures/table_eval_triage_dev.tex`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/table_eval_triage_dev.tex) (`.csv`) | Booktabs table of `S0`–`S3` + `A1`–`A4` on `dev` (`n=150`) |
| [`figures/table_eval_subsystems.tex`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/table_eval_subsystems.tex) (`.csv`) | Booktabs table of Scheme, Facility, and synthetic Usability benchmarks |
| [`figures/table_triage_rules_summary.tex`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/table_triage_rules_summary.tex) (`.csv`) | Booktabs table of `45` YAML triage rules across `8` clinical categories |
| [`figures/table_facilities_districts.tex`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/table_facilities_districts.tex) (`.csv`) | Booktabs table of `2166` OSM facilities across 5 Tamil Nadu districts |
| [`figures/table_stack_versions.tex`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/table_stack_versions.tex) (`.csv`) | Booktabs table of verified backend/frontend dependency versions |
| [`figures/screens/`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/screens/README.md) | `44` Desktop/Mobile bilingual UI captures for System Prototype figure |
