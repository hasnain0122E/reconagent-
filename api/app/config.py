"""Application settings (G-21: secrets only from env vars / api/.env)."""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = ""
    database_url_direct: str = ""
    test_database_url: str = ""

    jwt_secret: str = ""
    jwt_expire_minutes: int = 480
    cors_origins: str = "http://localhost:3000"

    llm_provider: str = "groq"
    llm_model_main: str = ""
    llm_model_small: str = ""
    groq_api_key: str = ""

    langsmith_api_key: str = ""
    langsmith_tracing: bool = False

    monthly_ai_budget_usd: float = 20

    smtp_host: str = ""
    smtp_port: int = 2525
    smtp_user: str = ""
    smtp_password: str = ""

    @field_validator("database_url", "database_url_direct", "test_database_url")
    @classmethod
    def _use_psycopg_driver(cls, v: str) -> str:
        """Neon gives postgresql://...; SQLAlchemy needs the psycopg 3 driver name."""
        for prefix in ("postgresql://", "postgres://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix) :]
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
