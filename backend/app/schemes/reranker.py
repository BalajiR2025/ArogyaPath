"""Quantised ONNX cross-encoder reranker for scheme retrieval (top-8 -> top-3)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import TypeVar

import numpy as np

DEFAULT_ONNX_RERANK_DIR = Path(__file__).resolve().parent / "models" / "rerank_msmarco_int8"

TItem = TypeVar("TItem")


class OnnxCrossEncoderReranker:
    """Quantised INT8 ms-marco-MiniLM-L-6-v2 cross-encoder via ONNX Runtime (no PyTorch)."""

    def __init__(self, model_dir: Path = DEFAULT_ONNX_RERANK_DIR, max_length: int = 256) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model_path = model_dir / "model_quantized.onnx"
        tok_path = model_dir / "tokenizer.json"
        if not model_path.exists() or not tok_path.exists():
            raise FileNotFoundError(f"ONNX reranker model files not found in {model_dir}")

        self._tokenizer = Tokenizer.from_file(str(tok_path))
        self._tokenizer.enable_truncation(max_length=max_length)
        self._tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 2
        self._session = ort.InferenceSession(
            str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        self._input_names = {inp.name for inp in self._session.get_inputs()}

    def score_pairs(self, query_en: str, passages: list[str]) -> list[float]:
        """Return relevance scores for (query_en, passage) pairs."""
        if not passages:
            return []
        pairs = [(query_en, p) for p in passages]
        encodings = self._tokenizer.encode_batch(pairs)
        input_ids = np.asarray([e.ids for e in encodings], dtype=np.int64)
        attention_mask = np.asarray([e.attention_mask for e in encodings], dtype=np.int64)
        feed: dict[str, np.ndarray] = {
            "input_ids": input_ids,
            "attention_mask": attention_mask,
        }
        if "token_type_ids" in self._input_names:
            feed["token_type_ids"] = np.asarray([e.type_ids for e in encodings], dtype=np.int64)

        logits = np.asarray(self._session.run(None, feed)[0], dtype=np.float32)
        flat = logits.reshape(-1)
        # Sigmoid to map raw logits into (0, 1)
        return [float(1.0 / (1.0 + np.exp(-float(x)))) for x in flat]


@lru_cache
def get_onnx_reranker() -> OnnxCrossEncoderReranker | None:
    """Return cached OnnxCrossEncoderReranker, or None if model files are absent."""
    try:
        return OnnxCrossEncoderReranker()
    except Exception:
        return None


def get_reranker_status() -> tuple[OnnxCrossEncoderReranker | None, str | None]:
    """Return (reranker, error_message) without silently hiding missing model files."""
    try:
        return OnnxCrossEncoderReranker(), None
    except Exception as exc:
        return None, str(exc)


def rerank_candidates(
    query_en: str,
    candidates: list[tuple[TItem, float, str]],
    *,
    top_k: int = 3,
    reranker: OnnxCrossEncoderReranker | None = None,
) -> list[tuple[TItem, float]]:
    """Rerank top-N candidates (item, base_score, text) down to top_k using cross-encoder."""
    results, _ = rerank_candidates_detailed(
        query_en, candidates, top_k=top_k, reranker=reranker
    )
    return results


def rerank_candidates_detailed(
    query_en: str,
    candidates: list[tuple[TItem, float, str]],
    *,
    top_k: int = 3,
    reranker: OnnxCrossEncoderReranker | None = None,
) -> tuple[list[tuple[TItem, float]], bool]:
    """Rerank top-N candidates and return ([(item, fused_score), ...], reranker_used)."""
    if not candidates:
        return [], False
    active = reranker if reranker is not None else get_onnx_reranker()
    if active is None:
        ordered = sorted(candidates, key=lambda c: c[1], reverse=True)
        return [(item, round(base_score, 4)) for item, base_score, _ in ordered[:top_k]], False

    scores = active.score_pairs(query_en, [text for _, _, text in candidates])
    rescored = [
        (item, round(0.60 * ce_score + 0.40 * base_score, 4))
        for (item, base_score, _), ce_score in zip(candidates, scores, strict=True)
    ]
    rescored.sort(key=lambda x: x[1], reverse=True)
    return rescored[:top_k], True
