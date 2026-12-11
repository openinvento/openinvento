"""IPv6 in the backend (spec platform-conformance, Requirement 5, criteria 6 to 8).

Documentation addresses (2001:db8::/32) and ::1 stand in for real clients.
"""
import ipaddress
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from account_auth.models import CustomUser
from test_support import CREDENTIAL, WRONG_CREDENTIAL

from .. import client_ip
from ..settings_utils import _host_from_url, _normalize_app_url


class ForwardedAddressTests(SimpleTestCase):
	"""Criterion 6: the client address from X-Forwarded-For, also with port and brackets."""

	def test_parses_the_common_notations(self):
		cases = {
			"203.0.113.5": "203.0.113.5",
			"203.0.113.5:8080": "203.0.113.5",
			"203.0.113.5:000080": "203.0.113.5",
			"203.0.113.5:" + "0" * 5000 + "80": "203.0.113.5",
			"2001:db8::1": "2001:db8::1",
			"[2001:db8::1]": "2001:db8::1",
			"[2001:db8::1]:443": "2001:db8::1",
			" [2001:db8::1]:443 ": "2001:db8::1",
			"::1": "::1",
			"[::1]:8000": "::1",
		}
		for text, expected in cases.items():
			with self.subTest(text=text):
				self.assertEqual(client_ip.parse_forwarded_address(text), ipaddress.ip_address(expected))

	def test_turns_an_ipv4_mapped_address_into_the_ipv4_address(self):
		self.assertEqual(client_ip.parse_forwarded_address("::ffff:203.0.113.5"), ipaddress.ip_address("203.0.113.5"))

	def test_returns_none_for_anything_else(self):
		for text in ("", "unknown", "example.com", "203.0.113.256", "[2001:db8::1", "2001:db8::1%eth0", "1.2.3.4:abc",
				"1.2.3.4:" + "9" * 5000, "[2001:db8::1]:" + "9" * 5000):
			with self.subTest(text=text):
				self.assertIsNone(client_ip.parse_forwarded_address(text))


class RateLimitKeyTests(SimpleTestCase):
	"""Criterion 8: IPv6 clients share a rate limit per /64, IPv4 clients per address."""

	def test_addresses_in_one_64_share_a_key(self):
		first = client_ip.rate_limit_key("2001:db8:abcd:12::1")
		self.assertEqual(first, client_ip.rate_limit_key("2001:db8:abcd:12:ffff:ffff:ffff:ffff"))
		self.assertEqual(first, client_ip.rate_limit_key("[2001:db8:abcd:12::99]:443"))

	def test_different_64_networks_get_different_keys(self):
		self.assertNotEqual(client_ip.rate_limit_key("2001:db8:abcd:12::1"), client_ip.rate_limit_key("2001:db8:abcd:13::1"))

	def test_every_spelling_of_one_address_gives_one_key(self):
		self.assertEqual(
			client_ip.rate_limit_key("2001:db8:0:0:0:0:0:1"), client_ip.rate_limit_key("2001:0db8::1"),
		)

	def test_ipv4_keeps_its_full_address(self):
		self.assertEqual(client_ip.rate_limit_key("203.0.113.5"), "203.0.113.5")
		self.assertNotEqual(client_ip.rate_limit_key("203.0.113.5"), client_ip.rate_limit_key("203.0.113.6"))

	def test_mapped_address_is_counted_as_ipv4(self):
		self.assertEqual(client_ip.rate_limit_key("::ffff:203.0.113.5"), "203.0.113.5")

	def test_an_unparsable_value_is_kept_unchanged(self):
		self.assertEqual(client_ip.rate_limit_key("unknown"), "unknown")
		self.assertIsNone(client_ip.rate_limit_key(None))

	def test_an_oversized_port_is_kept_unchanged(self):
		# More digits than int() converts by default must not raise ValueError.
		value = "203.0.113.5:" + "9" * 5000
		self.assertEqual(client_ip.rate_limit_key(value), value)


