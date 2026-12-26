"""Probes of MX-1: the frame of the product. The names in the tree and the
compose file are probed in ``probes/`` (``test_names.py``, ``test_compose.py``)."""

import asyncio
import logging
import shutil
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from app.core.database import ALEMBIC_INI, Base, make_engine
from app.main import create_app
from tests.conftest import (
    SIGN_IN_ENV,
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
    assert body["seams"] == {
        "provides": ["INBOUND_STORAGE_ADDRESS", "PRODUCT_STORAGE_ADDRESS"],
        "requires_satisfied": True,
    }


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
        **SIGN_IN_ENV,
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


PERSON = (
    "INSERT INTO users (id, telegram_id, bot_access) "
    "VALUES ('11111111-1111-4111-8111-111111111111', 7, true)",
    "INSERT INTO sessions (token_hash, user_id, expires_at) "
    "VALUES ('x', '11111111-1111-4111-8111-111111111111', now())",
)

PARTY = (
    "INSERT INTO parties (id, owner_id, name, zone, starts_at, ends_at, attempt) "
    "SELECT id, id, 'x', 'UTC', now(), now() + interval '2 hours', id FROM users"
)


def test_probe_MX_1_migrations_go_up_down_and_up(clean_db: str) -> None:
    """One head; the product's tables and alembic's, no other; one step down and
    up, on an empty database and on one with people; a table that is not ours
    keeps its rows. Changed by MX-5: the first tables of the product."""
    script = ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))
    assert script.get_heads() == ["0015"]
    command.upgrade(alembic_config(), "head")
    assert query_scalar(clean_db, TABLES) == (
        "alembic_version,asks,events_seen,feed,grid_words,guests,interactives,"
        "leftovers,letters,lines,offers,outcomes,"
        "parties,passes,playing,sessions,starter,starter_files,tracks,turns,users"
    )
    execute(
        clean_db,
        "CREATE TABLE of_another (id integer)",
        "INSERT INTO of_another VALUES (1), (2)",
    )
    version = "SELECT string_agg(version_num, ',') FROM alembic_version"
    for people in ((), PERSON):
        execute(clean_db, *people)
        command.downgrade(alembic_config(), "0001")
        assert query_scalar(clean_db, version) == "0001"
        assert query_scalar(clean_db, TABLES) == "alembic_version,of_another"
        command.upgrade(alembic_config(), "head")
        assert query_scalar(clean_db, version) == "0015"
        assert query_scalar(clean_db, "SELECT count(*) FROM users") == 0
    assert query_scalar(clean_db, "SELECT count(*) FROM of_another") == 2


def test_the_step_of_the_parties_keeps_the_people(clean_db: str) -> None:
    """Down and up again with a party in the database: it goes, its owner stays."""
    command.upgrade(alembic_config(), "head")
    execute(clean_db, *PERSON, PARTY)
    command.downgrade(alembic_config(), "0002")
    assert query_scalar(clean_db, TABLES) == "alembic_version,sessions,users"
    command.upgrade(alembic_config(), "head")
    assert query_scalar(clean_db, "SELECT count(*) FROM users") == 1
    assert query_scalar(clean_db, "SELECT count(*) FROM parties") == 0


def test_the_step_of_the_music_keeps_the_parties(clean_db: str) -> None:
    """Down and up again with a track and a file that is left: both go."""
    command.upgrade(alembic_config(), "head")
    track = (
        "INSERT INTO tracks (id, party_id, sha256, size, title, artist, claimed) "
        "SELECT id, id, repeat('a', 64), 1, '', '', true FROM parties"
    )
    left = "INSERT INTO leftovers SELECT id, id, now() FROM parties"
    execute(clean_db, *PERSON, PARTY, track, left)
    command.downgrade(alembic_config(), "0003")
    assert query_scalar(clean_db, TABLES) == "alembic_version,parties,sessions,users"
    command.upgrade(alembic_config(), "head")
    assert query_scalar(clean_db, "SELECT count(*) FROM parties") == 1
    assert query_scalar(clean_db, "SELECT count(*) FROM tracks") == 0


def test_the_step_of_the_measure_keeps_the_tracks(clean_db: str) -> None:
    """Down and up again: a track stays, and waits to be measured as a new one.
    Changed by MX-9: the step is named, for it is not the last any more."""
    command.upgrade(alembic_config(), "0004")
    track = (
        "INSERT INTO tracks (id, party_id, sha256, size, title, artist, claimed) "
        "SELECT id, id, repeat('a', 64), 1, 't', '', true FROM parties"
    )
    execute(clean_db, *PERSON, PARTY, track)
    waiting = "SELECT title || tries FROM tracks WHERE verdict IS NULL"
    for _ in range(2):
        command.upgrade(alembic_config(), "head")
        assert query_scalar(clean_db, waiting) == "t0"
        execute(clean_db, "UPDATE tracks SET verdict = 'silent', tries = 1")
        command.downgrade(alembic_config(), "0004")
        assert query_scalar(clean_db, "SELECT title FROM tracks") == "t"


