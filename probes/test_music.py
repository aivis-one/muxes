"""The probe of MX-7 on a server: a file goes from the page's requests through the
machine's nginx to the storage, and is read back through both proxies.

The product gives no link to a track yet: the link is of the probe's own route."""

import hashlib
import json
import time
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from probes.chain import API, Answer, Chain
from probes.test_signin import PAGE, Browser
from probes.track import content

MIB = 1024 * 1024
FRAME = b"\xff\xfb\x90\x00" + bytes(413)
NAME = "Invented-name-of-a-file"
PARTIES = f"https://{API}/api/v1/parties"


def music(size: int) -> bytes:
    """An mp3 by its beginning, no two alike."""
    return FRAME * 3 + content(uuid4(), size - 3 * len(FRAME))


def said(answer: Answer) -> dict[str, object]:
    found = json.loads(answer.body)
    assert isinstance(found, dict)
    return found


def party_form() -> bytes:
    now = datetime.now(UTC)
    starts, ends = (
        (now + timedelta(hours=ahead)).strftime("%Y-%m-%dT%H:%M") for ahead in (1, 5)
    )
    form = {"name": "x", "zone": "UTC", "starts": starts, "ends": ends}
    return json.dumps({**form, "attempt": str(uuid4())}).encode()


def new_party(owner: Browser) -> str:
    made = owner.ask("POST", PARTIES, party_form())
    assert made.status == 201, made.body
    return str(said(made)["id"])


def ask_place(owner: Browser, party: str, body: bytes) -> Answer:
    form = {
        "name": f"{NAME}.mp3",
        "size": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
    }
    return owner.ask("POST", f"{PARTIES}/{party}/tracks", json.dumps(form).encode())


def place(owner: Browser, party: str, body: bytes) -> str:
    taken = ask_place(owner, party, body)
    assert taken.status == 201, taken.body
    return f"https://{API}/api/v1/uploads/{party}/{said(taken)['id']}"


def tracks(owner: Browser, party: str) -> list[dict[str, object]]:
    found = said(owner.ask("GET", f"{PARTIES}/{party}/tracks"))["tracks"]
    assert isinstance(found, list)
    return found


def test_probe_MX_7_a_file_goes_all_the_way(chain: Chain) -> None:
    owner = Browser(chain)
    assert owner.sign_in("7000000003.Invented-Vera") == f"{PAGE}/"
    party = new_party(owner)
    file = {"Content-Type": "application/octet-stream"}
    links = []
    for size in (100_000, 50 * MIB):
        body = music(size)
        sent = chain.ask("PUT", place(owner, party, body), owner.headers | file, body)
        assert sent.status == 200, sent.body
        assert sent.all("access-control-allow-origin") == [PAGE]
        track = said(sent)
        assert track["title"] == NAME
        assert track["id"] in [each["id"] for each in tracks(owner, party)]
        link = chain.link(UUID(party), UUID(str(track["id"])))
        whole = chain.ask("GET", link)
        assert (whole.status, whole.all("content-type")) == (200, ["audio/mpeg"])
        assert whole.body == body
        links.append(link)

    # A file reaches the application as it comes, not when the nginx has it whole:
    # half of one is answered, by the application, and the rest is never sent. The
    # place has served already, so nothing here depends on which request is first.
    body = music(3 * MIB)
    where = place(owner, party, body)
    whole = chain.ask("PUT", where, owner.headers | file, body)
    assert whole.status == 200
    half = chain.ask_with_part("PUT", where, owner.headers | file, body, 2 * MIB)
    assert (half.status, said(half)["error"]) == (
        409,
        {"class": "conflict", "message": "The place has served"},
    )

    # The limit of the path is its own: the application says no to what is over
    # 50 MB, and every other address takes no more than before.
    over = {"name": "x", "size": 50 * MIB + 1, "sha256": "0" * 64}
    refused = owner.ask("POST", f"{PARTIES}/{party}/tracks", json.dumps(over).encode())
    assert refused.status == 422
    where = place(owner, party, music(2000))
    longer = chain.ask("PUT", where, owner.headers, bytes(50 * MIB + 1))
    assert (longer.status, longer.all("access-control-allow-origin")) == (422, [PAGE])
    large = chain.ask("POST", PARTIES, owner.headers, bytes(MIB + 1))
    assert large.status == 413

    # gone with the party, and from the storage right after the answer
    assert owner.ask("DELETE", f"{PARTIES}/{party}").status == 204
    deadline = time.monotonic() + 10
    while {chain.ask("GET", link).status for link in links} != {404}:
        assert time.monotonic() < deadline
        time.sleep(0.2)
    for name in ("app", "worker", "frontend", "edge"):
        assert NAME not in chain.log(name), name
    assert "/api/v1/uploads/" in chain.log("app")
