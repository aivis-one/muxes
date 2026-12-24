# From inzoddwetrust/primer-panel@a8e18fe: backend/app/access/comms.py (the sign-in)
"""The sign-in module of comms, as the product calls it.

comms says who came: it speaks to Telegram and holds the bot's secrets. Who that
is to the product and how long they are here is the product's. The contract is
``deploy/contract/openapi.json`` of comms ``v4.6.1``: two calls with the
service token,

- ``start`` -> the ``state`` of an attempt, good for ten minutes, and where to
  send the browser;
- ``complete`` with that ``state`` and Telegram's ``code`` -> the person. comms
  takes an attempt once, whatever comes of it, so nothing is asked twice.

EVERYTHING ELSE is one ``CommsError``, and its text is a word of a closed list
(``SAID``): the class of comms' refusal, ``silent`` -- no answer --, or
``off_form`` -- an answer the contract does not know. Nothing of what was sent or
received is in it or under it: the code, the ``state`` and the person are in no
exception, whoever prints it.

A field comms adds is passed over; the ones read here are checked strictly.
"""

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Literal

import aiohttp
from pydantic import BaseModel, Field, ValidationError, model_validator

from app.config import Settings

START_S = 10
COMPLETE_S = 30  # the contract's word: 25 or more

SILENT = "silent"
OFF_FORM = "off_form"
SAID = frozenset(
    {
        SILENT,
        OFF_FORM,
        "id_token_invalid",
        "login_expired",
        "login_replayed",
        "login_unknown",
        "not_found",  # the option `login` is off
        "provider_refused",
        "provider_unavailable",
        "unauthorized",
        "unavailable",
        "validation",
    }
)


class CommsError(Exception):
    """comms gave no answer to use; ``said`` -- why, a word of ``SAID``."""

    log_text = True

    def __init__(self, said: str) -> None:
        self.said = said if said in SAID else OFF_FORM
        super().__init__(self.said)


class Started(BaseModel):
    state: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    authorize_url: str = Field(pattern=r"^https://")


class Telegram(BaseModel):
    id: int = Field(ge=1, le=2**63 - 1, strict=True)
    first_name: str | None
    bot_access_granted: bool = Field(strict=True)


class Completed(BaseModel):
    provider: Literal["telegram"]
    subject: str
    telegram: Telegram

    @model_validator(mode="after")
    def _one_person(self) -> "Completed":
        if self.subject != str(self.telegram.id):
            raise ValueError("the subject is not the person of telegram")
        return self


class _Error(BaseModel):
    said: str = Field(alias="class")


class _Refusal(BaseModel):
    error: _Error


def _read[T: BaseModel](form: type[T], body: bytes) -> T:
    try:
        return form.model_validate_json(body)
    except ValidationError:
        raise CommsError(OFF_FORM) from None


class Comms:
    """comms as one application sees it; ``opened`` for its lifetime."""

    def __init__(self, settings: Settings) -> None:
        self._url = settings.comms_api_url
        self._token = settings.comms_service_token
        self._http: aiohttp.ClientSession | None = None

    @asynccontextmanager
    async def opened(self) -> AsyncIterator[None]:
        """The client, for as long as the application runs. It connects when it
        is used: without comms the application starts all the same."""
        token = self._token.get_secret_value()
        async with aiohttp.ClientSession(
            headers={"Authorization": f"Bearer {token}"},
            cookie_jar=aiohttp.DummyCookieJar(),
        ) as http:
            self._http = http
            try:
                yield
            finally:
                self._http = None

    async def _ask(self, call: str, body: Mapping[str, object], seconds: int) -> bytes:
        if self._http is None:
            raise RuntimeError("comms is called outside the application's lifespan")
        try:
            async with self._http.post(
                f"{self._url}/api/v1/login/{call}",
                json=body,
                timeout=aiohttp.ClientTimeout(total=seconds),
                allow_redirects=False,
            ) as answer:
                status, given = answer.status, await answer.read()
        except (aiohttp.ClientError, TimeoutError):
            raise CommsError(SILENT) from None
        if status == 200:
            return given
        raise CommsError(_read(_Refusal, given).error.said)

    async def start(self, back: str) -> Started:
        """A new attempt; Telegram will send the browser to ``back``. The bot's
        right to write is asked too: a refusal of it does not stop the sign-in."""
        body = {"provider": "telegram", "redirect_uri": back, "bot_access": True}
        return _read(Started, await self._ask("start", body, START_S))

    async def complete(self, state: str, code: str) -> Telegram:
        """The person comms vouches for."""
        body = {"state": state, "code": code}
        return _read(Completed, await self._ask("complete", body, COMPLETE_S)).telegram
