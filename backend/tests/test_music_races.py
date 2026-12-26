"""Uploads and whatever happens meanwhile: other uploads, changes and removals of the
party, and an end of any step half-way."""

import asyncio
import socket
import time
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx
import pytest
from redis import Redis
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.core.database import make_engine
from app.main import create_app
from app.music.places import FILE_LARGEST, Place
from app.music.upload import Written, _give_back
from tests.comms_double import Double as Comms
from tests.conftest import FRONTEND, execute, query_scalar, settings_for
from tests.failing import inner_app
from tests.music import LEFT, TRACKS, address, known, rows, said
from tests.parties import PARTIES, form, hours
from tests.relay import relay_to
from tests.s3_double import Double, s3_double
from tests.signin import ATTEMPT, RETURN, SESSION, START, comms
from tests.sounds import mp3
from tests.test_party_races import make, sign_in
from tests.test_probe_mx_5 import server
from tests.test_signin_races import Page, pages

__all__ = ["comms"]


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        yield double


@pytest.fixture
def app(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Comms, s3: Double
) -> Callable[[], object]:
    settings = settings_for(migrated_db, redis_url, storage=s3.url, comms=comms.url)
    return lambda: create_app(settings)


async def place(page: Page, party: str, body: bytes) -> str:
    answer = await page.post(f"{party}/tracks", json=said(body))
    assert answer.status_code == 201, answer.text
    return address(party, answer.json()["id"])


