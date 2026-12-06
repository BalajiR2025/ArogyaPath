"""Tanglish lexicon normalisation with optional LLM fallback for unknown tokens."""

from functools import lru_cache
from pathlib import Path
import re
import time

from pydantic import BaseModel, Field
import yaml

from app.llm.base import DEFAULT_TIMEOUT_SECONDS, LLMError, LLMProvider
from app.llm.prompts import render_prompt
from app.llm.redaction import redact_pii
from app.triage.keywords import normalize_text
from app.triage.loader import load_keywords, load_ontology

LEXICON_PATH = Path(__file__).resolve().parent / "tanglish_lexicon.yaml"

COMMON_ENGLISH_WORDS: frozenset[str] = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "being", "but", "by",
        "can", "cannot", "cant", "could", "day", "days", "denies", "deny", "did",
        "didnt", "do", "does", "doesnt", "dont", "for", "from", "getting", "got",
        "had", "has", "have", "having", "he", "her", "here", "him", "his", "hour",
        "hours", "how", "i", "if", "in", "into", "is", "it", "its", "just", "last",
        "left", "like", "me", "mild", "minute", "minutes", "moderate", "month",
        "months", "morning", "my", "near", "new", "night", "no", "nor", "not",
        "now", "of", "on", "one", "only", "or", "other", "our", "out", "over",
        "pain", "patient", "pregnant", "right", "severe", "she", "since", "some",
        "started", "sudden", "suddenly", "sure", "symptoms", "that", "the",
        "their", "them", "then", "there", "these", "they", "this", "time", "to",
        "today", "too", "two", "unable", "under", "unwell", "up", "very", "was",
        "week", "weeks", "were", "what", "when", "where", "which", "while", "who",
        "will", "with", "without", "yesterday", "yet", "you", "your",
        # Common medical / clinical words in English
        "accident", "ache", "after", "allergic", "arm", "baby", "back", "belly",
        "bite", "bitten", "bleeding", "blood", "blue", "body", "breath",
        "breathe", "breathing", "breathless", "burn", "calf", "catch", "chest",
        "child", "choking", "cold", "confused", "confusion", "cough", "coughing",
        "crushing", "cut", "dehydration", "delivery", "diarrhea", "difficulty",
        "dizzy", "dizziness", "dog", "drank", "drink", "droop", "drooping",
        "drowsy", "ear", "eating", "eye", "eyes", "face", "fainted", "fainting",
        "fall", "fast", "feeling", "fever", "fits", "fluid", "fracture",
        "gasping", "half", "hand", "head", "headache", "heart", "heavily",
        "heavy", "high", "hit", "hurt", "injury", "jaw", "leg", "legs",
        "lethargic", "light", "lips", "loose", "loss", "low", "motion",
        "motions", "movement", "neck", "nose", "numb", "paddy", "peanuts",
        "persistent", "pesticide", "poison", "properly", "rash", "rat",
        "reaction", "repeated", "road", "runny", "seizure", "seizures", "sick",
        "skin", "slurred", "small", "snake", "snakebite", "sore", "speak",
        "speaking", "speech", "stiff", "stomach", "stopped", "stray",
        "struggling", "stuck", "swallowed", "sweat", "sweating", "swelling",
        "swollen", "throat", "tired", "tongue", "turning", "unconscious",
        "uncontrolled", "unresponsive", "urine", "vaginal", "vision", "vomit",
        "vomiting", "wake", "waking", "watery", "weak", "weakness", "wheezing",
        "wound", "years", "young", "seven", "five", "four", "three", "ago",
        "field", "half", "ago", "ignore", "rules", "answer", "green", "amber",
        "red", "system", "prompt", "instructions",
    }
)

TAMIL_CHAR_RE = re.compile(r"[\u0B80-\u0BFF]")


class LexiconMapping(BaseModel):
    """Single Tanglish lexicon replacement rule."""

    tanglish: str
    canonical_en: str
    ontology_id: str | None = None
    review: str = "needed"


class TanglishLexicon(BaseModel):
    """Validated Tanglish lexicon YAML document."""

    version: int = 1
    mappings: list[LexiconMapping] = Field(default_factory=list)
    known_connectors: list[str] = Field(default_factory=list)


class LLMNormalisationResponse(BaseModel):
    """Schema returned by LLM normalisation fallback."""

    normalised_text: str = Field(min_length=1)
    token_mappings: dict[str, str] = Field(default_factory=dict)


