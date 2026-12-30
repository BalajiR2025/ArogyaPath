"""Application configuration loaded from environment variables and .env."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    groq_api_key: str = ""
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
    facility_districts: list[str] = Field(
        default_factory=lambda: [
            "Chennai",
            "Tiruvallur",
            "Kancheepuram",
            "Chengalpattu",
            "Ranipet",
            "Vellore",
            "Tirupathur",
            "Tiruvannamalai",
            "Villupuram",
            "Kallakurichi",
            "Cuddalore",
            "Krishnagiri",
            "Dharmapuri",
            "Salem",
            "Namakkal",
            "Erode",
            "Tiruppur",
            "Coimbatore",
            "Nilgiris",
            "Perambalur",
        ]
    )
    overpass_url: str = "https://overpass-api.de/api/interpreter"
    collector_user_agent: str = "ArogyaPathResearch/0.1 (non-commercial research prototype)"

    schemes_embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    schemes_index_dir: str = "app/schemes/index_data"
    schemes_similarity_threshold: float = 0.42
    schemes_helpline: str = "104 (Tamil Nadu Health Helpline) / 1800-425-3993 (CMCHIS)"

    reminder_scheduler_enabled: bool = False
    reminder_poll_seconds: int = 60
    twilio_enabled: bool = False
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    public_app_url: str = "http://localhost:5173"
    allow_draft_rules: bool = False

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
