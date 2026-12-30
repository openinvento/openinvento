"""Why a label could not be sent to a printer.

A client gets the code and, if the receiver answered, the status code of the answer. Nothing else the
receiver sent is passed on or stored, so the answer of an address can't be read through a printer.
"""

# The URL has a form that isn't accepted, or it can't be read any more.
INVALID_URL = "invalid_url"
UNKNOWN_HOST = "unknown_host"
# The host has an address the server doesn't send to, like its own.
ADDRESS_REFUSED = "address_refused"
# An address outside the private networks without HTTPS.
HTTPS_REQUIRED = "https_required"
UNREACHABLE = "unreachable"
# The certificate of the receiver can't be verified.
TLS = "tls"
TIMEOUT = "timeout"
# The receiver answered with a redirect, which is never followed.
REDIRECT = "redirect"
# The receiver answered with another status than 2xx.
STATUS = "status"
INVALID_ANSWER = "invalid_answer"


class Problem(Exception):
    def __init__(self, code, status=None):
        super().__init__(code)
        self.code = code
        self.status = status

    def as_dict(self):
        return {"code": self.code, "status": self.status}
