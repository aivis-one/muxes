"""The text of an error of the database: no value in it, whatever refused it.

A value gets into ``DETAIL``, into the message of Postgres, into the message
of asyncpg and into the exception under it; the probe of MX-2 holds the two
kinds of the card on the running server, this file -- the rest, on the engine.
"""

import asyncio
import logging
import os
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

import pytest
from sqlalchemy import Text, TypeDecorator, bindparam, select, text
from sqlalchemy.engine import Dialect
from sqlalchemy.exc import DBAPIError, StatementError
from sqlalchemy.sql import Executable

from app.core.database import _chain, make_engine, make_sessions, script_head
from tests.conftest import BACKEND, COMMIT, RELEASE, execute
from tests.failing import MAIL, PEOPLE

FUNCTIONS = (
    "CREATE FUNCTION inner_of(given text) RETURNS integer LANGUAGE plpgsql AS "
    "$$ BEGIN EXECUTE 'SELECT ' || quote_literal(given) || '::integer'; "
    "RETURN 1; END $$",
    "CREATE FUNCTION saying(given text) RETURNS integer LANGUAGE plpgsql AS "
    "$$ BEGIN RAISE EXCEPTION USING MESSAGE = given, DETAIL = given, "
    "HINT = given, ERRCODE = '22023'; END $$",
    "CREATE TABLE late (email text, CONSTRAINT late_once UNIQUE (email) "
    "DEFERRABLE INITIALLY DEFERRED)",
)


# The fields of asyncpg's error that may hold a value, written out here and not
# taken from the code: one the code stops emptying must fail this list.
FIELDS = ("detail", "hint", "context", "internal_query", "query")


class _Refusing(TypeDecorator[str]):
    """A type of a column that refuses its value before the database."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect: Dialect) -> str | None:
        raise ValueError(f"not taken: {value}")


# name -> (the statement, what the error still says)
REFUSED: dict[str, tuple[Executable, str]] = {
    "check": (
        text("INSERT INTO people (id, email, name) VALUES (4, :value, 'nobody')"),
        "sqlstate 23514; table_name people; constraint_name people_name_known",
    ),
    "commit": (
        text("INSERT INTO late SELECT CAST(:value AS text) FROM generate_series(1, 2)"),
        "sqlstate 23505; table_name late; constraint_name late_once",
    ),
    "cast": (text("SELECT CAST(CAST(:value AS text) AS integer)"), "sqlstate 22P02"),
    "integer": (
        text("INSERT INTO people (id, email) VALUES (:value, 'a')"),
        "sqlstate 22000",
    ),
    "uuid": (
        text("INSERT INTO people (id, email, code) VALUES (5, 'b', :value)"),
        "sqlstate 22000",
    ),
    "tsquery": (
        text("SELECT to_tsquery(CAST(:value AS text) || ' & & x')"),
        "sqlstate 42601",
    ),
    "plpgsql": (text("SELECT inner_of(CAST(:value AS text))"), "sqlstate 22P02"),
    "raised": (text("SELECT saying(CAST(:value AS text))"), "sqlstate 22023"),
    "syntax": (text("SELEC :value"), "sqlstate 42601"),
    "type": (select(bindparam("value", type_=_Refusing())), "the text is hidden"),
}


@pytest.fixture
def people(migrated_db: str) -> str:
    execute(migrated_db, *PEOPLE, *FUNCTIONS)
    return migrated_db


def refused(url: str, statement: Executable) -> StatementError:
    """The error of ``statement`` with ``MAIL`` for its value."""

    async def run() -> StatementError:
        engine = make_engine(url)
        try:
            async with make_sessions(engine)() as session:
                await session.execute(statement, {"value": MAIL})
                await session.commit()
        except StatementError as error:
            return error
        finally:
            await engine.dispose()
        raise AssertionError("the database took it")

    return asyncio.run(run())


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_no_text_of_the_error_has_the_value(
    name: str, people: str, caplog: pytest.LogCaptureFixture
) -> None:
    """Neither the whole chain nor the error written into a message by hand."""
    statement, said = REFUSED[name]
    error = refused(people, statement)
    chain = "".join(traceback.format_exception(error))
    assert MAIL not in chain
    assert said in str(error)
    assert ("[SQL: " in str(error)) == (name != "commit")  # COMMIT has none
    logging.getLogger("t").error("failed: %s, %r", error, error.orig)
    assert said in caplog.text
    assert MAIL not in caplog.text


def test_every_link_of_the_chain_says_the_same(people: str) -> None:
    """SQLAlchemy's error, the adapter's and asyncpg's: three texts to clean."""
    statement, said = REFUSED["cast"]
    error = refused(people, statement)
    assert error.orig is not None
    assert error.orig.__cause__ is not None
    assert [e.args for e in (error, error.orig, error.orig.__cause__)] == [(said,)] * 3


