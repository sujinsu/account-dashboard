from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "InsightFlow API"
    APP_VERSION: str = "0.1.0"
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/insightflow"
    REDIS_URL: str = "redis://localhost:6379/0"
    OLLAMA_BASE_URL: str = "http://ollama:11434"
    OLLAMA_SUMMARY_MODEL: str = "mistral"
    OLLAMA_EMBED_MODEL: str = "nomic-embed-text"
    OLLAMA_EMBED_MAX_CHARS: int = 6000
    EXTRACT_TIMEOUT_SECONDS: int = 120
    SUMMARIZE_TIMEOUT_SECONDS: int = 1200
    EMBED_TIMEOUT_SECONDS: int = 300
    SUMMARY_OUTPUT_LANG: str = "ko"
    ARTICLE_EMBEDDING_DIMENSION: int = 768

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True)


settings = Settings()
