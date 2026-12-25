"""The sign-in, step by step, with a stand-in of comms (``comms_double``)."""

import hashlib
import json
import time
from collections.abc import Callable, Iterator

import httpx
import pytest
from redis import Redis

import app.access.comms
from app.access.comms import SAID
from app.access.login import ENDS
from app.main import create_app
from tests.comms_double import Double, refusal
from tests.conftest import (
    API,
    COMMS_TOKEN,
    client_for,
    execute,
    query_scalar,
    settings_for,
)
from tests.signin import (
    ATTEMPT,
    LOGOUT,
    ME,
    RETURN,
    SESSION,
    START,
    Browser,
    browser,
    client,
    comms,
    end,
)

__all__ = ["browser", "client", "comms"]

USERS = "SELECT count(*) FROM users"
SESSIONS = "SELECT count(*) FROM sessions"
SIGNED_OUT = {"error": {"class": "unauthorized", "message": "Authentication required"}}


def cookie(answer: httpx.Response, name: str) -> str:
    (line,) = [
        each
        for each in answer.headers.get_list("set-cookie")
        if each.startswith(f"{name}=")
    ]
    return line


# -- the way in ------------------------------------------------------------------


def test_probe_MX_5_a_person_signs_in(
    browser: Browser, comms: Double, migrated_db: str
) -> None:
    """The first sign-in makes the person, the next one does not; the cabinet has
    the name as it is now."""
    assert browser.me() == (401, SIGNED_OUT)
    assert browser.sign_in("7.Anna") == "in"
    assert browser.me() == (200, {"first_name": "Anna"})
    other = Browser(browser.client)
    assert other.sign_in("7.Anya") == "in"
    assert other.me() == browser.me() == (200, {"first_name": "Anya"})
    assert query_scalar(migrated_db, USERS) == 1
    assert query_scalar(migrated_db, SESSIONS) == 2
    another = Browser(browser.client)
    assert another.sign_in("8.Boris") == "in"
    assert browser.me() == (200, {"first_name": "Anya"})
    assert query_scalar(migrated_db, USERS) == 2


def test_the_page_tells_a_person_by_their_id(
    browser: Browser, migrated_db: str
) -> None:
    """The product's own, the same at each sign-in; the Telegram number is not in
    the answer."""
    ids = []
    for code in ("7000000123.Anna", "7000000123.Anya", "8.Boris"):
        assert browser.sign_in(code) == "in"
        answer = browser.ask("GET", ME)
        assert set(answer.json()) == {"id", "first_name"}
        assert "7000000123" not in answer.text
        ids.append(answer.json()["id"])
    assert ids[0] == ids[1] != ids[2]
    of_anya = "SELECT id::text FROM users WHERE telegram_id = 7000000123"
    assert query_scalar(migrated_db, of_anya) == ids[0]


def test_comms_is_asked_as_its_contract_says(browser: Browser, comms: Double) -> None:
    state = browser.start()
    assert end(browser.back(state, "7.Anna")) == "in"
    token = f"Bearer {COMMS_TOKEN}"
    back = f"{API}/auth/telegram/return"
    start = {"provider": "telegram", "redirect_uri": back, "bot_access": True}
    assert comms.asked == [
        ("start", start, token),
        ("complete", {"state": state, "code": "7.Anna"}, token),
    ]


def test_the_cookies_are_of_this_host_alone(browser: Browser) -> None:
    rest = "; HttpOnly; Max-Age={}; Path=/; SameSite=lax; Secure"
    started = browser.ask("GET", START)
    state = browser.cookies[ATTEMPT]
    assert cookie(started, ATTEMPT) == f"{ATTEMPT}={state}" + rest.format(600)
    ended = browser.back(state)
    token = browser.cookies[SESSION]
    assert cookie(ended, SESSION) == f"{SESSION}={token}" + rest.format(2592000)
    assert cookie(ended, ATTEMPT) == f'{ATTEMPT}=""' + rest.format(0)
    assert len(token) == 43
    assert ATTEMPT not in browser.cookies


