"""Swappable embedding backends (ONNX quantised multilingual, Gemini API, lightweight, hashing)."""

from __future__ import annotations

from functools import lru_cache
import hashlib
import math
from pathlib import Path
import re
from typing import Protocol

import httpx
import numpy as np

from app.llm.redaction import scrub_for_external_llm

TOKEN_RE = re.compile(r"[\w\u0B80-\u0BFF]+", flags=re.UNICODE)
DEFAULT_ONNX_EMBED_DIR = Path(__file__).resolve().parent / "models" / "embed_multilingual_int8"
CANARY_SENTENCES: tuple[str, ...] = (
    "Chief Minister Comprehensive Health Insurance Scheme coverage for surgery",
    "முதலமைச்சர் விரிவான மருத்துவக் காப்பீட்டுத் திட்டம் தகுதி மற்றும் ஆவணங்கள்",
    "PMJAY Ayushman Bharat hospitalisation cashless treatment limit",
    "maternity benefit MRMBS pregnant women financial assistance Tamil Nadu",
    "emergency 108 ambulance trauma care government hospital",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class EmbeddingBackend(Protocol):
    """Protocol for text embedding backends returning L2-normalized float32 vectors."""

    dimension: int
    backend_id: str
    model_name: str
    model_sha256: str

    def encode(self, texts: list[str]) -> np.ndarray:
        """Encode texts into an (N, dimension) L2-normalized float32 array."""


class OnnxMultilingualEmbeddingBackend:
    """Quantised INT8 multilingual MiniLM sentence-embedding backend via ONNX Runtime (no PyTorch)."""

    backend_id = "onnx"
    model_name = "Xenova/paraphrase-multilingual-MiniLM-L12-v2"

    def __init__(self, model_dir: Path = DEFAULT_ONNX_EMBED_DIR, max_length: int = 256) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model_path = model_dir / "model_quantized.onnx"
        tok_path = model_dir / "tokenizer.json"
        if not model_path.exists() or not tok_path.exists():
            raise FileNotFoundError(f"ONNX embedding model files not found in {model_dir}")

        self.model_dir = model_dir
        self.model_sha256 = _sha256_file(model_path)
        self._tokenizer = Tokenizer.from_file(str(tok_path))
        self._tokenizer.enable_truncation(max_length=max_length)
        self._tokenizer.enable_padding(pad_id=0, pad_token="<pad>")
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 2
        self._session = ort.InferenceSession(
            str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        self._input_names = {inp.name for inp in self._session.get_inputs()}
        self.dimension = 384

    def encode(self, texts: list[str]) -> np.ndarray:
        """Encode texts into L2-normalized 384-d float32 vectors."""
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)

        encodings = self._tokenizer.encode_batch(texts)
        input_ids = np.asarray([e.ids for e in encodings], dtype=np.int64)
        attention_mask = np.asarray([e.attention_mask for e in encodings], dtype=np.int64)

        feed: dict[str, np.ndarray] = {
            "input_ids": input_ids,
            "attention_mask": attention_mask,
        }
        if "token_type_ids" in self._input_names:
            feed["token_type_ids"] = np.zeros_like(input_ids, dtype=np.int64)

        outputs = self._session.run(None, feed)
        token_embeddings = np.asarray(outputs[0], dtype=np.float32)
        mask_expanded = np.expand_dims(attention_mask.astype(np.float32), axis=-1)
        summed = np.sum(token_embeddings * mask_expanded, axis=1)
        counts = np.clip(np.sum(mask_expanded, axis=1), a_min=1e-9, a_max=None)
        pooled = summed / counts
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        mat = (pooled / norms).astype(np.float32)
        self.dimension = int(mat.shape[1])
        return mat


class LightweightMultilingualBackend:
    """Zero-model multilingual (English/Tamil/Tanglish) char-ngram + token embedding backend."""

    backend_id = "lightweight"
    model_name = "lightweight-ngram-v1"
    model_sha256 = "deterministic"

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
    """API-based multilingual embeddings via Gemini key pool (0 MB local model)."""

    backend_id = "gemini"
    model_sha256 = "api"

    def __init__(
        self,
        *,
        api_keys: list[str] | str,
        model: str = "text-embedding-004",
        dimension: int = 768,
        timeout: float = 8.0,
        allow_external_llm: bool = True,
        client: httpx.Client | None = None,
    ) -> None:
        self.api_keys = [api_keys] if isinstance(api_keys, str) else [k for k in api_keys if k]
        self.model = model
        self.model_name = model
        self.dimension = dimension
        self.timeout = timeout
        self.allow_external_llm = allow_external_llm
        self._client = client

    def encode(self, texts: list[str]) -> np.ndarray:
        """Encode scrubbed texts via Gemini embedContent key pool and L2-normalize."""
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        if not self.allow_external_llm:
            raise RuntimeError("External LLM/embeddings disabled by ALLOW_EXTERNAL_LLM=false")
        if not self.api_keys:
            raise RuntimeError("No GEMINI_API_KEY configured for GeminiEmbeddingBackend")

        vectors: list[list[float]] = []
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:embedContent"

        def _embed_one(text: str) -> list[float]:
            scrubbed = scrub_for_external_llm(text)[:2000]
            last_err: Exception | None = None
            for key in self.api_keys:
                headers = {"Content-Type": "application/json", "x-goog-api-key": key}
                try:
                    if self._client is not None:
                        resp = self._client.post(
                            url, headers=headers, json={"content": {"parts": [{"text": scrubbed}]}}, timeout=self.timeout
                        )
                    else:
                        with httpx.Client(timeout=self.timeout) as c:
                            resp = c.post(url, headers=headers, json={"content": {"parts": [{"text": scrubbed}]}})
                    if resp.status_code == 429 or resp.status_code in {401, 403}:
                        last_err = RuntimeError(f"HTTP {resp.status_code}")
                        continue
                    resp.raise_for_status()
                    return list(resp.json()["embedding"]["values"])
                except Exception as exc:
                    last_err = exc
                    continue
            raise RuntimeError(f"All Gemini embedding keys failed: {last_err}")

        for text in texts:
            vectors.append(_embed_one(text))

        mat = np.asarray(vectors, dtype=np.float32)
        self.dimension = int(mat.shape[1])
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return (mat / norms).astype(np.float32)


class HashingEmbeddingBackend:
    """Lightweight deterministic n-gram hashing backend for offline unit tests."""

    backend_id = "hashing"
    model_name = "hashing-ngram-v1"
    model_sha256 = "deterministic"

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
    """Return a cached LightweightMultilingualBackend instance."""
    return LightweightMultilingualBackend(dimension=dimension)


@lru_cache
def get_onnx_embedding_backend() -> OnnxMultilingualEmbeddingBackend:
    """Return a cached OnnxMultilingualEmbeddingBackend instance."""
    return OnnxMultilingualEmbeddingBackend()


def get_embedding_backend(kind: str = "onnx", *, api_keys: list[str] | None = None) -> EmbeddingBackend:
    """Explicit embedding backend factory ('onnx' | 'gemini' | 'lightweight' | 'hashing').

    Never silently falls back from 'onnx' or 'gemini' to another vector space.
    """
    k = kind.strip().lower()
    if k == "onnx":
        return get_onnx_embedding_backend()
    if k == "gemini":
        if not api_keys:
            raise RuntimeError("GEMINI_API_KEY is required when EMBEDDING_BACKEND=gemini")
        return GeminiEmbeddingBackend(api_keys=api_keys)
    if k == "lightweight":
        return get_lightweight_embedding_backend(384)
    if k == "hashing":
        return HashingEmbeddingBackend(256)
    raise ValueError(f"Unsupported EMBEDDING_BACKEND: {kind!r}")


@lru_cache
def get_sentence_transformer_backend(model_name: str = "") -> EmbeddingBackend:
    """Backwards-compatible factory for the ONNX embedding backend (no silent fallback)."""
    return get_embedding_backend("onnx")
