"""The music of a party by its routes: a place, the file, the list, the removal."""

import hashlib
import io
import zipfile
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from redis import Redis

from app.main import create_app
from app.music import places
from app.music.places import FILE_LARGEST, ROOM, TRACKS_MOST
from tests.comms_double import Double as Comms
from tests.conftest import (
    FRONTEND,
    client_for,
    execute,
    query_scalar,
    settings_for,
)
from tests.failing import NAME
from tests.music import (
    LEFT,
    TRACKS,
    UPLOADS,
    address,
    known,
    place,
    rows,
    said,
    send,
    titles,
    wrong,
)
from tests.parties import NOT_FOUND, PARTIES, form, make
from tests.s3_double import Double, s3_double
from tests.signin import (
    ATTEMPT,
    RETURN,
    SESSION,
    START,
    Browser,
    browser,
    comms,
    other,
    owner,
)
from tests.sounds import FRAME, KINDS, id3, m4a, mp3, text, trak
from tests.test_probe_mx_5 import server

__all__ = ["browser", "comms", "other", "owner"]

SOONER = "UPDATE tracks SET until = now() WHERE until IS NOT NULL"
OVER = (
    "UPDATE parties SET ends_at = now(), starts_at = now() - interval '2 hours' "
    "WHERE id = '{}'"
)


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        yield double


@pytest.fixture
def client(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Comms, s3: Double
) -> Iterator[TestClient]:
    settings = settings_for(migrated_db, redis_url, storage=s3.url, comms=comms.url)
    yield from client_for(create_app(settings))


# -- the way of a file ---------------------------------------------------------------


@pytest.mark.parametrize("name", KINDS)
def test_a_file_is_a_track(
    owner: Browser, migrated_db: str, s3: Double, name: str
) -> None:
    make_it, media = KINDS[name]
    body = make_it("salt")
    party = make(owner)
    empty = owner.ask("GET", f"{party}/tracks")
    assert empty.json() == {
        "tracks": [],
        "most": 200,
        "used": 0,
        "room": 10 * 2**30,
        "starter": None,
    }
    # called an mp3 by its name and a page by its header: neither is asked
    where = place(owner, party, body, "Группа - Песня.mp3")
    assert titles(owner, party) == []  # not there yet
    sent = owner.ask("PUT", where, {"Content-Type": "text/html"}, content=body)
    assert sent.status_code == 200, sent.text
    listed = owner.ask("GET", f"{party}/tracks").json()
    assert listed["tracks"] == [sent.json()]
    assert listed["used"] == len(body)
    assert sent.json()["title"] == "Песня"
    assert sent.json()["artist"] == "Группа"
    track = sent.json()["id"]
    key = f"/music/{party.rpartition('/')[2]}/{track}"
    assert s3.there == {key: body}
    assert s3.types == [media]

    gone = owner.ask("DELETE", f"{party}/tracks/{track}")
    assert (gone.status_code, gone.content) == (204, b"")
    assert known(migrated_db, s3) == (0, 0, 0)
    assert s3.asked[-1] == ("DELETE", key)


def test_the_list_says_what_the_measure_found(owner: Browser, migrated_db: str) -> None:
    """A word, and none before it; what was measured besides is not the page's. Changed
    by MX-18: ``origin``, of a track of the starter set alone."""
    party = make(owner)
    sent = send(owner, party, mp3()).json()
    assert set(sent) == {
        *("id", "title", "artist", "seconds", "verdict", "origin", "late")
    }
    assert sent["origin"] is None
    assert sent["verdict"] is None
    execute(migrated_db, "UPDATE tracks SET verdict = 'silent'")
    (seen,) = owner.ask("GET", f"{party}/tracks").json()["tracks"]
    assert seen == {**sent, "verdict": "silent"}


def test_the_tags_go_before_the_name(owner: Browser) -> None:
    party = make(owner)
    markup = "<img src=x onerror=alert(1)>"
    body = mp3(tags=(markup, "Группа"))
    sent = send(owner, party, body, "Бах - Другое.mp3").json()
    assert (sent["title"], sent["artist"]) == (markup, "Группа")
    assert sent["seconds"] == pytest.approx(26.12, abs=0.01)
    assert owner.ask("GET", f"{party}/tracks").json()["tracks"] == [sent]
    alone = id3((b"TIT2", text("Песня"))) + FRAME * 9  # no artist: none is made up
    sent = send(owner, party, alone, "Бах - Другое.mp3").json()
    assert (sent["title"], sent["artist"]) == ("Песня", "")
    for name in ("", "   ", "\0", "../../.mp3", "x" * 9999):
        got = send(owner, party, mp3(str(uuid4())), name)
        assert got.status_code == 200, name[:9]
        title = "x" * 200 if name.startswith("x") else ""
        assert (got.json()["title"], got.json()["artist"]) == (title, "")


