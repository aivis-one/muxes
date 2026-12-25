"""Lines for the fly, asked of a language model beforehand: the loop of ``worker``.

THE WAY OF A LINE. ``ask`` takes a place for it and writes a letter to comms, both in
one transaction, so a process that dies between has neither or both.
``app/guests/post.py`` sends the letter. comms alone speaks to the model; its answer is
read by the number of the line, once a second, and judged (``app/mc/answer.py``). It is
ready for the screen (``app/mc/lines.py``), or its place is given back and the fly says
a ready phrase: nothing is asked again in other words. Neither a lock nor a connection
is held while a model thinks.

WHAT IS LATE. comms does not begin a request older than ``answer_s``, and here nobody
waits for one longer. That stops no call which is on its way: it holds one of the places
of its lane in comms for up to two minutes, and there are two for all the parties. So,
when the answers stop coming, ``Breath`` stops the questions as well, for longer and
longer, and then lets one through.

IN TURN. A party has one question at a time, and the party that was served longest ago
is the first: one cannot take both places. ``asked_at_once`` is a little above the
places of comms, for the way there and back takes a second or two.

Nothing of a letter, of an answer or of a title is in the log."""

import json
import logging
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.state import Stores
from app.guests.comms import Inbound, InboundError, Reply
from app.guests.models import Letter
from app.mc import titles
from app.mc.answer import Answer, Usage, Why, read
from app.mc.lines import SAID
from app.mc.models import Line, Outcome, Stage
from app.mc.plan import Sight, Want, sights, want
from app.mc.settings import MC
from app.parties.locks import Held, hold_party
from app.queue import store as queue
from app.screens.stream import is_winter

logger = logging.getLogger(__name__)

TYPE = "mc.line"
"""Of ``comms-profile/types.yaml``, which names the model and the lane."""
GOOD = "good"
OF_EDGE = {"mild": "LIGHT", "harsh": "HARSH"}
"""The part of the book for an edge. The usual one is what the others change."""
FAILURES = 2
"""So many running, and the answers have stopped."""
PAUSE_LEAST_S, PAUSE_MOST_S = 10.0, 300.0
MODEL_LONGEST = 100


@dataclass
class Breath:
    """How many questions may be on their way now."""

    clock: Callable[[], float] = time.monotonic
    _failed: int = 0
    _until: float = field(default=-float("inf"))

    def most(self) -> int:
        if self._failed < FAILURES:
            return MC.asked_at_once
        return 1 if self.clock() >= self._until else 0

    def answered(self) -> None:
        self._failed = 0

    def failed(self) -> None:
        self._failed += 1
        if self._failed >= FAILURES:
            pause = PAUSE_LEAST_S * 2.0 ** min(self._failed - FAILURES, 16)
            self._until = self.clock() + min(pause, PAUSE_MOST_S)


# -- the question ----------------------------------------------------------------------


def facts(sight: Sight, wanted: Want, before: list[str]) -> str:
    """What the model is told of the show. Names are other people's text: they are
    strings of JSON, and with no sign in them that could close the block."""
    about: dict[str, object] = {
        "event": "track_start" if wanted.section == "track" else "between",
        "kind": "bold" if wanted.bold else "friendly",
    }
    if wanted.name:
        about["now"] = wanted.name
    if wanted.section in ("near", "after"):
        about["midnight"] = {"near": "soon", "after": "passed"}[wanted.section]
    if before:
        about["you_said_before"] = before
    data = json.dumps(about, ensure_ascii=False)
    for sign in "<>&":
        data = data.replace(sign, f"\\u{ord(sign):04x}")
    return f"<data>\n{data}\n</data>"


def messages(
    book: Mapping[str, str], *, edge: str, winter: bool, data: str
) -> list[dict[str, object]]:
    """The book first, for it is the same from one question to the next, and the
    provider is asked to keep it for an hour: read from there it is ten times cheaper.
    One that does not know the mark passes it by."""
    kept = {"type": "ephemeral", "ttl": "1h"}
    season = book["WINTER" if winter else "ANYTIME"]
    system = [
        {"type": "text", "text": f"{one}\n\n{two}".strip(), "cache_control": kept}
        for one, two in (
            (book["COMMON"], season),
            (book["SCREEN"], book.get(OF_EDGE.get(edge, ""), "")),
        )
    ]
    return [{"role": "system", "content": system}, {"role": "user", "content": data}]


async def _said(session: AsyncSession, party_id: uuid.UUID) -> list[str]:
    """What the party has heard of a model, or is to hear: the last at the end."""
    query = (
        select(Line.text)
        .where(Line.party_id == party_id, Line.text.is_not(None))
        .order_by(func.coalesce(Line.shown_at, Line.asked_at).desc())
        .limit(SAID)
    )
    return [each for each in await session.scalars(query) if each][::-1]


