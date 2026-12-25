"""Browsers of the sign-in tests, each with cookies of its own.

One ``TestClient`` serves them all -- one loop for the pools of the application --
and a browser puts its cookies on it for its request. Nothing follows a redirect.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from redis import Redis

from app.main import create_app
from tests.comms_double import Double, comms_double
from tests.conftest import API, FRONTEND, client_for, settings_for

START = "/auth/telegram/start"
RETURN = "/auth/telegram/return"
LOGOUT = "/auth/logout"
ME = "/api/v1/me"
ATTEMPT = "__Host-muxes_attempt"
SESSION = "__Host-muxes_session"


def end(answer: httpx.Response) -> str:
    """Where a step of the sign-in ended: the word of the refusal, or "in"."""
    assert answer.status_code == 302, answer.text
    assert answer.headers["cache-control"] == "no-store"
    location = answer.headers["location"]
    if location == f"{FRONTEND}/":
        return "in"
    page, _, word = str(location).partition("#login=")
    assert page == f"{FRONTEND}/"
    return word


@dataclass
class Browser:
    client: TestClient
    cookies: httpx.Cookies = field(default_factory=httpx.Cookies)

    def ask(
        self,
        method: str,
        path: str,
        headers: dict[str, str] | None = None,
        json: object = None,
        content: bytes | None = None,
    ) -> httpx.Response:
        self.client.cookies = httpx.Cookies(self.cookies)
        answer: httpx.Response = self.client.request(
            method, path, headers=headers, json=json, content=content
        )
        self.cookies = httpx.Cookies(self.client.cookies)
        self.client.cookies = httpx.Cookies()
        return answer

    def start(self) -> str:
        """To Telegram; the ``state`` it is given."""
        answer = self.ask("GET", START)
        assert answer.status_code == 302, answer.text
        location = urlsplit(answer.headers["location"])
        assert location.netloc == "telegram.example.test", answer.headers["location"]
        return parse_qs(location.query)["state"][0]

    def back(self, state: str, code: str = "7.Anna") -> httpx.Response:
        params = httpx.QueryParams({"state": state, "code": code})
        return self.ask("GET", f"{RETURN}?{params}")

    def sign_in(self, code: str = "7.Anna") -> str:
        return end(self.back(self.start(), code))

    def me(self) -> tuple[int, object]:
        """The answer without the person's ``id``, which is made anew each time;
        what it is, ``test_the_page_tells_a_person_by_their_id``."""
        answer = self.ask("GET", ME)
        said = answer.json()
        said.pop("id", None)
        return answer.status_code, said


@pytest.fixture
def comms() -> Iterator[Double]:
    with comms_double() as double:
        yield double


@pytest.fixture
def client(
    migrated_db: str, redis_url: str, clean_redis: Redis, comms: Double
) -> Iterator[TestClient]:
    app = create_app(settings_for(migrated_db, redis_url, comms=comms.url))
    yield from client_for(app)


@pytest.fixture
def owner(browser: Browser) -> Browser:
    assert browser.sign_in("7.Anna") == "in"
    return browser


@pytest.fixture
def other(owner: Browser) -> Browser:
    other = Browser(owner.client)
    assert other.sign_in("8.Boris") == "in"
    return other


@pytest.fixture
def browser(client: TestClient) -> Browser:
    return Browser(client)


__all__ = [
    "API",
    "Browser",
    "browser",
    "client",
    "comms",
    "end",
    "other",
    "owner",
]
