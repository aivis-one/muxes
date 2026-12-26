"""The fly of the tests: parties that sound, a screen that says its words as the real
one does, ``worker`` a step at a time, and a model behind comms that answers as it is
told.

The time of the database is its own, so hours go by the other way: ``later`` puts all
that was written so many seconds back."""

import json
import random
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from sqlalchemy import select, text

from app.guests.comms import Inbound
from app.guests.models import Letter
from app.mc import lines
from app.mc.book import PARTS
from app.mc.host import TYPE, Breath, step
from app.queue import store
from app.queue.order import Finished, Started
from app.worker.__main__ import Own
from tests.conftest import COMMS_TOKEN, execute
from tests.evening import evening, good, held_do, see
from tests.inbound_double import Bot
from tests.working import party

BOOK: Mapping[str, str] = {name: f"the part {name}" for name in PARTS}

# -- the model -------------------------------------------------------------------------


def completion(content: object, **more: object) -> str:
    """An answer of a model, in the form of OpenAI."""
    message = {"role": "assistant", "content": content}
    choice = {"index": 0, "finish_reason": more.pop("ended", "stop")}
    usage = {
        "prompt_tokens": 4000,
        "completion_tokens": 40,
        "prompt_tokens_details": {"cached_tokens": 3900},
        "cost": 0.00042,
    }
    whole = {"choices": [{**choice, "message": message}], "usage": usage, **more}
    return json.dumps(whole)


def summary(body: str | None, status: str = "sent") -> dict[str, object]:
    """What comms says of a question: its answer, or that it ended with none."""
    answer = {
        "state": "none" if body is None else "kept",
        "letter_hash": "0" * 64,
        "audio_hash": None,
        "answered_by": None
        if body is None
        else {"set": "llm.text", "provider": "invented", "model": "invented-1"},
        "answered_at": None,
        "keep_until": None,
        "body": body,
    }
    job = {"id": str(uuid4()), "type": TYPE, "status": status, "answer": answer}
    accepted = {"outcome": "accepted", "reason": None, "notification_id": job["id"]}
    return {"idempotency_key": "x", "intake": [accepted], "job": job}


Thinks = Callable[[dict[str, object]], dict[str, object] | None]
"""From what the model is told to what comms says then; ``None`` -- nothing yet."""


WORDS = [
    *("ложка", "вилка", "тапка", "стул", "люстра", "сервиз", "пирог", "ковёр"),
    *("окно", "дверь", "кактус", "зонт", "чайник", "облако", "комар", "фикус"),
    *("батарея", "подушка", "занавеска", "огурец", "носок", "паркет", "гамак"),
    *("самовар", "глобус", "веник", "сундук", "телескоп", "ананас", "кабачок"),
]


def funny(count: list[int]) -> Thinks:
    """A model that is always good, and never says the same."""

    def think(_: dict[str, object]) -> dict[str, object]:
        count[0] += 1
        some = random.Random(count[0]).sample(WORDS, 6)  # noqa: S311
        return summary(completion(f"{' '.join(some)}."))

    return think


# -- the show --------------------------------------------------------------------------


