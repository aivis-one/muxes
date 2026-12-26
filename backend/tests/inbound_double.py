"""A stand-in of what comms has of the bot, and of the answers of a model, by
``deploy/contract/openapi.json`` of comms ``v4.7.1``: the feed with its cursor, the
copies of files, which it puts by the link for real, and the messages in the chats, with
the buttons under each. The real one is in
``probes/test_guests.py``; here it is made to fail."""

import http.client
import json
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

from tests.comms_double import refusal

BEGAN = datetime(2026, 12, 31, 20, 0, tzinfo=UTC)


class Under(BaseModel):
    """What a letter has besides its text."""

    model_config = ConfigDict(extra="forbid")
    edit_of: str | None = None
    file: str | None = None
    buttons: list[list[dict[str, str]]] = []
    one_shot: bool = False


class Letter(BaseModel):
    """A request for a message, by the contract."""

    model_config = ConfigDict(extra="forbid")
    v: int
    idempotency_key: str
    type: str
    target_type: str
    target_value: str
    expiry_at: str | None = None
    action_data: dict[str, str] = {}
    telegram: Under = Under()


@dataclass
class Shown:
    """A message in a chat: what it was at each moment, the last at the end."""

    ref: str
    to: str
    file: str | None
    types: list[str]
    about: dict[str, str]
    buttons: dict[str, str]
    there: bool = True


