import base64
import datetime
import hashlib
import hmac
import ipaddress
import json
import os
import socket
import ssl
import tempfile
import time
from io import BytesIO
from types import SimpleNamespace
from unittest import mock

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from django.test import SimpleTestCase
from PIL import Image

from inventory.labels import LabelContent, render_label
from test_support import EMPTY_VALUE, SPECIAL_CLIENT_VALUE

from .. import webhook
from ..problems import (
    ADDRESS_REFUSED,
    HTTPS_REQUIRED,
    INVALID_ANSWER,
    INVALID_URL,
    REDIRECT,
    STATUS,
    TIMEOUT,
    TLS,
    UNREACHABLE,
    Problem,
)
from .receiver import PRINTER_ADDRESS, Receiver, silent, status, trickle
from .tests_addresses import answers

MEDIA = "tze-12-360"


def printer(url, secret=EMPTY_VALUE, verify_ssl=True):
    return SimpleNamespace(name="Workshop", media=MEDIA, url=url, secret=secret, verify_ssl=verify_ssl)


def payloads(count=1):
    content = LabelContent("HTTPS://GO2X.DE/I/G65JJKSX", "G65J-JKSX", label_code=True)
    label = render_label(content, "narrow", MEDIA)
    entry = SimpleNamespace(uuid="6f1f7c7e-58f9-4f2e-b7de-0d0a4c6b6a01", identifier="DRILL", name="Bohrmaschine Ä")
    return [
        webhook.label_payload(printer(""), "job-1", position, count, content, label, "narrow", entry=entry)
        for position in range(1, count + 1)
    ]


def certificate(name):
    """A self-signed certificate for a host name, as PEM bytes: certificate and key."""
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    return (
        cert.public_bytes(serialization.Encoding.PEM),
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
    )


class WebhookTestCase(SimpleTestCase):
    def receiver(self, *answers, **kwargs):
        receiver = Receiver(*answers, **kwargs)
        self.addCleanup(receiver.close)
        return receiver

    def send(self, receiver, count=1, *, url=None, secret=EMPTY_VALUE, verify_ssl=True):
        with receiver.reachable():
            return webhook.send_labels(
                printer(url or f"http://{PRINTER_ADDRESS}:8123/api/webhook/abc?x=1", secret, verify_ssl),
                payloads(count),
            )

    def assert_problem(self, result, code, status_code=None, sent=0):
        self.assertIsNotNone(result.problem, result)
        self.assertEqual((result.problem.code, result.problem.status, result.sent), (code, status_code, sent))