def test_the_order_is_that_of_the_files(owner: Browser, migrated_db: str) -> None:
    party = make(owner)
    for name in ("c", "a", "b"):
        assert send(owner, party, mp3(name), f"{name}.mp3").status_code == 200
    assert titles(owner, party) == ["c", "a", "b"]


# -- whose it is ---------------------------------------------------------------------


def test_probe_MX_7_a_foreign_track_is_no_track(
    owner: Browser, other: Browser, migrated_db: str, s3: Double
) -> None:
    """Every way to another's party and its track, and to a track by another party
    of the same person, is answered as one to what never was, to a byte."""
    party, second, theirs = make(owner), make(owner), make(other)
    track = send(owner, party, mp3("one")).json()["id"]
    awaited = place(owner, party, mp3("two")).rpartition("/")[2]
    never = str(uuid4())
    body = mp3("two")

    def ways(at: str, of: str) -> list[tuple[str, str]]:
        return [
            ("GET", f"{at}/tracks"),
            ("POST", f"{at}/tracks"),
            ("DELETE", f"{at}/tracks/{of}"),
            ("PUT", address(at, of)),
        ]

    def asked(who: Browser, method: str, path: str) -> tuple[int, object, object]:
        form = said(body) if method == "POST" else None
        file = body if method == "PUT" else None
        answer = who.ask(method, path, json=form, content=file)
        headers = sorted(
            each for each in answer.headers.raw if each[0] != b"x-request-id"
        )
        return answer.status_code, answer.content, headers

    nowhere = [asked(other, *way) for way in ways(f"{PARTIES}/{never}", never)]
    for status, content, _ in nowhere:
        assert (status, httpx.Response(status, content=content).json()) == (  # type: ignore[arg-type]
            404,
            NOT_FOUND,
        )
    for of in (track, awaited):
        assert [asked(other, *way) for way in ways(party, of)] == nowhere
        # by a party that is one's own: the track is not of it
        for at in (theirs, second):
            who = other if at is theirs else owner
            for way, none in list(zip(ways(at, of), nowhere, strict=True))[2:]:
                assert asked(who, *way) == none
        for spelt in (of.upper(), of.replace("-", ""), f"{{{of}}}", "x", f"{of}%0A"):
            for way, none in list(zip(ways(party, spelt), nowhere, strict=True))[2:]:
                assert asked(owner, *way) == none, spelt
    assert titles(owner, party) == ["x"]
    assert query_scalar(migrated_db, TRACKS) == 2
    assert len(s3.there) == 1
    # the pair: the same ways are open to the owner
    codes = [asked(owner, *way)[0] for way in ways(party, awaited)]
    assert codes == [200, 201, 404, 404]  # the place was asked anew
    assert owner.ask("DELETE", f"{party}/tracks/{track}").status_code == 204


def test_the_room_is_of_one_person(
    owner: Browser, other: Browser, migrated_db: str
) -> None:
    mine, theirs = make(owner), make(other)
    execute(migrated_db, rows(theirs, 200, FILE_LARGEST))
    assert owner.ask("GET", f"{mine}/tracks").json()["used"] == 0
    assert other.ask("GET", f"{theirs}/tracks").json()["used"] == 200 * FILE_LARGEST


# -- what is refused ---------------------------------------------------------------


def _archive() -> bytes:
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("песня.mp3", mp3())
    return file.getvalue()


NO_MUSIC = {
    "a page": b"<!doctype html><script>alert(1)</script>",
    "an archive": _archive(),
    "a picture": b"\x89PNG\r\n\x1a\n" + bytes(999),
    "a text": "Песня".encode(),
    "a byte": b"x",
    "a video": m4a(traks=(trak(b"soun", b"mp4a"), trak(b"vide", b"avc1"))),
}


