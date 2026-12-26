"""comms, as ``worker`` calls it: what people sent the bot, a file of theirs into the
storage, what became of a message, and the answer of a language model
(``app/mc/host.py``). The contract is ``deploy/contract/openapi.json`` of comms
``v4.7.1``.

``worker`` asks for the feed itself, once a second or so, and does not listen to the
stream of hints comms has: by the contract it is a hint and no more, and a question that
finds nothing costs both sides one short query.

A failure is one ``InboundError``, whose text is a word of comms' refusal, ``silent`` or
``off_form``: nothing of a person, of a file or of a link is in it or under it.

An event is read by its own form, one by one. A kind the product does not know, and an
event that is not of the form, are ``None`` with their number: they are passed by, and
never stop those behind them.
"""

import re
import uuid
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Literal

import aiohttp
from pydantic import AwareDatetime, BaseModel, Field, TypeAdapter, ValidationError

SILENT = "silent"
OFF_FORM = "off_form"
WAIT_S = 20
PAGE = 50
# A request of these is not over.
UNDER_WAY = ("pending", "processing")
_WORD = re.compile(r"[a-z_]{1,40}")


class InboundError(Exception):
    """comms gave no answer to use; ``said`` -- why."""

    log_text = True

    def __init__(self, said: str) -> None:
        self.said = said if _WORD.fullmatch(said) else OFF_FORM
        super().__init__(self.said)


class OfPerson(BaseModel):
    event_id: uuid.UUID
    at: AwareDatetime
    telegram_id: int = Field(ge=1, le=2**63 - 1)
    name: str


class Start(OfPerson):
    kind: Literal["start"]
    code: str | None


class File(OfPerson):
    """A file. comms has a ``caption`` too, what the guest wrote under it: it is not
    read here, so it is kept nowhere and shown to nobody."""

    kind: Literal["file"]
    file: str
    file_unique: str
    as_: Literal["audio", "document"] = Field(alias="as")
    size: int | None
    mime_type: str | None
    file_name: str | None
    title: str | None
    performer: str | None
    duration: int | None


class Words(OfPerson):
    """Anything else a person sent. What it was is not read: it is not kept, nor
    told."""

    kind: Literal["text", "other"]


class Press(OfPerson):
    """A press of a button: its ``data`` is what the product gave it. That the one who
    pressed may do so is for the product to know."""

    kind: Literal["press"]
    data: str
    message: str


class FileResult(BaseModel):
    kind: Literal["file_result"]
    event_id: uuid.UUID
    idempotency_key: str
    outcome: Literal["stored", "failed"]
    failure: str | None = Field(alias="class")


Event = Start | File | Words | Press | FileResult
_EVENT: TypeAdapter[Event] = TypeAdapter(Annotated[Event, Field(discriminator="kind")])


class _Page(BaseModel):
    items: list[dict[str, object]]
    next_cursor: str


class _State(BaseModel):
    outcome: Literal["pending", "stored", "failed"]
    failure: str | None = Field(alias="class")


class _Delivery(BaseModel):
    status: str
    failure: str | None = Field(alias="failure_class")
    message: str | None = Field(alias="telegram_message")


class _Deliveries(BaseModel):
    items: list[_Delivery]


class End(StrEnum):
    """What became of a message."""

    COMING = "coming"
    HERE = "here"
    GONE = "gone"
    """That it was to change: it is not in the chat any more."""
    REFUSED = "refused"
    """For good: comms says no more, whether it is the person who blocked the bot, the
    file or the words."""
    FAILED = "failed"
    """Another may come."""


# Of a delivery that has failed.
_ENDS = {
    "message_gone": End.GONE,
    "message_rejected": End.REFUSED,
    "no_address": End.REFUSED,
}
_OVER = frozenset({"suppressed", "recipient_inactive"})


@dataclass(frozen=True)
class Message:
    end: End
    ref: str | None = None


@dataclass(frozen=True)
class Came:
    """One of the feed; ``event`` is ``None`` when it is not to be acted on."""

    event_id: uuid.UUID | None
    event: Event | None


@dataclass(frozen=True)
class Page:
    came: list[Came]
    cursor: str


class _Kept(BaseModel):
    state: Literal["none", "kept", "purged"]
    body: str | None
    answered_by: dict[str, str | None] | None


class _Job(BaseModel):
    status: str
    answer: _Kept | None


class _Intake(BaseModel):
    outcome: str


class _Summary(BaseModel):
    intake: list[_Intake]
    job: _Job | None


@dataclass(frozen=True)
class Reply:
    """What came of a question to a model: its answer as the provider sent it, or
    ``None`` when there will be none."""

    body: str | None
    model: str | None


@dataclass(frozen=True)
class Copy:
    """How a copy stands: ``pending``, ``stored`` or ``failed``."""

    outcome: str
    failure: str | None


