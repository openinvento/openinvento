"""A webhook receiver for the tests: a small server on this machine that records what it gets.

The driver refuses addresses of the server itself, so the tests give a printer an address in a private
network and send() leads the connection for that address to the receiver. What address the driver
asked for is recorded, so a test can tell that it connected to the checked one.
"""

import socket
import threading
import time
from contextlib import contextmanager
from unittest import mock

# An address in a private network, where printers and Home Assistant usually are.
PRINTER_ADDRESS = "10.20.30.40"
ANSWER_OK = b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"


class Request:
    def __init__(self, raw):
        head, _, self.body = raw.partition(b"\r\n\r\n")
        lines = head.decode("iso-8859-1").split("\r\n")
        self.method, self.path, _ = lines[0].split(" ", 2)
        self.headers = {name.lower(): value.strip() for name, _, value in (line.partition(":") for line in lines[1:])}


class Receiver:
    """Answers each request with the next of its answers (bytes, or a function that gets the socket)."""

    def __init__(self, *answers, wrap=None):
        self.answers = list(answers)
        self.requests = []
        # The addresses the driver connected to.
        self.connected_to = []
        self._wrap = wrap
        self._server = socket.create_server(("127.0.0.1", 0))
        # accept() with a time limit: closing the socket from another thread doesn't end a waiting accept() everywhere.
        self._server.settimeout(0.1)
        self._closed = threading.Event()
        self.port = self._server.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        while not self._closed.is_set():
            try:
                connection, _ = self._server.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            threading.Thread(target=self._handle, args=(connection,), daemon=True).start()

    def _handle(self, connection):
        try:
            with connection:
                connection.settimeout(5)
                if self._wrap:
                    connection = self._wrap(connection)
                raw = b""
                while b"\r\n\r\n" not in raw:
                    chunk = connection.recv(65536)
                    if not chunk:
                        return
                    raw += chunk
                request = Request(raw)
                while len(request.body) < int(request.headers.get("content-length", 0)):
                    chunk = connection.recv(65536)
                    if not chunk:
                        return
                    request.body += chunk
                self.requests.append(request)
                answer = self.answers.pop(0) if self.answers else ANSWER_OK
                if callable(answer):
                    answer(connection)
                else:
                    connection.sendall(answer)
        except OSError:
            # The driver hung up, which is what some tests are about.
            pass

    def close(self):
        self._closed.set()
        self._thread.join()
        self._server.close()

    @contextmanager
    def reachable(self):
        """While this runs, a connection to any address goes to the receiver."""
        def lead_here(address, timeout=None, **kwargs):
            self.connected_to.append(address)
            # Not create_connection(): it looks its address up, and tests replace that lookup.
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(timeout)
            sock.connect(("127.0.0.1", self.port))
            return sock

        with mock.patch("socket.create_connection", side_effect=lead_here):
            yield self


def status(code, *, headers=b""):
    return b"HTTP/1.1 %d Whatever\r\n%sContent-Length: 0\r\nConnection: close\r\n\r\n" % (code, headers)


def silent(seconds):
    """An answer that doesn't come for a while."""
    return lambda connection: time.sleep(seconds)


def trickle(connection):
    """An answer that comes one byte at a time and never ends its first line."""
    for _ in range(200):
        connection.sendall(b"H")
        time.sleep(0.05)
