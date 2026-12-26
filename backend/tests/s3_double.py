"""A stand-in of the storage: it answers as it is told and keeps what it was
asked. The real one is in ``probes/test_storage.py``; here it is made to fail."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@dataclass
class Double:
    """``answers`` -- (status, S3's code) by turn, the last one kept on."""

    answers: list[tuple[int, str]] = field(default_factory=lambda: [(200, "")])
    puts: list[tuple[int, str]] = field(default_factory=list)
    """Answers to PUT alone, if there are any, in the same way."""
    bad: set[str] = field(default_factory=set)
    """Paths of the files that are neither given nor deleted."""
    asked: list[tuple[str, str]] = field(default_factory=list)
    bodies: list[bytes] = field(default_factory=list)
    types: list[str | None] = field(default_factory=list)
    there: dict[str, bytes] = field(default_factory=dict)
    """What was put and not deleted, by its path."""
    looks: bool = False
    """HEAD of a file is answered by what is ``there``."""
    writes: threading.Event = field(default_factory=threading.Event)
    """Cleared, it holds every PUT that has come whole, before it is kept."""
    cut: int | None = None
    """After so many bytes of an answer the connection breaks."""
    url: str = ""

    def turn(self, method: str = "", path: str = "") -> tuple[int, str]:
        if path in self.bad and method in ("GET", "DELETE"):
            return 503, "SlowDown"
        given = self.puts if method == "PUT" and self.puts else self.answers
        return given.pop(0) if len(given) > 1 else given[0]


@contextmanager
def s3_double() -> Iterator[Double]:
    double = Double()
    double.writes.set()

    class Handler(BaseHTTPRequestHandler):
        # The client waits for "100 Continue" before it sends a body.
        protocol_version = "HTTP/1.1"

        def _body(self) -> bytes:
            if self.headers.get("Transfer-Encoding") != "chunked":
                return self.rfile.read(int(self.headers.get("Content-Length") or 0))
            body = b""
            while size := int(self.rfile.readline(), 16):
                body += self.rfile.read(size)
                self.rfile.readline()
            self.rfile.readline()
            return body

        def _answer(self) -> None:
            # A signed link has its signature behind the path.
            self.path = self.path.partition("?X-Amz-")[0]
            sent = self._body()
            double.bodies.append(sent)
            double.types.append(self.headers.get("Content-Type"))
            double.asked.append((self.command, self.path))
            status, code = double.turn(self.command, self.path)
            body: bytes | None = None
            if self.command == "PUT":
                double.writes.wait(20)
                if status == 200:
                    double.there[self.path] = sent
            elif self.command == "DELETE" and status == 200:
                double.there.pop(self.path, None)
            elif self.command == "HEAD" and double.looks and status == 200:
                if self.path.count("/") > 2 and self.path not in double.there:
                    status, code = 404, "NoSuchKey"
            elif self.command == "GET" and (status, code) == (200, ""):
                body = double.there.get(self.path)
                if body is None:
                    status, code = 404, "NoSuchKey"
            if code:
                body = f"<Error><Code>{code}</Code></Error>".encode()
            body = body or b""
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body[: double.cut])
            if double.cut is not None:
                self.close_connection = True

        do_GET = do_HEAD = do_PUT = do_DELETE = _answer  # noqa: N815

        def log_message(self, format: str, *args: object) -> None:
            """Nothing: the test reads ``asked``."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    double.url = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield double
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
