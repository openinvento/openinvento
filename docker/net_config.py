"""Network configuration for the container (spec platform-conformance, Requirement 5).

entrypoint.sh calls this helper to build the nginx and gunicorn settings for IPv4, IPv6 or
both. The module uses only the standard library, so it also runs outside the image.

    net_config.py trusted-proxies VALUE   nginx `set_real_ip_from` lines, fails on invalid entries
    net_config.py listen                  nginx `listen` lines for the families of this host
    net_config.py upstream                nginx upstream block for gunicorn
    net_config.py gunicorn-binds          one gunicorn `--bind` value per line
    net_config.py healthcheck             exit code 0 if the application answers on localhost
"""

import ipaddress
import os
import re
import socket
import sys
import urllib.request

BACKEND_PORT = 8000
HTTP_PORT = 80
UPSTREAM_NAME = "openinvento_backend"
BINDV6ONLY_PATH = "/proc/sys/net/ipv6/bindv6only"
# nginx listens on [::], so the probe binds the wildcard. A host can have IPv6 without ::1.
PROBE_ADDRESS = "::"
HEALTH_URL = "http://localhost/api/health"
HEALTH_TIMEOUT = 4


def parse_trusted_proxy(entry):
    """Return the nginx form of one entry, or raise ValueError.

    Accepts an IPv4 or IPv6 address, or a network as `address/prefix`. This is the part of the
    `set_real_ip_from` grammar that the application relies on. Zone ids, netmask forms and host
    names are rejected, because nginx rejects them or resolves them differently.
    """
    candidate = entry[1:-1] if entry.startswith("[") and entry.endswith("]") else entry
    address_text, slash, prefix_text = candidate.partition("/")
    if "%" in address_text:
        raise ValueError(entry)
    if slash and not (prefix_text.isascii() and prefix_text.isdigit()):
        raise ValueError(entry)
    address = ipaddress.ip_address(address_text)
    if slash and int(prefix_text) > address.max_prefixlen:
        raise ValueError(entry)
    if address.version == 6 and address.ipv4_mapped is not None:
        # nginx listens on separate sockets, so IPv4 peers never appear as ::ffff:a.b.c.d.
        if slash:
            raise ValueError(entry)
        return str(address.ipv4_mapped)
    return candidate


def parse_trusted_proxies(value):
    """Return the addresses and networks in a comma-separated TRUSTED_PROXY_IPS value.

    IPv6 addresses may be written with square brackets. Empty entries are skipped.
    Raises ValueError with the offending entry for anything nginx cannot use.
    """
    entries = []
    for raw_entry in value.split(","):
        entry = raw_entry.strip()
        if not entry:
            continue
        try:
            entries.append(parse_trusted_proxy(entry))
        except ValueError:
            raise ValueError(
                f"TRUSTED_PROXY_IPS contains '{entry}', which is not an IPv4 or IPv6 address or network "
                "(address or address/prefix, no host names)."
            ) from None
    return entries


def render_trusted_proxies(value):
    return "".join(f"set_real_ip_from {entry};\n" for entry in parse_trusted_proxies(value))


def ipv6_available():
    """Return True if this host can bind an IPv6 wildcard socket, which nginx and gunicorn need."""
    if not socket.has_ipv6:
        return False
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
            probe.bind((PROBE_ADDRESS, 0))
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


def render_upstream():
    """Return the upstream block for gunicorn.

    The hop between nginx and gunicorn stays on the IPv4 loopback, because every binding from
    gunicorn_binds() serves it: the IPv4 wildcard, the dual stack IPv6 wildcard and the pair.
    """
    return f"upstream {UPSTREAM_NAME} {{\n    server 127.0.0.1:{BACKEND_PORT};\n}}\n"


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


def health_host(environ):
    """Return the Host header for the health check.

    A custom ALLOWED_HOSTS list replaces the default one that contains localhost, so the check
    sends the first host of that list. Wildcards fall back to localhost.
    """
    raw_hosts = environ.get("ALLOWED_HOSTS", "")
    first = next((item.strip() for item in raw_hosts.split(",") if item.strip()), "")
    if not first:
        return "localhost"
    host = re.sub(r"^[a-z][a-z0-9+.-]*://", "", first, flags=re.IGNORECASE).split("/", 1)[0]
    if not host.startswith("["):
        host = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    elif "]:" in host:
        host = host[: host.index("]:") + 1]
    host = host.lstrip(".")
    return "localhost" if not host or "*" in host else host


def build_health_opener():
    """Return an opener that ignores HTTP_PROXY, because the check talks to this container."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def healthcheck(environ=None):
    """Return 0 if /api/health answers with a success status over localhost, else 1."""
    request = urllib.request.Request(HEALTH_URL, headers={"Host": health_host(environ or os.environ)})
    try:
        with build_health_opener().open(request, timeout=HEALTH_TIMEOUT):
            return 0
    except OSError:
        return 1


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
    if command == "upstream":
        sys.stdout.write(render_upstream())
        return 0
    if command == "healthcheck":
        return healthcheck()
    if command in ("listen", "gunicorn-binds"):
        ipv6 = detect_ipv6(warn=warn_on_stderr if command == "listen" else None)
        if command == "listen":
            sys.stdout.write(render_listen(ipv6))
        else:
            print("\n".join(gunicorn_binds(ipv6, bindv6only_enabled())))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