async def _place(held: Held, book: Mapping[str, str]) -> bool:
    """Under the lock: does the party need a line still, is there a place for it, and
    the question. ``False`` -- it does not."""
    session, party = held.session, held.party
    found = await sights(session, party.id)
    wanted = want(found[0]) if found else None
    if wanted is None:
        return False
    (sight,) = found
    near = [sight.heard.play, *([sight.coming.play] if sight.coming else [])]
    await session.execute(
        delete(Line).where(
            Line.party_id == party.id, Line.stage == Stage.LOST, Line.play.not_in(near)
        )
    )
    data = facts(sight, wanted, await _said(session, party.id))
    until = held.now + timedelta(seconds=MC.answer_s)
    line = Line(
        id=uuid.uuid4(),
        party_id=party.id,
        play=wanted.play,
        section=wanted.section,
        edge=party.edge,
        bold=wanted.bold,
        stage=Stage.ASKED,
        asked_at=held.now,
    )
    winter = is_winter(held.now, party.zone)
    asked: dict[str, object] = {
        "v": 1,
        "idempotency_key": str(line.id),
        "type": TYPE,
        "expiry_at": until.isoformat(),
        "llm": {
            "messages": messages(book, edge=party.edge, winter=winter, data=data),
            "params": dict(MC.params),
        },
    }
    session.add(line)
    session.add(Letter(event="notification_request", data=asked, until=until))
    party.asked += 1
    party.asked_at = held.now
    return True


async def ask(stores: Stores, book: Mapping[str, str], most: int) -> int:
    """No more questions than ``most``; how many there were."""
    if most <= 0:
        return 0
    async with stores.sessions() as session:
        found = [each.party.id for each in await sights(session) if want(each)]
    asked = 0
    for party_id in found:
        if asked >= most:
            break
        async with stores.sessions.begin() as session:
            held = await hold_party(session, party_id, owner_id=None)
            if held is not None and await _place(held, book):
                asked += 1
    return asked


# -- the answer ------------------------------------------------------------------------


@dataclass(frozen=True)
class Waiting:
    id: uuid.UUID
    party_id: uuid.UUID
    is_late: bool


async def _waiting(stores: Stores) -> list[Waiting]:
    late = Line.asked_at <= func.now() - timedelta(seconds=MC.answer_s)
    query = select(Line.id, Line.party_id, late).where(Line.stage == Stage.ASKED)
    async with stores.sessions() as session:
        rows = await session.execute(query.order_by(Line.asked_at))
        return [Waiting(*row) for row in rows]


async def _name_of(held: Held, line: Line) -> str | None:
    """The track the line is of; ``None`` -- it is of no use any more: its playing is
    over, or not among the next ones, or the edge is another."""
    view = await queue.look(held.session, held.party.id, owner_id=None)
    if view is None or line.edge != held.party.edge:
        return None
    sounds = [view.playing] if view.playing is not None and not view.skip else []
    near = [*sounds, *(view.next if line.section == "track" else ())]
    for item in near:
        if item.play == line.play:
            return titles.said(item.artist, item.title)
    return None


async def _count(session: AsyncSession, what: str, day: datetime) -> None:
    row = insert(Outcome).values(day=day.date(), what=what, count=1)
    await session.execute(
        row.on_conflict_do_update(
            index_elements=[Outcome.day, Outcome.what],
            set_={"count": Outcome.count + 1},
        )
    )


async def settle(stores: Stores, waits: Waiting, reply: Reply | None) -> str:
    """What came of the question, written; its word for the count. No reply is one that
    is late."""
    async with stores.sessions.begin() as session:
        held = await hold_party(session, waits.party_id, owner_id=None)
        if held is None:
            return Why.PASSED
        line = await session.get(Line, waits.id)
        if line is None or line.stage != Stage.ASKED:
            return Why.PASSED
        name = await _name_of(held, line)
        if reply is None or reply.body is None:
            answer = Answer(Why.LATE if reply is None else Why.FAILED, Usage())
        else:
            before = await _said(session, held.party.id)
            sober = MC.edges[line.edge].sober
            answer = read(reply.body, name=name or "", sober=sober, before=before)
        if isinstance(answer.said, Why):
            what: str = answer.said
            line.stage = Stage.LOST
        elif name is None:
            what = Why.PASSED
            await session.delete(line)
        else:
            what = GOOD
            line.stage, line.text = Stage.READY, answer.said
            line.model = reply.model[:MODEL_LONGEST] if reply and reply.model else None
            usage = answer.usage
            line.tokens_in, line.tokens_out = usage.tokens_in, usage.tokens_out
            line.tokens_cached, line.cost = usage.tokens_cached, usage.cost
        await _count(session, what, held.now)
        return what


async def hear(stores: Stores, comms: Inbound, breath: Breath) -> int:
    """The answers there are; how many questions still wait. When comms is silent those
    that are late are given up all the same, and it is said after them."""
    left = 0
    silent: InboundError | None = None
    for waits in await _waiting(stores):
        reply = None
        try:
            reply = await comms.reply(str(waits.id))
        except InboundError as error:
            silent = error
        if reply is None and not waits.is_late:
            left += 1
            continue
        what = await settle(stores, waits, reply)
        if reply is None or reply.body is None:
            breath.failed()
        else:
            breath.answered()
        logger.info(
            "a line for the fly: %s",
            what,
            extra={"event": "mc.line", "ctx": {"line": str(waits.id), "what": what}},
        )
    if silent is not None:
        raise silent
    return left


async def step(
    stores: Stores, comms: Inbound, book: Mapping[str, str], breath: Breath
) -> None:
    left = await hear(stores, comms, breath)
    await ask(stores, book, breath.most() - left)
