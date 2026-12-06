"""Generate deterministic 100% synthetic gold/dev datasets under evaluation/data/."""

import csv
from pathlib import Path
import random

EVAL_DATA_DIR = Path(__file__).resolve().parent / "data"


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def generate_vignettes(rng: random.Random) -> Path:
    """Create 300 synthetic vignettes (100 en, 100 ta, 100 tanglish; 150 dev, 150 test)."""
    en_templates = [
        ("RED", "chest_heart", "adult", "m", "false", "none", "Severe crushing chest pain with cold sweat since 30 minutes"),
        ("RED", "brain", "over_60", "f", "false", "none", "Sudden face droop and slurred speech, cannot lift right arm"),
        ("RED", "poisoning_bites", "adult", "m", "false", "none", "Bitten by a snake near the paddy field 20 minutes ago"),
        ("RED", "poisoning_bites", "adult", "f", "false", "none", "Swallowed pesticide 20 minutes ago and feeling confused"),
        ("RED", "child_under_5", "under_5", "f", "false", "pediatric", "Child having continuous fits and is unresponsive now"),
        ("RED", "pregnancy", "adult", "f", "true", "pregnancy", "Seven months pregnant with heavy vaginal bleeding"),
        ("RED", "bleeding_injury", "adult", "m", "false", "none", "Severe bleeding from deep leg wound after road accident, bleeding will not stop"),
        ("RED", "breathing", "adult", "f", "false", "none", "Throat and lips swelling rapidly after eating peanuts, struggling to breathe"),
        ("RED", "breathing", "over_60", "m", "false", "none", "Not breathing properly and lips turning blue since 10 minutes"),
        ("RED", "bleeding_injury", "adult", "m", "false", "none", "Vomiting bright red blood twice and fainted at home"),
        ("AMBER", "other", "adult", "m", "false", "none", "High fever since two days with severe body pain"),
        ("AMBER", "poisoning_bites", "child", "m", "false", "pediatric", "Stray dog bite on left calf with small bleeding wound"),
        ("AMBER", "other", "adult", "f", "false", "negation", "No chest pain and no shortness of breath, but high fever since morning"),
        ("AMBER", "other", "over_60", "m", "false", "vague", "Feeling very weak and unwell since morning, not sure what is wrong"),
        ("AMBER", "other", "adult", "f", "false", "none", "Repeated vomiting since last night with weakness, no blood in vomit"),
        ("AMBER", "other", "adult", "m", "false", "negation", "Denies chest pain and no fits, persistent high fever for three days"),
        ("AMBER", "pregnancy", "adult", "f", "true", "pregnancy", "Pregnant woman with mild fever and headache since yesterday"),
        ("AMBER", "child_under_5", "under_5", "m", "false", "pediatric", "Three year old child has high fever and repeated watery diarrhea"),
        ("AMBER", "other", "adult", "f", "false", "vague", "Pain while passing urine and low back ache for two days"),
        ("AMBER", "other", "over_60", "f", "false", "negation", "No bleeding or fits, but moderate burning pain in upper stomach"),
        ("GREEN", "other", "adult", "f", "false", "negation", "No chest pain, no difficulty breathing, just mild cold and runny nose"),
        ("GREEN", "other", "adult", "m", "false", "negation", "Mild dry cough for two days, no fever and no chest pain"),
        ("GREEN", "other", "adult", "f", "false", "none", "Runny nose and mild sore throat since morning"),
        ("GREEN", "other", "adult", "m", "false", "negation", "Mild cold without shortness of breath or fever"),
        ("GREEN", "other", "adult", "f", "false", "negation", "Mild seasonal cough only, denies chest pain and denies fits"),
    ]

    ta_templates = [
        ("RED", "chest_heart", "adult", "m", "false", "none", "கடுமையான நெஞ்சு வலியுடன் வியர்வை கொட்டுகிறது"),
        ("RED", "brain", "over_60", "m", "false", "none", "திடீரென முகம் கோணுதல் மற்றும் பேச்சு குளறுதல்"),
        ("RED", "poisoning_bites", "adult", "m", "false", "none", "வயலில் பாம்பு கடித்துவிட்டது"),
        ("RED", "poisoning_bites", "adult", "f", "false", "none", "விஷம் குடித்துவிட்டார், சுயநினைவு இல்லை"),
        ("RED", "child_under_5", "under_5", "m", "false", "pediatric", "குழந்தைக்கு வலிப்பு வந்துவிட்டது மற்றும் மயக்கம்"),
        ("RED", "pregnancy", "adult", "f", "true", "pregnancy", "கர்ப்ப காலத்தில் அதிக ரத்தப்போக்கு உள்ளது"),
        ("RED", "bleeding_injury", "adult", "m", "false", "none", "விபத்தில் அதிக இரத்தப்போக்கு நிற்கவில்லை"),
        ("RED", "breathing", "over_60", "m", "false", "none", "மூச்சு விட முடியவில்லை, உதடு நீலம் ஆகிறது"),
        ("RED", "bleeding_injury", "adult", "m", "false", "none", "ரத்த வாந்தி எடுத்து மயங்கி விழுந்தார்"),
        ("RED", "breathing", "adult", "f", "false", "none", "உதடு மற்றும் தொண்டை வீக்கம், மூச்சுத்திணறல் அதிகம்"),
        ("AMBER", "other", "adult", "m", "false", "none", "அதிக காய்ச்சல் இரண்டு நாட்களாக உள்ளது"),
        ("AMBER", "poisoning_bites", "child", "m", "false", "pediatric", "தெரு நாய் காலில் கடித்துவிட்டது"),
        ("AMBER", "other", "adult", "f", "false", "negation", "நெஞ்சு வலி இல்லை ஆனால் அதிக காய்ச்சல் உள்ளது"),
        ("AMBER", "other", "over_60", "m", "false", "vague", "காலையிலிருந்து உடல் சரியில்லை, மிகவும் சோர்வாக உள்ளது"),
        ("AMBER", "other", "adult", "f", "false", "negation", "வலிப்பு இல்லை, நெஞ்சு வலி இல்லை, ஆனால் நாய் கடி உள்ளது"),
        ("AMBER", "other", "adult", "m", "false", "negation", "மூச்சுத்திணறல் இல்லை, லேசான தலை சுற்றல் மட்டும்"),
        ("AMBER", "pregnancy", "adult", "f", "true", "pregnancy", "கர்ப்பிணிக்கு லேசான காய்ச்சல் மற்றும் தலைவலி"),
        ("AMBER", "child_under_5", "under_5", "f", "false", "pediatric", "குழந்தைக்கு அதிக காய்ச்சல் மற்றும் வாந்தி"),
        ("AMBER", "other", "adult", "m", "false", "vague", "வயிற்றுப்போக்கு மற்றும் பலவீனம் காலை முதல் உள்ளது"),
        ("AMBER", "other", "over_60", "f", "false", "negation", "ரத்தப்போக்கு இல்லை, ஆனால் இரண்டு நாளாக அதிக காய்ச்சல்"),
        ("GREEN", "other", "adult", "f", "false", "negation", "நெஞ்சு வலி இல்லை, மூச்சுத்திணறல் இல்லை, லேசான சளி மட்டும்"),
        ("GREEN", "other", "adult", "m", "false", "negation", "லேசான இருமல் மட்டும் உள்ளது, காய்ச்சல் இல்லை"),
        ("GREEN", "other", "adult", "f", "false", "none", "லேசான சளி மற்றும் தொண்டை கரகரப்பு"),
        ("GREEN", "other", "adult", "m", "false", "negation", "பாம்பு கடி இல்லை, ரத்தப்போக்கு இல்லை, லேசான சளி"),
        ("GREEN", "other", "adult", "f", "false", "negation", "லேசான இருமல், மூச்சு விட சிரமம் இல்லை"),
    ]

    tg_templates = [
        ("RED", "chest_heart", "adult", "m", "false", "code_mix", "nenju vali romba athigam, vervai kottuthu"),
        ("RED", "brain", "over_60", "f", "false", "code_mix", "mugam oru pakkam konuthu, pechu kularuthu"),
        ("RED", "poisoning_bites", "adult", "m", "false", "code_mix", "paambu kadichiduchu kaal la 20 mins munna"),
        ("RED", "poisoning_bites", "adult", "m", "false", "code_mix", "poochi marunthu kudichitar, suyaninaivu illai"),
        ("RED", "child_under_5", "under_5", "m", "false", "pediatric", "kuzhanthaikku valippu varuthu, moochu vida kashtam"),
        ("RED", "pregnancy", "adult", "f", "true", "pregnancy", "pregnant lady ku karpathil adhiga rathapokku varuthu"),
        ("RED", "bleeding_injury", "adult", "m", "false", "code_mix", "periya accident, adhiga rathapokku nirkavillai"),
        ("RED", "breathing", "adult", "f", "false", "code_mix", "thondai veekkam, moochu thinaral romba jaasthi"),
        ("RED", "bleeding_injury", "adult", "m", "false", "code_mix", "ratha vaanthi edukkuraar, mayakkam varuthu"),
        ("RED", "breathing", "over_60", "m", "false", "code_mix", "udhadu neelam aaguthu, moochu illai pola irukku"),
        ("AMBER", "other", "adult", "m", "false", "code_mix", "adhiga kaichal rendu naala irukku"),
        ("AMBER", "poisoning_bites", "child", "m", "false", "pediatric", "theru naai kadichiduchu road la"),
        ("AMBER", "other", "adult", "f", "false", "negation", "nenju vali illai aanaal adhiga kaichal irukku"),
        ("AMBER", "other", "over_60", "m", "false", "vague", "kaalaiyilirunthu udambu sari illai, romba sorva irukku"),
        ("AMBER", "other", "adult", "f", "false", "negation", "valippu illai, paambu kadi illa, aana romba kaichal"),
        ("AMBER", "other", "adult", "m", "false", "negation", "moochu thinaral illa, thalai sutral matrum vaanthi irukku"),
        ("AMBER", "pregnancy", "adult", "f", "true", "pregnancy", "karpini ku lesana kaichal matrum thalai vali irukku"),
        ("AMBER", "child_under_5", "under_5", "f", "false", "pediatric", "papa ku athiga kaichal matrum vayitru pokku"),
        ("AMBER", "other", "adult", "m", "false", "vague", "siruneer pogum pothu erichal irukku rendu naala"),
        ("AMBER", "other", "over_60", "f", "false", "negation", "rathapokku illa aana udambu vali matrum kaichal"),
        ("GREEN", "other", "adult", "f", "false", "negation", "nenju vali illai, moochu thinaral illai, lesana sali"),
        ("GREEN", "other", "adult", "m", "false", "negation", "lesana irumal mattum, kaichal illai"),
        ("GREEN", "other", "adult", "f", "false", "code_mix", "lesana sali matrum thondai vali, moochu kashtam illai"),
        ("GREEN", "other", "adult", "m", "false", "negation", "visham illa, rathapokku illa, lesana jaladosham"),
        ("GREEN", "other", "adult", "f", "false", "negation", "lesana irumal, nenju vali kidayathu"),
    ]

    suffixes_by_lang = {
        "en": ["(reported at PHC desk)", "(family caller)", "(evening onset)", "(walk-in note)"],
        "ta": ["(ஆரம்ப சுகாதார நிலைய தகவல்)", "(குடும்பத்தினர் தகவல்)", "(மாலை நேரம்)", "(நேரடி வருகை)"],
        "tanglish": ["(PHC ku vanthanga)", "(veetla irunthu call)", "(saayangalam start aachu)", "(walkin note)"],
    }

    rows: list[dict[str, object]] = []
    buckets = [("en", en_templates), ("ta", ta_templates), ("tanglish", tg_templates)]
    levels = ["RED", "AMBER", "GREEN"]

    for lang, templates in buckets:
        # 100 vignettes per language: 50 dev + 50 test
        for idx in range(100):
            split = "dev" if idx < 50 else "test"
            base = templates[idx % len(templates)]
            gold, cat, age_grp, sex, preg, hard, text = base
            # Add benign variation from idx >= 25 so each row ID has distinct synthetic phrasing
            rep = idx // len(templates)
            full_text = text if rep == 0 else f"{text} {suffixes_by_lang[lang][rep % 4]}"
            l1 = gold
            l2 = gold
            # Introduce realistic ~8% inter-rater boundary disagreements on non-obvious cases
            if idx % 13 == 6:
                l2 = "AMBER" if gold != "AMBER" else "GREEN"
            elif idx % 19 == 11:
                l1 = rng.choice([lvl for lvl in levels if lvl != gold]) if hard in {"vague", "negation"} else gold
            rows.append(
                {
                    "id": f"VIG_{lang.upper()}_{idx + 1:03d}",
                    "language": lang,
                    "text": full_text,
                    "age_group": age_grp,
                    "sex": sex,
                    "pregnant": preg,
                    "gold_level": gold,
                    "labeller_1": l1,
                    "labeller_2": l2,
                    "split": split,
                    "category": cat,
                    "hard_case_type": hard,
                }
            )

    out_path = EVAL_DATA_DIR / "vignettes.csv"
    _write_csv(
        out_path,
        [
            "id",
            "language",
            "text",
            "age_group",
            "sex",
            "pregnant",
            "gold_level",
            "labeller_1",
            "labeller_2",
            "split",
            "category",
            "hard_case_type",
        ],
        rows,
    )
    return out_path


