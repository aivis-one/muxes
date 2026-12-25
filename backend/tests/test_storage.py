"""The client of the storage: names, links, and failures by their kinds.

That a link opens a track on a server is the probe of MX-4 (``probes/``)."""

import asyncio
import hashlib
import hmac
import io
import json
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable, Iterator
from urllib.parse import parse_qs, quote, urlsplit
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

import app.core.storage
import app.main
from app.config import Settings
from app.core.storage import (
    PIECE,
    BucketMissingError,
    Storage,
    StorageError,
    StorageRefusedError,
    StorageUnavailableError,
    TrackMissingError,
    object_key,
)
from app.main import create_app
from tests.conftest import (
    BACKEND,
    FILES_URL,
    RELEASE,
    SIGN_IN_ENV,
    STORAGE_ENV,
    STORAGE_SECRET,
    client_for,
    settings_for,
)
from tests.s3_double import Double, s3_double

PARTY = UUID("11111111-1111-4111-8111-111111111111")
TRACK = UUID("22222222-2222-4222-8222-222222222222")
KEY = f"{PARTY}/{TRACK}"
NOWHERE = "postgresql+asyncpg://u:p@127.0.0.1:1/d", "redis://127.0.0.1:1/15"


def used[T](url: str | None, act: Callable[[Storage], Awaitable[T]]) -> T:
    """What ``act`` gives on a storage at ``url``, opened for it."""

    async def run() -> T:
        storage = Storage(settings_for(*NOWHERE, url))
        async with storage.opened():
            return await act(storage)

    return asyncio.run(run())


@pytest.fixture
def s3() -> Iterator[Double]:
    with s3_double() as double:
        yield double


# -- the name ------------------------------------------------------------------


def test_a_track_is_two_numbers() -> None:
    assert object_key(PARTY, TRACK) == KEY
    for party, track in ((str(PARTY), TRACK), (PARTY, str(TRACK)), (PARTY, "../x")):
        with pytest.raises(TypeError, match="two UUIDs"):
            object_key(party, track)  # type: ignore[arg-type]


# -- what is asked of the storage ----------------------------------------------


def test_a_track_is_put_from_bytes_and_from_a_file(s3: Double) -> None:
    """The file is read from where it stands."""
    file = io.BytesIO(b"tag|music")
    file.seek(4)
    used(s3.url, lambda s: s.put(PARTY, TRACK, b"music", "audio/mpeg"))
    used(s3.url, lambda s: s.put(PARTY, TRACK, file, "audio/ogg"))
    used(s3.url, lambda s: s.put(PARTY, TRACK, b"", "audio/mpeg"))
    assert s3.asked == [("PUT", f"/music/{KEY}")] * 3
    assert [b"music" in body for body in s3.bodies] == [True, True, False]
    assert b"tag" not in s3.bodies[1]
    assert s3.types == ["audio/mpeg", "audio/ogg", "audio/mpeg"]


def got(url: str) -> bytes:
    file = io.BytesIO()
    used(url, lambda s: s.get(PARTY, TRACK, file))
    return file.getvalue()


def test_a_track_is_got_whole(s3: Double) -> None:
    body = bytes(range(256)) * 10_000  # more than one piece of it
    assert len(body) > 2 * PIECE
    s3.there[f"/music/{KEY}"] = body
    assert got(s3.url) == body
    assert s3.asked == [("GET", f"/music/{KEY}")]


def test_a_missing_track_is_told_from_a_storage_that_is_down(s3: Double) -> None:
    with pytest.raises(TrackMissingError, match=r"^music$"):
        got(s3.url)
    s3.answers = [(404, "NoSuchBucket")]
    with pytest.raises(BucketMissingError):
        got(s3.url)


def test_a_track_cut_off_half_way_is_a_failure(s3: Double) -> None:
    """Never a shorter track."""
    s3.there[f"/music/{KEY}"] = b"x" * 100_000
    s3.cut = 50_000
    with pytest.raises(StorageError):
        got(s3.url)


def test_a_track_is_there_or_not(s3: Double) -> None:
    assert used(s3.url, lambda s: s.exists(PARTY, TRACK)) is True
    assert s3.asked == [("HEAD", f"/music/{KEY}")]
    s3.answers = [(404, ""), (200, "")]
    assert used(s3.url, lambda s: s.exists(PARTY, TRACK)) is False
    assert s3.asked[1:] == [("HEAD", f"/music/{KEY}"), ("HEAD", "/music")]


