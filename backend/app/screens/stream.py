"""What a screen is told: the stream of its party, as server-sent events.

- ``snapshot`` -- all the screen needs, whole (``frontend/src/screen/form.ts``): the
  state of the party, what sounds, the nearest three, each with a link to its file.
  The first comes at once, another at every change. It has no number: a page has one
  stream, and what comes later in it is newer. The page counts them itself. ``stage``
  -- the number of the stage now, for whoever will take it. ``said`` of a track -- its
  name as the fly may say it; ``winter`` -- the phrases of the New Year are in season;
  ``invite`` -- where the code on the screen leads a guest, none when the party is over.
  ``file`` of a track -- which file it is, another when a better one took its place
  (``app/grid``); ``grid`` -- its beat, or ``None``: it is not sure, or the screen
  cannot seek in the file to the sample;
- ``skip`` -- ``{play}``: to leave that playing; after every snapshot until the screen
  has left it, so a line that was down has lost nothing;
- ``rehearse`` -- ``{id, at}``: the scene of midnight, once for an ``id``, to the screen
  that has the stage and to no other (``app/remote/rehearsal.py``). ``at`` is when it
  was pressed, by the clock of ``now``: a line that stood may bring it late;
- ``lines`` -- what a model has written for the fly, and how she speaks now
  (``app/mc/lines.py``): to the screen that has the stage, whole, at every change;
- ``end`` -- ``{why}``, the last one: ``End``. The screen does not come back by itself.

A name the page does not know it passes by: there is room for more commands. A comment,
``: alive``, comes every ``ALIVE_S``: the machine's nginx cuts a silent answer after
120 s (``primer.yaml``), and a page that hears nothing knows that the line is dead.

HOW IT LEARNS OF A CHANGE: it asks the database once ``POLL_S``, for ``app`` and
``worker`` both write there, and a party begins and ends with nobody writing at all.
First a mark, one short query of single rows; the snapshot is read when the mark is
another. The mark is read before the snapshot: a change between them is in the
snapshot already, or is another mark a second later. Between two asks nothing is held,
neither a connection nor a lock, and nothing is ever written.

A LINK is good for ``LINK_S``. One in the hands of a screen may lie there long, so a
snapshot with fresh ones comes every ``FRESH_S`` whatever happens.

IT ENDS WITH NO WORD when the page came again by another stream, when the database does
not answer and when the process is stopping (``ended_by_sigterm``): the page comes back.
"""

import asyncio
import json
import logging
import random
import signal
import threading
import time
import uuid
from collections.abc import AsyncIterator, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from types import FrameType
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from app.core.state import Core
from app.mc import lines, titles
from app.music import places
from app.music.models import Gridded, StarterFile, Track
from app.parties.looks import LOOKS
from app.parties.models import Party
from app.parties.term import State, state_of
from app.queue import store
from app.queue.models import PlayingRow
from app.queue.store import Item, View
from app.screens.crowd import Crowd, Listener
from app.screens.passes import opens

logger = logging.getLogger(__name__)

POLL_S = 1.0
ALIVE_S = 15.0
LINK_S = 3600
FRESH_S = 1800.0


class End(StrEnum):
    """Why there is nothing more to listen to."""

    ELSEWHERE = "elsewhere"
    """Another screen has the stage."""
    REVOKED = "revoked"
    DELETED = "deleted"
    CLOSED = "closed"


@dataclass(frozen=True)
class Midnight:
    """The midnight of a New Year: its moment and the year that begins."""

    at: datetime
    year: int


def moment_of(party: Party) -> Midnight | None:
    """The one by the clock of the party's place within its hours, both ends of them
    included; no party is so long as to have two."""
    zone = ZoneInfo(party.zone)
    year = party.ends_at.astimezone(zone).year
    at = datetime(year, 1, 1, tzinfo=zone).astimezone(UTC)
    if party.starts_at <= at <= party.ends_at:
        return Midnight(at, year)
    return None


def midnight_of(party: Party) -> Midnight | None:
    """The one this party keeps: none when the owner has switched it off. The one place
    that looks at the switch: the screen, the remote and the words of the fly go by
    this."""
    return moment_of(party) if party.midnight else None


WINTER = (12, 15)
SPRING = (1, 15)


