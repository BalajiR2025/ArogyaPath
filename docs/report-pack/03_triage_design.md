# 03 — Triage Engine Design, Safety Invariants & Complete Rule Appendix

All rule counts, ontology counts, thresholds, and invariant proofs below come from [`facts.json`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json) and direct inspection of [`backend/app/triage/`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/) and [`backend/app/llm/`](file:///b:/Semester-8/Project/arogyapath/backend/app/llm/). *(Clinical sign-off status: **PENDING** — `45/45` YAML rules remain `status: draft` with `source: "TO VERIFY"` and `reviewed_by: null` [`facts.json:triage.rules`].)*

---

## 1. Closed Ontology & Lexical Knowledge Assets

| Asset | File | Exact Inventory | Review Status |
|---|---|---|---|
| Closed symptom ontology (`v1`) | [`ontology.yaml`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/ontology.yaml) | `70` symptoms across `10` body systems: `neurological` (`10`), `respiratory` (`10`), `trauma_bleeding` (`10`), `cardiovascular` (`8`), `obstetric` (`8`), `pediatric` (`8`), `toxicology` (`6`), `gastrointestinal` (`4`), `infectious_general` (`4`), `urinary` (`2`) [`facts.json:triage.ontology`] | **PENDING** (`70/70` Tamil labels marked `review: "needed"`) |
| Clinical rules (`8` categories) | `backend/app/triage/rules/*.yaml` | `45` rules: `RED: 32`, `AMBER: 12`, `GREEN: 1` [`facts.json:triage.rules`] | **PENDING** (`45/45` `draft`, `TO VERIFY`, `45/45` Tamil `review: "needed"`) |
| Negation-aware keywords (`v1`) | [`keywords.yaml`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/keywords.yaml) | `21` entries (`18` RED, `2` AMBER, `1` GREEN); `180` phrases (`82` EN, `50` TA, `48` Tanglish); negation cues (`17` EN, `5` TA, `8` Tanglish) [`facts.json:triage.keywords`] | Unit-tested [`test_keywords.py`]; medical review **PENDING** |
| Tanglish lexicon (`v1`) | [`tanglish_lexicon.yaml`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/tanglish_lexicon.yaml) | `48` Tanglish-to-English mappings (`48/48` `review: "needed"`) + `33` known connectors [`facts.json:triage.tanglish_lexicon`] | Translator review **PENDING** |
| Clarifying questions | [`questions.py`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/questions.py) | `11` bilingual questions (`priority` `10`–`60`, max `3` per session) [`facts.json:triage.clarifying_questions`] | Unit-tested; clinical sign-off **PENDING** |

---

## 2. Step-by-Step Triage Pipeline (`TriageService._run_pipeline`)

1. **Step 1 — Negation-Aware Keyword Short-Circuit ([`keywords.py`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/keywords.py), [`service.py:212-261`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/service.py#L212-L261)):**
   - [`normalize_text`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/keywords.py#L24-L45) applies Unicode NFC normalization (preserving Tamil vowel/virama combining marks in `\u0B80-\u0BFF`), strips Latin accents (`ord < 0x0250`), lowercases, and normalizes separators (`-`, `_`, `/`).
   - Splits input into independent clauses across punctuation and adversative conjunctions (`but`, `however`, `except`, `although`, `yet`, `aanaal`, `anaal`, `ஆனால்`) so negation in one clause cannot suppress a danger sign in another [`keywords.py:16-18`], [`test_keywords.py:29-33`].
   - [`_find_phrase_span`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/keywords.py#L71-L90) matches exact token spans or joined multi-word compounds (`"snakebite"`, `"moochuthinaral"`) while avoiding unsafe substring hits (e.g., `"fits"` inside `"benefits"` is ignored [`test_keywords.py:40-43`]). Checks pre-negation (`17` EN cues + TA/Tanglish) and post-negation cues (`5` TA, `8` Tanglish, plus `"absent"`, `"negative"`, `"ruled out"`).
   - **Short-circuit behaviour:** If `keywords_level == RED`, LLM normalisation/extraction/escalation calls are immediately bypassed (`llm_status = "short_circuited"` when an LLM provider is configured), deterministic rules still evaluate to collect bilingual rule explanations (`evaluate_rules`), `final_level = RED`, and `open_questions = []` [`service.py:226-261`].
2. **Step 2 — Tanglish Normalisation ([`normalise.py`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/normalise.py), [`service.py:263-278`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/service.py#L263-L278)):**
   - Applies the `48`-entry Tanglish lexicon (`longest-match` / dictionary pass). Invokes the optional LLM (`normalise_v1.txt`) ONLY if unknown non-English/unmapped tokens remain outside `known_connectors` (`33`) and `llm_provider` is active [`normalise.py`].
3. **Step 3 — Closed-Ontology Feature Extraction ([`extraction.py`](file:///b:/Semester-8/Project/arogyapath/backend/app/llm/extraction.py), [`service.py:280-320`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/service.py#L280-L320)):**
   - When `llm_provider` is configured and Step 2 succeeded, text is scrubbed via [`redact_pii`](file:///b:/Semester-8/Project/arogyapath/backend/app/llm/redaction.py), then parsed via strict Pydantic `LLMExtractionSchema` (`extra="forbid"`). Any symptom ID outside the `70`-item closed ontology is partitioned into `unmapped`, and **keyword-matched `PRESENT` symptoms can never be downgraded** by LLM extraction [`service.py:294-298`].
   - When `llm_provider is None` (rules-and-keywords-only dev/offline mode), `llm_status = "disabled"`, and deterministic keyword + structured inputs proceed directly to Step 4 [`service.py:221,281`].
4. **Step 4 — Deterministic Rule Engine ([`engine.py:18-133`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/engine.py#L18-L133), [`service.py:322-332`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/service.py#L322-L332)):**
   - Evaluates all non-retired rules (`allow_drafts=True` in dev; `status == "approved"` when `allow_drafts=False` [`engine.py:92-108`]).
   - Checks `age_group` (`any`, `infant_under_3m < 0.25`, `under_5 < 5`, `child < 18`, `18 <= adult < 60`, `over_60 >= 60`), `sex`, `pregnant`, `severity`, `duration` (`min_hours`/`max_hours`), `all_symptoms`, and `any_symptom` [`engine.py:29-78`].
   - **High-risk escalation ([`engine.py:18-26,81-90`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/engine.py#L18-L26)):** Patients who are `pregnant is True`, `age_years < 5.0`, or `age_years >= 60.0` automatically escalate matching `AMBER` rules flagged `escalate_if_high_risk: true` to `RED` (`escalated_for_high_risk = True`).
   - Computes baseline `kw_rules_level` in parallel so Invariant `I2` always has a clean deterministic fallback if Step 6 fails [`service.py:324-326,381-386`].
5. **Step 5 — Deterministic Clarifying Question Selection ([`questions.py:117-175`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/questions.py#L117-L175), [`service.py:334-349`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/service.py#L334-L349)):**
   - Skips if `current_level == RED` or `3` questions have already been asked (`MAX_QUESTIONS_PER_SESSION = 3`).
   - Filters inapplicable context questions (`q_vaginal_bleeding_pregnancy` requires `pregnant is True`; `q_unable_to_drink_breastfeed` requires `age_years < 5.0`), simulates marking each remaining `UNKNOWN` question symptom `PRESENT`, and selects top-3 questions sorted by `(-gain_in_triage_level, entry.priority, entry.id)`.
6. **Step 6 — Escalate-Only LLM Safety Check ([`escalate.py`](file:///b:/Semester-8/Project/arogyapath/backend/app/llm/escalate.py), [`service.py:351-378`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/service.py#L351-L378)):**
   - Invoked ONLY when `llm_provider is not None`, LLM has not failed, and `det_level != RED`.
   - Prompt `escalate_v1.txt` cannot return a triage label (`LLMEscalationSchema` accepts only `missed_danger_signs: [{ontology_id, confidence, rationale}]`). Only ontology-valid IDs with `confidence >= 0.5` are injected and re-evaluated strictly through `evaluate_rules` [`escalate.py:53,77-90`].
7. **Step 7 — Monotonicity, Fail-Safe Fallback & Anti-False-Reassurance Guards ([`service.py:379-400`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/service.py#L379-L400)):**
   - **LLM error/timeout/invalid JSON (`I2`):** Reverts to `kw_features` + `kw_rule_hits`, sets `extraction_complete = False`, and clamps `final_level = max(kw_rules_level, keywords_level, AMBER)` [`service.py:381-386`].
   - **Normal path (`I1` + `I3`):** `combined_level = max(rules_level, keywords_level, escalation_level)`. If `combined_level == GREEN` and (`not extraction_complete` or `len(open_questions) > 0`), [`enforce_green_invariant`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/questions.py#L177-L188) upgrades `final_level` to `AMBER` [`service.py:388-397`].

---

## 3. Formal Safety Invariants (`I1`–`I5`) & Verification Evidence

| Invariant | Exact Rule | Enforcement Mechanism in Code | Automated Tests |
|---|---|---|---|
| **I1 (Floor / Escalate-Only)** | `final = max(rules, keywords, llm_escalation)` — LLM never lowers a deterministic label | `max_level(rules_level, keywords_level, escalation_level)` [`service.py:389`]; `LLMEscalationSchema` has no level field [`escalate.py:26-32`]; keyword `PRESENT` cannot be downgraded [`service.py:294-298`] | Hypothesis (`75` examples) [`test_invariants_and_questions.py:78-112`], [`test_extraction_escalation_and_normalise.py`] |
| **I2 (Fail-Safe Minimum)** | LLM timeout, invalid JSON, or error never returns `GREEN` | `_classify_llm_exception` sets `llm_failed=True`; `final_level = max_level(kw_rules_level, keywords_level, AMBER)` [`service.py:381-386`] | [`test_service_and_api.py`], [`test_providers_and_redaction.py`] |
| **I3 (No False Reassurance)** | `GREEN` returned ONLY when extraction complete, `0` RED/AMBER rules fired, and `0` open questions remain | `enforce_green_invariant` returns `AMBER` whenever `not extraction_complete or len(open_questions) > 0` [`questions.py:177-188`], [`service.py:392-397`] | [`test_green_impossible_when_incomplete_or_questions_open`](file:///b:/Semester-8/Project/arogyapath/backend/tests/triage/test_invariants_and_questions.py#L14-L45) |
| **I4 (Bounded Clarifying Questions)** | Deterministic selection, `max <= 3` questions per session, `0` when `RED` | `remaining_budget = max(0, 3 - len(asked))`; early `return []` if `current_level == RED` [`questions.py:135-137`] | [`test_question_selection_deterministic_max_3_and_prioritizes_red_impact`](file:///b:/Semester-8/Project/arogyapath/backend/tests/triage/test_invariants_and_questions.py#L48-L76) |
| **I5 (Consent Before Processing)** | Triage storage/evaluation requires explicit `triage_navigation` consent; Emergency Mode never requires sign-in/consent | `require_triage_consent` dependency on `/triage/start`, `/triage/{id}/answer`, `/triage/{id}/result` [`facts.json:api_and_schema.endpoints`]; `/emergency/nearest` public | [`test_consent.py`], [`test_service_and_api.py`], [`app.spec.ts`] |

---

## 4. Clarifying Question Bank (`11` Questions)

| ID | Ontology Symptom ID | Priority | English Prompt | Tamil Prompt (`review: needed`) |
|---|---|---|---|---|
| `q_unresponsive` | `unresponsive` | 10 | Is the person unconscious, unresponsive, or unable to wake up? | நோயாளி சுயநினைவின்றி இருக்கிறாரா அல்லது எழுப்ப முடியவில்லையா? |
| `q_not_breathing` | `not_breathing` | 15 | Has the person stopped breathing or are they only gasping? | நோயாளி மூச்சு விடுவதை நிறுத்திவிட்டாரா? |
| `q_shortness_of_breath` | `shortness_of_breath` | 20 | Are they having difficulty breathing or shortness of breath? | மூச்சுத்திணறல் அல்லது மூச்சு விட சிரமம் உள்ளதா? |
| `q_chest_pain` | `chest_pain` | 25 | Do they have chest pain, pressure, or tightness? | நெஞ்சு வலி அல்லது மார்பு இறுக்கம் உள்ளதா? |
| `q_severe_bleeding` | `severe_bleeding` | 30 | Is there heavy or uncontrolled bleeding? | அதிக அல்லது நிற்காத இரத்தப்போக்கு உள்ளதா? |
| `q_seizure_fits` | `seizure_fits` | 35 | Have they had fits, seizures, or body convulsions? | வலிப்பு அல்லது உடல் இழுப்பு ஏற்பட்டதா? |
| `q_vaginal_bleeding_pregnancy` | `vaginal_bleeding_pregnancy` | 40 | Is there any vaginal bleeding during pregnancy? | கர்ப்ப காலத்தில் இரத்தப்போக்கு உள்ளதா? |
| `q_unable_to_drink_breastfeed` | `unable_to_drink_breastfeed` | 45 | Is the child unable to drink fluids or breastfeed? | குழந்தை பால் அல்லது தண்ணீர் குடிக்க முடியவில்லையா? |
| `q_high_fever` | `high_fever` | 50 | Do they have a high fever? | அதிக காய்ச்சல் உள்ளதா? |
| `q_persistent_vomiting` | `persistent_vomiting` | 55 | Are they vomiting repeatedly or unable to keep fluids down? | தொடர்ந்து வாந்தி எடுக்கிறார்களா? |
| `q_severe_abdominal_pain` | `severe_abdominal_pain` | 60 | Do they have severe abdominal or stomach pain? | கடுமையான வயிற்று வலி உள்ளதா? |

*(Source: [`facts.json:triage.clarifying_questions`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json))*

---

## 5. Summary of Triage Rules by Category (`45` Rules)

Generated CSV & LaTeX table: [`table_triage_rules_summary.csv`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/table_triage_rules_summary.csv) / [`.tex`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/table_triage_rules_summary.tex) [`facts.json:triage.rules`]. Every rule (`45/45`) is verified by automated fires / does-not-fire unit tests (`90` parametrized cases in [`test_rules_all.py:64-83`](file:///b:/Semester-8/Project/arogyapath/backend/tests/triage/test_rules_all.py#L64-L83)) while clinician sign-off remains **PENDING** (`draft`: `45`, `approved`: `0`).

| Category | Total Rules | RED | AMBER | GREEN | Approved | Draft |
|---|---:|---:|---:|---:|---:|---:|
| `bleeding_injury` | 6 | 5 | 1 | 0 | 0 | 6 |
| `brain` | 6 | 5 | 1 | 0 | 0 | 6 |
| `breathing` | 6 | 5 | 1 | 0 | 0 | 6 |
| `chest_heart` | 5 | 4 | 1 | 0 | 0 | 5 |
| `child_under_5` | 6 | 4 | 2 | 0 | 0 | 6 |
| `other` | 6 | 1 | 4 | 1 | 0 | 6 |
| `poisoning_bites` | 5 | 4 | 1 | 0 | 0 | 5 |
| `pregnancy` | 5 | 4 | 1 | 0 | 0 | 5 |
| **Total** | **45** | **32** | **12** | **1** | **0** | **45** |

---

## 6. Appendix — Complete Inventory of All `45` Clinical Triage Rules

Generated verbatim from [`facts.json:triage.rules.appendix`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json) (also in [`table_triage_rules_appendix.csv`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/table_triage_rules_appendix.csv) / `.tex`).

| Rule ID | Category | Level | Version | Status | Source Metadata | Reviewed By |
|---|---|---|---|---|---|---|
| `BLEED_001` | `bleeding_injury` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BLEED_002` | `bleeding_injury` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BLEED_003` | `bleeding_injury` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BLEED_004` | `bleeding_injury` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BLEED_005` | `bleeding_injury` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BLEED_006` | `bleeding_injury` | AMBER | v1 | `draft` | `TO VERIFY` | `None` |
| `BRAIN_001` | `brain` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BRAIN_002` | `brain` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BRAIN_003` | `brain` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BRAIN_004` | `brain` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BRAIN_005` | `brain` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BRAIN_006` | `brain` | AMBER | v1 | `draft` | `TO VERIFY` | `None` |
| `BREATH_001` | `breathing` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BREATH_002` | `breathing` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BREATH_003` | `breathing` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BREATH_004` | `breathing` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BREATH_005` | `breathing` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `BREATH_006` | `breathing` | AMBER | v1 | `draft` | `TO VERIFY` | `None` |
| `CHEST_001` | `chest_heart` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `CHEST_002` | `chest_heart` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `CHEST_003` | `chest_heart` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `CHEST_004` | `chest_heart` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `CHEST_005` | `chest_heart` | AMBER | v1 | `draft` | `TO VERIFY` | `None` |
| `PED_001` | `child_under_5` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `PED_002` | `child_under_5` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `PED_003` | `child_under_5` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `PED_004` | `child_under_5` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `PED_005` | `child_under_5` | AMBER | v1 | `draft` | `TO VERIFY` | `None` |
| `PED_006` | `child_under_5` | AMBER | v1 | `draft` | `TO VERIFY` | `None` |
| `OTHER_001` | `other` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `OTHER_002` | `other` | AMBER | v1 | `draft` | `TO VERIFY` | `None` |
| `OTHER_003` | `other` | AMBER | v1 | `draft` | `TO VERIFY` | `None` |
| `OTHER_004` | `other` | AMBER | v1 | `draft` | `TO VERIFY` | `None` |
| `OTHER_005` | `other` | AMBER | v1 | `draft` | `TO VERIFY` | `None` |
| `OTHER_006` | `other` | GREEN | v1 | `draft` | `TO VERIFY` | `None` |
| `TOX_001` | `poisoning_bites` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `TOX_002` | `poisoning_bites` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `TOX_003` | `poisoning_bites` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `TOX_004` | `poisoning_bites` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `TOX_005` | `poisoning_bites` | AMBER | v1 | `draft` | `TO VERIFY` | `None` |
| `PREG_001` | `pregnancy` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `PREG_002` | `pregnancy` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `PREG_003` | `pregnancy` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `PREG_004` | `pregnancy` | RED | v1 | `draft` | `TO VERIFY` | `None` |
| `PREG_005` | `pregnancy` | AMBER | v1 | `draft` | `TO VERIFY` | `None` |