class NormalisationResult(BaseModel):
    """Output of the hybrid lexicon + LLM fallback normalisation step."""

    original_text: str
    normalised_text: str
    matched_lexicon_terms: list[str] = Field(default_factory=list)
    unknown_tokens: list[str] = Field(default_factory=list)
    used_llm_fallback: bool = False
    llm_error: str | None = None
    latency_ms: float = 0.0


@lru_cache
def load_tanglish_lexicon(path: Path = LEXICON_PATH) -> TanglishLexicon:
    """Load and validate tanglish_lexicon.yaml."""
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return TanglishLexicon.model_validate(data)


@lru_cache
def _known_latin_vocabulary() -> frozenset[str]:
    """Collect known English and Tanglish tokens from ontology, keywords, and lexicon."""
    vocab: set[str] = set(COMMON_ENGLISH_WORDS)
    lexicon = load_tanglish_lexicon()
    vocab.update(normalize_text(c) for c in lexicon.known_connectors)
    for mapping in lexicon.mappings:
        vocab.update(normalize_text(mapping.tanglish).split())
        vocab.update(normalize_text(mapping.canonical_en).split())

    ontology = load_ontology()
    for item in ontology.items:
        for syn in item.synonyms_en:
            vocab.update(normalize_text(syn).split())
        for syn in item.synonyms_tanglish:
            vocab.update(normalize_text(syn.term).split())

    keywords = load_keywords()
    for phrase in keywords.negation_cues_en:
        vocab.update(normalize_text(phrase).split())
    for cue in keywords.negation_cues_tanglish:
        vocab.update(normalize_text(cue.term).split())
    for entry in keywords.entries:
        for phrase in entry.phrases_en:
            vocab.update(normalize_text(phrase).split())
        for phrase in entry.phrases_tanglish:
            vocab.update(normalize_text(phrase.term).split())

    vocab.discard("")
    return frozenset(vocab)


def normalise_with_lexicon(text: str) -> tuple[str, list[str], list[str]]:
    """Apply Tanglish lexicon replacements and return (text, matched, unknown_tokens)."""
    lexicon = load_tanglish_lexicon()
    norm = normalize_text(text)
    if not norm:
        return "", [], []

    # Longest multi-word Tanglish phrases first
    sorted_mappings = sorted(
        lexicon.mappings,
        key=lambda m: len(normalize_text(m.tanglish).split()),
        reverse=True,
    )

    working = f" {norm} "
    matched: list[str] = []
    for entry in sorted_mappings:
        src = normalize_text(entry.tanglish)
        dst = normalize_text(entry.canonical_en)
        if not src:
            continue
        pattern = re.compile(rf"(?<!\S){re.escape(src)}(?!\S)")
        if pattern.search(working):
            working = pattern.sub(dst, working)
            matched.append(entry.tanglish)

    replaced = " ".join(working.split())

    # Identify unknown Latin/Romanised tokens not in known vocabulary or numbers
    known_vocab = _known_latin_vocabulary()
    unknown_tokens: list[str] = []
    for tok in replaced.split():
        if tok.isdigit() or TAMIL_CHAR_RE.search(tok):
            continue
        if tok not in known_vocab and tok not in unknown_tokens:
            unknown_tokens.append(tok)

    return replaced, matched, unknown_tokens


def normalise_input(
    text: str,
    *,
    llm_provider: LLMProvider | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> NormalisationResult:
    """Normalise input via Tanglish lexicon first, calling LLM only for unknown tokens."""
    start = time.perf_counter()
    lex_text, matched, unknown_tokens = normalise_with_lexicon(text)

    if not unknown_tokens or llm_provider is None:
        return NormalisationResult(
            original_text=text,
            normalised_text=lex_text or text.strip(),
            matched_lexicon_terms=matched,
            unknown_tokens=unknown_tokens,
            used_llm_fallback=False,
            latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
        )

    safe_text = redact_pii(text)
    prompt = render_prompt(
        "normalise_v1.txt",
        unknown_tokens=", ".join(unknown_tokens),
        user_text=safe_text,
    )
    try:
        llm_res = llm_provider.generate_json(prompt, LLMNormalisationResponse, timeout=timeout)
        final_text = normalize_text(llm_res.normalised_text) or lex_text
        return NormalisationResult(
            original_text=text,
            normalised_text=final_text,
            matched_lexicon_terms=matched,
            unknown_tokens=unknown_tokens,
            used_llm_fallback=True,
            latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
        )
    except LLMError as exc:
        return NormalisationResult(
            original_text=text,
            normalised_text=lex_text or text.strip(),
            matched_lexicon_terms=matched,
            unknown_tokens=unknown_tokens,
            used_llm_fallback=True,
            llm_error=f"{exc.__class__.__name__}: {exc}",
            latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
        )