def test_the_step_of_the_queue_keeps_the_music(clean_db: str) -> None:
    """Down and up again with a queue in the database: the tracks and their verdicts
    stay, the queue goes. Changed by MX-18: the step is named, as it is not the last.
    Changed by MX-10: the rows are of the schema of the step."""
    command.upgrade(alembic_config(), "0006")
    execute(
        clean_db,
        *PERSON,
        PARTY,
        "INSERT INTO tracks (id, party_id, sha256, size, title, artist, claimed, "
        "verdict) SELECT id, id, repeat('a', 64), 1, 't', '', true, 'silent' "
        "FROM parties",
        "INSERT INTO turns SELECT id, id, id, 0, false FROM parties",
        "INSERT INTO playing SELECT id, id, id, 't', '', 0, 9, -14, false FROM parties",
        "UPDATE parties SET version = 5, mix = 2",
    )
    command.downgrade(alembic_config(), "0005")
    assert query_scalar(clean_db, TABLES) == (
        "alembic_version,leftovers,parties,sessions,tracks,users"
    )
    assert query_scalar(clean_db, "SELECT title || verdict FROM tracks") == "tsilent"
    command.upgrade(alembic_config(), "head")
    assert query_scalar(clean_db, "SELECT version + mix FROM parties") == 0
    assert query_scalar(clean_db, "SELECT count(*) FROM turns") == 0
    assert query_scalar(clean_db, "SELECT count(*) FROM tracks") == 1


def test_the_step_of_the_screens_keeps_the_queue(clean_db: str) -> None:
    """Down and up again while a screen plays: what sounds stays, from its beginning;
    the passes and the stage go."""
    command.upgrade(alembic_config(), "head")
    execute(
        clean_db,
        *PERSON,
        PARTY,
        "INSERT INTO playing (party_id, play, track_id, title, artist, sound_from, "
        "sound_to, loudness, skip, second) "
        "SELECT id, id, id, 't', '', 0, 9, -14, true, 5 FROM parties",
        "INSERT INTO passes (token_hash, party_id, stage) "
        "SELECT 'x'::bytea, id, 3 FROM parties",
        "UPDATE parties SET stage = 3, stage_attempt = id",
    )
    command.downgrade(alembic_config(), "0007")
    command.upgrade(alembic_config(), "head")
    assert query_scalar(clean_db, "SELECT title || skip || second FROM playing") == (
        "ttrue0"
    )
    assert query_scalar(clean_db, "SELECT count(*) FROM passes") == 0
    fresh = "SELECT stage = 0 AND stage_attempt IS NULL FROM parties"
    assert query_scalar(clean_db, fresh) is True


def test_the_step_of_the_guests_keeps_the_parties(clean_db: str) -> None:
    """Up with parties there already: each has a code of its own. Down and up again with
    a guest and an offer: they go, the parties stay, their codes are others."""
    command.upgrade(alembic_config(), "0011")
    more = (
        "INSERT INTO parties (id, owner_id, name, zone, starts_at, ends_at, attempt) "
        "SELECT gen_random_uuid(), owner_id, name, zone, starts_at, ends_at, "
        "gen_random_uuid() FROM parties"
    )
    execute(clean_db, *PERSON, PARTY, more)
    codes = "SELECT string_agg(guest_code, ' ') FROM parties"
    command.upgrade(alembic_config(), "head")
    first = str(query_scalar(clean_db, codes)).split()
    assert len(set(first)) == 2
    assert {len(each) for each in first} == {12}
    execute(
        clean_db,
        "INSERT INTO guests (id, telegram_id, name, seen_at) "
        "VALUES (gen_random_uuid(), 7000000001, '', now())",
        "INSERT INTO offers (id, party_id, guest_id, file, file_unique, title, artist, "
        "status) SELECT gen_random_uuid(), parties.id, guests.id, 'f', 'u', '', '', "
        "'waiting' FROM parties, guests",
    )
    command.downgrade(alembic_config(), "0011")
    assert query_scalar(clean_db, "SELECT count(*) FROM parties") == 2
    command.upgrade(alembic_config(), "head")
    assert query_scalar(clean_db, "SELECT count(*) FROM guests") == 0
    assert not set(first) & set(str(query_scalar(clean_db, codes)).split())


@pytest.mark.parametrize(
    "change",
    [
        "verdict = 'odd'",
        "tries = -1",
        "verdict = 'ok'",
        "verdict = 'ok', seconds = 9, loudness = -14, sound_from = 0",
        "verdict = 'ok', seconds = 9, loudness = -70, sound_from = 0, sound_to = 9",
        "verdict = 'ok', seconds = 9, loudness = -14, sound_from = 0, sound_to = 10",
        "verdict = 'ok', seconds = 9, loudness = -14, sound_from = 5, sound_to = 9",
        "verdict = 'ok', seconds = 9, loudness = -14, sound_from = -1, sound_to = 9",
    ],
)
def test_the_database_takes_no_half_of_a_measure(migrated_db: str, change: str) -> None:
    track = (
        "INSERT INTO tracks (id, party_id, sha256, size, title, artist, claimed) "
        "SELECT id, id, repeat('a', 64), 1, '', '', true FROM parties"
    )
    execute(migrated_db, *PERSON, PARTY, track)
    with pytest.raises(IntegrityError):
        execute(migrated_db, f"UPDATE tracks SET {change}")  # noqa: S608


def test_the_index_is_of_the_waiting_alone(migrated_db: str) -> None:
    """The worker asks every two seconds, whatever number of tracks was measured."""
    index = "SELECT indexdef FROM pg_indexes WHERE indexname = 'tracks_waiting'"
    assert str(query_scalar(migrated_db, index)).endswith("WHERE (verdict IS NULL)")


def test_the_migrations_make_the_tables_of_the_models(migrated_db: str) -> None:
    """What the code writes to is what the migrations make, column by column."""

    def differences(connection: Connection) -> object:
        return compare_metadata(MigrationContext.configure(connection), Base.metadata)

    async def run() -> object:
        engine = make_engine(migrated_db)
        try:
            async with engine.connect() as connection:
                return await connection.run_sync(differences)
        finally:
            await engine.dispose()

    assert {"users", "sessions", "parties", "tracks", "leftovers"} <= set(
        Base.metadata.tables
    )
    assert asyncio.run(run()) == []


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
