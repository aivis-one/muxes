"""The pass of a screen: a secret that opens the screen of one party, and nothing
else -- neither the cabinet, nor another party, nor an upload.

THE WAY OF IT. The owner presses a button, and the cabinet gets a link,
``/screen#<pass>``. What follows ``#`` goes to no server, no log and no ``Referer``.
The page of the screen gives it to ``POST /api/v1/screens/enter`` for a cookie and takes
it out of the address. The cookie goes to the addresses of that party's
screen alone, so two parties in one browser do not meet, and the cabinet never gets
it. The browser keeps the link in its history all the same; whoever reads that has the
browser with the cookie too, and the owner can take the passes back.

THE TERM is that of the party: a pass is good until the party is closed
(``app/parties/term.py``) and goes with its row. A party held once more has the same
passes. The database keeps the hash, so a pass is shown once, and each press makes
another.

THE MOST is ``MOST`` for a party: a new one puts out the oldest -- but never one whose
screen has the stage, which is often the oldest of all: the show goes on by it.
"""

import hashlib
import secrets
import uuid

from sqlalchemy import delete, exists, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement

from app.parties.locks import Held
from app.screens.models import PassRow

COOKIE = "__Secure-muxes_screen"
KEPT_S = 400 * 24 * 3600
"""As long as a browser keeps a cookie: how long the pass is good, the server says."""
MOST = 50


def hash_of(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def opens(party_id: object, token_hash: bytes) -> ColumnElement[bool]:
    """Is it a pass of the party: a condition for a query."""
    return exists().where(
        PassRow.token_hash == token_hash, PassRow.party_id == party_id
    )


async def issue(held: Held) -> str:
    """A new pass of the party."""
    token = secrets.token_urlsafe(32)
    session, party = held.session, held.party
    session.add(PassRow(token_hash=hash_of(token), party_id=party.id))
    await session.flush()
    mine = PassRow.party_id == party.id
    last = (
        select(PassRow.token_hash)
        .where(mine)
        .order_by(PassRow.made_at.desc())
        .limit(MOST)
    )
    await session.execute(
        delete(PassRow).where(
            mine,
            PassRow.token_hash.not_in(last),
            or_(PassRow.stage.is_(None), PassRow.stage != party.stage),
        )
    )
    return token


async def revoke(held: Held) -> None:
    """Every pass of the party, and the stage of whoever had it: the music stops."""
    await held.session.execute(delete(PassRow).where(PassRow.party_id == held.party.id))
    held.party.stage += 1
    held.party.stage_attempt = None


async def party_of(session: AsyncSession, token: str) -> uuid.UUID | None:
    """The party the pass opens."""
    return await session.scalar(
        select(PassRow.party_id).where(PassRow.token_hash == hash_of(token))
    )


async def on_stage(held: Held, token_hash: bytes) -> None:
    """The screen that has the stage came by this pass. It may be another than the
    one the stage was taken by: a browser given a new link has one cookie."""
    await held.session.execute(
        update(PassRow)
        .where(
            PassRow.token_hash == token_hash,
            PassRow.party_id == held.party.id,
            or_(PassRow.stage.is_(None), PassRow.stage != held.party.stage),
        )
        .values(stage=held.party.stage)
    )
