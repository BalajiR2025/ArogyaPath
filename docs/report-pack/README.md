# ArogyaPath Report & IEEE Paper Fact Pack (`docs/report-pack/`)

This directory contains a strictly evidence-backed factual inventory of **ArogyaPath** as actually built, generated without modifying application code, rules, ontology, or datasets.

- **Single source of numerical truth:** [`facts.json`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json), regenerated deterministically by running:
  ```bash
  python docs/report-pack/generate_facts.py
  ```
- **Honesty Policy:** Every quantitative claim carries its source reference in brackets (`[file:symbol]`, `[facts.json:key]`, or command output). Unapproved rules, synthetic datasets, offline-simulated LLM baselines, and unrun human/test-split evaluations are explicitly marked `PENDING`, while unimplemented spec additions (Google Sign-In / allowlist / `DELETE /me`) are marked `NOT_BUILT`.

---

## Inventory of Deliverables

| File | Contents |
|---|---|
| [`generate_facts.py`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/generate_facts.py) | Reproducible introspection script generating `facts.json` and 6 CSV/LaTeX `booktabs` tables in `figures/` |
| [`facts.json`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json) | Machine-readable ground truth (`47` endpoints, `16` DB tables, `45` rules, `70` symptoms, `2,166` facilities, dev eval metrics) |
| [`00_overview.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/00_overview.md) | Purpose, problem statement, system boundaries, readiness table, and `PROJECT_SPEC.md` deviations |
| [`01_architecture.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/01_architecture.md) | System context, triage pipeline, request sequences, deployment Mermaid diagrams, and verified stack versions |
| [`02_modules.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/02_modules.md) | Module-by-module design (`M1`–`M10` + LLM redaction): files, I/O, safety mechanisms, and test coverage |
| [`03_triage_design.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/03_triage_design.md) | Step-by-step pipeline, invariants `I1`–`I5`, `11` clarifying questions, category breakdown, and 45-rule appendix |
| [`04_data.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/04_data.md) | 5-district OSM facilities (`2,166`), deduplication, compliance, clinical YAMLs, scheme templates, and synthetic eval datasets |
| [`05_api_and_schema.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/05_api_and_schema.md) | Complete reference of all `47` FastAPI routes, all `16` relational tables, columns, foreign keys, and `5` Alembic migrations |
| [`06_testing.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/06_testing.md) | Fresh test results (`170` backend pytest, `7` eval pytest, `17` Playwright+axe, Vite build, saved mobile Lighthouse) |
| [`07_evaluation.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/07_evaluation.md) | Dev triage baselines (`S0`–`S3`), ablations (`A1`–`A4`), per-language metrics, scheme/facility/synthetic SUS tables, and `PENDING` items |
| [`08_limitations_and_ethics.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/08_limitations_and_ethics.md) | Safety claims not made, synthetic/unverified limitations, privacy redaction, consent, and retention bounds |
| [`09_demo_script.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/09_demo_script.md) | Executed 5-minute walkthrough (`app.triage.cli` + live API Scenarios A/B/C, `/emergency/nearest`, `/schemes/ask`) |
| [`10_claims_ledger.csv`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/10_claims_ledger.csv) | `23`-row structured claims ledger mapping each claim (`C01`–`C23`) to exact scope, source, and verification status |
| [`11_paper_inputs.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/11_paper_inputs.md) | Structured IEEE conference paper contributions, honest setup disclosures, and LaTeX figure/table index |
| [`12_review_report_input.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/12_review_report_input.md) | Chapter-by-chapter project report inputs (Chapters 1–5) grounded in verified artifacts |
| [`figures/`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/) | Rendered SVG/PNG diagrams (`fig_*.{svg,png}`), 6 CSV+LaTeX `booktabs` tables (`table_*.{csv,tex}`), and `screens/` (`44` UI PNGs + README) |
