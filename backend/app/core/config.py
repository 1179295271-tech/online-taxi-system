from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///./ride.local.db"
    session_minutes: int = Field(default=30, ge=1, le=1440)
    private_file_root: Path = Path(__file__).resolve().parents[3] / ".private-files"
    test_payment_db: Path = Path(__file__).resolve().parents[3] / ".private-files" / "test-payment.db"
    identity_document_key: SecretStr | None = None
    web_origin: str = "http://localhost:5173"


settings = Settings()
