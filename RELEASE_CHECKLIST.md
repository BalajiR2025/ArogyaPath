# ArogyaPath Release Checklist

Complete every item below before enabling `ENVIRONMENT=production` or serving real pilot users (synthetic data remains enforced unless an approved clinical governance IRB/DPIA is attached).

- [ ] **All Automated Tests Pass**
  - [ ] Backend unit, property-based (Hypothesis), security, retention, migration, and scenario tests pass (`cd backend && pytest`).
  - [ ] Evaluation harness tests pass (`pytest evaluation/tests`).
  - [ ] Frontend ESLint, TypeScript build, PWA service-worker generation, and Playwright + axe-core E2E suite pass (`cd frontend && npm run lint && npm run build && npx playwright test`).
- [ ] **Clinical Rules Review & Governance**
  - [ ] All active clinical triage rules in `backend/app/triage/rules/*.yaml` (currently 45 `status: draft`) are reviewed and moved to `status: approved` by an authenticated `clinician` via `/admin` (or explicitly documented as draft-only non-production research mode).
  - [ ] Production environment sets `ENVIRONMENT=production` and `ALLOW_DRAFT_RULES=false`.
  - [ ] Scheme eligibility rules (`backend/app/schemes/rules/*.yaml`) verified against official Tamil Nadu / NHA circulars (currently `TO VERIFY` / `draft`).
- [ ] **Tamil Localization & Clinical Sign-off**
  - [ ] Every string in `frontend/src/i18n/ta.json`, `backend/app/triage/ontology.yaml`, `keywords.yaml`, and `tanglish_lexicon.yaml` audited by a native Tamil clinician (`review: "needed"` cleared after sign-off).
- [ ] **Data Freshness (`last_verified`) & Sources**
  - [ ] Official district facility CSV imported with current `last_verified` timestamps (`<= 30` days / `green` freshness in `/admin`).
  - [ ] Official scheme PDFs uploaded via `/admin` (`POST /admin/schemes/docs`) with valid `source_url` and `last_verified` dates; FAISS index rebuilt cleanly.
- [ ] **Evaluation Locked Test Split**
  - [ ] Live LLM provider configured (`--provider gemini` or `--provider ollama`) and dev runs regenerated with unchanged rules/prompts.
  - [ ] Locked test split executed with `python -m evaluation.run_triage_eval --system S3 --ablation none --split test --confirm-final`, SHA-256 hashes verified, human hallucination annotation completed on `answers_for_annotation.csv`, and LaTeX tables/PDF figures regenerated via `python -m evaluation.make_tables --split test`.
- [ ] **Security, Privacy, and Secrets Hygiene**
  - [ ] Repository scanned for committed secrets, `.env` files, or API keys (`JWT_SECRET`, `GEMINI_API_KEY`, `TWILIO_*`, `SEED_*_PASSWORD` supplied solely via host environment variables).
  - [ ] Rate limiting (`RATE_LIMIT_ENABLED=true`), request size limits (`MAX_REQUEST_BYTES`), security headers, and triage retention purge (`TRIAGE_RETENTION_DAYS`, `RETENTION_PURGE_ENABLED=true`) enabled in production config.
  - [ ] Dependency audits (`npm audit` and `pip-audit -r backend/requirements.txt`) reviewed and critical/high advisories resolved (`docs/dependency-audit.md`).
