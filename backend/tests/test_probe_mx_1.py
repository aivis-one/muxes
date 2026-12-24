"""Probes of MX-1: the frame of the product. The names in the tree and the
compose file are probed in ``probes/`` (``test_names.py``, ``test_compose.py``)."""

import logging
import shutil
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient

from app.core.database import ALEMBIC_INI
from app.main import create_app
from tests.conftest import (
    STORAGE_ENV,
    alembic_config,
    client_for,
    execute,
    query_scalar,
    settings_for,
)
from tests.failing import FAILING_MESSAGE, FAILING_PATH, create_failing_app
from tests.relay import relay_to
from tests.singletons import AREA, BACKEND, findings, selftest

TABLES = (
    "SELECT string_agg(table_name, ',' ORDER BY table_name) "
    "FROM information_schema.tables WHERE table_schema = 'public'"
)


def test_probe_MX_1_health_of_a_whole_stack(client_at_head: TestClient) -> None:
    body = client_at_head.get("/health").json()
    assert body["service"] == "muxes"
    assert body["status"] == "ok"
    assert body["checks"] == {"db": "ok", "schema": "ok", "redis": "ok"}
    assert body["seams"] == {"provides": [], "requires_satisfied": True}


def test_probe_MX_1_redis_falls_and_rises(migrated_db: str, redis_url: str) -> None:
    """One application, never restarted: down, up, down again, up again."""
    with relay_to(redis_url) as relay:
        for client in client_for(create_app(settings_for(migrated_db, relay.url))):
            for _ in range(2):
                health = client.get("/health")
                assert health.status_code == 200
                assert health.json()["status"] == "degraded"
                assert health.json()["checks"] == {
                    "db": "ok",
                    "schema": "ok",
                    "redis": "error",
                }
                ready = client.get("/ready")
                assert ready.status_code == 503
                assert ready.json()["failing"] == ["redis"]

                relay.up()
                assert client.get("/health").json()["status"] == "ok"
                assert client.get("/ready").status_code == 200
                relay.down()


def test_probe_MX_1_errors_are_of_one_form(
    migrated_db: str,
    redis_url: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unknown path and a failure inside; the failure is one line of the log."""
    values = {
        "EDITION": "core",
        "PRIMER_RELEASE": "v0.0.0-test",
        "PRIMER_COMMIT": "0" * 40,
        "DATABASE_URL": migrated_db,
        "REDIS_URL": redis_url,
        **STORAGE_ENV,
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    for client in client_for(create_failing_app()):
        unknown = client.get("/no/such/path")
        assert unknown.status_code == 404
        assert unknown.json() == {
            "error": {"class": "not_found", "message": "Not found"}
        }
        caplog.clear()
        failed = client.get(FAILING_PATH)
        assert failed.status_code == 500
        assert failed.json() == {
            "error": {"class": "internal", "message": "Internal server error"}
        }
        assert FAILING_MESSAGE not in failed.text
        records = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert [r.__dict__.get("event") for r in records] == ["request.failed"]


def test_probe_MX_1_migrations_go_up_down_and_up(clean_db: str) -> None:
    """One head; no table but alembic's; a table that is not ours keeps its rows."""
    script = ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))
    assert script.get_heads() == ["0001"]
    command.upgrade(alembic_config(), "head")
    assert query_scalar(clean_db, TABLES) == "alembic_version"
    execute(
        clean_db,
        "CREATE TABLE of_another (id integer)",
        "INSERT INTO of_another VALUES (1), (2)",
    )
    version = "SELECT string_agg(version_num, ',') FROM alembic_version"
    command.downgrade(alembic_config(), "-1")
    assert query_scalar(clean_db, version) is None
    command.upgrade(alembic_config(), "head")
    assert query_scalar(clean_db, version) == "0001"
    assert query_scalar(clean_db, TABLES) == "alembic_version,of_another"
    assert query_scalar(clean_db, "SELECT count(*) FROM of_another") == 2


@pytest.mark.parametrize(
    ("planted", "found"),
    [
        ("_engine = create_async_engine('x')", "create_async_engine() at import time"),
        ("_parties: dict[str, int] = {}", "empty container at import time"),
    ],
    ids=["engine", "container"],
)
def test_probe_MX_1_no_state_at_module_level(
    planted: str, found: str, tmp_path: Path
) -> None:
    """The tree has none; the same scan of a copy with one planted finds it."""
    clean, modules = findings(BACKEND)
    assert clean == []
    assert modules > len(AREA)
    for part in AREA:
        shutil.copytree(BACKEND / part, tmp_path / part)
    file = tmp_path / "app" / "core" / "database.py"
    text = file.read_text(encoding="utf-8") + f"\n{planted}\n"
    file.write_text(text, encoding="utf-8")
    line = text.count("\n")
    assert findings(tmp_path)[0] == [f"app/core/database.py:{line}: {found}"]
    assert selftest() == []
