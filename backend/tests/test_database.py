"""Migrations from a clean database."""

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from app.core.database import ALEMBIC_INI, database_url, script_head
from tests.conftest import alembic_config, query_scalar


def test_migrations_have_one_head() -> None:
    heads = ScriptDirectory.from_config(Config(str(ALEMBIC_INI))).get_heads()
    assert heads == [script_head()]


def test_a_clean_database_migrates_to_the_head_and_again(clean_db: str) -> None:
    """Changed by MX-1: the history starts anew and its root makes no table;
    which tables there are is held by the probe of MX-1."""
    command.upgrade(alembic_config(), "head")
    command.upgrade(alembic_config(), "head")
    assert query_scalar(clean_db, "SELECT version_num FROM alembic_version") == (
        script_head()
    )


@pytest.mark.parametrize("value", [None, ""])
def test_alembic_names_the_missing_address(
    value: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    if value is None:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("DATABASE_URL", value)
    with pytest.raises(RuntimeError, match="DATABASE_URL is not set"):
        database_url()


def test_alembic_refuses_what_is_no_address_and_does_not_show_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The error of the parser itself quotes what stood in the port's place."""
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@h:invented/d")
    with pytest.raises(ValueError, match="DATABASE_URL is not") as refused:
        database_url()
    assert "inven" not in str(refused.value)
    assert refused.value.__cause__ is None
