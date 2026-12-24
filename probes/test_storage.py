"""Probes of MX-4: a track is read by a signed link through both proxies of a
server -- the machine's nginx and the frontend's -- and nothing else is.

Nobody had put a signature through two proxies on the machine before: the
signature covers the host, and each proxy could change it. ``probes/chain.py``
stands the way up in docker; without docker, or without the machine
(``PRIDEM_PYTHON``), the probes are red.
"""

import re
import time
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

from probes.chain import FILES, FRONTEND, STACK_ENV, Chain
from probes.track import content

MIB = 1024 * 1024
PAGE = f"https://{FRONTEND}"
TO_PAGE = "access-control-allow-origin"
SECRETS = [
    STACK_ENV[name]
    for name in ("STORAGE_SECRET_KEY", "RUSTFS_SECRET_KEY", "POSTGRES_PASSWORD")
]


def back(chain: Chain, link: str) -> None:
    """The storage stood up again: the link is read, and nothing was restarted.
    The proxy keeps the storage's address for ten seconds."""
    deadline = time.monotonic() + 20
    while (got := chain.ask("GET", link)).status != 200:
        assert time.monotonic() < deadline, got.status
        time.sleep(0.5)


def signature(link: str) -> str:
    found = re.search(r"X-Amz-Signature=([0-9a-f]{64})", link)
    assert found is not None
    return found.group(1)


@pytest.mark.parametrize("size", [0, 100_000, 50 * MIB], ids=["empty", "small", "50M"])
def test_probe_MX_4_a_track_is_read_through_both_proxies(
    chain: Chain, size: int
) -> None:
    party, track = uuid4(), uuid4()
    assert chain.app("GET", party, track) is False
    chain.put(party, track, size)
    assert chain.app("GET", party, track) is True
    assert chain.app("GET", uuid4(), track) is False  # not another party's
    link = chain.link(party, track)
    assert link.startswith(f"https://{FILES}/music/{party}/{track}?")
    whole, body = chain.ask("GET", link), content(track, size)
    assert (whole.status, whole.all("content-length")) == (200, [str(size)])
    assert whole.body == body
    assert whole.all("content-type") == ["audio/mpeg"]

    middle = size // 2
    parts = {
        "bytes=0-99": (0, 100),
        f"bytes={middle}-{middle + 999}": (middle, middle + 1000),
        f"bytes={size - 70}-": (size - 70, size),
    }
    for asked, (start, end) in parts.items() if size else ():
        part = chain.ask("GET", link, {"Range": asked})
        assert part.status == 206, asked
        assert part.all("content-range") == [f"bytes {start}-{end - 1}/{size}"]
        assert part.body == body[start:end]
    assert chain.ask("GET", link, {"Range": f"bytes={size}-"}).status == 416

    assert chain.app("DELETE", party, track) is None
    assert chain.app("DELETE", party, track) is None  # deleted already
    assert chain.app("GET", party, track) is False
    assert chain.ask("GET", link).status == 404


def test_probe_MX_4_everything_else_is_refused(chain: Chain) -> None:
    party, track, other = uuid4(), uuid4(), uuid4()
    chain.put(party, track, 1000)
    chain.put(party, other, 1000)
    link = chain.link(party, track)
    bare, _, query = link.partition("?")
    wrong = "0" * 64 if signature(link) != "0" * 64 else "1" * 64
    for refused in (
        bare,
        link.replace(signature(link), wrong),
        link.replace(str(track), str(other)),
        re.sub(r"X-Amz-Expires=\d+", "X-Amz-Expires=6000", link),
    ):
        got = chain.ask("GET", refused)
        assert got.status == 403, refused.partition("?")[0]
        assert content(track, 20) not in got.body
    short = chain.link(party, track, 1)
    time.sleep(3)
    assert chain.ask("GET", short).status == 403

    for method in ("HEAD", "PUT", "DELETE", "POST", "OPTIONS"):
        assert chain.ask(method, link).status == 405, method
    for path in (
        "/",
        "/music",
        "/music/",
        f"/music/?list-type=2&{query}",
        f"/music/{party}/",
        f"/music/{party}/{track}/x",
        f"/music/{party}/{track}.mp3",
        f"/other/{party}/{track}?{query}",
        "/index.html",
        "/config.json",
        "/health",
    ):
        assert chain.ask("GET", f"https://{FILES}{path}").status == 404, path
    # the domain of the page has the page, never a track
    page = chain.ask("GET", f"{PAGE}/music/{party}/{track}?{query}")
    assert (page.status, b'<div id="app">' in page.body) == (200, True)
    # ...and all that time the track is there, whole
    assert chain.ask("GET", link).body == content(track, 1000)


