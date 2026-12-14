from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://atlas:atlas_local@localhost:5432/atlas"
    environment: str = "development"
    web_origin: str = "http://localhost:3000"
    encryption_key: str = ""
    mail_dir: Path = Path("var/mail")
    session_hours: int = 12
    live_trading_enabled: bool = False
    market_ingest: bool = False
    autonomous_signals: bool = False
    research_worker: bool = False
    research_interval_minutes: int = Field(default=60, ge=1)
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_daily_usd: Decimal = Decimal("2")
    llm_input_usd_per_million: Decimal = Field(default=Decimal("2"), ge=0)
    llm_output_usd_per_million: Decimal = Field(default=Decimal("6"), ge=0)
    llm_timeout_seconds: int = Field(default=300, ge=1)
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    exchange_id: str = "binance"
    order_ttl_seconds: int = Field(default=300, ge=1)
    paper_poll_seconds: int = Field(default=5, ge=0)
    reconcile_interval_seconds: int = Field(default=60, ge=0)

    @model_validator(mode="after")
    def validate_runtime(self):
        if not self.encryption_key:
            raise ValueError("ENCRYPTION_KEY must contain a Fernet key")
        if self.environment not in {"development", "test"}:
            raise ValueError("This foundation is not approved for production")
        return self


@lru_cache
def settings() -> Settings:
    return Settings()
