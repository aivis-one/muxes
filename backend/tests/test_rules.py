"""Who may ask what: the rule of every route, another site, the client's address."""

from collections.abc import Sequence
from uuid import uuid4

import pytest
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.dependencies.models import Dependant
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from starlette.routing import BaseRoute

from app.access.rules import (
    AnyPerson,
    PartyRead,
    PartyUpload,
    PartyWrite,
    Public,
    Rule,
    ScreenLook,
    ScreenWrite,
    SessionHolder,
)
from app.core.client_ip import client_ip
from app.main import create_app
from tests.comms_double import Double
from tests.conftest import FRONTEND, query_scalar, settings_for
from tests.failing import inner_app
from tests.parties import make
from tests.signin import ATTEMPT, LOGOUT, ME, SESSION, Browser, browser, client, comms

__all__ = ["browser", "client", "comms"]

# The routes and their rules, written out: a route that comes, goes or changes
# its rule is a change of this list. ``None`` -- the machine's two, closed from
# outside by its nginx.
ROUTES = {
    "GET /health": None,
    "GET /ready": None,
    "GET /auth/telegram/start": Public,
    "GET /auth/telegram/return": Public,
    "POST /auth/logout": SessionHolder,
    "GET /api/v1/me": AnyPerson,
    "GET /api/v1/parties": AnyPerson,
    "POST /api/v1/parties": AnyPerson,
    "GET /api/v1/parties/{party_id}": PartyRead,
    "PUT /api/v1/parties/{party_id}": PartyWrite,
    "DELETE /api/v1/parties/{party_id}": PartyWrite,
    "GET /api/v1/parties/{party_id}/tracks": PartyRead,
    "POST /api/v1/parties/{party_id}/tracks": PartyWrite,
    "DELETE /api/v1/parties/{party_id}/tracks/{track_id}": PartyWrite,
    "POST /api/v1/parties/{party_id}/starter": PartyWrite,
    "GET /api/v1/parties/{party_id}/remote": PartyRead,
    "POST /api/v1/parties/{party_id}/remote/skip": PartyWrite,
    "POST /api/v1/parties/{party_id}/remote/shuffle": PartyWrite,
    "PUT /api/v1/parties/{party_id}/remote/look": PartyWrite,
    "PUT /api/v1/parties/{party_id}/remote/mc": PartyWrite,
    "POST /api/v1/parties/{party_id}/remote/rehearse": PartyWrite,
    "POST /api/v1/parties/{party_id}/guests/code": PartyWrite,
    "GET /api/v1/parties/{party_id}/offers": PartyRead,
    "PUT /api/v1/parties/{party_id}/offers": PartyWrite,
    "POST /api/v1/parties/{party_id}/offers/{offer_id}": PartyWrite,
    "PUT /api/v1/uploads/{party_id}/{track_id}": PartyUpload,
    "POST /api/v1/parties/{party_id}/screens": PartyWrite,
    "DELETE /api/v1/parties/{party_id}/screens": PartyWrite,
    "POST /api/v1/screens/enter": Public,
    "PUT /api/v1/parties/{party_id}/midnight": PartyWrite,
    "GET /api/v1/screens/{party_id}/stream": ScreenLook,
    "POST /api/v1/screens/{party_id}/stage": ScreenWrite,
    "POST /api/v1/screens/{party_id}/events": ScreenWrite,
}
CLOSED = (AnyPerson, PartyRead, PartyWrite, PartyUpload)


def _rules(of: Dependant) -> list[type[Rule]]:
    found: list[type[Rule]] = [type(of.call)] if isinstance(of.call, Rule) else []
    for each in of.dependencies:
        found += _rules(each)
    return found


def rules_of(routes: Sequence[BaseRoute]) -> dict[str, list[type[Rule]]]:
    """The rules of every route, the included routers' too; anything that is no
    route of FastAPI has none and cannot have one."""
    found: dict[str, list[type[Rule]]] = {}
    for route in iter_route_contexts(routes):
        given = getattr(route, "dependant", None)
        for method in sorted(route.methods or {"ANY"}):
            name = f"{method} {route.path}"
            assert name not in found, name
            found[name] = _rules(given) if isinstance(given, Dependant) else []
    return found


def test_probe_MX_5_every_route_has_one_rule(
    browser: Browser, migrated_db: str, redis_url: str
) -> None:
    app = inner_app(create_app(settings_for(migrated_db, redis_url)))
    found = rules_of(app.routes)
    assert found == {name: [rule] if rule else [] for name, rule in ROUTES.items()}
    # and the rule is kept: without a session, with a bad one
    closed = [name for name, rule in ROUTES.items() if rule in CLOSED]
    assert len(closed) == 24
    for name in closed:
        method, path = name.split(" ")
        for number in ("{party_id}", "{track_id}", "{offer_id}"):
            path = path.replace(number, str(uuid4()))
        for token in (None, "x"):
            stranger = Browser(browser.client)
            if token is not None:
                stranger.cookies.set(SESSION, token)
            asked = stranger.ask(method, path, json={**FORM, **FILE})
            assert asked.status_code == 401, name
    assert browser.sign_in() == "in"
    assert browser.me()[0] == 200


