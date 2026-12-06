"""Strict CSV loaders and Pydantic v2 validators for evaluation datasets."""

import csv
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.facilities.need_mapper import FacilityNeed
from app.triage.schemas import TriageLevel

VIGNETTE_COLUMNS = (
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
)

HOUSEHOLD_COLUMNS = (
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
)

SCHEME_QUESTION_COLUMNS = (
    "id",
    "question",
    "language",
    "scheme_code",
    "in_corpus",
    "gold_chunk_ref",
)

FACILITY_SCENARIO_COLUMNS = (
    "id",
    "level",
    "need",
    "lat",
    "lon",
    "scheme",
    "gold_ok_facility_ids",
)

AGE_GROUP_TO_YEARS: dict[str, float] = {
    "under_5": 3.0,
    "child": 10.0,
    "adult": 34.0,
    "over_60": 68.0,
}


class DatasetValidationError(ValueError):
    """Raised when an evaluation dataset CSV is missing columns or contains invalid rows."""


def _parse_optional_bool(value: object) -> bool | None:
    if value is None or isinstance(value, bool):
        return value
    raw = str(value).strip().lower()
    if raw in {"", "null", "none", "na"}:
        return None
    if raw in {"true", "1", "yes"}:
        return True
    if raw in {"false", "0", "no"}:
        return False
    raise ValueError(f"Expected boolean or empty value, got {value!r}")


def _parse_required_bool(value: object) -> bool:
    parsed = _parse_optional_bool(value)
    if parsed is None:
        raise ValueError(f"Required boolean value is missing: {value!r}")
    return parsed


def _parse_semicolon_tokens(value: object, *, lower: bool = False) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        items = [str(v).strip() for v in value]
    else:
        raw = str(value).strip()
        if not raw or raw.lower() in {"none", "null"}:
            return []
        items = [part.strip() for part in raw.split(";")]
    out: list[str] = []
    for item in items:
        if not item:
            continue
        norm = item.lower() if lower else item
        if norm not in out:
            out.append(norm)
    return out


class VignetteRow(BaseModel):
    """Validated triage evaluation vignette row."""

    id: str = Field(min_length=1)
    language: Literal["ta", "en", "tanglish"]
    text: str = Field(min_length=1)
    age_group: Literal["under_5", "child", "adult", "over_60"]
    sex: Literal["f", "m", "other", "unknown"]
    pregnant: bool | None = None
    gold_level: TriageLevel
    labeller_1: TriageLevel
    labeller_2: TriageLevel
    split: Literal["dev", "test"]
    category: str = Field(min_length=1)
    hard_case_type: str = Field(min_length=1)

    @field_validator("pregnant", mode="before")
    @classmethod
    def _val_pregnant(cls, value: object) -> bool | None:
        return _parse_optional_bool(value)

    @model_validator(mode="after")
    def _check_male_pregnancy(self) -> "VignetteRow":
        if self.sex == "m" and self.pregnant is True:
            raise ValueError("sex='m' cannot have pregnant=true")
        return self

    def default_age_years(self) -> float:
        """Map age_group bracket to representative age in years."""
        return AGE_GROUP_TO_YEARS[self.age_group]


class HouseholdEvalRow(BaseModel):
    """Validated household eligibility evaluation profile."""

    id: str = Field(min_length=1)
    state: str = Field(min_length=1)
    ration_card_type: str = Field(min_length=1)
    income_band: str = Field(min_length=1)
    annual_income_inr: float = Field(ge=0.0)
    age_years: float = Field(ge=0.0, le=120.0)
    age_group: Literal["under_5", "child", "adult", "over_60"]
    pregnant: bool
    sex: Literal["f", "m", "other", "unknown"]
    member_conditions_flag: list[str] = Field(default_factory=list)
    gold_eligible_schemes: list[str] = Field(default_factory=list)

    @field_validator("pregnant", mode="before")
    @classmethod
    def _val_pregnant(cls, value: object) -> bool:
        return _parse_required_bool(value)

    @field_validator("member_conditions_flag", "gold_eligible_schemes", mode="before")
    @classmethod
    def _val_lists(cls, value: object) -> list[str]:
        return _parse_semicolon_tokens(value, lower=True)


