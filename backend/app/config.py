"""Backend configuration, validated when the app imports settings."""

from pathlib import Path
from typing import Annotated

from pydantic import AnyHttpUrl, Field, PositiveInt, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    supabase_url: str
    supabase_anon_key: str
    supabase_service_role_key: str
    database_url: str

    google_ai_studio_api_key: SecretStr
    google_chat_model: str = "gemini-2.5-flash"
    openai_api_key: str
    openai_embedding_model: str = "text-embedding-3-small"
    openai_embedding_dimensions: PositiveInt = 1536

    retrieval_candidate_limit: PositiveInt = 30
    retrieval_result_limit: PositiveInt = 10
    retrieval_rrf_k: PositiveInt = 60
    retrieval_neighbor_count: int = Field(default=1, ge=0)

    allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"], min_length=1
    )

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


settings: Settings = Settings()
