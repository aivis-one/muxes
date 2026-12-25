"""Probes of MX-5 on a server: the sign-in through both proxies, with the cookies a
browser keeps, and a session that outlives a restart. comms is a stand-in: the
live sign-in needs a bot."""

import json
from urllib.parse import parse_qs, urlsplit

from probes.chain import API, FRONTEND, Answer, Chain

PAGE = f"https://{FRONTEND}"
ME = f"https://{API}/api/v1/me"


class Browser:
    """The page in a browser: its ``Origin`` and the cookies of the API."""

    def __init__(self, chain: Chain) -> None:
        self._chain = chain
        self.cookies: dict[str, str] = {}

    @property
    def headers(self) -> dict[str, str]:
        kept = "; ".join(f"{name}={value}" for name, value in self.cookies.items())
        return {"Origin": PAGE, "Cookie": kept}

    def ask(self, method: str, url: str, body: bytes | None = None) -> Answer:
        kind = {} if body is None else {"Content-Type": "application/json"}
        got = self._chain.ask(method, url, self.headers | kind, body)
        for line in got.all("set-cookie"):
            name, _, rest = line.partition("=")
            self.cookies[name] = rest.partition(";")[0]
            if "Max-Age=0" in rest:
                del self.cookies[name]
        return got

    def sign_in(self, code: str) -> str:
        """Where the way in ends."""
        started = self.ask("GET", f"https://{API}/auth/telegram/start")
        (telegram,) = started.all("location")
        assert urlsplit(telegram).netloc == "telegram.example.test"
        state = parse_qs(urlsplit(telegram).query)["state"][0]
        back = f"https://{API}/auth/telegram/return?code={code}&state={state}"
        (location,) = self.ask("GET", back).all("location")
        return location

    def me(self) -> tuple[int, str | None]:
        """The status, and the name of whoever is in."""
        got = self.ask("GET", ME)
        assert got.all("access-control-allow-origin") == [PAGE]
        name = json.loads(got.body).get("first_name")
        assert name is None or isinstance(name, str)
        return got.status, name


def test_probe_MX_5_a_person_signs_in_on_a_server(chain: Chain) -> None:
    browser = Browser(chain)
    assert browser.me()[0] == 401
    assert browser.sign_in("7000000001.Invented-Anna") == f"{PAGE}/"
    assert list(browser.cookies) == ["__Host-muxes_session"]
    assert browser.me() == (200, "Invented-Anna")
    assert browser.sign_in("") == f"{PAGE}/#login=cancelled"
    assert browser.me()[0] == 200
    # neither comes from the page: nothing is changed
    kept = {"Cookie": f"__Host-muxes_session={browser.cookies['__Host-muxes_session']}"}
    for origin in ({}, {"Origin": "https://another.test"}):
        out = chain.ask("POST", f"https://{API}/auth/logout", kept | origin)
        assert out.status == 403
    assert browser.me()[0] == 200
    # the log of the application has neither the person nor their code
    log = chain.log("app")
    assert '"GET /auth/telegram/return HTTP/1.1" 302' in log.replace('\\"', '"')
    for value in ("Invented-Anna", "7000000001", *browser.cookies.values()):
        assert value not in log


def test_probe_MX_5_a_session_outlives_a_restart(chain: Chain) -> None:
    """One signed in stays so, one signed out does too, though their cookie is put
    back: the application, Redis and the database were all stopped."""
    stays, leaves = Browser(chain), Browser(chain)
    for browser in (stays, leaves):
        assert browser.sign_in("7000000002.Boris") == f"{PAGE}/"
    kept = dict(leaves.cookies)
    assert leaves.ask("POST", f"https://{API}/auth/logout").status == 204
    assert leaves.cookies == {}
    leaves.cookies = kept
    assert leaves.me()[0] == 401
    chain.restart()
    assert stays.me() == (200, "Boris")
    assert leaves.me()[0] == 401
    assert leaves.sign_in("7000000002.Boris") == f"{PAGE}/"
