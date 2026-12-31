"""Application configuration loaded from environment variables and .env."""

from functools import lru_cache

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.facilities.districts import SERVICE_DISTRICTS_DEFAULT


class Settings(BaseSettings):
    """Runtime settings for the ArogyaPath backend.

    All secrets must be supplied via environment variables or a local `.env`
    file and never committed to source control.
    """

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ArogyaPath API"
    environment: str = "development"
    log_level: str = "INFO"

    database_url: str = "sqlite:///./arogyapath.db"

    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    anon_token_expire_minutes: int = 120
    user_token_expire_minutes: int = 480
    allow_password_login: bool = True
    google_client_id: str = ""
    bootstrap_admin_email: str = ""

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ]
    )

    llm_provider: str = "ollama"
    allow_external_llm: bool = True
    llm_key_pool_size: int = 5
    llm_key_cooldown_seconds: int = 60
    llm_cross_provider_fallback: bool = True
    gemini_api_key: str = ""
    gemini_api_key_2: str = ""
    gemini_api_key_3: str = ""
    gemini_api_key_4: str = ""
    gemini_api_key_5: str = ""
    gemini_model: str = "gemini-2.0-flash"
    groq_api_key: str = ""
    groq_api_key_2: str = ""
    groq_api_key_3: str = ""
    groq_api_key_4: str = ""
    groq_api_key_5: str = ""
    openrouter_api_key: str = ""
    mistral_api_key: str = ""
    cerebras_api_key: str = ""
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    llm_timeout_seconds: float = 6.0
    llm_max_retries: int = 1
    llm_providers_config: str = ""
    llm_pinned_provider: str = ""
    llm_pinned_model: str = ""

    facility_road_factor: float = 1.35
    facility_average_speed_kmph: float = 35.0
    osrm_url: str = ""
    facility_max_radius_km: float = 60.0
    facility_stale_days: int = 90
    service_districts: list[str] = Field(
        default_factory=lambda: list(SERVICE_DISTRICTS_DEFAULT)
    )
    collector_user_agent: str = "ArogyaPathResearch/0.1 (non-commercial research prototype)"
    nominatim_contact_email: str = "arogyapath-research@example.org"

    @property
    def facility_districts(self) -> list[str]:
        """Backwards-compatible alias for service_districts."""
        return self.service_districts

    schemes_embedding_model: str = "Xenova/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_backend: str = Field(
        default="onnx",
        validation_alias=AliasChoices("EMBEDDING_BACKEND", "SCHEMES_EMBEDDING_BACKEND"),
    )
    schemes_reranker_enabled: bool = True

    @property
    def schemes_embedding_backend(self) -> str:
        """Backwards-compatible alias for embedding_backend."""
        return self.embedding_backend
    schemes_index_dir: str = "app/schemes/index_data"
    schemes_similarity_threshold: float = 0.45
    schemes_helpline: str = "104 (Tamil Nadu Health Helpline) / 1800-425-3993 (CMCHIS)"

    reminder_scheduler_enabled: bool = False
    reminder_poll_seconds: int = 60
    twilio_enabled: bool = False
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    public_app_url: str = "http://localhost:5173"
    allow_draft_rules: bool | None = None

    @model_validator(mode="after")
    def _default_allow_draft_rules(self) -> "Settings":
        if self.allow_draft_rules is None:
            self.allow_draft_rules = self.environment.strip().lower() == "development"
        return self

    app_version: str = "0.1.0"
    rate_limit_enabled: bool = True
    rate_limit_requests_per_minute: int = 120
    rate_limit_auth_per_minute: int = 30
    max_request_bytes: int = 1_048_576
    max_upload_bytes: int = 10_485_760
    triage_retention_days: int = 30
    retention_purge_enabled: bool = False
    triage_max_questions: int = 8


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