def test_probe_MX_7_no_music_is_refused(
    owner: Browser, migrated_db: str, s3: Double
) -> None:
    """Whatever it is called; the storage is not even asked, the place is free."""
    party = make(owner)
    for name, body in NO_MUSIC.items():
        assert wrong(send(owner, party, body, "песня.mp3")) == "not_music", name
        assert known(migrated_db, s3) == (0, 0, 0), name
    alac = m4a(traks=(trak(b"soun", b"alac"),))
    assert wrong(send(owner, party, alac, "песня.mp3")) == "alac"
    assert (known(migrated_db, s3), s3.asked) == ((0, 0, 0), [])
    assert send(owner, party, mp3(), "x.txt").status_code == 200  # the pair


def test_what_is_refused_before_the_file_is_sent(
    owner: Browser, migrated_db: str
) -> None:
    party = make(owner)

    def asked(**changed: object) -> httpx.Response:
        return owner.ask("POST", f"{party}/tracks", json=said(b"x", **changed))  # type: ignore[arg-type]

    assert wrong(asked(size=0)) == "empty"
    assert wrong(asked(size=50 * 2**20 + 1)) == "too_big"
    assert wrong(asked(size=2**80)) == "too_big"
    assert query_scalar(migrated_db, TRACKS) == 0
    assert asked(size=50 * 2**20).status_code == 201
    execute(migrated_db, OVER.format(party.rpartition("/")[2]))
    over = {"class": "conflict", "message": "The party is over"}
    assert (asked().status_code, asked().json()) == (409, {"error": over})


@pytest.mark.parametrize(
    ("changed", "where"),
    [
        ({"name": 7}, "name"),
        ({"name": None}, "name"),
        ({"size": -1}, "size"),
        ({"size": "many"}, "size"),
        ({"size": 1.5}, "size"),
        ({"sha256": "0" * 63}, "sha256"),
        ({"sha256": "A" * 64}, "sha256"),
        ({"sha256": "0" * 64 + "\n"}, "sha256"),
    ],
)
def test_a_request_off_its_form_is_the_pages_fault(
    owner: Browser, migrated_db: str, changed: dict[str, object], where: str
) -> None:
    party = make(owner)
    answer = owner.ask("POST", f"{party}/tracks", json={**said(b"x"), **changed})
    message = f"The request does not match the API: body.{where}"
    error = {"error": {"class": "invalid", "message": message}}
    assert (answer.status_code, answer.json()) == (422, error)
    assert query_scalar(migrated_db, TRACKS) == 0


def test_the_file_is_the_one_announced(
    owner: Browser, migrated_db: str, s3: Double
) -> None:
    party, body = make(owner), mp3("one")
    for sent in (body[:-1], body + b"x", b"", mp3("two"), body[::-1]):
        got = owner.ask("PUT", place(owner, party, body), content=sent)
        assert wrong(got) == "broken"
        assert (known(migrated_db, s3), s3.asked) == ((0, 0, 0), [])
    # its own fingerprint and another size: the room would be counted wrong
    for size in (len(body) - 1, len(body) + 1):
        lied = owner.ask("POST", f"{party}/tracks", json=said(body, size=size))
        where = address(party, lied.json()["id"])
        assert wrong(owner.ask("PUT", where, content=body)) == "broken"
        assert (known(migrated_db, s3), s3.asked) == ((0, 0, 0), [])


def test_a_file_of_the_most_and_no_length_in_its_header(
    owner: Browser, migrated_db: str, s3: Double
) -> None:
    """Fifty megabytes to a byte, sent by pieces with no ``Content-Length``."""
    body = mp3("big").ljust(FILE_LARGEST, b"\1")
    party = make(owner)
    where = place(owner, party, body)
    pieces = (body[at : at + 70_000] for at in range(0, len(body), 70_000))
    sent = owner.ask("PUT", where, content=pieces)  # type: ignore[arg-type]
    assert sent.status_code == 200, sent.text
    assert [len(each) for each in s3.there.values()] == [50 * 2**20]
    assert hashlib.sha256(*s3.there.values()).digest() == hashlib.sha256(body).digest()


