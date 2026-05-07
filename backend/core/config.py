from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    postgres_dsn: str
    redis_url: str = "redis://redis:6379/0"
    rag_url: str = "http://rag:8000"
    request_timeout: float = 180.0
    ingest_api_key: str = "dev-key"

    worker_webhook_url: str = "http://vector-sync-worker:8083/wake-up"
    
    # Максимальное количество последних сообщений, передаваемых в контекст
    max_history_messages: int = 10  

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()