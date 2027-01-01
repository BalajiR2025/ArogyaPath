"""Multi-provider LLM router with per-key pools, rotation, DB cooldowns, and per-task routing."""

from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import logging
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
from app.llm.openai_compat import (
    LLMAuthError,
    LLMRateLimitError,
    LLMUpstreamError,
    OpenAICompatibleProvider,
)
from app.llm.redaction import scrub_for_external_llm
from app.models.llm_usage import LLMCallLog, LLMDailyUsage

logger = logging.getLogger("arogyapath.llm.router")
DEFAULT_PROVIDERS_YAML = Path(__file__).resolve().parent / "providers.yaml"


class TaskRouteConfig(BaseModel):
    """Per-task provider routing preferences."""

    primary: str
    fallback: str | None = None
    allow_cross_provider_fallback: bool = True


class ProviderEntryConfig(BaseModel):
    """Configuration for a single LLM provider in providers.yaml."""

    name: str
    kind: Literal["gemini", "openai_compat", "ollama"] = "openai_compat"
    priority: int = 10
    model: str
    fallback_model: str | None = None
    base_url: str = ""
    api_key_env: str = ""
    pool_size: int = Field(default=5, ge=1, le=5)
    rpm: int = Field(default=10, ge=1)
    rpd: int = Field(default=100, ge=1)
    timeout_seconds: float = Field(default=6.0, gt=0.1)
    json_mode: bool = True
    enabled: bool = True
    external_synthetic_only: bool = True
    tasks: list[str] = Field(default_factory=list)


class ProvidersConfigFile(BaseModel):
    """Top-level schema for providers.yaml."""

    task_routing: dict[str, TaskRouteConfig] = Field(default_factory=dict)
    providers: list[ProviderEntryConfig] = Field(default_factory=list)


@dataclass
class KeySlot:
    """Single API key entry in a provider's key pool (alias only, never logged)."""

    provider: str
    alias: str
    api_key: str
    instance: LLMProvider
    status: Literal["healthy", "cooling_down", "invalid"] = "healthy"
    cooldown_until: datetime | None = None


def load_providers_file(path: Path | str | None = None) -> ProvidersConfigFile:
    """Load full providers.yaml including task_routing and providers list."""
    target = Path(path) if path else DEFAULT_PROVIDERS_YAML
    if not target.exists():
        return ProvidersConfigFile()
    raw = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    parsed = ProvidersConfigFile.model_validate(raw)
    parsed.providers = sorted(parsed.providers, key=lambda p: (p.priority, p.name))
    return parsed


def load_providers_config(path: Path | str | None = None) -> list[ProviderEntryConfig]:
    """Load provider entries sorted by priority."""
    return load_providers_file(path).providers


def _is_placeholder_key(val: str) -> bool:
    low = val.strip().lower()
    if not low:
        return True
    return low.startswith("replace-with-") or low.startswith("your-") or "placeholder" in low


def _resolve_key_pool(
    base_env: str,
    provider_name: str,
    pool_size: int,
    settings: Settings | None,
) -> list[tuple[str, str]]:
    """Load 1..pool_size valid non-placeholder keys with safe aliases (e.g. groq-1)."""
    if not base_env:
        return []
    keys: list[tuple[str, str]] = []
    for idx in range(1, max(1, min(pool_size, 5)) + 1):
        env_name = base_env if idx == 1 else f"{base_env}_{idx}"
        val = ""
        if settings is not None and hasattr(settings, env_name.lower()):
            candidate = getattr(settings, env_name.lower())
            if isinstance(candidate, str):
                val = candidate
        if not val:
            val = os.environ.get(env_name, "")
        val = val.strip()
        if not _is_placeholder_key(val):
            keys.append((f"{provider_name.lower()}-{idx}", val))
    return keys


def _classify_outcome(exc: Exception) -> str:
    if isinstance(exc, LLMTimeoutError):
        return "timeout"
    if isinstance(exc, LLMInvalidJSONError):
        return "invalid_json"
    if isinstance(exc, LLMAuthError):
        return "auth_invalid"
    if isinstance(exc, LLMRateLimitError) or "429" in str(exc):
        return "rate_limited"
    if isinstance(exc, LLMUpstreamError) or "50" in str(exc):
        return "http_5xx"
    return "error"