def test_a_missing_bucket_is_no_missing_track(s3: Double) -> None:
    s3.answers = [(404, "")]
    with pytest.raises(BucketMissingError, match=r"^music$"):
        used(s3.url, lambda s: s.exists(PARTY, TRACK))
    s3.answers = [(404, ""), (403, "")]
    with pytest.raises(StorageRefusedError):
        used(s3.url, lambda s: s.exists(PARTY, TRACK))


def test_a_track_is_deleted(s3: Double) -> None:
    s3.answers = [(204, "")]
    used(s3.url, lambda s: s.delete(PARTY, TRACK))
    assert s3.asked == [("DELETE", f"/music/{KEY}")]


# -- failures --------------------------------------------------------------------

ACTIONS: dict[str, Callable[[Storage], Awaitable[object]]] = {
    "put": lambda s: s.put(PARTY, TRACK, b"x", "audio/mpeg"),
    "delete": lambda s: s.delete(PARTY, TRACK),
    "get": lambda s: s.get(PARTY, TRACK, io.BytesIO()),
}


@pytest.mark.parametrize("action", sorted(ACTIONS))
@pytest.mark.parametrize(
    ("status", "code", "kind"),
    [
        (404, "NoSuchBucket", BucketMissingError),
        (403, "AccessDenied", StorageRefusedError),
        (403, "SignatureDoesNotMatch", StorageRefusedError),
        (500, "InternalError", StorageUnavailableError),
        (503, "SlowDown", StorageUnavailableError),
        (400, "InvalidRequest", StorageError),
    ],
)
def test_a_failure_is_told_by_its_kind_after_one_try(
    s3: Double, action: str, status: int, code: str, kind: type[StorageError]
) -> None:
    s3.answers = [(status, code)]
    with pytest.raises(StorageError) as told:
        used(s3.url, ACTIONS[action])
    assert type(told.value) is kind
    assert str(told.value) == (
        "music" if kind is BucketMissingError else f"music: {code}"
    )
    assert len(s3.asked) == 1


@pytest.mark.parametrize("action", [*sorted(ACTIONS), "exists"])
def test_a_storage_that_is_down_is_unavailable(action: str) -> None:
    """And its address is not in the text."""
    act = ACTIONS.get(action, lambda s: s.exists(PARTY, TRACK))
    with pytest.raises(StorageUnavailableError) as told:
        used(None, act)
    assert str(told.value) == "music: EndpointConnectionError"


