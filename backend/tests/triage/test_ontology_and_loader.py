"""Tests for closed triage ontology, keywords, and YAML rules validation."""

from app.triage.loader import load_keywords, load_ontology, load_rules


def test_ontology_size_and_review_markers() -> None:
    ontology = load_ontology()
    assert 60 <= len(ontology.items) <= 80

    for item in ontology.items:
        assert item.label_ta.review == "needed"
        for term in item.synonyms_ta:
            assert term.review == "needed"
        for term in item.synonyms_tanglish:
            assert term.review == "needed"


def test_keywords_tamil_and_tanglish_marked_review_needed() -> None:
    keywords = load_keywords()
    assert len(keywords.entries) >= 15

    for cue in [*keywords.negation_cues_ta, *keywords.negation_cues_tanglish]:
        assert cue.review == "needed"
    for entry in keywords.entries:
        for term in [*entry.phrases_ta, *entry.phrases_tanglish]:
            assert term.review == "needed"


def test_rules_count_categories_and_metadata() -> None:
    rules = load_rules()
    assert len(rules) >= 40

    expected_categories = {
        "breathing",
        "chest_heart",
        "brain",
        "bleeding_injury",
        "pregnancy",
        "child_under_5",
        "poisoning_bites",
        "other",
    }
    assert expected_categories == {r.category for r in rules}

    for rule in rules:
        assert rule.status == "draft"
        assert rule.reviewed_by is None
        assert rule.version == 1
        assert rule.message_ta.review == "needed"
        assert rule.source
