import pytest
from pydantic import ValidationError

from src.config import Settings
from src.db.database import connection_settings


def test_settings_secret_key_is_required(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_connection_settings_adapts_neon_url():
    url, connect_args = connection_settings(
        "postgresql://u:p@ep-x-pooler.aws.neon.tech/db?sslmode=require&channel_binding=require"
    )

    assert url.drivername == "postgresql+asyncpg"
    assert dict(url.query) == {}
    assert connect_args["ssl"] == "require"
    assert connect_args["statement_cache_size"] == 0
    assert connect_args["prepared_statement_cache_size"] == 0


def test_connection_settings_local_url_has_no_ssl():
    _, connect_args = connection_settings("postgresql+asyncpg://u:p@db:5432/app")

    assert "ssl" not in connect_args


def test_create_redis_accepts_tls_url():
    from src.providers.redis_client import create_redis

    client = create_redis("rediss://default:secret@example.upstash.io:6379")

    assert client.connection_pool.connection_class.__name__ == "SSLConnection"


@pytest.mark.parametrize(
    "environment, expected", [("local", "celery"), ("production", "qstash")]
)
def test_settings_job_queue_follows_the_environment(monkeypatch, environment, expected):
    monkeypatch.delenv("JOB_QUEUE", raising=False)
    monkeypatch.setenv("ENVIRONMENT", environment)

    assert Settings(_env_file=None).JOB_QUEUE == expected


def test_settings_production_refuses_celery(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("JOB_QUEUE", "celery")

    with pytest.raises(ValidationError, match="QStash"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    "missing",
    [
        "QSTASH_TOKEN",
        "QSTASH_CURRENT_SIGNING_KEY",
        "QSTASH_NEXT_SIGNING_KEY",
        "JOBS_BASE_URL",
    ],
)
def test_settings_qstash_needs_all_its_values(monkeypatch, missing):
    monkeypatch.setenv("JOB_QUEUE", "qstash")
    monkeypatch.setenv(missing, "")

    with pytest.raises(ValidationError, match=missing):
        Settings(_env_file=None)