@pytest.mark.parametrize("name", ["raised", "plpgsql"])
def test_the_fields_of_the_error_have_no_value(name: str, people: str) -> None:
    """Not printed today, some of them, and on the object all the same."""
    error = refused(people, REFUSED[name][0])
    assert error.orig is not None
    own = error.orig.__cause__
    assert own is not None
    assert {field: getattr(own, field) for field in FIELDS} == dict.fromkeys(FIELDS)
    assert MAIL not in repr(vars(own))


def test_the_chain_is_followed_both_ways_and_ends() -> None:
    """A cause, a context, and an error met twice: a chain may be a ring."""
    top, cause, context = ValueError("top"), ValueError("cause"), ValueError("context")
    top.__cause__ = cause
    top.__context__ = context
    context.__context__ = top
    assert {id(each) for each in _chain(top)} == {id(top), id(cause), id(context)}
    assert len(_chain(top)) == 3
    assert _chain(None) == []


def test_a_cancelled_statement_passes_as_it_is(people: str) -> None:
    """Not an error of the database: whoever cancelled it gets it as it was."""

    async def run() -> None:
        engine = make_engine(people)
        try:
            async with engine.connect() as conn, asyncio.timeout(0.2):
                await conn.execute(text("SELECT pg_sleep(5)"))
        finally:
            await engine.dispose()

    with pytest.raises(TimeoutError):
        asyncio.run(run())


def test_the_code_reads_what_was_refused(people: str) -> None:
    """What "this mail is taken" stands on: the code and the constraint."""
    error = refused(people, text("INSERT INTO people (id, email) VALUES (2, :value)"))
    assert isinstance(error, DBAPIError)
    assert getattr(error.orig, "sqlstate", None) == "23505"
    assert error.orig is not None
    own = error.orig.__cause__
    assert getattr(own, "sqlstate", None) == "23505"
    assert getattr(own, "constraint_name", None) == "people_email_once"
    assert getattr(own, "table_name", None) == "people"


def test_a_broken_connection_is_still_known_and_left(people: str) -> None:
    """The kind of the error decides on the pool, not its text."""

    async def run() -> None:
        engine, other = make_engine(people), make_engine(people)
        try:
            async with engine.connect() as conn, other.connect() as killer:
                pid = await conn.scalar(text("SELECT pg_backend_pid()"))
                await killer.execute(
                    text("SELECT pg_terminate_backend(:pid)"), {"pid": pid}
                )
                with pytest.raises(DBAPIError) as broken:
                    await conn.execute(text("SELECT 1"))
                assert broken.value.connection_invalidated
            async with engine.connect() as conn:
                assert await conn.scalar(text("SELECT 1")) == 1
        finally:
            await engine.dispose()
            await other.dispose()

    asyncio.run(run())


def test_a_refused_connection_passes_as_it_is(unreachable_url: str) -> None:
    async def run() -> None:
        engine = make_engine(unreachable_url)
        try:
            async with engine.connect():
                raise AssertionError("connected")
        finally:
            await engine.dispose()

    with pytest.raises(ConnectionRefusedError, match="Connect call failed"):
        asyncio.run(run())


REVISION = '''"""Move the mails."""
from alembic import op

revision = "9999"
down_revision = "{head}"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("INSERT INTO people (id, email) SELECT 2, email FROM people")


def downgrade() -> None:
    raise NotImplementedError
'''


def test_a_failed_migration_shows_no_value(people: str, tmp_path: Path) -> None:
    """The machine's own command, on a copy with one more revision, which moves
    people's data into a constraint: its output goes to the machine's report. Changed
    by MX-15: it follows the head there is, or alembic would have two of them."""
    for name in ("alembic.ini", "logging.json"):
        shutil.copyfile(BACKEND / name, tmp_path / name)
    shutil.copytree(BACKEND / "migrations", tmp_path / "migrations")
    (tmp_path / "migrations" / "versions" / "9999_moved.py").write_text(
        REVISION.format(head=script_head())
    )
    done = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=tmp_path,
        env={
            **os.environ,
            "DATABASE_URL": people,
            "PRIMER_RELEASE": RELEASE,
            "PRIMER_COMMIT": COMMIT,
            "PYTHONPATH": str(BACKEND),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode != 0
    assert "constraint_name people_email_once" in done.stderr
    assert MAIL not in done.stdout + done.stderr
