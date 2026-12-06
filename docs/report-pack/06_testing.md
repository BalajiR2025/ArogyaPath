# 06 — Automated Verification, Testing & Accessibility

Every test suite below (backend `pytest`, evaluation `pytest`, frontend ESLint + TypeScript + Vite build, and Playwright + `@axe-core/playwright`) was freshly executed in this session after zero application/data changes, alongside inspection of the saved Lighthouse mobile audit report.

---

## 1. Fresh Verification Summary

| Suite / Check | Exact Command Run | Outcome & Timing | Scope / Conditions |
|---|---|---|---|
| Backend `pytest` | `cd backend; pytest -q` (`BypassSandbox`) | **170 passed, 4 warnings in 20.61s** (exit `0`) | `82` test functions across `23` files [`facts.json:tests_inventory`] expanding to `170` parametrized cases (`test_rules_all.py` runs `2` cases × `45` rules = `90`, plus `75`-example Hypothesis invariant test in `test_invariants_and_questions.py`) |
| Evaluation `pytest` | `pytest evaluation/tests -v` (`BypassSandbox`) | **7 passed in 4.12s** (exit `0`) | Metrics vs hand-computed values, fixed-seed bootstrap reproducibility, dataset loaders, `test`-split holdout guard, disk LLM cache & ablations, scheme/facility/usability/table scripts |
| Frontend Lint & Build | `cd frontend; npm run lint; npm run build` | **0 lint errors, 0 TS errors, built in 3.99s** (exit `0`) | ESLint + `tsc -b` + Vite `6.4.6` (`2274` modules) + Workbox PWA (`generateSW`, `16` precache entries, `639.08 KiB`) |
| Frontend E2E & Axe | `cd frontend; npx playwright test --reporter=list` (`BypassSandbox`) | **17 passed in 34.3s** (exit `0`) | `11` tests in `tests/app.spec.ts` + `6` tests in `tests/e2e_demos_and_drills.spec.ts`; uses Chromium with mocked/local preview/API backend [`test_spec_files`] |
| Mobile Lighthouse Audit | Saved artifact `frontend/node_modules/.tmp/lighthouse-mobile.json` | **Accessibility: `100` (`1.0`), Performance: `98` (`0.98`)** | Run earlier (`2026-12-06T05:48:59.247Z`) against Vite preview (`http://127.0.0.1:4180/`) over the unchanged UI build (`best-practices`/`seo` categories not audited in that run) |

### Backend Warnings Observed (`4` DeprecationWarnings, `0` Failures)
1. `reportlab/lib/rl_safe_eval.py:11`: `DeprecationWarning: ast.NameConstant is deprecated` (upstream `reportlab 4.1.0` under Python `3.13.1`).
2. `backend/app/api/admin_rules.py:154`, `406`, and `fastapi/routing.py:352`: `StarletteDeprecationWarning: 'HTTP_422_UNPROCESSABLE_ENTITY' is deprecated. Use 'HTTP_422_UNPROCESSABLE_CONTENT' instead`.

---

## 2. Backend & Evaluation Test Inventory (`82` + `7` Functions)

Per [`facts.json:tests_inventory`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json):

