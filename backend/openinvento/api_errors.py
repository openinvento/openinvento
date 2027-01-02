"""One error format for the API.

Every error response below ``/api/`` is a JSON object with an English ``detail`` and a stable ``code``. Errors with
parameters carry them in ``params``, errors of single fields carry a code and a text per field in ``fields``.
The code is the only thing a client should rely on. The frontend translates it (``errors.<code>``) and shows
``detail`` as a fallback.

While the frontend is not switched yet, the exception handler repeats ``detail`` as ``error``.

The format comes from the DRF exception handler, plus ``handler404``/``handler500`` for URLs and crashes outside DRF.
Endpoints that still build an error response by hand keep their old body until they are converted.

Every error of the API is a member of ``ApiError``, which holds its HTTP status and its English text. The code is the
lowercase name of the member. A view raises one with ``raise api_error(ApiError.SOME_ERROR)``. Errors without a
member of their own, like a plain 404 or 401, get the name of their HTTP status as code (``not_found``,
``unauthorized``).
"""

from enum import Enum
from http import HTTPStatus

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404, JsonResponse
from django.views import defaults
from django.views.csrf import csrf_failure as django_csrf_failure
from rest_framework import exceptions
from rest_framework.views import exception_handler as drf_exception_handler


class ApiError(Enum):
    """The errors of the API: HTTP status and English default text of each. The code is the lowercase name.

    Every member needs a text of its own: two members with the same status and text would become aliases.
    """

    VALIDATION_ERROR = (400, "The request contains invalid data.")
    CSRF_FAILED = (403, "The CSRF check failed.")

    # Instance administration
    INSTANCE_ADMIN_REQUIRED = (403, "Administrator access is required.")
    CANNOT_REMOVE_OWN_ADMIN = (400, "You cannot remove your own administrator access.")
    CANNOT_DELETE_OWN_ACCOUNT = (400, "You cannot delete your own account.")
    LAST_ADMIN_REQUIRED = (400, "The instance must keep at least one administrator.")
    INVALID_MODULE_LIST = (400, "Provide a list of module names.")
    MODULE_UNAVAILABLE = (400, "One or more modules are unavailable.")
    RELEASE_INFO_UNAVAILABLE = (503, "Could not fetch release information.")

    # Requests of the inventory API
    PARAMETER_REQUIRED = (400, "A required parameter is missing.")
    INVALID_PARAMETER = (400, "A parameter has an invalid value.")
    FILE_REQUIRED = (400, "A file is required.")
    INVALID_IMAGE = (400, "Upload a valid JPEG or PNG image.")
    INVENTORY_NOT_ACCESSIBLE = (400, "Select an inventory you can access.")
    INACCESSIBLE_ITEMS = (400, "Some selected items are invalid or inaccessible.")
    CODE_NOT_FOUND = (404, "No inventory item was found for this code.")
    PRODUCT_NOT_FOUND = (404, "No product was found for this barcode.")
    PROVIDER_NOT_CONFIGURED = (503, "No suitable provider is configured in the inventory settings.")
    PROVIDER_API_KEY_MISSING = (503, "The provider of this inventory has no API key.")
    UPSTREAM_UNREACHABLE = (502, "An external service could not be reached.")
    IMAGE_ANALYSIS_FAILED = (502, "Image analysis failed.")

    # Login
    CREDENTIALS_REQUIRED = (400, "Credentials are required.")
    INVALID_CREDENTIALS = (401, "Invalid credentials.")
    EMAIL_LOGIN_DISABLED = (403, "Email login is disabled for this instance.")
    SIGNUP_DISABLED = (403, "Public signup is disabled for this instance.")

    # Labels. The text names what is in the way, like characters the label font cannot print.
    LABEL_NOT_PRINTABLE = (400, "The label cannot be printed.")
    LABEL_NAME_UNPRINTABLE = (400, "The label font cannot print some characters of the name.")

    # Inventories and uploads
    INVITES_DISABLED = (403, "Inventory user invites are disabled.")
    MANAGED_MEMBERS_FORBIDDEN = (403, "Members of this inventory are managed by single sign-on.")
    FILE_TOO_LARGE = (400, "The file is too large.")

    # Targets of outgoing requests
    TARGET_NOT_ALLOWED = (400, "The target address is not allowed.")
    TARGET_UNRESOLVABLE = (400, "The host name of the target cannot be resolved.")

    # Collections module
    COLLECTION_OWNER_ONLY = (403, "Only the owner of the collection can do this.")
    COLLECTION_READ_ONLY = (
        403,
        "Only the owner can change this collection. Without an owner, a member has to take it over first.",
    )
    COLLECTION_ENTRY_NOT_FOUND = (400, "One of the entries doesn't exist or isn't accessible.")
    COLLECTION_ENTRY_WRONG_INVENTORY = (400, "Entries must belong to the collection's inventory.")
    COLLECTION_ENTRY_TYPE = (400, "Only articles and boxes can be in a collection.")
    COLLECTION_OWNER_NOT_MEMBER = (400, "The new owner must be a member of the inventory.")
    COLLECTION_HAS_OWNER = (409, "The collection already has an owner.")

    def __init__(self, status, detail):
        self.status = status
        self.detail = detail

    @property
    def code(self):
        return self.name.lower()


