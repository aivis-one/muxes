# From inzoddwetrust/primer-panel@a8e18fe: backend/app/core/database.py
"""The database: its URL, the engine, ORM sessions, what ``/health`` measures.

ENGINE. ``make_engine`` builds a pooled engine; ``create_app`` makes one per
application and ``/health`` reads through the same one. A connect attempt
gives up no later than a health check does.

ERRORS. A value of a statement may be a person's data (protocol 9.4), and it
gets into more than the parameters: Postgres repeats it in ``DETAIL`` and in
the message itself, asyncpg in its own messages, a type of a column in the
exception under them -- and a log line carries the whole chain. So every
engine replaces the text of every exception of the chain as the error passes
(``_hide_texts``): any log, any ``str(error)`` is clean. What stays is the
class, the SQL with ``$1`` for its values, and the names of ``KEPT``; the code
reads them from the error: ``error.orig.sqlstate``, and ``constraint_name`` and
the rest from ``error.orig.__cause__``, the error of asyncpg. A text replaced is
marked for the log (``log_text``, ``primer_report.logs``), which writes no other.

SESSIONS. Two dependencies, each on the sessionmaker of the application's state:

- ``get_db_session`` -- read-write: the transaction is committed when the
  endpoint returns, BEFORE the first byte of the response is sent, and rolled
  back when it raises. A failed commit reaches the client as an error
  response, never as a 200 whose writes were rolled back. That is why the
  transaction sits behind ``Depends(..., scope="function")``: a yield
  dependency of the default scope would commit after the response was sent.
  Every ``get_db_session`` of a request is one session (one cache key).
- ``get_db_reader`` -- read-only: always rolled back, also before the response,
  so the connection is back in the pool before the first byte.

A dependency built on a session must not use it after the endpoint returns:
by then it is committed and closed. The same holds for background tasks and
a streaming body.

MIGRATIONS read ``DATABASE_URL`` themselves (``database_url``): alembic runs
in its own process (``migrate`` of primer.yaml), not through the app.
"""

import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Annotated

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import Depends
from sqlalchemy import event, text
from sqlalchemy.engine import ExceptionContext
from sqlalchemy.exc import StatementError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.config import checked_database_url
from app.core.state import Core, get_core
from primer_report import CHECK_TIMEOUT_S

ALEMBIC_INI = Path(__file__).resolve().parent.parent.parent / "alembic.ini"

# A connect attempt gives up no later than a health check does.
CONNECT_TIMEOUT_S = CHECK_TIMEOUT_S

# The pool of one process.
POOL_SIZE = 5
POOL_OVERFLOW = 10
POOL_RECYCLE_S = 1800

# What of an error of Postgres holds no value: its code and names of the schema.
KEPT = ("sqlstate", "table_name", "column_name", "constraint_name")
# Its fields that may hold one; ``message`` is replaced, these are emptied.
EMPTIED = ("detail", "hint", "context", "internal_query", "query")
HIDDEN = "the text is hidden: it may hold a value"


class Base(DeclarativeBase):
    """Base class of every ORM model; its metadata is the target of migrations."""


def database_url() -> str:
    """``DATABASE_URL`` of the environment, for alembic; absent, empty or not an
    address stops with its name. The app takes it from ``Settings``."""
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return checked_database_url(url)


def _chain(error: BaseException | None) -> list[BaseException]:
    """``error`` and every exception under it, each once."""
    found: list[BaseException] = []
    waiting = [error]
    while waiting:
        each = waiting.pop()
        if each is not None and not any(each is known for known in found):
            found.append(each)
            waiting += [each.__cause__, each.__context__]
    return found


def _kept(chain: list[BaseException]) -> str:
    """The code and the names the chain has, each once; ``HIDDEN`` if none."""
    said = {
        name: value
        for name in KEPT
        for error in chain
        if (value := getattr(error, name, None)) is not None
    }
    return "; ".join(f"{name} {value}" for name, value in said.items()) or HIDDEN