@dataclass
class Fly:
    """One test's worker, comms and screens."""

    own: Own
    bot: Bot
    comms: Inbound
    think: Thinks
    breath: Breath = field(default_factory=Breath)
    asked: list[dict[str, object]] = field(default_factory=list)
    """The letters that were sent, whole."""

    async def answer(self) -> None:
        """The letters go, and the model says what it has to."""
        async with self.own.sessions.begin() as session:
            found = await session.scalars(
                select(Letter).where(Letter.data["type"].astext == TYPE)
            )
            for each in found:
                self.asked.append(each.data)
                said = self.think(told(each.data))
                if said is not None:
                    self.bot.answers[str(each.data["idempotency_key"])] = said
                await session.delete(each)

    async def turn(self) -> None:
        await step(self.own, self.comms, BOOK, self.breath)

    async def write(self) -> None:
        """A question and its answer."""
        await self.turn()
        await self.answer()
        await self.turn()

    async def sql(self, statement: str) -> None:
        async with self.own.sessions.begin() as session:
            await session.execute(text(statement))

    async def value(self, statement: str) -> object:
        async with self.own.sessions() as session:
            return await session.scalar(text(statement))

    async def later(self, seconds: float) -> None:
        back = f"- interval '{seconds} seconds'"
        async with self.own.sessions.begin() as session:
            for table, columns in (
                ("parties", ("starts_at", "ends_at", "asked_at")),
                ("playing", ("heard_at",)),
                ("lines", ("asked_at", "shown_at")),
            ):
                sets = ", ".join(f"{each} = {each} {back}" for each in columns)
                await session.execute(text(f"UPDATE {table} SET {sets}"))  # noqa: S608

    # -- the screen

    async def sound(self, party_id: str, second: float | None = None) -> UUID:
        """The next track begins; it has sounded for ``second``."""
        view = await see(self.own, party_id)
        play = view.next[0].play
        await held_do(self.own, party_id, lambda held: store.act(held, Started(play)))
        if second is not None:
            await self.at(party_id, second)
        return play

    async def silence(self, party_id: str) -> None:
        view = await see(self.own, party_id)
        assert view.playing is not None
        play = view.playing.play
        await held_do(self.own, party_id, lambda held: store.act(held, Finished(play)))

    async def at(self, party_id: str, second: float) -> None:
        """The word of the screen: it is there in the track, counted from its sound."""
        view = await see(self.own, party_id)
        assert view.playing is not None
        play, place = view.playing.play, view.playing.sound_from + second
        await held_do(self.own, party_id, lambda held: store.reach(held, play, place))

    async def has(self, party_id: str) -> dict[str, object]:
        """The event ``lines``."""
        async with self.own.sessions() as session:
            found = await lines.for_screen(session, UUID(party_id))
        assert found is not None
        return found

    async def ready(self, party_id: str) -> list[dict[str, object]]:
        found = (await self.has(party_id))["lines"]
        assert isinstance(found, list)
        return found

    async def said(self, party_id: str, line: object, *, shown: bool = True) -> None:
        act = lines.shown if shown else lines.unshown
        await held_do(self.own, party_id, lambda held: act(held, UUID(str(line))))

    async def tune(self, party_id: str, **how: str) -> None:
        async def do(held: object) -> None:
            lines.tune(held, edge=how.get("edge"), pace=how.get("pace"))  # type: ignore[arg-type]

        await held_do(self.own, party_id, do)

    async def journal(self) -> int:
        count = await self.value("SELECT count(*) FROM interactives")
        assert isinstance(count, int)
        return count


def told(letter: Mapping[str, object]) -> dict[str, object]:
    """The facts the model has in the letter."""
    llm = letter["llm"]
    assert isinstance(llm, dict)
    content = str(llm["messages"][-1]["content"])
    assert content.startswith("<data>\n")
    assert content.endswith("\n</data>")
    inside = content.removeprefix("<data>\n").removesuffix("\n</data>")
    assert not set("<>&") & set(inside)
    found: dict[str, object] = json.loads(inside)
    return found


def live(database: str, starts: str = "-1 hour", ends: str = "5 hours") -> str:
    """A party that goes on now."""
    return party(database, starts, ends)


def tracks(database: str, party: str, count: int) -> list[str]:
    """Good ones, with names the fly may say."""
    made = good(database, party, count)
    execute(
        database,
        *(
            f"UPDATE tracks SET title = 'Песня {n}' WHERE id = '{each}'"  # noqa: S608
            for n, each in enumerate(made)
        ),
    )
    return made


def flying[T](
    database: str,
    bot: Bot,
    act: Callable[[Fly], Awaitable[T]],
    think: Thinks | None = None,
) -> T:
    async def run(own: Own) -> T:
        comms = Inbound(bot.url, COMMS_TOKEN)
        async with comms.opened():
            return await act(Fly(own, bot, comms, think or funny([0])))

    return evening(database, run)
