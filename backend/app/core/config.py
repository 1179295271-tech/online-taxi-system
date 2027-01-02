from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_env: Literal["development", "test", "production"] = "development"
    eta_model_manifest: Path | None = None
    eta_model_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    experiment_registry: Path | None = None
    database_url: str = "sqlite:///./ride.local.db"
    session_minutes: int = Field(default=30, ge=1, le=1440)
    private_file_root: Path = Path(__file__).resolve().parents[3] / ".private-files"
    test_payment_db: Path = Path(__file__).resolve().parents[3] / ".private-files" / "test-payment.db"
    trip_share_key: SecretStr | None = None
    identity_document_key: SecretStr | None = None
    amap_web_service_key: SecretStr | None = None
    experience_passenger_id: int | None = Field(default=None, gt=0)
    experience_driver_account_id: int | None = Field(default=None, gt=0)
    pickup_radius_m: int = Field(default=5000, ge=500, le=30000)
    web_origin: str = "http://localhost:5173"
    internal_events_token: SecretStr | None = None
    internal_events_port: int = Field(default=8000, ge=1, le=65535)
    login_window_seconds: int = Field(default=60, ge=1, le=3600)
    login_failure_window_seconds: int = Field(default=120, ge=1, le=3600)
    login_cooldown_seconds: int = Field(default=60, ge=1, le=3600)
    login_phone_limit: int = Field(default=5, ge=1)
    login_source_limit: int = Field(default=120, ge=1)
    sms_provider: Literal["test", "yunpian"] = "test"
    yunpian_api_key: SecretStr | None = None
    sms_register_template: str = ""
    sms_change_phone_template: str = ""
    sms_timeout_seconds: float = Field(default=5, gt=0, le=15)


settings = Settings()
