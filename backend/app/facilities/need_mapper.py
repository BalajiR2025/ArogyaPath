"""Map triage ontology symptom IDs, body systems, and rule categories to facility care needs."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator
import yaml

from app.triage.loader import load_ontology, load_rules

FacilityNeed = Literal[
    "trauma",
    "maternity",
    "child",
    "cardiac",
    "neurology",
    "respiratory",
    "toxicology",
    "surgery",
    "opd",
    "general",
]
NEED_MAPPING_PATH = Path(__file__).resolve().parent / "need_mapping.yaml"

NEED_PRIORITY: dict[FacilityNeed, int] = {
    "maternity": 8,
    "cardiac": 7,
    "neurology": 6,
    "respiratory": 5,
    "toxicology": 4,
    "trauma": 3,
    "surgery": 2,
    "child": 2,
    "general": 1,
    "opd": 0,
}


class CategoryNeedSpec(BaseModel):
    """Mapping entry from a triage rule category to facility need and capabilities."""

    need: FacilityNeed
    capabilities: list[str] = Field(default_factory=list)


class NeedMappingDocument(BaseModel):
    """Validated need_mapping.yaml schema."""

    version: int = 2
    need_capabilities: dict[FacilityNeed, list[str]]
    category_to_need: dict[str, CategoryNeedSpec]
    body_system_to_need: dict[str, FacilityNeed] = Field(default_factory=dict)
    symptom_to_need: dict[str, FacilityNeed]

    @model_validator(mode="after")
    def _validate_completeness(self) -> "NeedMappingDocument":
        ontology_items = load_ontology().items
        valid_ids = {item.id for item in ontology_items}
        unknown = [sid for sid in self.symptom_to_need if sid not in valid_ids]
        if unknown:
            raise ValueError(f"need_mapping.yaml references unknown ontology IDs: {unknown}")

        rule_categories = {rule.category for rule in load_rules()}
        missing_cats = sorted(rule_categories - set(self.category_to_need.keys()))
        if missing_cats:
            raise ValueError(f"need_mapping.yaml is missing rule categories: {missing_cats}")

        body_systems = {item.body_system for item in ontology_items}
        missing_bs = sorted(body_systems - set(self.body_system_to_need.keys()))
        if missing_bs:
            raise ValueError(f"need_mapping.yaml is missing ontology body systems: {missing_bs}")
        return self


class NeedResolution(BaseModel):
    """Resolved facility care need and required capability codes."""

    need: FacilityNeed
    required_capabilities: list[str]


@lru_cache
def load_need_mapping(path: Path = NEED_MAPPING_PATH) -> NeedMappingDocument:
    """Load and validate need_mapping.yaml."""
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return NeedMappingDocument.model_validate(data)


def capabilities_for_need(
    need: FacilityNeed,
    mapping: NeedMappingDocument | None = None,
) -> list[str]:
    """Return required facility capabilities for a given care need."""
    doc = mapping or load_need_mapping()
    return list(doc.need_capabilities.get(need, ["emergency"]))


def resolve_need(
    *,
    rule_categories: list[str] | None = None,
    symptom_ids: list[str] | None = None,
    body_systems: list[str] | None = None,
    mapping: NeedMappingDocument | None = None,
) -> NeedResolution:
    """Resolve the highest-priority facility need and capabilities from rules, body systems, and symptoms."""
    doc = mapping or load_need_mapping()
    candidate_needs: list[FacilityNeed] = []
    extra_caps: list[str] = []

    for cat in rule_categories or []:
        spec = doc.category_to_need.get(cat)
        if spec is not None:
            candidate_needs.append(spec.need)
            for cap in spec.capabilities:
                if cap not in extra_caps:
                    extra_caps.append(cap)

    for sid in symptom_ids or []:
        need = doc.symptom_to_need.get(sid)
        if need is not None:
            candidate_needs.append(need)

    for bs in body_systems or []:
        need = doc.body_system_to_need.get(bs)
        if need is not None:
            candidate_needs.append(need)

    if not candidate_needs:
        return NeedResolution(need="general", required_capabilities=capabilities_for_need("general", doc))

    chosen = max(candidate_needs, key=lambda n: NEED_PRIORITY[n])
    caps = capabilities_for_need(chosen, doc)
    for cap in extra_caps:
        if cap not in caps:
            caps.append(cap)
    return NeedResolution(need=chosen, required_capabilities=caps)