def test_the_last_of_two_hundred_and_the_last_byte(
    owner: Browser, migrated_db: str
) -> None:
    party, second = make(owner), make(owner)
    execute(migrated_db, rows(party, TRACKS_MOST - 1))
    one = owner.ask("POST", f"{party}/tracks", json=said(mp3("1")))
    assert one.status_code == 201
    # one that is awaited holds its place too; and in another party there is room
    many = owner.ask("POST", f"{party}/tracks", json=said(mp3("2")))
    assert wrong(many) == "too_many"
    assert owner.ask("POST", f"{second}/tracks", json=said(b"x")).status_code == 201
    owner.ask("DELETE", f"{party}/tracks/{one.json()['id']}")
    assert owner.ask("POST", f"{party}/tracks", json=said(b"y")).status_code == 201

    execute(migrated_db, "DELETE FROM tracks")
    third = make(owner)
    execute(migrated_db, rows(third, 199, FILE_LARGEST), rows(third, 1, 1))
    execute(migrated_db, rows(second, 5, FILE_LARGEST))
    left = ROOM - 204 * FILE_LARGEST - 1
    assert 0 < left < FILE_LARGEST
    full = owner.ask("POST", f"{party}/tracks", json=said(b"x", size=left + 1))
    assert wrong(full) == "no_room"
    last = owner.ask("POST", f"{party}/tracks", json=said(b"x", size=left))
    assert last.status_code == 201
    assert owner.ask("GET", f"{party}/tracks").json()["used"] == ROOM
    more = owner.ask("POST", f"{party}/tracks", json=said(b"y"))
    assert wrong(more) == "no_room"


# -- the same again ------------------------------------------------------------------


def test_the_same_file_is_there_once(
    owner: Browser, migrated_db: str, s3: Double
) -> None:
    party, second, body = make(owner), make(owner), mp3()
    assert send(owner, party, body).status_code == 200
    again = owner.ask("POST", f"{party}/tracks", json=said(body, "other.mp3"))
    assert wrong(again) == "twice"
    assert known(migrated_db, s3) == (1, 0, 1)
    assert send(owner, second, body).status_code == 200  # another party: its own
    assert known(migrated_db, s3) == (2, 0, 2)
    # removed, it may come again
    track = owner.ask("GET", f"{party}/tracks").json()["tracks"][0]["id"]
    owner.ask("DELETE", f"{party}/tracks/{track}")
    assert send(owner, party, body).status_code == 200


def test_a_place_asked_anew_takes_the_place_of_the_first(
    owner: Browser, migrated_db: str, s3: Double
) -> None:
    """The answer with the first was lost: nothing waits for it."""
    party, body = make(owner), mp3()
    first, second = place(owner, party, body), place(owner, party, body)
    assert first != second
    assert owner.ask("PUT", first, content=body).status_code == 404
    assert owner.ask("PUT", second, content=body).status_code == 200
    assert known(migrated_db, s3) == (1, 0, 1)


def test_a_place_serves_once(owner: Browser, migrated_db: str, s3: Double) -> None:
    party, body = make(owner), mp3()
    where = place(owner, party, body)
    assert owner.ask("PUT", where, content=body).status_code == 200
    again = owner.ask("PUT", where, content=body)
    served = {"class": "conflict", "message": "The place has served"}
    assert (again.status_code, again.json()) == (409, {"error": served})
    assert known(migrated_db, s3) == (1, 0, 1)


# -- the terms -----------------------------------------------------------------------


def test_a_place_out_of_term_is_free(
    owner: Browser, migrated_db: str, s3: Double
) -> None:
    party, second, body = make(owner), make(owner), mp3()
    where = place(owner, party, body)
    waits = "SELECT extract(epoch FROM until - now())::int FROM tracks"
    left = query_scalar(migrated_db, waits)
    assert isinstance(left, int)
    assert 110 <= left <= 120
    execute(migrated_db, SOONER)
    assert owner.ask("PUT", where, content=body).status_code == 409
    # it holds neither a place nor room, though its row is still there
    execute(migrated_db, rows(party, TRACKS_MOST - 1))
    execute(migrated_db, "UPDATE tracks SET size = 52428800 WHERE NOT claimed")
    assert owner.ask("GET", f"{second}/tracks").json()["used"] == TRACKS_MOST - 1
    assert owner.ask("POST", f"{party}/tracks", json=said(b"x")).status_code == 201
    assert query_scalar(migrated_db, TRACKS) == TRACKS_MOST
    assert query_scalar(migrated_db, LEFT) == 0  # no upload began: no file


def test_an_upload_that_died_leaves_its_file_written_down(
    owner: Browser, migrated_db: str
) -> None:
    party = make(owner)
    dead = "now() - interval '1 second'"
    execute(migrated_db, rows(party, 3, until=dead), rows(party, 1))
    assert owner.ask("GET", f"{party}/tracks").json()["used"] == 1
    assert owner.ask("POST", f"{party}/tracks", json=said(b"x")).status_code == 201
    assert query_scalar(migrated_db, TRACKS) == 2
    assert query_scalar(migrated_db, LEFT) == 3


