from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central application configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "DataPilot AI"
    APP_ENV: str = "development"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    LLM_PROVIDER: str = "gemini"
    LLM_MODEL: str = "gemini-3.8-flash"
    LLM_FALLBACK_MODEL: str = "gemini-3.5-flash-lite"
    LLM_MAX_CONCURRENCY: int = Field(default=5, ge=1, le=16)
    LLM_MAX_OUTPUT_TOKENS: int = Field(default=4096, ge=1)
    LLM_RETRY_ATTEMPTS: int = Field(default=4, ge=1, le=10)
    LLM_REQUEST_TIMEOUT_MS: int = Field(default=30000, ge=1000, le=300000)
    GEMINI_API_KEY: SecretStr | None = None
    DATABASE_URL: SecretStr

    @field_validator("LLM_PROVIDER")
    @classmethod
    def validate_llm_provider(cls, value: str) -> str:
        provider = value.strip().lower()

        if provider != "gemini":
            raise ValueError("Currently, only the Gemini provider is supported.")

        return provider

    @field_validator("LLM_MODEL")
    @classmethod
    def validate_llm_model(cls, value: str) -> str:
        model = value.strip()

        if not model:
            raise ValueError("LLM_MODEL cannot be empty.")

        return model

    @field_validator("LLM_FALLBACK_MODEL")
    @classmethod
    def validate_llm_fallback_model(cls, value: str) -> str:
        model = value.strip()

        if not model:
            raise ValueError("LLM_FALLBACK_MODEL cannot be empty.")

        return model

    @field_validator("GEMINI_API_KEY", mode="before")
    @classmethod
    def validate_gemini_api_key(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None

        return value.strip()


settings = Settings()
