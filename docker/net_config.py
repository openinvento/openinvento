"""Network configuration for the container (spec platform-conformance, Requirement 5).

entrypoint.sh calls this helper to build the nginx and gunicorn settings for IPv4, IPv6 or
both. The module uses only the standard library, so it also runs outside the image.

    net_config.py trusted-proxies VALUE   nginx `set_real_ip_from` lines, fails on invalid entries
    net_config.py listen                  nginx `listen` lines for the families of this host
    net_config.py upstream                nginx upstream block for gunicorn
    net_config.py gunicorn-binds          one gunicorn `--bind` value per line
"""

import ipaddress
import socket
import sys

BACKEND_PORT = 8000
HTTP_PORT = 80
UPSTREAM_NAME = "openinvento_backend"
BINDV6ONLY_PATH = "/proc/sys/net/ipv6/bindv6only"


def parse_trusted_proxies(value):
    """Return the addresses and networks in a comma-separated TRUSTED_PROXY_IPS value.

    IPv6 addresses may be written with square brackets. Empty entries are skipped.
    Raises ValueError with the offending entry for anything that is not an address or network.
    """
    entries = []
    for raw_entry in value.split(","):
        entry = raw_entry.strip()
        if not entry:
            continue
        candidate = entry[1:-1] if entry.startswith("[") and entry.endswith("]") else entry
        try:
            ipaddress.ip_interface(candidate)
        except ValueError:
            raise ValueError(
                f"TRUSTED_PROXY_IPS contains '{entry}', which is not an IPv4 or IPv6 address or network."
            ) from None
        entries.append(candidate)
    return entries


def render_trusted_proxies(value):
    return "".join(f"set_real_ip_from {entry};\n" for entry in parse_trusted_proxies(value))


def ipv6_available():
    """Return True if this host can open an IPv6 socket on the loopback address."""
    if not socket.has_ipv6:
        return False
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
            probe.bind(("::1", 0))
    except OSError:
        return False
    return True


def detect_ipv6(probe=ipv6_available, warn=None):
    """Return whether IPv6 is available and warn once when it is not."""
    available = probe()
    if not available and warn is not None:
        warn("WARNING: IPv6 is not available in this environment. Starting with IPv4 only.")
    return available


def bindv6only_enabled(path=BINDV6ONLY_PATH):
    """Return True if a wildcard IPv6 socket does not accept IPv4 connections."""
    try:
        with open(path, encoding="ascii") as handle:
            return handle.read().strip() == "1"
    except OSError:
        return False


def render_listen(ipv6):
    lines = [f"listen {HTTP_PORT} default_server;"]
    if ipv6:
        lines.append(f"listen [::]:{HTTP_PORT} default_server;")
    return "\n".join(lines) + "\n"


def render_upstream(ipv6):
    address = f"[::1]:{BACKEND_PORT}" if ipv6 else f"127.0.0.1:{BACKEND_PORT}"
    return f"upstream {UPSTREAM_NAME} {{\n    server {address};\n}}\n"


def gunicorn_binds(ipv6, v6only):
    """Return the bindings that make gunicorn reachable over every available family.

    A wildcard IPv6 socket serves both families, unless the host sets bindv6only. Then each
    family gets its own binding. Without IPv6 only the IPv4 wildcard is used.
    """
    if not ipv6:
        return [f"0.0.0.0:{BACKEND_PORT}"]
    if v6only:
        return [f"0.0.0.0:{BACKEND_PORT}", f"[::]:{BACKEND_PORT}"]
    return [f"[::]:{BACKEND_PORT}"]


def warn_on_stderr(message):
    print(message, file=sys.stderr)


def main(argv):
    command = argv[1] if len(argv) > 1 else ""
    if command == "trusted-proxies":
        try:
            sys.stdout.write(render_trusted_proxies(argv[2] if len(argv) > 2 else ""))
        except ValueError as error:
            print(f"ERROR: {error}", file=sys.stderr)
            return 1
        return 0
    if command in ("listen", "upstream", "gunicorn-binds"):
        ipv6 = detect_ipv6(warn=warn_on_stderr if command == "listen" else None)
        if command == "listen":
            sys.stdout.write(render_listen(ipv6))
        elif command == "upstream":
            sys.stdout.write(render_upstream(ipv6))
        else:
            print("\n".join(gunicorn_binds(ipv6, bindv6only_enabled())))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
