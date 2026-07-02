import logging
import os
from typing import ClassVar

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _read_secret(key: str, default: str = "") -> str:
    """Read from _FILE env var (Docker secrets) or fall back to regular env var."""
    file_var = f"{key}_FILE"
    file_path = os.getenv(file_var)
    if file_path and os.path.isfile(file_path):
        with open(file_path) as f:
            return f.read().strip()
    return os.getenv(key, default)


class Settings(BaseSettings):
    APP_NAME: str = "IoT Dashboard API"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@postgres:5432/iot_users"
    DATABASE_POOL_SIZE: int = 5
    DATABASE_MAX_OVERFLOW: int = 10

    MONGODB_URL: str = "mongodb://mongodb:27017"
    MONGODB_DB_NAME: str = "IoT"
    MONGODB_MAX_POOL_SIZE: int = 10
    MONGODB_MIN_POOL_SIZE: int = 1

    MQTT_BROKER: str = "mosquitto"
    MQTT_PORT: int = 1883
    MQTT_USERNAME: str = "iot_device"
    MQTT_PASSWORD: str = "iot_pass"
    MQTT_TOPICS: list[str] = ["+/report/temperature", "+/report/humidity"]
    MQTT_TOPIC_SEND: str = ""
    MQTT_RECONNECT_DELAY: int = 5

    JWT_SECRET_KEY: str = "change-me-to-a-random-secret"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    CORS_ORIGINS: list[str] = []
    RATE_LIMIT_PER_MINUTE: int = 60
    METRICS_ENABLED: bool = True
    EXPORT_MAX_ROWS: int = 50000

    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "text"
    WS_HEARTBEAT_INTERVAL: int = 30

    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8"
    )

    @field_validator("JWT_SECRET_KEY", mode="before")
    @classmethod
    def resolve_jwt_secret(cls, v: str) -> str:
        resolved = _read_secret("JWT_SECRET_KEY", v)
        if resolved == "change-me-to-a-random-secret":
            logging.warning(
                "JWT_SECRET_KEY is set to the default value. "
                "Change it in .env or environment for production."
            )
        return resolved

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def resolve_database_url(cls, v: str) -> str:
        return _read_secret("DATABASE_URL", v)

    @field_validator("MQTT_PASSWORD", mode="before")
    @classmethod
    def resolve_mqtt_password(cls, v: str) -> str:
        return _read_secret("MQTT_PASSWORD", v)


settings = Settings()
