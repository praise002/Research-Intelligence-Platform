import pytest

from src.config import Settings


def test_settings_redis_url_reads_environment(monkeypatch: pytest.MonkeyPatch):
    """R-02: a ClassVar ignored the environment, so deployments could not set Redis."""
    monkeypatch.setenv("REDIS_URL", "rediss://cache.example.com:6379/0")

    assert Settings().REDIS_URL == "rediss://cache.example.com:6379/0"
