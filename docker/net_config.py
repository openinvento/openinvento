"""Network configuration for the container (spec platform-conformance, Requirement 5).

entrypoint.sh calls this helper to build the nginx and gunicorn settings for IPv4, IPv6 or
both. The module uses only the standard library, so it also runs outside the image.

    net_config.py trusted-proxies VALUE   nginx `set_real_ip_from` lines, fails on invalid entries
    net_config.py listen                  nginx `listen` lines for the families of this host
    net_config.py upstream                nginx upstream block for gunicorn
    net_config.py gunicorn-binds          one gunicorn `--bind` value per line (loopback only)
    net_config.py healthcheck             exit code 0 if the application answers on localhost
"""

import ipaddress
import os
import re
import socket
import sys
import urllib.parse
import urllib.request

BACKEND_PORT = 8000
HTTP_PORT = 80
UPSTREAM_NAME = "openinvento_backend"
# nginx listens on [::], so the probe binds the wildcard. A host can have IPv6 without ::1.
PROBE_ADDRESS = "::"
# gunicorn listens on the loopback only, so it needs ::1 itself. A host can bind :: without ::1.
LOOPBACK_PROBE_ADDRESS = "::1"
HEALTH_URL = "http://localhost/api/health"
HEALTH_TIMEOUT = 4
# The domain part of django.http.request.host_validation_re, which Django applies to the lowercased
# Host header. A name outside this syntax gets a 400 response even if ALLOWED_HOSTS lists it.
REQUEST_HOST_RE = re.compile(r"(?:[a-z0-9.-]+|\[[a-f0-9]*:[a-f0-9.:]+\])")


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


def _can_bind_ipv6(address):
    if not socket.has_ipv6:
        return False
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
            probe.bind((address, 0))
    except OSError:
        return False
    return True


def ipv6_available():
    """Return True if this host can bind an IPv6 wildcard socket, which nginx needs."""
    return _can_bind_ipv6(PROBE_ADDRESS)


def ipv6_loopback_available():
    """Return True if this host can bind ::1, which gunicorn needs for its IPv6 binding."""
    return _can_bind_ipv6(LOOPBACK_PROBE_ADDRESS)


def detect_ipv6(probe=ipv6_available, warn=None):
    """Return whether IPv6 is available and warn once when it is not."""
    available = probe()
    if not available and warn is not None:
        warn("WARNING: IPv6 is not available in this environment. Starting with IPv4 only.")
    return available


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


def gunicorn_binds(ipv6_loopback):
    """Return the bindings of gunicorn: the loopback address of each available family.

    Only nginx in this container talks to gunicorn, so no wildcard address is bound and port 8000
    is not reachable from the container network. The IPv4 loopback is always bound, because the
    nginx upstream uses it.
    """
    binds = [f"127.0.0.1:{BACKEND_PORT}"]
    if ipv6_loopback:
        binds.append(f"[::1]:{BACKEND_PORT}")
    return binds


def _health_host_from_entry(entry):
    """Return the Host header value for one ALLOWED_HOSTS entry, or None if it has no usable name."""
    # Parse the entry like _host_from_url in backend/openinvento/settings_utils.py, which drops the
    # scheme, user info, port, path, query and fragment. Otherwise the check could send a Host
    # value that Django rejects although normal requests pass.
    try:
        hostname = urllib.parse.urlsplit(entry if "://" in entry else "//" + entry).hostname
    except ValueError:
        return None
    if not hostname:
        return None
    host = f"[{hostname}]" if ":" in hostname else hostname
    host = host.lstrip(".")
    if not host or "*" in host:
        return None
    if not REQUEST_HOST_RE.fullmatch(host.lower()):
        return None
    return host


def _first_health_host(raw_value):
    """Return the first usable Host header value of a comma-separated list, or None."""
    for item in raw_value.split(","):
        host = _health_host_from_entry(item.strip()) if item.strip() else None
        if host:
            return host
    return None


def health_host(environ):
    """Return the Host header for the health check.

    A custom ALLOWED_HOSTS list replaces the default one that contains localhost, so the check
    sends the first usable host of that list. Entries without a host name, wildcards and names
    that Django rejects as a request host (for example with an underscore) are skipped.
    If no entry is usable, localhost is used when the list contains the wildcard `*`, which
    accepts any host. Otherwise the check falls back to the host of APP_URL, then of APP_URLS,
    because the settings add those hosts to ALLOWED_HOSTS. localhost is the last resort.
    """
    raw_hosts = environ.get("ALLOWED_HOSTS", "")
    host = _first_health_host(raw_hosts)
    if host:
        return host
    # Like _csv_env in the settings: only an unset or empty variable keeps the default list,
    # which contains localhost. A value such as " , " gives an empty custom list.
    if not raw_hosts or "*" in (item.strip() for item in raw_hosts.split(",")):
        return "localhost"
    for name in ("APP_URL", "APP_URLS"):
        host = _first_health_host(environ.get(name, ""))
        if host:
            return host
    return "localhost"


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
    if command == "listen":
        sys.stdout.write(render_listen(detect_ipv6(warn=warn_on_stderr)))
        return 0
    if command == "gunicorn-binds":
        print("\n".join(gunicorn_binds(ipv6_loopback_available())))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
