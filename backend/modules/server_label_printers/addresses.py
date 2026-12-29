"""Which addresses the server may send labels to.

A webhook for a printer usually lives in the own network: Home Assistant, or a script next to the printer.
So private addresses are allowed here, also one of the machine the server runs on: Home Assistant is often
its neighbour there. Refused are loopback addresses, which lead into the server itself, and the services
around it that answer to anybody who reaches them, like the metadata service of a cloud provider.
"""

import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as LookupTimeout

from .problems import ADDRESS_REFUSED, HTTPS_REQUIRED, UNKNOWN_HOST, Problem

PRIVATE_NETWORKS = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")))
# The metadata service of AWS over IPv6 lies inside fc00::/7. Its IPv4 twin 169.254.169.254 is link-local.
REFUSED_ADDRESSES = frozenset({ipaddress.ip_address("fd00:ec2::254")})
_NAT64 = ipaddress.ip_network("64:ff9b::/96")

PRIVATE = "private"
PUBLIC = "public"

# getaddrinfo() has no time limit of its own, so it runs in a thread. A few threads for all lookups:
# ones that hang can't pile up, and a later one waits for a free thread until its own time is over.
_LOOKUPS = ThreadPoolExecutor(max_workers=4, thread_name_prefix="label-printer-lookup")


def _embedded_ipv4(address):
    """The IPv4 address that an IPv6 address leads to, or the address itself."""
    if address.version == 6:
        if address.ipv4_mapped:
            return address.ipv4_mapped
        if address.sixtofour:
            return address.sixtofour
        if address in _NAT64:
            return ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
    return address


def address_kind(value):
    """PRIVATE or PUBLIC for an address the server may send to, None for any other."""
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return None
    # An address with a zone, like fe80::1%eth0, only means something on one interface of the server.
    if getattr(address, "scope_id", None):
        return None
    address = _embedded_ipv4(address)
    if (
        address in REFUSED_ADDRESSES
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_unspecified
    ):
        return None
    if any(address in network for network in PRIVATE_NETWORKS):
        return PRIVATE
    # Not is_private: that also holds ranges for documentation, benchmarks and carrier-grade NAT.
    return PUBLIC if address.is_global else None


def _lookup(host, port, timeout):
    """The addresses of a host name, or Problem(UNKNOWN_HOST) if there is no answer within timeout seconds."""
    lookup = _LOOKUPS.submit(socket.getaddrinfo, host, port, type=socket.SOCK_STREAM)
    try:
        records = lookup.result(timeout)
    except (OSError, UnicodeError, LookupTimeout):
        # A lookup that still waits for a thread never starts.
        lookup.cancel()
        raise Problem(UNKNOWN_HOST) from None
    return list(dict.fromkeys(record[4][0] for record in records))


def resolve(host, port, *, https, timeout):
    """The addresses to connect to for a host, each of them checked. Raises Problem.

    The caller connects to these addresses and doesn't look the name up again, so a DNS answer that
    changes after the check changes nothing.
    """
    try:
        found = [str(ipaddress.ip_address(host))]
    except ValueError:
        found = _lookup(host, port, timeout)
    if not found:
        raise Problem(UNKNOWN_HOST)
    kinds = [address_kind(address) for address in found]
    # One refused address refuses the host: a name that leads to the server itself and to somewhere
    # else at once isn't one to send labels to.
    if None in kinds:
        raise Problem(ADDRESS_REFUSED)
    # Labels hold names of entries, so they only leave the private networks encrypted.
    if not https and PUBLIC in kinds:
        raise Problem(HTTPS_REQUIRED)
    return tuple(found)
