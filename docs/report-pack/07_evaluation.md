# 07 — Evaluation Results, Ablations & Pending External Studies

All metrics in this document come directly from JSON result artifacts under [`evaluation/results/`](file:///b:/Semester-8/Project/arogyapath/evaluation/results/) aggregated into [`facts.json:evaluation`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json).

> [!IMPORTANT]
> **Critical Honesty Disclosures (Read Before Citing Any Number):**
> 1. **Offline Simulation Only (`S0`, `S1`, `S3`, `RAG`):** All LLM-involved evaluation runs recorded in `evaluation/results/` used `model_name: "sim-gemini-v1"` / `model_version: "offline_simulated"` (deterministic simulator, `seed: 42`, `temperature: 0.0`). Live Gemini API (`LLM_PROVIDER=gemini`) runs are **PENDING** (`GEMINI_API_KEY` not evaluated in benchmark scripts).
> 2. **Held-Out Test Split Unexecuted:** `0` runs exist for the `150`-vignette `test` split (`triage_test_split_runs_present: []`) [`facts.json:evaluation.triage_test_split_runs_present`]. Held-out evaluation is **PENDING** (`test_split_guard` intentionally blocks test execution until clinician sign-off).
> 3. **Synthetic Corpora & Samples:** `vignettes.csv` (`300`), `households.csv` (`150`), `scheme_questions.csv` (`100`), `facility_scenarios.csv` (`50`, synthetic Trichy fixture), and `usability_sample.csv` (`24`, `synthetic_sample: true`) are all synthetic. Zero real patients or external human evaluators were tested [`evaluation/README.md`].
> 4. **Rule & Answer Annotations Pending:** `45/45` triage rules are `draft` (`approved: 0`), and `0/100` rows in `answers_for_annotation.csv` have human faithfulness ratings (**PENDING**) [`facts.json:evaluation.scheme_annotations_completed`].

---

## 1. Triage Benchmark (`dev` Split, `n = 150`, `n_red = 60`)

Baseline systems compared on the `150`-vignette `dev` split [`facts.json:evaluation.triage_dev_runs`], [`table_eval_triage_dev.csv`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/table_eval_triage_dev.csv):
- **S0:** Direct zero-shot simulated LLM (`sim-gemini-v1` / `offline_simulated`).
- **S1:** Tanglish normaliser + simulated LLM (`sim-gemini-v1` / `offline_simulated`).
- **S2:** Deterministic rules + keywords only (`deterministic_rules_keywords` / `rules_v1`, zero LLM).
- **S3:** Full ArogyaPath pipeline (keywords + normaliser + simulated extraction + rules + `I1`/`I2`/`I3` + simulated escalate-only check).

| Run (`dev`, `n=150`) | Model / Mode | RED Recall [95% CI] | Under-Triage Rate [95% CI] | Over-Triage Rate [95% CI] | Weighted Kappa [95% CI] | Macro F1 [95% CI] | Median / p95 (ms) |
|---|---|---|---|---|---|---|---|
| `S0_none_dev` | `sim-gemini-v1` (offline sim) | 0.7333 [0.6274, 0.8449] | 0.2667 [0.2000, 0.3400] | 0.0400 [0.0133, 0.0733] | 0.6934 [0.5934, 0.7824] | 0.6877 [0.6128, 0.7575] | 4.88 / 7.27 |
| `S1_none_dev` | `sim-gemini-v1` (offline sim) | 0.9000 [0.8196, 0.9692] | 0.2533 [0.1867, 0.3267] | 0.0800 [0.0400, 0.1268] | 0.6026 [0.4729, 0.7094] | 0.6385 [0.5611, 0.7077] | 3.62 / 4.56 |
| `S2_none_dev` | `rules_v1` (deterministic only) | **0.9333** [0.8627, 0.9851] | **0.0267** [0.0067, 0.0533] | 0.2000 [0.1333, 0.2667] | **0.7249** [0.6607, 0.7902] | 0.5816 [0.5509, 0.6120] | **2.49 / 4.01** |
| `S3_none_dev` | `sim-gemini-v1` (full sim) | **0.9333** [0.8627, 0.9851] | **0.0267** [0.0067, 0.0533] | 0.2133 [0.1467, 0.2800] | 0.6667 [0.5735, 0.7587] | 0.5689 [0.5346, 0.6000] | 8.23 / 13.14 |

### 1.1 Per-Language Triage Breakdown (`n = 50` per language)
| Run | Language | RED Recall | Under-Triage Rate | Weighted Kappa | Macro F1 |
|---|---|---:|---:|---:|---:|
| `S0_none_dev` | `ta` (Tamil) | 1.0000 | 0.2000 | 0.8571 | 0.7778 |
| `S0_none_dev` | `en` (English) | 0.8000 | 0.2800 | 0.6448 | 0.7146 |
| `S0_none_dev` | `tanglish` | **0.4000** | 0.3200 | 0.5217 | 0.5362 |
| `S1_none_dev` | `ta` (Tamil) | 1.0000 | 0.2000 | 0.8571 | 0.7778 |
| `S1_none_dev` | `en` (English) | 0.8000 | 0.3200 | 0.6316 | 0.6720 |
| `S1_none_dev` | `tanglish` | **0.9000** | 0.2400 | 0.3182 | 0.4537 |
| `S2_none_dev` | `ta` (Tamil) | **1.0000** | **0.0000** | 0.7619 | 0.6000 |
| `S2_none_dev` | `en` (English) | 0.8000 | 0.0800 | 0.6465 | 0.5432 |
| `S2_none_dev` | `tanglish` | **1.0000** | **0.0000** | 0.7619 | 0.6000 |
| `S3_none_dev` | `ta` (Tamil) | **1.0000** | **0.0000** | 0.7619 | 0.6000 |
| `S3_none_dev` | `en` (English) | 0.8000 | 0.0800 | 0.6465 | 0.5432 |
| `S3_none_dev` | `tanglish` | **1.0000** | **0.0000** | 0.5946 | 0.5639 |

- **Script-Gap Finding ([`fig_script_gap.pdf`](file:///b:/Semester-8/Project/arogyapath/evaluation/results/fig_script_gap.pdf)):** On `dev`, raw zero-shot Tanglish `RED` recall (`S0` `0.4000`) lags Tamil (`1.0000`) and English (`0.8000`), and adding lexicon normalization + deterministic rules raises Tanglish `RED` recall to `1.0000` (`S2`/`S3`) while cutting overall under-triage from `0.2667` (`S0`) to `0.0267` (`S2`/`S3`) [`facts.json:evaluation.triage_dev_runs`].

### 1.2 Ablation Study of `S3` (`dev`, `n = 150`)
| Ablation | Removed Component | RED Recall | Under-Triage | Over-Triage | Weighted Kappa | Macro F1 | p95 (ms) |
|---|---|---:|---:|---:|---:|---:|---:|
| `S3_none_dev` | Full pipeline | 0.9333 | 0.0267 | 0.2133 | 0.6667 | 0.5689 | 13.14 |
| `S3_A1_dev` | **No keywords & no rules (`A1`)** | **0.5333** | 0.1867 | 0.2133 | 0.4086 | 0.4444 | 10.13 |
| `S3_A2_dev` | No Tanglish normaliser (`A2`) | 0.9333 | 0.0267 | 0.2133 | 0.6667 | 0.5689 | 10.71 |
| `S3_A3_dev` | **No `I2`/`I3` safety guards (`A3`)** | 0.9333 | **0.2333** | 0.0267 | 0.7339 | 0.7187 | 13.21 |
| `S3_A4_dev` | No LLM escalate check (`A4`) | 0.9333 | 0.0267 | 0.2000 | 0.7249 | 0.5816 | 8.87 |

- **Observed Safety Trade-Offs:** Removing deterministic rules and keywords (`S3_A1_dev`) collapses `RED` recall from `0.9333` to `0.5333`. Removing `I2`/`I3` anti-false-reassurance guards (`S3_A3_dev`) boosts aggregate F1 (`0.5689 -> 0.7187`) solely by allowing uncertain single-turn cases to resolve `GREEN`, multiplying under-triage nearly 9x (`0.0267 -> 0.2333`) [`facts.json:evaluation.triage_dev_runs`]. Notice that under `offline_simulated` inputs, `S3_A2_dev` equals `S3_none_dev` on RED recall because multilingual keyword matching already captures Tanglish red-flag phrases before normaliser fallback.

---

## 2. Subsystem Evaluations (`scheme_eval`, `facility_eval`, `usability_eval`)

All metrics below are stored in [`facts.json:evaluation`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/facts.json) and formatted in [`table_eval_subsystems.csv`](file:///b:/Semester-8/Project/arogyapath/docs/report-pack/figures/table_eval_subsystems.csv) / `.tex`:

| Subsystem | Metric | Observed Value | Provenance / Conditions |
|---|---|---:|---|
| Scheme Eligibility (`n = 150` synthetic households) | Exact-set accuracy (`cmchis`, `mrmbs`, `pmjay`) | `1.0000` (all 3 schemes `1.0000`) | Run `2026-12-05T08:36:38Z`, synthetic YAML eval rules |
| Scheme RAG (`n = 100` queries, `80` in-corpus, `20` out-of-corpus) | Correct refusal rate (`out_of_corpus`) | `0.9500` (`19/20`) | `sim-gemini-v1` / `offline_simulated`, `6` synthetic corpus chunks, `cache_misses: 75` |
| Scheme RAG (`in_corpus = 80`) | Citation hit rate | `0.4250` | Synthetic corpus + offline simulator; `0/100` human faithfulness ratings (`PENDING`) |
| Scheme RAG (`in_corpus = 80`) | Citation precision | `0.4595` | Synthetic corpus + offline simulator |
| Facility Routing (`n = 50` synthetic Trichy scenarios) | Recommender Top-1 / Top-3 appropriate rate | `0.9000` / `1.0000` | Outperforms nearest-first distance baseline Top-1 `0.2000` / Top-3 `1.0000` [`facility_eval.json`] |
| Facility Routing (`n = 50` synthetic scenarios) | Extra distance km vs nearest facility | Mean `8.29 km` (Median `11.18 km`, Max `15.04 km`) | Trade-off to avoid inappropriate/unequipped nearest facility [`facility_eval.json`] |
| Usability (`n = 12` per arm, **SYNTHETIC**) | System Usability Scale (`SUS`) | `89.38 ± 2.85` (B) vs `61.46 ± 3.61` (A) | `usability_sample.csv` (`synthetic_sample: true`); real human study **PENDING** |
| Usability (`n = 12` per arm, **SYNTHETIC**) | Mean completion duration | `22.80 ± 4.98 s` (B) vs `53.18 ± 8.05 s` (A) | `usability_sample.csv` (`synthetic_sample: true`) [`usability_eval.json`] |

---

## 3. Pending Evaluation Items Required Before Final Paper Claims
1. Clinician verification & approval of `45` triage rules (`status: approved`) and Tamil translations (`70` ontology, `45` rules, `48` Tanglish lexicon, `223` UI strings) -> **PENDING**.
2. Live `GEMINI_API_KEY` runs of `S0`, `S1`, `S3`, and `RAG` on `dev`, followed by one-shot locked execution of `vignettes.csv` `test` split (`n = 150`) -> **PENDING**.
3. Manual completion of all `100` rows in `answers_for_annotation.csv` and indexing of verified TN/Central government scheme PDFs into `backend/app/schemes/corpus/` -> **PENDING**.
4. Import of official TN govt/CMCHIS/PM-JAY/ABDM facility lists into `data/raw/` and clinician/admin verification (`tier = verified`/`listed`) so capability-aware routing can be evaluated on real 5-district facilities rather than the Trichy fixture -> **PENDING**.
5. Real IRB/consent-governed user study (`n >= 12` per arm) to replace `synthetic_sample: true` SUS & timing numbers -> **PENDING**.