@dataclass
class Bot:
    """``events`` -- the feed; a cursor is the place in it. ``bodies`` -- the files, by
    their reference. ``fail`` is asked before each call, by its name: an answer of its
    own, or ``None``."""

    events: list[dict[str, object]] = field(default_factory=list)
    bodies: dict[str, bytes] = field(default_factory=dict)
    copies: dict[str, dict[str, object]] = field(default_factory=dict)
    links: list[str] = field(default_factory=list)
    asked: list[str] = field(default_factory=list)
    fail: Callable[[str], tuple[int, str] | None] = lambda _: None
    outcome: tuple[str, str | None] = ("stored", None)
    tells: bool = True
    """The end of a copy comes by the feed."""
    answers: dict[str, dict[str, object]] = field(default_factory=dict)
    """What comms knows of a question to a model, by its name (``tests/stage.py``)."""
    lost: int = 0
    """So many first events are not kept any more."""
    url: str = ""
    chats: list[Shown] = field(default_factory=list)
    keys: dict[str, tuple[str, str | None, str | None]] = field(default_factory=dict)
    """Of each request: the status of its delivery, the class, the message."""
    known: set[str] = field(default_factory=set)
    """The people comms was told of: it writes to nobody else."""
    refuses: Callable[[Letter], str | None] = lambda _: None
    """The class of a failure for a request; ``pending`` -- it has no end; or
    ``None``."""

    def take(self, event: str, raw: Mapping[str, object]) -> None:
        """A letter of the product, as the stream brings it: done at once."""
        if event == "user_upserted":
            if raw["active"]:
                self.known.add(str(raw["recipient_id"]))
            return
        data = Letter.model_validate(raw)
        key, to, given = data.idempotency_key, data.target_value, data.telegram
        if key in self.keys:
            return
        edited = given.edit_of
        old = next((each for each in self.chats if each.ref == edited), None)
        why = self.refuses(data)
        if to not in self.known:
            why = "no_address"
        elif edited and (old is None or not old.there):
            why = "message_gone"
        if why is not None:
            waits = why == "pending"
            ended = ("pending", None, None) if waits else ("failed", why, None)
            self.keys[key] = ended
            return
        shown = old or Shown(f"m-{uuid4()}", to, given.file, [], {}, {})
        if old is None:
            self.chats.append(shown)
        shown.types.append(data.type)
        shown.about = data.action_data
        shown.buttons = {
            each["name"]: each["data"] for row in given.buttons for each in row
        }
        self.keys[key] = ("sent", None, shown.ref)

    def press(self, who: int, shown: Shown, name: str) -> None:
        """A button of a message: the first press takes them all away."""
        data = shown.buttons[name]
        shown.buttons = {}
        self.came("press", who, data=data, message=shown.ref)

    def asks(self) -> list[Shown]:
        """The messages about offers."""
        return [each for each in self.chats if each.types[0].startswith("ask.")]

    def _message(self, call: str, key: str) -> tuple[int, str]:
        if key not in self.keys:
            return 404, refusal("not_found")
        status, why, ref = self.keys[key]
        if not call.endswith("/deliveries"):
            return 200, json.dumps({"intake": [], "job": {}})
        one = {"status": status, "failure_class": why, "telegram_message": ref}
        return 200, json.dumps({"items": [one], "next_cursor": None})

    def came(self, kind: str, who: int, **more: object) -> str:
        """An event of ``who``, so many seconds (``second``) after the beginning."""
        at = BEGAN + timedelta(seconds=float(str(more.pop("second", 0))))
        number = str(uuid4())
        event = {
            "event_id": number,
            "kind": kind,
            "at": at.isoformat(),
            "telegram_id": who,
            "recipient_id": None,
            "name": "Invented Guest",
            "language": "ru",
            **more,
        }
        self.events.append(event)
        return number

    def start(self, who: int, code: str | None, **more: object) -> str:
        return self.came("start", who, code=code, **more)

    def file(self, who: int, *bodies: bytes, **more: object) -> str:
        """A track; its reference."""
        body = b"".join(bodies)
        ref = f"file-{uuid4()}"
        self.bodies[ref] = body
        form: dict[str, object] = {
            "file": ref,
            "file_unique": f"unique-{ref}",
            "as": "audio",
            "size": len(body),
            "mime_type": "audio/mpeg",
            "file_name": "x.mp3",
            "title": "Song",
            "performer": "Band",
            "duration": 100,
            "caption": None,
        }
        self.came("file", who, **{**form, **more})
        return ref

    def _put(self, link: str, body: bytes) -> int:
        parts = urlsplit(link)
        store = http.client.HTTPConnection(parts.netloc, timeout=20)
        head = {"Content-Type": "text/html"}  # as the guest's telephone says
        store.request("PUT", f"{parts.path}?{parts.query}", body, head)
        status = store.getresponse().status
        store.close()
        return status

    def _copied(self, body: dict[str, object]) -> tuple[int, str]:
        key, file = str(body["idempotency_key"]), str(body["file"])
        link = str(body["put_url"])
        self.links.append(link)
        if key in self.copies:
            same = self.copies[key]["link"] == link
            return (202, self._state(key)) if same else (409, refusal("conflict"))
        if file not in self.bodies:
            return 404, refusal("not_found")
        outcome, why = self.outcome
        if outcome == "stored" and self._put(link, self.bodies[file]) != 200:
            outcome, why = "failed", "unavailable"
        self.copies[key] = {"outcome": outcome, "class": why, "link": link}
        if self.tells and outcome != "pending":
            self.end(key, outcome, why)
        return 202, self._state(key)

    def end(self, key: str, outcome: str, why: str | None) -> None:
        self.events.append(
            {
                "event_id": str(uuid4()),
                "kind": "file_result",
                "at": BEGAN.isoformat(),
                "idempotency_key": key,
                "outcome": outcome,
                "class": why,
                "size": None,
            }
        )

    def _state(self, key: str) -> str:
        kept = {**self.copies[key], "idempotency_key": key, "size": None}
        kept.pop("link")
        return json.dumps(kept)

    def answer(self, method: str, path: str, body: bytes) -> tuple[int, str]:
        parts = urlsplit(path)
        asked = {name: value[0] for name, value in parse_qs(parts.query).items()}
        call = f"{method} {parts.path.removeprefix('/api/v1/inbound')}".strip()
        self.asked.append(call)
        if (given := self.fail(call)) is not None:
            return given
        if call.endswith("/notifications/by-key") and asked["key"] in self.answers:
            return 200, json.dumps(self.answers[asked["key"]])
        if call == "POST /files":
            return self._copied(json.loads(body))
        if "/notifications/by-key" in call:
            return self._message(call, asked["key"])
        if call == "GET /files":
            if asked["key"] not in self.copies:
                return 404, refusal("not_found")
            return 200, self._state(asked["key"])
        at = int(asked.get("cursor", self.lost))
        if at < self.lost:
            return 410, refusal("cursor_expired")
        page = self.events[at : at + int(asked["limit"])]
        return 200, json.dumps({"items": page, "next_cursor": str(at + len(page))})


@contextmanager
def inbound_double() -> Iterator[Bot]:
    bot = Bot()

    class Handler(BaseHTTPRequestHandler):
        def _answer(self) -> None:
            size = int(self.headers.get("Content-Length") or 0)
            status, text = bot.answer(self.command, self.path, self.rfile.read(size))
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(text.encode())

        do_GET = do_POST = _answer  # noqa: N815

        def log_message(self, format: str, *args: object) -> None:
            """Nothing: the test reads ``asked``."""

    running = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    bot.url = f"http://127.0.0.1:{running.server_address[1]}"
    thread = threading.Thread(target=running.serve_forever, daemon=True)
    thread.start()
    try:
        yield bot
    finally:
        running.shutdown()
        running.server_close()
        thread.join(timeout=5)
