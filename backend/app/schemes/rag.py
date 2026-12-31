"""Hybrid BM25 + FAISS RAG for scheme questions with strict grounding and citations."""

from collections import Counter
import logging
import math
import re
from typing import TYPE_CHECKING, Literal

import numpy as np

if TYPE_CHECKING:
    import faiss
from pydantic import BaseModel, ConfigDict, Field

from app.llm.base import DEFAULT_TIMEOUT_SECONDS, LLMError, LLMProvider
from app.llm.prompts import render_prompt
from app.llm.redaction import redact_pii
from app.schemes.eligibility import load_private_schemes, load_scheme_rules
from app.schemes.embeddings import EmbeddingBackend
from app.schemes.indexer import ChunkRecord
from app.schemes.query_rewrite import rewrite_scheme_query
from app.schemes.reranker import OnnxCrossEncoderReranker, rerank_candidates_detailed

logger = logging.getLogger("arogyapath.schemes.rag")

TOKEN_RE = re.compile(r"[\w\u0B80-\u0BFF]+", flags=re.UNICODE)


class SchemeCitation(BaseModel):
    """Source citation attached to a grounded RAG scheme answer."""

    chunk_id: str
    doc_title: str
    page: int
    source_url: str
    last_verified: str


class LLMRagOutput(BaseModel):
    """Strict JSON schema expected from the grounded RAG LLM call."""

    model_config = ConfigDict(extra="ignore")

    supported: bool
    answer: str = ""
    used_chunk_ids: list[str] = Field(default_factory=list)


class SchemeSuggestion(BaseModel):
    """Closest scheme metadata returned when no indexed passage matches."""

    id: str
    name: str
    scheme_sector: str = "government"
    source_url: str


class SchemeAskResponse(BaseModel):
    """API/service response for POST /schemes/ask."""

    answer: str
    language: Literal["en", "ta"]
    refused: bool
    extractive: bool = False
    helpline: str
    confidence: float = 0.0
    best_similarity: float = 0.0
    semantic_score: float = 0.0
    keyword_score: float = 0.0
    retrieval_mode: str = "hybrid_reranked"
    reranker_used: bool = False
    retrieval_notice: str | None = None
    citations: list[SchemeCitation] = Field(default_factory=list)
    used_chunk_ids: list[str] = Field(default_factory=list)
    closest_schemes: list[SchemeSuggestion] = Field(default_factory=list)
    suggested_questions: list[str] = Field(default_factory=list)


BM25_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
        "for", "from", "get", "how", "i", "if", "in", "is", "it", "my", "of",
        "on", "or", "the", "to", "what", "when", "where", "which", "who", "will",
    }
)


def tokenize(text: str) -> list[str]:
    """Tokenize English and Tamil text cleanly for BM25, dropping trivial stopwords."""
    return [
        tok.lower()
        for tok in TOKEN_RE.findall(text)
        if tok.lower() not in BM25_STOPWORDS and len(tok) > 1
    ]


