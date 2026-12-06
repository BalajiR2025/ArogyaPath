"""Embedding backends for scheme chunk indexing and hybrid RAG."""

from functools import lru_cache
import hashlib
import re
from typing import Protocol

import numpy as np

TOKEN_RE = re.compile(r"[\w\u0B80-\u0BFF]+", flags=re.UNICODE)


class EmbeddingBackend(Protocol):
    """Protocol for text embedding backends returning L2-normalized float32 vectors."""

    dimension: int

    def encode(self, texts: list[str]) -> np.ndarray:
        """Encode texts into an (N, dimension) L2-normalized float32 array."""


class SentenceTransformerBackend:
    """Multilingual sentence-transformers embedding backend."""

    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self._model = SentenceTransformer(model_name)
        self.dimension = int(self._model.get_sentence_embedding_dimension())

    def encode(self, texts: list[str]) -> np.ndarray:
        """Encode texts into normalized float32 vectors."""
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        vecs = self._model.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
        return np.asarray(vecs, dtype=np.float32)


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
def get_sentence_transformer_backend(model_name: str) -> SentenceTransformerBackend:
    """Return a cached SentenceTransformerBackend instance."""
    return SentenceTransformerBackend(model_name)