def is_winter(now: datetime, zone: str) -> bool:
    """From 15 December to 14 January, by the clock of the party's place."""
    here = now.astimezone(ZoneInfo(zone))
    return (here.month, here.day) >= WINTER or (here.month, here.day) < SPRING


@dataclass(frozen=True)
class Mark:
    """What of the party a snapshot depends on, short of the queue itself, which
    ``version`` stands for. ``second`` is for a screen with no stage: it may go on from
    there at any moment, and the one that has the stage knows it best."""

    version: int
    state: State
    midnight: Midnight | None
    winter: bool
    guest_code: str | None
    stage: int
    second: float | None


async def _mark(
    core: Core, party_id: uuid.UUID, token_hash: bytes, stage: int | None
) -> Mark | End:
    query = (
        select(
            Party,
            func.now(),
            PlayingRow.second,
            opens(Party.id, token_hash),
        )
        .outerjoin(PlayingRow, PlayingRow.party_id == Party.id)
        .where(Party.id == party_id)
    )
    async with core.sessions() as session:
        row = (await session.execute(query)).one_or_none()
    if row is None:
        return End.DELETED
    party, now, second, good = row
    if not good:
        return End.REVOKED
    state = state_of(party, now)
    if state is State.CLOSED:
        return End.CLOSED
    if stage is not None and stage != party.stage:
        return End.ELSEWHERE
    return Mark(
        version=party.version,
        state=state,
        midnight=midnight_of(party),
        winter=is_winter(now, party.zone),
        guest_code=None if state is State.ENDED else party.guest_code,
        stage=party.stage,
        second=second if stage is None else None,
    )


COUNTED = (
    *("firstBeat", "beatInterval", "downbeat", "barInterval"),
    *("phraseAnchor", "phraseInterval", "inBorders", "outBorders"),
)
"""What of a grid the screen reads (``readPiece`` of ``form.ts``)."""


def _piece(grid: Mapping[str, object]) -> dict[str, object]:
    return {name: grid[name] for name in COUNTED if name in grid}


def grid_of(row: Gridded) -> dict[str, object] | None:
    """The beat of the file as the screen has it."""
    grid = row.grid
    if grid is None or row.exact is not True:
        return None
    if "beatInterval" in grid:
        return _piece(grid)
    entry, leave = grid.get("entry"), grid.get("exit")
    if isinstance(entry, dict) and isinstance(leave, dict):
        return {"entry": _piece(entry), "exit": _piece(leave)}
    return None


@dataclass(frozen=True)
class Sounding:
    """The file of a track, and its beat: read at once, so of one another."""

    place: places.File
    grid: dict[str, object] | None


def sounding(track: Track, starter: StarterFile | None) -> Sounding:
    place = places.file_of(track, starter.file_id if starter else None)
    return Sounding(place, grid_of(starter or track))


Files = Mapping[uuid.UUID, Sounding]


async def _read(core: Core, party_id: uuid.UUID) -> tuple[View | None, Files]:
    """The queue, and where the file of each track of it is."""
    async with core.sessions() as session:
        view = await store.look(session, party_id, owner_id=None)
        if view is None:
            return None, {}
        shown = [*view.next, *([view.playing] if view.playing else [])]
        tracks = [each.track for each in shown]
        found = await session.execute(
            select(Track, StarterFile)
            .outerjoin(StarterFile, StarterFile.id == Track.starter_id)
            .where(Track.party_id == party_id, Track.id.in_(tracks))
        )
        return view, {track.id: sounding(track, starter) for track, starter in found}


async def _entry(core: Core, files: Files, item: Item) -> dict[str, object]:
    """An ``Entry`` of the form; the link is ``None`` when the track is no more."""
    file = files.get(item.track)
    link = None if file is None else await core.storage.link(*file.place, LINK_S)
    return {
        "play": str(item.play),
        "track": str(item.track),
        "title": item.title,
        "artist": item.artist,
        "said": titles.said(item.artist, item.title),
        "guest": item.guest,
        "from": item.sound_from,
        "to": item.sound_to,
        "loudness": item.loudness,
        "link": link,
        "file": str(item.track if file is None else file.place[1]),
        "grid": None if file is None else file.grid,
    }


