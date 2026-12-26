"""The probes of MX-24 on a server: the policy of the page, as it comes through both
proxies, and Chrome that keeps it. Every other probe with a laptop holds it too
(``probes/laptop.py``)."""

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from probes.chain import API, FILES, FRONTEND, Chain
from probes.laptop import Chrome, Laptop
from probes.test_music import PARTIES, said
from probes.test_remote import at
from probes.test_screen import (
    PAGE,
    START,
    Queue,
    begins,
    music,
    new_party,
    owner,
    running,
)
from probes.test_signin import Browser
from probes.test_worker import measured, send, until

__all__ = ["owner", "running"]

CSP = "content-security-policy"
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "font-src 'self'; media-src blob:; "
    f"connect-src 'self' https://{API} https://{FILES}; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
STRANGER = "https://stranger.example"

# What a script would do that got into the page. `refused` -- the parts of the policy
# that said no, as the browser tells them; `ran` -- what was done all the same. `eval`
# is not tried: Chrome lets whoever debugs it, and this is run so. The header has it.
INTRUDER = f"""(async () => {{
  const refused = [], ran = []
  document.addEventListener('securitypolicyviolation', (event) =>
    refused.push(event.effectiveDirective))
  const put = (tag, given) => document.body.append(
    Object.assign(document.createElement(tag), given))
  put('script', {{ textContent: 'window.inline = 1' }})
  put('div', {{ innerHTML: '<b onclick="window.handler = 1">x</b>' }})
  document.querySelector('b[onclick]').click()
  put('script', {{ src: '{STRANGER}/x.js', onload: () => ran.push('script') }})
  put('script', {{ src: 'data:text/javascript,window.data = 1' }})
  put('style', {{ textContent: 'body {{ outline: 3px solid red }}' }})
  put('img', {{ src: '{STRANGER}/x.png', onload: () => ran.push('img') }})
  put('iframe', {{ src: '{STRANGER}/' }})
  put('base', {{ href: '{STRANGER}/' }})
  await fetch('{STRANGER}/').then(() => ran.push('fetch'), () => null)
  await new Promise((done) => setTimeout(done, 1000))
  for (const name of ['inline', 'handler', 'data']) {{
    if (name in window) ran.push(name)
  }}
  if (getComputedStyle(document.body).outlineStyle !== 'none') ran.push('style')
  if (!document.baseURI.startsWith('{PAGE}/')) ran.push('base')
  return {{ refused: [...new Set(refused)].sort(), ran }}
}})()"""


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/parties/new",
        "/screen",
        "/nowhere",
        "/assets/no.js",
        "/config.json",
        "/texts.json",
        "/phrases.json",
        "/skin.css",
        "/licenses.txt",
    ],
)
def test_every_answer_of_the_page_has_one_policy(chain: Chain, path: str) -> None:
    got = chain.ask("GET", f"{PAGE}{path}")
    assert got.all(CSP) == [POLICY]
    assert got.status == (404 if path.startswith("/assets/") else 200)
    if etags := got.all("etag"):
        same = chain.ask("GET", f"{PAGE}{path}", {"If-None-Match": etags[0]})
        assert (same.status, same.all(CSP)) == (304, [POLICY])


def test_an_image_of_the_brand_has_its_own_policy(chain: Chain) -> None:
    (policy,) = chain.ask("GET", f"{PAGE}/skin/assets/logo.svg").all(CSP)
    assert policy == "default-src 'none'; style-src 'unsafe-inline'; sandbox"


def with_midnight(owner: Browser) -> str:
    """A party over the next New Year."""
    year = datetime.now(UTC).year
    hours = {"starts": f"{year}-12-31T20:00", "ends": f"{year + 1}-01-01T04:00"}
    form = {"name": "x", "zone": "UTC", **hours, "attempt": str(uuid4())}
    made = owner.ask("POST", PARTIES, json.dumps(form).encode())
    assert made.status == 201, made.body
    return str(said(made)["id"])


