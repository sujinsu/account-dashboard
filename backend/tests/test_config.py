from app.core.config import Settings


def test_redis_connection_url_prefers_host_port_over_url_when_host_is_explicit() -> None:
    settings = Settings(
        _env_file=None,
        REDIS_HOST="redis",
        REDIS_PORT=6379,
        REDIS_DB=0,
        REDIS_URL="redis://localhost:6380/0",
    )
    assert settings.redis_connection_url == "redis://redis:6379/0"


def test_redis_connection_url_uses_url_when_host_port_are_defaults() -> None:
    settings = Settings(
        _env_file=None,
        REDIS_URL="redis://127.0.0.1:6390/1",
    )
    assert settings.redis_connection_url == "redis://127.0.0.1:6390/1"