async def _snapshot(
    core: Core, mark: Mark, view: View, files: Files
) -> dict[str, object]:
    playing = None
    if view.playing is not None:
        entry = await _entry(core, files, view.playing)
        playing = {**entry, "second": view.second}
    midnight = None
    if mark.midnight is not None:
        at = int(mark.midnight.at.timestamp() * 1000)
        midnight = {"at": at, "year": mark.midnight.year}
    return {
        "state": mark.state.value,
        "look": {
            "flies": LOOKS[view.look].flies,
            "scene": LOOKS[view.look].scene,
            "light": view.light,
        },
        "playing": playing,
        "next": [await _entry(core, files, each) for each in view.next],
        "midnight": midnight,
        "winter": mark.winter,
        "invite": None
        if mark.guest_code is None
        else f"{core.settings.telegram_bot_url}?start={mark.guest_code}",
        "stage": mark.stage,
        "now": time.time_ns() // 1_000_000,
    }


def _event(name: str, data: Mapping[str, object]) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


async def tell(
    core: Core, listener: Listener, token_hash: bytes, stage: int | None
) -> AsyncIterator[str]:
    """The events of one stream (module docstring). ``stage`` -- the one the page has;
    none, and it only looks."""
    crowd = core.crowd
    shown: Mark | None = None
    written: dict[str, object] | None = None
    sent = said = -float("inf")
    # The screens that came back together after a restart do not ask together for ever.
    pause = random.random() * POLL_S  # noqa: S311
    while crowd.has(listener) and not crowd.closing.is_set():
        try:
            mark = await _mark(core, listener.party, token_hash, stage)
            if isinstance(mark, End):
                yield _event("end", {"why": mark.value})
                return
            view: View | None = None
            files: Files = {}
            if mark != shown or crowd.clock() - sent >= FRESH_S:
                view, files = await _read(core, listener.party)
            fresh = written
            if stage is not None:
                async with core.sessions() as session:
                    fresh = await lines.for_screen(session, listener.party)
        except (SQLAlchemyError, OSError):
            logger.warning(
                "the database does not answer a screen",
                extra={"event": "screen.unanswered"},
            )
            return
        now = crowd.clock()
        if view is not None:
            shown, sent, said = mark, now, now
            yield _event("snapshot", await _snapshot(core, mark, view, files))
            if view.skip and view.playing is not None:
                yield _event("skip", {"play": str(view.playing.play)})
        elif now - said >= ALIVE_S:
            said = now
            yield ": alive\n\n"
        if fresh is not None and fresh != written:
            written, said = fresh, now
            yield _event("lines", fresh)
        # The mark has just said that the stage is its own. The page may have come again
        # meanwhile: then the press is for its new stream.
        if stage is not None and crowd.has(listener):
            press = core.rehearsals.take(listener.party)
            if press is not None:
                yield _event("rehearse", {"id": str(press.id), "at": press.pressed_at})
        try:
            await asyncio.wait_for(crowd.closing.wait(), pause)
        except TimeoutError:
            pause = POLL_S


class Stream(StreamingResponse):
    """The answer; the listener leaves with it, however it ends -- before its first
    byte too."""

    media_type = "text/event-stream"

    def __init__(
        self, core: Core, listener: Listener, token_hash: bytes, stage: int | None
    ) -> None:
        super().__init__(
            tell(core, listener, token_hash, stage),
            headers={"Cache-Control": "no-store"},
        )
        self._crowd, self._listener = core.crowd, listener

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._crowd.leave(self._listener)


@contextmanager
def ended_by_sigterm(crowd: Crowd) -> Iterator[None]:
    """Streams end when the process is told to stop. uvicorn waits for every answer
    before the end of the lifespan and tells nobody that it waits: an open stream would
    hold a rollout until the process is killed. So its own handler of the signal is
    called after ours. Outside the main thread there is no signal to hear."""
    former = signal.getsignal(signal.SIGTERM)
    if threading.current_thread() is not threading.main_thread() or not callable(
        former
    ):
        yield
        return
    loop = asyncio.get_running_loop()

    def stop(number: int, frame: FrameType | None) -> None:
        loop.call_soon_threadsafe(crowd.closing.set)
        former(number, frame)

    signal.signal(signal.SIGTERM, stop)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, former)
