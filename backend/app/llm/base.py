"""LLMProvider abstract interface, JSON validation, timeout, and single-retry logic."""

from abc import ABC, abstractmethod
import json
import re
from typing import TypeVar

from pydantic import BaseModel, ValidationError

TModel = TypeVar("TModel", bound=BaseModel)

DEFAULT_TIMEOUT_SECONDS = 6.0
DEFAULT_TEMPERATURE = 0.0
DEFAULT_MAX_RETRIES = 1

CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


class LLMError(RuntimeError):
    """Base error for any LLM provider failure."""


class LLMTimeoutError(LLMError):
    """Raised when an LLM request exceeds its hard timeout."""


class LLMInvalidJSONError(LLMError):
    """Raised when an LLM returns malformed JSON or violates the output schema."""


def parse_and_validate_json(raw_text: str, schema: type[TModel]) -> TModel:
    """Parse raw text as JSON and validate against a Pydantic v2 schema."""
    cleaned = raw_text.strip()
    fence_match = CODE_FENCE_RE.match(cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise LLMInvalidJSONError(f"Malformed JSON from LLM: {exc.msg}") from exc

    try:
        return schema.model_validate(parsed)
    except ValidationError as exc:
        raise LLMInvalidJSONError(f"LLM JSON failed schema validation: {exc}") from exc


class LLMProvider(ABC):
    """Abstract base interface for structured JSON generation providers."""

    provider_name: str = "base"

    def __init__(
        self,
        *,
        temperature: float = DEFAULT_TEMPERATURE,
        max_retries: int = DEFAULT_MAX_RETRIES,
    ) -> None:
        self.temperature = temperature
        self.max_retries = max_retries

    @abstractmethod
    def _call_raw(self, prompt: str, schema: type[TModel], timeout: float) -> str:
        """Execute one raw LLM call and return response text within timeout seconds."""

    def generate_json(
        self,
        prompt: str,
        schema: type[TModel],
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> TModel:
        """Generate schema-validated JSON with temperature 0, hard timeout, and one retry."""
        last_error: Exception | None = None
        current_prompt = prompt

        for attempt in range(self.max_retries + 1):
            try:
                raw_text = self._call_raw(current_prompt, schema, timeout)
                return parse_and_validate_json(raw_text, schema)
            except LLMInvalidJSONError as exc:
                last_error = exc
                if attempt < self.max_retries:
                    current_prompt = (
                        f"{prompt}\n\n"
                        "SYSTEM CORRECTION: Your previous output was invalid JSON or did not match the required schema. "
                        "Return ONLY a single valid JSON object matching the schema."
                    )
                    continue
                raise
            except LLMTimeoutError:
                raise
            except LLMError as exc:
                last_error = exc
                if attempt < self.max_retries:
                    continue
                raise

        raise LLMError(f"LLM generation failed: {last_error}")
