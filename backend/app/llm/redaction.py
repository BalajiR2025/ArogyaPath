"""PII redaction helper applied before any patient text leaves the server to an LLM."""

import re

PHONE_RE = re.compile(
    r"(?:\+?91[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}\b"
    r"|\b(?:phone|mobile|ph|cell|contact)\s*[:\-]?\s*\+?\d[\d\s\-]{6,14}\d\b",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
AADHAAR_RE = re.compile(r"\b\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b")

EXPLICIT_NAME_RE = re.compile(
    r"\b(?:my\s+name\s+is|patient\s+name\s*[:\-]?|name\s*[:\-]|called)\s+"
    r"([A-Za-z][A-Za-z.\s]{1,40}?)(?=\s*(?:,|\.|;|\band\b|\bwith\b|\bfrom\b|\bage\b|\bphone\b|\bmobile\b|\bhaving\b|\bhas\b|$))",
    re.IGNORECASE,
)
TITLE_NAME_RE = re.compile(
    r"\b(?:Mr|Mrs|Ms|Miss|Sri|Smt|Thiru|Thirumathi)\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b"
)
IAM_NAME_RE = re.compile(
    r"\bI\s+am\s+(?!having\b|feeling\b|pregnant\b|suffering\b|experiencing\b|bleeding\b|dizzy\b|sick\b|unwell\b|unable\b|getting\b|not\b|very\b|here\b)"
    r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b"
)

ADDRESS_LINE_RE = re.compile(
    r"\b(?:address|addr|residing\s+at|lives\s+at)\s*[:\-]?\s*[^.\n;]{3,100}",
    re.IGNORECASE,
)
STREET_DOOR_RE = re.compile(
    r"\b(?:door\s*no\.?|d\.?\s*no\.?|plot\s*no\.?|house\s*no\.?|flat\s*no\.?|no\.?)\s*\d+[A-Za-z0-9/\-]*(?:\s*,\s*[A-Za-z0-9\s]{2,40})?\s+"
    r"(?:street|st|road|rd|nagar|colony|main\s*road|cross\s*street|layout|salai|theru)\b",
    re.IGNORECASE,
)
PINCODE_RE = re.compile(r"\b(?:pin(?:code)?\s*[:\-]?\s*)?6\d{5}\b", re.IGNORECASE)
PAN_ID_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
LONG_ID_DIGITS_RE = re.compile(r"\b\d{6,}\b")
DR_PREFIX_RE = re.compile(r"\bDr\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b")
TAMIL_NAME_RE = re.compile(r"(?:என்\s+பெயர்|பெயர்\s*[:\-]?)\s*[^\s,\.\n]{2,30}")


def redact_pii(text: str) -> str:
    """Strip names, phone numbers, emails, ID numbers, and addresses from text."""
    redacted = EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    redacted = PHONE_RE.sub("[REDACTED_PHONE]", redacted)
    redacted = AADHAAR_RE.sub("[REDACTED_ID]", redacted)
    redacted = PAN_ID_RE.sub("[REDACTED_ID]", redacted)
    redacted = LONG_ID_DIGITS_RE.sub("[REDACTED_ID]", redacted)
    redacted = ADDRESS_LINE_RE.sub("[REDACTED_ADDRESS]", redacted)
    redacted = STREET_DOOR_RE.sub("[REDACTED_ADDRESS]", redacted)
    redacted = PINCODE_RE.sub("[REDACTED_PIN]", redacted)
    redacted = EXPLICIT_NAME_RE.sub(
        lambda m: m.group(0).replace(m.group(1), "[REDACTED_NAME]"), redacted
    )
    redacted = TITLE_NAME_RE.sub("[REDACTED_NAME]", redacted)
    redacted = DR_PREFIX_RE.sub("[REDACTED_NAME]", redacted)
    redacted = IAM_NAME_RE.sub("I am [REDACTED_NAME]", redacted)
    redacted = TAMIL_NAME_RE.sub("பெயர் [REDACTED_NAME]", redacted)
    return redacted


def scrub_for_external_llm(text: str) -> str:
    """Scrub PII before any prompt is transmitted to an external LLM provider."""
    return redact_pii(text)
