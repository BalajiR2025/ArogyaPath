# Remaining Steps — ArogyaPath

## 1. API keys — [DONE, just needs backend restart]

Real keys are already in `.env` (gitignored):

- `GEMINI_API_KEY` = real Gemini key
- `GROQ_API_KEY` = real Groq key

Pool slots `_2`–`_5` remain placeholders — the router uses whatever real keys
exist. To activate:

```bash
docker compose up -d --force-recreate backend
```

## 2. Hospital data from `hospitals/` — [DONE]

The three official files were merged into `data/imports/empanelment_registry.csv`
(3,077 hospitals). Builder script: `backend/scripts/build_empanelment_registry.py`
(re-run if hospitals/ files are updated). `MANIFEST.yaml` is fully filled.

## 3. Geocoding — TO RUN (friend, from scratch, ~40 min)

~2,300 empanelment hospitals have no coordinates and are currently **dropped**
by the merge. Run from the repo root:

```bash
python backend/scripts/import_empanelment.py --geocode --max-geocode 3000
```

- Requires Python with `pandas`, `httpx`, `pyyaml`, `pydantic-settings`
  (`pip install -r backend/requirements.txt`)
- ~1 request/second to Nominatim — CPU stays idle, safe to leave running
- Writes merged output to `backend/app/facilities/seed/facilities_districts.csv`
- The geocode cache only saves at the END — do not interrupt

## 4. Re-import facilities + restart — after step 3

```bash
docker exec arogyapath-backend python -m app.facilities.importer
docker compose up -d --force-recreate backend
curl http://localhost:8000/health
```

`data_readiness.facilities_by_tier.listed` should rise from ~444 to several
thousand.

## 5. Review `MISTAKES.md`

Full bug/issue list for review — includes the duplicate-registry bug
(87 groups), unmapped PM-JAY codes, the `evaluation/` Docker mount fix,
and everything else.

## 6. Cannot be fixed by code (needs humans)

- Verify 23 scheme rules against official PDFs (`status: draft` → verified)
- Clinician sign-off for 45 triage rules before production mode
- More API keys for the 10-key pool (`GEMINI_API_KEY_2..5`, `GROQ_API_KEY_2..5`)

## Status

- App: http://localhost:5173 · backend: http://localhost:8000/health
- Geocode job: **killed** — friend runs it fresh per step 3
- Many uncommitted changes — commit before handover
