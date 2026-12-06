"""Load and Pydantic-validate triage ontology, keywords, and categorized rules."""

from functools import lru_cache
from pathlib import Path

import yaml

from app.triage.schemas import (
    KeywordsDocument,
    OntologyDocument,
    RuleSpec,
    RulesDocument,
)

TRIAGE_DIR = Path(__file__).resolve().parent
ONTOLOGY_PATH = TRIAGE_DIR / "ontology.yaml"
KEYWORDS_PATH = TRIAGE_DIR / "keywords.yaml"
RULES_DIR = TRIAGE_DIR / "rules"


def _load_yaml(path: Path) -> dict:
    """Read and parse a YAML file into a dictionary."""
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Expected mapping at root of {path}")
    return data


@lru_cache
def load_ontology(path: Path = ONTOLOGY_PATH) -> OntologyDocument:
    """Load and validate the closed symptom/context ontology."""
    return OntologyDocument.model_validate(_load_yaml(path))


@lru_cache
def load_keywords(
    keywords_path: Path = KEYWORDS_PATH,
    ontology_path: Path = ONTOLOGY_PATH,
) -> KeywordsDocument:
    """Load and validate keywords.yaml and ensure every ontology_id exists."""
    ontology = load_ontology(ontology_path)
    valid_ids = {item.id for item in ontology.items}
    doc = KeywordsDocument.model_validate(_load_yaml(keywords_path))

    for entry in doc.entries:
        if entry.ontology_id not in valid_ids:
            raise ValueError(
                f"Keyword entry '{entry.id}' references unknown ontology_id '{entry.ontology_id}'"
            )
    return doc


@lru_cache
def load_rules(
    rules_dir: Path = RULES_DIR,
    ontology_path: Path = ONTOLOGY_PATH,
) -> list[RuleSpec]:
    """Load and validate all rules/*.yaml files against the closed ontology."""
    ontology = load_ontology(ontology_path)
    valid_ids = {item.id for item in ontology.items}

    all_rules: list[RuleSpec] = []
    seen_ids: set[str] = set()

    for yaml_path in sorted(rules_dir.glob("*.yaml")):
        doc = RulesDocument.model_validate(_load_yaml(yaml_path))
        for rule in doc.rules:
            if rule.id in seen_ids:
                raise ValueError(f"Duplicate rule id '{rule.id}' in {yaml_path}")
            seen_ids.add(rule.id)
            if rule.category != doc.category:
                raise ValueError(
                    f"Rule '{rule.id}' category '{rule.category}' does not match file category '{doc.category}'"
                )
            for symptom_id in [*rule.when.all_symptoms, *rule.when.any_symptom]:
                if symptom_id not in valid_ids:
                    raise ValueError(
                        f"Rule '{rule.id}' references unknown ontology_id '{symptom_id}'"
                    )
            all_rules.append(rule)

    return all_rules
