"""Factory for selecting the configured LLMProvider from Settings."""

from app.core.config import Settings
from app.llm.base import LLMProvider
from app.llm.fake import FakeProvider
from app.llm.gemini import GeminiProvider
from app.llm.ollama import OllamaProvider


def create_llm_provider(settings: Settings) -> LLMProvider | None:
    """Instantiate the configured LLMProvider, or None when LLM is switched off."""
    choice = settings.llm_provider.strip().lower()
    if choice in {"none", "off", "disabled", ""}:
        return None
    if choice == "gemini":
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            max_retries=settings.llm_max_retries,
        )
    if choice == "ollama":
        return OllamaProvider(
            base_url=settings.ollama_url,
            model=settings.ollama_model,
            max_retries=settings.llm_max_retries,
        )
    if choice == "fake":
        return FakeProvider(max_retries=settings.llm_max_retries)
    raise ValueError(f"Unsupported LLM_PROVIDER: {settings.llm_provider}")
