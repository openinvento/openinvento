"""The webhook driver: one POST per label, with the rendered PNG as a data URI.

The server calls an address that somebody typed in, so this module is strict about where it connects
and about what it takes from the other side:

- the host is looked up once per job, every address it has is checked (addresses.py), and the
  connections go to exactly these addresses;
- a redirect is never followed;
- of the answer only the status line is read, and nothing of it is kept but the status code;
- every step has a time limit and the job as a whole has a deadline;
- no proxy from the environment is used.

Only the standard library is used for the request, so each of these points is in the code below.
"""

import base64
import hashlib
import hmac
import json
import re
import socket
import ssl
import time
from dataclasses import dataclass
from functools import cache
from urllib.parse import SplitResult, urlsplit

from cryptography.fernet import InvalidToken

from inventory.labels import MEDIA, png

from .addresses import resolve
from .problems import (
    INVALID_ANSWER,
    INVALID_URL,
    REDIRECT,
    STATUS,
    TIMEOUT,
    TLS,
    UNKNOWN_HOST,
    UNREACHABLE,
    Problem,
)

# Seconds to look the host up and to connect, seconds for one label, and seconds for a whole job.
CONNECT_TIMEOUT = 5
LABEL_TIMEOUT = 10
JOB_TIMEOUT = 60
MAX_URL_LENGTH = 500
# The version of the JSON below. A change that could break a receiver gets a new number.
PAYLOAD_VERSION = 1
SIGNATURE_HEADER = "X-OpenInvento-Signature"
USER_AGENT = "OpenInvento-Label-Webhook/1"

# All that is read of an answer: its first line, up to this many bytes.
_MAX_STATUS_BYTES = 1024
_STATUS_LINE = re.compile(rb"HTTP/1\.[01] (\d{3})[ \r\n]")
# Anything but visible ASCII: no spaces or line breaks, and other characters have to be typed encoded
# (%C3%A4, xn--...), so the request below is written exactly as the URL was entered.
_FORBIDDEN_IN_URL = re.compile(r"[^\x21-\x7e]")


@dataclass(frozen=True)
class Target:
    """Where the labels of a job go: the URL and the checked addresses of its host."""

    url: SplitResult
    addresses: tuple[str, ...]

    @property
    def https(self):
        return self.url.scheme == "https"

    @property
    def port(self):
        return self.url.port or (443 if self.https else 80)

    @property
    def path(self):
        return (self.url.path or "/") + (f"?{self.url.query}" if self.url.query else "")


@dataclass(frozen=True)
class Result:
    """What happened to a job: how many of its labels the receiver took, and why it stopped if it did."""

    sent: int
    total: int
    problem: Problem | None = None

    def as_dict(self):
        return {"sent": self.sent, "total": self.total, "problem": self.problem.as_dict() if self.problem else None}


def parse_url(url):
    """The URL of a webhook, checked for its form. Raises Problem(INVALID_URL)."""
    if not isinstance(url, str) or not url or len(url) > MAX_URL_LENGTH or _FORBIDDEN_IN_URL.search(url):
        raise Problem(INVALID_URL)
    try:
        parts = urlsplit(url)
        # Reading the port checks it.
        usable = bool(parts.hostname) and parts.port != 0
    except ValueError:
        raise Problem(INVALID_URL) from None
    if (
        not usable
        or parts.scheme not in ("http", "https")
        # A name and a password in a URL end up in logs, and a fragment is never sent.
        or parts.username is not None
        or parts.password is not None
        or parts.fragment
        or "%" in parts.hostname
    ):
        raise Problem(INVALID_URL)
    return parts


def check_url(url):
    """Refuse a URL when a printer is saved, so a refused address shows up there and not at the first print.

    The check that counts is the one before each job: what a name leads to can change. A name that
    can't be looked up now is accepted, because the receiver may not be there yet.
    """
    parts = parse_url(url)
    try:
        resolve(parts.hostname, parts.port, https=parts.scheme == "https", timeout=CONNECT_TIMEOUT)
    except Problem as problem:
        if problem.code != UNKNOWN_HOST:
            raise


def open_target(url, deadline):
    """The target of a job: looks the host up once and checks its addresses. Raises Problem."""
    parts = parse_url(url)
    timeout = min(CONNECT_TIMEOUT, deadline - time.monotonic())
    if timeout <= 0:
        raise Problem(TIMEOUT)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    return Target(parts, resolve(parts.hostname, port, https=parts.scheme == "https", timeout=timeout))


@cache
def _tls_context():
    """Verifies the certificate and the host name. Made once, because it loads the trusted certificates."""
    return ssl.create_default_context()


