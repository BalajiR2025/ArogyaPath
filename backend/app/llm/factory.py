"""Factory for selecting the configured LLMProvider from Settings."""

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.llm.base import LLMProvider
from app.llm.fake import FakeProvider
from app.llm.gemini import GeminiProvider
from app.llm.ollama import OllamaProvider
from app.llm.router import LLMRouterProvider, load_providers_file


def create_llm_provider(
    settings: Settings,
    *,
    session_factory: sessionmaker[Session] | None = None,
) -> LLMProvider | None:
    """Instantiate the configured LLMProvider, or None when LLM is switched off."""
    choice = settings.llm_provider.strip().lower()
    if choice in {"none", "off", "disabled", ""}:
        return None
    if choice == "router":
        if not settings.allow_external_llm:
            return None
        cfg_file = load_providers_file(settings.llm_providers_config or None)
        router = LLMRouterProvider(
            configs=cfg_file.providers,
            task_routing=cfg_file.task_routing,
            settings=settings,
            session_factory=session_factory,
            allow_external_llm=settings.allow_external_llm,
            allow_cross_provider_fallback=settings.llm_cross_provider_fallback,
            pinned_provider=settings.llm_pinned_provider,
            pinned_model=settings.llm_pinned_model,
            key_cooldown_seconds=settings.llm_key_cooldown_seconds,
            max_retries=settings.llm_max_retries,
        )
        router.validate_models_at_startup()
        return router
    if choice == "gemini":
        if not settings.allow_external_llm:
            return None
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