def _next_daily_reset_utc(now: datetime) -> datetime:
    tomorrow = (now.astimezone(timezone.utc) + timedelta(days=1)).date()
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, 0, 5, 0, tzinfo=timezone.utc)


class LLMRouterProvider(LLMProvider):
    """Routes structured JSON calls across providers & key pools with DB persistence."""

    provider_name = "router"

    def __init__(
        self,
        *,
        configs: list[ProviderEntryConfig],
        task_routing: dict[str, TaskRouteConfig] | None = None,
        settings: Settings | None = None,
        session_factory: sessionmaker[Session] | None = None,
        provider_instances: dict[str, LLMProvider] | None = None,
        key_pools: dict[str, list[KeySlot]] | None = None,
        allow_external_llm: bool | None = None,
        allow_cross_provider_fallback: bool | None = None,
        pinned_provider: str = "",
        pinned_model: str = "",
        key_cooldown_seconds: float | None = None,
        failure_threshold: int = 3,
        cooldown_seconds: float = 60.0,
        cache_max_entries: int = 512,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        temperature: float = DEFAULT_TEMPERATURE,
        max_retries: int = DEFAULT_MAX_RETRIES,
    ) -> None:
        super().__init__(temperature=temperature, max_retries=max_retries)
        self._configs = sorted(configs, key=lambda c: (c.priority, c.name))
        self._config_by_name = {c.name.lower(): c for c in self._configs}
        self._task_routing = task_routing or {}
        self._settings = settings
        self._session_factory = session_factory
        self._allow_external_llm = (
            allow_external_llm
            if allow_external_llm is not None
            else (settings.allow_external_llm if settings is not None else True)
        )
        self._allow_cross_provider_fallback = (
            allow_cross_provider_fallback
            if allow_cross_provider_fallback is not None
            else (settings.llm_cross_provider_fallback if settings is not None else True)
        )
        self._pinned_provider = pinned_provider.strip().lower()
        self._pinned_model = pinned_model.strip()
        self._key_cooldown_seconds = float(
            key_cooldown_seconds
            if key_cooldown_seconds is not None
            else (settings.llm_key_cooldown_seconds if settings is not None else 60)
        )
        self._failure_threshold = max(1, failure_threshold)
        self._cooldown_seconds = max(1.0, cooldown_seconds)
        self._cache_max_entries = max(1, cache_max_entries)
        self._clock = clock
        self._wall_clock = wall_clock
        self._lock = threading.Lock()

        self._rpm_windows: dict[str, deque[float]] = {c.name: deque() for c in self._configs}
        self._consecutive_failures: dict[str, int] = {c.name: 0 for c in self._configs}
        self._cooldown_until: dict[str, float] = {}
        self._mem_daily_counts: dict[tuple[str, str, str], int] = {}
        self._mem_daily_failures: dict[tuple[str, str, str], int] = {}
        self._rr_cursor: dict[str, int] = {c.name: 0 for c in self._configs}
        self._cache: OrderedDict[str, BaseModel] = OrderedDict()

        self.last_used_provider: str | None = None
        self.last_used_key_alias: str | None = None
        self.last_used_model: str | None = None
        self.startup_warnings: list[str] = []

        self._pools: dict[str, list[KeySlot]] = {c.name: [] for c in self._configs}
        if key_pools:
            for pname, slots in key_pools.items():
                self._pools[pname] = list(slots)
        elif provider_instances:
            for pname, inst in provider_instances.items():
                self._pools[pname] = [
                    KeySlot(
                        provider=pname,
                        alias=f"{pname}-1",
                        api_key=getattr(inst, "api_key", "test-key"),
                        instance=inst,
                    )
                ]
        else:
            max_pool = settings.llm_key_pool_size if settings is not None else 5
            for cfg in self._configs:
                effective_pool = min(cfg.pool_size, max_pool)
                model_name = self._effective_model_name(cfg)
                for alias, api_key in _resolve_key_pool(
                    cfg.api_key_env, cfg.name, effective_pool, settings
                ):
                    inst = self._build_instance(cfg, api_key=api_key, model_name=model_name, temperature=temperature)
                    if inst is not None:
                        self._pools[cfg.name].append(
                            KeySlot(provider=cfg.name, alias=alias, api_key=api_key, instance=inst)
                        )

        self._load_persisted_key_states()

    def _effective_model_name(self, cfg: ProviderEntryConfig) -> str:
        if self._pinned_provider == cfg.name.lower() and self._pinned_model:
            return self._pinned_model
        if cfg.name.lower() == "gemini" and self._settings is not None and self._settings.gemini_model:
            return self._settings.gemini_model
        return cfg.model

    @staticmethod
    def _build_instance(
        cfg: ProviderEntryConfig,
        *,
        api_key: str,
        model_name: str,
        temperature: float,
    ) -> LLMProvider | None:
        if cfg.kind == "gemini":
            return GeminiProvider(
                api_key=api_key,
                model=model_name,
                base_url=cfg.base_url or "https://generativelanguage.googleapis.com/v1beta",
                temperature=temperature,
                max_retries=0,
            )
        if cfg.kind == "openai_compat":
            return OpenAICompatibleProvider(
                provider_name=cfg.name,
                base_url=cfg.base_url,
                api_key=api_key,
                model=model_name,
                json_mode=cfg.json_mode,
                temperature=temperature,
                max_retries=0,
            )
        return None

    def _today_str(self) -> str:
        return self._wall_clock().astimezone(timezone.utc).strftime("%Y-%m-%d")

    def _load_persisted_key_states(self) -> None:
        """Restore today's per-key cooldowns and counts from DB after a restart."""
        if self._session_factory is None:
            return
        today = self._today_str()
        now = self._wall_clock()
        try:
            with self._session_factory() as db:
                rows = db.execute(
                    select(LLMDailyUsage).where(LLMDailyUsage.usage_date == today)
                ).scalars().all()
                by_key = {(r.provider, r.key_alias): r for r in rows}
                for pname, slots in self._pools.items():
                    for slot in slots:
                        row = by_key.get((pname, slot.alias))
                        if row is None:
                            continue
                        self._mem_daily_counts[(pname, slot.alias, today)] = int(row.request_count)
                        self._mem_daily_failures[(pname, slot.alias, today)] = int(row.failure_count)
                        if row.status == "cooling_down" and row.cooldown_until is not None:
                            cu = (
                                row.cooldown_until.replace(tzinfo=timezone.utc)
                                if row.cooldown_until.tzinfo is None
                                else row.cooldown_until.astimezone(timezone.utc)
                            )
                            if cu > now:
                                slot.status = "cooling_down"
                                slot.cooldown_until = cu
        except Exception:
            # Tables may not exist yet on a fresh database (migrations run at
            # container start; tests create tables after app construction).
            # Start with empty in-memory state rather than crashing startup.
            logger.warning("llm_usage_state_load_failed: starting with empty key state", exc_info=True)

    def validate_models_at_startup(self) -> list[str]:
        """Check configured models against provider /models endpoints; fall back if missing."""
        warnings: list[str] = []
        if not self._allow_external_llm:
            return warnings
        for cfg in self._configs:
            if not cfg.enabled:
                continue
            slots = self._pools.get(cfg.name, [])
            if not slots:
                continue
            first = slots[0].instance
            list_fn = getattr(first, "list_models", None)
            if not callable(list_fn):
                continue
            target_model = self._effective_model_name(cfg)
            try:
                available = set(list_fn(timeout=5.0))
            except Exception as exc:
                msg = f"Startup model check skipped for {cfg.name}: {exc.__class__.__name__}"
                logger.warning(msg)
                warnings.append(msg)
                continue
            if available and target_model not in available:
                if cfg.fallback_model and cfg.fallback_model in available:
                    msg = (
                        f"Configured model '{target_model}' missing from {cfg.name} /models; "
                        f"falling back to '{cfg.fallback_model}'."
                    )
                    logger.warning(msg)
                    warnings.append(msg)
                    cfg.model = cfg.fallback_model
                    for s in slots:
                        if hasattr(s.instance, "model"):
                            setattr(s.instance, "model", cfg.fallback_model)
                else:
                    msg = f"Configured model '{target_model}' not listed in {cfg.name} /models."
                    logger.warning(msg)
                    warnings.append(msg)
        self.startup_warnings = warnings
        return warnings

    def _get_key_daily_count(self, provider: str, key_alias: str) -> int:
        today = self._today_str()
        if self._session_factory is not None:
            with self._session_factory() as db:
                row = db.execute(
                    select(LLMDailyUsage).where(
                        LLMDailyUsage.provider == provider,
                        LLMDailyUsage.key_alias == key_alias,
                        LLMDailyUsage.usage_date == today,
                    )
                ).scalar_one_or_none()
                return int(row.request_count) if row is not None else 0
        return self._mem_daily_counts.get((provider, key_alias, today), 0)

    def _get_provider_daily_count(self, provider: str) -> int:
        slots = self._pools.get(provider, [])
        if not slots:
            return 0
        return sum(self._get_key_daily_count(provider, s.alias) for s in slots)

    def _record_call(
        self,
        *,
        provider: str,
        key_alias: str,
        model: str,
        latency_ms: float,
        outcome: str,
        key_status: str = "healthy",
        cooldown_until: datetime | None = None,
        error_text: str | None = None,
    ) -> None:
        today = self._today_str()
        is_failure = outcome != "ok"
        mem_key = (provider, key_alias, today)
        self._mem_daily_counts[mem_key] = self._mem_daily_counts.get(mem_key, 0) + 1
        if is_failure:
            self._mem_daily_failures[mem_key] = self._mem_daily_failures.get(mem_key, 0) + 1

        if self._session_factory is None:
            return

        with self._session_factory() as db:
            row = db.execute(
                select(LLMDailyUsage).where(
                    LLMDailyUsage.provider == provider,
                    LLMDailyUsage.key_alias == key_alias,
                    LLMDailyUsage.usage_date == today,
                )
            ).scalar_one_or_none()
            if row is None:
                row = LLMDailyUsage(
                    provider=provider,
                    key_alias=key_alias,
                    usage_date=today,
                    request_count=1,
                    failure_count=1 if is_failure else 0,
                    status=key_status,
                    cooldown_until=cooldown_until,
                    last_error=(error_text[:250] if error_text else None),
                )
                db.add(row)
            else:
                row.request_count += 1
                if is_failure:
                    row.failure_count += 1
                    row.last_error = error_text[:250] if error_text else row.last_error
                row.status = key_status
                row.cooldown_until = cooldown_until
                row.updated_at = self._wall_clock()

            db.add(
                LLMCallLog(
                    provider=provider,
                    key_alias=key_alias,
                    model=model,
                    latency_ms=round(latency_ms, 2),
                    outcome=outcome,
                )
            )
            db.commit()

    def _select_healthy_keys(self, provider: str) -> list[KeySlot]:
        """Return healthy keys ordered by least-used-today then round-robin."""
        now = self._wall_clock()
        slots = self._pools.get(provider, [])
        healthy: list[tuple[int, int, KeySlot]] = []
        with self._lock:
            n = len(slots)
            cursor = self._rr_cursor.get(provider, 0)
            for offset in range(n):
                idx = (cursor + offset) % n
                slot = slots[idx]
                if slot.status == "invalid":
                    continue
                if slot.status == "cooling_down":
                    if slot.cooldown_until is not None and now < slot.cooldown_until:
                        continue
                    slot.status = "healthy"
                    slot.cooldown_until = None
                used = self._get_key_daily_count(provider, slot.alias)
                healthy.append((used, offset, slot))
            if n:
                self._rr_cursor[provider] = (cursor + 1) % n
        healthy.sort(key=lambda item: (item[0], item[1]))
        return [item[2] for item in healthy]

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

        if self._get_provider_daily_count(cfg.name) >= cfg.rpd:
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

    def _ordered_candidates(self, task_type: str) -> list[ProviderEntryConfig]:
        if self._pinned_provider:
            matched = [c for c in self._configs if c.name.lower() == self._pinned_provider]
            if not matched:
                raise LLMError(f"Pinned provider '{self._pinned_provider}' not found in providers.yaml")
            return matched

        enabled = [c for c in self._configs if c.enabled]
        route = self._task_routing.get(task_type)
        if route is None:
            return enabled

        ordered: list[ProviderEntryConfig] = []
        seen: set[str] = set()
        primary = self._config_by_name.get(route.primary.lower())
        if primary and primary.enabled:
            ordered.append(primary)
            seen.add(primary.name.lower())

        allow_cross = self._allow_cross_provider_fallback and route.allow_cross_provider_fallback
        if allow_cross:
            if route.fallback:
                fb = self._config_by_name.get(route.fallback.lower())
                if fb and fb.enabled and fb.name.lower() not in seen:
                    ordered.append(fb)
                    seen.add(fb.name.lower())
            for cfg in enabled:
                if cfg.name.lower() not in seen:
                    ordered.append(cfg)
                    seen.add(cfg.name.lower())
        return ordered

    def _call_raw(self, prompt: str, schema: type[TModel], timeout: float) -> str:
        raise NotImplementedError("Use generate_json on LLMRouterProvider")

    def generate_json(
        self,
        prompt: str,
        schema: type[TModel],
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        *,
        task_type: str = "triage",
    ) -> TModel:
        """Scrub prompt, check cache & kill-switch, and route across provider key pools."""
        scrubbed = scrub_for_external_llm(prompt)

        if not self._allow_external_llm:
            self._record_call(
                provider="external_blocked",
                key_alias="none",
                model="none",
                latency_ms=0.0,
                outcome="blocked_external",
                error_text="ALLOW_EXTERNAL_LLM=false",
            )
            raise LLMError("External LLM calls are disabled (ALLOW_EXTERNAL_LLM=false)")

        cache_key = hashlib.sha256(
            f"{task_type}:{schema.__name__}:{scrubbed}".encode("utf-8")
        ).hexdigest()
        with self._lock:
            cached = self._cache.get(cache_key)
            if cached is not None:
                self._cache.move_to_end(cache_key)
                return schema.model_validate(cached.model_dump())

        candidates = self._ordered_candidates(task_type)
        errors: list[str] = []

        for cfg in candidates:
            healthy_slots = self._select_healthy_keys(cfg.name)
            if not healthy_slots:
                errors.append(f"{cfg.name}:no_healthy_keys")
                continue

            allowed, skip_reason = self._can_call_provider(cfg)
            if not allowed:
                errors.append(f"{cfg.name}:{skip_reason}")
                continue

            model_name = self._effective_model_name(cfg)
            for slot in healthy_slots:
                if not slot.api_key:
                    continue
                t0 = time.perf_counter()
                try:
                    result = slot.instance.generate_json(
                        scrubbed,
                        schema,
                        timeout=min(timeout, cfg.timeout_seconds),
                    )
                    latency_ms = (time.perf_counter() - t0) * 1000.0
                    slot.status = "healthy"
                    slot.cooldown_until = None
                    self._mark_success(cfg.name)
                    self.last_used_provider = cfg.name
                    self.last_used_key_alias = slot.alias
                    self.last_used_model = model_name
                    self._record_call(
                        provider=cfg.name,
                        key_alias=slot.alias,
                        model=model_name,
                        latency_ms=latency_ms,
                        outcome="ok",
                        key_status="healthy",
                    )
                    with self._lock:
                        self._cache[cache_key] = result
                        self._cache.move_to_end(cache_key)
                        while len(self._cache) > self._cache_max_entries:
                            self._cache.popitem(last=False)
                    return result
                except LLMAuthError as exc:
                    latency_ms = (time.perf_counter() - t0) * 1000.0
                    slot.status = "invalid"
                    slot.cooldown_until = None
                    self._record_call(
                        provider=cfg.name,
                        key_alias=slot.alias,
                        model=model_name,
                        latency_ms=latency_ms,
                        outcome="auth_invalid",
                        key_status="invalid",
                        error_text=str(exc),
                    )
                    errors.append(f"{slot.alias}:auth_invalid")
                    continue
                except LLMRateLimitError as exc:
                    latency_ms = (time.perf_counter() - t0) * 1000.0
                    now = self._wall_clock()
                    if exc.is_daily_quota:
                        cd_until = _next_daily_reset_utc(now)
                    else:
                        wait_s = exc.retry_after_seconds or self._key_cooldown_seconds
                        cd_until = now + timedelta(seconds=wait_s)
                    slot.status = "cooling_down"
                    slot.cooldown_until = cd_until
                    self._record_call(
                        provider=cfg.name,
                        key_alias=slot.alias,
                        model=model_name,
                        latency_ms=latency_ms,
                        outcome="rate_limited",
                        key_status="cooling_down",
                        cooldown_until=cd_until,
                        error_text=str(exc),
                    )
                    errors.append(f"{slot.alias}:rate_limited")
                    # Immediately rotate to the next healthy key in the same provider pool
                    continue
                except LLMError as exc:
                    latency_ms = (time.perf_counter() - t0) * 1000.0
                    outcome = _classify_outcome(exc)
                    self._mark_failure(cfg.name)
                    self._record_call(
                        provider=cfg.name,
                        key_alias=slot.alias,
                        model=model_name,
                        latency_ms=latency_ms,
                        outcome=outcome,
                        key_status=slot.status,
                        error_text=str(exc),
                    )
                    errors.append(f"{slot.alias}:{outcome}")
                    if self._pinned_provider:
                        raise
                    break

            if self._pinned_provider and errors:
                raise LLMError(f"Pinned provider '{self._pinned_provider}' failed: {', '.join(errors)}")

        raise LLMError(f"All LLM providers failed or skipped: {', '.join(errors) or 'none_configured'}")

    def get_health_snapshot(self) -> list[dict[str, Any]]:
        """Return safe per-provider & per-key-alias status for Admin UI (never includes API keys)."""
        today = self._today_str()
        now = self._wall_clock()
        mono_now = self._clock()
        items: list[dict[str, Any]] = []
        for cfg in self._configs:
            slots = self._pools.get(cfg.name, [])
            key_rows: list[dict[str, Any]] = []
            used_total = 0
            fail_total = 0

            db_map: dict[str, LLMDailyUsage] = {}
            if self._session_factory is not None:
                with self._session_factory() as db:
                    rows = db.execute(
                        select(LLMDailyUsage).where(
                            LLMDailyUsage.provider == cfg.name,
                            LLMDailyUsage.usage_date == today,
                        )
                    ).scalars().all()
                    db_map = {r.key_alias: r for r in rows}

            for slot in slots:
                db_row = db_map.get(slot.alias)
                used = int(db_row.request_count) if db_row else self._mem_daily_counts.get((cfg.name, slot.alias, today), 0)
                fails = int(db_row.failure_count) if db_row else self._mem_daily_failures.get((cfg.name, slot.alias, today), 0)
                status_val = slot.status
                cd_until = slot.cooldown_until
                if status_val == "cooling_down" and cd_until is not None and now >= cd_until:
                    status_val = "healthy"
                    cd_until = None
                used_total += used
                fail_total += fails
                key_rows.append(
                    {
                        "alias": slot.alias,
                        "status": status_val,
                        "cooldown_until": cd_until.isoformat() if cd_until else None,
                        "requests_used_today": used,
                        "recent_failures": fails,
                    }
                )

            cooldown_rem = max(0.0, self._cooldown_until.get(cfg.name, 0.0) - mono_now)
            items.append(
                {
                    "name": cfg.name,
                    "model": self._effective_model_name(cfg),
                    "priority": cfg.priority,
                    "enabled": cfg.enabled,
                    "external_synthetic_only": cfg.external_synthetic_only,
                    "has_api_key": len(slots) > 0,
                    "tasks": list(cfg.tasks),
                    "rpm_limit": cfg.rpm,
                    "rpd_limit": cfg.rpd,
                    "requests_used_today": used_total,
                    "recent_failures": fail_total,
                    "circuit_open": cooldown_rem > 0,
                    "cooldown_remaining_seconds": round(cooldown_rem, 1),
                    "keys": key_rows,
                }
            )
        return items


class TaskScopedLLMProvider(LLMProvider):
    """Thin LLMProvider wrapper pinning task_type ('triage' or 'rag') on an LLMRouterProvider."""

    def __init__(self, inner: LLMProvider, *, task_type: str) -> None:
        super().__init__(temperature=inner.temperature, max_retries=inner.max_retries)
        self._inner = inner
        self._task_type = task_type
        self.provider_name = inner.provider_name

    def _call_raw(self, prompt: str, schema: type[TModel], timeout: float) -> str:
        return self._inner._call_raw(prompt, schema, timeout)

    def generate_json(
        self,
        prompt: str,
        schema: type[TModel],
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> TModel:
        if isinstance(self._inner, LLMRouterProvider):
            return self._inner.generate_json(prompt, schema, timeout=timeout, task_type=self._task_type)
        return self._inner.generate_json(prompt, schema, timeout=timeout)
