# From inzoddwetrust/primer-panel@a8e18fe: backend/tests/test_health_redis.py
"""The ``redis`` check of ``/health``: Redis is a check the stack cannot work
without (protocol 9.1), so a Redis that is down or silent is ``error`` and
the stack ``degraded`` -- in time, with 200."""

import time

from fastapi.testclient import TestClient

from app.core.redis import make_redis
from app.main import create_app
from tests.conftest import PROTOCOL_CHECK_TIMEOUT_S, client_for, settings_for


def test_redis_down_is_redis_error_and_degraded(
    client_redis_down: TestClient, client_at_head: TestClient
) -> None:
    """Pair: the same app with Redis up is ``ok``."""
    assert client_at_head.get("/health").json()["checks"]["redis"] == "ok"
    response = client_redis_down.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["checks"] == {"db": "ok", "schema": "ok", "redis": "error"}
    assert body["status"] == "degraded"
    ready = client_redis_down.get("/ready")
    assert (ready.status_code, ready.json()["failing"]) == (503, ["redis"])


def test_a_silent_redis_is_given_up_on_within_the_check(
    migrated_db: str, silent_redis_url: str
) -> None:
    for client in client_for(create_app(settings_for(migrated_db, silent_redis_url))):
        started = time.monotonic()
        body = client.get("/health").json()
        elapsed = time.monotonic() - started
        assert body["checks"]["redis"] == "error"
        assert body["checks"]["db"] == "ok"
        assert elapsed < PROTOCOL_CHECK_TIMEOUT_S + 1.5


def test_the_client_gives_up_by_itself() -> None:
    """The check has a limit of its own; a request has only the client's."""
    given = make_redis("redis://:p@h:6379/0").connection_pool.connection_kwargs
    assert given["socket_connect_timeout"] == PROTOCOL_CHECK_TIMEOUT_S
    assert given["socket_timeout"] == PROTOCOL_CHECK_TIMEOUT_S


def test_a_refused_password_is_redis_error(migrated_db: str, redis_url: str) -> None:
    """The suite's Redis has no password: one given to it is refused."""
    url = redis_url.replace("redis://", "redis://:invented-password-0003@", 1)
    assert url != redis_url
    for client in client_for(create_app(settings_for(migrated_db, url))):
        assert client.get("/health").json()["checks"]["redis"] == "error"
        assert client.get("/ready").json()["failing"] == ["redis"]


def test_both_stores_down_are_all_three_checks(
    unreachable_url: str, unreachable_redis_url: str
) -> None:
    settings = settings_for(unreachable_url, unreachable_redis_url)
    for client in client_for(create_app(settings)):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "degraded"
        ready = client.get("/ready")
        assert ready.status_code == 503
        assert ready.json()["failing"] == ["db", "redis", "schema"]
