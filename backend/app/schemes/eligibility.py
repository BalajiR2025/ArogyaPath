"""Deterministic YAML-backed scheme eligibility evaluator (no LLM used)."""

from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator
import yaml

RULES_DIR = Path(__file__).resolve().parent / "rules"
PRIVATE_SCHEMES_PATH = Path(__file__).resolve().parent / "private_schemes.yaml"

SchemeSector = Literal["government", "private"]
SchemeSubType = Literal[
    "central",
    "state",
    "private_insurer",
    "hospital_programme",
    "trust_programme",
]
SchemeAudience = Literal[
    "low_income",
    "maternity",
    "senior",
    "children",
    "employees",
    "anyone",
]


class SchemeCondition(BaseModel):
    """Typed atomic predicate over a household profile field."""

    field: str = Field(min_length=1)
    op: Literal["eq", "in", "not_in", "lte", "gte", "is_true", "is_false", "contains_any", "to_verify"]
    value: Any = None


class SchemeCriteria(BaseModel):
    """Boolean combination of atomic household eligibility conditions."""

    mode: Literal["all", "any"] = "all"
    conditions: list[SchemeCondition] = Field(default_factory=list)


class SchemeRuleSpec(BaseModel):
    """Validated YAML eligibility rule specification for a single scheme."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    name_ta: str | None = None
    level: Literal["central", "state"]
    scheme_sector: SchemeSector = "government"
    scheme_sub_type: SchemeSubType | None = None
    who_is_it_for: list[SchemeAudience] = Field(default_factory=list)
    hospital_scheme_name: str | None = None
    criteria: SchemeCriteria
    documents_required: list[str] = Field(default_factory=list)
    how_to_apply: str = "TO VERIFY"
    source_url: str = "TO VERIFY"
    last_verified: str = "TO VERIFY"
    proposed_source_url: str | None = None
    proposed_quote: str | None = None
    proposed_on: str | None = None
    status: Literal["draft", "pending_review", "approved", "retired"] = "draft"
    reviewed_by: str | None = None
    verified_by: str | None = None
    verified_at: str | None = None

    @model_validator(mode="after")
    def _default_sub_type(self) -> "SchemeRuleSpec":
        if self.scheme_sub_type is None:
            self.scheme_sub_type = self.level
        return self


class HouseholdProfile(BaseModel):
    """Structured household/member profile evaluated against scheme rules."""

    state: str | None = None
    ration_card_type: str | None = None
    income_band: str | None = None
    annual_income_inr: float | None = Field(default=None, ge=0)
    age_years: float | None = Field(default=None, ge=0, le=120)
    age_group: str | None = None
    pregnant: bool | None = None
    sex: str | None = None
    member_conditions_flag: list[str] | None = None
    extra: dict[str, Any] = Field(default_factory=dict)

    def resolved_field(self, field_name: str) -> Any:
        """Look up a field on the profile, deriving age_group from age_years if needed."""
        if field_name == "age_group":
            if self.age_group is not None:
                return self.age_group
            if self.age_years is None:
                return None
            if self.age_years < 5:
                return "under_5"
            if self.age_years < 18:
                return "child"
            if self.age_years < 60:
                return "adult"
            return "over_60"
        if hasattr(self, field_name) and field_name != "extra":
            return getattr(self, field_name)
        return self.extra.get(field_name)


class EligibilityVerdict(BaseModel):
    """Deterministic eligibility output for a single scheme."""

    scheme_id: str
    scheme_name: str
    scheme_name_ta: str | None = None
    level: Literal["central", "state"]
    scheme_sector: SchemeSector = "government"
    scheme_sub_type: SchemeSubType = "state"
    who_is_it_for: list[SchemeAudience] = Field(default_factory=list)
    hospital_scheme_name: str | None = None
    status: Literal["eligible", "not_eligible", "cannot_tell"]
    missing_fields: list[str] = Field(default_factory=list)
    unverified_criteria: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    documents_required: list[str] = Field(default_factory=list)
    how_to_apply: str
    source_url: str
    last_verified: str
    proposed_source_url: str | None = None
    provenance_label: str
    rule_status: str
    verified_by: str | None = None
    verified_at: str | None = None


def _build_provenance_label(spec: SchemeRuleSpec) -> str:
    if spec.status == "approved":
        date_str = (spec.verified_at or spec.last_verified or "").split("T")[0] or "unknown date"
        by_str = spec.verified_by or spec.reviewed_by or "admin"
        return f"Verified on {date_str} by {by_str}"
    date_hint = spec.proposed_on or (
        spec.last_verified if spec.last_verified.strip().upper() != "TO VERIFY" else None
    )
    if date_hint:
        return f"Based on unverified criteria (proposed {date_hint})"
    return "Based on unverified criteria"


@lru_cache
def load_scheme_rules(rules_dir: Path | None = None) -> list[SchemeRuleSpec]:
    """Load and Pydantic-validate all scheme YAML files in schemes/rules/."""
    resolved_dir = rules_dir or RULES_DIR
    loaded: list[SchemeRuleSpec] = []
    seen_ids: set[str] = set()
    for path in sorted(resolved_dir.glob("*.yaml")):
        with path.open("r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        spec = SchemeRuleSpec.model_validate(data)
        if spec.id in seen_ids:
            raise ValueError(f"Duplicate scheme id '{spec.id}' in {path}")
        seen_ids.add(spec.id)
        loaded.append(spec)
    return loaded


def _is_to_verify(cond: SchemeCondition) -> bool:
    if cond.op == "to_verify":
        return True
    if isinstance(cond.value, str) and cond.value.strip().upper() == "TO VERIFY":
        return True
    if isinstance(cond.value, list) and any(
        isinstance(v, str) and v.strip().upper() == "TO VERIFY" for v in cond.value
    ):
        return True
    return False


def _norm_str(val: Any) -> Any:
    return val.strip().lower() if isinstance(val, str) else val


def evaluate_condition(
    cond: SchemeCondition, profile: HouseholdProfile
) -> tuple[bool | None, str | None, str | None]:
    """Evaluate one typed condition using 3-valued logic (True / False / None=unknown).

    Returns (outcome, missing_field, unverified_field).
    """
    if _is_to_verify(cond):
        return None, None, cond.field

    actual = profile.resolved_field(cond.field)
    if actual is None:
        return None, cond.field, None

    op = cond.op
    expected = cond.value

    if op == "eq":
        return _norm_str(actual) == _norm_str(expected), None, None
    if op == "in":
        options = {_norm_str(item) for item in (expected or [])}
        return _norm_str(actual) in options, None, None
    if op == "not_in":
        options = {_norm_str(item) for item in (expected or [])}
        return _norm_str(actual) not in options, None, None
    if op == "lte":
        return float(actual) <= float(expected), None, None
    if op == "gte":
        return float(actual) >= float(expected), None, None
    if op == "is_true":
        return bool(actual) is True, None, None
    if op == "is_false":
        return bool(actual) is False, None, None
    if op == "contains_any":
        actual_set = {_norm_str(item) for item in (actual if isinstance(actual, list) else [actual])}
        expected_set = {_norm_str(item) for item in (expected or [])}
        return bool(actual_set & expected_set), None, None

    return None, cond.field, None


def evaluate_scheme(
    spec: SchemeRuleSpec,
    profile: HouseholdProfile,
) -> EligibilityVerdict:
    """Deterministically evaluate a single scheme rule against a household profile."""
    if not spec.criteria.conditions:
        return EligibilityVerdict(
            scheme_id=spec.id,
            scheme_name=spec.name,
            scheme_name_ta=spec.name_ta,
            level=spec.level,
            scheme_sector=spec.scheme_sector,
            scheme_sub_type=spec.scheme_sub_type or spec.level,
            who_is_it_for=spec.who_is_it_for,
            status="cannot_tell",
            unverified_criteria=["empty_criteria"],
            reasons=["No verified criteria configured for this scheme."],
            documents_required=spec.documents_required,
            how_to_apply=spec.how_to_apply,
            source_url=spec.source_url,
            last_verified=spec.last_verified,
            proposed_source_url=spec.proposed_source_url,
            provenance_label=_build_provenance_label(spec),
            rule_status=spec.status,
            verified_by=spec.verified_by,
            verified_at=spec.verified_at,
        )

    outcomes: list[bool | None] = []
    missing_fields: list[str] = []
    unverified_fields: list[str] = []
    reasons: list[str] = []

    for cond in spec.criteria.conditions:
        res, missing, unverified = evaluate_condition(cond, profile)
        outcomes.append(res)
        if missing and missing not in missing_fields:
            missing_fields.append(missing)
        if unverified and unverified not in unverified_fields:
            unverified_fields.append(unverified)
        if res is False:
            reasons.append(f"Criterion failed: {cond.field} ({cond.op} {cond.value})")
        elif res is True:
            reasons.append(f"Criterion satisfied: {cond.field}")

    if spec.criteria.mode == "all":
        if any(o is False for o in outcomes):
            verdict_status: Literal["eligible", "not_eligible", "cannot_tell"] = "not_eligible"
        elif all(o is True for o in outcomes):
            verdict_status = "eligible"
        else:
            verdict_status = "cannot_tell"
    else:  # mode == "any"
        if any(o is True for o in outcomes):
            verdict_status = "eligible"
        elif all(o is False for o in outcomes):
            verdict_status = "not_eligible"
        else:
            verdict_status = "cannot_tell"

    if verdict_status == "cannot_tell":
        if missing_fields:
            reasons.append(f"Missing household field(s): {', '.join(missing_fields)}")
        if unverified_fields:
            reasons.append(
                f"Official criteria TO VERIFY for field(s): {', '.join(unverified_fields)}"
            )

    return EligibilityVerdict(
        scheme_id=spec.id,
        scheme_name=spec.name,
        scheme_name_ta=spec.name_ta,
        level=spec.level,
        scheme_sector=spec.scheme_sector,
        scheme_sub_type=spec.scheme_sub_type or spec.level,
        who_is_it_for=spec.who_is_it_for,
        hospital_scheme_name=spec.hospital_scheme_name,
        status=verdict_status,
        missing_fields=missing_fields,
        unverified_criteria=unverified_fields,
        reasons=reasons,
        documents_required=spec.documents_required,
        how_to_apply=spec.how_to_apply,
        source_url=spec.source_url,
        last_verified=spec.last_verified,
        proposed_source_url=spec.proposed_source_url,
        provenance_label=_build_provenance_label(spec),
        rule_status=spec.status,
        verified_by=spec.verified_by,
        verified_at=spec.verified_at,
    )


class PrivateSchemeInfo(BaseModel):
    """Factual information card for a private insurer, hospital, or trust programme."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    name_ta: str | None = None
    scheme_sector: Literal["private"] = "private"
    scheme_sub_type: Literal["private_insurer", "hospital_programme", "trust_programme"]
    provider: str = Field(min_length=1)
    who_is_it_for: list[SchemeAudience] = Field(default_factory=list)
    what_it_covers: str
    what_it_covers_ta: str | None = None
    cover_range: str
    eligibility: str
    waiting_periods: str
    exclusions: str
    documents_required: list[str] = Field(default_factory=list)
    brochure_url: str
    source_url: str
    last_verified: str