def test_the_terms_hold_one_another() -> None:
    """No upload lives as long as its row waits."""
    assert places.BODY + places.WRITE < places.HOLD
    assert places.START < places.HOLD


def test_a_file_that_comes_too_long(
    owner: Browser, migrated_db: str, s3: Double, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(places, "BODY", places.BODY * 0)
    party = make(owner)
    assert wrong(send(owner, party, mp3())) == "broken"
    assert known(migrated_db, s3) == (0, 0, 0)


# -- the storage is down -------------------------------------------------------------


def test_a_file_that_is_not_stored(
    owner: Browser, migrated_db: str, s3: Double, caplog: pytest.LogCaptureFixture
) -> None:
    party = make(owner)
    for status, code in (
        (503, "SlowDown"),
        (403, "AccessDenied"),
        (404, "NoSuchBucket"),
        (507, "StorageFull"),
    ):
        s3.answers = [(status, code)]
        failed = send(owner, party, mp3())
        error = {"class": "unavailable", "message": "Temporarily unavailable"}
        assert (failed.status_code, failed.json()) == (503, {"error": error}), code
    # whether a file came of it nobody knows: it is written down, to its term
    assert known(migrated_db, s3) == (0, 4, 0)
    waits = "SELECT min(extract(epoch FROM not_before - now())::int) FROM leftovers"
    left = query_scalar(migrated_db, waits)
    assert isinstance(left, int)
    assert 2000 <= left <= 2100
    events = [each.__dict__.get("event") for each in caplog.records]
    assert events.count("music.not_stored") == 4
    s3.answers = [(200, "")]
    assert send(owner, party, mp3()).status_code == 200


def test_probe_MX_7_a_removal_with_the_storage_down(
    owner: Browser, migrated_db: str, s3: Double, caplog: pytest.LogCaptureFixture
) -> None:
    """To the person the track and the party are gone; the files are written down."""
    party, second = make(owner), make(owner)
    one, two = (send(owner, party, mp3(each)).json()["id"] for each in "ab")
    place(owner, party, mp3("awaited"))
    assert send(owner, second, mp3("c")).status_code == 200
    s3.answers = [(503, "SlowDown")]
    asked = len(s3.asked)
    assert owner.ask("DELETE", f"{party}/tracks/{one}").status_code == 204
    assert len(owner.ask("GET", f"{party}/tracks").json()["tracks"]) == 1
    assert known(migrated_db, s3) == (3, 1, 3)
    assert owner.ask("DELETE", party).status_code == 204
    assert owner.ask("GET", party).json() == NOT_FOUND
    assert owner.ask("GET", f"{party}/tracks").json() == NOT_FOUND
    assert known(migrated_db, s3) == (1, 2, 3)
    named = "SELECT string_agg(track_id::text, ' ' ORDER BY track_id) FROM leftovers"
    assert query_scalar(migrated_db, named) == " ".join(sorted((one, two)))
    assert len(s3.asked) == asked + 2  # one try each
    assert [each.__dict__.get("event") for each in caplog.records].count(
        "music.left"
    ) == 2
    s3.answers = [(200, "")]
    assert owner.ask("DELETE", second).status_code == 204
    assert known(migrated_db, s3) == (0, 2, 2)


def test_a_party_goes_with_all_its_music(
    owner: Browser, migrated_db: str, s3: Double
) -> None:
    party, second = make(owner), make(owner)
    for salt in "abc":
        assert send(owner, party, mp3(salt)).status_code == 200
    assert send(owner, second, mp3("a")).status_code == 200
    execute(migrated_db, OVER.format(party.rpartition("/")[2]))
    # one that is over: a track of it is removed, and it is too
    track = owner.ask("GET", f"{party}/tracks").json()["tracks"][0]["id"]
    assert owner.ask("DELETE", f"{party}/tracks/{track}").status_code == 204
    assert owner.ask("DELETE", party).status_code == 204
    assert known(migrated_db, s3) == (1, 0, 1)


def test_a_file_that_does_not_go_stops_no_other(
    owner: Browser, migrated_db: str, s3: Double
) -> None:
    """Changed by MX-19: every one is tried, and the one that stays is written down."""
    party = make(owner)
    for salt in "abcd":
        assert send(owner, party, mp3(salt)).status_code == 200
    s3.answers = [(200, ""), (503, "SlowDown"), (200, "")]
    assert owner.ask("DELETE", party).status_code == 204
    assert known(migrated_db, s3) == (0, 1, 1)
    assert [method for method, _ in s3.asked].count("DELETE") == 4


# -- the rows hold what they can -----------------------------------------------------


def test_the_database_holds_the_limits_of_a_track(
    owner: Browser, migrated_db: str
) -> None:
    """One row is changed, and it is said which limit is in the way: of two rows made
    alike another one would answer first."""
    party = make(owner)
    execute(migrated_db, rows(party, 2))
    one = query_scalar(migrated_db, "SELECT max(id::text) FROM tracks")
    for wrong_one, code, limit in (
        ("size = 0", 23514, "tracks_size"),
        ("size = 62914561", 23514, "tracks_size"),
        ("sha256 = 'x'", 23514, "tracks_sha256"),
        ("sha256 = upper(sha256)", 23514, "tracks_sha256"),
        ("title = repeat('a', 201)", 23514, "tracks_texts"),
        ("artist = repeat('a', 201)", 23514, "tracks_texts"),
        ("seconds = 0", 23514, "tracks_seconds"),
        ("seconds = 86401", 23514, "tracks_seconds"),
        ("claimed = false", 23514, "tracks_claimed"),
        ("party_id = gen_random_uuid()", 23503, "tracks_party_id_fkey"),
        # two alike in one party
        (
            f"sha256 = (SELECT sha256 FROM tracks WHERE id <> '{one}')",  # noqa: S608
            23505,
            "tracks_once",
        ),
    ):
        said = rf"sqlstate {code};.* constraint_name {limit}\b"
        with pytest.raises(Exception, match=said):
            execute(
                migrated_db,
                f"UPDATE tracks SET {wrong_one} WHERE id = '{one}'",  # noqa: S608
            )
    execute(
        migrated_db,
        "UPDATE tracks SET size = 52428800, title = repeat('ы', 200), seconds = 86400",
    )


# -- the log ---------------------------------------------------------------------------


def _signed_in(url: str) -> dict[str, str]:
    state = httpx.get(url + START).cookies[ATTEMPT]
    entered = httpx.get(
        f"{url}{RETURN}?code=7.Anna&state={state}",
        headers={"Cookie": f"{ATTEMPT}={state}"},
    )
    return {"Origin": FRONTEND, "Cookie": f"{SESSION}={entered.cookies[SESSION]}"}


def test_no_text_of_a_file_is_in_the_log(
    migrated_db: str,
    redis_url: str,
    clean_redis: Redis,
    comms: Comms,
    s3: Double,
    tmp_path: Path,
) -> None:
    """A name, a title, an artist: of a file taken, refused, not stored, and one the
    database will not take."""
    log = tmp_path / "log"
    secret = [f"{NAME}-{each}" for each in ("file", "title", "artist")]
    with server(log, migrated_db, redis_url, comms, s3.url) as url:
        mine = _signed_in(url)
        party = (
            f"{PARTIES}/"
            + httpx.post(url + PARTIES, json=form(), headers=mine).json()["id"]
        )

        def sent(body: bytes) -> int:
            asked = said(body, f"{secret[0]}.mp3")
            taken = httpx.post(f"{url}{party}/tracks", json=asked, headers=mine)
            where = address(party, taken.json()["id"])
            return httpx.put(url + where, content=body, headers=mine).status_code

        tags = (secret[1], secret[2])
        codes = [sent(mp3("1", tags)), sent(b"no music"), sent(mp3("2"))]
        s3.answers = [(503, "SlowDown")]
        codes.append(sent(mp3("3", tags)))
        s3.answers = [(200, "")]
        check = f"CONSTRAINT nobody CHECK (title <> '{secret[1]}') NOT VALID"
        execute(migrated_db, f"ALTER TABLE tracks ADD {check}")
        codes.append(sent(mp3("4", tags)))
    assert codes == [200, 422, 200, 503, 500]
    written = log.read_text(encoding="utf-8")
    assert "constraint_name nobody" in written
    assert f"PUT {UPLOADS}/" in written
    for value in (NAME, "X-Amz-"):
        assert value not in written
    # the fifth: its file came to the storage, its row did not become a track
    assert known(migrated_db, s3) == (2, 2, 3)
