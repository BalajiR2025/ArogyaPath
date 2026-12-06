"""Ollama local REST API implementation of LLMProvider."""

import httpx

from app.llm.base import DEFAULT_TEMPERATURE, LLMError, LLMProvider, LLMTimeoutError, TModel


class OllamaProvider(LLMProvider):
    """Calls Ollama /api/generate with temperature 0 and JSON output format."""

    provider_name = "ollama"

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:11434",
        model: str = "qwen2.5:3b",
        temperature: float = DEFAULT_TEMPERATURE,
        max_retries: int = 1,
    ) -> None:
        super().__init__(temperature=temperature, max_retries=max_retries)
        self.base_url = base_url.rstrip("/")
        self.model = model

    def _call_raw(self, prompt: str, schema: type[TModel], timeout: float) -> str:
        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model,
            "prompt": prompt,
            "format": "json",
            "stream": False,
            "options": {"temperature": self.temperature},
        }

        try:
            with httpx.Client(timeout=timeout) as client:
                response = client.post(url, json=payload)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"Ollama request timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama HTTP transport error: {exc.__class__.__name__}") from exc

        if response.status_code >= 400:
            raise LLMError(f"Ollama API returned HTTP {response.status_code}")

        try:
            data = response.json()
            text = data["response"]
        except (ValueError, KeyError, TypeError) as exc:
            raise LLMError("Unexpected Ollama response envelope") from exc

        if not isinstance(text, str):
            raise LLMError("Ollama response text missing")
        return text