def test_a_name_is_kept_as_it_is(browser: Browser) -> None:
    names = {
        "": None,
        "  ": None,
        "\0": None,
        "An\0na ": "Anna",
        "<img src=x onerror=alert(1)>": "<img src=x onerror=alert(1)>",
        "Щ" * 256: "Щ" * 256,
        "'; DROP TABLE users; --": "'; DROP TABLE users; --",
    }
    for name, kept in names.items():
        assert browser.sign_in(f"7.{name}") == "in"
        assert browser.me() == (200, {"first_name": kept})


def test_a_name_taken_away_is_taken_away(browser: Browser) -> None:
    assert browser.sign_in("7.Anna") == "in"
    assert browser.sign_in("7") == "in"
    assert browser.me() == (200, {"first_name": None})


def test_the_right_to_write_stays_once_given(
    browser: Browser, comms: Double, migrated_db: str
) -> None:
    given: list[object] = []
    for said in (False, True, False):
        comms.bot_access = said
        assert browser.sign_in() == "in"
        given.append(query_scalar(migrated_db, "SELECT bot_access FROM users"))
    assert given == [False, True, True]


@pytest.mark.parametrize("number", [1, 2**63 - 1])
def test_the_ends_of_a_telegram_number(
    browser: Browser, migrated_db: str, number: int
) -> None:
    assert browser.sign_in(str(number)) == "in"
    assert query_scalar(migrated_db, "SELECT telegram_id FROM users") == number


# -- a return without its attempt ------------------------------------------------


def test_probe_MX_5_a_return_without_its_attempt(
    browser: Browser, comms: Double, migrated_db: str, clean_redis: Redis
) -> None:
    """No cookie, another's ``state``, one of no form, a second time -- with the
    cookie put back too --, out of term: refused, and comms is not called."""
    state = browser.start()
    kept = browser.cookies[ATTEMPT]
    stranger = Browser(browser.client)
    assert end(stranger.back(state)) == "again"
    other = Browser(browser.client)
    other.start()
    assert end(other.back(state)) == "again"
    for bad in ("", "x", "é" * 43, state[:-1], state + "\n"):
        third = Browser(browser.client)
        third.cookies.set(ATTEMPT, "x")
        assert end(third.back(bad)) == "again", bad
    assert comms.calls("complete") == 0
    assert query_scalar(migrated_db, USERS) == 0

    browser.cookies.set(ATTEMPT, kept)
    assert end(browser.back(state)) == "in"  # the pair: its own, and once
    for with_cookie in (False, True):
        again = Browser(browser.client)
        if with_cookie:
            again.cookies.set(ATTEMPT, kept)
        assert end(again.back(state)) == "again"
        assert SESSION not in again.cookies
    assert comms.calls("complete") == 1

    late = browser.start()
    marks = [str(key) for key in clean_redis.scan_iter("login:*")]
    assert f"login:{hashlib.sha256(late.encode()).hexdigest()}" in marks
    terms = [clean_redis.ttl(mark) for mark in marks]
    assert all(590 <= int(str(term)) <= 600 for term in terms), terms
    clean_redis.delete(*marks)  # as after its term
    assert end(browser.back(late)) == "again"
    assert comms.calls("complete") == 1
    assert query_scalar(migrated_db, SESSIONS) == 1


def test_an_attempt_of_no_form_is_never_asked_about(
    browser: Browser, comms: Double, clean_redis: Redis
) -> None:
    """Equal to the cookie and marked, and still no ``state`` of comms."""
    for bad in ("x", "a" * 42, "a" * 44, "a" * 42 + "."):
        clean_redis.set(f"login:{hashlib.sha256(bad.encode()).hexdigest()}", "1")
        browser.cookies.set(ATTEMPT, bad)
        assert end(browser.back(bad)) == "again"
    assert comms.asked == []


def test_a_cancel_is_no_forgery(browser: Browser, comms: Double) -> None:
    state = browser.start()
    asked = f"{RETURN}?error=access_denied&state={state}"
    assert end(browser.ask("GET", asked)) == "cancelled"
    assert ATTEMPT not in browser.cookies
    state = browser.start()
    assert end(browser.back(state, "")) == "cancelled"
    assert end(browser.back(state, "")) == "again"  # the attempt was taken by it
    assert end(browser.ask("GET", RETURN)) == "again"
    assert comms.calls("complete") == 0
    assert browser.sign_in() == "in"


