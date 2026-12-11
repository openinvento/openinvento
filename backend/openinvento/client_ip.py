"""Client addresses for IPv4 and IPv6 (spec platform-conformance, Requirement 5, criteria 6 and 8).

nginx puts the client address into X-Forwarded-For. The helpers here read that address in every
notation a proxy may use and give IPv6 clients one rate limit per /64 network, because a single
client usually owns a whole /64 and could otherwise rotate through its addresses.
"""
import ipaddress

IPV6_RATE_LIMIT_PREFIX = 64


def parse_forwarded_address(text):
    """Return the IPv4 or IPv6 address in a forwarded value, or None.

    Accepts a plain address, an IPv4 address with a port, and an IPv6 address with square
    brackets and an optional port. An IPv4-mapped IPv6 address is returned as the IPv4 address.
    """
    if not isinstance(text, str):
        return None
    value = text.strip()
    if value.startswith("["):
        host, bracket, rest = value[1:].partition("]")
        if not bracket or (rest and not _is_port(rest[1:] if rest.startswith(":") else None)):
            return None
        value = host
    elif value.count(":") == 1:
        value, _, port = value.partition(":")
        if not _is_port(port):
            return None
    if "%" in value:
        # A zone id such as fe80::1%eth0 names an interface of the proxy, not a client.
        return None
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return None
    if address.version == 6 and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def _is_port(text):
    if not (text and text.isascii() and text.isdigit()):
        return False
    # Check the length before int(): a value with thousands of digits would make int() raise.
    # Leading zeros are dropped first, so 0080 stays the same port as 80.
    digits = text.lstrip("0") or "0"
    return len(digits) <= 5 and int(digits) <= 65535


def rate_limit_key(value):
    """Return the key that counts requests of one client.

    IPv4 clients are counted per address, IPv6 clients per /64 network. A value that is not an
    address is returned unchanged, so a malformed header can never raise an error here.
    """
    if value is None:
        return None
    address = parse_forwarded_address(value)
    if address is None:
        return value
    if address.version == 4:
        return str(address)
    return str(ipaddress.ip_network(f"{address}/{IPV6_RATE_LIMIT_PREFIX}", strict=False))


class PrefixIdentMixin:
    """DRF throttle mixin: count clients with rate_limit_key() instead of the raw address."""

    def get_ident(self, request):
        return rate_limit_key(super().get_ident(request))