def test_probe_MX_24_the_policy_lets_all_work(
    chain: Chain, running: Chrome, owner: Browser, tmp_path: Path
) -> None:
    """The way of a host on every page there is: the door, the list, a new party, the
    music brought by hand, midnight switched, the remote; and the evening on the screen:
    the sound, the code of the guests, a skip, the scene of midnight."""
    stranger = Laptop(running, "a stranger", None)
    stranger.go(PAGE)
    until(lambda: stranger.ask("sees", selector=at("sign-in")) is True)
    stranger.go(f"{PAGE}/screen")
    until(lambda: stranger.text(".screen-page p") != "")

    host = Laptop(running, "a host", owner)
    host.go(PAGE)
    until(lambda: host.ask("sees", selector=at("new-party")) is True)
    assert host.ask("run", code="document.querySelector('.logo').clientWidth") == 64
    host.press(at("new-party"))
    until(lambda: host.ask("sees", selector=at("submit")) is True)

    year = with_midnight(owner)
    host.go(f"{PAGE}/parties/{year}")
    until(lambda: host.ask("sees", selector=at("midnight-off")) is True)
    wanted = f"SELECT midnight FROM parties WHERE id = '{year}'"  # noqa: S608
    for press, now in (("midnight-off", "f"), ("midnight-on", "t")):
        host.press(at(press))
        until(lambda now=now: chain.sql(wanted) == now)  # type: ignore[misc]

    party = new_party(owner)
    queue = Queue(chain, party)
    host.go(f"{PAGE}/parties/{party}")
    until(lambda: host.ask("sees", selector=at("screen-open")) is True)
    assert host.ask("sees", selector=at("midnight")) is False
    file = tmp_path / "a song.wav"
    file.write_bytes(music(1, 60))
    host.ask("choose", selector=at("files"), files=[str(file)])
    count = f"SELECT count(*) FROM tracks WHERE party_id = '{party}'"  # noqa: S608
    until(lambda: chain.sql(count) == "1")
    send(chain, owner, party, music(2, 60))
    assert set(measured(owner, party).values()) == {"ok"}

    host.press(at("screen-open"), tab=True)
    until(lambda: host.address() == f"{PAGE}/screen/{party}")
    until(lambda: host.ask("sees", selector=START) is True)
    begins(host, queue)
    until(lambda: host.ask("sees", selector=".screen-code") is True)
    first = queue.playing()
    queue.skip()
    until(lambda: queue.playing() != first, 15)
    form = json.dumps({"id": str(uuid4())}).encode()
    told = owner.ask("POST", f"{PARTIES}/{party}/remote/rehearse", form)
    assert said(told)["word"] == "done"
    until(lambda: host.ask("sees", selector=".mn-digit") is True, 20)
    until(lambda: host.ask("sees", selector=".mn-greet") is True, 30)
    assert running.broken() == []


def test_probe_MX_24_the_policy_refuses_strangers(
    running: Chrome, owner: Browser
) -> None:
    """What got into the page does not run, brings nothing and tells nobody; and the
    page is in no frame of another's."""
    laptop = Laptop(running, "one with an intruder", owner)
    for path in ("", f"/parties/{new_party(owner)}", "/screen"):
        laptop.go(f"{PAGE}{path}")
        found = laptop.ask("run", code=INTRUDER)
        assert found == {
            "refused": [
                "base-uri",
                "connect-src",
                "frame-src",
                "img-src",
                "script-src-attr",
                "script-src-elem",
                "style-src-elem",
            ],
            "ran": [],
        }
    # another page on this machine, with no policy: the wall of the files
    assert laptop.ask("framed", **{"from": f"https://{FILES}/", "url": PAGE}) is False
    told: list[str] = []

    def refused() -> bool:
        told.extend(running.broken())
        return "frame-ancestors" in told[-1]

    until(refused, 10)
    assert FRONTEND in told[0]
