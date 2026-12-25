"""The parties of the person who is signed in.

The whole form goes in ``PUT``: the zone and the two hours are judged together. Of
two changes at once the last one stands. A party that is over is changed as any
other, and with new hours it is to come again, its music with it: then it counts
among those that are not over, and its queue begins anew. With the same beginning and
a later end it is the same evening made longer: the queue goes on. Its name alone is
changed without new hours. Seven days after its end its music goes and it is closed
(``app/parties/term.py``): it is read and deleted, and nothing of it is changed.

KNOWN CEILING: the list is given whole.
1. Mechanism: the ended parties of a person are never cleared by themselves; the
   answer grows with them. A thousand is 2.5 ms of the database.
2. Status: acknowledged by design.
3. Card: none -- nobody has a hundred.
4. Trigger: a person with more than a thousand parties.
5. Fix: the ended ones by parts, a date to go on from.
6. Rejected: showing only the last ones -- a party that is not seen cannot be
   deleted, and nobody would know it is there.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.rules import AnyPerson, PartyRead, PartyWrite, Seen
from app.access.sessions import Person
from app.core.database import get_db_reader, get_db_session
from app.core.errors import AppError, ErrorClass, invalid_fields
from app.core.state import Core, get_core
from app.music import places
from app.parties.locks import Held, hold_person
from app.parties.models import Party
from app.parties.plan import Fault, Plan, checked_name, clock_of, make_plan
from app.parties.term import is_closed, kept_until
from app.queue import store as queue

UNFINISHED_MOST = 20


def _kept_nowhere(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/api/v1/parties", tags=["parties"], dependencies=[Depends(_kept_nowhere)]
)


class Form(BaseModel):
    """What the page sends; what is wrong with it, ``app.parties.plan`` says."""

    name: str
    zone: str
    starts: str
    ends: str


class NewForm(Form):
    attempt: uuid.UUID


class State(StrEnum):
    UPCOMING = "upcoming"
    LIVE = "live"
    ENDED = "ended"
    CLOSED = "closed"


class View(BaseModel):
    """A party as its owner sees it, the hours by the clock of its zone; ``kept`` --
    how long its music is."""

    id: uuid.UUID
    name: str
    zone: str
    starts: str
    ends: str
    kept: str
    state: State


class Views(BaseModel):
    parties: list[View]


def _state(party: Party, now: datetime) -> State:
    if now < party.starts_at:
        return State.UPCOMING
    if now < party.ends_at:
        return State.LIVE
    return State.CLOSED if is_closed(party, now) else State.ENDED


def _view(party: Party, now: datetime) -> View:
    place = ZoneInfo(party.zone)
    return View(
        id=party.id,
        name=party.name,
        zone=party.zone,
        starts=clock_of(party.starts_at, place),
        ends=clock_of(party.ends_at, place),
        kept=clock_of(kept_until(party), place),
        state=_state(party, now),
    )


def _plan(form: Form, now: datetime) -> Plan:
    plan = make_plan(
        name=form.name, zone=form.zone, starts=form.starts, ends=form.ends, now=now
    )
    if isinstance(plan, Plan):
        return plan
    raise invalid_fields(plan)


async def _many(session: AsyncSession, owner_id: uuid.UUID, now: datetime) -> bool:
    """Has the person as many parties that are not over as one may."""
    unfinished = await session.scalar(
        select(func.count())
        .select_from(Party)
        .where(Party.owner_id == owner_id, Party.ends_at > now)
    )
    return unfinished is None or unfinished >= UNFINISHED_MOST


def _too_many() -> AppError:
    return AppError(ErrorClass.CONFLICT, "Too many parties that are not over")


@router.get("")
async def every(
    person: Annotated[Person, Depends(AnyPerson())],
    session: Annotated[AsyncSession, Depends(get_db_reader)],
) -> Views:
    """First what is not over, the nearest above; then the ended, the last above."""
    rows = (
        await session.execute(
            select(Party, func.now())
            .where(Party.owner_id == person.id)
            .order_by(Party.starts_at, Party.id)
        )
    ).all()
    views = [_view(party, now) for party, now in rows]
    over = (State.ENDED, State.CLOSED)
    ahead = [each for each in views if each.state not in over]
    ended = [each for each in views if each.state in over]
    return Views(parties=ahead + ended[::-1])


@router.post("", status_code=201)
async def create(
    form: NewForm,
    person: Annotated[Person, Depends(AnyPerson())],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    response: Response,
) -> View:
    """A new party; the same ``attempt`` again is the party it has made."""
    now = await hold_person(session, person.id)
    mine = select(Party).where(Party.owner_id == person.id)
    made = await session.scalar(mine.where(Party.attempt == form.attempt))
    if made is not None:
        response.status_code = 200
        return _view(made, now)
    plan = _plan(form, now)
    if await _many(session, person.id, now):
        raise _too_many()
    party = Party(
        id=uuid.uuid4(),
        owner_id=person.id,
        attempt=form.attempt,
        name=plan.name,
        zone=plan.zone,
        starts_at=plan.starts_at,
        ends_at=plan.ends_at,
    )
    session.add(party)
    return _view(party, now)


@router.get("/{party_id}")
async def one(seen: Annotated[Seen, Depends(PartyRead())]) -> View:
    return _view(seen.party, seen.now)


@router.put("/{party_id}")
async def change(
    form: Form, held: Annotated[Held, Depends(PartyWrite(owner_first=True))]
) -> View:
    party = held.party
    before = _view(party, held.now)
    if before.state is State.CLOSED:
        raise AppError(ErrorClass.CONFLICT, "The music of the party is gone")
    if (form.zone, form.starts, form.ends) == (before.zone, before.starts, before.ends):
        name = checked_name(form.name)
        if isinstance(name, Fault):
            raise invalid_fields({"name": name})
        party.name = name
        return _view(party, held.now)
    plan = _plan(form, held.now)
    if before.state is State.ENDED and await _many(
        held.session, party.owner_id, held.now
    ):
        raise _too_many()
    if before.state is State.ENDED and plan.starts_at != party.starts_at:
        await queue.anew(held)
    party.name, party.zone = plan.name, plan.zone
    party.starts_at, party.ends_at = plan.starts_at, plan.ends_at
    return _view(party, held.now)


@router.delete("/{party_id}", status_code=204)
async def remove(
    held: Annotated[Held, Depends(PartyWrite())],
    core: Annotated[Core, Depends(get_core)],
    after: BackgroundTasks,
) -> None:
    """For good, whatever its state, and its music with it."""
    left = await places.forget(held)
    await held.session.delete(held.party)
    after.add_task(places.sweep_due, core, left)
