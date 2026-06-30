from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://payments:payments@localhost:5432/payments"
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"

    api_key: str = "local-dev-api-key"

    outbox_poll_interval: float = 1.0
    outbox_batch_size: int = 50

    processing_min_seconds: float = 2.0
    processing_max_seconds: float = 5.0
    failure_rate: float = 0.1

    webhook_timeout: float = 10.0
    max_attempts: int = 3
    retry_base_delay: float = 2.0


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
