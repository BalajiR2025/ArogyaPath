"""Hybrid BM25 + FAISS RAG for scheme questions with strict grounding and citations."""

from collections import Counter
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
from app.schemes.embeddings import EmbeddingBackend
from app.schemes.indexer import ChunkRecord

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


class SchemeAskResponse(BaseModel):
    """API/service response for POST /schemes/ask."""

    answer: str
    language: Literal["en", "ta"]
    refused: bool
    helpline: str
    best_similarity: float
    citations: list[SchemeCitation] = Field(default_factory=list)
    used_chunk_ids: list[str] = Field(default_factory=list)


def tokenize(text: str) -> list[str]:
    """Tokenize English and Tamil text cleanly for BM25."""
    return [tok.lower() for tok in TOKEN_RE.findall(text)]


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
    faiss_index: "faiss.Index",
    records: list[ChunkRecord],
    embedding_backend: EmbeddingBackend,
    top_k: int = 4,
    scheme_code: str | None = None,
    semantic_weight: float = 0.65,
) -> tuple[list[tuple[ChunkRecord, float, float]], float]:
    """Retrieve top chunks using FAISS cosine similarity + BM25 hybrid fusion."""
    if not records or faiss_index.ntotal == 0:
        return [], 0.0

    q_vec = embedding_backend.encode([query])
    search_k = min(len(records), max(top_k * 3, 10))
    distances, indices = faiss_index.search(np.ascontiguousarray(q_vec, dtype=np.float32), search_k)

    semantic_scores: dict[int, float] = {}
    for score, idx in zip(distances[0], indices[0]):
        if 0 <= int(idx) < len(records):
            semantic_scores[int(idx)] = max(0.0, float(score))

    bm25_raw = BM25Scorer([r.content for r in records]).score_all(query)
    max_bm25 = max(bm25_raw) if bm25_raw else 0.0

    scored: list[tuple[ChunkRecord, float, float]] = []
    target_code = scheme_code.strip().lower() if scheme_code else None
    for idx, rec in enumerate(records):
        if target_code and rec.scheme_code.lower() != target_code:
            continue
        sem = semantic_scores.get(idx, 0.0)
        bm25_norm = (bm25_raw[idx] / max_bm25) if max_bm25 > 0 else 0.0
        hybrid = semantic_weight * sem + (1.0 - semantic_weight) * bm25_norm
        scored.append((rec, sem, hybrid))

    scored.sort(key=lambda item: (item[2], item[1]), reverse=True)
    top_items = scored[:top_k]
    best_similarity = max((item[1] for item in top_items), default=0.0)
    return top_items, round(best_similarity, 4)


def _refusal_response(
    *,
    language: Literal["en", "ta"],
    helpline: str,
    best_similarity: float,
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
    return SchemeAskResponse(
        answer=msg,
        language=language,
        refused=True,
        helpline=helpline,
        best_similarity=best_similarity,
        citations=[],
        used_chunk_ids=[],
    )


def answer_scheme_question(
    question: str,
    *,
    language: Literal["en", "ta"] = "en",
    scheme_code: str | None = None,
    faiss_index: "faiss.Index",
    records: list[ChunkRecord],
    embedding_backend: EmbeddingBackend,
    llm_provider: LLMProvider | None,
    similarity_threshold: float = 0.35,
    helpline: str = "104 (Tamil Nadu Health Helpline) / 1800-425-3993 (CMCHIS)",
    top_k: int = 4,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> SchemeAskResponse:
    """Answer a Tamil or English scheme question strictly from retrieved official chunks."""
    safe_question = redact_pii(question)
    top_chunks, best_similarity = retrieve_hybrid_chunks(
        safe_question,
        faiss_index=faiss_index,
        records=records,
        embedding_backend=embedding_backend,
        top_k=top_k,
        scheme_code=scheme_code,
    )

    if not top_chunks or best_similarity < similarity_threshold or llm_provider is None:
        return _refusal_response(
            language=language,
            helpline=helpline,
            best_similarity=best_similarity,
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
        return _refusal_response(
            language=language,
            helpline=helpline,
            best_similarity=best_similarity,
        )

    valid_used_ids = [cid for cid in llm_out.used_chunk_ids if cid in chunk_map]
    if not llm_out.supported or not valid_used_ids or not llm_out.answer.strip():
        return _refusal_response(
            language=language,
            helpline=helpline,
            best_similarity=best_similarity,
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
        best_similarity=best_similarity,
        citations=citations,
        used_chunk_ids=valid_used_ids,
    )
