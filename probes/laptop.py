"""Laptops with Chrome before the product on a server: what a person does there and what
they see. Chrome is led by ``playwright-core`` of the frontend (``frontend/probes/
laptop.mjs``), which has it already: ``npm ci`` there comes first."""

import json
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from types import TracebackType

from probes.chain import API, FILES, FRONTEND, Chain
from probes.docker import ROOT
from probes.test_signin import Browser


class Chrome:
    """One Chrome; each laptop in it is a profile of its own."""

    def __init__(self, port: int) -> None:
        script = ROOT / "frontend" / "probes" / "laptop.mjs"
        self._process = subprocess.Popen(
            ["node", str(script), str(port), FRONTEND, API, FILES],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )

    def ask(self, do: str, **what: object) -> object:
        ends = self._process.stdin, self._process.stdout
        assert ends[0] is not None
        assert ends[1] is not None
        ends[0].write(json.dumps({"do": do, **what}) + "\n")
        ends[0].flush()
        answer = json.loads(ends[1].readline())
        assert "error" not in answer, answer["error"]
        return answer["value"]

    def broken(self) -> list[str]:
        """What broke the policy of the page since the last time, on any page of any
        laptop. Whatever the probes are of, at their end there must be nothing."""
        found = self.ask("broken")
        assert isinstance(found, list)
        return [str(each) for each in found]

    def __enter__(self) -> "Chrome":
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        broken = self.broken() if kind is None else []
        self._process.communicate(timeout=30)
        assert broken == [], "\n".join(broken)


class Laptop:
    def __init__(
        self, chrome: Chrome, name: str, owner: Browser | None, picture: bool = False
    ) -> None:
        """``owner`` -- whose cabinet it is signed in to; none, and it is a laptop by
        the loudspeakers. ``picture`` -- it draws the show, slowly."""
        self._chrome, self._name = chrome, name
        kept = {} if owner is None else owner.cookies
        cookies = [
            {"name": each, "value": value, "url": f"https://{API}", "secure": True}
            for each, value in kept.items()
        ]
        self.ask("open", cookies=cookies, picture=picture)

    def ask(self, do: str, **what: object) -> object:
        return self._chrome.ask(do, name=self._name, **what)

    def go(self, url: str) -> None:
        self.ask("go", url=url)

    def press(self, selector: str, tab: bool = False) -> None:
        """``tab`` -- it opens one, and the laptop looks at that from now on."""
        self.ask("press", selector=selector, tab=tab)

    def text(self, selector: str) -> str:
        return str(self.ask("text", selector=selector) or "")

    def address(self) -> str:
        return str(self.ask("address"))

    def second(self) -> int:
        """How far the screen is in the track, by its clock; -1 -- nothing sounds."""
        played = self.text(".screen-clock").partition(" / ")[0]
        minutes, _, seconds = played.partition(":")
        return int(minutes) * 60 + int(seconds) if seconds else -1

    def said(self) -> str:
        """All the console has."""
        found = self.ask("said")
        assert isinstance(found, list)
        return "\n".join(map(str, found))


@contextmanager
def chrome(chain: Chain) -> Iterator[Chrome]:
    with Chrome(chain.port) as running:
        yield running
