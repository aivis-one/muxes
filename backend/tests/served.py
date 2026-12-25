"""The application as it is served, a process of uvicorn, and a screen of the tests: its
stream read as it comes, its words sent one by one."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID, uuid4

import httpx

from app.screens import passes
from app.worker.__main__ import Own
from tests.conftest import (
    BACKEND,
    COMMIT,
    FRONTEND,
    RELEASE,
    SIGN_IN_ENV,
    STORAGE_ENV,
    UNREACHABLE_PORT,
)
from tests.evening import held_do


@dataclass
class Served:
    url: str
    log: Path
    process: subprocess.Popen[bytes]

    def stop(self) -> float:
        """As a rollout does; the seconds it took."""
        begun = time.monotonic()
        self.process.send_signal(signal.SIGTERM)
        self.process.wait(30)
        return time.monotonic() - begun


@contextmanager
def served(
    database: str, tmp_path: Path, port: int = 0, redis: str | None = None
) -> Iterator[Served]:
    """``port`` 0 -- any; Redis is down unless named: a screen does not need it."""
    if port == 0:
        with socket.create_server(("127.0.0.1", 0)) as free:
            port = free.getsockname()[1]
    log = tmp_path / f"app-{uuid4().hex}.log"
    command = ["uvicorn", "--factory", "app.main:create_app", "--no-proxy-headers"]
    env = {
        **os.environ,
        **STORAGE_ENV,
        **SIGN_IN_ENV,
        "EDITION": "core",
        "PRIMER_RELEASE": RELEASE,
        "PRIMER_COMMIT": COMMIT,
        "DATABASE_URL": database,
        "REDIS_URL": redis or f"redis://127.0.0.1:{UNREACHABLE_PORT}/15",
    }
    more = ["--port", str(port), "--log-config", "logging.json"]
    with log.open("wb") as out:
        process = subprocess.Popen(
            [sys.executable, "-m", *command, *more],
            cwd=BACKEND,
            env=env,
            stdout=out,
            stderr=out,
        )
    app = Served(f"http://127.0.0.1:{port}", log, process)
    try:
        for _ in range(200):
            try:
                httpx.get(f"{app.url}/no/such")
                break
            except httpx.TransportError:
                assert process.poll() is None, log.read_text()
                time.sleep(0.05)
        yield app
    finally:
        process.kill()
        process.wait()


@dataclass(frozen=True)
class Event:
    name: str
    data: dict[str, object]
    at: float


@dataclass
class Listening:
    """An open stream."""

    lines: AsyncIterator[str]
    comments: int = 0

    async def event(self, name: str | None = None) -> Event:
        """The next event, or the next of that name. ``lines`` come beside the others,
        and are given only when they are asked for."""
        said = ""
        async for line in self.lines:
            if line.startswith("event: "):
                said = line.removeprefix("event: ")
            elif line.startswith("data: ") and (name or said) == said:
                if name is None and said == "lines":
                    continue
                data = json.loads(line.removeprefix("data: "))
                return Event(said, data, time.monotonic())
            elif line.startswith(":"):
                self.comments += 1
        raise EOFError("the stream ended")

    async def ends(self) -> list[Event]:
        found = []
        while True:
            try:
                found.append(await self.event())
            except EOFError:
                return found


@dataclass
class Screen:
    """A page of the screen of ``party``, by its pass."""

    client: httpx.AsyncClient
    party: str
    token: str
    page: str = field(default_factory=lambda: str(uuid4()))
    stage: int = 0

    @property
    def _path(self) -> str:
        return f"/api/v1/screens/{self.party}"

    @property
    def _headers(self) -> dict[str, str]:
        return {"Origin": FRONTEND, "Cookie": f"{passes.COOKIE}={self.token}"}

    @asynccontextmanager
    async def listen(self, stage: int | None = None) -> AsyncIterator[Listening]:
        params: dict[str, str | int] = {"page": self.page}
        if stage is not None:
            params["stage"] = stage
        path = f"{self._path}/stream"
        async with self.client.stream(
            "GET", path, params=params, headers=self._headers, timeout=60
        ) as answer:
            if answer.status_code != 200:
                raise Refused(answer.status_code)
            yield Listening(answer.aiter_lines())

    async def take(self, seen: int, attempt: UUID | None = None) -> int:
        """The code; the stage is kept when it is given."""
        form = {"seen": seen, "attempt": str(attempt or uuid4())}
        answer = await self.client.post(
            f"{self._path}/stage", json=form, headers=self._headers
        )
        if answer.status_code == 200:
            self.stage = answer.json()["stage"]
        return answer.status_code

    async def say(self, type: str, play: object, **more: object) -> int:
        word = {"stage": self.stage, "type": type, "play": str(play), **more}
        answer = await self.client.post(
            f"{self._path}/events", json=word, headers=self._headers
        )
        return answer.status_code


class Refused(Exception):  # noqa: N818 -- an answer, not a failure
    @property
    def status(self) -> object:
        return self.args[0]


async def pass_of(own: Own, party: str) -> str:
    return await held_do(own, party, passes.issue)