class ThrottlePerPrefixTests(TestCase):
	"""The DRF throttles use the prefix key, so rotating addresses inside a /64 does not help."""

	login_url = "/api/login/"

	def setUp(self):
		cache.clear()
		self.addCleanup(cache.clear)
		rates = patch.dict(SimpleRateThrottle.THROTTLE_RATES, {"auth": "3/minute"})
		rates.start()
		self.addCleanup(rates.stop)

	def attempt(self, address, **extra):
		client = APIClient()
		return client.post(self.login_url, {"username": "nobody", "password": WRONG_CREDENTIAL}, format="json", REMOTE_ADDR=address, **extra)

	def test_rotating_addresses_inside_one_64_hit_the_limit(self):
		for suffix in (1, 2, 3):
			self.assertNotEqual(self.attempt(f"2001:db8:abcd:12::{suffix}").status_code, 429)
		self.assertEqual(self.attempt("2001:db8:abcd:12::4").status_code, 429)

	def test_another_64_is_not_affected(self):
		for suffix in (1, 2, 3, 4):
			self.attempt(f"2001:db8:abcd:12::{suffix}")
		self.assertNotEqual(self.attempt("2001:db8:abcd:13::1").status_code, 429)

	def test_ipv4_clients_are_still_counted_per_address(self):
		for _ in range(3):
			self.attempt("203.0.113.5")
		self.assertEqual(self.attempt("203.0.113.5").status_code, 429)
		self.assertNotEqual(self.attempt("203.0.113.6").status_code, 429)

	def test_forwarded_address_with_port_and_brackets_is_counted(self):
		rest_framework = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}
		with override_settings(REST_FRAMEWORK=rest_framework):
			for suffix in (1, 2, 3):
				self.attempt("::1", HTTP_X_FORWARDED_FOR=f"[2001:db8:abcd:12::{suffix}]:5000")
			self.assertEqual(self.attempt("::1", HTTP_X_FORWARDED_FOR="2001:db8:abcd:12::4").status_code, 429)
			self.assertNotEqual(self.attempt("::1", HTTP_X_FORWARDED_FOR="2001:db8:abcd:13::1").status_code, 429)

	def test_the_public_contact_form_uses_the_same_key(self):
		from modules.publicpage.views import ContactThrottle
		self.assertTrue(issubclass(ContactThrottle, client_ip.PrefixIdentMixin))


class SettingsConfigurationTests(SimpleTestCase):
	def test_all_default_throttles_use_the_prefix_key(self):
		from django.utils.module_loading import import_string
		for path in settings.REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"]:
			with self.subTest(path=path):
				self.assertTrue(issubclass(import_string(path), client_ip.PrefixIdentMixin))


class BracketedIpv6HostTests(TestCase):
	"""Criterion 7: IPv6 addresses in square brackets in APP_URL, ALLOWED_HOSTS and CSRF origins."""

	def test_app_url_keeps_the_brackets_and_the_port(self):
		self.assertEqual(_normalize_app_url("[2001:db8::1]:8443"), "http://[2001:db8::1]:8443")
		self.assertEqual(_normalize_app_url("https://[2001:db8::1]/"), "https://[2001:db8::1]")
		self.assertEqual(_normalize_app_url("http://[::1]:8000"), "http://[::1]:8000")

	def test_allowed_host_keeps_the_brackets_and_drops_scheme_and_port(self):
		for value in ("[2001:db8::1]", "[2001:db8::1]:8443", "https://[2001:db8::1]:8443/", "http://[2001:db8::1]"):
			with self.subTest(value=value):
				self.assertEqual(_host_from_url(value), "[2001:db8::1]")

	@override_settings(ALLOWED_HOSTS=["[2001:db8::1]"])
	def test_django_accepts_a_request_for_a_bracketed_host(self):
		response = Client().get("/api/health", HTTP_HOST="[2001:db8::1]:8000")
		self.assertEqual(response.status_code, 200)

	@override_settings(ALLOWED_HOSTS=["[2001:db8::1]"])
	def test_django_rejects_another_ipv6_host(self):
		response = Client().get("/api/health", HTTP_HOST="[2001:db8::2]:8000")
		self.assertEqual(response.status_code, 400)

	@override_settings(ALLOWED_HOSTS=["[2001:db8::1]"], CSRF_TRUSTED_ORIGINS=["https://[2001:db8::2]:8443"])
	def test_csrf_trusts_a_bracketed_origin(self):
		"""DRF enforces CSRF for a signed-in session, so the logout request shows the origin check."""
		user = CustomUser.objects.create_user(username="ipv6-user", password=CREDENTIAL)
		client = Client(enforce_csrf_checks=True)
		client.force_login(user)
		client.get("/api/csrf/", HTTP_HOST="[2001:db8::1]", secure=True)
		token = client.cookies["csrftoken"].value
		untrusted = client.post(
			"/api/logout/", HTTP_HOST="[2001:db8::1]", HTTP_ORIGIN="https://[2001:db8::3]:8443",
			HTTP_X_CSRFTOKEN=token, secure=True,
		)
		self.assertEqual(untrusted.status_code, 403)
		trusted = client.post(
			"/api/logout/", HTTP_HOST="[2001:db8::1]", HTTP_ORIGIN="https://[2001:db8::2]:8443",
			HTTP_X_CSRFTOKEN=token, secure=True,
		)
		self.assertNotEqual(trusted.status_code, 403)
