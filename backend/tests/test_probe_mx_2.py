"""Probes of MX-2: an error of the database shows no value, an object is read
after the commit. The button is probed in ``probes/test_release.py``."""

import asyncio
import json

import pytest
from sqlalchemy import event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.database import make_engine, make_sessions
from tests.conftest import execute
from tests.failing import MAIL, PEOPLE, REFUSING_FACTORY
from tests.test_logs import _serve_and_log


@pytest.mark.parametrize(
    ("path", "names"),
    [
        (
            "/probe/unique",
            "sqlstate 23505; table_name people; constraint_name people_email_once",
        ),
        ("/probe/not-null", "sqlstate 23502; table_name people; column_name email"),
    ],
    ids=["unique", "not-null"],
)
def test_probe_MX_2_a_database_error_shows_no_value(
    path: str, names: str, migrated_db: str, redis_url: str
) -> None:
    """On the image's own server command: the mail is neither in the answer nor
    anywhere in the log; the kind of the error and its names are. Postgres 16
    gives a NOT NULL no name of a constraint: its table and its column."""
    execute(migrated_db, *PEOPLE)
    bodies: list[str] = []
    lines, err, _ = _serve_and_log(
        migrated_db, redis_url, [{}], REFUSING_FACTORY, path, bodies
    )
    assert err == ""
    assert [json.loads(body) for body in bodies] == [
        {"error": {"class": "internal", "message": "Internal server error"}}
    ]
    records = [json.loads(line) for line in lines]
    (failed,) = [r for r in records if r["event"] == "request.failed"]
    assert "sqlalchemy.exc.IntegrityError: " + names in failed["msg"]
    assert "[SQL: INSERT INTO people" in failed["msg"]
    assert MAIL not in "\n".join(lines)


class _Base(DeclarativeBase):
    """Apart from the product's ``Base``: its metadata is the migrations'."""


class _Person(_Base):
    __tablename__ = "people_of_the_probe"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str]


def test_probe_MX_2_an_object_is_read_after_the_commit(migrated_db: str) -> None:
    """Without a statement: the endpoint reads what it wrote when its session
    is committed and closed."""
    statements: list[str] = []

    def record(*args: object) -> None:
        statements.append(str(args[2]))

    async def run() -> None:
        engine = make_engine(migrated_db)
        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_Base.metadata.create_all)
            async with make_sessions(engine)() as session:
                session.add(_Person(id=1, email=MAIL))
                await session.commit()
                person = await session.get_one(_Person, 1)
                await session.commit()
                assert any("INSERT" in each for each in statements)
                statements.clear()
                for _ in range(2):
                    assert (person.id, person.email) == (1, MAIL)
            assert person.email == MAIL
            assert statements == []
        finally:
            await engine.dispose()

    asyncio.run(run())
