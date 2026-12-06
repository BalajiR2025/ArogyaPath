# ArogyaPath 5-Minute Live Demo Script

**Pre-demo setup (2 commands):**
```bash
make demo
uvicorn app.main:app --app-dir backend --reload   # Terminal 1
cd frontend && npm run dev                        # Terminal 2
```
Open `http://localhost:5173`. Confirm the bottom disclaimer footer is visible (`Decision support only — not a medical diagnosis. In an emergency call 108.`).

---

## Step 1 (0:00 – 1:00) — Scenario (a): Tamil Chest Pain -> `RED` + Cardiac Facility
1. Keep default Tamil (`தமிழ்`) or toggle as desired; tap **Check My Symptoms**.
2. Accept the consent banner (`I Understand and Consent`).
3. Select Age **`18–59`**, Pregnant **`No`**.
4. Enter exact input:
   `கடுமையான நெஞ்சு வலியுடன் வியர்வை கொட்டுகிறது`
5. Submit.
6. **Verify**:
   - Instant `RED` emergency banner + giant **`Call 108`** (`tel:108`) button.
   - Expand **"Why did ArogyaPath say this?"** to point out deterministic rule hit + keyword short-circuit (`CHEST_*`).
   - Recommended 24x7 facility list highlights a hospital with `cardiac` / `icu` capability and distance/last-verified date.

## Step 2 (1:00 – 2:00) — Scenario (b): Tanglish Child Fits -> `RED` + Paediatric Need
1. Tap **Check Another Symptom**, select Age **`Under 5`**.
2. Enter exact Tanglish input:
   `kuzhanthaikku valippu varuthu, moochu vida kashtam`
3. Submit.
4. **Verify**:
   - Normalisation + deterministic pediatric rule triggers `RED` + `Call 108`.
   - Facilities returned filter on `paediatric` and `24x7`.

## Step 3 (2:00 – 3:00) — Scenario (c): Bleeding in Pregnancy -> `RED` + Maternity (`cemonc`)
1. Tap **Check Another Symptom**, select Age **`18–59`**, Pregnant **`Yes`**.
2. Enter exact input:
   `pregnant lady ku karpathil rathapokku varuthu`
3. Submit.
4. **Verify**:
   - Obstetric emergency rule fires `RED`, routing strictly to `24x7` `maternity` / `cemonc` capable facilities.

## Step 4 (3:00 – 4:00) — Scenario (d): Household Government Scheme Check & Citations
1. Return **Home** -> tap **Government Schemes**.
2. Select Ration Card **`PHH`**, Income **`Below Rs. 72,000`**, Age **`18–59`**, Pregnant **`Yes`**, and click **Check Eligibility**.
3. Ask in the RAG Q&A box:
   `What is the annual cashless coverage limit under CMCHIS?`
4. **Verify**:
   - Eligibility card displays status, required documents checklist, and printable Readiness Card PDF option.
   - RAG answer cites the indexed chunk with `doc_title`, `page`, and `source_url` (or refuses cleanly if unverified/out-of-corpus).

## Step 5 (4:00 – 5:00) — Scenario (e): Offline Network Cut -> Emergency SOS + Stale Banner
1. Open **Emergency SOS** while online so the top 24x7 facilities are cached into PWA storage.
2. Open DevTools -> Network -> toggle **Offline** (cut network) and reload `/`.
3. Tap the large **Emergency SOS** tile (`>= 30%` viewport).
4. **Verify**:
   - **Call 108** (`tel:108`) button renders in 1 tap.
   - Cached emergency facilities remain visible alongside the explicit **Offline / Stale Data** warning banner showing the last-cached timestamp.