def test_probe_MX_4_only_the_page_may_take_it(chain: Chain) -> None:
    """One header, the page's own origin, on whatever comes back: a refusal
    without it is a nameless network error to the page."""
    party, track = uuid4(), uuid4()
    chain.put(party, track, 1000)
    link = chain.link(party, track)
    gone = chain.link(party, uuid4())
    asked = {
        200: ("GET", link, {}),
        206: ("GET", link, {"Range": "bytes=0-9"}),
        403: ("GET", link.partition("?")[0], {}),
        404: ("GET", gone, {}),
        405: ("PUT", link, {}),
        416: ("GET", link, {"Range": "bytes=5000-"}),
    }
    for origin in (PAGE, "https://another.test"):
        for status, (method, url, headers) in asked.items():
            got = chain.ask(method, url, {**headers, "Origin": origin})
            assert got.status == status
            assert got.all(TO_PAGE) == [PAGE], status
            assert got.all("cache-control") == ["no-store"], status
    assert chain.ask("GET", link).status == 200  # no Origin: the signature is the right

    chain.stop_storage()
    try:
        fallen = chain.ask("GET", link, {"Origin": PAGE})
        assert (fallen.status, fallen.all(TO_PAGE)) == (502, [PAGE])
        # the product goes on without it, and says what it cannot
        assert chain.ask("GET", f"{PAGE}/").status == 200
        said = chain.app("GET", party, track)
        assert said == {
            "error": {"class": "unavailable", "message": "StorageUnavailableError"}
        }
        assert chain.link(party, track).startswith(f"https://{FILES}/")
    finally:
        chain.start_storage()
    back(chain, link)


def test_probe_MX_4_no_log_has_a_signature_or_a_secret(chain: Chain) -> None:
    party, track = uuid4(), uuid4()
    chain.put(party, track, 1000)
    link = chain.link(party, track)
    query = urlsplit(link).query
    assert chain.ask("GET", link).status == 200
    # opened on the page's domain, and named as where a request came from
    assert chain.ask("GET", f"{PAGE}/music/{party}/{track}?{query}").status == 200
    assert chain.ask("GET", f"{PAGE}/config.json", {"Referer": link}).status == 200
    assert chain.ask("GET", link, {"Referer": link}).status == 200
    chain.stop_storage()
    try:
        assert chain.ask("GET", link).status == 502
        chain.app("GET", party, track)
    finally:
        chain.start_storage()
    back(chain, link)

    logs = {name: chain.log(name) for name in ("app", "frontend")}
    # they are the logs of these requests, not empty ones
    assert str(track) in logs["app"]
    assert f'"GET /music/{party}/{track}" 200' in logs["frontend"]
    assert f'"GET /music/{party}/{track}" 502' in logs["frontend"]
    hidden = [signature(link), "X-Amz-", *SECRETS]
    for name, text in logs.items():
        for secret in hidden:
            assert secret not in text, f"{name}: a signature or a secret"
    # KNOWN CEILING at the route `files` of primer.yaml: the machine's has it.
    # When this is red, the machine learnt to keep it out: the marker goes.
    assert signature(link) in chain.log("edge")


def test_probe_MX_4_the_storage_is_prepared_twice(chain: Chain) -> None:
    party, track = uuid4(), uuid4()
    chain.put(party, track, 1000)
    again = chain.prepare()
    assert "1 buckets (0 created now)" in again
    assert "1 found and updated, 0 created" in again
    assert "every bucket is private" in chain.prepare("--check")
    assert chain.prepare_fails("--other")

    # what a hand changed is seen by --check and put back by the job: a rule
    # that would delete the music, a bucket opened to everybody
    for changed in (
        "rc ilm rule add local/music --expiry-days 1",
        "rc anonymous set download local/music",
    ):
        chain.by_root(changed)
        assert chain.prepare_fails("--check"), changed
        chain.prepare()
        assert "exactly its registry rule" in chain.prepare("--check")
    assert chain.ask("GET", f"https://{FILES}/music/{party}/{track}").status == 403
    assert chain.ask("GET", chain.link(party, track)).body == content(track, 1000)

    # a new secret of the backend's key reaches the storage: the application,
    # which still has the old one, is refused; and the old one comes back
    chain.prepare(key="probe-stand-in-of-another-key-0000000001")
    refused = chain.app("GET", party, track)
    assert refused == {
        "error": {"class": "unavailable", "message": "StorageRefusedError"}
    }
    chain.prepare()
    assert chain.app("GET", party, track) is True