def _tls_context_for(verify_ssl):
    if verify_ssl:
        return _tls_context()
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


def _connect(target, deadline):
    """A connection to one of the checked addresses, never to the name."""
    for address in target.addresses:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Problem(TIMEOUT)
        try:
            return socket.create_connection((address, target.port), timeout=min(CONNECT_TIMEOUT, remaining))
        except OSError:
            continue
    raise Problem(UNREACHABLE)


def _limit(sock, deadline):
    """Let the next step on the socket take no longer than the deadline allows."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise Problem(TIMEOUT)
    sock.settimeout(remaining)


def _read_status(sock, deadline):
    """The status code of the answer. Reads its first line and nothing else."""
    data = b""
    while b"\n" not in data and len(data) < _MAX_STATUS_BYTES:
        # Before each read, so an answer that trickles in byte by byte still ends at the deadline.
        _limit(sock, deadline)
        chunk = sock.recv(_MAX_STATUS_BYTES - len(data))
        if not chunk:
            break
        data += chunk
    match = _STATUS_LINE.match(data)
    if not match:
        raise Problem(INVALID_ANSWER)
    return int(match.group(1))


def signature(secret, body):
    """The value of the signature header: an HMAC of the body, so the receiver can tell who sent it."""
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def post(target, body, secret, deadline, verify_ssl=True):
    """Send one body to the target. Returns if the receiver answered with 2xx, raises Problem otherwise."""
    headers = {
        # As typed, with the port and with the brackets of an IPv6 address.
        "Host": target.url.netloc,
        "Content-Type": "application/json",
        "Content-Length": str(len(body)),
        "User-Agent": USER_AGENT,
        "Connection": "close",
    }
    if secret:
        headers[SIGNATURE_HEADER] = signature(secret, body)
    # parse_url() left nothing but visible ASCII in the URL, so no line of the request can be split.
    head = f"POST {target.path} HTTP/1.1\r\n" + "".join(f"{name}: {value}\r\n" for name, value in headers.items()) + "\r\n"
    sock = _connect(target, deadline)
    try:
        _limit(sock, deadline)
        if target.https:
            # The certificate has to be valid for the name, though the connection went to its address.
            sock = _tls_context_for(verify_ssl).wrap_socket(sock, server_hostname=target.url.hostname)
        # In one piece, so the time limit set here holds for the whole request.
        _limit(sock, deadline)
        sock.sendall(head.encode("ascii") + body)
        status = _read_status(sock, deadline)
    except TimeoutError:
        raise Problem(TIMEOUT) from None
    except ssl.SSLError:
        raise Problem(TLS) from None
    except OSError:
        raise Problem(UNREACHABLE) from None
    finally:
        sock.close()
    if 300 <= status < 400:
        raise Problem(REDIRECT, status)
    if not 200 <= status < 300:
        raise Problem(STATUS, status)


def label_payload(printer, job, position, total, content, label, layout, *, entry=None):
    """The JSON for one label. Without an entry it is a test label."""
    return {
        "version": PAYLOAD_VERSION,
        "test": entry is None,
        # The same for all labels of one print request, with the place of this label in it.
        "job": str(job),
        "position": position,
        "total": total,
        "printer": printer.name,
        # Usable as an image as it is. One pixel is one dot of the printer.
        "image": "data:image/png;base64," + base64.b64encode(png(label, printer.media)).decode("ascii"),
        "image_width": label.image.width,
        "image_height": label.image.height,
        "dpi": MEDIA[printer.media].dpi,
        "media": printer.media,
        "layout": layout,
        # What the label shows next to the QR code, and what the QR code holds.
        "code": content.identifier,
        "qr_value": content.value,
        "entry": str(entry.uuid) if entry else None,
        "identifier": entry.identifier if entry else "",
        "name": entry.name if entry else "",
    }


def send_labels(printer, payloads):
    """Send the labels of a job one by one. Stops at the first one the receiver doesn't take."""
    deadline = time.monotonic() + JOB_TIMEOUT
    sent = 0
    try:
        try:
            url, secret, verify_ssl = printer.url, printer.secret, printer.verify_ssl
        except InvalidToken:
            # Stored with another SECRET_KEY: the printer has to be set up again.
            raise Problem(INVALID_URL) from None
        target = open_target(url, deadline)
        for payload in payloads:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            post(target, body, secret, min(deadline, time.monotonic() + LABEL_TIMEOUT), verify_ssl)
            sent += 1
    except Problem as problem:
        return Result(sent, len(payloads), problem)
    return Result(sent, len(payloads))
