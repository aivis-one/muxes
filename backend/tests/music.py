"""Files of the tests on their way to a party, and what became of them."""

import hashlib
from uuid import uuid4

import httpx

from tests.conftest import query_scalar
from tests.parties import faults
from tests.s3_double import Double
from tests.signin import Browser

UPLOADS = "/api/v1/uploads"
TRACKS = "SELECT count(*) FROM tracks"
LEFT = "SELECT count(*) FROM leftovers"


def said(body: bytes, name: str = "x.mp3", **changed: object) -> dict[str, object]:
    """What the page says of a file."""
    digest = hashlib.sha256(body).hexdigest()
    return {"name": name, "size": len(body), "sha256": digest, **changed}


def place(who: Browser, party: str, body: bytes, name: str = "x.mp3") -> str:
    """A place for the file; the address to send it to."""
    answer = who.ask("POST", f"{party}/tracks", json=said(body, name))
    assert answer.status_code == 201, answer.text
    return address(party, answer.json()["id"])


def address(party: str, track: str) -> str:
    return f"{UPLOADS}/{party.rpartition('/')[2]}/{track}"


def send(who: Browser, party: str, body: bytes, name: str = "x.mp3") -> httpx.Response:
    return who.ask("PUT", place(who, party, body, name), content=body)


def titles(who: Browser, party: str) -> list[str]:
    answer = who.ask("GET", f"{party}/tracks")
    assert answer.status_code == 200, answer.text
    return [each["title"] for each in answer.json()["tracks"]]


def wrong(answer: httpx.Response) -> str:
    """The word for what is wrong with a file."""
    found = faults(answer)
    assert isinstance(found, dict)
    assert list(found) == ["file"]
    return str(found["file"])


def known(database: str, s3: Double) -> tuple[int, int, int]:
    """How many tracks, leftovers and files there are, once every file is found to
    be named by one of the first two."""
    named = query_scalar(
        database,
        "SELECT string_agg('/music/' || party_id || '/' || id, ' ') FROM "
        "(SELECT party_id, id FROM tracks UNION ALL "
        "SELECT party_id, track_id FROM leftovers) AS every",
    )
    assert set(s3.there) <= set(str(named or "").split())
    tracks, left = query_scalar(database, TRACKS), query_scalar(database, LEFT)
    assert isinstance(tracks, int)
    assert isinstance(left, int)
    return tracks, left, len(s3.there)


ROWS = (
    "INSERT INTO tracks (id, party_id, sha256, size, title, artist, until, claimed) "
    "SELECT gen_random_uuid(), '{party}', "
    "encode(sha256((g || '{salt}')::bytea), 'hex'), {size}, 't', '', {until}, true "
    "FROM generate_series(1, {count}) AS g"
)


def rows(party: str, count: int, size: int = 1, until: str = "NULL") -> str:
    """SQL of ``count`` tracks that are there, with no files."""
    number, salt = party.rpartition("/")[2], uuid4()
    return ROWS.format(party=number, count=count, size=size, until=until, salt=salt)