class SendTests(WebhookTestCase):
    def test_posts_json_with_the_label_as_a_data_uri(self):
        receiver = self.receiver()
        result = self.send(receiver)

        self.assertEqual(result.as_dict(), {"sent": 1, "total": 1, "problem": None})
        [request] = receiver.requests
        self.assertEqual((request.method, request.path), ("POST", "/api/webhook/abc?x=1"))
        self.assertEqual(request.headers["host"], f"{PRINTER_ADDRESS}:8123")
        self.assertEqual(request.headers["content-type"], "application/json")
        self.assertNotIn(webhook.SIGNATURE_HEADER.lower(), request.headers)
        data = json.loads(request.body)
        self.assertEqual(
            {key: data[key] for key in ("version", "test", "job", "position", "total", "printer", "media", "layout", "dpi")},
            {"version": 1, "test": False, "job": "job-1", "position": 1, "total": 1, "printer": "Workshop", "media": MEDIA, "layout": "narrow", "dpi": 360},
        )
        self.assertEqual((data["code"], data["qr_value"]), ("G65J-JKSX", "HTTPS://GO2X.DE/I/G65JJKSX"))
        self.assertEqual((data["identifier"], data["name"]), ("DRILL", "Bohrmaschine Ä"))
        prefix = "data:image/png;base64,"
        self.assertTrue(data["image"].startswith(prefix))
        image = Image.open(BytesIO(base64.b64decode(data["image"][len(prefix):])))
        self.assertEqual((image.format, image.mode), ("PNG", "1"))
        self.assertEqual(image.size, (data["image_width"], data["image_height"]))
        # The printable dots of 12 mm tape.
        self.assertEqual(image.height, 150)

    def test_signs_the_body_when_the_printer_has_a_secret(self):
        receiver = self.receiver()
        self.send(receiver, secret=SPECIAL_CLIENT_VALUE)

        [request] = receiver.requests
        expected = hmac.new(SPECIAL_CLIENT_VALUE.encode(), request.body, hashlib.sha256).hexdigest()
        self.assertEqual(request.headers[webhook.SIGNATURE_HEADER.lower()], f"sha256={expected}")

    def test_any_2xx_is_success(self):
        result = self.send(self.receiver(status(204), status(202)), 2)
        self.assertEqual((result.sent, result.problem), (2, None))

    def test_a_redirect_is_not_followed(self):
        receiver = self.receiver(status(302, headers=b"Location: http://127.0.0.1/admin\r\n"))
        result = self.send(receiver, 2)

        self.assert_problem(result, REDIRECT, 302)
        self.assertEqual(len(receiver.requests), 1)

    def test_stops_at_the_first_label_that_fails(self):
        receiver = self.receiver(status(200), status(500), status(200))
        result = self.send(receiver, 3)

        self.assert_problem(result, STATUS, 500, sent=1)
        self.assertEqual(result.total, 3)
        self.assertEqual([json.loads(request.body)["position"] for request in receiver.requests], [1, 2])

    def test_an_answer_that_is_no_http(self):
        self.assert_problem(self.send(self.receiver(b"SSH-2.0-OpenSSH_9.6\r\n")), INVALID_ANSWER)
        self.assert_problem(self.send(self.receiver(b"")), INVALID_ANSWER)

    def test_reads_no_more_than_the_first_line(self):
        # A first line without an end: reading stops after 1 kB.
        self.assert_problem(self.send(self.receiver(b"HTTP/1.1 " + b"9" * 100_000)), INVALID_ANSWER)
        # A long answer after a good first line is not read.
        big = self.receiver(b"HTTP/1.1 200 OK\r\n\r\n" + b"x" * 5_000_000)
        started = time.monotonic()
        self.assertIsNone(self.send(big).problem)
        self.assertLess(time.monotonic() - started, 2)

    def test_no_answer_ends_at_the_time_limit(self):
        with mock.patch.object(webhook, "LABEL_TIMEOUT", 0.3):
            started = time.monotonic()
            result = self.send(self.receiver(silent(3)))
        self.assert_problem(result, TIMEOUT)
        self.assertLess(time.monotonic() - started, 2)

    def test_an_answer_that_trickles_ends_at_the_time_limit(self):
        with mock.patch.object(webhook, "LABEL_TIMEOUT", 0.3):
            started = time.monotonic()
            result = self.send(self.receiver(trickle))
        self.assert_problem(result, TIMEOUT)
        self.assertLess(time.monotonic() - started, 2)

    def test_the_job_has_a_deadline(self):
        slow = [lambda connection: (time.sleep(0.2), connection.sendall(status(200)))] * 10
        with mock.patch.object(webhook, "JOB_TIMEOUT", 0.5):
            started = time.monotonic()
            result = self.send(self.receiver(*slow), 10)
        self.assertEqual(result.problem.code, TIMEOUT)
        self.assertIn(result.sent, (1, 2))
        self.assertLess(time.monotonic() - started, 2)

    def test_nobody_listening(self):
        with socket.create_server(("127.0.0.1", 0)) as free:
            port = free.getsockname()[1]
        connect = socket.create_connection
        with mock.patch("socket.create_connection", side_effect=lambda address, **kwargs: connect(("127.0.0.1", port), **kwargs)):
            result = webhook.send_labels(printer(f"http://{PRINTER_ADDRESS}/hook"), payloads())
        self.assert_problem(result, UNREACHABLE)

    def test_a_proxy_from_the_environment_is_not_used(self):
        receiver = self.receiver()
        with mock.patch.dict(os.environ, {"HTTP_PROXY": "http://192.168.99.99:3128", "http_proxy": "http://192.168.99.99:3128"}):
            self.assertIsNone(self.send(receiver).problem)
        self.assertEqual(receiver.connected_to, [(PRINTER_ADDRESS, 8123)])


