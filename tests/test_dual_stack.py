"""Dual stack checks for the container setup (spec platform-conformance, Requirement 5).

The tests read the files that start the container and run the helper docker/net_config.py.
They use only the standard library, so they run with `python -m unittest discover -s tests`.
"""

import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(relative_path):
    return (ROOT / relative_path).read_text(encoding="utf-8")


def load_net_config():
    path = ROOT / "docker" / "net_config.py"
    if not path.exists():
        raise AssertionError("docker/net_config.py is missing")
    spec = importlib.util.spec_from_file_location("net_config", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NginxConfigurationTests(unittest.TestCase):
    """Criteria 1 and 3: nginx listens on both families when the environment has them."""

    def setUp(self):
        self.config = read("docker/nginx.conf")

    def test_listen_lines_come_from_the_generated_file(self):
        self.assertIn("include /tmp/nginx-listen.conf;", self.config)
        self.assertIsNone(re.search(r"^\s*listen\s+80\b", self.config, re.MULTILINE))

    def test_backend_address_comes_from_the_generated_file(self):
        self.assertIn("include /tmp/nginx-upstream.conf;", self.config)
        self.assertNotIn("127.0.0.1", self.config)
        self.assertEqual(self.config.count("proxy_pass http://openinvento_backend;"), self.config.count("proxy_pass"))


class EntrypointTests(unittest.TestCase):
    """Criteria 2, 3 and 5: bindings per family, a fallback and checked proxy entries."""

    def setUp(self):
        self.script = read("docker/entrypoint.sh")

    def test_no_hard_coded_ipv4_wildcard(self):
        self.assertNotIn("0.0.0.0", self.script)

    def test_default_trusted_proxies_cover_both_loopback_addresses(self):
        match = re.search(r"TRUSTED_PROXY_IPS:-([^}]+)\}", self.script)
        self.assertIsNotNone(match)
        self.assertIn("127.0.0.1", match.group(1))
        self.assertIn("::1", match.group(1))

    def test_invalid_proxy_entries_stop_the_start_before_the_migrations(self):
        self.assertLess(self.script.index("net_config.py trusted-proxies"), self.script.index("manage.py migrate"))

    def test_generated_files_use_the_helper(self):
        self.assertIn("net_config.py", self.script)
        for name in ("nginx-listen.conf", "nginx-upstream.conf"):
            self.assertIn(name, self.script)


class ComposeAndImageTests(unittest.TestCase):
    def test_compose_default_for_trusted_proxies_covers_both_families(self):
        match = re.search(r"TRUSTED_PROXY_IPS:\s*\$\{TRUSTED_PROXY_IPS:-([^}]+)\}", read("docker-compose.yml"))
        self.assertIsNotNone(match)
        self.assertIn("::1", match.group(1))

    def test_healthcheck_runs_the_helper(self):
        """Criterion 4."""
        dockerfile = read("Dockerfile")
        self.assertIn("HEALTHCHECK", dockerfile)
        healthcheck = dockerfile[dockerfile.index("HEALTHCHECK"):]
        self.assertIn("/net_config.py", healthcheck)
        self.assertIn("healthcheck", healthcheck)
        self.assertNotIn("127.0.0.1", healthcheck)

    def test_image_ships_the_helper(self):
        self.assertIn("docker/net_config.py", read("Dockerfile"))


class CiTests(unittest.TestCase):
    def test_nginx_check_covers_both_families(self):
        """Criterion 10."""
        self.assertIn("docker/check-nginx.sh", read(".github/workflows/ci.yml"))
        script = read("docker/check-nginx.sh")
        self.assertIn("dual-stack", script)
        self.assertIn(r"listen \[::\]:80", script)
        self.assertIn("nginx-listen.conf", script)


class TrustedProxyTests(unittest.TestCase):
    """Criterion 5."""

    def setUp(self):
        self.net = load_net_config()

    def test_accepts_ipv4_ipv6_and_networks(self):
        entries = self.net.parse_trusted_proxies("127.0.0.1, ::1, 10.0.0.0/8,2001:db8::/32, 2001:db8::1")
        self.assertEqual(entries, ["127.0.0.1", "::1", "10.0.0.0/8", "2001:db8::/32", "2001:db8::1"])

    def test_accepts_bracketed_ipv6(self):
        self.assertEqual(self.net.parse_trusted_proxies("[2001:db8::1]"), ["2001:db8::1"])

    def test_ignores_empty_entries(self):
        self.assertEqual(self.net.parse_trusted_proxies(" , ::1,, "), ["::1"])

    def test_rejects_an_invalid_entry_and_names_it(self):
        for value in ("not-an-ip", "10.0.0.256", "2001:db8::/129", "1.2.3.4:80", "example.com"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as caught:
                    self.net.parse_trusted_proxies(f"::1,{value}")
                self.assertIn(value, str(caught.exception))
                self.assertIn("TRUSTED_PROXY_IPS", str(caught.exception))


class RenderingTests(unittest.TestCase):
    """Criteria 1 to 3."""

    def setUp(self):
        self.net = load_net_config()

    def test_listen_with_ipv6(self):
        lines = self.net.render_listen(ipv6=True).splitlines()
        self.assertIn("listen 80 default_server;", lines)
        self.assertIn("listen [::]:80 default_server;", lines)

    def test_listen_without_ipv6_keeps_ipv4(self):
        text = self.net.render_listen(ipv6=False)
        self.assertIn("listen 80 default_server;", text)
        self.assertNotIn("[::]", text)

    def test_upstream_uses_the_ipv4_loopback_that_gunicorn_always_serves(self):
        text = self.net.render_upstream()
        self.assertIn("upstream openinvento_backend", text)
        self.assertIn("server 127.0.0.1:8000;", text)

    def test_gunicorn_listens_on_the_loopback_of_each_family_only(self):
        self.assertEqual(self.net.gunicorn_binds(ipv6_loopback=True), ["127.0.0.1:8000", "[::1]:8000"])
        self.assertEqual(self.net.gunicorn_binds(ipv6_loopback=False), ["127.0.0.1:8000"])

    def test_gunicorn_never_listens_on_a_wildcard_address(self):
        for ipv6_loopback in (True, False):
            for binding in self.net.gunicorn_binds(ipv6_loopback=ipv6_loopback):
                with self.subTest(binding=binding):
                    self.assertNotIn("0.0.0.0", binding)
                    self.assertNotIn("[::]", binding)

    def test_every_gunicorn_binding_set_serves_the_upstream_address(self):
        upstream = self.net.render_upstream()
        for ipv6_loopback in (True, False):
            address = upstream.split("server ")[1].split(";")[0]
            self.assertIn(address, self.net.gunicorn_binds(ipv6_loopback=ipv6_loopback))

    def test_missing_ipv6_is_reported_with_a_warning(self):
        warnings = []
        self.net.detect_ipv6(probe=lambda: False, warn=warnings.append)
        self.assertEqual(len(warnings), 1)
        self.assertIn("IPv6", warnings[0])
        warnings.clear()
        self.assertTrue(self.net.detect_ipv6(probe=lambda: True, warn=warnings.append))
        self.assertEqual(warnings, [])


class StrictProxyGrammarTests(unittest.TestCase):
    """Criterion 5: the helper accepts only what nginx accepts in `set_real_ip_from`."""

    def setUp(self):
        self.net = load_net_config()

    def test_rejects_forms_that_nginx_rejects(self):
        for value in ("fe80::1%eth0", "2001:db8::1%1", "1.2.3.4/255.0.0.0", "127.0.0.1/0.0.0.255", "[::1]/128",
                      "unix:", "localhost", "proxy.example.com", "10.0.0.0/-1", "10.0.0.0/"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.net.parse_trusted_proxies(value)

    def test_keeps_host_bits_in_a_network_because_nginx_only_warns(self):
        self.assertEqual(self.net.parse_trusted_proxies("10.0.0.1/8"), ["10.0.0.1/8"])

    def test_turns_an_ipv4_mapped_address_into_the_ipv4_address(self):
        """nginx listens on separate sockets, so IPv4 peers never show up as ::ffff:a.b.c.d."""
        self.assertEqual(self.net.parse_trusted_proxies("::ffff:10.0.0.1"), ["10.0.0.1"])

    def test_rejects_an_ipv4_mapped_network(self):
        with self.assertRaises(ValueError):
            self.net.parse_trusted_proxies("::ffff:10.0.0.0/104")


class CommandLineTests(unittest.TestCase):
    """The entrypoint uses the helper as a command, so exit codes and output matter."""

    def run_helper(self, *arguments, env=None):
        environment = {**os.environ, **(env or {})}
        return subprocess.run(
            [sys.executable, str(ROOT / "docker" / "net_config.py"), *arguments],
            capture_output=True, text=True, check=False, env=environment,
        )

    def test_trusted_proxies_writes_one_directive_per_entry(self):
        result = self.run_helper("trusted-proxies", "127.0.0.1,::1,2001:db8::/32")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.splitlines(), [
            "set_real_ip_from 127.0.0.1;", "set_real_ip_from ::1;", "set_real_ip_from 2001:db8::/32;",
        ])

    def test_trusted_proxies_fails_with_a_message_and_no_output(self):
        result = self.run_helper("trusted-proxies", "::1,bad-entry")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("bad-entry", result.stderr)

    def test_unknown_command_fails(self):
        self.assertEqual(self.run_helper("nothing").returncode, 2)

    def test_gunicorn_binds_print_one_binding_per_line(self):
        result = self.run_helper("gunicorn-binds")
        self.assertEqual(result.returncode, 0)
        for line in result.stdout.splitlines():
            self.assertRegex(line, r"^(127\.0\.0\.1|\[::1\]):8000$")

    def test_the_entrypoint_splitting_keeps_ipv6_bindings_whole(self):
        """`[::1]:8000` is a valid glob pattern, so the loop must not expand it."""
        script = (
            'cd "$1"; touch "1:8000"; gunicorn_binds="127.0.0.1:8000\n[::1]:8000"; '
            'set -f; set --; for bind_address in $gunicorn_binds; do set -- "$@" --bind "$bind_address"; done; set +f; '
            'printf "%s\\n" "$@"'
        )
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                ["sh", "-c", script, "sh", directory], capture_output=True, text=True, check=False,
            )
        self.assertEqual(result.stdout.splitlines(), ["--bind", "127.0.0.1:8000", "--bind", "[::1]:8000"])


class DetectionTests(unittest.TestCase):
    def setUp(self):
        self.net = load_net_config()

    def test_ipv6_probe_uses_the_wildcard_address(self):
        """Listening on [::] needs the wildcard, a host can have IPv6 without ::1."""
        self.assertEqual(self.net.PROBE_ADDRESS, "::")

    def test_gunicorn_loopback_probe_uses_the_ipv6_loopback(self):
        """The wildcard can be bound on a host where ::1 is disabled, but gunicorn needs ::1 itself."""
        self.assertEqual(self.net.LOOPBACK_PROBE_ADDRESS, "::1")


class HealthcheckTests(unittest.TestCase):
    def setUp(self):
        self.net = load_net_config()

    def test_host_is_localhost_by_default(self):
        self.assertEqual(self.net.health_host({}), "localhost")

    def test_host_follows_a_custom_allowed_hosts_list(self):
        self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": "inventory.example.com,other.example.com"}),
                         "inventory.example.com")
        self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": "https://inventory.example.com:8443/"}),
                         "inventory.example.com")
        self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": ".example.com"}), "example.com")
        self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": "[2001:db8::1]"}), "[2001:db8::1]")
        self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": "[2001:db8::1]:8443"}), "[2001:db8::1]")

    def test_host_drops_the_parts_that_django_ignores(self):
        for entry in ("inventory.example.com?view=1", "inventory.example.com#top",
                      "https://user@inventory.example.com:8443/path?view=1#top"):
            with self.subTest(entry=entry):
                self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": entry}), "inventory.example.com")

    def test_unparsable_entry_falls_back_to_localhost(self):
        self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": "/path-only"}), "localhost")
        self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": "[2001:db8::1"}), "localhost")

    def test_wildcard_falls_back_to_localhost(self):
        self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": "*"}), "localhost")

    def test_skips_unusable_entries_before_the_first_usable_host(self):
        for raw_hosts in ("/path-only,inventory.example.com", "*,inventory.example.com",
                          "[2001:db8::1,inventory.example.com", " , /path-only , inventory.example.com"):
            with self.subTest(raw_hosts=raw_hosts):
                self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": raw_hosts}), "inventory.example.com")

    def test_falls_back_to_localhost_if_no_entry_is_usable(self):
        self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": "/path-only,*,[2001:db8::1"}), "localhost")

    def test_skips_names_that_django_rejects_as_request_host(self):
        """Django answers 400 for these names even if ALLOWED_HOSTS lists them."""
        for entry in ("bad_host", "inv entory.example.com", "b\u00fccher.example", "[fe80::1%eth0]",
                      "inventory.example.com\\x"):
            with self.subTest(entry=entry):
                self.assertIsNone(self.net._health_host_from_entry(entry))
                self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": entry}), "localhost")

    def test_uses_the_next_valid_host_after_an_invalid_one(self):
        self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": "bad_host,inventory.example.com"}),
                         "inventory.example.com")
        raw_hosts = "bad_host,*,b\u00fccher.example,[2001:db8::1]:8443"
        self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": raw_hosts}), "[2001:db8::1]")
        self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": "Inventory.Example.COM"}),
                         "inventory.example.com")

    def test_falls_back_to_localhost_if_every_name_is_invalid(self):
        self.assertEqual(self.net.health_host({"ALLOWED_HOSTS": "bad_host,*,[fe80::1%eth0]"}), "localhost")

    def test_falls_back_to_the_app_url_host_if_no_entry_is_usable(self):
        """The settings add the APP_URL host to ALLOWED_HOSTS, but a custom list has no localhost."""
        environ = {"ALLOWED_HOSTS": "bad_host", "APP_URL": "https://inventory.example.com"}
        self.assertEqual(self.net.health_host(environ), "inventory.example.com")
        environ = {"ALLOWED_HOSTS": "/path-only", "APP_URL": "inventory.example.com:8080"}
        self.assertEqual(self.net.health_host(environ), "inventory.example.com")
        environ = {"ALLOWED_HOSTS": "bad_host", "APP_URL": "http://[2001:db8::1]:8080"}
        self.assertEqual(self.net.health_host(environ), "[2001:db8::1]")

    def test_falls_back_to_the_app_urls_hosts_after_app_url(self):
        environ = {"ALLOWED_HOSTS": "bad_host", "APP_URLS": "bad_host,https://lan.example.com"}
        self.assertEqual(self.net.health_host(environ), "lan.example.com")
        environ = {"ALLOWED_HOSTS": "bad_host", "APP_URL": "https://bad_name.example.com",
                   "APP_URLS": "https://lan.example.com"}
        self.assertEqual(self.net.health_host(environ), "lan.example.com")

    def test_a_usable_allowed_host_wins_over_app_url(self):
        environ = {"ALLOWED_HOSTS": "bad_host,other.example.com", "APP_URL": "https://inventory.example.com"}
        self.assertEqual(self.net.health_host(environ), "other.example.com")

    def test_wildcard_keeps_localhost_before_app_url(self):
        environ = {"ALLOWED_HOSTS": "bad_host,*", "APP_URL": "https://inventory.example.com"}
        self.assertEqual(self.net.health_host(environ), "localhost")

    def test_default_list_keeps_localhost_even_with_app_url(self):
        for raw_hosts in (None, ""):
            with self.subTest(raw_hosts=raw_hosts):
                environ = {"APP_URL": "https://inventory.example.com"}
                if raw_hosts is not None:
                    environ["ALLOWED_HOSTS"] = raw_hosts
                self.assertEqual(self.net.health_host(environ), "localhost")

    def test_an_empty_custom_list_uses_the_app_url_host(self):
        """A value such as " , " is a custom list without entries, so Django has no localhost."""
        environ = {"ALLOWED_HOSTS": " , ", "APP_URL": "https://inventory.example.com"}
        self.assertEqual(self.net.health_host(environ), "inventory.example.com")

    def test_falls_back_to_localhost_without_a_usable_app_url(self):
        environ = {"ALLOWED_HOSTS": "bad_host", "APP_URL": "https://bad_name.example.com", "APP_URLS": "*"}
        self.assertEqual(self.net.health_host(environ), "localhost")

    def test_request_ignores_proxy_settings(self):
        opener = self.net.build_health_opener()
        proxy_handlers = [handler for handler in opener.handlers if hasattr(handler, "proxies")]
        self.assertTrue(all(not handler.proxies for handler in proxy_handlers))


if __name__ == "__main__":
    unittest.main()
