"""DRF throttles that count IPv6 clients per /64 network (see client_ip.py)."""
from rest_framework import throttling

from .client_ip import PrefixIdentMixin


class AnonRateThrottle(PrefixIdentMixin, throttling.AnonRateThrottle):
    pass


class UserRateThrottle(PrefixIdentMixin, throttling.UserRateThrottle):
    pass


class ScopedRateThrottle(PrefixIdentMixin, throttling.ScopedRateThrottle):
    pass