class BM25Scorer:
    """Lightweight Okapi BM25 scorer supporting English and Tamil tokens."""

    def __init__(self, documents: list[str], *, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.tokenized = [tokenize(doc) for doc in documents]
        self.doc_count = len(self.tokenized)
        self.avg_dl = (
            sum(len(d) for d in self.tokenized) / self.doc_count if self.doc_count > 0 else 0.0
        )
        self.tf: list[Counter[str]] = [Counter(d) for d in self.tokenized]
        df: Counter[str] = Counter()
        for counts in self.tf:
            for term in counts:
                df[term] += 1
        self.idf: dict[str, float] = {
            term: math.log(1.0 + (self.doc_count - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def score_all(self, query: str) -> list[float]:
        """Compute BM25 relevance scores across all indexed documents."""
        if self.doc_count == 0 or self.avg_dl == 0.0:
            return [0.0] * self.doc_count
        q_terms = tokenize(query)
        scores: list[float] = []
        for idx, counts in enumerate(self.tf):
            dl = len(self.tokenized[idx])
            score = 0.0
            for term in q_terms:
                freq = counts.get(term, 0)
                if freq == 0:
                    continue
                idf = self.idf.get(term, 0.0)
                denom = freq + self.k1 * (1.0 - self.b + self.b * (dl / self.avg_dl))
                score += idf * ((freq * (self.k1 + 1.0)) / denom)
            scores.append(score)
        return scores


def retrieve_hybrid_chunks(
    query: str,
    *,
    faiss_index: "faiss.Index | None",
    records: list[ChunkRecord],
    embedding_backend: EmbeddingBackend | None,
    top_k: int = 3,
    scheme_code: str | None = None,
    semantic_weight: float = 0.65,
    llm_provider: LLMProvider | None = None,
    use_reranker: bool = True,
    reranker: OnnxCrossEncoderReranker | None = None,
    semantic_available: bool = True,
) -> tuple[list[tuple[ChunkRecord, float, float]], float]:
    """Retrieve top-8 via FAISS+BM25 (or BM25-only), then cross-encoder rerank to top-3.

    Returns ([(rec, semantic_score, decision_score), ...], top_decision_score) where
    decision_score is the fused cross-encoder score when reranked, hybrid score when not
    reranked, or normalized BM25 score when semantic_available=False.
    """
    top_items, decision_score, _ = retrieve_hybrid_chunks_with_meta(
        query,
        faiss_index=faiss_index,
        records=records,
        embedding_backend=embedding_backend,
        top_k=top_k,
        scheme_code=scheme_code,
        semantic_weight=semantic_weight,
        llm_provider=llm_provider,
        use_reranker=use_reranker,
        reranker=reranker,
        semantic_available=semantic_available,
    )
    return top_items, decision_score


def retrieve_hybrid_chunks_with_meta(
    query: str,
    *,
    faiss_index: "faiss.Index | None",
    records: list[ChunkRecord],
    embedding_backend: EmbeddingBackend | None,
    top_k: int = 3,
    scheme_code: str | None = None,
    semantic_weight: float = 0.65,
    llm_provider: LLMProvider | None = None,
    use_reranker: bool = True,
    reranker: OnnxCrossEncoderReranker | None = None,
    semantic_available: bool = True,
) -> tuple[list[tuple[ChunkRecord, float, float]], float, dict[str, object]]:
    """Retrieve top-k chunks plus debug scores and retrieval-mode metadata."""
    if not records:
        return [], 0.0, {
            "semantic_score": 0.0,
            "keyword_score": 0.0,
            "retrieval_mode": "bm25_only" if not semantic_available else "hybrid",
            "reranker_used": False,
            "retrieval_notice": "Keyword search only" if not semantic_available else None,
        }

    rewritten = rewrite_scheme_query(query, llm_provider=llm_provider)

    semantic_scores: dict[int, float] = {}
    use_semantic = bool(
        semantic_available
        and faiss_index is not None
        and getattr(faiss_index, "ntotal", 0) > 0
        and embedding_backend is not None
    )
    if use_semantic:
        q_vec = embedding_backend.encode([rewritten])  # type: ignore[union-attr]
        search_k = min(len(records), max(top_k * 5, 25))
        distances, indices = faiss_index.search(  # type: ignore[union-attr]
            np.ascontiguousarray(q_vec, dtype=np.float32), search_k
        )
        for score, idx in zip(distances[0], indices[0]):
            if 0 <= int(idx) < len(records):
                semantic_scores[int(idx)] = max(0.0, float(score))

    bm25_raw = BM25Scorer([r.content for r in records]).score_all(rewritten)
    max_bm25 = max(bm25_raw) if bm25_raw else 0.0

    # (rec, sem_score, kw_score, base_score)
    scored: list[tuple[ChunkRecord, float, float, float]] = []
    target_code = scheme_code.strip().lower() if scheme_code else None
    for idx, rec in enumerate(records):
        if target_code and rec.scheme_code.lower() != target_code:
            continue
        sem = semantic_scores.get(idx, 0.0)
        bm25_norm = min(1.0, bm25_raw[idx] / max(max_bm25, 6.0)) if max_bm25 > 0 else 0.0
        base = (
            semantic_weight * sem + (1.0 - semantic_weight) * bm25_norm
            if use_semantic
            else bm25_norm
        )
        scored.append((rec, sem, bm25_norm, base))

    scored.sort(key=lambda item: (item[3], item[1]), reverse=True)

    reranker_used = False
    if use_reranker and scored:
        pool = scored[: max(8, top_k)]
        reranked, reranker_used = rerank_candidates_detailed(
            rewritten,
            [((rec, sem, kw), base, rec.content) for rec, sem, kw, base in pool],
            top_k=top_k,
            reranker=reranker,
        )
        if not reranker_used:
            logger.error("reranker_unavailable: ONNX cross-encoder model missing; using base scores.")
        top_full = [(rec, sem, kw, fused) for (rec, sem, kw), fused in reranked]
    else:
        top_full = [(rec, sem, kw, base) for rec, sem, kw, base in scored[:top_k]]

    top_items = [(rec, sem, decision) for rec, sem, _kw, decision in top_full]
    decision_score = round(max((d for _, _, _, d in top_full), default=0.0), 4)
    top_sem = round(max((s for _, s, _, _ in top_full), default=0.0), 4)
    top_kw = round(max((k for _, _, k, _ in top_full), default=0.0), 4)

    notices: list[str] = []
    if not use_semantic:
        notices.append("Keyword search only")
        mode = "bm25_only"
    elif reranker_used:
        mode = "hybrid_reranked"
    else:
        mode = "hybrid"
    if use_reranker and not reranker_used:
        notices.append("Reranker unavailable")

    meta = {
        "semantic_score": top_sem,
        "keyword_score": top_kw,
        "retrieval_mode": mode,
        "reranker_used": reranker_used,
        "retrieval_notice": " · ".join(notices) if notices else None,
    }
    return top_items, decision_score, meta


def _closest_schemes_and_examples(
    top_chunks: list[tuple[ChunkRecord, float, float]],
    language: Literal["en", "ta"],
) -> tuple[list[SchemeSuggestion], list[str]]:
    catalog: dict[str, SchemeSuggestion] = {}
    for rule in load_scheme_rules():
        if rule.status != "retired":
            catalog[rule.id.lower()] = SchemeSuggestion(
                id=rule.id,
                name=rule.name_ta or rule.name if language == "ta" else rule.name,
                scheme_sector="government",
                source_url=rule.source_url,
            )
    for priv in load_private_schemes():
        catalog[priv.id.lower()] = SchemeSuggestion(
            id=priv.id,
            name=priv.name_ta or priv.name if language == "ta" else priv.name,
            scheme_sector="private",
            source_url=priv.source_url,
        )

    suggestions: list[SchemeSuggestion] = []
    seen: set[str] = set()
    for rec, _, _ in top_chunks:
        code = rec.scheme_code.lower()
        if code in seen:
            continue
        seen.add(code)
        if code in catalog:
            suggestions.append(catalog[code])
        else:
            suggestions.append(
                SchemeSuggestion(
                    id=rec.scheme_code,
                    name=rec.doc_title,
                    scheme_sector="government",
                    source_url=rec.source_url,
                )
            )
        if len(suggestions) >= 3:
            break

    if len(suggestions) < 3:
        for code, item in catalog.items():
            if code not in seen:
                suggestions.append(item)
                seen.add(code)
            if len(suggestions) >= 3:
                break

    examples = (
        [
            "CMCHIS திட்டத்தில் என்ன சிகிச்சைகள் கிடைக்கும்?",
            "மகப்பேறு நிதியுதவி (MRMBS) பெற தகுதி என்ன?",
            "ஆரோக்கிய சஞ்சீவனி காப்பீட்டின் கவரேஜ் எவ்வளவு?",
        ]
        if language == "ta"
        else [
            "What does CMCHIS cover?",
            "Am I eligible for maternity benefit?",
            "What is the cover range and waiting period of Arogya Sanjeevani?",
        ]
    )
    return suggestions, examples


def _refusal_response(
    *,
    language: Literal["en", "ta"],
    helpline: str,
    decision_score: float,
    meta: dict[str, object],
    top_chunks: list[tuple[ChunkRecord, float, float]] | None = None,
) -> SchemeAskResponse:
    if language == "ta":
        msg = (
            "மன்னிக்கவும், அதிகாரப்பூர்வ திட்ட ஆவணங்களில் இதற்கான தகவலை கண்டறிய முடியவில்லை. "
            f"உதவிக்கு தொடர்பு கொள்ளவும்: {helpline}"
        )
    else:
        msg = (
            "I could not find this information in the official scheme documents. "
            f"Please contact the scheme helpline: {helpline}"
        )
    closest, examples = _closest_schemes_and_examples(top_chunks or [], language)
    return SchemeAskResponse(
        answer=msg,
        language=language,
        refused=True,
        extractive=False,
        helpline=helpline,
        confidence=decision_score,
        best_similarity=decision_score,
        semantic_score=float(meta.get("semantic_score", 0.0)),  # type: ignore[arg-type]
        keyword_score=float(meta.get("keyword_score", 0.0)),  # type: ignore[arg-type]
        retrieval_mode=str(meta.get("retrieval_mode", "hybrid")),
        reranker_used=bool(meta.get("reranker_used", False)),
        retrieval_notice=meta.get("retrieval_notice"),  # type: ignore[arg-type]
        citations=[],
        used_chunk_ids=[],
        closest_schemes=closest,
        suggested_questions=examples,
    )


def _extractive_response(
    top_chunks: list[tuple[ChunkRecord, float, float]],
    *,
    language: Literal["en", "ta"],
    helpline: str,
    decision_score: float,
    meta: dict[str, object],
) -> SchemeAskResponse:
    selected = top_chunks[:2]
    snippets: list[str] = []
    citations: list[SchemeCitation] = []
    used_ids: list[str] = []

    for rec, _, _ in selected:
        cleaned = " ".join(rec.content.strip().splitlines())
        if len(cleaned) > 360:
            cleaned = cleaned[:357].rstrip() + "..."
        snippets.append(f"[{rec.doc_title}, p.{rec.page}] {cleaned}")
        citations.append(
            SchemeCitation(
                chunk_id=rec.chunk_id,
                doc_title=rec.doc_title,
                page=rec.page,
                source_url=rec.source_url,
                last_verified=rec.last_verified,
            )
        )
        used_ids.append(rec.chunk_id)

    prefix = (
        "அதிகாரப்பூர்வ ஆவணங்களிலிருந்து நேரடித் தகவல்:"
        if language == "ta"
        else "From official scheme documents:"
    )
    answer = f"{prefix}\n" + "\n\n".join(snippets)
    return SchemeAskResponse(
        answer=answer,
        language=language,
        refused=False,
        extractive=True,
        helpline=helpline,
        confidence=decision_score,
        best_similarity=decision_score,
        semantic_score=float(meta.get("semantic_score", 0.0)),  # type: ignore[arg-type]
        keyword_score=float(meta.get("keyword_score", 0.0)),  # type: ignore[arg-type]
        retrieval_mode=str(meta.get("retrieval_mode", "hybrid")),
        reranker_used=bool(meta.get("reranker_used", False)),
        retrieval_notice=meta.get("retrieval_notice"),  # type: ignore[arg-type]
        citations=citations,
        used_chunk_ids=used_ids,
    )


def answer_scheme_question(
    question: str,
    *,
    language: Literal["en", "ta"] = "en",
    scheme_code: str | None = None,
    faiss_index: "faiss.Index | None",
    records: list[ChunkRecord],
    embedding_backend: EmbeddingBackend | None,
    llm_provider: LLMProvider | None,
    similarity_threshold: float = 0.35,
    helpline: str = "104 (Tamil Nadu Health Helpline) / 1800-425-3993 (CMCHIS)",
    top_k: int = 4,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    extractive_fallback: bool = False,
    use_reranker: bool = True,
    reranker: OnnxCrossEncoderReranker | None = None,
    semantic_available: bool = True,
) -> SchemeAskResponse:
    """Answer a Tamil or English scheme question strictly from retrieved official chunks."""
    safe_question = redact_pii(question)
    top_chunks, decision_score, meta = retrieve_hybrid_chunks_with_meta(
        safe_question,
        faiss_index=faiss_index,
        records=records,
        embedding_backend=embedding_backend,
        top_k=top_k,
        scheme_code=scheme_code,
        llm_provider=llm_provider,
        use_reranker=use_reranker,
        reranker=reranker,
        semantic_available=semantic_available,
    )

    if not top_chunks or decision_score < similarity_threshold:
        return _refusal_response(
            language=language,
            helpline=helpline,
            decision_score=decision_score,
            meta=meta,
            top_chunks=top_chunks,
        )

    if llm_provider is None:
        if extractive_fallback:
            return _extractive_response(
                top_chunks,
                language=language,
                helpline=helpline,
                decision_score=decision_score,
                meta=meta,
            )
        return _refusal_response(
            language=language,
            helpline=helpline,
            decision_score=decision_score,
            meta=meta,
            top_chunks=top_chunks,
        )

    chunk_map = {rec.chunk_id: rec for rec, _, _ in top_chunks}
    chunks_text = "\n\n".join(
        f"[chunk_id={rec.chunk_id} | doc={rec.doc_title} | page={rec.page} | source_url={rec.source_url}]\n{rec.content}"
        for rec, _, _ in top_chunks
    )

    prompt = render_prompt(
        "rag_v1.txt",
        language=language,
        chunks_text=chunks_text,
        question=safe_question,
    )
    try:
        llm_out = llm_provider.generate_json(prompt, LLMRagOutput, timeout=timeout)
    except LLMError:
        if extractive_fallback:
            return _extractive_response(
                top_chunks,
                language=language,
                helpline=helpline,
                decision_score=decision_score,
                meta=meta,
            )
        return _refusal_response(
            language=language,
            helpline=helpline,
            decision_score=decision_score,
            meta=meta,
            top_chunks=top_chunks,
        )

    valid_used_ids = [cid for cid in llm_out.used_chunk_ids if cid in chunk_map]
    if not llm_out.supported or not valid_used_ids or not llm_out.answer.strip():
        if extractive_fallback and not llm_out.supported and llm_out.answer.strip():
            return _extractive_response(
                top_chunks,
                language=language,
                helpline=helpline,
                decision_score=decision_score,
                meta=meta,
            )
        return _refusal_response(
            language=language,
            helpline=helpline,
            decision_score=decision_score,
            meta=meta,
            top_chunks=top_chunks,
        )

    citations = [
        SchemeCitation(
            chunk_id=chunk_map[cid].chunk_id,
            doc_title=chunk_map[cid].doc_title,
            page=chunk_map[cid].page,
            source_url=chunk_map[cid].source_url,
            last_verified=chunk_map[cid].last_verified,
        )
        for cid in valid_used_ids
    ]

    return SchemeAskResponse(
        answer=llm_out.answer.strip(),
        language=language,
        refused=False,
        helpline=helpline,
        confidence=decision_score,
        best_similarity=decision_score,
        semantic_score=float(meta.get("semantic_score", 0.0)),  # type: ignore[arg-type]
        keyword_score=float(meta.get("keyword_score", 0.0)),  # type: ignore[arg-type]
        retrieval_mode=str(meta.get("retrieval_mode", "hybrid")),
        reranker_used=bool(meta.get("reranker_used", False)),
        retrieval_notice=meta.get("retrieval_notice"),  # type: ignore[arg-type]
        citations=citations,
        used_chunk_ids=valid_used_ids,
    )
