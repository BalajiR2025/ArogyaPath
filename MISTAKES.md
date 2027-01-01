# MISTAKES.md — Known Bugs & Issues for Review

Everything found while auditing the project. Items marked ✅ are already fixed
in the working tree (uncommitted — needs commit). Items marked 🔧 need fixing.

---

## 🔴 Must fix before demo / handover

### 1. Empanelment geocoding never ran — ~2,300 hospitals are being DROPPED
`backend/scripts/import_empanelment.py` line ~387: empanelled rows **without
lat/lon are silently discarded** unless they exactly name-match an OSM row.
Only ~455/3,077 registry rows match; the rest need Nominatim geocoding.

**Fix:** run from repo root (takes ~40 min, 1 req/sec — CPU stays idle):

```bash
python backend/scripts/import_empanelment.py --geocode --max-geocode 3000
docker exec arogyapath-backend python -m app.facilities.importer
docker compose up -d --force-recreate backend
```

Note: the geocode cache only writes at the END — do not interrupt the job.

### 2. Duplicate facilities from registry name variants — 87 groups
`data/imports/empanelment_registry.csv` was merged on raw name+district, but
`normalise_facility_name()` in the importer collapses punctuation variants
(e.g. "Fortis Malar Hospital,Chennai TN." vs "Fortis Malar, Chennai TN.")
into the same facility → duplicate rows with identical coords → same
`facility.code` → importer reports `created=4024` vs `total_rows=4026`
(test `test_importer_rejects_missing_sources_and_imports_districts_csv_cleanly`
fails on this).

**Fix:** dedupe `empanelment_registry.csv` on
`normalise_facility_name(name) + normalise_district(district)` in
`build_empanelment_registry.py` (merge schemes/capabilities like `merge_rows` does).

### 3. PM-JAY speciality codes partially unmapped
`import_empanelment.py` reported `unmapped_specs=8` — codes like `M4.3`, `M13`,
`S17`, `S18` seen in PM-JAY files have no entry in the code→token mapping
(`build_empanelment_registry.py::PMJAY_CODE_TO_TOKENS`). Those capabilities are
silently dropped. Also `map_hospital_type()` defaults unknown types to
`clinic` — PM-JAY-only hospitals like "David Multispeciality Hospital"
landed as `facility_class=clinic` even though the name says multispeciality.

**Fix:** add missing codes to the mapping; classify PM-JAY rows with
multi-speciality capability counts as `multispeciality_hospital` instead of
trusting the blank type field.

### 4. `evaluation/` folder not mounted in Docker → 4 tests fail locally
Tests resolve `parents[3]/evaluation/data/*.csv` = repo-root `evaluation/`,
but compose only mounts `./backend:/app`. Inside the container the path is
`/evaluation` which doesn't exist → FileNotFoundError in:
- `test_scheme_retrieval_metrics_above_thresholds`
- `test_dev_vignettes_schema_counts_and_pending_review`
- `test_every_red_dev_vignette_caught_by_rules_plus_keywords`
- `test_green_dev_vignettes_do_not_false_fire_red_or_amber_rules`
- `test_clinician_case_review_blind_vignettes_and_eval_loader_export`
  (vignette queue empty → `total_count == 0`)

**Fix:** add to backend volumes in `docker-compose.yml`:
```yaml
      - ./evaluation:/evaluation:ro
```
(Tests pass in CI where the full repo is checked out — Docker-only issue.)

### 5. All scheme rules still draft with placeholder provenance
23 rules, every one: `status: draft`, `source_url: "Source unknown"`,
`last_verified: "TO VERIFY"`. Eligibility produces verdicts from unverified
criteria. Needs manual verification against official PDFs.

### 6. All 45 triage rules draft — no clinician sign-off
Works only because `ALLOW_DRAFT_RULES=true` + `ENVIRONMENT=development`.
In production mode triage silently degrades to keywords-only.

---

## 🟠 Should fix

### 7. LLM key pool under-filled
`.env` now has 1 real Gemini + 1 real Groq key; slots `_2`–`_5` are still
`replace-with-*` placeholders (router filters them, so it works — just only
1 key/provider of quota). Add real keys for the full 10-key pool.

### 8. Only 2 LLM providers configured
`providers.yaml` has just Groq + Gemini. If both pools exhaust quota there
is zero fallback (Cerebras/OpenRouter/Mistral were removed).

### 9. `sources_json` accumulates duplicate "Source unknown" entries
Merged facilities carry multiple identical `{"name": "Source unknown"}`
records from repeated imports (visible on Shri Sathya Sai Medical College).
Deduplicate by (name,url) when merging `sources_json` in
`import_empanelment.py` (~line 384).

### 10. Phone coverage still low
~2,208/3,077 empanelment hospitals have phones (source-data limit);
OSM-side facilities mostly lack phones. Nothing broken — just sparse.

### 11. Flaky Hypothesis test
`test_final_level_never_below_rules_only_level` failed once with
`DeadlineExceeded` (956ms > 200ms deadline) — timing flake, not logic.
Consider `@settings(deadline=None)` or a higher deadline.

### 12. 8 `clinic`-class rows remain in merged facilities CSV
Empanelled rows mapped to `clinic` class survived the hospital-only cleanup
(they came from `map_hospital_type` default). Decide: keep (they're
empanelled) or reclassify.

