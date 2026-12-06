"""Accent-tolerant, spacing-tolerant, negation-aware keyword matching."""

import re
import unicodedata

from app.triage.loader import load_keywords
from app.triage.schemas import (
    KeywordEntry,
    KeywordMatchResult,
    KeywordsDocument,
    PresenceState,
    TriageLevel,
    max_level,
)

CLAUSE_SPLIT_RE = re.compile(
    r"[,;.\n!?]+|\b(?:but|however|except|although|yet|aanaal|anaal)\b|(?:\s+ஆனால்\s+)"
)
SEPARATOR_RE = re.compile(r"[-_/]+")
WHITESPACE_RE = re.compile(r"\s+")
PUNCT_STRIP_RE = re.compile(r"[^\w\s\u0B80-\u0BFF]", flags=re.UNICODE)


def normalize_text(text: str) -> str:
    """Normalize text while preserving Tamil vowel/virama combining marks.

    - Applies NFC normalization so Tamil letters keep combining marks intact.
    - Strips Latin diacritical marks (accents) only on Latin characters.
    - Lowercases text and collapses hyphens/underscores/whitespace.
    """
    nfc = unicodedata.normalize("NFC", text)
    chars: list[str] = []
    for ch in nfc:
        if ord(ch) < 0x0250:
            decomposed = unicodedata.normalize("NFKD", ch)
            for sub in decomposed:
                if unicodedata.category(sub) != "Mn":
                    chars.append(sub)
        else:
            chars.append(ch)
    cleaned = "".join(chars).lower()
    cleaned = SEPARATOR_RE.sub(" ", cleaned)
    cleaned = PUNCT_STRIP_RE.sub(" ", cleaned)
    return WHITESPACE_RE.sub(" ", cleaned).strip()


def _phrase_variants(entry: KeywordEntry) -> list[str]:
    """Return all normalized English, Tamil, and Tanglish phrases for an entry."""
    raw = [
        *entry.phrases_en,
        *(item.term for item in entry.phrases_ta),
        *(item.term for item in entry.phrases_tanglish),
    ]
    return [norm for p in raw if (norm := normalize_text(p))]


def _build_negation_sets(doc: KeywordsDocument) -> tuple[set[str], set[str]]:
    """Build normalized pre-negation and post-negation cue sets."""
    pre_cues = {normalize_text(c) for c in doc.negation_cues_en if normalize_text(c)}
    post_cues = {
        *(normalize_text(item.term) for item in doc.negation_cues_ta),
        *(normalize_text(item.term) for item in doc.negation_cues_tanglish),
        "absent",
        "negative",
        "ruled out",
    }
    post_cues.discard("")
    return pre_cues, post_cues


def _find_phrase_span(tokens: list[str], phrase_tokens: list[str]) -> tuple[int, int] | None:
    """Locate phrase tokens in clause tokens, tolerating missing spaces in multi-word phrases."""
    n_tok = len(tokens)
    n_phr = len(phrase_tokens)
    if n_phr == 0 or n_tok == 0:
        return None

    for i in range(0, n_tok - n_phr + 1):
        if tokens[i : i + n_phr] == phrase_tokens:
            return (i, i + n_phr)

    # Spacing-tolerant fallback for multi-word phrases joined into one token (e.g. "snakebite", "moochuthinaral")
    if n_phr >= 2:
        joined_phrase = "".join(phrase_tokens)
        for i, tok in enumerate(tokens):
            if tok == joined_phrase:
                return (i, i + 1)
            # Also tolerate sliding 2..n_phr tokens concatenated differently (e.g. "chestpain" or "moochu thinaral")
            for j in range(i + 1, min(n_tok, i + n_phr + 1) + 1):
                if "".join(tokens[i:j]) == joined_phrase:
                    return (i, j)

    return None


def _is_negated_at_span(
    tokens: list[str],
    start: int,
    end: int,
    pre_cues: set[str],
    post_cues: set[str],
) -> bool:
    """Decide whether a matched span in a clause is negated by surrounding cues."""
    pre_window = tokens[max(0, start - 4) : start]
    for size in (1, 2, 3):
        for i in range(0, max(0, len(pre_window) - size + 1)):
            if " ".join(pre_window[i : i + size]) in pre_cues:
                return True

    post_window = tokens[end : min(len(tokens), end + 3)]
    for size in (1, 2):
        for i in range(0, max(0, len(post_window) - size + 1)):
            if " ".join(post_window[i : i + size]) in post_cues:
                return True

    return False


def match_keywords(
    text: str,
    keywords_doc: KeywordsDocument | None = None,
) -> KeywordMatchResult:
    """Run accent-tolerant, spacing-tolerant, negation-aware keyword matching."""
    doc = keywords_doc or load_keywords()
    pre_cues, post_cues = _build_negation_sets(doc)

    # Split clauses before full punctuation stripping so commas/conjunctions bound negation scope.
    raw_clauses = [part.strip() for part in CLAUSE_SPLIT_RE.split(text) if part.strip()]
    if not raw_clauses:
        return KeywordMatchResult(level=TriageLevel.GREEN)

    present_ids: set[str] = set()
    absent_ids: set[str] = set()
    matched_entry_ids: list[str] = []
    reasons: list[str] = []
    highest_level = TriageLevel.GREEN

    for raw_clause in raw_clauses:
        norm_clause = normalize_text(raw_clause)
        if not norm_clause:
            continue
        tokens = norm_clause.split(" ")

        for entry in doc.entries:
            matched_negated = False
            matched_present = False
            for phrase in _phrase_variants(entry):
                phrase_tokens = phrase.split(" ")
                span = _find_phrase_span(tokens, phrase_tokens)
                if span is None:
                    continue
                if _is_negated_at_span(tokens, span[0], span[1], pre_cues, post_cues):
                    matched_negated = True
                else:
                    matched_present = True
                    break

            if matched_present:
                present_ids.add(entry.ontology_id)
                if entry.id not in matched_entry_ids:
                    matched_entry_ids.append(entry.id)
                    reasons.append(f"Keyword match '{entry.id}' -> {entry.ontology_id} ({entry.level.value})")
                highest_level = max_level(highest_level, entry.level)
            elif matched_negated:
                absent_ids.add(entry.ontology_id)

    # Explicit positive mention in another clause overrides earlier negation.
    final_absent = sorted(absent_ids - present_ids)
    return KeywordMatchResult(
        level=highest_level,
        matched_entry_ids=matched_entry_ids,
        present_symptoms=sorted(present_ids),
        absent_symptoms=final_absent,
        reasons=reasons,
    )


def apply_keyword_matches(
    symptoms: dict[str, PresenceState],
    match_result: KeywordMatchResult,
) -> dict[str, PresenceState]:
    """Merge keyword present/absent detections into a symptom state mapping."""
    merged = dict(symptoms)
    for sid in match_result.absent_symptoms:
        if merged.get(sid, PresenceState.UNKNOWN) == PresenceState.UNKNOWN:
            merged[sid] = PresenceState.ABSENT
    for sid in match_result.present_symptoms:
        merged[sid] = PresenceState.PRESENT
    return merged
