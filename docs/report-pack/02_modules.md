# 02 — System Modules Reference

All numbers and file references below come directly from source code and [facts.json](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json).

---

## 1. Input, Bilingual UI & Voice/TTS (`M1`)
- **Purpose**: Provide Tamil-default (`lang="ta"`) and English (`lang="en"`) access with large accessible targets (`min-h-[56px]`), `A/A+/A++` font scaling, Tanglish input normalisation, Web Speech voice capture, and speech synthesis read-out `[frontend/src/components/Layout.tsx]`, `[frontend/src/index.css]`, `[frontend/src/services/speech.ts]`.
- **Key Files**: [i18n/ta.json](file:///b:/Semester-8/Project/arogyapath/frontend/src/i18n/ta.json) (`223` strings, all `review: "needed"`), [i18n/en.json](file:///b:/Semester-8/Project/arogyapath/frontend/src/i18n/en.json) (`223` strings), [Layout.tsx](file:///b:/Semester-8/Project/arogyapath/frontend/src/components/Layout.tsx), [tokens.ts](file:///b:/Semester-8/Project/arogyapath/frontend/src/design/tokens.ts), [speech.ts](file:///b:/Semester-8/Project/arogyapath/frontend/src/services/speech.ts).
- **Inputs & Outputs**: Accepts Tamil, English, or Tanglish free text or speech recognition transcripts (`ta-IN`/`en-IN`), gracefully falling back to text input when `SpeechRecognition` is unavailable; outputs accessible HTML and Web Speech read-out (`speakAloud`).
- **Safety Behaviour**: Keeps Tamil font size at least as large as English (`1.03125rem`, `line-height: 1.62`), disables animations under `prefers-reduced-motion`, enforces identical nested translation keys between `ta.json` and `en.json` `[frontend/src/index.css]`, `[frontend/tests/app.spec.ts:L504]`.
- **Covering Tests**: `frontend/tests/app.spec.ts` (`i18n` key parity + review check; voice fallback test; axe checks on every screen).

## 2. Emergency Mode (`M2`)
- **Purpose**: Provide immediate, zero-auth, zero-consent, 1-tap SOS guidance (`tel:108`), SMS GPS coordinate sharing, symptom-need re-ranking, and offline cached 24x7 hospitals `[frontend/src/pages/EmergencyPage.tsx]`, `[backend/app/api/facilities.py]`.
- **Key Files**: [EmergencyPage.tsx](file:///b:/Semester-8/Project/arogyapath/frontend/src/pages/EmergencyPage.tsx), [offlineCache.ts](file:///b:/Semester-8/Project/arogyapath/frontend/src/services/offlineCache.ts), [vite.config.ts](file:///b:/Semester-8/Project/arogyapath/frontend/vite.config.ts) (`NetworkFirst` Workbox cache).
- **Inputs & Outputs**: `GET /emergency/nearest?lat=&lon=&need=&limit=` -> returns `recommendations` (tier-filtered `verified`/`listed` `24x7` facilities), `mapped_call_to_confirm`, `fallback_used`, and `elapsed_ms`.
- **Safety Behaviour**: SOS card always renders first (`>=30%` viewport height on desktop Home) plus a sticky `Emergency 108` header CTA and mobile bottom SOS tab; offline mode displays cached hospitals with an explicit stale timestamp banner (`data-testid="offline-cache-banner"`) `[frontend/src/pages/HomePage.tsx]`, `[frontend/src/pages/EmergencyPage.tsx]`.
- **Covering Tests**: `frontend/tests/app.spec.ts` (`cold start Call 108`, `offline mode`), `frontend/tests/e2e_demos_and_drills.spec.ts` (`Demo Scenario (e)` + `Failure Drills`), `backend/tests/facilities/test_recommender_and_api.py::test_facilities_api_and_emergency_nearest_under_300ms`.

## 3. Deterministic Triage Engine (`M3`)
- **Purpose**: Assess symptom urgency into `RED`, `AMBER`, or `GREEN` using deterministic rules, negation-aware keyword matching, Tanglish normalisation, closed-ontology extraction, clarifying questions, and invariants `I1`–`I4` `[backend/app/triage/service.py]`.
- **Key Files**: [service.py](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/service.py), [engine.py](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/engine.py), [keywords.py](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/keywords.py), [normalise.py](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/normalise.py), [questions.py](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/questions.py), [ontology.yaml](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/ontology.yaml), [cli.py](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/cli.py).
- **Inputs & Outputs**: `POST /triage/start` (`TriageStartRequest`) & `POST /triage/{session_id}/answer` -> returns `TriageResultResponse` (`level`, `reasons`, `rule_hits`, `open_questions`, `llm_used`, `llm_status`, `latency_ms`).
- **Safety Behaviour**: Keyword `RED` short-circuit bypasses LLM latency; LLM failure/timeout/bad JSON falls back to `rules+keywords >= AMBER` (`I2`); `GREEN` requires complete extraction, zero non-GREEN hits, and zero open questions (`I3`); production ignores unapproved draft rules (`resolve_allow_draft_rules`) `[facts.json:triage]`.
- **Covering Tests**: `backend/tests/triage/*.py` (`6` test files), `frontend/tests/app.spec.ts` (`401`/`403`/`422`/`500`/network error distinction & Tamil/Tanglish/English flows).

## 4. LLM Provider & PII Redaction Layer
- **Purpose**: Isolate outbound LLM calls behind a strict JSON-schema provider interface (`GeminiProvider`, `OllamaProvider`, `FakeProvider`) with pre-call regex PII scrubbing `[backend/app/llm/]`.
- **Key Files**: [base.py](file:///b:/Semester-8/Project/arogyapath/backend/app/llm/base.py), [gemini.py](file:///b:/Semester-8/Project/arogyapath/backend/app/llm/gemini.py), [ollama.py](file:///b:/Semester-8/Project/arogyapath/backend/app/llm/ollama.py), [extraction.py](file:///b:/Semester-8/Project/arogyapath/backend/app/llm/extraction.py), [escalate.py](file:///b:/Semester-8/Project/arogyapath/backend/app/llm/escalate.py), [redaction.py](file:///b:/Semester-8/Project/arogyapath/backend/app/llm/redaction.py), [prompts/*.txt](file:///b:/Semester-8/Project/arogyapath/backend/app/llm/prompts).
- **Inputs & Outputs**: Receives scrubbed patient text -> validates closed-ontology JSON extraction or escalate-only symptom flags within `llm_timeout_seconds` (`6.0s` default, `1` retry).
- **Safety Behaviour**: `redact_pii` strips emails, Indian phone numbers, Aadhaar-like 12-digit numbers, street/pincode addresses, and explicit names before outbound calls `[backend/app/llm/redaction.py]`. Prompt injection attempts cannot trigger `GREEN` (`test_prompt_injection_cannot_force_green_through_service`).
- **Covering Tests**: `backend/tests/llm/test_extraction_escalation_and_normalise.py`, `backend/tests/llm/test_providers_and_redaction.py`.

## 5. Facility Index, Importer & Recommender (`M4`)
- **Purpose**: Maintain an in-memory spatial/attribute index over CSV-imported and admin-verified facilities, recommending capability-appropriate nearby care `[backend/app/facilities/]`.
- **Key Files**: [importer.py](file:///b:/Semester-8/Project/arogyapath/backend/app/facilities/importer.py), [index.py](file:///b:/Semester-8/Project/arogyapath/backend/app/facilities/index.py), [recommender.py](file:///b:/Semester-8/Project/arogyapath/backend/app/facilities/recommender.py), [need_mapper.py](file:///b:/Semester-8/Project/arogyapath/backend/app/facilities/need_mapper.py), [need_mapping.yaml](file:///b:/Semester-8/Project/arogyapath/backend/app/facilities/need_mapping.yaml).
- **Inputs & Outputs**: `GET /facilities/recommend`, `GET /emergency/nearest`, `GET /facilities/directory`, `GET /facilities/{id}`.
- **Safety Behaviour**: Hard-filters on resolved capabilities (`16` allowed capabilities mapped from `8` rule categories and `10` body systems); for `RED`, primary recommendations require `is_24x7=True` and `confidence_tier` in `{"verified", "listed"}`, surfacing `mapped` hospitals separately as `mapped_call_to_confirm` with `call_to_confirm=True` and `60 km` fallback messaging `[backend/app/facilities/recommender.py]`.
- **Covering Tests**: `backend/tests/facilities/test_importer_and_need_mapper.py`, `backend/tests/facilities/test_recommender_and_api.py`, `backend/tests/facilities/test_real_facilities_and_directory.py`.

## 6. Schemes Eligibility & Grounded RAG (`M5`)
- **Purpose**: Evaluate household eligibility for government schemes (`CMCHIS`, `MRMBS`, `PM-JAY`) and answer questions strictly grounded in indexed documents `[backend/app/schemes/]`.
- **Key Files**: [eligibility.py](file:///b:/Semester-8/Project/arogyapath/backend/app/schemes/eligibility.py), [rag.py](file:///b:/Semester-8/Project/arogyapath/backend/app/schemes/rag.py), [indexer.py](file:///b:/Semester-8/Project/arogyapath/backend/app/schemes/indexer.py), [embeddings.py](file:///b:/Semester-8/Project/arogyapath/backend/app/schemes/embeddings.py), [card.py](file:///b:/Semester-8/Project/arogyapath/backend/app/schemes/card.py).
- **Inputs & Outputs**: `POST /schemes/eligibility` (`eligible`/`not_eligible`/`cannot_tell` + missing fields), `POST /schemes/ask` (`answer`, `refused`, `citations`, `helpline`), `GET /schemes/{id}/checklist`, `GET /schemes/{id}/card.pdf` (ReportLab QR PDF).
- **Safety Behaviour**: Any unverified predicate (`op: to_verify`) or missing household field deterministically yields `cannot_tell`; RAG queries below `schemes_similarity_threshold` (`0.35`) or ungrounded LLM answers refuse cleanly with the helpline (`104` / `1800-425-3993`) `[backend/app/schemes/rag.py]`, `[backend/app/core/config.py:L62-L63]`.
- **Covering Tests**: `backend/tests/schemes/test_eligibility.py`, `backend/tests/schemes/test_corpus_rag_and_refusals.py`, `backend/tests/schemes/test_card_pdf_and_api.py`.

## 7. Care Pathway Tracker, Reminders & Referral Slip (`M6`)
- **Purpose**: Enforce valid transitions across a 9-state care lifecycle (`open -> triaged -> facility_advised -> transport -> admitted -> claim_started -> discharged -> follow_up_due -> closed`), schedule follow-up reminders, and emit bilingual Tamil/English PDF referral slips `[backend/app/pathway/]`.
- **Key Files**: [state_machine.py](file:///b:/Semester-8/Project/arogyapath/backend/app/pathway/state_machine.py), [reminders.py](file:///b:/Semester-8/Project/arogyapath/backend/app/pathway/reminders.py), [slip.py](file:///b:/Semester-8/Project/arogyapath/backend/app/pathway/slip.py), [pathway.py](file:///b:/Semester-8/Project/arogyapath/backend/app/api/pathway.py).
- **Safety Behaviour**: Rejects invalid state transitions (`InvalidTransitionError` -> HTTP `400`/`409`), logs transitions to `audit_log`, authorizes reads via case ownership/staff role or HMAC-signed `share_token`, and supports `APScheduler` follow-up reminders.
- **Covering Tests**: `backend/tests/pathway/test_state_machine_and_reminders.py`, `backend/tests/pathway/test_asha_sync_and_slip_pdf.py`.

## 8. ASHA Field Worker Offline Mode (`M7`)
- **Purpose**: Enable authenticated ASHA workers (`POST /households`, `POST /sync/batch`) to manage synthetic households/members and record offline rules+keywords-only triage assessments synced upon reconnect `[backend/app/api/asha.py]`, `[frontend/src/pages/AshaPage.tsx]`, `[frontend/src/services/offlineQueue.ts]`, `[frontend/src/services/offlineTriage.ts]`.
- **Safety Behaviour**: Offline triage explicitly displays an "offline rules+keywords only (no AI)" banner, marks queued records `Pending`, and deduplicates batch syncs idempotently by `client_id`.
- **Covering Tests**: `backend/tests/pathway/test_asha_sync_and_slip_pdf.py`, `frontend/tests/app.spec.ts` (`ASHA offline-to-online flow`).

## 9. Admin & Clinician Portal (`M8`)
- **Purpose**: Govern clinical rule lifecycles (`draft -> in_review -> approved -> retired`), facility freshness/tier verification, scheme corpus uploads/index rebuilds, and audit-chain inspection `[backend/app/api/admin.py]`, `[backend/app/api/admin_rules.py]`, `[backend/app/api/admin_facilities.py]`, `[backend/app/api/admin_schemes.py]`, `[frontend/src/pages/AdminPage.tsx]`.
- **Safety Behaviour**: Strict role separation (`admin` can author draft rule versions but gets `403` on approve; `clinician` can approve rules); every edit creates a new version row rather than overwriting; `POST /admin/facilities/{id}/verify` records `verified_by`, `verified_at`, refreshes `FacilityIndex`, and audits `admin.facility_verified`.
- **Covering Tests**: `backend/tests/admin/test_admin_portal.py`, `backend/tests/facilities/test_real_facilities_and_directory.py`, `frontend/tests/app.spec.ts` (`Admin / Clinician portal`).

## 10. Auth, Consent, Security Middleware & Audit (`M9`)
- **Purpose**: Protect APIs with PBKDF2 passwords + HS256 JWTs, consent enforcement (`require_consent`), ASGI rate limits/payload caps/security headers, PII retention purge, and a tamper-evident hash-chained `audit_log` `[backend/app/core/]`.
- **Key Files**: [security.py](file:///b:/Semester-8/Project/arogyapath/backend/app/core/security.py), [consent.py](file:///b:/Semester-8/Project/arogyapath/backend/app/core/consent.py), [security_middleware.py](file:///b:/Semester-8/Project/arogyapath/backend/app/core/security_middleware.py), [audit.py](file:///b:/Semester-8/Project/arogyapath/backend/app/core/audit.py), [retention.py](file:///b:/Semester-8/Project/arogyapath/backend/app/core/retention.py).
- **Safety Behaviour**: DB triggers (`SQLITE_AUDIT_*`, `POSTGRES_AUDIT_*`) abort any `UPDATE` or `DELETE` on `audit_log`; `verify_audit_chain()` checks `prev_hash` links and SHA-256 `payload_hash` integrity across all rows `[backend/app/models/auth.py]`, `[backend/app/core/audit.py]`.
- **Covering Tests**: `backend/tests/test_consent.py`, `backend/tests/test_audit.py`, `backend/tests/test_security.py`, `backend/tests/test_security_retention_and_scenarios.py`.

## 11. Evaluation Harness (`M10`)
- **Purpose**: Reproducibly benchmark triage safety (`S0`–`S3` & ablations `A1`–`A4`), scheme eligibility & RAG, facility routing vs nearest-first baseline, and non-PII usability SUS timing with bootstrap 95% CIs, McNemar tests, dev-fingerprint holdout guards, and LaTeX table/PDF generators `[evaluation/]`.
- **Key Files**: [loaders.py](file:///b:/Semester-8/Project/arogyapath/evaluation/loaders.py), [metrics.py](file:///b:/Semester-8/Project/arogyapath/evaluation/metrics.py), [guard.py](file:///b:/Semester-8/Project/arogyapath/evaluation/guard.py), [cache.py](file:///b:/Semester-8/Project/arogyapath/evaluation/cache.py), [run_eval.py](file:///b:/Semester-8/Project/arogyapath/evaluation/run_eval.py), [make_tables.py](file:///b:/Semester-8/Project/arogyapath/evaluation/make_tables.py).
- **Safety Behaviour**: `verify_test_split_allowed()` blocks `--split test` unless `--confirm-final` is passed and `dev_run_log.json` matches current SHA-256 digests of `vignettes.csv` and `rules/ontology/keywords/lexicon` `[evaluation/guard.py]`.
- **Covering Tests**: `evaluation/tests/test_evaluation.py` (`7` tests).
