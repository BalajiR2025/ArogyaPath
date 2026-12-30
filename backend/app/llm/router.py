"""Multi-provider LLM router with failover, RPM/RPD limiters, circuit breaker, cache, and scrubber."""

from __future__ import annotations

from collections import OrderedDict, deque
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import threading
import time
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
import yaml

from app.core.config import Settings
from app.llm.base import (
    DEFAULT_MAX_RETRIES,
    DEFAULT_TEMPERATURE,
    DEFAULT_TIMEOUT_SECONDS,
    LLMError,
    LLMInvalidJSONError,
    LLMProvider,
    LLMTimeoutError,
    TModel,
)
from app.llm.gemini import GeminiProvider
from app.llm.openai_compat import LLMRateLimitError, LLMUpstreamError, OpenAICompatibleProvider
from app.llm.redaction import scrub_for_external_llm
from app.models.llm_usage import LLMCallLog, LLMDailyUsage

DEFAULT_PROVIDERS_YAML = Path(__file__).resolve().parent / "providers.yaml"


class ProviderEntryConfig(BaseModel):
    """Configuration for a single LLM provider in providers.yaml."""

    name: str
    kind: Literal["gemini", "openai_compat", "ollama"] = "openai_compat"
    priority: int = 10
    model: str
    base_url: str = ""
    api_key_env: str = ""
    rpm: int = Field(default=10, ge=1)
    rpd: int = Field(default=100, ge=1)
    timeout_seconds: float = Field(default=6.0, gt=0.1)
    json_mode: bool = True
    enabled: bool = True
    external_synthetic_only: bool = True


class ProvidersConfigFile(BaseModel):
    """Top-level schema for providers.yaml."""

    providers: list[ProviderEntryConfig] = Field(default_factory=list)


def load_providers_config(path: Path | str | None = None) -> list[ProviderEntryConfig]:
    """Load provider entries sorted by priority."""
    target = Path(path) if path else DEFAULT_PROVIDERS_YAML
    if not target.exists():
        return []
    raw = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    parsed = ProvidersConfigFile.model_validate(raw)
    return sorted(parsed.providers, key=lambda p: (p.priority, p.name))


def _resolve_api_key(env_name: str, settings: Settings | None) -> str:
    if not env_name:
        return ""
    if settings is not None:
        attr = env_name.lower()
        if hasattr(settings, attr):
            val = getattr(settings, attr)
            if isinstance(val, str) and val:
                return val
    return os.environ.get(env_name, "")


def _classify_outcome(exc: Exception) -> str:
    if isinstance(exc, LLMTimeoutError):
        return "timeout"
    if isinstance(exc, LLMInvalidJSONError):
        return "invalid_json"
    if isinstance(exc, LLMRateLimitError) or "429" in str(exc):
        return "rate_limited"
    if isinstance(exc, LLMUpstreamError) or "50" in str(exc):
        return "http_5xx"
    return "error"


