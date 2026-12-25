"""Which line a party needs now, if any.

``worker`` asks beforehand, for the screen never waits: one line to announce the track
that comes next, one to be said over the track that sounds. The second is asked for only
when there will be a moment for it before the track ends: without that every track would
leave one behind.

A TRACK A GUEST HAS SENT is not announced by a model: the phrases that do it name the
guest, and no name of a person goes out of the product.

NOBODY LISTENS, nobody is asked. That somebody does is known by the screen's word of
where it is: every few seconds, by the one that has the stage, and the second has grown
since the last word (``reach`` of ``app/queue/store.py``). A screen that is closed or
has no network says nothing; music that stands still -- stopped, in the scene of
midnight, in a rehearsal -- does not grow, and is seen by the first such word.

What is read here is read again under the lock of the party before anything is
written."""

import random
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import exists, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.guests.models import Offer
from app.mc import titles
from app.mc.lines import AHEAD
from app.mc.models import Interactive, Line, Stage
from app.mc.settings import MC
from app.music.models import Track
from app.parties.models import Party
from app.queue.models import PlayingRow, TurnRow
from app.screens.stream import midnight_of

HEARD = timedelta(seconds=30)
"""The word of a screen is good for so long."""
NEXT_AFTER_S = 15
"""A track is announced beforehand when the one before it has sounded so long: whoever
skips from one to another leaves no line behind."""
TRIES = 2
"""So many bad answers for one playing and one section, and it is let be."""
LASTS_S = 100
FADE_S = 10
"""A track sounds so long from its beginning, whatever its length, and its end is under
the next one (``PLAY_SECONDS`` of the screen). On the beat it may be left a little
earlier or later: what was asked for in vain then is given back."""
NEAR, AFTER = timedelta(minutes=20), timedelta(hours=6)
"""Of midnight, as the screen has them (``host.ts``)."""


@dataclass(frozen=True)
class Heard:
    """What sounds: ``at`` -- where it is now, ``ends`` -- where it ends, seconds of the
    file."""

    play: uuid.UUID
    name: str
    begins: float
    at: float
    ends: float


@dataclass(frozen=True)
class Coming:
    """The next track; ``of_guest`` -- one of the guests has sent it."""

    play: uuid.UUID
    name: str
    of_guest: bool = False


@dataclass(frozen=True)
class Kept:
    """A line that has its place, and was not shown."""

    play: uuid.UUID
    section: str
    edge: str
    asked: bool


@dataclass(frozen=True)
class Sight:
    """All of a party that matters here."""

    party: Party
    now: datetime
    heard: Heard
    coming: Coming | None
    kept: tuple[Kept, ...]
    lost: tuple[tuple[uuid.UUID, str], ...]
    """The playing and the section of each answer that was no good."""
    last: datetime | None
    """When a line of a model was shown last."""
    shown: int


@dataclass(frozen=True)
class Want:
    """``name`` -- of the track it is about, ``""`` when it may not be said."""

    play: uuid.UUID
    section: str
    name: str
    bold: bool


async def sights(
    session: AsyncSession, party_id: uuid.UUID | None = None
) -> list[Sight]:
    """The parties somebody listens to, each if a model may be asked for it at all: the
    one that was served longest ago is the first. ``party_id`` -- that one alone."""
    now = func.clock_timestamp()
    coming = (
        select(
            TurnRow.play.label("next_play"),
            Track.artist.label("next_artist"),
            Track.title.label("next_title"),
            exists().where(Offer.track_id == Track.id).label("next_of_guest"),
        )
        .join(Track, Track.id == TurnRow.track_id)
        .where(TurnRow.party_id == Party.id)
        .order_by(TurnRow.place)
        .limit(1)
        .correlate(Party)
        .lateral("coming")
    )
    of_party = Line.party_id == Party.id
    kept = (
        select(
            func.jsonb_agg(
                func.jsonb_build_array(Line.play, Line.section, Line.edge, Line.stage)
            )
        )
        .where(of_party, Line.stage != Stage.SHOWN)
        .correlate(Party)
        .scalar_subquery()
    )
    last = select(func.max(Line.shown_at)).where(of_party).correlate(Party)
    shown = (
        select(func.count())
        .where(Interactive.party_id == Party.id)
        .correlate(Party)
        .scalar_subquery()
    )
    query = (
        select(
            Party,
            PlayingRow,
            now.label("now"),
            coming,
            kept.label("kept"),
            last.scalar_subquery().label("last"),
            shown.label("shown"),
        )
        .join(PlayingRow, PlayingRow.party_id == Party.id)
        .outerjoin(coming, true())
        .where(
            PlayingRow.heard_at > now - HEARD,
            ~PlayingRow.skip,
            Party.starts_at <= now,
            Party.ends_at > now,
            Party.asked < MC.asked_most,
            ~exists().where(of_party, Line.stage == Stage.ASKED).correlate(Party),
        )
        .order_by(Party.asked_at.asc().nulls_first(), Party.id)
    )
    if party_id is not None:
        query = query.where(Party.id == party_id)
    return [_sight(row) for row in (await session.execute(query)).all()]


