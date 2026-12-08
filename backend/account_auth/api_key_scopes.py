"""Scopes of API keys (see dev-docs/api-key-scopes.md).

A key has one of three scopes in a fixed order: ``read`` < ``write`` < ``admin``. A view that accepts
keys declares the scope it needs in ``api_key_scope``: one name for all methods, or a mapping from the
HTTP method to a name, with ``"*"`` for all other methods. A view without a declaration needs ``admin``.
"""
from django.db import models

SCOPES = ("read", "write", "admin")
INVALID_SCOPE_CODE = "invalid_api_key_scope"
SCOPE_INSUFFICIENT_CODE = "api_key_scope_insufficient"

# Safe methods need ``read``, all other methods need ``write``.
READ_WRITE = {"GET": "read", "HEAD": "read", "OPTIONS": "read", "*": "write"}


class ApiKeyScope(models.TextChoices):
    READ = "read", "Read"
    WRITE = "write", "Write"
    ADMIN = "admin", "Admin"


def scope_allows(key_scope, needed):
    """Whether a key with ``key_scope`` may do what needs ``needed``. A higher scope includes the lower ones."""
    if key_scope not in SCOPES or needed not in SCOPES:
        return False
    return SCOPES.index(key_scope) >= SCOPES.index(needed)


def required_scope(view, method):
    """The scope a request with ``method`` needs on ``view``. A missing or invalid declaration means ``admin``."""
    declared = getattr(view, "api_key_scope", None)
    if isinstance(declared, dict):
        needed = declared.get(method.upper(), declared.get("*"))
    else:
        needed = declared
    return needed if needed in SCOPES else "admin"