def _api_error(error):
    """Only ``ApiError`` members are accepted, so a mistyped error fails early."""
    if not isinstance(error, ApiError):
        raise TypeError(f"Expected an ApiError, got {error!r}.")
    return error


def status_for(status):
    """The HTTP status of an error without a member of its own. Unknown statuses count as 400 or 500."""
    try:
        return HTTPStatus(status)
    except ValueError:
        return HTTPStatus.INTERNAL_SERVER_ERROR if status >= 500 else HTTPStatus.BAD_REQUEST


class ApiException(exceptions.APIException):
    """An exception for a member of ``ApiError``, with optional parameters and optional field errors."""

    def __init__(self, error, detail=None, params=None, fields=None):
        self.error = _api_error(error)
        self.status_code = error.status
        self.params = params
        self.fields = fields
        self.detail_text = detail if detail is not None else error.detail
        super().__init__(detail=self.detail_text, code=error.code)


def api_error(error, detail=None, params=None, fields=None):
    """Build an exception for ``raise api_error(ApiError.SOME_ERROR)``. Anything but an ``ApiError`` raises a TypeError."""
    return ApiException(error, detail, params, fields)


def field_error(error):
    """The ``fields`` entry of one field with this error."""
    _api_error(error)
    return [{"code": error.code, "detail": error.detail}]


def required_parameter(name):
    """A required parameter, query parameter or field of the request is missing."""
    return api_error(
        ApiError.PARAMETER_REQUIRED,
        params={"parameter": name},
        fields={name: field_error(ApiError.PARAMETER_REQUIRED)},
    )


def invalid_parameter(name, **params):
    """A parameter has a value the endpoint does not accept. Further parameters name the limits."""
    return api_error(
        ApiError.INVALID_PARAMETER,
        params={"parameter": name, **params},
        fields={name: field_error(ApiError.INVALID_PARAMETER)},
    )


def _body(code, detail, params, fields):
    body = {"detail": detail, "code": code}
    if params:
        body["params"] = params
    if fields:
        body["fields"] = fields
    return body


def error_body(error, detail=None, params=None, fields=None):
    """The JSON body of an error response for a member of ``ApiError``."""
    _api_error(error)
    return _body(error.code, detail if detail is not None else error.detail, params, fields)


def status_body(status, detail=None, params=None, fields=None):
    """The JSON body of an error response without a member of its own. The code is the name of the HTTP status."""
    http_status = status_for(status)
    return _body(http_status.name.lower(), detail if detail is not None else http_status.phrase, params, fields)


def _field_errors(value):
    """Turn the full details of a DRF validation error into ``{"code": ..., "detail": ...}`` items."""
    if isinstance(value, dict) and set(value) == {"message", "code"} and all(isinstance(item, str) for item in value.values()):
        return {"code": str(value["code"]), "detail": str(value["message"])}
    if isinstance(value, dict):
        return {key: _field_errors(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_field_errors(item) for item in value]
    return {"code": "invalid", "detail": str(value)}


def _validation_body(exc):
    details = exc.get_full_details()
    if isinstance(details, dict):
        fields = {key: item if isinstance(item, list) else [item] for key, item in _field_errors(details).items()}
    else:
        fields = {"non_field_errors": _field_errors(details if isinstance(details, list) else [details])}
    return error_body(ApiError.VALIDATION_ERROR, fields=fields)


def _body_from_exception(exc):
    if isinstance(exc, ApiException):
        return error_body(exc.error, exc.detail_text, exc.params, exc.fields)
    if isinstance(exc, exceptions.ValidationError):
        return _validation_body(exc)
    if isinstance(exc, exceptions.Throttled):
        wait = int(exc.wait) if exc.wait else None
        return status_body(exc.status_code, params={"retry_after": wait} if wait else None)
    if isinstance(exc, exceptions.PermissionDenied) and str(exc.detail).startswith("CSRF Failed"):
        # The text names the reason, for example a rejected origin. The frontend reads it.
        return error_body(ApiError.CSRF_FAILED, str(exc.detail))
    return status_body(exc.status_code, exc.detail if isinstance(exc.detail, str) else None)


def exception_handler(exc, context):
    """DRF exception handler: the default handling with the body of the format above."""
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    body = _body_from_exception(exc)
    # The frontend reads "error" until it reads the code. This is the only place that adds it.
    body["error"] = body["detail"]
    response.data = body
    return response


def csrf_failure(request, reason=""):
    """View for a failed CSRF check of Django: JSON below /api/, Django's page elsewhere."""
    if request.path.startswith("/api/"):
        # The frontend recognises "CSRF verification failed" and retries once with a new token.
        detail = f"CSRF verification failed. {reason}".strip()
        return JsonResponse(error_body(ApiError.CSRF_FAILED, detail), status=403)
    return django_csrf_failure(request, reason=reason)


def handler404(request, exception=None):
    """404 of Django, for URLs no view answers: JSON below /api/, Django's page elsewhere."""
    if request.path.startswith("/api/"):
        return JsonResponse(status_body(404), status=404)
    return defaults.page_not_found(request, exception)


def handler500(request):
    """500 of Django, for crashes outside DRF: JSON below /api/, Django's page elsewhere."""
    if request.path.startswith("/api/"):
        return JsonResponse(status_body(500), status=500)
    return defaults.server_error(request)