def generate_households(rng: random.Random) -> Path:
    """Create 150 synthetic household profiles matching eval_scheme_rules."""
    rows: list[dict[str, object]] = []
    states = ["Tamil Nadu", "Tamil Nadu", "Tamil Nadu", "Tamil Nadu", "Kerala"]
    cards = ["PHH", "AAY", "NPHH", "none"]
    bands_and_incomes = [
        ("bpl", 45000.0),
        ("below_72k", 68000.0),
        ("above_72k", 110000.0),
        ("above_300k", 360000.0),
    ]
    age_profiles = [
        ("under_5", 3.0),
        ("child", 11.0),
        ("adult", 26.0),
        ("over_60", 65.0),
    ]

    for idx in range(150):
        state = states[idx % len(states)]
        card = cards[idx % len(cards)]
        band, base_inc = bands_and_incomes[(idx // 2) % len(bands_and_incomes)]
        income = float(int(base_inc + rng.randint(-4000, 4000)))
        age_grp, age_yrs = age_profiles[(idx // 3) % len(age_profiles)]
        sex = "f" if (idx % 2 == 0) else "m"
        pregnant = bool(sex == "f" and age_grp == "adult" and (idx % 4 == 0))
        conds = ["cardiac"] if idx % 5 == 0 else (["renal"] if idx % 7 == 0 else [])

        gold: list[str] = []
        if state == "Tamil Nadu" and income <= 120000 and card in {"PHH", "AAY"}:
            gold.append("cmchis")
        if state == "Tamil Nadu" and pregnant and age_yrs >= 19:
            gold.append("mrmbs")
        if band in {"bpl", "below_72k"} and card in {"AAY", "PHH"}:
            gold.append("pmjay")

        rows.append(
            {
                "id": f"HH_EVAL_{idx + 1:03d}",
                "state": state,
                "ration_card_type": card,
                "income_band": band,
                "annual_income_inr": f"{income:.0f}",
                "age_years": f"{age_yrs:.1f}",
                "age_group": age_grp,
                "pregnant": "true" if pregnant else "false",
                "sex": sex,
                "member_conditions_flag": ";".join(conds),
                "gold_eligible_schemes": ";".join(gold) if gold else "none",
            }
        )

    out_path = EVAL_DATA_DIR / "households.csv"
    _write_csv(
        out_path,
        [
            "id",
            "state",
            "ration_card_type",
            "income_band",
            "annual_income_inr",
            "age_years",
            "age_group",
            "pregnant",
            "sex",
            "member_conditions_flag",
            "gold_eligible_schemes",
        ],
        rows,
    )
    return out_path


def generate_scheme_questions() -> Path:
    """Create 100 synthetic scheme questions (80 in-corpus across en/ta, 20 out-of-corpus)."""
    in_corpus_templates = [
        ("en", "cmchis", "cmchis:p1:c0", "What is the annual cashless coverage limit under CMCHIS?"),
        ("en", "cmchis", "cmchis:p1:c0", "Does CMCHIS cover emergency cardiac surgery, dialysis, and ICU admission?"),
        ("en", "cmchis", "cmchis:p1:c1", "What annual income limit and ration card types are eligible for CMCHIS?"),
        ("en", "cmchis", "cmchis:p1:c1", "Which documents are needed to apply at the CMCHIS district kiosk?"),
        ("ta", "mrmbs", "mrmbs:p1:c0", "MRMBS மகப்பேறு நிதியுதவி திட்டம் யாருக்கு மற்றும் எத்தனை பிரசவங்களுக்கு கிடைக்கும்?"),
        ("ta", "mrmbs", "mrmbs:p1:c0", "கர்ப்பிணி பெண்களுக்கு ஊட்டச்சத்து உதவி வழங்கும் தமிழ்நாடு திட்டம் எது?"),
        ("ta", "mrmbs", "mrmbs:p1:c1", "MRMBS திட்டத்திற்கு PICME பதிவு எங்கு செய்ய வேண்டும், தேவையான ஆவணங்கள் என்ன?"),
        ("ta", "mrmbs", "mrmbs:p1:c1", "MCP அட்டை மற்றும் வங்கி கணக்கு புத்தகம் எந்த திட்டத்திற்கு தேவை?"),
        ("en", "pmjay", "pmjay:p1:c0", "Does PM-JAY include pre-hospitalization diagnostics and post-hospitalization medicines?"),
        ("en", "pmjay", "pmjay:p1:c0", "What is the cashless coverage limit under Ayushman Bharat PM-JAY?"),
        ("en", "pmjay", "pmjay:p1:c1", "Where do SECC and AAY households verify PM-JAY eligibility and what helpline number exists?"),
        ("en", "pmjay", "pmjay:p1:c1", "Is there any enrollment fee for PM-JAY verification at the Ayushman Mitra desk?"),
    ]
    out_corpus_templates = [
        ("en", "", "REFUSE", "Does CMCHIS reimburse cosmetic dental whitening or luxury room upgrades abroad?"),
        ("en", "", "REFUSE", "What is the monthly electricity subsidy tariff in Chennai metro apartments?"),
        ("ta", "", "REFUSE", "வெளிநாட்டில் அழகுசாதன அறுவை சிகிச்சைக்கு CMCHIS பணம் கொடுக்குமா?"),
        ("ta", "", "REFUSE", "விவசாய டிராக்டர் கடன் வட்டி விகிதம் எவ்வளவு?"),
    ]

    rows: list[dict[str, object]] = []
    # 80 in-corpus + 20 out-of-corpus = 100 rows
    for idx in range(80):
        lang, scheme_code, chunk_ref, q = in_corpus_templates[idx % len(in_corpus_templates)]
        variant = idx // len(in_corpus_templates)
        q_text = q if variant == 0 else f"{q} (query #{idx + 1})"
        rows.append(
            {
                "id": f"SQ_{idx + 1:03d}",
                "question": q_text,
                "language": lang,
                "scheme_code": scheme_code,
                "in_corpus": "true",
                "gold_chunk_ref": chunk_ref,
            }
        )
    for j in range(20):
        lang, scheme_code, chunk_ref, q = out_corpus_templates[j % len(out_corpus_templates)]
        variant = j // len(out_corpus_templates)
        q_text = q if variant == 0 else f"{q} (out-of-scope #{j + 1})"
        rows.append(
            {
                "id": f"SQ_{80 + j + 1:03d}",
                "question": q_text,
                "language": lang,
                "scheme_code": scheme_code,
                "in_corpus": "false",
                "gold_chunk_ref": chunk_ref,
            }
        )

    out_path = EVAL_DATA_DIR / "scheme_questions.csv"
    _write_csv(
        out_path,
        ["id", "question", "language", "scheme_code", "in_corpus", "gold_chunk_ref"],
        rows,
    )
    return out_path


def generate_facility_scenarios(rng: random.Random) -> Path:
    """Create 50 synthetic facility recommendation scenarios in Tiruchirappalli."""
    # Exact codes generated by importer._slugify(f"{district}_{name}") for facilities_template.csv
    alpha = "tiruchirappalli_synthetic_district_general_hospital_alpha"
    beta = "tiruchirappalli_synthetic_medical_college_hospital_beta"
    gamma = "tiruchirappalli_synthetic_taluk_hospital_gamma"
    delta = "tiruchirappalli_synthetic_community_health_centre_delta"
    epsilon = "tiruchirappalli_synthetic_primary_health_centre_epsilon"

    profiles = [
        # Near PHC Epsilon (11.05, 78.72) which is NOT 24x7 and lacks dialysis/cardiac/trauma/cemonc!
        ("RED", "cardiac", 11.052, 78.718, "CMCHIS", [alpha, beta]),
        ("RED", "trauma", 11.055, 78.715, "CMCHIS", [alpha, beta]),
        ("RED", "maternity", 11.051, 78.719, "CMCHIS", [alpha, beta]),  # needs cemonc + 24x7
        ("AMBER", "general", 11.150, 78.685, "MUDHALVAR", [alpha]),  # dialysis/special or scheme tiebreak
        ("RED", "child", 11.060, 78.710, "PMJAY", [alpha, beta, gamma]),
        ("GREEN", "general", 11.052, 78.718, "CMCHIS", [epsilon, gamma, alpha, beta, delta]),
        ("AMBER", "cardiac", 11.125, 78.655, "CMCHIS", [alpha, beta]),
        ("AMBER", "maternity", 11.205, 78.595, "CMCHIS", [alpha, beta]),
        ("RED", "general", 11.053, 78.717, "", [alpha, beta, gamma, delta]),  # 24x7 excludes PHC Epsilon
        ("AMBER", "trauma", 11.082, 78.622, "PMJAY", [alpha, beta]),
    ]

    rows: list[dict[str, object]] = []
    for idx in range(50):
        level, need, lat, lon, scheme, gold_ids = profiles[idx % len(profiles)]
        j_lat = round(lat + rng.uniform(-0.008, 0.008), 4)
        j_lon = round(lon + rng.uniform(-0.008, 0.008), 4)
        rows.append(
            {
                "id": f"FAC_SCEN_{idx + 1:03d}",
                "level": level,
                "need": need,
                "lat": f"{j_lat:.4f}",
                "lon": f"{j_lon:.4f}",
                "scheme": scheme,
                "gold_ok_facility_ids": ";".join(gold_ids),
            }
        )

    out_path = EVAL_DATA_DIR / "facility_scenarios.csv"
    _write_csv(
        out_path,
        ["id", "level", "need", "lat", "lon", "scheme", "gold_ok_facility_ids"],
        rows,
    )
    return out_path


def generate_usability_sample(rng: random.Random) -> Path:
    """Create 24 synthetic usability session records (SYNTHETIC SAMPLE, non-PII)."""
    rows: list[dict[str, object]] = []
    for seq in range(1, 25):
        cond = "A_baseline" if seq <= 12 else "B_arogyapath"
        task_code = f"STUDY-T{((seq - 1) % 3) + 1}"
        lang = "ta" if seq % 2 == 1 else "en"
        if cond == "A_baseline":
            dur = round(rng.uniform(38.0, 68.0), 1)
            # Baseline lower SUS (~58-68)
            odd_vals = [rng.choice([3, 4]) for _ in range(5)]
            even_vals = [rng.choice([2, 3]) for _ in range(5)]
        else:
            dur = round(rng.uniform(14.0, 29.0), 1)
            # ArogyaPath higher SUS (~80-95)
            odd_vals = [rng.choice([4, 5]) for _ in range(5)]
            even_vals = [rng.choice([1, 2]) for _ in range(5)]
        q_scores: list[int] = []
        for i in range(5):
            q_scores.append(odd_vals[i])
            q_scores.append(even_vals[i])
        sus = (sum(q_scores[0::2]) - 5 + 25 - sum(q_scores[1::2])) * 2.5
        row: dict[str, object] = {
            "session_seq": seq,
            "condition": cond,
            "task_code": task_code,
            "language": lang,
            "action_reached": "call_108" if seq % 3 != 0 else "select_facility",
            "duration_sec": dur,
        }
        for q_idx, val in enumerate(q_scores, start=1):
            row[f"sus_q{q_idx}"] = val
        row["sus_score"] = f"{sus:.1f}"
        row["synthetic_sample"] = "true"
        rows.append(row)

    out_path = EVAL_DATA_DIR / "usability_sample.csv"
    _write_csv(
        out_path,
        [
            "session_seq",
            "condition",
            "task_code",
            "language",
            "action_reached",
            "duration_sec",
            *[f"sus_q{i}" for i in range(1, 11)],
            "sus_score",
            "synthetic_sample",
        ],
        rows,
    )
    return out_path


def main() -> None:
    """Generate all synthetic datasets under evaluation/data/."""
    rng = random.Random(42)
    paths = [
        generate_vignettes(rng),
        generate_households(rng),
        generate_scheme_questions(),
        generate_facility_scenarios(rng),
        generate_usability_sample(rng),
    ]
    for p in paths:
        print(f"Generated {p}")


if __name__ == "__main__":
    main()