def test_a_code_too_long_for_comms(browser: Browser, comms: Double) -> None:
    assert end(browser.back(browser.start(), "7." + "a" * 2047)) == "again"
    assert comms.calls("complete") == 0
    assert browser.sign_in("7." + "a" * 2046) == "in"


def test_of_two_tabs_the_last_one_signs_in(browser: Browser) -> None:
    """The browser's cookies are its own all the way: nobody puts them back."""
    first, second = browser.start(), browser.start()
    assert end(browser.back(first)) == "again"
    assert end(browser.back(second)) == "in"


# -- comms refuses, is silent, or says what it should not --------------------------

WORDS = {
    "login_unknown": "again",
    "login_expired": "again",
    "login_replayed": "again",
    "provider_refused": "again",
    "provider_unavailable": "later",
    "unavailable": "later",
    "silent": "later",
    "id_token_invalid": "broken",
    "validation": "broken",
    "unauthorized": "broken",
    "not_found": "broken",
    "off_form": "broken",
}
"""Written out here, not taken from the code."""


def test_every_word_of_comms_has_its_end() -> None:
    assert {word: str(each) for word, each in ENDS.items()} == WORDS
    assert set(WORDS) == SAID


REFUSED = [
    *[
        (503 if word == "later" else 422, refusal(said), word)
        for said, word in WORDS.items()
        if said not in ("silent", "off_form")
    ],
    (500, refusal("internal"), "broken"),
    (500, "", "broken"),
    (502, "<html>", "broken"),
    (422, '{"error": "no"}', "broken"),
    (307, "", "broken"),
    (200, "", "broken"),
    (200, "[]", "broken"),
    (200, "{}", "broken"),
]


@pytest.mark.parametrize("call", ["start", "complete"])
def test_a_refusal_of_comms(
    browser: Browser, comms: Double, migrated_db: str, call: str
) -> None:
    """The person is told what to do, nobody is written, nothing is repeated; and
    the next try is a try like any other."""
    for number, (status, body, word) in enumerate(REFUSED, start=1):
        comms.answers[call] = (status, body)
        if call == "start":
            assert end(browser.ask("GET", START)) == word, body
        else:
            assert end(browser.back(browser.start())) == word, body
        assert comms.calls(call) == number
    assert query_scalar(migrated_db, USERS) == 0
    assert browser.me()[0] == 401
    comms.answers.clear()
    assert browser.sign_in() == "in"


STATE = "a" * 43
STARTED = json.dumps({"state": STATE, "authorize_url": "https://t.test/a"})
CAME = json.dumps(
    {
        "provider": "telegram",
        "subject": "7",
        "telegram": {"id": 7, "first_name": "Anna", "bot_access_granted": True},
        "of_a_newer_comms": 1,
    }
)


OFF_FORM = [
    ("start", STARTED, STATE, STATE[1:]),
    ("start", STARTED, STATE, STATE[1:] + "+"),
    ("start", STARTED, "https://t", "http://t"),
    ("start", STARTED, '"authorize_url"', '"url"'),
    ("complete", CAME, '"telegram",', '"email",'),
    ("complete", CAME, '"subject": "7"', '"subject": "8"'),
    ("complete", CAME, '"subject": "7"', '"subject": 7'),
    ("complete", CAME, '"id": 7', '"id": "7"'),
    ("complete", CAME, '"first_name": "Anna", ', ""),
    ("complete", CAME, '"first_name": "Anna"', '"first_name": 1'),
    ("complete", CAME, ": true}", ': "yes"}'),
    ("complete", CAME, ', "bot_access_granted": true', ""),
]


