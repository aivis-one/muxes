"""A stand-in of Telegram for comms itself: what of the Bot API it asks, by the pages of
core.telegram.org/bots/api. It runs in a container under the name ``api.telegram.org``
with a certificate of the run; comms is told to trust it and is not changed.

Under another name it is a language model as well, in the form of OpenAI
(``POST /v1/chat/completions``): it says six words, others each time.

    python telegram.py <certificate> <key>

:443 is Telegram, and the model. :8080 is the probe's own side: ``POST /came`` -- a
message of a person, as Telegram has it; ``POST /press`` -- a button; ``POST /refuse``
-- whom the bot is blocked by, what files are not taken, what messages were deleted;
``PUT /file/<id>`` -- the body of a file; ``GET /sent`` -- all the bot sent, in order,
as it is now; ``GET /asked`` -- all the model was asked, with what it said.
"""

import json
import random
import ssl
import sys
import threading
import time
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

LONGEST_S = 25
SENDS = {"sendMessage": "text", "sendAudio": "caption", "sendDocument": "caption"}
WORDS = [
    "ложка",
    "вилка",
    "тапка",
    "стул",
    "люстра",
    "сервиз",
    "пирог",
    "ковёр",
    "дверь",
    "кактус",
    "зонт",
    "чайник",
    "облако",
    "комар",
    "фикус",
    "батарея",
    "подушка",
    "занавеска",
    "огурец",
    "носок",
    "паркет",
    "гамак",
    "самовар",
    "глобус",
]


class Model:
    def __init__(self) -> None:
        self.asked: list[dict[str, object]] = []

    def answer(self, body: bytes) -> dict[str, object]:
        chance = random.Random(len(self.asked))  # noqa: S311
        said = " ".join(chance.sample(WORDS, 6)).capitalize() + "."
        self.asked.append({"letter": json.loads(body), "said": said})
        message = {"role": "assistant", "content": said}
        return {
            "id": f"invented-{len(self.asked)}",
            "object": "chat.completion",
            "model": "invented/model-1",
            "provider": "Invented",
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
            "usage": {
                "prompt_tokens": 4000,
                "completion_tokens": 30,
                "prompt_tokens_details": {"cached_tokens": 3900},
                "cost": 0.0004,
            },
        }


class RefusedError(Exception):
    def __init__(self, code: int, said: str) -> None:
        super().__init__(said)
        self.code, self.said = code, said


class Telegram:
    def __init__(self) -> None:
        self.changed = threading.Condition()
        self.updates: list[dict[str, object]] = []
        self.files: dict[str, bytes] = {}
        self.sent: list[dict[str, object]] = []
        self.refused: dict[str, list[str]] = {}
        self.names: dict[object, object] = {}

    def _comes(self, kind: str, what: dict[str, object]) -> None:
        self.updates.append({"update_id": len(self.updates) + 1, kind: what})
        self.changed.notify_all()

    def press(self, who: int, message: int, data: str) -> None:
        """By anybody, though only the one of the chat sees the button."""
        with self.changed:
            shown = {
                "message_id": message,
                "date": int(time.time()),
                "chat": {
                    "id": int(str(self._of(message)["chat_id"])),
                    "type": "private",
                },
            }
            person = {"id": who, "is_bot": False, "first_name": "Invented"}
            pressed = {"id": str(len(self.updates)), "chat_instance": "x"}
            self._comes(
                "callback_query",
                {**pressed, "from": person, "message": shown, "data": data},
            )

    def _of(self, message: int) -> dict[str, object]:
        if str(message) in self.refused.get("deleted", []):
            raise RefusedError(400, "Bad Request: message to edit not found")
        return next(each for each in self.sent if each["id"] == message)

    def came(self, message: dict[str, object]) -> None:
        with self.changed:
            number = len(self.updates) + 1
            chat = {"id": message.pop("who"), "type": "private"}
            # a person has the name they were last given
            known = self.names.get(chat["id"], "Invented")
            self.names[chat["id"]] = message.pop("name", known)
            whole = {
                "message_id": number,
                "date": int(time.time()),
                "chat": chat,
                "from": {
                    "id": chat["id"],
                    "is_bot": False,
                    "first_name": self.names[chat["id"]],
                },
                **message,
            }
            self._comes("message", whole)

    def next(self, offset: int, seconds: float) -> list[dict[str, object]]:
        """What came from ``offset`` on; waits for it as Telegram does."""
        deadline = time.monotonic() + min(seconds, LONGEST_S)
        with self.changed:
            while not (found := self.updates[max(offset - 1, 0) :]):
                if not self.changed.wait(max(deadline - time.monotonic(), 0)):
                    return []
            return found[:100]

    def answer(self, method: str, asked: dict[str, str]) -> object:
        if method == "getUpdates":
            offset = int(asked.get("offset", 0))
            return self.next(offset, float(asked.get("timeout", 0)))
        if method == "getFile":
            number = asked["file_id"]
            return {
                "file_id": number,
                "file_unique_id": number,
                "file_size": len(self.files[number]),
                "file_path": f"music/{number}",
            }
        if method in SENDS:
            return self._sends(asked, SENDS[method])
        if method.startswith("editMessage"):
            one = self._of(int(asked["message_id"]))
            said = asked.get("text") or asked.get("caption")
            if said is not None:
                one["was"] = [*list(one["was"]), one["text"]]  # type: ignore[call-overload]
                one["text"] = said
            one["buttons"] = _buttons(asked)
        return True

    def _sends(self, asked: dict[str, str], words: str) -> object:
        chat = asked["chat_id"]
        if chat in self.refused.get("blocked", []):
            raise RefusedError(403, "Forbidden: bot was blocked by the user")
        file = asked.get("audio") or asked.get("document")
        if file is not None and file in self.refused.get("files", []):
            raise RefusedError(
                400, "Bad Request: wrong file identifier/HTTP URL specified"
            )
        with self.changed:
            number = 10_001 + len(self.sent)
            text = asked.get(words, "")
            one = {"id": number, "chat_id": chat, "text": text, "file": file}
            self.sent.append({**one, "was": [], "buttons": _buttons(asked)})
        return {
            "message_id": number,
            "date": int(time.time()),
            "chat": {"id": int(chat), "type": "private"},
            words: text,
        }


