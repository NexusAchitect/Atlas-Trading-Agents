from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://atlas:atlas_local@localhost:5432/atlas"
    environment: str = "development"
    web_origin: str = "http://localhost:3000"
    encryption_key: str = ""
    mail_dir: Path = Path("var/mail")
    session_hours: int = 12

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