class TargetTests(WebhookTestCase):
    def test_connects_to_the_checked_address_and_looks_the_name_up_once(self):
        receiver = self.receiver()
        with mock.patch("socket.getaddrinfo", return_value=answers(PRINTER_ADDRESS)) as lookup:
            result = self.send(receiver, 3, url="http://homeassistant.example:8123/api/webhook/abc")

        self.assertEqual(result.sent, 3)
        self.assertEqual(lookup.call_count, 1)
        # Never the name: a second lookup could give another address.
        self.assertEqual(receiver.connected_to, [(PRINTER_ADDRESS, 8123)] * 3)
        self.assertEqual(receiver.requests[0].headers["host"], "homeassistant.example:8123")

    def test_the_server_itself_is_refused_without_a_connection(self):
        receiver = self.receiver()
        for url in (f"http://127.0.0.1:{receiver.port}/", f"http://localhost:{receiver.port}/", f"http://[::1]:{receiver.port}/", "http://169.254.169.254/latest/meta-data/"):
            with self.subTest(url=url), mock.patch("socket.create_connection") as connect:
                result = webhook.send_labels(printer(url), payloads())
                self.assert_problem(result, ADDRESS_REFUSED)
                connect.assert_not_called()
        self.assertEqual(receiver.requests, [])

    def test_a_name_that_leads_to_the_server_itself_is_refused(self):
        with mock.patch("socket.getaddrinfo", return_value=answers("127.0.0.1")), mock.patch("socket.create_connection") as connect:
            result = webhook.send_labels(printer("https://rebind.example/hook"), payloads())
        self.assert_problem(result, ADDRESS_REFUSED)
        connect.assert_not_called()

    def test_a_public_address_needs_https(self):
        with mock.patch("socket.create_connection") as connect:
            result = webhook.send_labels(printer("http://1.1.1.1/hook"), payloads())
        self.assert_problem(result, HTTPS_REQUIRED)
        connect.assert_not_called()

    def test_urls_that_are_not_accepted(self):
        urls = (
            "", None, 5, "printer.example/hook", "ftp://10.0.0.5/hook", "file:///etc/passwd", "http:///hook",
            "http://user:secret@10.0.0.5/hook", "http://user@10.0.0.5/hook", "http://10.0.0.5/hook#part",
            "http://10.0.0.5:99999/hook", "http://10.0.0.5:0/hook", "http://10.0.0.5:x/hook", "http://[fe80::1%25eth0]/hook",
            "http://10.0.0.5/a b", "http://10.0.0.5/hook\r\nX-Injected: 1", "http://10.0.0.5/" + "a" * 500,
            # Other characters are typed encoded, so the request line and the Host header stay ASCII.
            "http://10.0.0.5/etiketten/b\u00fcro", "http://dr\u00fccker.example/hook", "http://10.0.0.5/hook\u2028",
        )
        for url in urls:
            with self.subTest(url=url):
                with self.assertRaises(Problem) as raised:
                    webhook.parse_url(url)
                self.assertEqual(raised.exception.code, INVALID_URL)

    def test_encoded_characters_are_sent_as_typed(self):
        receiver = self.receiver()
        result = self.send(receiver, url=f"http://{PRINTER_ADDRESS}/etiketten/b%C3%BCro?printer=b1")
        self.assertIsNone(result.problem)
        self.assertEqual(receiver.requests[0].path, "/etiketten/b%C3%BCro?printer=b1")

    def test_check_url_refuses_what_a_job_would_refuse(self):
        with mock.patch("socket.getaddrinfo") as lookup:
            webhook.check_url("http://192.168.1.10:8123/api/webhook/abc")
            webhook.check_url("https://[2606:4700:4700::1111]/hook")
            for url, code in (("http://127.0.0.1/hook", ADDRESS_REFUSED), ("http://[::ffff:169.254.169.254]/", ADDRESS_REFUSED), ("http://1.1.1.1/hook", HTTPS_REQUIRED)):
                with self.assertRaises(Problem) as raised:
                    webhook.check_url(url)
                self.assertEqual(raised.exception.code, code)
        lookup.assert_not_called()

    def test_check_url_looks_a_name_up(self):
        with mock.patch("socket.getaddrinfo", return_value=answers("192.168.1.10")):
            webhook.check_url("http://homeassistant.example:8123/api/webhook/abc")
        with mock.patch("socket.getaddrinfo", return_value=answers("127.0.0.1")):
            with self.assertRaises(Problem) as raised:
                webhook.check_url("http://localhost:8000/api/")
            self.assertEqual(raised.exception.code, ADDRESS_REFUSED)
        # The receiver may not be there yet: the job checks again.
        with mock.patch("socket.getaddrinfo", side_effect=socket.gaierror):
            webhook.check_url("http://not-yet.example/hook")


