"""Tests for multi-provider LLM router, failover, rate limits, circuit breaker, scrubber, and I1-I5."""

from __future__ import annotations

import json
import httpx
from pydantic import BaseModel
import pytest
from sqlalchemy import select

from app.core.security import Principal, Role
from app.llm.base import LLMError, LLMInvalidJSONError, LLMProvider, LLMTimeoutError, TModel
from app.llm.openai_compat import LLMRateLimitError, LLMUpstreamError, OpenAICompatibleProvider
from app.llm.redaction import scrub_for_external_llm
from app.llm.router import LLMRouterProvider, ProviderEntryConfig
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
    with pytest.raises(LLMRateLimitError):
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