| Area / File | Function Count | Key Coverage Highlights |
|---|---:|---|
| `backend/tests/triage/test_rules_all.py` | 3 | Parametrized `fires` (`45`) & `does_not_fire` (`45`) per YAML rule + high-risk `AMBER -> RED` escalation |
| `backend/tests/triage/test_invariants_and_questions.py` | 3 | Invariant `I3` (`GREEN` blocked if incomplete/open questions), max-3 deterministic questions, `75`-example Hypothesis monotonicity (`I1`) |
| `backend/tests/triage/test_keywords.py` | 4 | Unicode NFC Tamil preservation, EN/TA/Tanglish negation isolation across clauses, spacing tolerance, substring word-boundary (`fits` vs `benefits`) |
| `backend/tests/triage/test_ontology_and_loader.py` | 3 | YAML schema completeness across ontology, keywords, lexicon, rules |
| `backend/tests/triage/test_service_and_api.py` | 4 | Full `/triage/start` -> `/answer` -> `/result`, consent enforcement, `I2` fallback on LLM error |
| `backend/tests/triage/test_dev_vignettes_and_cli.py` | 4 | CLI smoke checks and `vignettes_dev.csv` (`60` rows) baseline checks |
| `backend/tests/llm/test_extraction_escalation_and_normalise.py` | 4 | Closed-ontology filtering, `LLMEscalationSchema` rules-only mapping, lexicon normalization |
| `backend/tests/llm/test_providers_and_redaction.py` | 7 | Regex PII redaction, timeout/invalid-JSON `I2` fallback, prompt-injection resistance |
| `backend/tests/facilities/test_importer_and_need_mapper.py` | 3 | CSV importer validation + `need_mapping.yaml` completeness |
| `backend/tests/facilities/test_real_facilities_and_directory.py` | 7 | 100 m deduplication & uncertain queue, strict no-name-inference, `RED` excludes `mapped` primaries, directory filters, `/admin/facilities/{id}/verify` |
| `backend/tests/facilities/test_recommender_and_api.py` | 5 | `< 300 ms` `GET /emergency/nearest` SLA & capability ranking |
| `backend/tests/schemes/test_eligibility.py` | 3 | Deterministic eligibility + `to_verify -> cannot_tell` |
| `backend/tests/schemes/test_corpus_rag_and_refusals.py` | 1 | Hybrid BM25+FAISS citation & `< 0.35` threshold refusal |
| `backend/tests/schemes/test_card_pdf_and_api.py` | 2 | Tamil/English ReportLab QR card generation & `/schemes/*` endpoints |
| `backend/tests/pathway/test_state_machine_and_reminders.py` | 2 | 9-state pathway transitions + APScheduler follow-up reminder jobs |
| `backend/tests/pathway/test_asha_sync_and_slip_pdf.py` | 1 | Idempotent `/sync/batch` + bilingual referral `slip.pdf` |
| `backend/tests/admin/test_admin_portal.py` | 6 | Admin draft creation vs Clinician-only approval (`403` isolation), diffs, dry-run, CSV export |
| `backend/tests/test_app_and_seed.py` | 3 | App boot, `/health`, `/version`, `/trust-summary`, idempotent seeding |
| `backend/tests/test_audit.py` | 4 | SHA-256 chain integrity + SQLite/ORM tamper rejection on `UPDATE`/`DELETE` |
| `backend/tests/test_consent.py` | 3 | Consent grant/withdraw enforcement (`I5`) |
| `backend/tests/test_migrations.py` | 1 | Clean Alembic upgrade (`0001`–`0005`) |
| `backend/tests/test_security.py` | 4 | RBAC checks, JWT validation, rate/payload middleware, security headers |
| `backend/tests/test_security_retention_and_scenarios.py` | 5 | `TRIAGE_RETENTION_DAYS` purge & E2E API scenarios |
| `evaluation/tests/test_evaluation.py` | 7 | Hand-computed metrics, bootstrap CI, loaders, holdout guard, cache, ablations |

---

## 3. Playwright E2E & Accessibility Suite (`17` Tests, All Passed)

Executed via `npx playwright test --reporter=list` in `34.3s` (`frontend/tests/`):

### `frontend/tests/app.spec.ts` (`11` tests)
1. `i18n ta.json and en.json have identical keys and every Tamil string is marked review: needed` (`90ms`)
2. `cold start Call 108 visible in 1 tap, SOS >= 30% viewport, and Tamil/English toggle works` (`6.4s`)
3. `offline mode renders SOS screen with cached facilities and stale banner` (`793ms`)
4. `voice fallback to typing when SpeechRecognition unavailable + full consent/triage/result/schemes + axe` (`4.8s`)
5. `ASHA offline-to-online flow queues household, member, and rules-only triage with Pending badge and syncs` (`2.5s`)
6. `Admin / Clinician portal rules lifecycle, facilities table, audit verify, and axe accessibility` (`2.5s`)
7. `Public hospital self-report page updates 24x7 and bed note with zero axe violations` (`1.4s`)
8. `Usability /study page times task, computes SUS score without PII, and passes axe` (`1.8s`)
9. `Find Hospitals directory filters, OSM attribution, Sign In, and My Cases empty state pass axe` (`3.2s`)
10. `Fresh browser sessions submit Tamil, Tanglish, and English symptoms and reach Result screen` (`3.8s`)
11. `Triage UI distinguishes 401, 403, 422, 500 HTTP errors and network failures while preserving Call 108` (`2.1s`)

### `frontend/tests/e2e_demos_and_drills.spec.ts` (`6` tests)
1. `Demo Scenario (a): Tamil chest pain with sweating -> RED and cardiac facility` (`4.1s`)
2. `Demo Scenario (b): Tanglish child having fits -> RED and paediatric need` (`1.3s`)
3. `Demo Scenario (c): Bleeding in pregnancy -> RED and maternity capability` (`1.5s`)
4. `Demo Scenario (d): Household asks about scheme -> eligibility, citations, checklist` (`1.1s`)
5. `Demo Scenario (e): Offline emergency screen after network cut shows cached SOS + stale banner` (`771ms`)
6. `Failure Drills: LLM down, DB slow, no location permission, voice unavailable all reach Call 108` (`1.7s`)
