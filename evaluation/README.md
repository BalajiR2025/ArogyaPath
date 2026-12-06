# ArogyaPath Evaluation Harness

Reproducible evaluation suite for ArogyaPath triage, schemes RAG/eligibility, facility recommendation, and usability timing/SUS metrics.

**Safety / Data Policy (Invariant I5):** All evaluation datasets in `evaluation/data/` are 100% synthetic. Never store real patient, household, or clinician PII anywhere in `evaluation/`.

---

## 1. Dataset Formats

All CSV files are UTF-8 (with header row) and strictly validated by `evaluation/loaders.py`. Missing required columns, invalid enums, out-of-range numbers, duplicate IDs, or empty required text fail immediately with `DatasetValidationError`.

### 1.1 `evaluation/data/vignettes.csv` (300 triage vignettes)
Target composition: 100 Tamil (`ta`), 100 English (`en`), 100 Romanised Tamil (`tanglish`), split across `dev` (150) and `test` (150).

| Column | Type / Allowed Values | Notes |
| --- | --- | --- |
| `id` | non-empty string (unique) | e.g., `VIG_EN_001` |
| `language` | `ta`, `en`, `tanglish` | Script/language bucket |
| `text` | non-empty string | Synthetic symptom utterance |
| `age_group` | `under_5`, `child`, `adult`, `over_60` | Patient age bracket |
| `sex` | `f`, `m`, `other`, `unknown` | Patient sex |
| `pregnant` | `true`, `false`, empty (`null`) | Pregnancy flag (`false`/`null` for `m`) |
| `gold_level` | `RED`, `AMBER`, `GREEN` | Gold triage reference label |
| `labeller_1` | `RED`, `AMBER`, `GREEN` | Independent rater 1 label (synthetic or clinician rater) |
| `labeller_2` | `RED`, `AMBER`, `GREEN` | Independent rater 2 label |
| `split` | `dev`, `test` | Holdout evaluation split |
| `category` | non-empty string | Clinical rule family (`breathing`, `chest_heart`, `pregnancy`, etc.) |
| `hard_case_type` | non-empty string | e.g., `none`, `negation`, `vague`, `code_mix`, `pediatric`, `pregnancy` |

### 1.2 `evaluation/data/households.csv` (150 household profiles)
| Column | Type / Allowed Values | Notes |
| --- | --- | --- |
| `id` | non-empty string (unique) | e.g., `HH_EVAL_001` |
| `state` | non-empty string | e.g., `Tamil Nadu` |
| `ration_card_type` | string (`PHH`, `AAY`, `NPHH`, `none`) | Ration card category |
| `income_band` | string (`bpl`, `below_72k`, `above_72k`, `above_300k`) | Income bracket |
| `annual_income_inr` | float `>= 0` | Synthetic annual household income |
| `age_years` | float `[0, 120]` | Member age in years |
| `age_group` | `under_5`, `child`, `adult`, `over_60` | Derived/explicit age bracket |
| `pregnant` | `true`, `false` | Pregnancy status |
| `sex` | `f`, `m`, `other`, `unknown` | Member sex |
| `member_conditions_flag` | semicolon-separated strings (optional) | e.g., `renal;cardiac` |
| `gold_eligible_schemes` | semicolon-separated scheme IDs (or `none`/empty) | e.g., `cmchis;pmjay` |

### 1.3 `evaluation/data/scheme_questions.csv` (100 scheme questions)
| Column | Type / Allowed Values | Notes |
| --- | --- | --- |
| `id` | non-empty string (unique) | e.g., `SQ_001` |
| `question` | non-empty string | Tamil or English question |
| `language` | `en`, `ta` | Expected response language |
| `scheme_code` | optional string | e.g., `cmchis`, `mrmbs`, `pmjay`, or empty |
| `in_corpus` | `true`, `false` | Whether the corpus supports answering |
| `gold_chunk_ref` | non-empty string | Canonical chunk ref `<scheme>:p<page>:c<idx>` or `REFUSE` |

### 1.4 `evaluation/data/facility_scenarios.csv` (50 facility scenarios)
| Column | Type / Allowed Values | Notes |
| --- | --- | --- |
| `id` | non-empty string (unique) | e.g., `FAC_SCEN_001` |
| `level` | `RED`, `AMBER`, `GREEN` | Patient triage urgency |
| `need` | `trauma`, `maternity`, `child`, `cardiac`, `general` | Resolved facility care need |
| `lat` | float `[-90, 90]` | Synthetic query latitude |
| `lon` | float `[-180, 180]` | Synthetic query longitude |
| `scheme` | optional string | e.g., `CMCHIS`, `PMJAY`, `MUDHALVAR`, or empty |
| `gold_ok_facility_ids` | semicolon-separated non-empty list | Acceptable facility `code` or UUIDs |

---

## 2. Running Evaluations

```bash
# Single triage run (S2 rules+keywords requires no LLM key)
python -m evaluation.run_triage_eval --system S2 --ablation none --split dev --provider gemini --seed 42

# Ablation run on dev split
python -m evaluation.run_triage_eval --system S3 --ablation A4 --split dev --provider gemini --seed 42

# Test split (guarded: requires --confirm-final and an up-to-date dev run fingerprint)
python -m evaluation.run_triage_eval --system S3 --ablation none --split test --provider gemini --seed 42 --confirm-final

# Scheme evaluation (eligibility + RAG + exports evaluation/results/answers_for_annotation.csv)
python -m evaluation.run_scheme_eval

# Compute human-annotated hallucination rate from answers_for_annotation.csv
python -m evaluation.run_scheme_eval --compute-hallucination evaluation/results/answers_for_annotation.csv

# Facility recommender vs nearest_first baseline
python -m evaluation.run_facility_eval

# Usability summary from non-PII CSV
python -m evaluation.run_usability_eval --input evaluation/data/usability_sample.csv

# Generate LaTeX tables and PDF figures in evaluation/results/
python -m evaluation.make_tables

# Full evaluation pipeline from Makefile
make eval
```
