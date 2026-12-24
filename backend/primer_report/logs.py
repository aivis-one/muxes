"""JSON log lines of TZ section 11 and the request id they carry.

Every line is one JSON object with ``LOG_FIELDS`` and, when the log call
gives one, ``LOG_CTX`` last (protocol 9.4). ``event`` is the ``event`` given
to the log call (``extra={"event": ...}``), else the logger name; ``msg`` is
the message with the traceback, if any, inside it, so a line is always one
line. ``request_id`` is the id of the request being served, or ``null``
outside a request.

``ctx`` is the stack's free object of the line (``extra={"ctx": {...}}``): a
job id, an error class -- never a person's data. A ``ctx`` that is not a JSON
object is left out and the line is written without it; one of any size is
written whole: over 8 KB the deploy machine cuts it, not the stack.

NO VALUE REACHES A LINE by itself (protocol 9.4), only what the code writes:

- **an exception** is written as its traceback with its class and without its
  text: the text of ``KeyError`` is the key, of pydantic's ``ValidationError``
  the input. An error of a form (pydantic's and FastAPI's) says the places and
  the kinds too -- names of fields: no model of the product takes keys it does
  not name. A class that gives its text its word -- it holds no value by the way
  it is made -- has ``log_text = True``, and its own text is written; not the
  texts of its causes. A literal message is still seen: it stands in the line
  of the code that raised it, and the traceback has that line;
- **a query** of an address is cut from the access log (``NoQuery``): the way
  back of a sign-in carries its code there.

The formatter is named in a dictConfig file by ``"()"``, with ``service`` as
its argument; the release comes from ``PRIMER_RELEASE``, which the image
carries (contract 3 rule 19). Without it the formatter refuses to start.
"""

import json
import logging
import logging.config
import os
import re
import traceback
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType

from fastapi.exceptions import ValidationException
from pydantic import ValidationError
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

LOG_FIELDS = ("ts", "level", "service", "release", "request_id", "event", "msg")
LOG_CTX = "ctx"

REQUEST_ID: ContextVar[str | None] = ContextVar("primer_request_id", default=None)

REQUEST_ID_HEADER = "x-request-id"

# An incoming id is kept only in this form: it lands in every log line of the
# request, so anything that could break or forge a line is replaced.
_REQUEST_ID_FORM = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


_QUERY = re.compile(r"\?.*?(?= HTTP/[0-9.]+\"|$)", re.DOTALL)


class NoQuery(logging.Filter):
    """The access log's line without the query of its address, cut from the
    record itself: every handler gets it so."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg, record.args = _QUERY.sub("", record.getMessage(), count=1), None
        return True


def _said(error: BaseException) -> str:
    """The class of ``error`` and what of it may be written (above)."""
    kind = type(error)
    name = kind.__qualname__
    if kind.__module__ not in ("builtins", "__main__"):
        name = f"{kind.__module__}.{name}"
    if getattr(error, "log_text", False) is True:
        return f"{name}: {error}"
    if isinstance(error, ValidationError):
        found: list[tuple[object, object]] = [
            (each["loc"], each["type"]) for each in error.errors(include_input=False)
        ]
    elif isinstance(error, ValidationException):
        found = [
            (each.get("loc"), each.get("type"))
            for each in error.errors()
            if isinstance(each, dict)
        ]
    else:
        return name
    places = "; ".join(f"{_place(loc)} {of}" for loc, of in found)
    return f"{name}: {places}"


def _place(loc: object) -> str:
    return ".".join(map(str, loc)) if isinstance(loc, tuple | list) else "?"


def _under(error: BaseException) -> tuple[BaseException | None, str]:
    """What ``error`` came from, as Python itself tells it, and its phrase."""
    if error.__cause__ is not None:
        return error.__cause__, "The direct cause of:"
    if error.__context__ is not None and not error.__suppress_context__:
        return error.__context__, "While it was handled:"
    return None, ""


def _traceback(error: BaseException) -> str:
    """Python's traceback of ``error`` and of all under it, by ``_said``."""
    parts: list[str] = []
    seen: set[int] = set()
    each: BaseException | None = error
    while each is not None and id(each) not in seen:
        seen.add(id(each))
        inner = ""
        if isinstance(each, BaseExceptionGroup):
            inner = "".join(f"\n| {_said(one)}" for one in each.exceptions)
        frames = "".join(traceback.format_tb(each.__traceback__))
        head = "Traceback (most recent call last):\n" if frames else ""
        parts.append(f"{head}{frames}{_said(each)}{inner}")
        each, phrase = _under(each)
        if each is not None and id(each) not in seen:
            parts.append(phrase)
    return "\n".join(reversed(parts))


