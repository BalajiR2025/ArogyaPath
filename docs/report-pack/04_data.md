# 04 — Data Sources, Collectors, Corpora & Ground Truth Status

Every figure and dataset inventory below is sourced from [`facts.json`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json) (`generate_facts.py`), live collector scripts, and repository files. All non-OSM clinical, scheme, and evaluation inputs are explicitly labelled with their review and provenance status (`PENDING` where clinical/human verification is outstanding).

---

## 1. Real Facility Dataset (`facilities_districts.csv`)

### 1.1 District Coverage & Descriptive Counts
ArogyaPath replaces synthetic facility fixtures in runtime seeding with real facilities across five target Tamil Nadu districts configured in Settings [`backend/app/core/config.py`] and [`backend/scripts/collect_facilities/osm_overpass.py:DISTRICT_BBOXES`]:

- **Canonical records exported:** `2166` facilities in [`facilities_districts.csv`](file:///b:/Semester-8/Project/arogyapath/backend/app/facilities/seed/facilities_districts.csv) [`facts.json:datasets.facilities_real.total`], [`data/reports/data_quality_report.md`].
- **By District (`5` districts):**
  - Chennai: `921` [`facts.json:datasets.facilities_real.by_district.Chennai`]
  - Chengalpattu: `398` [`facts.json:datasets.facilities_real.by_district.Chengalpattu`]
  - Kancheepuram: `353` [`facts.json:datasets.facilities_real.by_district.Kancheepuram`]
  - Tiruvallur: `269` [`facts.json:datasets.facilities_real.by_district.Tiruvallur`]
  - Ranipet: `225` [`facts.json:datasets.facilities_real.by_district.Ranipet`]
  - *(Generated table: [`table_facilities_districts.csv`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/table_facilities_districts.csv) / `.tex`)*
- **By Facility Class:** `general_hospital`: `1175`; `clinic`: `991`; `medical_college`: `0`; `multispeciality_hospital`: `0`; `nursing_home`: `0`; `chc`: `0`; `phc`: `0` [`facts.json:datasets.facilities_real.by_class`].
- **By Confidence Tier:** `mapped`: `2166` (`100%`); `listed`: `0`; `verified`: `0` [`facts.json:datasets.facilities_real.by_tier`], [`data/reports/data_quality_report.md`].
- **Attribute Completeness:**
  - Explicitly marked 24x7 (`is_24x7=true`): `20 / 2166` (`0.9%`) [`facts.json:datasets.facilities_real.open_24x7_count`], [`data/reports/data_quality_report.md`].
  - With phone number: `77 / 2166` (`3.6%`) [`facts.json:datasets.facilities_real.with_phone_count`], [`data/reports/data_quality_report.md`].
  - With explicit capability tags (`healthcare:speciality` / structured tags): `1101 / 2166` (`50.8%`) [`facts.json:datasets.facilities_real.with_capabilities_count`], [`data/reports/data_quality_report.md`].
- **Retrieval & Attribution:** Retrieved `2026-12-05` (`2026-12-05T18:07:51.217528+00:00` in report) via OpenStreetMap Overpass API (`© OpenStreetMap contributors`, ODbL, `https://www.openstreetmap.org/copyright`) [`facts.json:datasets.facilities_real.retrieval_dates`], [`data/reports/data_quality_report.md`], [`osm_overpass.py:18-19`].
- **Outdated Doc Deviation:** [`docs/data-sources.md`](file:///b:/Semester-8/Project/arogyapath/docs/data-sources.md) still references the earlier synthetic template schema (`facilities_template.csv`); the active collector and CSV are [`build_dataset.py`](file:///b:/Semester-8/Project/arogyapath/backend/scripts/collect_facilities/build_dataset.py) and [`facilities_districts.csv`](file:///b:/Semester-8/Project/arogyapath/backend/app/facilities/seed/facilities_districts.csv). Note that a `5`-row synthetic test fixture [`synthetic_facilities_fixture.csv`](file:///b:/Semester-8/Project/arogyapath/backend/tests/fixtures/synthetic_facilities_fixture.csv) is kept exclusively for isolated unit/recommender tests [`facts.json:datasets.facilities_synthetic_test_fixture`].

### 1.2 Collector Pipeline, Compliance & Deduplication
| Source / Collector | File | Permitted Ingestion Method | Current Local Inputs | Terms / Scraping Restrictions |
|---|---|---|---|---|
| OpenStreetMap (Overpass) | [`osm_overpass.py`](file:///b:/Semester-8/Project/arogyapath/backend/scripts/collect_facilities/osm_overpass.py) | Bounding-box Overpass QL (`amenity` & `healthcare` nodes/ways/relations) with JSON file cache in `data/raw/cache/` (`overpass_*.json`) and `45 s` timeout | `5` cached district JSON files (`2026-12-05`) | Requires ODbL attribution (`© OpenStreetMap contributors`) |
| CMCHIS & PM-JAY Empanelment | [`empanelment.py`](file:///b:/Semester-8/Project/arogyapath/backend/scripts/collect_facilities/empanelment.py) | Manual CSV/JSON exports placed in `data/raw/` (`cmchis_*`, `pmjay_*`) | `0` manual files currently supplied | Automated scraping of `pmjay.gov.in` & `cmchistn.com` disallowed under GIGW, IT Act & anti-bot controls [`empanelment.py:15-18`] |
| TN Govt Hospitals / CHC / PHC | [`tn_govt.py`](file:///b:/Semester-8/Project/arogyapath/backend/scripts/collect_facilities/tn_govt.py) | Manual CSVs in `data/raw/` (`tn_hospitals_*`, `tn_chc_*`, `tn_phc_*`) | `0` manual files currently supplied | Mass automated crawling of `tnhealth.tn.gov.in` / `nhm.tn.gov.in` disallowed under GIGW & IT Act [`tn_govt.py:15-18`] |
| ABDM Health Facility Registry | [`abdm_hfr.py`](file:///b:/Semester-8/Project/arogyapath/backend/scripts/collect_facilities/abdm_hfr.py) | Manual `abdm_hfr_*.csv` exports or credentialed API (`ABDM_CLIENT_ID` / `ABDM_CLIENT_SECRET`) | `0` manual exports; no ABDM API keys configured | Anonymous bulk scraping of `facility.abdm.gov.in` prohibited by NHA/ABDM Terms & HDMP [`abdm_hfr.py:15-19`] |
| Third-party directories | — | Prohibited | None | Google Maps, insurance-comparison, and paid/aggregator directories explicitly excluded [`data_quality_report.md:33`] |

- **Deduplication & Review Queues (`merge_and_dedupe.py`, `build_dataset.py`):**
  - Facilities within `<= 100 m` (Haversine distance) with matching normalized names (excluding common stop tokens such as `hospital`, `clinic`, `govt`, `pvt`, `ltd` via `STOP_TOKENS`) or matching normalized addresses are merged [`merge_and_dedupe.py:18-75`].
  - **Merged duplicates removed:** `1944` [`facts.json:datasets.facilities_real.merged_duplicates_100m`].
  - **Uncertain pairs flagged for human review:** `39` pairs in [`uncertain_duplicates.csv`](file:///b:/Semester-8/Project/arogyapath/data/reports/uncertain_duplicates.csv) [`facts.json:datasets.facilities_real.uncertain_duplicate_pairs`].
  - **Manual verification queue:** `1180` rows exported in [`verification_queue.csv`](file:///b:/Semester-8/Project/arogyapath/data/reports/verification_queue.csv) [`facts.json:datasets.facilities_real.verification_queue_rows`].
- **No-Hallucination Provenance Rules (`schema.py`):**
  - `open_24x7` is `true` ONLY when explicitly tagged/stated by a source (`open_24x7: false` default) [`schema.py:85`].
  - Capabilities are mapped ONLY from structured speciality fields via `SPECIALITY_TO_CAPABILITY` (`NEVER` inferred from facility names) [`schema.py:20-62,95-105`].
  - `confidence_tier` is `verified` ONLY when `verified_by` is non-empty and `verified_at` is within `90` days; `listed` ONLY when an official list explicitly named a speciality; otherwise `mapped` [`schema.py:108-129`]. Currently **all 2166 records are `mapped`** because no official manual exports (`data/raw/`) or admin verifications have been applied yet (`PENDING`) [`facts.json:datasets.facilities_real.by_tier`].

---

## 2. Clinical Knowledge, Ontology, Lexicon & Care-Need Mappings

| Artifact | Path | Counts | Provenance / Verification Status |
|---|---|---|---|
| Symptom Ontology (`v1`) | [`backend/app/triage/ontology.yaml`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/ontology.yaml) | `70` symptoms across `10` body systems [`facts.json:triage.ontology`] | **PENDING:** `70/70` Tamil translations marked `review: "needed"` [`facts.json:triage.ontology.tamil_review_needed_count`] |
| Clinical Triage Rules (`8` YAML files) | `backend/app/triage/rules/*.yaml` | `45` rules (`32` RED, `12` AMBER, `1` GREEN) across `8` categories [`facts.json:triage.rules`] | **PENDING:** `45/45` have `status: draft`, `source: "TO VERIFY"`, `reviewed_by: null`, and `tamil_review_needed_count: 45` [`facts.json:triage.rules.appendix`] |
| Bilingual Negation-Aware Keywords (`v1`) | [`backend/app/triage/keywords.yaml`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/keywords.yaml) | `21` entries (`18` RED, `2` AMBER, `1` GREEN), `180` phrases (`82` EN, `50` TA, `48` Tanglish), negation cues (`17` EN, `5` TA, `8` Tanglish) [`facts.json:triage.keywords`] | Built & unit-tested [`test_keywords.py`]; medical/linguistic review **PENDING** |
| Tanglish Normalization Lexicon (`v1`) | [`backend/app/triage/tanglish_lexicon.yaml`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/tanglish_lexicon.yaml) | `48` Tanglish-to-English mappings, `33` known connectors [`facts.json:triage.tanglish_lexicon`] | **PENDING:** `48/48` mappings marked `review: "needed"` [`facts.json:triage.tanglish_lexicon.review_needed_count`] |
| Clarifying Question Bank | [`backend/app/triage/questions.py`](file:///b:/Semester-8/Project/arogyapath/backend/app/triage/questions.py) | `11` bilingual binary danger-sign questions (`priority` `10`–`60`) [`facts.json:triage.clarifying_questions`] | Built & unit-tested; clinician wording sign-off **PENDING** |
| Facility Need Mapping (`v2`) | [`backend/app/facilities/need_mapping.yaml`](file:///b:/Semester-8/Project/arogyapath/backend/app/facilities/need_mapping.yaml) | `10` needs, `16` allowed capability codes, `8/8` rule categories mapped, `10/10` body systems mapped, `47` symptom overrides [`facts.json:triage.need_mapping`] | Validated programmatically against ontology & rules [`need_mapper.py:56-73`]; medical sign-off **PENDING** |

---

## 3. Government Scheme Rule Templates & RAG Corpora

- **Production Scheme Rule Templates (`backend/app/schemes/rules/`):**
  - `3` draft YAML templates exist on disk: [`cmchis.yaml`](file:///b:/Semester-8/Project/arogyapath/backend/app/schemes/rules/cmchis.yaml), [`mrmbs.yaml`](file:///b:/Semester-8/Project/arogyapath/backend/app/schemes/rules/mrmbs.yaml), and [`pmjay.yaml`](file:///b:/Semester-8/Project/arogyapath/backend/app/schemes/rules/pmjay.yaml). *(Note: `facts.json:datasets.schemes.production_rule_templates` reported `[]` in `generate_facts.py` because its check expected a different path/flag; reading [`cmchis.yaml`](file:///b:/Semester-8/Project/arogyapath/backend/app/schemes/rules/cmchis.yaml) confirms all three exist as `status: draft` placeholders with `op: to_verify`, `value: TO VERIFY`, `source_url: TO VERIFY`, `last_verified: TO VERIFY`, `reviewed_by: null`.)*
  - **Runtime Consequence (`cannot_tell`):** Because production eligibility rules are `draft` / `TO VERIFY` placeholders, `POST /schemes/eligibility` truthfully returns `status="cannot_tell"`, `rule_status="draft"` rather than inventing eligibility determinations [`09_demo_script.md` live capture]. Replacing `TO VERIFY` with verified official TN/Central criteria is **PENDING**.
- **Production Scheme RAG Corpus & FAISS Index:**
  - [`backend/app/schemes/corpus/README.md`](file:///b:/Semester-8/Project/arogyapath/backend/app/schemes/corpus/README.md) contains only instructions (`0` real official government PDFs/manifest files placed in `corpus/`). **PENDING.**
  - [`backend/app/schemes/index_data/chunks_meta.json`](file:///b:/Semester-8/Project/arogyapath/backend/app/schemes/index_data/chunks_meta.json) holds `1` placeholder synthetic test chunk (`chunk_id: 5ed43e0a-...`, `source_url: https://cmchis.example.invalid/cardiac-note.txt`, `CMCHIS Cardiac Note`) paired with `schemes.faiss` (`1069` bytes) [`facts.json:datasets.schemes.indexed_chunks_count`]. Real scheme corpus indexing is **PENDING**.
- **Evaluation Synthetic Scheme Corpus (`evaluation/scheme_corpus/`):**
  - `3` synthetic files (`cmchis_synth.txt`, `mrmbs_synth.txt`, `pmjay_synth.txt`, all `source_url: https://example.invalid/eval/...`, `last_verified: 2026-11-15T00:00:00Z`) [`facts.json:datasets.schemes.eval_corpus_documents`], indexed into `6` chunks during offline `scheme_eval` [`facts.json:evaluation.scheme_eval.rag.indexed_chunks`].

---

## 4. Synthetic Evaluation Datasets & Ground Truth Labels

All evaluation datasets under [`evaluation/data/`](file:///b:/Semester-8/Project/arogyapath/evaluation/data/) are **synthetic**; no patient data, real EHR records, or external human clinician validations exist in the repository [`evaluation/README.md`]:

1. **Multilingual Triage Vignettes (`evaluation/data/vignettes.csv`):**
   - `300` synthetic vignettes balanced evenly by language (`en`: `100`, `ta`: `100`, `tanglish`: `100`) and split (`dev`: `150`, `test`: `150`) [`facts.json:datasets.vignettes`].
   - Gold-label class distribution: `RED`: `120` (`40%`), `AMBER`: `120` (`40%`), `GREEN`: `60` (`20%`) [`facts.json:datasets.vignettes.by_gold_level`].
   - Dual synthetic annotator consistency (`vignettes.csv`): `labeller_1 == gold` on `291/300` (`97.0%`), `labeller_2 == gold` on `276/300` (`92.0%`), `labeller_1 == labeller_2` on `267/300` (`89.0%`) [`facts.json:datasets.vignettes`]. External clinician adjudication of `vignettes.csv` is **PENDING**, and the `150`-case `test` split remains **unexecuted (`PENDING`)** (`0` test runs in [`evaluation/results/`](file:///b:/Semester-8/Project/arogyapath/evaluation/results/)) [`facts.json:evaluation.triage_test_split_runs_present`].
   - Auxiliary `vignettes_dev.csv`: `60`-row quick subset for pytest (`test_dev_vignettes_and_cli.py`) [`facts.json:datasets.vignettes.dev_subset_file_rows`].
2. **Household Scheme Eligibility (`evaluation/data/households.csv`):**
   - `150` synthetic households across ration-card categories (`AAY`: `38`, `PHH`: `38`, `NPHH`: `37`, `none`: `37`), with `12` marked `pregnant=true` [`facts.json:datasets.households`].
3. **Scheme Q&A (`evaluation/data/scheme_questions.csv`):**
   - `100` synthetic queries (`en`: `62`, `ta`: `38`), with `80` in-corpus and `20` out-of-corpus refusal probes [`facts.json:datasets.scheme_questions`].
   - **Human Annotation File (`answers_for_annotation.csv`):** `0 / 100` rows annotated (`PENDING`) [`facts.json:evaluation.scheme_annotations_completed`].
4. **Facility Routing Scenarios (`evaluation/data/facility_scenarios.csv`):**
   - `50` synthetic Trichy scenarios (`RED`: `25`, `AMBER`: `20`, `GREEN`: `5`; needs: `general`: `15`, `cardiac`: `10`, `maternity`: `10`, `trauma`: `10`, `child`: `5`) tested against synthetic facility capabilities [`facts.json:datasets.facility_scenarios`]. *(Note: Trichy evaluation fixture pre-dates the 5-district Chennai-region OSM collection; real 5-district end-to-end clinical need-routing evaluation on real `mapped` OSM data is **PENDING** because `0` real facilities are tier `verified`/`listed` yet.)*
5. **Usability Sample (`evaluation/data/usability_sample.csv`):**
   - `24` synthetic participant timing/SUS records (`A_baseline`: `12`, `B_arogyapath`: `12`) [`facts.json:datasets.usability_sample`]. Marked `synthetic_sample: true` in [`usability_eval.json`](file:///b:/Semester-8/Project/arogyapath/evaluation/results/usability_eval.json); real human user study is **PENDING**.

---

## 5. Frontend Localisation & Captured Screenshots

- **i18n Strings (`frontend/src/i18n/en.json`, `ta.json`):** `223` English keys and `223` Tamil keys (`100%` key parity); `223 / 223` Tamil UI strings currently carry `review: "needed"` metadata awaiting native/clinical Tamil sign-off (**PENDING**) [`facts.json:datasets.i18n`].
- **Captured Redesign Screenshots (`docs/screens/`, mirrored to `docs/report-pack/figures/screens/`):** `44` PNG renders covering Desktop (`1280x800`) and Mobile (`390x844`) views across EN and TA for Home, Emergency, Symptoms, Results (`RED`/`AMBER`/`GREEN`), Hospitals, Schemes, Cases, Sign-in, ASHA, and Admin portals [`facts.json:datasets.screenshots_in_docs_screens`], [`figures/screens/README.md`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/screens/README.md).
