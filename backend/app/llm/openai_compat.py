"""Generic OpenAI-compatible LLM provider using httpx (no extra SDK disk footprint)."""

from __future__ import annotations

import re

import httpx

from app.llm.base import (
    DEFAULT_MAX_RETRIES,
    DEFAULT_TEMPERATURE,
    LLMError,
    LLMProvider,
    LLMTimeoutError,
    TModel,
)

_DURATION_PART_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(ms|s|m|h)", re.IGNORECASE)


def parse_retry_after_header(headers: httpx.Headers, body_text: str = "") -> tuple[float | None, bool]:
    """Parse Retry-After / x-ratelimit-reset-requests and detect daily quota exhaustion."""
    lower_body = body_text.lower()
    is_daily = any(
        tok in lower_body
        for tok in ("per day", "daily", "rpd", "tpd", "requests per day", "tokens per day")
    )

    raw_retry = headers.get("retry-after") or headers.get("x-ratelimit-reset-requests")
    if not raw_retry:
        return None, is_daily

    cleaned = raw_retry.strip()
    try:
        return max(1.0, float(cleaned)), is_daily
    except ValueError:
        pass

    total_sec = 0.0
    matched = False
    for val_str, unit in _DURATION_PART_RE.findall(cleaned):
        matched = True
        val = float(val_str)
        u = unit.lower()
        if u == "ms":
            total_sec += val / 1000.0
        elif u == "s":
            total_sec += val
        elif u == "m":
            total_sec += val * 60.0
        elif u == "h":
            total_sec += val * 3600.0
    return (max(1.0, total_sec) if matched else None), is_daily


class LLMRateLimitError(LLMError):
    """Raised when a provider returns HTTP 429 or quota exhaustion."""

    def __init__(
        self,
        message: str,
        *,
        retry_after_seconds: float | None = None,
        is_daily_quota: bool = False,
    ) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds
        self.is_daily_quota = is_daily_quota


class LLMAuthError(LLMError):
    """Raised when a provider returns HTTP 401 or 403 (invalid/unauthorized key)."""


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

    def list_models(self, timeout: float = 5.0) -> list[str]:
        """Fetch available model IDs from /models."""
        if not self.api_key:
            return []
        endpoint = f"{self.base_url}/models"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        if self._client is not None:
            resp = self._client.get(endpoint, headers=headers, timeout=timeout)
        else:
            with httpx.Client(timeout=timeout) as client:
                resp = client.get(endpoint, headers=headers)
        if resp.status_code >= 400:
            raise LLMError(f"{self.provider_name} /models returned HTTP {resp.status_code}")
        data = resp.json()
        return [str(item["id"]) for item in data.get("data", []) if isinstance(item, dict) and "id" in item]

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

        if resp.status_code in {401, 403}:
            raise LLMAuthError(f"{self.provider_name} returned HTTP {resp.status_code}")
        if resp.status_code == 429:
            retry_after, is_daily = parse_retry_after_header(resp.headers, resp.text)
            raise LLMRateLimitError(
                f"{self.provider_name} returned 429 Too Many Requests",
                retry_after_seconds=retry_after,
                is_daily_quota=is_daily,
            )
        if resp.status_code >= 500:
            raise LLMUpstreamError(f"{self.provider_name} returned HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise LLMError(f"{self.provider_name} returned HTTP {resp.status_code}")

        try:
            data = resp.json()
            return str(data["choices"][0]["message"]["content"])
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected {self.provider_name} response structure: {exc}") from exc
