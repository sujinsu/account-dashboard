from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "InsightFlow API"
    APP_VERSION: str = "0.1.0"
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/insightflow"
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: str | None = None
    REDIS_URL: str | None = None
    OLLAMA_BASE_URL: str = "http://ollama:11434"
    OLLAMA_SUMMARY_MODEL: str = "mistral"
    OLLAMA_EMBED_MODEL: str = "nomic-embed-text"
    OLLAMA_EMBED_MAX_CHARS: int = 6000
    EXTRACT_TIMEOUT_SECONDS: int = 120
    SUMMARIZE_TIMEOUT_SECONDS: int = 1200
    EMBED_TIMEOUT_SECONDS: int = 300
    SUMMARY_LANG: str = "ko"
    SUMMARY_OUTPUT_LANG: str = "ko"
    ARTICLE_EMBEDDING_DIMENSION: int = 768

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True)

    @property
    def redis_connection_url(self) -> str:
        # Prefer host/port settings so container-to-container networking can force redis:6379.
        use_url_fallback = (
            self.REDIS_URL is not None
            and self.REDIS_HOST == "localhost"
            and self.REDIS_PORT == 6379
            and self.REDIS_DB == 0
            and self.REDIS_PASSWORD is None
        )
        if use_url_fallback:
            return self.REDIS_URL

        auth_part = ""
        if self.REDIS_PASSWORD:
            auth_part = f":{self.REDIS_PASSWORD}@"

        return f"redis://{auth_part}{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"


settings = Settings()