class LLMRouterProvider(LLMProvider):
    """Routes structured JSON generation across configured providers with safety & quota controls."""

    provider_name = "router"

    def __init__(
        self,
        *,
        configs: list[ProviderEntryConfig],
        settings: Settings | None = None,
        session_factory: sessionmaker[Session] | None = None,
        provider_instances: dict[str, LLMProvider] | None = None,
        allow_external_llm: bool | None = None,
        pinned_provider: str = "",
        pinned_model: str = "",
        failure_threshold: int = 3,
        cooldown_seconds: float = 60.0,
        cache_max_entries: int = 512,
        clock: Callable[[], float] = time.monotonic,
        temperature: float = DEFAULT_TEMPERATURE,
        max_retries: int = DEFAULT_MAX_RETRIES,
    ) -> None:
        super().__init__(temperature=temperature, max_retries=max_retries)
        self._configs = sorted(configs, key=lambda c: (c.priority, c.name))
        self._settings = settings
        self._session_factory = session_factory
        self._allow_external_llm = (
            allow_external_llm
            if allow_external_llm is not None
            else (settings.allow_external_llm if settings is not None else True)
        )
        self._pinned_provider = pinned_provider.strip().lower()
        self._pinned_model = pinned_model.strip()
        self._failure_threshold = max(1, failure_threshold)
        self._cooldown_seconds = max(1.0, cooldown_seconds)
        self._cache_max_entries = max(1, cache_max_entries)
        self._clock = clock
        self._lock = threading.Lock()

        self._rpm_windows: dict[str, deque[float]] = {c.name: deque() for c in self._configs}
        self._consecutive_failures: dict[str, int] = {c.name: 0 for c in self._configs}
        self._cooldown_until: dict[str, float] = {}
        self._mem_daily_counts: dict[tuple[str, str], int] = {}
        self._mem_daily_failures: dict[tuple[str, str], int] = {}
        self._cache: OrderedDict[str, BaseModel] = OrderedDict()

        self.last_used_provider: str | None = None
        self.last_used_model: str | None = None

        self._instances: dict[str, LLMProvider] = {}
        if provider_instances:
            self._instances.update(provider_instances)
        else:
            for cfg in self._configs:
                model_name = (
                    self._pinned_model
                    if self._pinned_provider == cfg.name.lower() and self._pinned_model
                    else cfg.model
                )
                key = _resolve_api_key(cfg.api_key_env, settings)
                if cfg.kind == "gemini":
                    self._instances[cfg.name] = GeminiProvider(
                        api_key=key,
                        model=model_name,
                        base_url=cfg.base_url or "https://generativelanguage.googleapis.com/v1beta",
                        temperature=temperature,
                        max_retries=0,
                    )
                elif cfg.kind == "openai_compat":
                    self._instances[cfg.name] = OpenAICompatibleProvider(
                        provider_name=cfg.name,
                        base_url=cfg.base_url,
                        api_key=key,
                        model=model_name,
                        json_mode=cfg.json_mode,
                        temperature=temperature,
                        max_retries=0,
                    )

    @staticmethod
    def _today_str() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _get_daily_count(self, provider: str) -> int:
        today = self._today_str()
        if self._session_factory is not None:
            with self._session_factory() as db:
                row = db.execute(
                    select(LLMDailyUsage).where(
                        LLMDailyUsage.provider == provider,
                        LLMDailyUsage.usage_date == today,
                    )
                ).scalar_one_or_none()
                return int(row.request_count) if row is not None else 0
        return self._mem_daily_counts.get((provider, today), 0)

    def _record_call(
        self,
        *,
        provider: str,
        model: str,
        latency_ms: float,
        outcome: str,
        error_text: str | None = None,
    ) -> None:
        today = self._today_str()
        is_failure = outcome != "ok"
        key = (provider, today)
        self._mem_daily_counts[key] = self._mem_daily_counts.get(key, 0) + 1
        if is_failure:
            self._mem_daily_failures[key] = self._mem_daily_failures.get(key, 0) + 1

        if self._session_factory is None:
            return

        with self._session_factory() as db:
            row = db.execute(
                select(LLMDailyUsage).where(
                    LLMDailyUsage.provider == provider,
                    LLMDailyUsage.usage_date == today,
                )
            ).scalar_one_or_none()
            if row is None:
                row = LLMDailyUsage(
                    provider=provider,
                    usage_date=today,
                    request_count=1,
                    failure_count=1 if is_failure else 0,
                    last_error=(error_text[:250] if error_text else None),
                )
                db.add(row)
            else:
                row.request_count += 1
                if is_failure:
                    row.failure_count += 1
                    row.last_error = error_text[:250] if error_text else row.last_error
                row.updated_at = datetime.now(timezone.utc)

            db.add(
                LLMCallLog(
                    provider=provider,
                    model=model,
                    latency_ms=round(latency_ms, 2),
                    outcome=outcome,
                )
            )
            db.commit()

    def _can_call_provider(self, cfg: ProviderEntryConfig) -> tuple[bool, str | None]:
        now = self._clock()
        with self._lock:
            open_until = self._cooldown_until.get(cfg.name, 0.0)
            if now < open_until:
                return False, "circuit_open"

            win = self._rpm_windows.setdefault(cfg.name, deque())
            while win and (now - win[0]) >= 60.0:
                win.popleft()
            if len(win) >= cfg.rpm:
                return False, "rpm_limit"

        if self._get_daily_count(cfg.name) >= cfg.rpd:
            return False, "rpd_limit"

        with self._lock:
            self._rpm_windows[cfg.name].append(now)
        return True, None

    def _mark_success(self, provider: str) -> None:
        with self._lock:
            self._consecutive_failures[provider] = 0
            self._cooldown_until.pop(provider, None)

    def _mark_failure(self, provider: str) -> None:
        now = self._clock()
        with self._lock:
            count = self._consecutive_failures.get(provider, 0) + 1
            self._consecutive_failures[provider] = count
            if count >= self._failure_threshold:
                self._cooldown_until[provider] = now + self._cooldown_seconds

    def _call_raw(self, prompt: str, schema: type[TModel], timeout: float) -> str:
        raise NotImplementedError("Use generate_json on LLMRouterProvider")

    def generate_json(
        self,
        prompt: str,
        schema: type[TModel],
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> TModel:
        """Scrub prompt, check cache & kill-switch, and route across providers in priority order."""
        scrubbed = scrub_for_external_llm(prompt)

        if not self._allow_external_llm:
            self._record_call(
                provider="external_blocked",
                model="none",
                latency_ms=0.0,
                outcome="blocked_external",
                error_text="ALLOW_EXTERNAL_LLM=false",
            )
            raise LLMError("External LLM calls are disabled (ALLOW_EXTERNAL_LLM=false)")

        cache_key = hashlib.sha256(f"{schema.__name__}:{scrubbed}".encode("utf-8")).hexdigest()
        with self._lock:
            cached = self._cache.get(cache_key)
            if cached is not None:
                self._cache.move_to_end(cache_key)
                return schema.model_validate(cached.model_dump())

        candidates = [c for c in self._configs if c.enabled]
        if self._pinned_provider:
            candidates = [c for c in self._configs if c.name.lower() == self._pinned_provider]
            if not candidates:
                raise LLMError(f"Pinned provider '{self._pinned_provider}' not found in providers.yaml")

        errors: list[str] = []
        for cfg in candidates:
            instance = self._instances.get(cfg.name)
            if instance is None:
                continue

            if not self._pinned_provider:
                # Skip providers with empty API keys unless explicitly injected for tests
                key = getattr(instance, "api_key", None)
                if key == "":
                    continue

            allowed, skip_reason = self._can_call_provider(cfg)
            if not allowed:
                errors.append(f"{cfg.name}:{skip_reason}")
                continue

            model_name = (
                self._pinned_model
                if self._pinned_provider == cfg.name.lower() and self._pinned_model
                else cfg.model
            )
            t0 = time.perf_counter()
            try:
                result = instance.generate_json(
                    scrubbed,
                    schema,
                    timeout=min(timeout, cfg.timeout_seconds),
                )
                latency_ms = (time.perf_counter() - t0) * 1000.0
                self._mark_success(cfg.name)
                self.last_used_provider = cfg.name
                self.last_used_model = model_name
                self._record_call(
                    provider=cfg.name,
                    model=model_name,
                    latency_ms=latency_ms,
                    outcome="ok",
                )
                with self._lock:
                    self._cache[cache_key] = result
                    self._cache.move_to_end(cache_key)
                    while len(self._cache) > self._cache_max_entries:
                        self._cache.popitem(last=False)
                return result
            except LLMError as exc:
                latency_ms = (time.perf_counter() - t0) * 1000.0
                outcome = _classify_outcome(exc)
                self._mark_failure(cfg.name)
                self._record_call(
                    provider=cfg.name,
                    model=model_name,
                    latency_ms=latency_ms,
                    outcome=outcome,
                    error_text=str(exc),
                )
                errors.append(f"{cfg.name}:{outcome}")
                if self._pinned_provider:
                    raise

        raise LLMError(f"All LLM providers failed or skipped: {', '.join(errors) or 'none_configured'}")

    def get_health_snapshot(self) -> list[dict[str, Any]]:
        """Return safe per-provider status for Admin UI (never includes API keys)."""
        today = self._today_str()
        now = self._clock()
        items: list[dict[str, Any]] = []
        for cfg in self._configs:
            inst = self._instances.get(cfg.name)
            has_key = bool(getattr(inst, "api_key", "")) if inst is not None else False
            used_today = self._get_daily_count(cfg.name)
            failures_today = self._mem_daily_failures.get((cfg.name, today), 0)
            if self._session_factory is not None:
                with self._session_factory() as db:
                    row = db.execute(
                        select(LLMDailyUsage).where(
                            LLMDailyUsage.provider == cfg.name,
                            LLMDailyUsage.usage_date == today,
                        )
                    ).scalar_one_or_none()
                    if row is not None:
                        used_today = int(row.request_count)
                        failures_today = int(row.failure_count)
            cooldown_rem = max(0.0, self._cooldown_until.get(cfg.name, 0.0) - now)
            items.append(
                {
                    "name": cfg.name,
                    "model": cfg.model,
                    "priority": cfg.priority,
                    "enabled": cfg.enabled,
                    "external_synthetic_only": cfg.external_synthetic_only,
                    "has_api_key": has_key,
                    "rpm_limit": cfg.rpm,
                    "rpd_limit": cfg.rpd,
                    "requests_used_today": used_today,
                    "recent_failures": failures_today,
                    "circuit_open": cooldown_rem > 0,
                    "cooldown_remaining_seconds": round(cooldown_rem, 1),
                }
            )
        return items
