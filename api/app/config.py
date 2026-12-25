"""Application settings (G-21: secrets only from env vars / api/.env)."""

from decimal import Decimal
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

READONLY_ROLE = "reconagent_ro"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    database_url: str = ""
    database_url_direct: str = ""
    test_database_url: str = ""
    eval_database_url: str = ""
    # Password for the SELECT-only role reconagent_ro (G-13), used by migration 0003.
    reports_db_password: str = ""
    # The report tools' connection as reconagent_ro. Empty: DATABASE_URL with that role instead.
    reports_database_url: str = ""

    jwt_secret: str = ""
    jwt_expire_minutes: int = 480
    cors_origins: str = "http://localhost:3000"

    llm_provider: str = "groq"
    llm_model_main: str = "qwen/qwen3.8-27b"  # reads images
    llm_model_small: str = "openai/gpt-oss-20b"
    groq_api_key: str = ""

    langsmith_api_key: str = ""
    langsmith_tracing: bool = False

    # Default only: the `settings` table overrides it (services/settings.py).
    monthly_ai_budget_usd: Decimal = Decimal("20")

    smtp_host: str = ""
    smtp_port: int = 2525
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "Accounts Payable <ap@brightline.example>"

    @field_validator(
        "database_url",
        "database_url_direct",
        "test_database_url",
        "eval_database_url",
        "reports_database_url",
    )
    @classmethod
    def _use_psycopg_driver(cls, v: str) -> str:
        """Neon gives postgresql://...; SQLAlchemy needs the psycopg 3 driver name."""
        for prefix in ("postgresql://", "postgres://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix) :]
        return v

    @property
    def reports_url(self) -> str:
        """G-13: always the SELECT-only role, never the app's own login. Empty if unknown."""
        if self.reports_database_url:
            return self.reports_database_url
        if not (self.database_url and self.reports_db_password):
            return ""
        from sqlalchemy.engine import make_url

        url = make_url(self.database_url).set(
            username=READONLY_ROLE, password=self.reports_db_password
        )
        return url.render_as_string(hide_password=False)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
