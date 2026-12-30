"""Generic OpenAI-compatible LLM provider using httpx (no extra SDK disk footprint)."""

from __future__ import annotations

import httpx

from app.llm.base import (
    DEFAULT_MAX_RETRIES,
    DEFAULT_TEMPERATURE,
    LLMError,
    LLMProvider,
    LLMTimeoutError,
    TModel,
)


class LLMRateLimitError(LLMError):
    """Raised when a provider returns HTTP 429 or quota exhaustion."""


class LLMUpstreamError(LLMError):
    """Raised when a provider returns HTTP 5xx or transport failure."""


class OpenAICompatibleProvider(LLMProvider):
    """Generic OpenAI-compatible /chat/completions provider configured by base_url, api_key, model."""

    def __init__(
        self,
        *,
        provider_name: str,
        base_url: str,
        api_key: str,
        model: str,
        json_mode: bool = True,
        temperature: float = DEFAULT_TEMPERATURE,
        max_retries: int = DEFAULT_MAX_RETRIES,
        client: httpx.Client | None = None,
    ) -> None:
        super().__init__(temperature=temperature, max_retries=max_retries)
        self.provider_name = provider_name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.json_mode = json_mode
        self._client = client

    def _call_raw(self, prompt: str, schema: type[TModel], timeout: float) -> str:
        if not self.api_key:
            raise LLMError(f"{self.provider_name} API key is not configured")

        endpoint = f"{self.base_url}/chat/completions"
        schema_json = schema.model_json_schema()
        payload: dict[str, object] = {
            "model": self.model,
            "temperature": self.temperature,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Return ONLY a valid JSON object matching this JSON Schema. "
                        "Do not include markdown or commentary.\n"
                        f"Schema: {schema_json}"
                    ),
                },
                {"role": "user", "content": prompt},
            ],
        }
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            if self._client is not None:
                resp = self._client.post(endpoint, headers=headers, json=payload, timeout=timeout)
            else:
                with httpx.Client(timeout=timeout) as client:
                    resp = client.post(endpoint, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"{self.provider_name} timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise LLMUpstreamError(f"{self.provider_name} transport error: {exc}") from exc

        if resp.status_code == 429:
            raise LLMRateLimitError(f"{self.provider_name} returned 429 Too Many Requests")
        if resp.status_code >= 500:
            raise LLMUpstreamError(f"{self.provider_name} returned HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise LLMError(f"{self.provider_name} returned HTTP {resp.status_code}")

        try:
            data = resp.json()
            return str(data["choices"][0]["message"]["content"])
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected {self.provider_name} response structure: {exc}") from exc
