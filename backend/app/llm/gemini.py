"""Gemini REST API implementation of LLMProvider."""

import httpx

from app.llm.base import DEFAULT_TEMPERATURE, LLMError, LLMProvider, LLMTimeoutError, TModel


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
    ) -> None:
        super().__init__(temperature=temperature, max_retries=max_retries)
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")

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
            with httpx.Client(timeout=timeout) as client:
                response = client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"Gemini request timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Gemini HTTP transport error: {exc.__class__.__name__}") from exc

        if response.status_code >= 400:
            raise LLMError(f"Gemini API returned HTTP {response.status_code}")

        try:
            data = response.json()
            return str(data["candidates"][0]["content"]["parts"][0]["text"])
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError("Unexpected Gemini response envelope") from exc
