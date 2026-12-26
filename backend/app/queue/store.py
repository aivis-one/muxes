"""The queue in the database: who changes it, and how it is read.

ONE WAY TO CHANGE IT: ``_apply`` reads the state, asks ``app/queue/order.py`` what it
is after the change, and writes the difference, in the transaction of ``Held``, the
party under its lock. Whoever comes there:

- ``act`` -- a command: of the screen, of the remote;
- ``enter`` -- a track is found good (``app/music/jobs.py``), a guest's the host said
  yes to in its own way; or is of the starter set, good beforehand
  (``app/starter/give.py``);
- ``tuned`` -- a beat grid of the party's track is known, or is another;
- ``leave`` -- tracks go (``app/music/places.py``);
- ``anew`` -- the party is held once more (``app/parties/router.py``).

``reach`` alone goes past it: how far the screen is in what sounds is no matter of the
order, and moves no version.

``wear`` changes no queue but what the screen is shown beside it, so the version is its
too; and it is that of ``app/grid/jobs.py``, when a track has a beat to be mixed on, or
another file.

A read, ``look``, takes no lock and writes nothing: whatever it shows was made by the
last change.

THE VERSION of a party grows when what the screen is shown is another, and only then; it
never goes back. A shuffle beyond the nearest three leaves it as it is.

KNOWN CEILING: one ``file`` of a screen, and the track is no good for ever.
1. Mechanism: the screen says it cannot play a file, and the verdict of the track
   becomes ``unplayable`` with no second look, though ``worker`` found it good. A
   screen that is broken itself says it of every track in turn.
2. Status: acknowledged by design.
3. Card: none -- the dispatcher's answer to the gate of MX-9.
4. Trigger: three refusals of one party running with nothing begun between them: in
   the log, ``queue.refused`` three times with no ``queue.started``. It is the screen
   that is broken then, not the files.
5. Fix: the refusal is kept in the queue and not in the verdict, and is forgotten
   when the party is held once more.
6. Rejected: to offer the track again by itself, as the donor does -- there a file
   may be half copied, here it was measured whole.
"""