def _came(raw: Mapping[str, object]) -> Came:
    try:
        event = _EVENT.validate_python(raw)
    except ValidationError:
        try:
            return Came(uuid.UUID(str(raw.get("event_id"))), None)
        except ValueError:
            return Came(None, None)
    return Came(event.event_id, event)


class Inbound:
    """comms as one process sees it; ``opened`` for its lifetime."""

    def __init__(self, url: str, token: str) -> None:
        self._url = f"{url}/api/v1"
        self._token = token
        self._http: aiohttp.ClientSession | None = None

    @asynccontextmanager
    async def opened(self) -> AsyncIterator[None]:
        async with aiohttp.ClientSession(
            headers={"Authorization": f"Bearer {self._token}"},
            cookie_jar=aiohttp.DummyCookieJar(),
            timeout=aiohttp.ClientTimeout(total=WAIT_S),
        ) as http:
            self._http = http
            try:
                yield
            finally:
                self._http = None

    async def _ask(
        self,
        method: str,
        path: str,
        query: Mapping[str, str] | None = None,
        body: Mapping[str, object] | None = None,
    ) -> bytes:
        if self._http is None:
            raise RuntimeError("comms is called outside the lifetime of its client")
        try:
            async with self._http.request(
                method,
                f"{self._url}{path}",
                params=query,
                json=body,
                allow_redirects=False,
            ) as answer:
                status, given = answer.status, await answer.read()
        except (aiohttp.ClientError, TimeoutError):
            raise InboundError(SILENT) from None
        if status in (200, 202):
            return given
        raise InboundError(_refusal(given))

    async def read(self, cursor: str | None) -> Page:
        """What came after ``cursor``; from the beginning of what comms keeps when there
        is none. ``cursor_expired`` is a refusal as any other."""
        query = {"limit": str(PAGE)} | ({"cursor": cursor} if cursor else {})
        page = _read(_Page, await self._ask("GET", "/inbound", query))
        return Page([_came(each) for each in page.items], page.next_cursor)

    async def copy(self, file: str, link: str, key: str) -> None:
        """Ask for the file to be put by ``link``. That the very ``key`` was asked with
        another link is no failure: the answer to it was lost, and it is under way."""
        body = {"file": file, "put_url": link, "idempotency_key": key}
        try:
            await self._ask("POST", "/inbound/files", body=body)
        except InboundError as error:
            if error.said != "conflict":
                raise

    async def state(self, key: str) -> Copy:
        found = _read(_State, await self._ask("GET", "/inbound/files", {"key": key}))
        return Copy(found.outcome, found.failure)

    async def reply(self, key: str) -> Reply | None:
        """What came of the question of that name; ``None`` -- nothing yet. A name comms
        does not know is of a letter it has not read."""
        try:
            body = await self._ask("GET", "/notifications/by-key", {"key": key})
        except InboundError as error:
            if error.said == "not_found":
                return None
            raise
        found = _read(_Summary, body)
        if found.job is None:
            return Reply(None, None) if found.intake else None
        answer = found.job.answer
        if answer is not None and answer.state == "kept":
            by = answer.answered_by or {}
            return Reply(answer.body, by.get("model"))
        return None if found.job.status in UNDER_WAY else Reply(None, None)

    async def message(self, key: str) -> Message:
        """What became of the message asked for by ``key``, which goes to one person."""
        path = "/notifications/by-key"
        try:
            given = await self._ask("GET", f"{path}/deliveries", {"key": key})
        except InboundError as error:
            if error.said != "not_found":
                raise
            return await self._no_job(path, key)
        items = _read(_Deliveries, given).items
        if not items or items[0].status == "pending":
            return Message(End.COMING)
        one = items[0]
        if one.status == "sent":
            return Message(End.HERE, one.message)
        if one.status in _OVER:
            return Message(End.REFUSED)
        return Message(_ENDS.get(one.failure or "", End.FAILED))

    async def _no_job(self, path: str, key: str) -> Message:
        """The request is on its way yet, or was refused as it came."""
        try:
            known = _read(_Summary, await self._ask("GET", path, {"key": key}))
        except InboundError as error:
            if error.said != "not_found":
                raise
            return Message(End.COMING)
        refused = known.job is None and known.intake
        return Message(End.REFUSED if refused else End.COMING)


def _read[T: BaseModel](form: type[T], body: bytes) -> T:
    try:
        return form.model_validate_json(body)
    except ValidationError:
        raise InboundError(OFF_FORM) from None


class _Error(BaseModel):
    said: str = Field(alias="class")


class _Refusal(BaseModel):
    error: _Error


def _refusal(body: bytes) -> str:
    return _read(_Refusal, body).error.said