class SchemeQuestionRow(BaseModel):
    """Validated scheme RAG evaluation question row."""

    id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    language: Literal["en", "ta"]
    scheme_code: str | None = None
    in_corpus: bool
    gold_chunk_ref: str = Field(min_length=1)

    @field_validator("in_corpus", mode="before")
    @classmethod
    def _val_in_corpus(cls, value: object) -> bool:
        return _parse_required_bool(value)

    @field_validator("scheme_code", mode="before")
    @classmethod
    def _val_scheme_code(cls, value: object) -> str | None:
        if value is None:
            return None
        s = str(value).strip().lower()
        return s or None


class FacilityScenarioRow(BaseModel):
    """Validated facility recommender evaluation scenario."""

    id: str = Field(min_length=1)
    level: TriageLevel
    need: FacilityNeed
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    scheme: str | None = None
    gold_ok_facility_ids: list[str] = Field(min_length=1)

    @field_validator("scheme", mode="before")
    @classmethod
    def _val_scheme(cls, value: object) -> str | None:
        if value is None:
            return None
        s = str(value).strip()
        return s or None

    @field_validator("gold_ok_facility_ids", mode="before")
    @classmethod
    def _val_gold_ids(cls, value: object) -> list[str]:
        return _parse_semicolon_tokens(value, lower=False)


def _read_and_validate_csv(
    path: Path,
    *,
    required_columns: tuple[str, ...],
    model_cls: type[BaseModel],
) -> list[BaseModel]:
    if not path.exists():
        raise DatasetValidationError(f"Dataset file not found: {path}")

    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise DatasetValidationError(f"CSV file '{path}' is empty or missing a header row")
        field_set = {col.strip() for col in reader.fieldnames if col is not None}
        missing = [col for col in required_columns if col not in field_set]
        if missing:
            raise DatasetValidationError(
                f"Dataset '{path}' is missing required column(s): {missing}"
            )

        rows: list[BaseModel] = []
        seen_ids: set[str] = set()
        for line_num, raw_row in enumerate(reader, start=2):
            cleaned = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in raw_row.items() if k}
            try:
                validated = model_cls.model_validate(cleaned)
            except Exception as exc:
                raise DatasetValidationError(
                    f"Validation error in '{path}' at line {line_num}: {exc}"
                ) from exc
            row_id = getattr(validated, "id", None)
            if row_id is not None:
                if row_id in seen_ids:
                    raise DatasetValidationError(
                        f"Duplicate id '{row_id}' in '{path}' at line {line_num}"
                    )
                seen_ids.add(row_id)
            rows.append(validated)

    if not rows:
        raise DatasetValidationError(f"Dataset '{path}' contains zero data rows")
    return rows


def load_vignettes(
    path: Path,
    *,
    split: Literal["dev", "test"] | None = None,
) -> list[VignetteRow]:
    """Load and validate vignettes.csv, optionally filtering to 'dev' or 'test'."""
    all_rows = [
        row
        for row in _read_and_validate_csv(
            path, required_columns=VIGNETTE_COLUMNS, model_cls=VignetteRow
        )
        if isinstance(row, VignetteRow)
    ]
    if split is not None:
        filtered = [row for row in all_rows if row.split == split]
        if not filtered:
            raise DatasetValidationError(f"No rows with split='{split}' found in '{path}'")
        return filtered
    return all_rows


def load_households(path: Path) -> list[HouseholdEvalRow]:
    """Load and validate households.csv."""
    return [
        row
        for row in _read_and_validate_csv(
            path, required_columns=HOUSEHOLD_COLUMNS, model_cls=HouseholdEvalRow
        )
        if isinstance(row, HouseholdEvalRow)
    ]


def load_scheme_questions(path: Path) -> list[SchemeQuestionRow]:
    """Load and validate scheme_questions.csv."""
    return [
        row
        for row in _read_and_validate_csv(
            path, required_columns=SCHEME_QUESTION_COLUMNS, model_cls=SchemeQuestionRow
        )
        if isinstance(row, SchemeQuestionRow)
    ]


def load_facility_scenarios(path: Path) -> list[FacilityScenarioRow]:
    """Load and validate facility_scenarios.csv."""
    return [
        row
        for row in _read_and_validate_csv(
            path, required_columns=FACILITY_SCENARIO_COLUMNS, model_cls=FacilityScenarioRow
        )
        if isinstance(row, FacilityScenarioRow)
    ]