def test_a_storage_that_is_silent_is_given_up_on(
    silent_redis_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A socket that takes the connection and never answers."""
    monkeypatch.setattr(app.core.storage, "READ_TIMEOUT_S", 1)
    url = f"http://{urlsplit(silent_redis_url).netloc}"
    started = time.monotonic()
    with pytest.raises(StorageUnavailableError, match="ReadTimeoutError"):
        used(url, ACTIONS["delete"])
    assert time.monotonic() - started < 10


def test_the_storage_is_used_in_the_lifespan_alone() -> None:
    storage = Storage(settings_for(*NOWHERE))

    async def lifespan() -> None:
        async with storage.opened():
            await storage.link(PARTY, TRACK, 1)

    for _ in ("before", "after"):
        for act in (storage.delete(PARTY, TRACK), storage.link(PARTY, TRACK, 1)):
            with pytest.raises(RuntimeError, match="outside the application's"):
                asyncio.run(act)
        asyncio.run(lifespan())


def test_the_application_is_ready_without_the_storage(
    client_at_head: TestClient,
) -> None:
    """The suite's application has no storage: it is up all the same."""
    assert client_at_head.get("/ready").status_code == 200
    assert client_at_head.get("/health").json()["status"] == "ok"


def test_the_application_opens_the_storage_and_closes_it(
    migrated_db: str, redis_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    made: list[Storage] = []

    def make(settings: Settings) -> Storage:
        made.append(Storage(settings))
        return made[-1]

    monkeypatch.setattr(app.main, "Storage", make)
    for _ in client_for(create_app(settings_for(migrated_db, redis_url))):
        (storage,) = made
        assert asyncio.run(storage.link(PARTY, TRACK, 1)).startswith(FILES_URL)
    with pytest.raises(RuntimeError, match="outside the application's lifespan"):
        asyncio.run(storage.link(PARTY, TRACK, 1))


# -- the link --------------------------------------------------------------------


def _signature(link: str) -> str:
    """The SigV4 signature ``link`` must have, reckoned here by the rules of
    S3 and not by the library: a GET, its path, its query, its host."""
    parts = urlsplit(link)
    query = {name: values[0] for name, values in parse_qs(parts.query).items()}
    del query["X-Amz-Signature"]
    _, day, region, service, last = query["X-Amz-Credential"].split("/")
    named = "&".join(f"{k}={quote(v, safe='')}" for k, v in sorted(query.items()))
    head = ("GET", parts.path, named, f"host:{parts.netloc}", "", "host")
    request = "\n".join((*head, "UNSIGNED-PAYLOAD"))
    digest = hashlib.sha256(request.encode()).hexdigest()
    scope = f"{day}/{region}/{service}/{last}"
    said = "\n".join(["AWS4-HMAC-SHA256", query["X-Amz-Date"], scope, digest])
    key = f"AWS4{STORAGE_SECRET}".encode()
    for each in (day, region, service, last, said):
        key = hmac.new(key, each.encode(), hashlib.sha256).digest()
    return key.hex()


@pytest.mark.parametrize("seconds", [1, 600, 604800])
def test_a_link_is_signed_for_the_public_address(seconds: int) -> None:
    """With no storage at all: nothing is asked of it."""
    link = used(None, lambda s: s.link(PARTY, TRACK, seconds))
    assert link.startswith(f"{FILES_URL}/music/{KEY}?")
    query = parse_qs(urlsplit(link).query)
    assert query["X-Amz-Expires"] == [str(seconds)]
    assert query["X-Amz-SignedHeaders"] == ["host"]
    assert query["X-Amz-Credential"][0].startswith("muxes-app/")
    assert query["X-Amz-Signature"] == [_signature(link)]
    assert STORAGE_SECRET not in link


@pytest.mark.parametrize("seconds", [0, -1, 604801, True, 1.5])
def test_a_link_of_another_time_is_not_made(seconds: int) -> None:
    with pytest.raises(ValueError, match="1 to 604800 seconds"):
        used(None, lambda s: s.link(PARTY, TRACK, seconds))


SIGN = """
import asyncio, json, logging, logging.config, sys
from pathlib import Path
from uuid import UUID
from app.config import Settings
from app.core.storage import Storage
config = json.loads(Path("logging.json").read_text())
config["root"]["level"] = "DEBUG"
if sys.argv[1] == "bare":
    del config["loggers"]["botocore"], config["loggers"]["aiobotocore"]
logging.config.dictConfig(config)
async def main():
    storage = Storage(Settings())
    async with storage.opened():
        return await storage.link(UUID(int=1), UUID(int=2), 600)
print(asyncio.run(main()), file=sys.stderr)
"""


@pytest.mark.parametrize("config", ["shipped", "bare"])
def test_no_signature_is_in_the_log_even_at_debug(config: str) -> None:
    """The library writes the signature at DEBUG; logging.json holds it higher.
    The pair: without its two lines the signature is in the log."""
    database, redis = NOWHERE
    done = subprocess.run(
        [sys.executable, "-c", SIGN, config],
        cwd=BACKEND,
        env={
            "PATH": "",
            "PYTHONPATH": str(BACKEND),
            "EDITION": "core",
            "PRIMER_RELEASE": RELEASE,
            "PRIMER_COMMIT": "0" * 40,
            "DATABASE_URL": database,
            "REDIS_URL": redis,
            **STORAGE_ENV,
            **SIGN_IN_ENV,
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    signature = parse_qs(urlsplit(done.stderr.strip()).query)["X-Amz-Signature"][0]
    lines = [json.loads(line) for line in done.stdout.splitlines()]
    assert any(line["level"] == "debug" for line in lines)
    assert (signature in done.stdout) is (config == "bare")
    assert STORAGE_SECRET not in done.stdout