class JsonFormatter(logging.Formatter):
    """One JSON object per record: ``LOG_FIELDS``, then ``LOG_CTX`` if given."""

    def __init__(self, service: str) -> None:
        super().__init__()
        if not service:
            raise ValueError("JsonFormatter needs the service name")
        release = os.environ.get("PRIMER_RELEASE", "")
        if not release:
            raise RuntimeError(
                "PRIMER_RELEASE is not set: every log line names the release"
            )
        self._service = service
        self._release = release

    def formatException(  # noqa: N802
        self,
        ei: tuple[type[BaseException], BaseException, TracebackType | None]
        | tuple[None, None, None],
    ) -> str:
        """The traceback with no text of an exception (module docstring)."""
        return _traceback(ei[1]) if ei[1] is not None else ""

    def format(self, record: logging.LogRecord) -> str:
        msg = record.getMessage()
        if record.exc_info:
            msg = f"{msg}\n{self.formatException(record.exc_info)}"
        if record.stack_info:
            msg = f"{msg}\n{self.formatStack(record.stack_info)}"
        event = record.__dict__.get("event")
        line: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
            "level": record.levelname.lower(),
            "service": self._service,
            "release": self._release,
            "request_id": REQUEST_ID.get(),
            "event": event if isinstance(event, str) and event else record.name,
            "msg": msg,
        }
        ctx = record.__dict__.get(LOG_CTX)
        if _json_object(ctx):
            line[LOG_CTX] = ctx
        return json.dumps(line, ensure_ascii=False)


def _json_object(value: object) -> bool:
    """``value`` is a dict that serializes to JSON as it is."""
    if not isinstance(value, dict):
        return False
    try:
        json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError, RecursionError):
        return False
    return True


def configure_logging(config_file: Path) -> None:
    """Apply the dictConfig JSON file the server is started with."""
    logging.config.dictConfig(json.loads(config_file.read_text(encoding="utf-8")))


FAILED_EVENT = "request.failed"

logger = logging.getLogger(__name__)


class RequestIdMiddleware:
    """Bind the request id for the request and echo it in the response.

    A well-formed ``X-Request-ID`` is kept; an absent, empty or malformed one
    is replaced by a fresh uuid. Of several ``X-Request-ID`` headers the last
    one is taken -- the one the nearest proxy wrote -- and judged alone: a
    malformed last one is replaced, never an earlier one used instead.

    It wraps the whole application, outside the framework's error middleware
    (``PrimerReport.install`` returns it for the factory to return), so the
    ``500`` that middleware sends carries the id too. An exception the
    application lets out is written here, inside the request, as one
    ``FAILED_EVENT`` line at level error with its traceback, and goes no
    further: by then the error middleware has sent the response, and the
    server's own line for it would come after the request, with no id.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = ""
        for name, value in scope["headers"]:
            if name == REQUEST_ID_HEADER.encode():
                incoming = value.decode("latin-1")
        request_id = (
            incoming if _REQUEST_ID_FORM.fullmatch(incoming) else uuid.uuid4().hex
        )

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        token = REQUEST_ID.set(request_id)
        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            logger.exception(
                "%s %s failed",
                scope.get("method", ""),
                scope.get("path", ""),
                extra={"event": FAILED_EVENT},
            )
        finally:
            REQUEST_ID.reset(token)
