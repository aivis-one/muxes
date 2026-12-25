"""The lines of a party that a model has written, from here to the screen and into the
journal.

THE SCREEN DECIDES when the fly speaks (``frontend/src/screen/mc/host.ts``), for it
alone knows what is heard. It has the lines beforehand, by the event ``lines`` of its
stream: all that are ready, with how far her jokes go now and how often she speaks. Of
each it says once what became of it: ``shown``, or ``unshown`` when it is of no use any
more. With no network it says so later, and ``worker`` waits.

THE PLACE. A party may have ``shown_most`` lines, and the count is held beforehand: a
line takes its place when the model is asked, under the lock of the party. An answer
that is not to be shown gives the place back (``app/mc/host.py``). A line that is ready
has a place until the screen's word, however long that is: a screen with no network may
have shown it. So the places are never more than there are, whatever happens in what
order, and a screen that is gone holds ``AHEAD`` of them at the most: the next one has
the same lines and says a word of each. ``asked_most`` is held by a count that only
grows, beside: an owner who skips every track is shown nothing, and the product pays.

THE JOURNAL has a line when the screen says it was shown: once, for the line is ready
only once. A word said again, late, of another party or of no line at all changes
nothing. The word of a screen that has lost the stage is not heard
(``app/screens/router.py``), and its line, if the next screen shows it, is one.

KNOWN CEILING: the count is the word of the owner's own screen.
1. Mechanism: the page of the screen runs with the owner. One that is changed may say
   ``unshown`` of what it has shown, and the line is not in the journal.
2. Status: acknowledged by design: nothing is paid for yet, and ``asked_most`` bounds
   what the product loses by it.
3. Card: none.
4. Trigger: the payment is switched on.
5. Fix: a line is paid for when it is given to the screen, and what was not shown is
   given back only so many times in a party.
6. Rejected: to pay for each question -- the owner would pay for what nobody saw.
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.mc.models import Interactive, Line, Outcome, Stage
from app.mc.settings import MC
from app.parties.locks import Held
from app.parties.models import Party
from app.parties.term import is_closed

AHEAD = 3
"""So many lines of a party are asked for or lie ready at once."""
SAID = 8
"""So many of the last ones the model is told of."""
COUNTED_DAYS = 7
KEPT = timedelta(days=30)


@dataclass(frozen=True)
class Manner:
    """How the fly speaks at the party."""

    edge: str
    pace: str


def tune(held: Held, *, edge: str | None, pace: str | None) -> bool:
    """Another edge, another pace, or both; what is ``None`` stays. The names are good
    already (``app/mc/settings.py``). ``False`` -- it is so."""
    party = held.party
    now = Manner(edge or party.edge, pace or party.pace)
    if now == Manner(party.edge, party.pace):
        return False
    party.edge, party.pace = now.edge, now.pace
    return True


async def shown_of(session: AsyncSession, party_id: uuid.UUID) -> int:
    """How many lines of the party are in the journal."""
    count = select(func.count()).where(Interactive.party_id == party_id)
    return await session.scalar(count) or 0


async def for_screen(
    session: AsyncSession, party_id: uuid.UUID
) -> dict[str, object] | None:
    """The event ``lines``; ``None`` -- there is no such party."""
    ready = (Line.party_id == Party.id) & (Line.stage == Stage.READY)
    rows = (
        await session.execute(
            select(Party.edge, Party.pace, Line)
            .outerjoin(Line, ready)
            .where(Party.id == party_id)
            .order_by(Line.asked_at, Line.id)
        )
    ).all()
    if not rows:
        return None
    edge = MC.edges[rows[0].edge]
    return {
        "edge": rows[0].edge,
        "bold": edge.bold,
        "of": edge.of,
        "sober": edge.sober,
        "gap": list(MC.paces[rows[0].pace]),
        "lines": [
            {
                "id": str(line.id),
                "play": str(line.play),
                "section": line.section,
                "edge": line.edge,
                "bold": line.bold,
                "text": line.text,
            }
            for _, _, line in rows
            if line is not None
        ],
    }


async def _ready(held: Held, line_id: uuid.UUID) -> Line | None:
    query = select(Line).where(
        Line.id == line_id, Line.party_id == held.party.id, Line.stage == Stage.READY
    )
    return (await held.session.scalars(query)).one_or_none()


async def shown(held: Held, line_id: uuid.UUID) -> None:
    """The screen has shown it: into the journal. Of the lines that were said the last
    ``SAID`` stay."""
    line = await _ready(held, line_id)
    if line is None:
        return
    session, party = held.session, held.party
    session.add(
        Interactive(
            id=line.id,
            party_id=party.id,
            owner_id=party.owner_id,
            kind=line.section,
            price=MC.prices[line.section],
            model=line.model,
            tokens_in=line.tokens_in,
            tokens_cached=line.tokens_cached,
            tokens_out=line.tokens_out,
            cost=line.cost,
            at=held.now,
        )
    )
    line.stage, line.shown_at = Stage.SHOWN, held.now
    await session.flush()
    said = (Line.party_id == party.id) & (Line.stage == Stage.SHOWN)
    last = select(Line.id).where(said).order_by(Line.shown_at.desc(), Line.id)
    await session.execute(
        delete(Line).where(said, Line.id.not_in(last.limit(SAID).scalar_subquery()))
    )


async def unshown(held: Held, line_id: uuid.UUID) -> None:
    """The screen has not shown it and will not: its place is free."""
    line = await _ready(held, line_id)
    if line is not None:
        await held.session.delete(line)


async def forget(held: Held) -> int:
    """All the lines of a party that is closed: their words are kept no longer than its
    music is."""
    if not is_closed(held.party, held.now):
        return 0
    gone = delete(Line).where(Line.party_id == held.party.id).returning(Line.id)
    return len((await held.session.scalars(gone)).all())


async def outcomes(session: AsyncSession) -> dict[str, int]:
    """What became of the answers of the last ``COUNTED_DAYS``, for the administrator
    (``/health``): numbers by their reasons."""
    rows = await session.execute(
        select(Outcome.what, func.sum(Outcome.count))
        .where(Outcome.day > func.current_date() - COUNTED_DAYS)
        .group_by(Outcome.what)
        .order_by(Outcome.what)
    )
    return {what: int(count) for what, count in rows}


async def forget_outcomes(session: AsyncSession) -> None:
    await session.execute(
        delete(Outcome).where(Outcome.day < func.current_date() - KEPT.days)
    )