def _buttons(asked: dict[str, str]) -> dict[str, str]:
    """What each button under a message brings, by its label."""
    rows = json.loads(asked.get("reply_markup") or "{}").get("inline_keyboard", [])
    return {each["text"]: each.get("callback_data", "") for row in rows for each in row}


def _fields(kind: str, body: bytes) -> dict[str, str]:
    """The parameters of a call, in whichever of the forms Telegram takes."""
    if kind.startswith("application/json"):
        given = json.loads(body or b"{}").items()
        return {k: v if isinstance(v, str) else json.dumps(v) for k, v in given}
    if kind.startswith("application/x-www-form-urlencoded"):
        return {key: value[0] for key, value in parse_qs(body.decode()).items()}
    parsed = BytesParser(policy=HTTP).parsebytes(
        f"Content-Type: {kind}\r\n\r\n".encode() + body
    )
    return {
        str(part.get_param("name", header="content-disposition")): str(
            part.get_payload(decode=True).decode()  # type: ignore[union-attr]
        )
        for part in parsed.iter_parts()
    }


def serve(
    telegram: Telegram, model: Model, port: int, tls: ssl.SSLContext | None
) -> None:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _say(self, status: int, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _answer(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            path = urlsplit(self.path).path.split("/")[1:]
            if tls is None:
                self._probe(path, body)
            elif path == ["v1", "chat", "completions"]:
                self._say(200, json.dumps(model.answer(body)).encode())
            elif path[0] == "file":
                found = telegram.files.get(path[-1])
                self._say(200 if found is not None else 404, found or b"")
            else:
                fields = _fields(self.headers.get("Content-Type") or "", body)
                try:
                    given = {"ok": True, "result": telegram.answer(path[-1], fields)}
                    self._say(200, json.dumps(given).encode())
                except RefusedError as error:
                    given = {"ok": False, "error_code": error.code}
                    given["description"] = error.said
                    self._say(error.code, json.dumps(given).encode())
                except KeyError:
                    said = "Bad Request: wrong file_id or the file is unavailable"
                    given = {"ok": False, "error_code": 400, "description": said}
                    self._say(400, json.dumps(given).encode())

        def _probe(self, path: list[str], body: bytes) -> None:
            if path[0] == "came":
                telegram.came(json.loads(body))
            elif path[0] == "press":
                telegram.press(**json.loads(body))
            elif path[0] == "refuse":
                telegram.refused = json.loads(body)
            elif path[0] == "file":
                telegram.files[path[1]] = body
            given = model.asked if path[0] == "asked" else telegram.sent
            self._say(200, json.dumps(given).encode())

        do_GET = do_POST = do_PUT = _answer  # noqa: N815

        def log_message(self, format: str, *args: object) -> None:
            """Nothing: the probe asks what was sent."""

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)  # noqa: S104
    if tls is not None:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def main(certificate: str, key: str) -> None:
    telegram = Telegram()
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(certificate, key)
    model = Model()
    serve(telegram, model, 443, tls)
    serve(telegram, model, 8080, None)
    threading.Event().wait()


if __name__ == "__main__":
    main(*sys.argv[1:])