def _hide_texts(context: ExceptionContext) -> None:
    """Replace the text of every exception of a failed statement (ERRORS above).

    What SQLAlchemy does not wrap -- a statement cancelled with its request --
    is no error of the database and passes as it is.

    KNOWN CEILING: an exception that builds its text from its own fields.
    1. Mechanism: the text is replaced through ``args``; pydantic's
       ``ValidationError`` does not read them, and raised by a type of a column
       (``process_bind_param``) it stays under SQLAlchemy's error with its
       ``input_value``.
    2. Status: acknowledged by design.
    3. Card: none -- the product has no type of a column of its own.
    4. Trigger: a ``TypeDecorator`` that validates with pydantic.
    5. Fix: that type raises a ``ValueError`` of its own, ``from None``.
    6. Rejected: taking the exception out of the chain here -- SQLAlchemy puts
       it back when it raises, after this handler.
    """
    if context.sqlalchemy_exception is None:
        return
    chain = _chain(context.original_exception)
    text_kept = _kept(chain)
    for error in (context.sqlalchemy_exception, *chain):
        error.args = (text_kept,)
        error.log_text = True  # type: ignore[attr-defined]
        if isinstance(error, StatementError):
            continue
        if hasattr(error, "message"):
            error.message = text_kept
        for name in EMPTIED:
            if getattr(error, name, None) is not None:
                setattr(error, name, None)


def make_engine(url: str) -> AsyncEngine:
    """A pooled engine that fails fast on connect; its errors hold no value."""
    engine = create_async_engine(
        url,
        pool_size=POOL_SIZE,
        max_overflow=POOL_OVERFLOW,
        pool_pre_ping=True,
        pool_recycle=POOL_RECYCLE_S,
        hide_parameters=True,
        connect_args={"timeout": CONNECT_TIMEOUT_S},
    )
    event.listen(engine.sync_engine, "handle_error", _hide_texts)
    return engine


def make_sessions(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """The session factory of ``engine``: objects stay readable after commit."""
    return async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)


async def _transaction(
    core: Annotated[Core, Depends(get_core)],
) -> AsyncIterator[AsyncSession]:
    """The request's write transaction: commit on return, rollback on error.

    Consumed only through ``get_db_session``, which declares it with
    ``scope="function"``; nothing else depends on it: a second declaration
    with another scope is another cache key, a second session in the request.
    """
    session = core.sessions()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def get_db_session(
    session: Annotated[AsyncSession, Depends(_transaction, scope="function")],
) -> AsyncSession:
    """The read-write session of the request (module docstring)."""
    return session


async def _read_transaction(
    core: Annotated[Core, Depends(get_core)],
) -> AsyncIterator[AsyncSession]:
    """The request's read-only session: always rolled back.

    Consumed only through ``get_db_reader`` (``scope="function"``, as above).
    """
    session = core.sessions()
    try:
        yield session
    finally:
        await session.rollback()
        await session.close()


async def get_db_reader(
    session: Annotated[AsyncSession, Depends(_read_transaction, scope="function")],
) -> AsyncSession:
    """The read-only session of the request (module docstring)."""
    return session


def script_head() -> str:
    """The single head revision of the migrations shipped with this code."""
    config = Config(str(ALEMBIC_INI))
    head = ScriptDirectory.from_config(config).get_current_head()
    if head is None:
        raise RuntimeError("the migrations have no head revision")
    return head


async def read_revision(engine: AsyncEngine) -> str:
    """The database's revision, in one query -- the ``db`` check of ``/health``.

    No ``alembic_version`` (a clean database) and an empty one both raise:
    a revision that cannot be read is ``db: error`` (protocol 9.5).
    """
    async with engine.connect() as conn:
        revision = await conn.scalar(text("SELECT version_num FROM alembic_version"))
    if not isinstance(revision, str) or not revision:
        raise LookupError("alembic_version holds no revision")
    return revision


def at_head(head: str) -> Callable[[str], bool]:
    """The ``schema`` check: the revision read is ``head``."""

    def judge(revision: str) -> bool:
        return revision == head

    return judge