FORM = {
    "name": "x",
    "zone": "UTC",
    "starts": "2026-12-31T22:00",
    "ends": "2027-01-01T04:00",
    "attempt": str(uuid4()),
}
FILE = {"name": "x", "size": 1, "sha256": "0" * 64}
"""Forms in their shape: the refusal is of the person, not of the request."""

LASTING = "/api/v1/uploads/{party_id}/"
"""Where a request lasts minutes: it holds nothing, and takes the lock itself."""


SCREENS = "/api/v1/screens/{party_id}/"
"""Where the screen comes, by the pass of the party and by no session."""


def _without_its_owner(found: dict[str, list[type[Rule]]]) -> list[str]:
    """The routes with a party in the address that do not ask whose it is, or that
    change it without its lock. Changed by MX-7: whatever the address begins with. A
    number in an address is a party's, or of something of that party after it. Changed
    by MX-10: the screen has rules of its own, and an address of its own for them."""
    wrong = []
    for name, rules in found.items():
        method, path = name.split(" ")
        if "{" in path:
            asks: list[type[Rule]] = [PartyRead] if method == "GET" else [PartyWrite]
            if path.startswith(LASTING):
                asks = [PartyUpload]
            if path.startswith(SCREENS):
                asks = [ScreenLook] if method == "GET" else [ScreenWrite]
            if rules != asks or path.partition("{")[2].partition("}")[0] != "party_id":
                wrong.append(name)
    return wrong


def test_probe_MX_6_every_party_route_asks_its_owner(
    migrated_db: str, redis_url: str
) -> None:
    app = inner_app(create_app(settings_for(migrated_db, redis_url)))
    found = rules_of(app.routes)
    assert _without_its_owner(found) == []
    assert sum("{party_id}" in name for name in found) == 24
    # the defects it must catch, planted
    router = APIRouter(prefix="/api/v1/parties/{party_id}")
    planted = {"": None, "/any": AnyPerson(), "/read": PartyRead()}
    for path, rule in planted.items():
        needs = [Depends(rule)] if rule is not None else []

        async def route() -> None: ...

        router.add_api_route(
            f"/queue{path}", route, methods=["POST"], dependencies=needs
        )
    app.include_router(router)
    needs, person = [Depends(PartyRead())], [Depends(AnyPerson())]
    app.add_api_route("/api/v1/parties/{which}", route, dependencies=needs)
    # of MX-7: under the uploads, and under an address nobody thought of
    app.add_api_route("/api/v1/uploads/{party_id}/any", route, dependencies=person)
    app.add_api_route("/api/v1/uploads/{track_id}", route, dependencies=needs)
    app.add_api_route("/api/v1/covers/{party_id}", route, dependencies=person)
    app.add_api_route("/api/v1/tracks/{track_id}", route, dependencies=person)
    assert sorted(_without_its_owner(rules_of(app.routes))) == [
        "GET /api/v1/covers/{party_id}",
        "GET /api/v1/parties/{which}",
        "GET /api/v1/tracks/{track_id}",
        "GET /api/v1/uploads/{party_id}/any",
        "GET /api/v1/uploads/{track_id}",
        "POST /api/v1/parties/{party_id}/queue",
        "POST /api/v1/parties/{party_id}/queue/any",
        "POST /api/v1/parties/{party_id}/queue/read",
    ]


def test_an_upload_is_of_the_owner_by_its_rule_alone(
    browser: Browser, comms: Double
) -> None:
    """The route of MX-7 takes the lock after it and asks once more: here is a route
    that does not."""

    async def route() -> None: ...

    app = inner_app(browser.client.app)
    app.add_api_route(
        LASTING + "only/this",
        route,
        methods=["PUT"],
        dependencies=[Depends(PartyUpload())],
    )
    other = Browser(browser.client)
    assert (browser.sign_in("7.Anna"), other.sign_in("8.Boris")) == ("in", "in")
    mine = make(browser).rpartition("/")[2]
    path = LASTING.format(party_id=mine) + "only/this"
    codes = [who.ask("PUT", path).status_code for who in (browser, other)]
    assert codes == [200, 404]