def test_an_answer_off_its_form(browser: Browser, comms: Double) -> None:
    """Each a small change of an answer that is taken (the pair)."""

    def ends_with(call: str, body: str) -> str:
        comms.answers = {call: (200, body)}
        if call == "complete":
            return end(browser.back(browser.start()))
        answer = browser.ask("GET", START)
        return "in" if "t.test" in answer.headers["location"] else end(answer)

    for call, good, old, new in OFF_FORM:
        assert good.count(old) == 1
        assert ends_with(call, good.replace(old, new)) == "broken", new
        assert ends_with(call, good) == "in"
    for number in ("0", str(2**63), "-7"):
        assert ends_with("complete", CAME.replace("7", number)) == "broken", number


def test_comms_down_or_silent(
    migrated_db: str,
    redis_url: str,
    clean_redis: Redis,
    comms: Double,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for page in client_for(create_app(settings_for(migrated_db, redis_url))):
        assert end(Browser(page).ask("GET", START)) == "later"
        assert page.get("/ready").status_code == 200
    monkeypatch.setattr(app.access.comms, "START_S", 0.5)
    monkeypatch.setattr(app.access.comms, "COMPLETE_S", 0.5)
    slow = create_app(settings_for(migrated_db, redis_url, comms=comms.url))
    for page in client_for(slow):
        browser = Browser(page)
        state = browser.start()
        comms.slow_s = 2
        started = time.monotonic()
        assert end(browser.back(state)) == "later"
        assert end(browser.ask("GET", START)) == "later"
        assert time.monotonic() - started < 2
    assert query_scalar(migrated_db, USERS) == 0


def test_comms_is_given_the_time_its_contract_asks() -> None:
    assert app.access.comms.COMPLETE_S >= 25
    assert app.access.comms.START_S >= 5


# -- Redis and the database down ---------------------------------------------------


def test_redis_down_stops_a_sign_in_and_nobody_signed_in(
    browser: Browser, comms: Double, migrated_db: str, unreachable_redis_url: str
) -> None:
    assert browser.sign_in() == "in"
    down = create_app(settings_for(migrated_db, unreachable_redis_url, comms=comms.url))
    asked = len(comms.asked)
    for page in client_for(down):
        here = Browser(page, browser.cookies)
        assert here.me() == (200, {"first_name": "Anna"})
        assert end(here.ask("GET", START, {"X-Real-IP": "8.8.8.8"})) == "later"
        assert end(here.ask("GET", START)) == "later"
        here.cookies.set(ATTEMPT, STATE)
        assert end(here.back(STATE)) == "later"
        assert here.ask("POST", LOGOUT).status_code == 204
        assert here.me()[0] == 401
    assert comms.calls("complete") == 1
    assert len(comms.asked) == asked + 1  # the start whose mark could not be put


def test_the_database_down_is_a_sentence_too(
    browser: Browser, comms: Double, unreachable_url: str, redis_url: str
) -> None:
    down = create_app(settings_for(unreachable_url, redis_url, comms=comms.url))
    for page in client_for(down):
        here = Browser(page)
        assert here.sign_in() == "later"
        assert SESSION not in here.cookies
        here.cookies.set(SESSION, "x")
        assert here.me()[0] == 500  # no 401: the page does not sign them out


def test_neither_the_person_nor_the_session_without_the_other(
    browser: Browser, migrated_db: str
) -> None:
    execute(migrated_db, "ALTER TABLE sessions ADD CHECK (expires_at < now())")
    assert browser.sign_in() == "later"
    assert query_scalar(migrated_db, USERS) == 0


# -- the session -------------------------------------------------------------------


def test_a_sign_out_closes_this_session_at_once(
    browser: Browser, migrated_db: str
) -> None:
    other = Browser(browser.client)
    assert browser.sign_in() == other.sign_in() == "in"
    stolen = httpx.Cookies(browser.cookies)
    answer = browser.ask("POST", LOGOUT)
    assert (answer.status_code, answer.content) == (204, b"")
    assert SESSION not in browser.cookies
    assert Browser(browser.client, stolen).me() == (401, SIGNED_OUT)
    assert other.me()[0] == 200
    for again in (browser, Browser(browser.client, stolen)):
        assert again.ask("POST", LOGOUT).status_code == 204
    assert query_scalar(migrated_db, SESSIONS) == 1


def test_the_term_is_thirty_days_and_the_database_judges_it(
    browser: Browser, migrated_db: str
) -> None:
    assert browser.sign_in() == "in"
    term = "SELECT extract(epoch FROM expires_at - created_at)::int FROM sessions"
    assert query_scalar(migrated_db, term) == 30 * 24 * 3600
    move = "UPDATE sessions SET expires_at = now() + interval '{}'"
    execute(migrated_db, move.format("1 minute"))
    assert browser.me()[0] == 200
    execute(migrated_db, move.format("0"))
    assert browser.me() == (401, SIGNED_OUT)


def test_a_sign_in_clears_the_sessions_out_of_term_of_its_person(
    browser: Browser, migrated_db: str
) -> None:
    for code in ("7.Anna", "7.Anna", "8.Boris"):
        assert Browser(browser.client).sign_in(code) == "in"
    execute(migrated_db, "UPDATE sessions SET expires_at = now()")
    assert browser.sign_in("7.Anna") == "in"
    assert query_scalar(migrated_db, SESSIONS) == 2  # the new one, and Boris'


@pytest.mark.parametrize(
    "forged", ["x", "é", "a" * 43, '""', "' OR 1=1 --", "a" * 4000]
)
def test_a_forged_cookie_opens_nothing(browser: Browser, forged: str) -> None:
    assert browser.sign_in() == "in"
    answer = browser.client.get(ME, headers={"Cookie": f"{SESSION}={forged}".encode()})
    assert answer.status_code == 401


def test_the_token_is_in_the_browser_alone(
    browser: Browser, migrated_db: str, clean_redis: Redis
) -> None:
    assert browser.sign_in() == "in"
    token = browser.cookies[SESSION]
    kept = query_scalar(migrated_db, "SELECT token_hash FROM sessions")
    assert kept == hashlib.sha256(token.encode()).digest()
    assert list(clean_redis.scan_iter("*")) == []


# -- the limit ---------------------------------------------------------------------


@pytest.fixture
def step(browser: Browser) -> Iterator[Callable[[str, str], str]]:
    def one(path: str, address: str) -> str:
        """The end of a step from an address of its own."""
        here = Browser(browser.client)
        answer = here.ask("GET", path, {"X-Real-IP": address})
        return "to Telegram" if ATTEMPT in here.cookies else end(answer)

    yield one


@pytest.mark.parametrize(
    ("path", "passed"), [(START, "to Telegram"), (RETURN, "again")]
)
def test_twenty_a_minute_of_one_address(
    step: Callable[[str, str], str],
    comms: Double,
    clean_redis: Redis,
    path: str,
    passed: str,
) -> None:
    ends = [step(path, "8.8.8.8") for _ in range(22)]
    assert ends == [passed] * 20 + ["later"] * 2
    assert comms.calls("start") == (20 if path == START else 0)
    assert step(path, "8.8.4.4") == passed  # another address
    other = RETURN if path == START else START
    assert step(other, "8.8.8.8") != "later"  # the other step has its own count
    for key in clean_redis.scan_iter("limit:*"):
        assert 0 < int(str(clean_redis.ttl(str(key)))) <= 60


def test_a_subscriber_of_ipv6_is_one_address(
    step: Callable[[str, str], str], clean_redis: Redis
) -> None:
    """All of a ``/64`` is one subscriber's; the next ``/64`` is another's."""
    for host in range(1, 21):
        assert step(RETURN, f"2001:4860:0:1::{host}") == "again"
    assert step(RETURN, "2001:4860:0:1:ffff::1") == "later"
    assert step(RETURN, "2001:4860:0:2::1") == "again"


def test_the_window_is_not_moved_by_its_requests(
    step: Callable[[str, str], str], clean_redis: Redis
) -> None:
    step(START, "8.8.8.8")
    clean_redis.expire("limit:login-start:8.8.8.8", 5)
    step(START, "8.8.8.8")
    assert int(str(clean_redis.ttl("limit:login-start:8.8.8.8"))) <= 5
