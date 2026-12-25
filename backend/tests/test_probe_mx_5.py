"""The probe of MX-5 that nothing of a person is in the log or in an answer."""

import asyncio
import json
import logging
import subprocess
import sys
import time
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from redis import Redis

from app.access.comms import Comms, CommsError
from app.core.storage import StorageUnavailableError
from primer_report import JsonFormatter, NoQuery
from tests.comms_double import Double, refusal
from tests.conftest import (
    BACKEND,
    COMMIT,
    COMMS_TOKEN,
    FRONTEND,
    RELEASE,
    SIGN_IN_ENV,
    STORAGE_ENV,
    execute,
    settings_for,
)
from tests.failing import LEAKS, NAME, NUMBER
from tests.signin import ATTEMPT, LOGOUT, ME, RETURN, SESSION, START, comms, end
from tests.test_logs import _free_port
from tests.test_storage import NOWHERE, PARTY, TRACK, used

__all__ = ["comms"]


@contextmanager
def server(
    log: Path,
    database: str,
    redis: str,
    comms: Double,
    storage: str | None = None,
    *,
    kill: bool = False,
) -> Iterator[str]:
    """The image's own command; what it writes, out and err, goes to ``log``. At the
    end it is asked to stop, or killed."""
    port = _free_port()
    command = "uvicorn --factory tests.failing:create_leaking_app --log-config"
    rest = f"logging.json --no-proxy-headers --port {port}"
    env = {
        **STORAGE_ENV,
        **SIGN_IN_ENV,
        "COMMS_API_URL": comms.url,
        **({"STORAGE_ENDPOINT": storage} if storage is not None else {}),
        "DATABASE_URL": database,
        "REDIS_URL": redis,
        "EDITION": "core",
        "PRIMER_RELEASE": RELEASE,
        "PRIMER_COMMIT": COMMIT,
        "PATH": "",
    }
    with log.open("wb") as out:
        running = subprocess.Popen(
            [sys.executable, "-m", *command.split(), *rest.split()],
            cwd=BACKEND,
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
        )
        url = f"http://127.0.0.1:{port}"
        try:
            deadline = time.monotonic() + 20
            while True:
                try:
                    httpx.get(f"{url}/ready", timeout=1)
                    break
                except httpx.TransportError:
                    assert running.poll() is None, log.read_text()
                    assert time.monotonic() < deadline
                    time.sleep(0.1)
            yield url
        finally:
            running.kill() if kill else running.terminate()
            running.wait(timeout=20)


def test_probe_MX_5_no_value_in_a_log_or_an_answer(
    migrated_db: str,
    redis_url: str,
    clean_redis: Redis,
    comms: Double,
    tmp_path: Path,
) -> None:
    """A sign-in that is well, one comms refuses, one it answers off the form, one
    the database refuses; then errors whose own text has a value. The name, the
    number, the code, the ``state``, the cookies and the token of comms: in none
    of the lines and none of the answers, while each line says what went wrong."""
    log = tmp_path / "log"
    code = f"{NUMBER}.{NAME}"
    hidden = [NAME, str(NUMBER), COMMS_TOKEN]
    said: list[str] = []
    with server(log, migrated_db, redis_url, comms) as url:

        def ask(method: str, path: str, cookie: str = "") -> httpx.Response:
            headers = {"Origin": FRONTEND, "Cookie": cookie}
            answer = httpx.request(method, url + path, headers=headers, timeout=30)
            said.append(f"{answer.headers.get('location')} {answer.text}")
            return answer

        def sign_in() -> httpx.Response:
            state = httpx.get(url + START).cookies[ATTEMPT]
            hidden.append(state)
            back = f"{RETURN}?code={code}&state={state}"
            return ask("GET", back, f"{ATTEMPT}={state}")

        entered = sign_in()
        assert end(entered) == "in"
        token = entered.cookies[SESSION]
        hidden.append(token)
        cookie = f"{SESSION}={token}"
        mine = httpx.get(url + ME, headers={"Cookie": cookie})
        assert mine.json()["first_name"] == NAME  # the pair: it is there
        assert ask("POST", LOGOUT, cookie).status_code == 204

        comms.answers["complete"] = (422, refusal("provider_refused"))
        assert end(sign_in()) == "again"
        off = {"provider": NAME, "telegram": {"id": NAME, "first_name": NUMBER}}
        comms.answers["complete"] = (200, json.dumps(off))
        assert end(sign_in()) == "broken"
        comms.answers["complete"] = (500, json.dumps({"error": {"class": NAME}}))
        assert end(sign_in()) == "broken"
        comms.answers.clear()
        check = (
            f"ALTER TABLE users ADD CONSTRAINT nobody CHECK (first_name <> '{NAME}')"
        )
        execute(migrated_db, "DELETE FROM users", check)
        assert end(sign_in()) == "later"

        for path in LEAKS:
            assert ask("GET", path).status_code == 500

    written = log.read_text(encoding="utf-8")
    lines = [json.loads(line) for line in written.splitlines()]
    for value in hidden:
        assert value not in written
        assert value not in "\n".join(said)

    refused = [each["ctx"] for each in lines if each["event"] == "login.refused"]
    assert refused == [
        {"end": "again", "why": "provider_refused"},
        {"end": "broken", "why": "off_form"},
        {"end": "broken", "why": "off_form"},
        {"end": "later", "why": "database"},
    ]
    (failed,) = [each["msg"] for each in lines if each["event"] == "login.failed"]
    assert "constraint_name nobody" in failed
    access = [each["msg"] for each in lines if each["event"] == "uvicorn.access"]
    assert sum(f'"GET {RETURN} HTTP/1.1" 302' in each for each in access) == 5
    errors = [each["msg"] for each in lines if each["event"] == "request.failed"]
    assert len(errors) == len(LEAKS)
    for text, (path, (_, words)) in zip(errors, LEAKS.items(), strict=True):
        assert text.startswith(f"GET {path} failed\n")
        assert words in text


