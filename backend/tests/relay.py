"""A Redis that falls and rises on one address, for the tests.

The relay holds its port from start to end, so no other process can take it.
While it is ``down`` it breaks every connection, the open ones too; while it is
``up`` it passes the bytes to the real Redis and back.
"""

import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import urlsplit

CHUNK = 65536


class Relay:
    """One listening socket in front of the Redis at ``url``."""

    def __init__(self, url: str) -> None:
        parts = urlsplit(url)
        self._target = (parts.hostname or "127.0.0.1", parts.port or 6379)
        self._listener = socket.create_server(("127.0.0.1", 0))
        self._lock = threading.Lock()
        self._up = False
        self._open: set[socket.socket] = set()
        port: int = self._listener.getsockname()[1]
        self.url = f"redis://127.0.0.1:{port}{parts.path}"

    def up(self) -> None:
        with self._lock:
            self._up = True

    def down(self) -> None:
        with self._lock:
            self._up = False
            for each in self._open:
                _break(each)
            self._open.clear()

    def serve(self) -> None:
        """Take connections until the listener is closed."""
        while True:
            try:
                client, _ = self._listener.accept()
            except OSError:  # closed: the test is over
                return
            with self._lock:
                if not self._up:
                    client.close()
                    continue
                server = socket.create_connection(self._target)
                self._open |= {client, server}
            for source, sink in ((client, server), (server, client)):
                threading.Thread(target=_pump, args=(source, sink), daemon=True).start()

    def close(self) -> None:
        self.down()
        _break(self._listener)


def _break(end: socket.socket) -> None:
    """Wake whoever waits on ``end`` and close it."""
    try:
        end.shutdown(socket.SHUT_RDWR)
    except OSError:  # the other side was the first to close
        end.close()
        return
    end.close()


def _pump(source: socket.socket, sink: socket.socket) -> None:
    """Bytes of ``source`` to ``sink`` until either end is closed."""
    try:
        while data := source.recv(CHUNK):
            sink.sendall(data)
    except OSError:  # an end broken by ``down``
        return


@contextmanager
def relay_to(url: str) -> Iterator[Relay]:
    """A relay that starts ``down``."""
    relay = Relay(url)
    thread = threading.Thread(target=relay.serve, daemon=True)
    thread.start()
    try:
        yield relay
    finally:
        relay.close()
        thread.join(timeout=5)
