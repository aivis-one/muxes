"""The code of a party: on its screen, and changed by its owner."""

import asyncio
import re
from pathlib import Path

import httpx
import pytest

from app.worker.__main__ import Own
from tests.conftest import BOT, execute, query_scalar
from tests.hall import code_of, going
from tests.parties import NOT_FOUND, make
from tests.served import Screen, pass_of, served
from tests.signin import Browser, browser, client, comms, other, owner
from tests.test_screens import on

__all__ = ["browser", "client", "comms", "other", "owner"]


def test_the_screen_shows_the_code_until_the_party_is_over(
    migrated_db: str, tmp_path: Path
) -> None:
    """A new one comes by itself, and with the end there is none."""
    mine = going(migrated_db)
    first = code_of(migrated_db, mine)
    assert re.fullmatch(r"[A-Za-z0-9]{12}", first)
    assert code_of(migrated_db, going(migrated_db)) != first
    with served(migrated_db, tmp_path) as app:

        async def run(own: Own, http: httpx.AsyncClient) -> None:
            screen = Screen(http, mine, await pass_of(own, mine))
            async with screen.listen() as heard:
                shown = (await heard.event("snapshot")).data
                assert shown["invite"] == f"{BOT}?start={first}"
                await asyncio.to_thread(
                    execute,
                    migrated_db,
                    "UPDATE parties SET guest_code = left(guest_code, 5)",
                )
                shown = (await heard.event("snapshot")).data
                assert shown["invite"] == f"{BOT}?start={first[:5]}"
                await asyncio.to_thread(
                    execute, migrated_db, "UPDATE parties SET ends_at = now()"
                )
                shown = (await heard.event("snapshot")).data
                assert shown["invite"] is None

        on(migrated_db, app, run)


def test_the_owner_alone_changes_the_code(
    migrated_db: str, owner: Browser, other: Browser
) -> None:
    mine, theirs = make(owner), make(other)
    numbers = [each.rpartition("/")[2] for each in (mine, theirs)]
    before = [code_of(migrated_db, each) for each in numbers]
    refused = other.ask("POST", f"{mine}/guests/code")
    assert (refused.status_code, refused.json()) == (404, NOT_FOUND)
    assert [code_of(migrated_db, each) for each in numbers] == before
    assert owner.ask("POST", f"{mine}/guests/code").status_code == 204
    after = [code_of(migrated_db, each) for each in numbers]
    assert after[0] != before[0]
    assert re.fullmatch(r"[A-Za-z0-9]{12}", after[0])
    assert after[1] == before[1]


@pytest.mark.parametrize("ago", ["1 second", "8 days"])
def test_a_party_that_is_over_has_no_new_code(
    migrated_db: str, owner: Browser, ago: str
) -> None:
    mine = make(owner)
    execute(
        migrated_db,
        f"UPDATE parties SET ends_at = now() - interval '{ago}', "  # noqa: S608
        f"starts_at = now() - interval '{ago}' - interval '2 hours'",
    )
    before = query_scalar(migrated_db, "SELECT guest_code FROM parties")
    refused = owner.ask("POST", f"{mine}/guests/code")
    assert refused.status_code == 409
    assert refused.json()["error"]["class"] == "conflict"
    assert query_scalar(migrated_db, "SELECT guest_code FROM parties") == before


def test_a_deleted_party_takes_its_offers(migrated_db: str, owner: Browser) -> None:
    mine = make(owner)
    execute(
        migrated_db,
        "INSERT INTO guests (id, telegram_id, name, seen_at) "
        "VALUES (gen_random_uuid(), 7000000001, '', now())",
        "INSERT INTO offers (id, party_id, guest_id, file, file_unique, title, "
        "artist, status) SELECT gen_random_uuid(), parties.id, guests.id, 'f', 'u', "
        "'', '', 'waiting' FROM guests, parties",
    )
    assert owner.ask("DELETE", mine).status_code == 204
    assert query_scalar(migrated_db, "SELECT count(*) FROM offers") == 0
