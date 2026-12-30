"""First-message intent router (symptom, scheme, hospital, general health info, other)."""

from typing import Literal

from pydantic import BaseModel, Field

from app.triage.keywords import match_keywords
from app.triage.questions import COMPLAINT_AREA_CUES, _cue_matches

IntentType = Literal[
    "symptom",
    "scheme_question",
    "hospital_search",
    "general_health_info",
    "other",
]

SCHEME_CUES = (
    "cmchis", "mrmbs", "pmjay", "pm-jay", "ayushman", "scheme", "insurance",
    "ration card", "eligibility", "kaapeedu", "thittam", "திட்டம்", "காப்பீடு",
)
HOSPITAL_CUES = (
    "hospital", "clinic", "nearest", "phc", "chc", "medical college",
    "find doctor", "find hospital", "emergency room", "maruthuvamanai",
    "மருத்துவமனை", "ஆஸ்பத்திரி",
)
GENERAL_HEALTH_CUES = (
    "what is", "how to prevent", "prevention", "nutrition", "healthy diet",
    "vaccine", "vaccination", "exercise", "hygiene", "water", "என்றால் என்ன", "தடுப்பது எப்படி",
)


class IntentRouteResult(BaseModel):
    """Structured classification of the patient's first chat message."""

    intent: IntentType
    target_route: str | None = None
    neutral_reply_en: str | None = None
    neutral_reply_ta: str | None = None
    matched_cues: list[str] = Field(default_factory=list)


def classify_first_message(text: str) -> IntentRouteResult:
    """Route the first message safely without diagnosing or recommending medicine doses."""
    low = text.strip().lower()

    # Emergency red-flag or explicit symptom cues always enter symptom triage safely.
    kw_res = match_keywords(text)
    if kw_res.present_symptoms:
        return IntentRouteResult(
            intent="symptom",
            matched_cues=kw_res.present_symptoms,
        )

    scheme_hits = [c for c in SCHEME_CUES if c in low]
    hospital_hits = [c for c in HOSPITAL_CUES if c in low]
    symptom_hits = [
        cue
        for cues in COMPLAINT_AREA_CUES.values()
        for cue in cues
        if _cue_matches(cue, low)
    ]

    if symptom_hits:
        return IntentRouteResult(intent="symptom", matched_cues=symptom_hits[:5])

    if scheme_hits and not hospital_hits:
        return IntentRouteResult(
            intent="scheme_question",
            target_route="/schemes",
            neutral_reply_en="Opening Government Health Schemes to check eligibility and official documents.",
            neutral_reply_ta="அரசு மருத்துவக் காப்பீட்டுத் திட்டங்களைத் திறக்கிறது.",
            matched_cues=scheme_hits,
        )

    if hospital_hits:
        return IntentRouteResult(
            intent="hospital_search",
            target_route="/hospitals",
            neutral_reply_en="Opening Find Hospitals to search nearby facilities by district and speciality.",
            neutral_reply_ta="அருகிலுள்ள மருத்துவமனைகளைக் கண்டறியும் பக்கத்தைத் திறக்கிறது.",
            matched_cues=hospital_hits,
        )

    general_hits = [c for c in GENERAL_HEALTH_CUES if c in low]
    if general_hits:
        return IntentRouteResult(
            intent="general_health_info",
            neutral_reply_en=(
                "ArogyaPath is a care-navigation prototype and cannot diagnose conditions or recommend medicine doses. "
                "If someone has symptoms, describe them to begin urgency navigation, or call 108 in an emergency."
            ),
            neutral_reply_ta=(
                "ஆரோக்கியபாத் நோய் கண்டறியவோ மருந்து அளவு பரிந்துரைக்கவோ செய்யாது. "
                "அறிகுறிகள் இருந்தால் அவற்றை உள்ளிடவும் அல்லது அவசரத்திற்கு 108-ஐ அழைக்கவும்."
            ),
            matched_cues=general_hits,
        )

    return IntentRouteResult(
        intent="other",
        neutral_reply_en=(
            "ArogyaPath helps navigate symptoms, find hospitals, and check health schemes. "
            "It does not diagnose or prescribe medicine. Please describe any symptoms to start."
        ),
        neutral_reply_ta=(
            "ஆரோக்கியபாத் அறிகுறிகள், மருத்துவமனைகள் மற்றும் அரசுத் திட்டங்களை வழிநடத்த உதவுகிறது; "
            "நோய் கண்டறிதல் அல்லது மருந்து பரிந்துரைக்காது. தொடங்க அறிகுறிகளைக் கூறவும்."
        ),
    )