def _sight(row: object) -> Sight:
    party: Party = row.Party  # type: ignore[attr-defined]
    playing: PlayingRow = row.PlayingRow  # type: ignore[attr-defined]
    now: datetime = row.now  # type: ignore[attr-defined]
    coming = None
    if row.next_play is not None:  # type: ignore[attr-defined]
        name = titles.said(row.next_artist, row.next_title)  # type: ignore[attr-defined]
        coming = Coming(row.next_play, name, row.next_of_guest)  # type: ignore[attr-defined]
    since = 0.0
    if playing.heard_at is not None:
        since = max(0.0, (now - playing.heard_at).total_seconds())
    unsaid = [
        (Kept(uuid.UUID(play), section, edge, stage == Stage.ASKED), stage)
        for play, section, edge, stage in row.kept or []  # type: ignore[attr-defined]
    ]
    return Sight(
        party=party,
        now=now,
        heard=Heard(
            play=playing.play,
            name=titles.said(playing.artist, playing.title),
            begins=playing.sound_from,
            at=playing.second + since,
            ends=playing.sound_to,
        ),
        coming=coming,
        kept=tuple(each for each, stage in unsaid if stage != Stage.LOST),
        lost=tuple(
            (each.play, each.section) for each, stage in unsaid if stage == Stage.LOST
        ),
        last=row.last,  # type: ignore[attr-defined]
        shown=row.shown,  # type: ignore[attr-defined]
    )


def section_at(party: Party, at: datetime) -> str:
    """The section of what is said between the announcements at that moment."""
    midnight = midnight_of(party)
    if midnight is not None:
        if midnight.at - NEAR <= at < midnight.at:
            return "near"
        if midnight.at <= at < midnight.at + AFTER:
            return "after"
    return "between"


def is_bold(party: Party) -> bool:
    """Of the next line: of every ``of`` lines asked for running so many are bold as the
    edge has, in an order of chance that is the party's own. The screen counts what was
    truly said, and makes the share good by its own phrases."""
    edge = MC.edges[party.edge]
    turn, place = divmod(party.asked, edge.of)
    tones = [True] * edge.bold + [False] * (edge.of - edge.bold)
    random.Random(f"{party.id} {party.edge} {turn}").shuffle(tones)  # noqa: S311
    return tones[place]


def want(sight: Sight) -> Want | None:
    """What to ask for; ``None`` -- there is no need, no moment or no place."""
    party, heard, now = sight.party, sight.heard, sight.now
    if any(each.asked for each in sight.kept) or len(sight.kept) >= AHEAD:
        return None
    if sight.shown + len(sight.kept) >= MC.shown_most:
        return None

    def needs(play: uuid.UUID, section: str) -> bool:
        has = any(
            (each.play, each.section, each.edge) == (play, section, party.edge)
            for each in sight.kept
        )
        return not has and sight.lost.count((play, section)) < TRIES

    coming = sight.coming
    if (
        coming is not None
        and coming.name
        and not coming.of_guest
        and heard.at - heard.begins >= NEXT_AFTER_S
        and needs(coming.play, "track")
    ):
        return Want(coming.play, "track", coming.name, is_bold(party))
    # The track was announced as it began, by a line of a model or not.
    begun = now - timedelta(seconds=max(0.0, heard.at - heard.begins))
    last = begun if sight.last is None else max(begun, sight.last)
    due = max(now, last + timedelta(seconds=MC.paces[party.pace][1]))
    lasts = min(heard.ends, heard.begins + LASTS_S) - heard.at
    ends = now + timedelta(seconds=lasts - FADE_S)
    section = section_at(party, due)
    if due > ends or not needs(heard.play, section):
        return None
    return Want(heard.play, section, heard.name, is_bold(party))
