"""What goes by itself: the music of the parties that are closed and what the fly said
there, the uploads out of term, the files that are left.

Every pass does all there is, a hundred of a kind at a time, each party under its
lock and in a transaction of its own. Whatever stops half-way is found again by the
next one: rows go into ``leftovers`` before a file is touched, and to delete a file
twice is no harm, so two workers may do it at once."""

import logging
import uuid
from collections.abc import Awaitable, Callable

from sqlalchemy import Select, func, select

from app.core.state import Stores
from app.mc import lines
from app.mc.models import Line
from app.music import places
from app.music.models import Track
from app.parties.locks import Held, hold_party
from app.parties.models import Party
from app.parties.term import MUSIC_KEPT, is_closed

logger = logging.getLogger(__name__)

AT_ONCE = 100


async def _close(held: Held) -> int:
    """All the music of a party that is closed, whoever changed it meanwhile."""
    if not is_closed(held.party, held.now):
        return 0
    return len(await places.forget(held))


async def _clear(held: Held) -> int:
    return len(await places.forget(held, Track.until <= held.now))


async def _of_parties(
    stores: Stores,
    query: Select[uuid.UUID],
    act: Callable[[Held], Awaitable[int]],
) -> int:
    files = 0
    while True:
        async with stores.sessions() as session:
            found = list(await session.scalars(query.distinct().limit(AT_ONCE)))
        for party_id in found:
            async with stores.sessions.begin() as session:
                held = await hold_party(session, party_id, owner_id=None)
                if held is not None:
                    files += await act(held)
        if len(found) < AT_ONCE:
            return files


async def tidy(stores: Stores) -> bool:
    """One pass. ``False`` -- the storage is silent (``places.sweep``): the rest waits.
    A file that does not go is no reason: it is let be for a minute, so it is not found
    again by the same pass."""
    old = (
        select(Track.party_id)
        .join(Party, Party.id == Track.party_id)
        .where(Party.ends_at <= func.now() - MUSIC_KEPT)
    )
    if files := await _of_parties(stores, old, _close):
        logger.info(
            "%s tracks of closed parties are removed",
            files,
            extra={"event": "music.out_of_term", "ctx": {"files": files}},
        )
    await _of_parties(
        stores, select(Track.party_id).where(Track.until <= func.now()), _clear
    )
    said = (
        select(Line.party_id)
        .join(Party, Party.id == Line.party_id)
        .where(Party.ends_at <= func.now() - MUSIC_KEPT)
    )
    await _of_parties(stores, said, lines.forget)
    async with stores.sessions.begin() as session:
        await lines.forget_outcomes(session)
    while True:
        async with stores.sessions() as session:
            left = await places.due(session, AT_ONCE)
        if not await places.sweep(stores, left):
            return False
        if len(left) < AT_ONCE:
            return True
