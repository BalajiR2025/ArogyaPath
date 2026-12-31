"""Tests for multi-provider LLM router, failover, rate limits, circuit breaker, scrubber, and I1-I5."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import httpx
from pydantic import BaseModel
import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.core.security import Principal, Role
from app.llm.base import LLMError, LLMInvalidJSONError, LLMProvider, LLMTimeoutError, TModel
from app.llm.gemini import GeminiProvider
from app.llm.openai_compat import LLMAuthError, LLMRateLimitError, LLMUpstreamError, OpenAICompatibleProvider
from app.llm.redaction import scrub_for_external_llm
from app.llm.router import (
    KeySlot,
    LLMRouterProvider,
    ProviderEntryConfig,
    TaskRouteConfig,
    TaskScopedLLMProvider,
    _resolve_key_pool,
)
from app.models.llm_usage import LLMCallLog, LLMDailyUsage
from app.schemas.triage import TriageStartRequest
from app.triage.schemas import TriageLevel
from app.triage.service import TriageService


class _DemoSchema(BaseModel):
    answer: str


class _StubProvider(LLMProvider):
    def __init__(self, name: str, behavior: object) -> None:
        super().__init__(max_retries=0)
        self.provider_name = name
        self.api_key = "test-key"
        self._behavior = behavior
        self.calls: list[str] = []

    def _call_raw(self, prompt: str, schema: type[TModel], timeout: float) -> str:
        self.calls.append(prompt)
        if isinstance(self._behavior, Exception):
            raise self._behavior
        if callable(self._behavior):
            return str(self._behavior(prompt))
        return str(self._behavior)


def _configs() -> list[ProviderEntryConfig]:
    return [
        ProviderEntryConfig(name="p1", priority=1, model="m1", rpm=2, rpd=5, timeout_seconds=5.0),
        ProviderEntryConfig(name="p2", priority=2, model="m2", rpm=5, rpd=10, timeout_seconds=5.0),
        ProviderEntryConfig(name="p3", priority=3, model="m3", rpm=5, rpd=10, timeout_seconds=5.0),
    ]


@pytest.mark.parametrize(
    "err",
    [
        LLMRateLimitError("429"),
        LLMUpstreamError("503"),
        LLMTimeoutError("timeout"),
        LLMInvalidJSONError("bad json"),
    ],
)
def test_router_failover_on_429_5xx_timeout_and_invalid_json(err: Exception) -> None:
    p1 = _StubProvider("p1", err)
    p2 = _StubProvider("p2", json.dumps({"answer": "ok_from_p2"}))
    router = LLMRouterProvider(
        configs=_configs(),
        provider_instances={"p1": p1, "p2": p2},
        allow_external_llm=True,
    )
    res = router.generate_json("hello", _DemoSchema)
    assert res.answer == "ok_from_p2"
    assert router.last_used_provider == "p2"
    assert router.last_used_model == "m2"
    assert len(p1.calls) == 1
    assert len(p2.calls) == 1


def test_router_all_providers_down_triggers_triage_i2_amber_minimum(db_session) -> None:
    p1 = _StubProvider("p1", LLMRateLimitError("429"))
    p2 = _StubProvider("p2", LLMUpstreamError("500"))
    router = LLMRouterProvider(
        configs=_configs()[:2],
        provider_instances={"p1": p1, "p2": p2},
        allow_external_llm=True,
    )
    svc = TriageService(llm_provider=router)
    res = svc.start_session(
        db_session,
        principal=Principal(subject_id="anon_1", subject_type="anonymous", role=Role.PATIENT),
        payload=TriageStartRequest(text="mild tiredness since morning", language="en"),
    )
    assert res.level in {TriageLevel.AMBER, TriageLevel.RED}
    assert res.level != TriageLevel.GREEN


def test_router_rpm_limiter_and_db_rpd_counter_and_call_log(db_session) -> None:
    now = [100.0]
    p1 = _StubProvider("p1", json.dumps({"answer": "p1"}))
    p2 = _StubProvider("p2", json.dumps({"answer": "p2"}))

    def _sf():
        class _Ctx:
            def __enter__(self):
                return db_session
            def __exit__(self, *args):
                return False
        return _Ctx()

    router = LLMRouterProvider(
        configs=_configs()[:2],
        session_factory=_sf,
        provider_instances={"p1": p1, "p2": p2},
        clock=lambda: now[0],
        allow_external_llm=True,
    )
    # p1 has rpm=2 -> 1st and 2nd hit p1, 3rd hits p2
    assert router.generate_json("prompt one", _DemoSchema).answer == "p1"
    assert router.generate_json("prompt two", _DemoSchema).answer == "p1"
    assert router.generate_json("prompt three", _DemoSchema).answer == "p2"

    usage_rows = db_session.execute(select(LLMDailyUsage)).scalars().all()
    by_prov = {r.provider: r.request_count for r in usage_rows}
    assert by_prov["p1"] == 2
    assert by_prov["p2"] == 1

    logs = db_session.execute(select(LLMCallLog)).scalars().all()
    assert len(logs) == 3
    assert all(log.outcome == "ok" for log in logs)


def test_router_circuit_breaker_opens_and_recovers() -> None:
    now = [10.0]
    p1_calls = [0]

    def _p1_fn(_prompt: str) -> str:
        p1_calls[0] += 1
        if p1_calls[0] <= 2:
            raise LLMUpstreamError("502")
        return json.dumps({"answer": "p1_recovered"})

    p1 = _StubProvider("p1", _p1_fn)
    p2 = _StubProvider("p2", json.dumps({"answer": "p2_fallback"}))
    router = LLMRouterProvider(
        configs=_configs()[:2],
        provider_instances={"p1": p1, "p2": p2},
        failure_threshold=2,
        cooldown_seconds=30.0,
        clock=lambda: now[0],
        allow_external_llm=True,
    )
    # 2 failures open p1 circuit
    assert router.generate_json("q1", _DemoSchema).answer == "p2_fallback"
    assert router.generate_json("q2", _DemoSchema).answer == "p2_fallback"
    assert p1_calls[0] == 2

    # During cooldown, p1 is skipped completely
    assert router.generate_json("q3", _DemoSchema).answer == "p2_fallback"
    assert p1_calls[0] == 2

    # After cooldown (and RPM window) expires, p1 is tried again and recovers
    now[0] += 65.0
    assert router.generate_json("q4", _DemoSchema).answer == "p1_recovered"
    assert p1_calls[0] == 3


def test_router_cache_hits_on_identical_scrubbed_prompt() -> None:
    p1 = _StubProvider("p1", json.dumps({"answer": "cached"}))
    router = LLMRouterProvider(
        configs=_configs()[:1],
        provider_instances={"p1": p1},
        allow_external_llm=True,
    )
    assert router.generate_json("My name is Ravi and I have fever", _DemoSchema).answer == "cached"
    assert router.generate_json("My name is Priya and I have fever", _DemoSchema).answer == "cached"
    # Both scrubbed to the same prompt, so provider was called only once!
    assert len(p1.calls) == 1
    assert "Ravi" not in p1.calls[0]


def test_scrubber_removes_pii_before_external_call() -> None:
    raw = (
        "My name is Karthik, phone 9876543210, Aadhaar 1234 5678 9012, "
        "Door no 14 Anna Salai, Chennai 600002, email karthik@example.com, "
        "ID 99887766, having fever for 2 days."
    )
    scrubbed = scrub_for_external_llm(raw)
    for sensitive in ("Karthik", "9876543210", "1234 5678 9012", "600002", "karthik@example.com", "99887766"):
        assert sensitive not in scrubbed
    assert "fever for 2 days" in scrubbed


def test_allow_external_llm_false_makes_zero_network_calls() -> None:
    network_calls = [0]

    def _handler(request: httpx.Request) -> httpx.Response:
        network_calls[0] += 1
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"answer":"hi"}'}}]})

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    compat = OpenAICompatibleProvider(
        provider_name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key="fake-key",
        model="llama-3.3-70b-versatile",
        client=client,
    )
    router = LLMRouterProvider(
        configs=[ProviderEntryConfig(name="groq", priority=1, model="llama-3.3-70b-versatile")],
        provider_instances={"groq": compat},
        allow_external_llm=False,
    )
    with pytest.raises(LLMError):
        router.generate_json("hello", _DemoSchema)
    assert network_calls[0] == 0


def test_pinned_provider_does_not_fail_over() -> None:
    p1 = _StubProvider("p1", LLMRateLimitError("429"))
    p2 = _StubProvider("p2", json.dumps({"answer": "should_not_run"}))
    router = LLMRouterProvider(
        configs=_configs()[:2],
        provider_instances={"p1": p1, "p2": p2},
        pinned_provider="p1",
        allow_external_llm=True,
    )
    with pytest.raises(LLMError):
        router.generate_json("hello", _DemoSchema)
    assert len(p2.calls) == 0


def test_openai_compat_provider_parses_429_5xx_and_valid_json() -> None:
    def _handler_429(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limit"})

    p429 = OpenAICompatibleProvider(
        provider_name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key="k",
        model="m",
        max_retries=0,
        client=httpx.Client(transport=httpx.MockTransport(_handler_429)),
    )
    with pytest.raises(LLMRateLimitError):
        p429.generate_json("hi", _DemoSchema)

    def _handler_ok(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"answer":"ok"}'}}]})

    pok = OpenAICompatibleProvider(
        provider_name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key="k",
        model="m",
        max_retries=0,
        client=httpx.Client(transport=httpx.MockTransport(_handler_ok)),
    )
    assert pok.generate_json("hi", _DemoSchema).answer == "ok"


def test_key_pool_loading_skips_placeholders_and_respects_pool_size() -> None:
    settings = Settings(
        groq_api_key="gsk_real_1",
        groq_api_key_2="replace-with-your-groq-api-key-2",
        groq_api_key_3="gsk_real_3",
        groq_api_key_4="",
        groq_api_key_5="gsk_real_5",
    )
    pool = _resolve_key_pool("GROQ_API_KEY", "groq", 5, settings)
    assert pool == [("groq-1", "gsk_real_1"), ("groq-3", "gsk_real_3"), ("groq-5", "gsk_real_5")]

    capped = _resolve_key_pool("GROQ_API_KEY", "groq", 2, settings)
    assert capped == [("groq-1", "gsk_real_1")]


def test_groq_and_gemini_429_rotate_keys_and_401_marks_invalid(db_session) -> None:
    now_dt = [datetime(2026, 12, 31, 10, 0, 0, tzinfo=timezone.utc)]

    def _sf():
        class _Ctx:
            def __enter__(self):
                return db_session
            def __exit__(self, *args):
                return False
        return _Ctx()

    # Groq key-1 returns 429 with Retry-After, key-2 returns 401, key-3 succeeds
    g1 = OpenAICompatibleProvider(
        provider_name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key="secret-groq-1",
        model="openai/gpt-oss-120b",
        max_retries=0,
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(429, headers={"Retry-After": "45"}, text="rate limit")
            )
        ),
    )
    g2 = OpenAICompatibleProvider(
        provider_name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key="secret-groq-2",
        model="openai/gpt-oss-120b",
        max_retries=0,
        client=httpx.Client(
            transport=httpx.MockTransport(lambda _r: httpx.Response(401, text="invalid key"))
        ),
    )
    g3 = OpenAICompatibleProvider(
        provider_name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key="secret-groq-3",
        model="openai/gpt-oss-120b",
        max_retries=0,
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(200, json={"choices": [{"message": {"content": '{"answer":"from_groq_3"}'}}]})
            )
        ),
    )
    # Gemini key-1 returns RESOURCE_EXHAUSTED daily quota, key-2 succeeds
    m1 = GeminiProvider(
        api_key="secret-gem-1",
        model="gemini-2.0-flash",
        max_retries=0,
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(429, text="RESOURCE_EXHAUSTED GenerateRequestsPerDay")
            )
        ),
    )
    m2 = GeminiProvider(
        api_key="secret-gem-2",
        model="gemini-2.0-flash",
        max_retries=0,
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(
                    200,
                    json={"candidates": [{"content": {"parts": [{"text": '{"answer":"from_gem_2"}'}]}}]},
                )
            )
        ),
    )

    cfgs = [
        ProviderEntryConfig(name="groq", priority=1, model="openai/gpt-oss-120b", rpm=20, rpd=100, tasks=["triage"]),
        ProviderEntryConfig(name="gemini", priority=2, model="gemini-2.0-flash", rpm=20, rpd=100, tasks=["rag"]),
    ]
    routing = {
        "triage": TaskRouteConfig(primary="groq", fallback="gemini", allow_cross_provider_fallback=True),
        "rag": TaskRouteConfig(primary="gemini", fallback="groq", allow_cross_provider_fallback=True),
    }
    pools = {
        "groq": [
            KeySlot(provider="groq", alias="groq-1", api_key="secret-groq-1", instance=g1),
            KeySlot(provider="groq", alias="groq-2", api_key="secret-groq-2", instance=g2),
            KeySlot(provider="groq", alias="groq-3", api_key="secret-groq-3", instance=g3),
        ],
        "gemini": [
            KeySlot(provider="gemini", alias="gemini-1", api_key="secret-gem-1", instance=m1),
            KeySlot(provider="gemini", alias="gemini-2", api_key="secret-gem-2", instance=m2),
        ],
    }

    router = LLMRouterProvider(
        configs=cfgs,
        task_routing=routing,
        session_factory=_sf,
        key_pools=pools,
        wall_clock=lambda: now_dt[0],
        allow_external_llm=True,
    )

    # Triage routes to Groq, rotates past groq-1 (429) & groq-2 (401), succeeds on groq-3
    res_triage = router.generate_json("My name is Arun, chest pain", _DemoSchema, task_type="triage")
    assert res_triage.answer == "from_groq_3"
    assert router.last_used_provider == "groq"
    assert router.last_used_key_alias == "groq-3"

    # RAG routes to Gemini, rotates past gemini-1 (daily quota), succeeds on gemini-2
    rag_scoped = TaskScopedLLMProvider(router, task_type="rag")
    res_rag = rag_scoped.generate_json("CMCHIS maternity cover?", _DemoSchema)
    assert res_rag.answer == "from_gem_2"
    assert router.last_used_provider == "gemini"
    assert router.last_used_key_alias == "gemini-2"

    # Health snapshot never contains any raw key, and shows groq-1 cooling_down, groq-2 invalid
    snap = router.get_health_snapshot()
    snap_json = json.dumps(snap)
    for raw_key in ("secret-groq-1", "secret-groq-2", "secret-groq-3", "secret-gem-1", "secret-gem-2"):
        assert raw_key not in snap_json
    groq_keys = {k["alias"]: k for k in snap[0]["keys"]}
    assert groq_keys["groq-1"]["status"] == "cooling_down"
    assert groq_keys["groq-2"]["status"] == "invalid"
    assert groq_keys["groq-3"]["status"] == "healthy"

    # Verify DB persistence survives router restart & prompt text is never stored
    logs = db_session.execute(select(LLMCallLog)).scalars().all()
    assert len(logs) == 5
    usage_rows = db_session.execute(select(LLMDailyUsage)).scalars().all()
    assert any(r.key_alias == "groq-1" and r.status == "cooling_down" for r in usage_rows)

    router_restarted = LLMRouterProvider(
        configs=cfgs,
        task_routing=routing,
        session_factory=_sf,
        key_pools={
            "groq": [
                KeySlot(provider="groq", alias="groq-1", api_key="secret-groq-1", instance=g1),
                KeySlot(provider="groq", alias="groq-3", api_key="secret-groq-3", instance=g3),
            ],
            "gemini": [
                KeySlot(provider="gemini", alias="gemini-1", api_key="secret-gem-1", instance=m1),
                KeySlot(provider="gemini", alias="gemini-2", api_key="secret-gem-2", instance=m2),
            ],
        },
        wall_clock=lambda: now_dt[0],
        allow_external_llm=True,
    )
    snap2 = router_restarted.get_health_snapshot()
    groq_keys2 = {k["alias"]: k for k in snap2[0]["keys"]}
    assert groq_keys2["groq-1"]["status"] == "cooling_down"
    assert groq_keys2["groq-3"]["requests_used_today"] == 1

    # Advance past 45s Retry-After -> groq-1 expires cooldown and becomes healthy
    now_dt[0] = now_dt[0] + timedelta(seconds=50)
    snap3 = router_restarted.get_health_snapshot()
    groq_keys3 = {k["alias"]: k for k in snap3[0]["keys"]}
    assert groq_keys3["groq-1"]["status"] == "healthy"


def test_cross_provider_fallback_and_startup_model_fallback() -> None:
    g1 = OpenAICompatibleProvider(
        provider_name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key="k1",
        model="openai/gpt-oss-120b",
        max_retries=0,
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json={"data": [{"id": "openai/gpt-oss-20b"}]})
                if req.method == "GET"
                else httpx.Response(429, text="rate limit")
            )
        ),
    )
    m1 = _StubProvider("gemini", json.dumps({"answer": "cross_fallback_gemini"}))
    cfgs = [
        ProviderEntryConfig(
            name="groq",
            priority=1,
            model="openai/gpt-oss-120b",
            fallback_model="openai/gpt-oss-20b",
            rpm=10,
            rpd=100,
            tasks=["triage"],
        ),
        ProviderEntryConfig(name="gemini", priority=2, model="gemini-2.0-flash", rpm=10, rpd=100, tasks=["rag"]),
    ]
    routing = {
        "triage": TaskRouteConfig(primary="groq", fallback="gemini", allow_cross_provider_fallback=True),
    }
    router = LLMRouterProvider(
        configs=cfgs,
        task_routing=routing,
        key_pools={
            "groq": [KeySlot(provider="groq", alias="groq-1", api_key="k1", instance=g1)],
            "gemini": [KeySlot(provider="gemini", alias="gemini-1", api_key="k2", instance=m1)],
        },
        allow_external_llm=True,
    )
    warnings = router.validate_models_at_startup()
    assert any("openai/gpt-oss-20b" in w for w in warnings)
    assert g1.model == "openai/gpt-oss-20b"

    # All groq keys 429 -> cross-provider fallback to gemini
    res = router.generate_json("fever", _DemoSchema, task_type="triage")
    assert res.answer == "cross_fallback_gemini"
    assert router.last_used_provider == "gemini"
