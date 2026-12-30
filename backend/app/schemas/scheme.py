"""Pydantic v2 API schemas for scheme eligibility, RAG Q&A, and checklists."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.security_middleware import sanitize_user_text
from app.schemes.eligibility import (
    EligibilityVerdict,
    SchemeAudience,
    SchemeSector,
    SchemeSubType,
)


class SchemeCatalogItem(BaseModel):
    """Unified factual catalog entry for government and private schemes (no scores/rankings)."""

    id: str
    name: str
    name_ta: str | None = None
    scheme_sector: SchemeSector
    scheme_sub_type: SchemeSubType
    provider: str
    who_is_it_for: list[SchemeAudience] = Field(default_factory=list)
    what_it_covers: str
    what_it_covers_ta: str | None = None
    cover_range: str
    eligibility: str
    waiting_periods: str
    exclusions: str
    documents_required: list[str] = Field(default_factory=list)
    brochure_url: str | None = None
    source_url: str
    last_verified: str


class SchemeCatalogResponse(BaseModel):
    """Response from GET /schemes/catalog."""

    items: list[SchemeCatalogItem]
    info_notice_en: str = (
        "Factual scheme information only. This is not financial or insurance advice; "
        "no plans are ranked, scored, or sponsored."
    )
    info_notice_ta: str = (
        "தகவல் நோக்கத்திற்காக மட்டுமே. இது நிதி அல்லது காப்பீட்டு ஆலோசனை அல்ல; "
        "எந்தத் திட்டமும் தரவரிசைப்படுத்தப்படவில்லை."
    )


class SchemeAskFeedbackRequest(BaseModel):
    """Anonymous helpfulness feedback for a scheme Q&A answer."""

    question: str = Field(min_length=1, max_length=1000)
    helpful: bool
    scheme_code: str | None = None

    @field_validator("question", mode="before")
    @classmethod
    def _sanitize_fb_question(cls, value: object) -> object:
        return sanitize_user_text(value) if isinstance(value, str) else value


class SchemeEligibilityResponse(BaseModel):
    """Response from POST /schemes/eligibility."""

    results: list[EligibilityVerdict]


class SchemeAskRequest(BaseModel):
    """Request payload for POST /schemes/ask."""

    question: str = Field(min_length=1, max_length=1000)
    language: Literal["en", "ta"] = "en"
    scheme_code: str | None = None

    @field_validator("question", mode="before")
    @classmethod
    def _sanitize_question(cls, value: object) -> object:
        return sanitize_user_text(value) if isinstance(value, str) else value


class SchemeChecklistResponse(BaseModel):
    """Document checklist and source verification info for a scheme."""

    scheme_id: str
    scheme_name: str
    scheme_name_ta: str | None = None
    level: Literal["central", "state"]
    documents_required: list[str]
    how_to_apply: str
    source_url: str
    last_verified: str
    status: str
