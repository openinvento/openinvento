from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication, SessionAuthentication

from openinvento.api_errors import ApiError, api_error

from .api_key_scopes import required_scope, scope_allows
from .models import UserAPIKey

# Additional authentication classes can be added here in the future if needed.

# Session Auth is already handled by Django's built-in authentication system

# API key auth
class UserAPIKeyAuthentication(BaseAuthentication):
    """Authenticate ``Authorization: Api-Key <key>`` as its owning user."""

    keyword = b"api-key"

    def authenticate(self, request):
        auth = request.META.get("HTTP_AUTHORIZATION", "").split()
        if not auth or auth[0].lower().encode() != self.keyword:
            return None
        if len(auth) != 2:
            raise exceptions.AuthenticationFailed("Invalid API key header.")

        try:
            key = UserAPIKey.objects.get_from_key(auth[1]) # Fetch the API key from the database
        except UserAPIKey.DoesNotExist:
            raise exceptions.AuthenticationFailed("Invalid, revoked, or expired API key.")
        if key.has_expired:
            raise exceptions.AuthenticationFailed("Invalid, revoked, or expired API key.")
        if not key.user.is_active:
            raise exceptions.AuthenticationFailed("User inactive or deleted.")

        return (key.user, key)

    def authenticate_header(self, request):
        return "Api-Key"


def check_api_key_scope(request, view):
    """Refuse the request if its key doesn't have the scope the view needs. A session is not restricted here."""
    key = request.auth
    if not isinstance(key, UserAPIKey):
        return
    needed = required_scope(view, request.method)
    if not scope_allows(key.scope, needed):
        raise api_error(
            ApiError.API_KEY_SCOPE_INSUFFICIENT,
            f"This API key has the scope {key.scope!r}, the request needs {needed!r}.",
            params={"scope": key.scope, "required": needed},
        )


class StandardOrAPIKeyAuthMixin:
    """Opt a view into API-key authentication while retaining session auth.

    A view that uses it declares the scope it needs in ``api_key_scope`` (see api_key_scopes.py).
    """

    authentication_classes = (SessionAuthentication, UserAPIKeyAuthentication)
    api_key_scope = None

    def check_permissions(self, request):
        # Not in get_permissions(): the system check for modules (modules/checks.py) can't follow
        # a view that overrides it and would count every view with this mixin as anonymous.
        super().check_permissions(request)
        check_api_key_scope(request, self)

    def get_authenticate_header(self, request):
        """Advertise the API-key challenge so anonymous API requests get 401."""
        return UserAPIKeyAuthentication().authenticate_header(request)