import logging
import secrets
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import (
    ScalarSelect,
    case,
    delete,
    exists,
    false,
    func,
    insert,
    literal,
    select,
    true,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.guests.models import Guest, Offer
from app.music.measure import Verdict
from app.music.models import StarterFile, Track
from app.parties.locks import Held
from app.parties.models import Party
from app.parties.term import is_closed
from app.queue.models import PlayingRow, TurnRow
from app.queue.order import (
    ARRANGES,
    Anew,
    Answer,
    Ask,
    Change,
    Command,
    Enter,
    Failed,
    Leave,
    Playing,
    Started,
    State,
    Tuned,
    Turn,
    after,
)
from app.queue.tempo import Tempo, tempo_of

logger = logging.getLogger(__name__)

AHEAD = 3
"""How many tracks the screen has beforehand."""


# -- the change ------------------------------------------------------------------------


async def _load(held: Held) -> tuple[State, list[int]]:
    """The queue as it is, and the places of its turns."""
    session, party_id = held.session, held.party.id
    rows = (
        await session.execute(
            select(
                TurnRow.track_id,
                TurnRow.play,
                TurnRow.heard,
                TurnRow.nth,
                TurnRow.asked,
                TurnRow.place,
            )
            .where(TurnRow.party_id == party_id)
            .order_by(TurnRow.place)
        )
    ).all()
    sounds = (
        await session.execute(
            select(
                PlayingRow.track_id,
                PlayingRow.play,
                PlayingRow.skip,
                exists().where(Track.id == PlayingRow.track_id),
            ).where(PlayingRow.party_id == party_id)
        )
    ).one_or_none()
    playing = None
    if sounds is not None:
        track, play, skip, there = sounds
        playing = Playing(track=track, play=play, skip=skip, there=there)
    turns = tuple(
        Turn(track, play, nth=(nth or 0) if heard else None, asked=asked)
        for track, play, heard, nth, asked, _ in rows
    )
    return (
        State(turns=turns, playing=playing, mix=held.party.mix),
        [place for *_, place in rows],
    )


async def _tempos(held: Held) -> dict[uuid.UUID, Tempo]:
    """Of every good track of the party. The grid of a track of the starter set is the
    set's, one for all: when it comes nobody is told, and it is found here at the next
    change."""
    rows = await held.session.execute(
        select(
            Track.id,
            func.coalesce(Track.grid, StarterFile.grid),
            func.coalesce(Track.exact, StarterFile.exact, false()),
        )
        .outerjoin(StarterFile, StarterFile.id == Track.starter_id)
        .where(Track.party_id == held.party.id, Track.verdict == Verdict.OK)
    )
    return {track: tempo_of(grid, exact=exact) for track, grid, exact in rows}


def _places(state: State, had: dict[uuid.UUID, int]) -> list[int]:
    """A place for each turn, growing: its own while that will do."""
    found: list[int] = []
    last = -1
    for turn in state.turns:
        own = had.get(turn.track, -1)
        last = own if own > last else last + 1
        found.append(last)
    return found


async def _write_turns(
    held: Held, before: State, places: list[int], state: State
) -> None:
    """Only the rows that are others now."""
    session = held.session
    left = {each.track for each in state.turns}
    if gone := [each.track for each in before.turns if each.track not in left]:
        await session.execute(
            delete(TurnRow).where(
                TurnRow.party_id == held.party.id, TurnRow.track_id.in_(gone)
            )
        )
    was = {
        turn.track: (turn, place)
        for turn, place in zip(before.turns, places, strict=True)
    }
    own = {track: place for track, (_, place) in was.items()}
    new: list[dict[str, object]] = []
    changed: list[dict[str, object]] = []
    for turn, place in zip(state.turns, _places(state, own), strict=True):
        if was.get(turn.track) == (turn, place):
            continue
        row = {
            "track_id": turn.track,
            "party_id": held.party.id,
            "play": turn.play,
            "heard": turn.heard,
            "nth": turn.nth,
            "asked": turn.asked,
            "place": place,
        }
        (changed if turn.track in was else new).append(row)
    if changed:
        await session.execute(update(TurnRow), changed)
    if new:
        await session.execute(insert(TurnRow), new)


async def _write_playing(held: Held, was: Playing | None, now: Playing | None) -> None:
    session, party_id = held.session, held.party.id
    mine = PlayingRow.party_id == party_id
    if was is not None and now is not None and was.play == now.play:
        if was.skip != now.skip:
            await session.execute(update(PlayingRow).where(mine).values(skip=now.skip))
        return
    if was is not None:
        await session.execute(delete(PlayingRow).where(mine))
    if now is not None:
        copied = ["title", "artist", "sound_from", "sound_to", "loudness"]
        track = select(
            Track.party_id,
            Track.id,
            literal(now.play),
            literal(now.skip),
            *(getattr(Track, name) for name in copied),
        ).where(Track.id == now.track, Track.party_id == party_id)
        columns = ["party_id", "track_id", "play", "skip", *copied]
        await session.execute(insert(PlayingRow).from_select(columns, track))


def _seen(state: State) -> object:
    """What of the state the screen is shown. A track once good does not change."""
    return state.playing, [each.play for each in state.turns[:AHEAD]]


async def _apply(held: Held, change: Change) -> tuple[State, State, Answer]:
    """The state before, the state after, and what the change did."""
    before, places = await _load(held)
    tempos = await _tempos(held) if isinstance(change, ARRANGES) else None
    state, answer = after(before, change, secrets.randbits(128), tempos)
    if state != before:
        await _write_turns(held, before, places, state)
        await _write_playing(held, before.playing, state.playing)
        held.party.mix = state.mix
        if _seen(state) != _seen(before):
            held.party.version += 1
    return before, state, answer


async def act(held: Held, command: Command) -> Answer:
    """A command of the screen or of the remote. The hours of the party are not asked:
    what sounds, sounds. One that is closed is not changed."""
    if is_closed(held.party, held.now):
        return Answer.PASSED
    before, state, answer = await _apply(held, command)
    if answer is Answer.DONE and isinstance(command, Started):
        _say(held, logging.INFO, "started", command.play)
    if answer is Answer.DONE and isinstance(command, Failed):
        left = {each.track for each in state.turns}
        await held.session.execute(
            update(Track)
            .where(
                Track.party_id == held.party.id,
                Track.id.in_([t.track for t in before.turns if t.track not in left]),
            )
            .values(verdict=Verdict.UNPLAYABLE)
        )
        _say(held, logging.WARNING, "refused", command.play)
    return answer


def _say(held: Held, level: int, what: str, play: uuid.UUID) -> None:
    logger.log(
        level,
        "the screen: %s",
        what,
        extra={
            "event": f"queue.{what}",
            "ctx": {"party": str(held.party.id), "play": str(play)},
        },
    )


async def enter(held: Held, tracks: Collection[uuid.UUID]) -> None:
    """The tracks of the party are good: whoever writes the verdict ``ok`` calls this
    after it, in the same transaction. One that is not good does not enter. Many come
    at once: each call reads the queue and arranges it."""
    good = select(Track.id).where(
        Track.id.in_(tracks),
        Track.party_id == held.party.id,
        Track.verdict == Verdict.OK,
    )
    there = set(await held.session.scalars(good))
    if not there:
        return
    of_guests = (
        await held.session.execute(
            select(Offer.track_id, Offer.asked)
            .where(
                Offer.party_id == held.party.id,
                Offer.track_id.in_(there),
                Offer.asked.is_not(None),
            )
            .order_by(Offer.asked)
        )
    ).all()
    own = there - {track for track, _ in of_guests}
    if own:
        await _apply(held, Enter([each for each in tracks if each in own]))
    for track, asked in of_guests:
        if track is not None and asked is not None:
            await _apply(held, Ask(track, asked))


async def tuned(held: Held) -> None:
    """A beat grid of the party's track is written, or taken away: whoever does that
    calls this after it, in the same transaction, once for however many. A track that
    is not in the queue, and a party that is closed, change nothing."""
    if not is_closed(held.party, held.now):
        await _apply(held, Tuned())


async def leave(held: Held, tracks: Collection[uuid.UUID]) -> None:
    """The tracks go: whoever deletes their rows calls this before it."""
    await _apply(held, Leave(tracks))


async def reach(held: Held, play: uuid.UUID, second: float) -> None:
    """The screen is at ``second`` of what sounds. It only goes forward -- a word that
    was long on its way takes nobody back -- and not past the end. A playing that is
    over is nothing. A place that is the same tells that the music stands: nobody
    listens (``app/mc/plan.py``)."""
    if is_closed(held.party, held.now):
        return
    far = func.greatest(PlayingRow.second, func.least(second, PlayingRow.sound_to))
    await held.session.execute(
        update(PlayingRow)
        .where(PlayingRow.party_id == held.party.id, PlayingRow.play == play)
        .values(
            second=far, heard_at=case((far > PlayingRow.second, held.now), else_=None)
        )
        .execution_options(synchronize_session=False)
    )


async def anew(held: Held) -> None:
    """The party is held once more, and nothing of it was heard."""
    await _apply(held, Anew())


async def wear(held: Held, *, look: str | None, light: str | None) -> bool:
    """Another look, another light, or both; what is ``None`` stays. The names are good
    already (``app/parties/looks.py``). ``False`` -- it is worn."""
    party = held.party
    look, light = look or party.look, light or party.light
    if (look, light) == (party.look, party.light):
        return False
    party.look, party.light = look, light
    party.version += 1
    return True


# -- what is seen ----------------------------------------------------------------------


@dataclass(frozen=True)
class Item:
    """One playing of a track. ``there`` -- the party has the track, and its file can
    be asked for. ``guest`` -- the name of the one it is of, ``""`` when it may not be
    shown; ``None`` -- of no guest."""

    play: uuid.UUID
    track: uuid.UUID
    guest: str | None
    title: str
    artist: str
    sound_from: float
    sound_to: float
    loudness: float
    there: bool


@dataclass(frozen=True)
class View:
    """``skip`` -- the screen is asked to leave what is playing; ``second`` -- how far
    it is there. ``mix`` -- what a ``Shuffle`` must bring."""

    version: int
    mix: int
    playing: Item | None
    skip: bool
    next: tuple[Item, ...]
    look: str
    light: str
    second: float = 0


class _Kept(Protocol):
    """A row of a turn with its track, or of what sounds: both have the same."""

    @property
    def play(self) -> uuid.UUID: ...
    @property
    def track_id(self) -> uuid.UUID: ...
    @property
    def title(self) -> str: ...
    @property
    def artist(self) -> str: ...
    @property
    def sound_from(self) -> float: ...
    @property
    def sound_to(self) -> float: ...
    @property
    def loudness(self) -> float: ...


def _item(row: _Kept, guest: str | None, *, there: bool) -> Item:
    return Item(
        play=row.play,
        track=row.track_id,
        guest=guest,
        title=row.title,
        artist=row.artist,
        sound_from=row.sound_from,
        sound_to=row.sound_to,
        loudness=row.loudness,
        there=there,
    )


def _guest_of(track: InstrumentedAttribute[uuid.UUID]) -> ScalarSelect[str]:
    """Who offered the track; nobody, once the offer is not kept any more. The name is
    not with the track: it goes when the guest does."""
    return (
        select(Guest.name)
        .join(Offer, Offer.guest_id == Guest.id)
        .where(Offer.track_id == track)
        .limit(1)
        .scalar_subquery()
    )


async def look(
    session: AsyncSession, party_id: uuid.UUID, *, owner_id: uuid.UUID | None
) -> View | None:
    """The queue as it is; ``None`` and ``owner_id`` as of ``hold_party``. ONE
    statement: of two, the second may see a later change than the first, and a screen
    would take the old version for the new queue."""
    nearest = (
        select(
            TurnRow.play,
            TurnRow.place,
            Track.id.label("track_id"),
            Track.title,
            Track.artist,
            Track.sound_from,
            Track.sound_to,
            Track.loudness,
            _guest_of(TurnRow.track_id).label("guest"),
        )
        .join(Track, Track.id == TurnRow.track_id)
        .where(TurnRow.party_id == Party.id)
        .order_by(TurnRow.place)
        .limit(AHEAD)
        .correlate(Party)
        .lateral("nearest")
    )
    there = exists().where(Track.id == PlayingRow.track_id).correlate(PlayingRow)
    query = (
        select(
            *(Party.version, Party.mix, Party.look, Party.light),
            PlayingRow,
            there.label("there"),
            _guest_of(PlayingRow.track_id).label("whose"),
            nearest,
        )
        .outerjoin(PlayingRow, PlayingRow.party_id == Party.id)
        .outerjoin(nearest, true())
        .where(Party.id == party_id)
        .order_by(nearest.c.place)
        .execution_options(populate_existing=True)
    )
    if owner_id is not None:
        query = query.where(Party.owner_id == owner_id)
    rows = (await session.execute(query)).all()
    if not rows:
        return None
    first = rows[0]
    sounds: PlayingRow | None = first.PlayingRow
    return View(
        version=first.version,
        mix=first.mix,
        playing=None
        if sounds is None
        else _item(sounds, first.whose, there=first.there),
        skip=sounds is not None and sounds.skip,
        next=tuple(
            _item(row, row.guest, there=True) for row in rows if row.play is not None
        ),
        look=first.look,
        light=first.light,
        second=0 if sounds is None else sounds.second,
    )