@lru_cache
def load_private_schemes(path: Path = PRIVATE_SCHEMES_PATH) -> list[PrivateSchemeInfo]:
    """Load factual private/hospital/trust scheme cards (no rankings or scores)."""
    if not path.exists():
        return []
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [PrivateSchemeInfo.model_validate(item) for item in raw.get("schemes", [])]


def evaluate_all_schemes(
    profile: HouseholdProfile,
    *,
    rules: list[SchemeRuleSpec] | None = None,
) -> list[EligibilityVerdict]:
    """Evaluate a household profile across all active scheme rules."""
    active_rules = [
        r for r in (rules if rules is not None else load_scheme_rules()) if r.status != "retired"
    ]
    return [evaluate_scheme(rule, profile) for rule in active_rules]


def verify_scheme_rule_yaml(
    scheme_id: str,
    *,
    verified_by: str,
    source_url: str | None = None,
    rules_dir: Path | None = None,
) -> SchemeRuleSpec:
    """Mark a scheme eligibility YAML rule as verified (approved) after admin review."""
    resolved_dir = rules_dir or RULES_DIR
    target_path: Path | None = None
    target_raw: dict[str, Any] | None = None
    for path in sorted(resolved_dir.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and str(raw.get("id", "")).lower() == scheme_id.strip().lower():
            target_path = path
            target_raw = raw
            break

    if target_path is None or target_raw is None:
        raise FileNotFoundError(f"Scheme rule '{scheme_id}' not found in {resolved_dir}")

    now_iso = datetime.now(timezone.utc).isoformat()
    if source_url and source_url.strip():
        target_raw["source_url"] = source_url.strip()
    elif str(target_raw.get("source_url") or "").strip().lower() in {"", "source unknown", "to verify"}:
        proposed = str(target_raw.get("proposed_source_url") or "").strip()
        if proposed:
            target_raw["source_url"] = proposed

    target_raw["status"] = "approved"
    target_raw["reviewed_by"] = verified_by
    target_raw["verified_by"] = verified_by
    target_raw["verified_at"] = now_iso
    target_raw["last_verified"] = now_iso[:10]

    spec = SchemeRuleSpec.model_validate(target_raw)
    target_path.write_text(
        yaml.safe_dump(target_raw, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    load_scheme_rules.cache_clear()
    return spec
