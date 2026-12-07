"""Dual stack checks for the container setup (spec platform-conformance, Requirement 5).

The tests read the files that start the container and run the helper docker/net_config.py.
They use only the standard library, so they run with `python -m unittest discover -s tests`.
"""

import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(relative_path):
    return (ROOT / relative_path).read_text(encoding="utf-8")


def load_net_config():
    path = ROOT / "docker" / "net_config.py"
    if not path.exists():
        raise unittest.SkipTest("docker/net_config.py does not exist yet")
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

    def test_generated_files_use_the_helper(self):
        self.assertIn("net_config.py", self.script)
        for name in ("nginx-listen.conf", "nginx-upstream.conf"):
            self.assertIn(name, self.script)


class ComposeAndImageTests(unittest.TestCase):
    def test_compose_default_for_trusted_proxies_covers_both_families(self):
        match = re.search(r"TRUSTED_PROXY_IPS:\s*\$\{TRUSTED_PROXY_IPS:-([^}]+)\}", read("docker-compose.yml"))
        self.assertIsNotNone(match)
        self.assertIn("::1", match.group(1))

    def test_healthcheck_uses_localhost(self):
        """Criterion 4."""
        dockerfile = read("Dockerfile")
        self.assertIn("HEALTHCHECK", dockerfile)
        healthcheck = dockerfile[dockerfile.index("HEALTHCHECK"):]
        self.assertIn("http://localhost/api/health", healthcheck)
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

    def test_upstream_follows_the_family(self):
        self.assertIn("server [::1]:8000;", self.net.render_upstream(ipv6=True))
        self.assertIn("server 127.0.0.1:8000;", self.net.render_upstream(ipv6=False))
        self.assertIn("upstream openinvento_backend", self.net.render_upstream(ipv6=True))

    def test_gunicorn_binds_one_dual_stack_socket_or_one_per_family(self):
        self.assertEqual(self.net.gunicorn_binds(ipv6=True, v6only=False), ["[::]:8000"])
        self.assertEqual(self.net.gunicorn_binds(ipv6=True, v6only=True), ["0.0.0.0:8000", "[::]:8000"])
        self.assertEqual(self.net.gunicorn_binds(ipv6=False, v6only=False), ["0.0.0.0:8000"])

    def test_missing_ipv6_is_reported_with_a_warning(self):
        warnings = []
        self.net.detect_ipv6(probe=lambda: False, warn=warnings.append)
        self.assertEqual(len(warnings), 1)
        self.assertIn("IPv6", warnings[0])
        warnings.clear()
        self.assertTrue(self.net.detect_ipv6(probe=lambda: True, warn=warnings.append))
        self.assertEqual(warnings, [])


if __name__ == "__main__":
    unittest.main()
