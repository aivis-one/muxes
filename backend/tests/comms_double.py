"""A stand-in of comms' sign-in, by ``deploy/contract/openapi.json`` of comms
``v4.6.1``: a server of its own, so the product has nothing in it for the tests --
it is given an address, as on a server.

    python comms_double.py <port>      the same for the probes, in a container

It keeps attempts as comms does: a ``state`` is good once. Telegram's ``code`` is
who came, ``<id>.<name>``, or ``<id>`` alone for a person without a name; the bot
gets its right unless ``bot_access`` is off. ``answers`` puts another answer in
place of a call's own.
"""

import json
import secrets
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PREFIX = "/api/v1/login/"


def refusal(said: str) -> str:
    return json.dumps({"error": {"class": said, "message": "of this double"}})


@dataclass
class Double:
    """``asked`` -- every call in turn: its name, its body, its token."""

    answers: dict[str, tuple[int, str]] = field(default_factory=dict)
    asked: list[tuple[str, dict[str, object], str | None]] = field(default_factory=list)
    open: dict[str, bool] = field(default_factory=dict)
    bot_access: bool = True
    slow_s: float = 0
    url: str = ""

    def calls(self, name: str) -> int:
        return sum(1 for called, _, _ in self.asked if called == name)

    def answer(self, call: str, body: dict[str, object]) -> tuple[int, str]:
        if call in self.answers:
            return self.answers[call]
        if call == "start":
            state = secrets.token_urlsafe(32)
            self.open[state] = True
            return 200, json.dumps(
                {
                    "state": state,
                    "authorize_url": f"https://telegram.example.test/auth?state={state}",
                    "expires_at": "2026-12-24T10:10:00.482913+00:00",
                }
            )
        state = str(body["state"])
        if state not in self.open:
            return 404, refusal("login_unknown")
        if not self.open[state]:
            return 409, refusal("login_replayed")
        self.open[state] = False
        number, _, name = str(body["code"]).partition(".")
        return 200, json.dumps(
            {
                "provider": "telegram",
                "subject": number,
                "verified_at": "2026-12-24T10:03:12.654321+00:00",
                "telegram": {
                    "id": int(number),
                    "first_name": name or None,
                    "last_name": None,
                    "username": None,
                    "photo_url": None,
                    "bot_access_granted": self.bot_access,
                },
            }
        )


def server(double: Double, address: tuple[str, int]) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            size = int(self.headers.get("Content-Length") or 0)
            body: dict[str, object] = json.loads(self.rfile.read(size))
            call = self.path.removeprefix(PREFIX)
            double.asked.append((call, body, self.headers.get("Authorization")))
            time.sleep(double.slow_s)
            status, text = double.answer(call, body)
            if double.slow_s:  # the caller is gone
                return
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            if status in range(300, 400):  # to itself: who follows, asks again
                self.send_header("Location", self.path)
            self.end_headers()
            self.wfile.write(text.encode())

        def log_message(self, format: str, *args: object) -> None:
            """Nothing: the test reads ``asked``."""

    return ThreadingHTTPServer(address, Handler)


@contextmanager
def comms_double() -> Iterator[Double]:
    double = Double()
    running = server(double, ("127.0.0.1", 0))
    double.url = f"http://127.0.0.1:{running.server_address[1]}"
    thread = threading.Thread(target=running.serve_forever, daemon=True)
    thread.start()
    try:
        yield double
    finally:
        running.shutdown()
        running.server_close()
        thread.join(timeout=5)


if __name__ == "__main__":
    server(Double(), ("0.0.0.0", int(sys.argv[1]))).serve_forever()  # noqa: S104
