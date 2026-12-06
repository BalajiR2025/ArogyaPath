"""Deterministic scriptable FakeProvider for testing timeouts, errors, and JSON."""

from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
import json
import time
from typing import Any

from pydantic import BaseModel

from app.llm.base import DEFAULT_TEMPERATURE, LLMError, LLMProvider, LLMTimeoutError, TModel


@dataclass(slots=True)
class FakeStep:
    """Single scripted response, delay, or exception for FakeProvider."""

    payload: str | dict[str, Any] | BaseModel | None = None
    delay_seconds: float = 0.0
    error: Exception | None = None


FakeStepInput = FakeStep | str | dict[str, Any] | BaseModel | Exception


class FakeProvider(LLMProvider):
    """Scriptable LLMProvider supporting delays, failures, and recorded prompts."""

    provider_name = "fake"

    def __init__(
        self,
        steps: Iterable[FakeStepInput] | None = None,
        *,
        default_factory: Callable[[str, type[BaseModel]], str | dict[str, Any] | BaseModel] | None = None,
        temperature: float = DEFAULT_TEMPERATURE,
        max_retries: int = 1,
    ) -> None:
        super().__init__(temperature=temperature, max_retries=max_retries)
        self._steps: deque[FakeStep] = deque(self._coerce(step) for step in (steps or []))
        self._default_factory = default_factory
        self.recorded_prompts: list[str] = []
        self.call_count: int = 0

    @staticmethod
    def _coerce(step: FakeStepInput) -> FakeStep:
        if isinstance(step, FakeStep):
            return step
        if isinstance(step, Exception):
            return FakeStep(error=step)
        return FakeStep(payload=step)

    def _call_raw(self, prompt: str, schema: type[TModel], timeout: float) -> str:
        self.recorded_prompts.append(prompt)
        self.call_count += 1

        if self._steps:
            step = self._steps.popleft()
        elif self._default_factory is not None:
            step = FakeStep(payload=self._default_factory(prompt, schema))
        else:
            raise LLMError("FakeProvider has no scripted responses left")

        if step.delay_seconds > timeout:
            # Enforce hard timeout without sleeping past timeout in tests.
            time.sleep(min(step.delay_seconds, 0.02))
            raise LLMTimeoutError(f"FakeProvider exceeded hard timeout of {timeout}s")
        if step.delay_seconds > 0:
            time.sleep(step.delay_seconds)

        if step.error is not None:
            raise step.error

        payload = step.payload
        if isinstance(payload, BaseModel):
            return payload.model_dump_json()
        if isinstance(payload, dict):
            return json.dumps(payload)
        if isinstance(payload, str):
            return payload
        raise LLMError("FakeStep has no payload or error")
