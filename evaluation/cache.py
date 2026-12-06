"""On-disk prompt-hash cache for reproducible, zero-cost reruns of LLM providers."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from app.llm.base import DEFAULT_TIMEOUT_SECONDS, LLMProvider, TModel


class CachedLLMProvider(LLMProvider):
    """Wraps an LLMProvider and persists every raw LLM response keyed by prompt hash."""

    def __init__(
        self,
        inner: LLMProvider,
        *,
        cache_dir: Path,
        model_name: str,
        model_version: str = "unspecified",
        seed: int = 42,
    ) -> None:
        super().__init__(temperature=inner.temperature, max_retries=inner.max_retries)
        self.inner = inner
        self.provider_name = inner.provider_name
        self.cache_dir = cache_dir
        self.model_name = model_name
        self.model_version = model_version
        self.seed = seed
        self.cache_hits = 0
        self.cache_misses = 0
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _compute_cache_key(self, prompt: str, schema: type[TModel]) -> tuple[str, str]:
        prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        key_material = (
            f"{self.provider_name}|{self.model_name}|{self.temperature}|"
            f"{schema.__name__}|{prompt_hash}"
        )
        return hashlib.sha256(key_material.encode("utf-8")).hexdigest(), prompt_hash

    def _call_raw(self, prompt: str, schema: type[TModel], timeout: float) -> str:
        cache_key, prompt_hash = self._compute_cache_key(prompt, schema)
        cache_file = self.cache_dir / f"{self.provider_name}_{cache_key[:24]}.json"
        if cache_file.exists():
            self.cache_hits += 1
            record = json.loads(cache_file.read_text(encoding="utf-8"))
            return str(record["raw_text"])

        self.cache_misses += 1
        raw_text = self.inner._call_raw(prompt, schema, timeout)
        record: dict[str, Any] = {
            "cache_key": cache_key,
            "prompt_hash": prompt_hash,
            "provider": self.provider_name,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "temperature": self.temperature,
            "seed": self.seed,
            "schema": schema.__name__,
            "cached_at": datetime.now(timezone.utc).isoformat(),
            "raw_text": raw_text,
        }
        cache_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return raw_text

    def metadata(self) -> dict[str, Any]:
        """Return model/cache provenance metadata for inclusion in result JSON."""
        return {
            "provider": self.provider_name,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "temperature": self.temperature,
            "seed": self.seed,
            "cache_dir": str(self.cache_dir),
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
        }

    def generate_json(
        self,
        prompt: str,
        schema: type[TModel],
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> TModel:
        return super().generate_json(prompt, schema, timeout=timeout)
