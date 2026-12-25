"""A stand-in of Telegram for comms itself: what of the Bot API it asks, by the pages of
core.telegram.org/bots/api. It runs in a container under the name ``api.telegram.org``
with a certificate of the run; comms is told to trust it and is not changed.

Under another name it is a language model as well, in the form of OpenAI
(``POST /v1/chat/completions``): it says six words, others each time.

    python telegram.py <certificate> <key>

:443 is Telegram, and the model. :8080 is the probe's own side: ``POST /came`` -- a
message of a person, as Telegram has it; ``PUT /file/<id>`` -- the body of a file;
``GET /sent`` -- all the bot sent, in order; ``GET /asked`` -- all the model was asked,
with what it said.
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


class Telegram:
    def __init__(self) -> None:
        self.changed = threading.Condition()
        self.updates: list[dict[str, object]] = []
        self.files: dict[str, bytes] = {}
        self.sent: list[dict[str, str]] = []

    def came(self, message: dict[str, object]) -> None:
        with self.changed:
            number = len(self.updates) + 1
            chat = {"id": message.pop("who"), "type": "private"}
            whole = {
                "message_id": number,
                "date": int(time.time()),
                "chat": chat,
                "from": {
                    "id": chat["id"],
                    "is_bot": False,
                    "first_name": message.pop("name", "Invented"),
                },
                **message,
            }
            self.updates.append({"update_id": number, "message": whole})
            self.changed.notify_all()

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
        if method == "sendMessage":
            self.sent.append(asked)
            return {
                "message_id": 10_000 + len(self.sent),
                "date": int(time.time()),
                "chat": {"id": int(asked["chat_id"]), "type": "private"},
                "text": asked["text"],
            }
        return True


def _fields(kind: str, body: bytes) -> dict[str, str]:
    """The parameters of a call, in whichever of the forms Telegram takes."""
    if kind.startswith("application/json"):
        return {key: str(value) for key, value in json.loads(body or b"{}").items()}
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
                except KeyError:
                    said = "Bad Request: wrong file_id or the file is unavailable"
                    given = {"ok": False, "error_code": 400, "description": said}
                    self._say(400, json.dumps(given).encode())

        def _probe(self, path: list[str], body: bytes) -> None:
            if path[0] == "came":
                telegram.came(json.loads(body))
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
