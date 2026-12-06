"""Tests for accent-tolerant, spacing-tolerant, negation-aware keyword matching."""

from app.triage.keywords import match_keywords, normalize_text
from app.triage.schemas import TriageLevel


def test_normalize_text_preserves_tamil_and_strips_latin_accents() -> None:
    assert normalize_text("Snakë-Bite!!") == "snake bite"
    # Tamil combining vowel/virama signs must remain intact
    ta = normalize_text("நெஞ்சு வலி இல்லை!")
    assert ta == "நெஞ்சு வலி இல்லை"


def test_keyword_negation_english_tamil_and_tanglish() -> None:
    for negated in [
        "no chest pain, mild cold",
        "denies fits and without shortness of breath",
        "நெஞ்சு வலி இல்லை, லேசான சளி",
        "மூச்சுத்திணறல் கிடையாது",
        "nenju vali illai, lesana sali",
        "paambu kadi illa, moochu thinaral kidayathu",
    ]:
        res = match_keywords(negated)
        assert res.level != TriageLevel.RED, f"Unexpected RED for negated input: {negated}"
        assert "chest_pain" not in res.present_symptoms
        assert "shortness_of_breath" not in res.present_symptoms


def test_negation_in_first_clause_does_not_suppress_second_clause() -> None:
    res = match_keywords("no chest pain, but severe bleeding from leg")
    assert "chest_pain" in res.absent_symptoms
    assert "severe_bleeding" in res.present_symptoms
    assert res.level == TriageLevel.RED


def test_spacing_tolerance_and_word_boundary_safety() -> None:
    assert match_keywords("snakebite on ankle").level == TriageLevel.RED
    assert match_keywords("moochuthinaral romba").level == TriageLevel.RED

    # Substring 'fits' inside 'benefits' must NEVER trigger seizure_fits
    benign = match_keywords("asking about scheme benefits only")
    assert benign.level == TriageLevel.GREEN
    assert "seizure_fits" not in benign.present_symptoms
