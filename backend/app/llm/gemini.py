"""Gemini REST API implementation of LLMProvider."""

import httpx

from app.llm.base import DEFAULT_TEMPERATURE, LLMError, LLMProvider, LLMTimeoutError, TModel
from app.llm.openai_compat import LLMAuthError, LLMRateLimitError, LLMUpstreamError, parse_retry_after_header


class GeminiProvider(LLMProvider):
    """Calls Gemini generateContent REST API with temperature 0 and JSON mode."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-2.0-flash",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        temperature: float = DEFAULT_TEMPERATURE,
        max_retries: int = 1,
        client: httpx.Client | None = None,
    ) -> None:
        super().__init__(temperature=temperature, max_retries=max_retries)
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._client = client

    def list_models(self, timeout: float = 5.0) -> list[str]:
        """Fetch available Gemini model IDs from /models."""
        if not self.api_key:
            return []
        url = f"{self.base_url}/models"
        headers = {"x-goog-api-key": self.api_key}
        if self._client is not None:
            resp = self._client.get(url, headers=headers, timeout=timeout)
        else:
            with httpx.Client(timeout=timeout) as client:
                resp = client.get(url, headers=headers)
        if resp.status_code >= 400:
            raise LLMError(f"Gemini /models returned HTTP {resp.status_code}")
        data = resp.json()
        models: list[str] = []
        for item in data.get("models", []):
            if isinstance(item, dict) and "name" in item:
                models.append(str(item["name"]).removeprefix("models/"))
        return models

    def _call_raw(self, prompt: str, schema: type[TModel], timeout: float) -> str:
        if not self.api_key:
            raise LLMError("GEMINI_API_KEY is not configured")

        url = f"{self.base_url}/models/{self.model}:generateContent"
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": self.temperature,
                "responseMimeType": "application/json",
            },
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

        try:
            if self._client is not None:
                response = self._client.post(url, json=payload, headers=headers, timeout=timeout)
            else:
                with httpx.Client(timeout=timeout) as client:
                    response = client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"Gemini request timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise LLMUpstreamError(f"Gemini HTTP transport error: {exc.__class__.__name__}") from exc

        if response.status_code in {401, 403}:
            raise LLMAuthError(f"Gemini API returned HTTP {response.status_code}")
        if response.status_code == 429 or "RESOURCE_EXHAUSTED" in response.text:
            retry_after, is_daily = parse_retry_after_header(response.headers, response.text)
            if "PerDay" in response.text or "GenerateRequestsPerDay" in response.text:
                is_daily = True
            raise LLMRateLimitError(
                f"Gemini API returned HTTP {response.status_code} (rate/quota limit)",
                retry_after_seconds=retry_after,
                is_daily_quota=is_daily,
            )
        if response.status_code >= 500:
            raise LLMUpstreamError(f"Gemini API returned HTTP {response.status_code}")
        if response.status_code >= 400:
            raise LLMError(f"Gemini API returned HTTP {response.status_code}")

        try:
            data = response.json()
            return str(data["candidates"][0]["content"]["parts"][0]["text"])
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError("Unexpected Gemini response envelope") from exc
