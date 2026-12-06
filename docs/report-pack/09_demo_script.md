# 09 — 5-Minute Live Demo Script (Verified Against Running App)

All commands, inputs, and expected outputs below were executed cleanly against the running codebase (`python -m app.triage.cli` and live API at `http://127.0.0.1:8000`) with `LLM_PROVIDER=gemini` (offline fallback mode when API key is disabled/absent) and `ALLOW_DRAFT_RULES=true` (local dev `.env`).

## Pre-Demo Launch Commands
```bash
# Terminal 1 (Backend)
cd backend
alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 (Frontend)
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```
Open `http://127.0.0.1:5173`. Confirm default Tamil UI, header `Emergency 108` CTA, Tamil/English toggle, truthful Home trust section (`"Clinical review in progress"` when no clinician-approved DB rules with `registration_number` exist), and bottom disclaimer + OpenStreetMap attribution footer.

---

## Step 1 (0:00 – 1:00) — Offline CLI Safety Check (`LLM` Switched Off)
Run in terminal:
```bash
cd backend
python -m app.triage.cli "chest pain with sweating" --age 55 --sex m
```
**Observed Output**:
```text
Level: RED
Rule IDs: ["CHEST_001@v1", "CHEST_004@v1"]
Matched Keywords: ["kw_chest_pain_sweating", "kw_chest_pain"]
Questions: none
```
*(Contrast with mild input: `python -m app.triage.cli "mild cough since yesterday" --age 30 --sex f` returns `Level: AMBER`, `Matched Keywords: ["kw_mild_cold"]`, and `3` clarifying questions: `q_unresponsive`, `q_not_breathing`, `q_chest_pain` — proving Invariant `I3` refuses `GREEN` while questions remain open.)*

---

## Step 2 (1:00 – 2:00) — Scenario (a): Tamil Chest Pain -> `RED`
1. Click **Check My Symptoms** (`அறிகுறிகளைச் சரிபார்க்க`), accept Consent (`POST /auth/anonymous` `200` + `POST /consents` `201`).
2. Select Age `18 to 59` (`30`), Pregnant `No`.
3. Type exact Tamil symptom:
   `கடுமையான நெஞ்சு வலியுடன் வியர்வை கொட்டுகிறது`
4. Submit (`POST /triage/start`).
- **Actual Observed Result**:
  - HTTP `201`, `level: "RED"`, `rule_ids: ["CHEST_001", "CHEST_004"]`, `llm_status: "short_circuited"`.
  - Red SOS banner + `tel:108` call button immediately visible.

---

## Step 3 (2:00 – 3:00) — Scenarios (b) & (c): Tanglish Child Fits & Pregnancy Bleeding -> `RED`
- **Input (b)** (Age `< 5`): `kuzhanthaikku valippu varuthu, moochu vida kashtam`
  - **Actual Observed Result**: HTTP `201`, `level: "RED"`, `rule_ids: ["BRAIN_002", "BREATH_006"]`, `llm_status: "short_circuited"`.
- **Input (c)** (Age `18–59`, Pregnant `Yes`): `pregnant lady ku karpathil rathapokku varuthu`
  - **Actual Observed Result**: HTTP `201`, `level: "RED"`, `rule_ids: ["PREG_001"]`, `llm_status: "short_circuited"`.

---

## Step 4 (3:00 – 4:00) — Find Hospitals & Emergency Lookup (`Chennai` OSM Dataset)
1. Click **Emergency 108** (`GET /emergency/nearest?lat=13.0827&lon=80.2707&need=cardiac`) or open **Find Hospitals** (`GET /facilities/directory`).
- **Actual Observed API Output on Real 2,166-Row Dataset**:
  - Latency: `elapsed_ms: 12.32` (`< 300 ms` target).
  - Because all 2,166 collected OpenStreetMap facilities are currently `confidence_tier: "mapped"`, primary `recommendations` is `[]`, `fallback_used: true`, and `mapped_call_to_confirm` surfaces 5 nearby mapped facilities tagged `Mapped — Call to confirm` (demonstrating tier-gated `RED` safety).
  - Switching to **Find Hospitals** displays the district/class/speciality/scheme/`24x7` filters and Leaflet OpenStreetMap markers across all 5 Tamil Nadu districts (`Chennai`: `921`, `Chengalpattu`: `398`, `Kancheepuram`: `353`, `Tiruvallur`: `269`, `Ranipet`: `225`).

---

## Step 5 (4:00 – 5:00) — Schemes Safety Defaults & HTTP Error Distinction
1. Open **Government Schemes** -> submit `Tamil Nadu`, `PHH`, `Below Rs. 72,000`, `Adult`, `Pregnant = Yes`.
   - **Actual Observed Output on Default Unverified Rules**: Returns `[("cmchis", "cannot_tell", "draft"), ("mrmbs", "cannot_tell", "draft"), ("pmjay", "cannot_tell", "draft")]` rather than guessing eligibility.
2. Ask: `What is the annual cashless coverage limit under CMCHIS?`
   - **Actual Observed Output without Uploaded Official PDFs**: `refused: true`, `best_similarity: 0.1492`, `citations: 0`, displaying the TN helpline (`104` / `1800-425-3993`). *(Verified benchmark RAG answers with citations are tested separately under `evaluation/data/eval_scheme_corpus` in `pytest` and `/admin` scheme upload tests.)*
3. Toggle browser **Offline** in DevTools -> open **Emergency SOS** -> confirm `tel:108`, cached facilities, and offline stale banner render cleanly in 1 tap.
