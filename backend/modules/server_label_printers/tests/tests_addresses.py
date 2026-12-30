import ipaddress
import socket
import threading
import time
from unittest import mock

from django.test import SimpleTestCase

from ..addresses import PRIVATE, PUBLIC, address_kind, resolve
from ..problems import ADDRESS_REFUSED, HTTPS_REQUIRED, UNKNOWN_HOST, Problem

# Written this way so it is not taken for a server that listens on every interface.
UNSPECIFIED = str(ipaddress.IPv4Address(0))


def answers(*addresses):
    """What getaddrinfo() returns for these addresses."""
    return [(socket.AF_INET6 if ":" in address else socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 80)) for address in addresses]


class AddressKindTests(SimpleTestCase):
    def test_private_networks_are_allowed(self):
        for address in ("10.1.2.3", "172.16.0.1", "172.31.255.254", "192.168.1.10", "fd12:3456::1", "::ffff:10.0.0.1"):
            with self.subTest(address=address):
                self.assertEqual(address_kind(address), PRIVATE)

    def test_public_addresses_are_told_apart(self):
        for address in ("1.1.1.1", "93.184.215.14", "2606:4700:4700::1111"):
            with self.subTest(address=address):
                self.assertEqual(address_kind(address), PUBLIC)

    def test_the_server_itself_and_its_surroundings_are_refused(self):
        refused = (
            "127.0.0.1", "127.8.9.10", "::1", UNSPECIFIED, "::",
            # Link-local, with the metadata service of cloud providers.
            "169.254.169.254", "169.254.0.1", "fe80::1", "fe80::1%eth0", "fd00:ec2::254",
            "224.0.0.1", "ff02::1",
            # IPv6 forms that lead to an IPv4 address.
            "::ffff:127.0.0.1", "::ffff:169.254.169.254", "64:ff9b::7f00:1", "2002:7f00:1::",
            # Neither private nor public: carrier-grade NAT (with a metadata service), documentation, reserved.
            "100.100.100.200", "192.0.2.1", "198.18.0.1", "240.0.0.1", "2001:db8::1",
            "printer.example", "", "10.0.0.256",
        )
        for address in refused:
            with self.subTest(address=address):
                self.assertIsNone(address_kind(address))


class ResolveTests(SimpleTestCase):
    def resolve(self, host, *found, https=False):
        with mock.patch("socket.getaddrinfo", return_value=answers(*found)) as lookup:
            try:
                return resolve(host, 80, https=https, timeout=1)
            finally:
                self.lookups = lookup.call_count

    def assert_problem(self, code, host, *found, https=False):
        with self.assertRaises(Problem) as raised:
            self.resolve(host, *found, https=https)
        self.assertEqual(raised.exception.code, code)

    def test_returns_the_checked_addresses_of_a_name(self):
        self.assertEqual(self.resolve("printer.example", "10.0.0.5", "fd12::5", "10.0.0.5"), ("10.0.0.5", "fd12::5"))
        self.assertEqual(self.lookups, 1)

    def test_an_address_is_not_looked_up(self):
        self.assertEqual(self.resolve("192.168.1.10"), ("192.168.1.10",))
        self.assertEqual(self.lookups, 0)

    def test_one_refused_address_refuses_the_name(self):
        self.assert_problem(ADDRESS_REFUSED, "printer.example", "10.0.0.5", "127.0.0.1")
        self.assert_problem(ADDRESS_REFUSED, "metadata.example", "169.254.169.254")
        self.assert_problem(ADDRESS_REFUSED, "localhost", "::1")
        self.assert_problem(ADDRESS_REFUSED, "127.0.0.1")

    def test_public_addresses_need_https(self):
        self.assert_problem(HTTPS_REQUIRED, "hooks.example", "1.1.1.1")
        self.assert_problem(HTTPS_REQUIRED, "hooks.example", "10.0.0.5", "1.1.1.1")
        self.assertEqual(self.resolve("hooks.example", "1.1.1.1", https=True), ("1.1.1.1",))

    def test_unknown_name(self):
        with mock.patch("socket.getaddrinfo", side_effect=socket.gaierror), self.assertRaises(Problem) as raised:
            resolve("nowhere.example", 80, https=True, timeout=1)
        self.assertEqual(raised.exception.code, UNKNOWN_HOST)
        self.assert_problem(UNKNOWN_HOST, "empty.example")

    def test_a_lookup_that_hangs_ends(self):
        release = threading.Event()
        self.addCleanup(release.set)
        started = time.monotonic()
        hang = mock.patch("socket.getaddrinfo", side_effect=lambda *args, **kwargs: release.wait(10))
        with hang, self.assertRaises(Problem) as raised:
            resolve("slow.example", 80, https=True, timeout=0.2)
        self.assertEqual(raised.exception.code, UNKNOWN_HOST)
        self.assertLess(time.monotonic() - started, 2)
