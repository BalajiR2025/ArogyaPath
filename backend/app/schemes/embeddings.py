"""Lightweight embedding backends (zero PyTorch) for scheme chunk indexing and hybrid RAG."""

from functools import lru_cache
import hashlib
import math
import re
from typing import Protocol

import httpx
import numpy as np

TOKEN_RE = re.compile(r"[\w\u0B80-\u0BFF]+", flags=re.UNICODE)


class EmbeddingBackend(Protocol):
    """Protocol for text embedding backends returning L2-normalized float32 vectors."""

    dimension: int

    def encode(self, texts: list[str]) -> np.ndarray:
        """Encode texts into an (N, dimension) L2-normalized float32 array."""


class LightweightMultilingualBackend:
    """Zero-PyTorch multilingual (English/Tamil/Tanglish) char-ngram + token embedding backend."""

    def __init__(self, dimension: int = 384) -> None:
        self.dimension = dimension

    def encode(self, texts: list[str]) -> np.ndarray:
        """Encode texts into L2-normalized float32 vectors using sublinear TF hashing."""
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        mat = np.zeros((len(texts), self.dimension), dtype=np.float32)
        for row_idx, text in enumerate(texts):
            tokens = TOKEN_RE.findall(text.lower())
            counts: dict[str, float] = {}
            for tok in tokens:
                counts[f"w:{tok}"] = counts.get(f"w:{tok}", 0.0) + 2.0
                if len(tok) >= 3:
                    for n in (3, 4):
                        for i in range(max(0, len(tok) - n + 1)):
                            gram = f"c{n}:{tok[i : i + n]}"
                            counts[gram] = counts.get(gram, 0.0) + 1.0
            for feat, raw_tf in counts.items():
                weight = 1.0 + math.log1p(raw_tf)
                digest = hashlib.sha256(feat.encode("utf-8")).digest()
                bucket = int.from_bytes(digest[:4], "little") % self.dimension
                sign = 1.0 if (digest[4] & 1) == 0 else -1.0
                mat[row_idx, bucket] += sign * weight
            norm = float(np.linalg.norm(mat[row_idx]))
            if norm > 0:
                mat[row_idx] /= norm
        return mat


class GeminiEmbeddingBackend:
    """Optional API-based multilingual embeddings via Gemini REST API (0 MB local model)."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "text-embedding-004",
        dimension: int = 768,
        timeout: float = 8.0,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.dimension = dimension
        self.timeout = timeout

    def encode(self, texts: list[str]) -> np.ndarray:
        """Encode texts via Gemini embedContent API and return L2-normalized float32 vectors."""
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is required for GeminiEmbeddingBackend")
        vectors: list[list[float]] = []
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:embedContent"
        headers = {"Content-Type": "application/json", "x-goog-api-key": self.api_key}
        with httpx.Client(timeout=self.timeout) as client:
            for text in texts:
                resp = client.post(
                    url,
                    headers=headers,
                    json={"content": {"parts": [{"text": text[:2000]}]}},
                )
                resp.raise_for_status()
                vec = resp.json()["embedding"]["values"]
                vectors.append(vec)
        mat = np.asarray(vectors, dtype=np.float32)
        self.dimension = int(mat.shape[1])
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return mat / norms


class HashingEmbeddingBackend:
    """Lightweight deterministic n-gram hashing backend for offline unit tests."""

    def __init__(self, dimension: int = 256) -> None:
        self.dimension = dimension

    def encode(self, texts: list[str]) -> np.ndarray:
        """Encode texts into deterministic L2-normalized float32 vectors."""
        mat = np.zeros((len(texts), self.dimension), dtype=np.float32)
        for row_idx, text in enumerate(texts):
            tokens = TOKEN_RE.findall(text.lower())
            features = list(tokens)
            for tok in tokens:
                if len(tok) >= 3:
                    features.extend(tok[i : i + 3] for i in range(len(tok) - 2))
            for feat in features:
                digest = hashlib.sha256(feat.encode("utf-8")).digest()
                bucket = int.from_bytes(digest[:4], "little") % self.dimension
                sign = 1.0 if (digest[4] & 1) == 0 else -1.0
                mat[row_idx, bucket] += sign
            norm = float(np.linalg.norm(mat[row_idx]))
            if norm > 0:
                mat[row_idx] /= norm
        return mat


@lru_cache
def get_lightweight_embedding_backend(dimension: int = 384) -> LightweightMultilingualBackend:
    """Return a cached zero-PyTorch LightweightMultilingualBackend instance."""
    return LightweightMultilingualBackend(dimension=dimension)


@lru_cache
def get_sentence_transformer_backend(model_name: str = "") -> LightweightMultilingualBackend:
    """Backwards-compatible factory returning the lightweight zero-PyTorch backend."""
    return get_lightweight_embedding_backend(384)