class HttpsTests(WebhookTestCase):
    def setUp(self):
        cert, key = certificate("printer.example")
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cert_file = os.path.join(directory.name, "cert.pem")
        with open(self.cert_file, "wb") as file:
            file.write(cert + key)
        server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server.load_cert_chain(self.cert_file)
        self.wrap = lambda connection: server.wrap_socket(connection, server_side=True)

    def send_https(self, receiver, host, *, trusted):
        context = ssl.create_default_context(cafile=self.cert_file) if trusted else ssl.create_default_context()
        with mock.patch.object(webhook, "_tls_context", return_value=context), mock.patch("socket.getaddrinfo", return_value=answers("1.1.1.1")):
            return self.send(receiver, url=f"https://{host}/hook")

    def test_sends_over_https_to_the_checked_address(self):
        receiver = self.receiver(wrap=self.wrap)
        result = self.send_https(receiver, "printer.example", trusted=True)

        self.assertIsNone(result.problem)
        self.assertEqual(receiver.connected_to, [("1.1.1.1", 443)])
        self.assertEqual(receiver.requests[0].headers["host"], "printer.example")

    def test_a_certificate_that_is_not_trusted_is_refused(self):
        receiver = self.receiver(wrap=self.wrap)
        self.assert_problem(self.send_https(receiver, "printer.example", trusted=False), TLS)
        self.assertEqual(receiver.requests, [])

    def test_ssl_validation_can_be_disabled_for_a_webhook(self):
        receiver = self.receiver(wrap=self.wrap)
        with mock.patch("socket.getaddrinfo", return_value=answers("1.1.1.1")):
            result = self.send(receiver, url="https://printer.example/hook", verify_ssl=False)

        self.assertEqual((result.sent, result.problem), (1, None))
        self.assertEqual(receiver.requests[0].path, "/hook")

    def test_disabling_ssl_validation_allows_a_self_signed_certificate_for_any_host(self):
        receiver = self.receiver(wrap=self.wrap)
        with mock.patch("socket.getaddrinfo", return_value=answers("1.1.1.1")):
            result = self.send(receiver, url="https://other.example/hook", verify_ssl=False)

        self.assertEqual((result.sent, result.problem), (1, None))
        self.assertEqual(receiver.requests[0].path, "/hook")

    def test_a_certificate_for_another_name_is_refused(self):
        receiver = self.receiver(wrap=self.wrap)
        self.assert_problem(self.send_https(receiver, "other.example", trusted=True), TLS)
        self.assertEqual(receiver.requests, [])

    def test_the_address_is_no_name_of_the_certificate(self):
        self.assertFalse(ipaddress.ip_address("1.1.1.1").is_private)
        receiver = self.receiver(wrap=self.wrap)
        with mock.patch.object(webhook, "_tls_context", return_value=ssl.create_default_context(cafile=self.cert_file)):
            self.assert_problem(self.send(receiver, url="https://1.1.1.1/hook"), TLS)