### 13. Stray files in repo
- `backend/app/facilities/seed/facilities_districts.csv.bak` — backup CSV,
  delete or gitignore
- Many uncommitted changes — commit before handover

### 14. Local `.env` DATABASE_URL is SQLite
`.env` has `DATABASE_URL=sqlite:///./arogyapath.db` — fine for non-Docker
dev, but the old `backend/arogyapath.db` is stale (missing `is_major`;
only a runtime patch in `main.py` covers it). Prefer Postgres via compose,
or delete the stale SQLite file.

---

## ✅ Already fixed (verify + commit)

| Issue | Fix |
|---|---|
| ONNX models missing → silent hashing-backend fallback, RAG garbage | `scripts/fetch_models.py` in Dockerfile + `tokenizers`/`onnxruntime` deps (friend, `94cae37`) |
| rag.py threshold checked hybrid score but reported semantic score | now gates/reports fused `decision_score` (friend) |
| Reranker fused scores discarded | now used as `decision_score` (friend) |
| Migration 0007 not idempotent | hardened (friend) |
| `.env` missing / compose port+API arg broken | `.env` recreated; compose fixed (friend) |
| `llm_daily_usage` crash on fresh DB / tests | `router.py` tolerates missing tables at startup (me) |
| MANIFEST.yaml all TO FILL | filled with real provenance (me) |
| Test suite abort on first error | was the llm_daily_usage bug — fixed |
| Clinics/junk in facility data | CSV cleaned 7,006→4,015 hospitals, DB synced (me) |
| `evaluation/` tests, manifest tests | test files updated / mount fix documented above |

---

## 🖥️ UI / Frontend findings

Checked `frontend/` (React 19 + Vite + Tailwind + Leaflet PWA):

### UI-1. Playwright e2e specs exist but are NOT in CI
`frontend/tests/app.spec.ts` + `e2e_demos_and_drills.spec.ts` exist, and
`@playwright/test` + `@axe-core/playwright` are devDeps — but `ci.yml` only
runs `lint` + `build` for frontend. Accessibility (axe) and demo-flow e2e
never run automatically.
**Fix:** add a `frontend-e2e` job to `ci.yml` (needs backend running or
mocked API — check how specs expect the app served).

### UI-2. `ta.json` has 682 keys vs `en.json` 236
All English keys exist in Tamil ✅, but ta.json carries ~450 extra
`.review`/`.value` suffixed keys — looks like clinician-review strings were
merged into the same file. Works, but untidy; verify no key collisions and
that `ta` isn't silently falling back for those extras.

### UI-3. API base URL is build-time only
`VITE_API_BASE_URL` is baked at `vite build`. If backend port/host changes,
the whole frontend image must be rebuilt — fine for Docker, but document it
(or move to runtime config via `/config.json` fetch) if deploying elsewhere.

### UI-4. Error handling is minimal
`apiFetch` throws `ApiHttpError` with server `detail` — good — but there's
no global toast/inline error boundary audit done; pages may show blank
states on network failure. PWA offline queue exists (`offlineQueue.ts`,
`offlineTriage.ts`) — verify it covers scheme-eligibility + facility search,
not just triage.

### UI-5. Map depends on Leaflet + OSM tiles
`FacilityMap.tsx` loads external OSM tiles — needs internet; in offline/PWA
mode the map will show empty grey tiles. Acceptable for demo, worth a note.

---

## 🛡️ Robustness / production-hardening gaps

### R-1. Secrets in `.env` on dev machines
Keys are gitignored ✅ but `.env` sits plaintext on disk. For a college
project this is acceptable; for anything real use Docker secrets or a vault.

### R-2. Postgres credentials are defaults
`POSTGRES_USER/PASSWORD=arogyapath` — fine for localhost demo, must change
before any shared deployment.

### R-3. No HTTPS / TLS termination
Everything is plain HTTP on localhost. Fine for demo; a real deployment
needs TLS (reverse proxy / Caddy / nginx ssl).

### R-4. Alembic + runtime schema patch coexist
`main.py` lifespan still has the `ALTER TABLE facilities ADD COLUMN is_major`
patch for old SQLite DBs — harmless but should be removed once all
environments run migrations (it masks migration drift).

### R-5. LLM call logging stores no prompts ✅ but check retention
`llm_call_logs` is privacy-safe by design; confirm a retention/cleanup job
exists for it like triage PII purge does, or the table grows forever.

### R-6. No backup/restore story for Postgres
`postgres_data` volume is the only persistence. For demo fine; document
`pg_dump` command in README for anyone who wants a backup.

### R-7. Health endpoint exposes internals
`/health` returns rule counts, tier counts, index stats — useful for demo,
but in production restrict to authenticated/admin or trim the payload.

### R-8. CORS is env-driven ✅, rate limiting exists ✅
`rate_limit_enabled`, 120 rpm general / auth rpm configured — verify the
values in `.env` are sane for demo load (concurrent demo users).

---

## ⚪ Data limitations (not bugs — disclose in paper)

- Vignettes/households/test queries are synthetic (already disclosed)
- Scheme rules unverified → verdicts are draft-quality
- ~24% of OSM facilities lack precise coords until geocoding completes
- Empanelment registry is a point-in-time download (Dec 2026) — needs refresh
  before any real deployment
