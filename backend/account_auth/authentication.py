from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication, SessionAuthentication
from rest_framework.permissions import BasePermission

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


class ApiKeyScopePermission(BasePermission):
    """Check the scope of the key of a request. Requests without a key (a session) are not restricted here."""

    def has_permission(self, request, view):
        key = request.auth
        if not isinstance(key, UserAPIKey):
            return True
        needed = required_scope(view, request.method)
        if scope_allows(key.scope, needed):
            return True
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

    def get_permissions(self):
        return [*super().get_permissions(), ApiKeyScopePermission()]

    def get_authenticate_header(self, request):
        """Advertise the API-key challenge so anonymous API requests get 401."""
        return UserAPIKeyAuthentication().authenticate_header(request)