def test_a_route_without_its_one_rule_is_seen() -> None:
    """The defects the walk above must catch, planted."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/forgotten")
    async def forgotten() -> None: ...

    @app.get("/twice", dependencies=[Depends(Public()), Depends(AnyPerson())])
    async def twice() -> None: ...

    router = APIRouter(prefix="/included")
    router.add_api_route("/forgotten", forgotten, methods=["POST"])
    app.include_router(router)
    app.mount("/inside", FastAPI(), name="inside")
    found = rules_of(app.routes)
    assert found == {
        "GET /forgotten": [],
        "GET /twice": [Public, AnyPerson],
        "POST /included/forgotten": [],
        "ANY /inside": [],
    }


# -- another site --------------------------------------------------------------------

FOREIGN = {
    "another": "https://evil.example.test",
    "the page's as a beginning": f"{FRONTEND}.evil.test",
    "the page's as an end": "https://evil" + FRONTEND.removeprefix("https://"),
    "without tls": FRONTEND.replace("https", "http"),
    "a port": f"{FRONTEND}:8443",
    "upper case": FRONTEND.upper(),
    "null": "null",
    "empty": "",
}
REFUSED = {"error": {"class": "forbidden", "message": "Action not allowed"}}
ALLOW = "access-control-allow-origin"


def test_probe_MX_5_a_foreign_site_changes_nothing(
    browser: Browser, migrated_db: str
) -> None:
    """The browser puts the person's cookie on the request of another page of the
    same site: only its ``Origin`` tells it."""
    assert browser.sign_in() == "in"
    for name, origin in FOREIGN.items():
        answer = browser.ask("POST", LOGOUT, {"Origin": origin})
        assert (answer.status_code, answer.json()) == (403, REFUSED), name
        assert ALLOW not in answer.headers
    del browser.client.headers["Origin"]
    assert browser.ask("POST", LOGOUT).status_code == 403  # none at all
    twice = [("Origin", FRONTEND), ("Origin", FOREIGN["another"])]
    cookies = [("Cookie", f"{SESSION}={browser.cookies[SESSION]}")]
    assert browser.client.post(LOGOUT, headers=twice + cookies).status_code == 403
    browser.client.headers["Origin"] = FRONTEND
    assert browser.me()[0] == 200
    assert query_scalar(migrated_db, "SELECT count(*) FROM sessions") == 1
    assert browser.ask("POST", LOGOUT).status_code == 204  # the pair: the page
    assert browser.me()[0] == 401


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "PROPFIND"])
@pytest.mark.parametrize("path", [LOGOUT, ME, "/no/such", "/"])
def test_no_changing_request_passes_whatever_its_path(
    client_db_down: TestClient, method: str, path: str
) -> None:
    foreign = {"Origin": FOREIGN["another"]}
    assert client_db_down.request(method, path, headers=foreign).status_code == 403
    own = client_db_down.request(method, path)
    assert own.status_code in (204, 404, 405)


def test_the_page_alone_reads_the_answers(client_db_down: TestClient) -> None:
    """Its refusals and failures too: a page cannot tell one it may not read from
    a network that is down."""
    asked = {"/api/v1/me": 401, "/no/such": 404}
    for path, status in asked.items():
        answer = client_db_down.get(path)
        assert answer.status_code == status
        assert answer.headers.get_list(ALLOW) == [FRONTEND]
        assert answer.headers["access-control-allow-credentials"] == "true"
    failed = client_db_down.get(ME, headers={"Cookie": f"{SESSION}=x"})
    assert (failed.status_code, failed.headers.get_list(ALLOW)) == (500, [FRONTEND])
    for origin in FOREIGN.values():
        answer = client_db_down.get("/api/v1/me", headers={"Origin": origin})
        assert ALLOW not in answer.headers
    ask = {"Access-Control-Request-Method": "POST"}
    own = client_db_down.options(LOGOUT, headers=ask)
    assert (own.status_code, own.headers[ALLOW]) == (200, FRONTEND)
    for method in ("PUT", "DELETE"):  # a form is sent as JSON
        ask_with = {
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": "content-type",
        }
        own = client_db_down.options("/api/v1/parties/x", headers=ask_with)
        assert (own.status_code, own.headers[ALLOW]) == (200, FRONTEND), method
    foreign = {**ask, "Origin": FOREIGN["another"]}
    refused = client_db_down.options(LOGOUT, headers=foreign)
    assert (refused.status_code, ALLOW in refused.headers) == (400, False)


def test_me_is_kept_nowhere(browser: Browser, comms: Double) -> None:
    assert browser.sign_in() == "in"
    assert browser.ask("GET", ME).headers["cache-control"] == "no-store"
    assert ATTEMPT not in browser.cookies


# -- the client's address --------------------------------------------------------------


@pytest.mark.parametrize(
    ("peer", "given", "address"),
    [
        ("172.18.0.5", ["8.8.8.8"], "8.8.8.8"),
        ("172.18.0.5", ["2001:4860::1"], "2001:4860::1"),
        ("127.0.0.1", ["8.8.8.8"], "8.8.8.8"),
        ("8.8.4.4", ["8.8.8.8"], "8.8.4.4"),  # not our nginx: its word is nothing
        ("172.18.0.5", [], "172.18.0.5"),
        ("172.18.0.5", ["x"], "172.18.0.5"),
        ("172.18.0.5", ["8.8.8.8", "1.1.1.1"], "172.18.0.5"),
        ("testclient", ["8.8.8.8"], "None"),
        (None, ["8.8.8.8"], "None"),
    ],
)
def test_the_clients_address(peer: str | None, given: list[str], address: str) -> None:
    headers = [(b"x-real-ip", each.encode()) for each in given]
    headers.append((b"x-forwarded-for", b"9.9.9.9"))
    where = None if peer is None else (peer, 1)
    scope = {"type": "http", "headers": headers, "client": where}
    assert str(client_ip(Request(scope))) == address