# -- the pieces ----------------------------------------------------------------------


def test_the_address_of_the_storage_is_in_no_text() -> None:
    """The failure of the storage has nothing under it: whoever prints it whole,
    by Python's own traceback, prints no address of the network of the server."""
    with pytest.raises(StorageUnavailableError) as told:
        used(None, lambda s: s.delete(PARTY, TRACK))
    assert told.value.__cause__ is None
    whole = "".join(traceback.format_exception(told.value))
    assert "StorageUnavailableError: music: EndpointConnectionError" in whole
    assert STORAGE_ENV["STORAGE_ENDPOINT"] not in whole


def test_the_answer_of_comms_is_in_no_text(comms: Double) -> None:
    """The same of comms: off the form, its answer has the person all the same."""
    off = {"provider": "telegram", "telegram": {"id": NAME, "first_name": NAME}}
    comms.answers["complete"] = (200, json.dumps(off))

    async def ask(url: str | None) -> CommsError:
        client = Comms(settings_for(*NOWHERE, comms=url))
        async with client.opened():
            with pytest.raises(CommsError) as told:
                await client.complete("a" * 43, f"{NUMBER}.{NAME}")
        return told.value

    for url, said in ((comms.url, "off_form"), (None, "silent")):
        whole = "".join(traceback.format_exception(asyncio.run(ask(url))))
        assert whole.endswith(f"CommsError: {said}\n")
        for value in (NAME, str(NUMBER), SIGN_IN_ENV["COMMS_API_URL"], "127.0.0.1"):
            assert value not in whole


def test_comms_is_used_in_the_lifespan_alone() -> None:
    client = Comms(settings_for(*NOWHERE))

    async def lifespan() -> None:
        async with client.opened():
            pass

    for _ in ("before", "after"):
        with pytest.raises(RuntimeError, match="outside the application's lifespan"):
            asyncio.run(client.start("https://a.test"))
        asyncio.run(lifespan())


def _line(monkeypatch: pytest.MonkeyPatch, error: Exception) -> str:
    monkeypatch.setenv("PRIMER_RELEASE", RELEASE)
    record = logging.LogRecord("t", logging.ERROR, "", 1, "failed", None, None)
    record.exc_info = (type(error), error, error.__traceback__)
    return str(json.loads(JsonFormatter(service="muxes").format(record))["msg"])


def test_a_failure_that_gave_its_word_is_written_and_its_cause_is_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    try:
        try:
            raise ValueError(NAME)
        except ValueError as cause:
            raise StorageUnavailableError("music: SlowDown") from cause
    except StorageUnavailableError as error:
        said = _line(monkeypatch, error)
    assert said.endswith("app.core.storage.StorageUnavailableError: music: SlowDown")
    assert "\nValueError\nThe direct cause of:\n" in said
    assert NAME not in said


def test_the_chain_is_told_as_python_tells_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """A context is there, one put aside is not, a ring ends."""
    first, second = ValueError(NAME), KeyError(NAME)
    second.__context__ = first
    said = "failed\nValueError\nWhile it was handled:\nKeyError"
    assert _line(monkeypatch, second) == said
    second.__suppress_context__ = True
    assert _line(monkeypatch, second) == "failed\nKeyError"
    first.__cause__, second.__cause__ = second, first
    assert (
        _line(monkeypatch, first)
        == "failed\nKeyError\nThe direct cause of:\nValueError"
    )


@pytest.mark.parametrize(
    ("line", "cut"),
    [
        (
            '1.1.1.1:1 - "GET /a?code=x HTTP/1.1" 302',
            '1.1.1.1:1 - "GET /a HTTP/1.1" 302',
        ),
        ('"GET /a?b="c" HTTP/1.1" 200', '"GET /a HTTP/1.1" 200'),
        ('"GET /a?b=c?d=e HTTP/1.0" 200', '"GET /a HTTP/1.0" 200'),
        ('"GET /a?b=\nc HTTP/1.1" 200', '"GET /a HTTP/1.1" 200'),
        ("GET /a?code=x", "GET /a"),
        ('"GET /a HTTP/1.1" 200', '"GET /a HTTP/1.1" 200'),
    ],
)
def test_the_query_is_cut_whole(line: str, cut: str) -> None:
    for message, args in ((line, None), ("%s", (line,))):
        record = logging.LogRecord("t", logging.INFO, "", 1, message, args, None)
        assert NoQuery().filter(record) is True
        assert record.getMessage() == cut
