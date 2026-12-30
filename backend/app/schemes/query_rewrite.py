"""Tamil/Tanglish to English query translation and expansion for scheme retrieval."""

import re

from pydantic import BaseModel, ConfigDict

from app.llm.base import LLMError, LLMProvider

TAMIL_OR_TANGLISH_DICT: dict[str, str] = {
    # Tamil script terms
    "முதலமைச்சர்": "cmchis chief minister comprehensive health insurance",
    "முதலமைச்சரின்": "cmchis chief minister comprehensive health insurance",
    "காப்பீடு": "health insurance coverage scheme",
    "மருத்துவக்": "medical health",
    "மகப்பேறு": "mrmbs maternity benefit pregnant delivery",
    "முத்துலட்சுமி": "mrmbs dr muthulakshmi reddy maternity benefit",
    "கர்ப்பிணி": "pregnant maternity antenatal",
    "கர்ப்ப": "pregnancy maternity",
    "பிரசவம்": "delivery childbirth maternity",
    "ஆயுஷ்மான்": "ayushman bharat pmjay",
    "ரேஷன்": "ration card family card",
    "குடும்ப அட்டை": "ration card family card",
    "வருமானம்": "annual income limit",
    "ஆவணங்கள்": "documents required",
    "தகுதி": "eligibility criteria",
    "மருத்துவமனை": "hospital empanelled",
    "இதயம்": "cardiac heart surgery",
    "அறுவை சிகிச்சை": "surgery inpatient procedure",
    "கண்": "eye cataract ophthalmology",
    "கண்புரை": "cataract eye surgery",
    "மூத்த குடிமக்கள்": "senior citizen elderly",
    "தொழிலாளர்": "esic employee worker",
    "உதவி": "financial assistance benefit",
    "எவ்வளவு": "coverage amount limit",
    "எப்படி": "how to apply registration",
    "விண்ணப்பிக்க": "apply registration",
    # Tanglish terms
    "kaapeedu": "health insurance coverage scheme",
    "kapidu": "health insurance coverage scheme",
    "muthulakshmi": "mrmbs dr muthulakshmi reddy maternity benefit",
    "magaperu": "maternity benefit pregnancy mrmbs",
    "prasavam": "delivery maternity hospital",
    "garbham": "pregnancy maternity",
    "karppam": "pregnancy maternity",
    "kudumba attai": "ration card",
    "ration": "ration card",
    "varumanam": "annual income limit",
    "sambalam": "income salary esic",
    "thozhilalar": "esic employee worker",
    "thaguthi": "eligibility criteria",
    "aavanangal": "documents required",
    "maruthuvamanai": "hospital empanelled",
    "ithayam": "cardiac heart",
    "kan": "eye cataract",
    "evalavu": "coverage amount limit",
    "eppadi": "how to apply",
    "thittam": "scheme",
    # Common abbreviations
    "cmchis": "cmchis chief minister comprehensive health insurance tamil nadu",
    "mrmbs": "mrmbs dr muthulakshmi reddy maternity benefit scheme picme",
    "pmjay": "pmjay ayushman bharat pradhan mantri jan arogya yojana",
    "pm-jay": "pmjay ayushman bharat pradhan mantri jan arogya yojana",
    "esic": "esic employees state insurance medical benefit",
    "esi": "esic employees state insurance medical benefit",
    "arogya sanjeevani": "arogya sanjeevani irdai standard health insurance",
    "cmc": "cmc vellore charity concessional care",
    "sankara nethralaya": "sankara nethralaya free subsidised eye care",
}

TAMIL_UNICODE_RE = re.compile(r"[\u0B80-\u0BFF]")


class _QueryTranslationOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    english_query: str = ""


def rewrite_scheme_query(
    query: str,
    *,
    llm_provider: LLMProvider | None = None,
    timeout: float = 4.0,
) -> str:
    """Expand Tamil/Tanglish/abbreviated scheme queries into bilingual retrieval terms."""
    cleaned = query.strip()
    if not cleaned:
        return cleaned

    low = cleaned.lower()
    expansions: list[str] = []
    for key, val in TAMIL_OR_TANGLISH_DICT.items():
        if key in low or key in cleaned:
            expansions.append(val)

    # Optional LLM translation for unseen Tamil phrasing when LLM is enabled
    if llm_provider is not None and TAMIL_UNICODE_RE.search(cleaned):
        prompt = (
            "Translate this Tamil health-insurance question into concise English search keywords. "
            'Return JSON {"english_query": "..."}.\n'
            f"Question: {cleaned}"
        )
        try:
            res = llm_provider.generate_json(prompt, _QueryTranslationOut, timeout=timeout)
            if res.english_query.strip():
                expansions.append(res.english_query.strip())
        except LLMError:
            pass

    if not expansions:
        return cleaned
    return f"{cleaned} {' '.join(dict.fromkeys(expansions))}"