async def until(true: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while not true():
        assert time.monotonic() < deadline
        await asyncio.sleep(0.02)


async def count(database: str, query: str) -> object:
    return await asyncio.to_thread(query_scalar, database, query)


# -- the last place and the last room --------------------------------------------------


def test_probe_MX_7_the_last_place_and_the_last_room(
    app: Callable[[], object], migrated_db: str
) -> None:
    """Of four at once one is given a place: the last of 200 in one party; the last of
    the room, asked for in four parties of the person."""

    async def run() -> None:
        async with pages(app(), 4) as made:
            for page in made:
                await sign_in(page)
            parties = [await make(made[0]) for _ in range(5)]
            await asyncio.to_thread(execute, migrated_db, rows(parties[0], 199))
            for number in range(8):
                answers = await asyncio.gather(
                    *(
                        page.post(
                            f"{parties[0]}/tracks",
                            json=said(f"{number} {at}".encode()),
                        )
                        for at, page in enumerate(made)
                    )
                )
                codes = sorted(each.status_code for each in answers)
                assert codes == [201, 422, 422, 422]
                (one,) = [each for each in answers if each.status_code == 201]
                gone = f"{parties[0]}/tracks/{one.json()['id']}"
                assert (await made[0].delete(gone)).status_code == 204

            full = [rows(parties[4], 200, FILE_LARGEST), rows(parties[0], 3)]
            await asyncio.to_thread(execute, migrated_db, "DELETE FROM tracks", *full)
            size = 10 * 2**30 - 200 * FILE_LARGEST - 3  # all that is left
            assert size > FILE_LARGEST
            fill = rows(parties[0], 4, FILE_LARGEST)
            await asyncio.to_thread(execute, migrated_db, fill)
            size -= 4 * FILE_LARGEST
            assert 0 < size <= FILE_LARGEST
            for _ in range(8):
                asked = said(b"x", size=size)
                answers = await asyncio.gather(
                    *(
                        page.post(f"{party}/tracks", json=asked)
                        for page, party in zip(made, parties[:4], strict=True)
                    )
                )
                codes = sorted(each.status_code for each in answers)
                assert codes == [201, 422, 422, 422]
                (at,) = [n for n, a in enumerate(answers) if a.status_code == 201]
                gone = f"{parties[at]}/tracks/{answers[at].json()['id']}"
                assert (await made[0].delete(gone)).status_code == 204

    asyncio.run(run())


# -- an upload holds nothing -----------------------------------------------------------


def test_probe_MX_7_a_slow_upload_holds_nothing(
    app: Callable[[], object], migrated_db: str, s3: Double
) -> None:
    """While files are on their way -- the bodies half come, one held by the storage --
    the party is changed at once, and nobody has a connection to the database."""

    async def run() -> None:
        async with pages(app(), 3) as people:
            parties = []
            # eight of one person at most go at once
            for number, each in enumerate(people):
                await sign_in(each, f"{number + 7}.Anna")
                parties.append(await make(each))
            page, party = people[0], parties[0]
            engine = make_engine(migrated_db)
            go = asyncio.Event()

            async def slowly(number: int) -> httpx.Response:
                body = mp3(str(number))
                sender, its = people[number % 3], parties[number % 3]

                async def pieces() -> AsyncIterator[bytes]:
                    yield body[:1000]
                    await go.wait()
                    yield body[1000:]

                where = await place(sender, its, body)
                return await sender.put(where, content=pieces())

            # as many as the pool has, and more
            slow = [asyncio.create_task(slowly(n)) for n in range(20)]
            claimed = "SELECT count(*) FROM tracks WHERE claimed"
            deadline = time.monotonic() + 10
            while await count(migrated_db, claimed) != 20:
                assert time.monotonic() < deadline
                await asyncio.sleep(0.05)
            s3.writes.clear()
            body = mp3("stored slowly")
            held = asyncio.create_task(
                page.put(await place(page, party, body), content=body)
            )
            await until(lambda: len(s3.bodies) == 1)

            async with engine.connect() as watch:
                query = (
                    "SELECT count(*) FROM pg_stat_activity WHERE pid <> "
                    "pg_backend_pid() AND datname = current_database() "
                    "AND state LIKE 'idle in transaction%'"
                )
                assert await watch.scalar(text(query)) == 0
            for number in range(5):
                begun = time.monotonic()
                changed = await page.put(party, json=form(name=f"n{number}"))
                assert changed.status_code == 200
                assert time.monotonic() - begun < 1
            listed = await page.get(f"{party}/tracks")
            assert listed.json()["tracks"] == []
            assert not held.done()
            s3.writes.set()
            go.set()
            assert {(await each).status_code for each in [*slow, held]} == {200}
            await engine.dispose()

    asyncio.run(run())
    assert known(migrated_db, s3) == (21, 0, 21)


def test_what_is_longer_than_announced_is_not_read_on(
    app: Callable[[], object], migrated_db: str, s3: Double
) -> None:
    """It is refused at the first byte too many, not when the disk is full."""

    async def run() -> int:
        read = 0
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            where = await place(page, await make(page), mp3())

            async def endless() -> object:
                nonlocal read
                for _ in range(1000):
                    read += 1
                    yield bytes(100_000)

            sent = await page.put(where, content=endless())  # type: ignore[arg-type]
            assert sent.json()["error"]["fields"] == {"file": "broken"}
        return read

    assert asyncio.run(run()) <= 10
    assert known(migrated_db, s3) == (0, 0, 0)


# -- the party or the track goes meanwhile -------------------------------------------


@pytest.mark.parametrize("what", ["party", "track", "asked anew"])
@pytest.mark.parametrize("when", ["coming", "writing"])
def test_what_goes_while_its_file_is_on_its_way(
    app: Callable[[], object], migrated_db: str, s3: Double, what: str, when: str
) -> None:
    """The upload finds no row at its end, and takes the file away itself."""
    body = mp3()

    async def run() -> int:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            party = await make(page)
            where = await place(page, party, body)
            go = asyncio.Event()

            async def pieces() -> object:
                yield body[:1000]
                await go.wait()
                yield body[1000:]

            if when == "writing":
                s3.writes.clear()
                go.set()
            sent = asyncio.create_task(page.put(where, content=pieces()))  # type: ignore[arg-type]
            claimed = "SELECT count(*) FROM tracks WHERE claimed"
            for _ in range(500):
                if await count(migrated_db, claimed) == 1:
                    break
                await asyncio.sleep(0.02)
            if when == "writing":
                await until(lambda: len(s3.bodies) == 1)
            if what == "asked anew":
                again = await place(page, party, body)
                assert again != where
            else:
                track = where.rpartition("/")[2]
                gone = party if what == "party" else f"{party}/tracks/{track}"
                assert (await page.delete(gone)).status_code == 204
            # its file may still come: written down, and not tried
            assert await count(migrated_db, LEFT) == 1
            assert "DELETE" not in [method for method, _ in s3.asked]
            go.set()
            s3.writes.set()
            return (await sent).status_code

    assert asyncio.run(run()) == 404
    awaited = 1 if what == "asked anew" else 0
    assert known(migrated_db, s3) == (awaited, 0, 0)


def test_of_two_tabs_with_one_file_one_track_is_left(
    app: Callable[[], object], migrated_db: str, s3: Double
) -> None:
    """The second place takes that of the first, whose upload comes to its end
    after the other's: it is told the file is there."""
    body = mp3()

    async def run() -> None:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            party = await make(page)
            s3.writes.clear()
            where = await place(page, party, body)
            first = asyncio.create_task(page.put(where, content=body))
            await until(lambda: len(s3.bodies) == 1)
            where = await place(page, party, body)
            second = asyncio.create_task(page.put(where, content=body))
            await until(lambda: len(s3.bodies) == 2)
            s3.writes.set()
            codes = [(await first).status_code, (await second).status_code]
            assert codes[1] == 200
            assert codes[0] in (404, 422)

    asyncio.run(run())
    assert known(migrated_db, s3) == (1, 0, 1)


def test_the_storage_of_the_tests_keeps_to_each_its_own() -> None:
    """Many files come whole before the first of them is kept, as at the test below:
    each lies at its own address."""
    sent = {f"/bucket/{each}": f"body {each}".encode() for each in range(8)}

    async def run(double: Double) -> set[int]:
        async with httpx.AsyncClient(base_url=double.url) as client:
            puts = [
                asyncio.create_task(client.put(path, content=body))
                for path, body in sent.items()
            ]
            await until(lambda: len(double.asked) == len(sent))
            assert double.there == {}
            double.writes.set()
            return {each.status_code for each in await asyncio.gather(*puts)}

    with s3_double() as double:
        double.writes.clear()
        assert asyncio.run(run(double)) == {200}
        assert double.there == sent
        assert sorted(double.bodies) == sorted(sent.values())


def test_uploads_and_removals_at_once(
    app: Callable[[], object], migrated_db: str, s3: Double
) -> None:
    """Many rounds of everything that writes a track. Nothing fails, nobody waits for
    ever, and at the end every file in the storage is named by the database."""
    bodies = [mp3(str(number), frames=5) for number in range(3)]

    async def one(page: Page, party: str, body: bytes) -> set[int]:
        taken = await page.post(f"{party}/tracks", json=said(body))
        if taken.status_code != 201:
            return {taken.status_code}
        where = address(party, taken.json()["id"])
        sent, also = await asyncio.gather(
            page.put(where, content=body), page.put(where, content=body)
        )
        await page.delete(f"{party}/tracks/{taken.json()['id']}")
        return {sent.status_code, also.status_code}

    async def run() -> set[int]:
        codes: set[int] = set()
        async with pages(app(), 4) as made:
            for page in made:
                await sign_in(page)
            for _ in range(12):
                party = await make(made[0])
                found = await asyncio.gather(
                    *(one(page, party, body) for page in made[:3] for body in bodies),
                    made[3].put(party, json=form(name="x")),
                )
                assert isinstance(found[-1], httpx.Response)
                for each in found[:-1]:
                    assert isinstance(each, set)
                    codes |= each
                assert (await made[3].delete(party)).status_code == 204
        return codes

    codes = asyncio.run(run())
    assert 200 in codes
    assert codes <= {200, 404, 409, 422}
    assert query_scalar(migrated_db, TRACKS) == 0
    assert known(migrated_db, s3)[2] == 0


# -- a break at every step -------------------------------------------------------------


class Server:
    """The served application, asked as a browser asks it, and cut off."""

    def __init__(self, url: str) -> None:
        self.url = url
        state = httpx.get(url + START).cookies[ATTEMPT]
        entered = httpx.get(
            f"{url}{RETURN}?code=7.Anna&state={state}",
            headers={"Cookie": f"{ATTEMPT}={state}"},
        )
        cookie = f"{SESSION}={entered.cookies[SESSION]}"
        self.headers = {"Origin": FRONTEND, "Cookie": cookie}

    def ask(self, method: str, path: str, json: object = None) -> httpx.Response:
        return httpx.request(method, self.url + path, json=json, headers=self.headers)

    def party(self) -> str:
        return f"{PARTIES}/{self.ask('POST', PARTIES, form()).json()['id']}"

    def place(self, party: str, body: bytes) -> str:
        answer = self.ask("POST", f"{party}/tracks", said(body))
        assert answer.status_code == 201, answer.text
        return address(party, answer.json()["id"])

    def begin(self, where: str, body: bytes, sent: int) -> socket.socket:
        """An upload whose first ``sent`` bytes are on their way."""
        to = urlsplit(self.url)
        line = socket.create_connection((to.hostname or "", to.port or 0), timeout=20)
        head = {**self.headers, "Host": to.netloc, "Content-Length": str(len(body))}
        lines = [f"PUT {where} HTTP/1.1", *(f"{k}: {v}" for k, v in head.items())]
        line.sendall("\r\n".join([*lines, "", ""]).encode() + body[:sent])
        return line


def wait(database: str, query: str, value: object) -> None:
    deadline = time.monotonic() + 10
    while (found := query_scalar(database, query)) != value:
        assert time.monotonic() < deadline, found
        time.sleep(0.05)


CLAIMED = "SELECT count(*) FROM tracks WHERE claimed"


def test_probe_MX_7_a_break_at_every_step(
    migrated_db: str,
    redis_url: str,
    clean_redis: Redis,
    comms: Comms,
    s3: Double,
    tmp_path: Path,
) -> None:
    """The network goes after the first byte, half-way and before the last; the
    storage refuses; the application is killed with a file half come and with one
    being written. Whatever is in the storage, the database names."""
    body, one, two = mp3(), mp3("one"), mp3("two")
    lines = []
    with server(
        tmp_path / "1", migrated_db, redis_url, comms, s3.url, kill=True
    ) as url:
        page = Server(url)
        party = page.party()
        for sent in (1, len(body) // 2, len(body) - 1):
            line = page.begin(page.place(party, body), body, sent)
            wait(migrated_db, CLAIMED, 1)
            line.close()
            wait(migrated_db, TRACKS, 0)  # the place is free at once
            assert (known(migrated_db, s3), s3.asked) == ((0, 0, 0), [])

        s3.answers = [(503, "SlowDown"), (200, "")]
        line = page.begin(page.place(party, body), body, len(body))
        assert line.recv(100).startswith(b"HTTP/1.1 503 ")
        line.close()
        assert known(migrated_db, s3) == (0, 1, 0)

        lines.append(page.begin(page.place(party, one), one, 5000))
        s3.writes.clear()
        lines.append(page.begin(page.place(party, two), two, len(two)))
        wait(migrated_db, CLAIMED, 2)
        while len(s3.bodies) != 2:
            time.sleep(0.05)
    written = (tmp_path / "1").read_text(encoding="utf-8")
    assert "music.not_stored" in written
    assert "request.failed" not in written  # a line cut is no failure of ours
    # with no word to it: both rows stay, to their term, and name their files
    s3.writes.set()
    deadline = time.monotonic() + 5
    while not s3.there:  # the storage finishes what nobody waits for
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert known(migrated_db, s3) == (2, 1, 1)
    execute(migrated_db, "UPDATE tracks SET until = now()")
    with server(tmp_path / "2", migrated_db, redis_url, comms, s3.url) as url:
        page = Server(url)
        assert page.ask("GET", f"{party}/tracks").json()["tracks"] == []
        page.place(party, one)  # the same file again: it finds a place
        assert known(migrated_db, s3) == (1, 3, 1)
    for line in lines:
        line.close()


def test_the_database_goes_after_the_file_is_written(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Comms, s3: Double
) -> None:
    body = mp3()

    async def run(database: str, down: Callable[[], None]) -> None:
        settings = settings_for(database, redis_url, storage=s3.url, comms=comms.url)
        async with pages(create_app(settings), 1) as (page,):
            await sign_in(page)
            party = await make(page)
            s3.writes.clear()
            where = await place(page, party, body)
            sent = asyncio.create_task(page.put(where, content=body))
            await until(lambda: len(s3.bodies) == 1)
            down()
            s3.writes.set()
            assert (await sent).status_code == 500

    with relay_to(migrated_db) as relay:
        relay.up()
        port = urlsplit(relay.url).port
        behind = make_url(migrated_db).set(host="127.0.0.1", port=port)
        shown = behind.render_as_string(hide_password=False)
        asyncio.run(run(shown, relay.down))
    assert known(migrated_db, s3) == (1, 0, 1)
    assert query_scalar(migrated_db, CLAIMED) == 1


def test_a_track_whose_commit_was_not_heard_of_stays(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Comms, s3: Double
) -> None:
    """The database kept the track, and the line broke before it said so: the upload
    ends as one that failed, and must not take the track away."""
    body = mp3()

    async def run() -> None:
        settings = settings_for(migrated_db, redis_url, storage=s3.url, comms=comms.url)
        app = create_app(settings)
        async with pages(app, 1) as (page,):
            await sign_in(page)
            party = await make(page)
            where = await place(page, party, body)
            assert (await page.put(where, content=body)).status_code == 200
            core = inner_app(app).state.core
            of, number = (UUID(each) for each in where.split("/")[-2:])
            there = Place(of, number, sha256="", size=1, title="", artist="")
            for written in Written:
                await _give_back(core, there, written)

    asyncio.run(run())
    assert known(migrated_db, s3) == (1, 0, 1)


def test_a_browser_that_sends_the_file_again_by_itself(
    migrated_db: str,
    redis_url: str,
    clean_redis: Redis,
    comms: Comms,
    s3: Double,
    tmp_path: Path,
) -> None:
    """Chrome sends the same request again when its connection breaks before an
    answer. The first is still on its way, or has broken, or is done: the second is
    refused, and the page takes a new place. One row and one file, whatever
    comes first."""
    body = mp3()

    def codes_of(line: socket.socket) -> str:
        return line.recv(100).decode().split(" ")[1]

    with server(tmp_path / "log", migrated_db, redis_url, comms, s3.url) as url:
        page = Server(url)
        for first in ("coming", "broken", "written", "done"):
            party = page.party()
            before = known(migrated_db, s3)
            asked = len(s3.bodies)
            where = page.place(party, body)
            if first == "written":
                s3.writes.clear()
            sent = 9000 if first in ("coming", "broken") else len(body)
            one = page.begin(where, body, sent)
            wait(migrated_db, CLAIMED, before[0] + 1)
            if first == "written":
                while len(s3.bodies) != asked + 1:
                    time.sleep(0.05)
            elif first == "done":
                assert codes_of(one) == "200"
            elif first == "broken":
                one.close()
            again = page.begin(where, body, len(body))
            assert codes_of(again) in (
                ("409", "404") if first == "broken" else ("409",)
            )
            again.close()
            # what the page does then
            new = page.ask("POST", f"{party}/tracks", said(body))
            if first == "done":
                assert new.json()["error"]["fields"] == {"file": "twice"}
            else:
                assert new.status_code == 201
                there = address(party, new.json()["id"])
                s3.writes.set()
                last = page.begin(there, body, len(body))
                assert codes_of(last) == "200"
                last.close()
                if first == "coming":
                    one.sendall(body[9000:])
                if first != "broken":
                    assert codes_of(one) in ("422", "404")
            one.close()
            wait(migrated_db, LEFT, 0)
            tracks, left, files = known(migrated_db, s3)
            assert (tracks, left, files) == (before[0] + 1, 0, before[2] + 1), first


# -- a party goes on -------------------------------------------------------------------


OVER = (
    "UPDATE parties SET ends_at = now(), starts_at = now() - interval '2 hours' "
    "WHERE id = '{}'"
)


def test_probe_MX_7_a_party_goes_on(
    app: Callable[[], object], migrated_db: str
) -> None:
    """One that is over comes again while nineteen others are not; not while
    twenty are. Then its new hours and a new party at once, one place left, many
    rounds: one of the two, and no deadlock."""

    async def run() -> None:
        async with pages(app(), 2) as (page, second):
            await sign_in(page)
            await sign_in(second)
            old = await make(page, name="old")
            number = old.rpartition("/")[2]
            await asyncio.to_thread(execute, migrated_db, OVER.format(number))
            last = ""
            for _ in range(20):
                last = await make(page)
            was = (await page.get(old)).json()
            hers = {"starts": hours(1), "ends": hours(5)}
            refused = await page.put(old, json={**was, **hers})
            assert refused.status_code == 409
            assert (await page.get(old)).json() == was
            # its name alone adds nothing
            named = await page.put(old, json={**was, "name": "x"})
            assert named.status_code == 200
            # one that is not over is changed among twenty
            assert (await page.put(last, json=form(ends=hours(11)))).status_code == 200
            assert (await page.delete(last)).status_code == 204

            for _ in range(20):
                goes, new = await asyncio.gather(
                    page.put(old, json={**was, **hers}),
                    second.post(PARTIES, json=form()),
                )
                assert {goes.status_code, new.status_code} in ({200, 409}, {409, 201})
                if new.status_code == 201:
                    made = f"{PARTIES}/{new.json()['id']}"
                    assert (await page.delete(made)).status_code == 204
                await asyncio.to_thread(execute, migrated_db, OVER.format(number))

    asyncio.run(run())
    unfinished = "SELECT count(*) FROM parties WHERE ends_at > now()"
    assert query_scalar(migrated_db, unfinished) == 19


def test_the_person_is_locked_before_the_party(
    app: Callable[[], object], migrated_db: str
) -> None:
    """Built to happen: somebody holds the person, then wants the party, as every
    path does. New hours and a place for a file wait for the person and hold no
    party meanwhile -- the other way round is a deadlock."""

    async def run() -> None:
        async with pages(app(), 1) as (page,):
            await sign_in(page)
            path = await make(page)
            engine = make_engine(migrated_db)
            for method, where, asked in (
                ("PUT", path, form(name="late")),
                ("POST", f"{path}/tracks", said(b"x")),
            ):
                async with engine.begin() as other:
                    await other.execute(text("SELECT 1 FROM users FOR UPDATE"))
                    sent = asyncio.create_task(page.request(method, where, json=asked))
                    await asyncio.sleep(0.4)
                    assert not sent.done()
                    await other.execute(text("SELECT 1 FROM parties FOR UPDATE NOWAIT"))
                assert (await sent).status_code in (200, 201)
            await engine.dispose()

    asyncio.run(run())
