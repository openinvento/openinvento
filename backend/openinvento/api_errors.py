"""One error format for the API.

Every error response below ``/api/`` is a JSON object with an English ``detail`` and a stable ``code``. Errors with
parameters carry them in ``params``, errors of single fields carry a code and a text per field in ``fields``.
The code is the only thing a client should rely on. The frontend translates it (``errors.<code>``) and shows
``detail`` as a fallback.

While the frontend is not switched yet, ``error`` repeats ``detail`` and the field errors of a validation error also
stay at the top level under their field names.

All codes are members of ``ErrorCode`` with an entry in ``API_ERRORS``. A view raises one of them with
``raise api_error(ErrorCode.SOME_CODE)``.
"""

from dataclasses import dataclass
from enum import StrEnum

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404, JsonResponse
from django.views.csrf import csrf_failure as django_csrf_failure
from rest_framework import exceptions
from rest_framework.views import exception_handler as drf_exception_handler


class ErrorCode(StrEnum):
    """The stable codes of API errors. Each code has an entry in ``API_ERRORS``."""

    # Default codes of the HTTP statuses
    VALIDATION_ERROR = "validation_error"
    BAD_REQUEST = "bad_request"
    NOT_AUTHENTICATED = "not_authenticated"
    PERMISSION_DENIED = "permission_denied"
    CSRF_FAILED = "csrf_failed"
    NOT_FOUND = "not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    NOT_ACCEPTABLE = "not_acceptable"
    CONFLICT = "conflict"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"
    RATE_LIMITED = "rate_limited"
    SERVER_ERROR = "server_error"
    SERVICE_UNAVAILABLE = "service_unavailable"

    # Instance administration
    INSTANCE_ADMIN_REQUIRED = "instance_admin_required"
    CANNOT_REMOVE_OWN_ADMIN = "cannot_remove_own_admin"
    CANNOT_DELETE_OWN_ACCOUNT = "cannot_delete_own_account"
    LAST_ADMIN_REQUIRED = "last_admin_required"
    INVALID_MODULE_LIST = "invalid_module_list"
    MODULE_UNAVAILABLE = "module_unavailable"
    RELEASE_INFO_UNAVAILABLE = "release_info_unavailable"

    # Requests of the inventory API
    PARAMETER_REQUIRED = "parameter_required"
    INVALID_PARAMETER = "invalid_parameter"
    FILE_REQUIRED = "file_required"
    INVALID_IMAGE = "invalid_image"
    INVENTORY_NOT_ACCESSIBLE = "inventory_not_accessible"
    INACCESSIBLE_ITEMS = "inaccessible_items"
    CODE_NOT_FOUND = "code_not_found"
    PRODUCT_NOT_FOUND = "product_not_found"
    PROVIDER_NOT_CONFIGURED = "provider_not_configured"
    PROVIDER_API_KEY_MISSING = "provider_api_key_missing"
    UPSTREAM_UNREACHABLE = "upstream_unreachable"
    IMAGE_ANALYSIS_FAILED = "image_analysis_failed"

    # Login
    CREDENTIALS_REQUIRED = "credentials_required"
    INVALID_CREDENTIALS = "invalid_credentials"
    EMAIL_LOGIN_DISABLED = "email_login_disabled"
    SIGNUP_DISABLED = "signup_disabled"

    # Inventories and uploads
    INVITES_DISABLED = "invites_disabled"
    MANAGED_MEMBERS_FORBIDDEN = "managed_members_forbidden"
    FILE_TOO_LARGE = "file_too_large"

    # Targets of outgoing requests
    TARGET_NOT_ALLOWED = "target_not_allowed"
    TARGET_UNRESOLVABLE = "target_unresolvable"


@dataclass(frozen=True)
class ErrorDefinition:
    code: ErrorCode
    status: int
    detail: str


def _definitions(*entries):
    return {code: ErrorDefinition(code, status, detail) for code, status, detail in entries}


# code, HTTP status, English default text
API_ERRORS = _definitions(
    # Default codes of the HTTP statuses
    (ErrorCode.VALIDATION_ERROR, 400, "The request contains invalid data."),
    (ErrorCode.BAD_REQUEST, 400, "The request could not be processed."),
    (ErrorCode.NOT_AUTHENTICATED, 401, "Authentication is required."),
    (ErrorCode.PERMISSION_DENIED, 403, "You do not have permission to perform this action."),
    (ErrorCode.CSRF_FAILED, 403, "The CSRF check failed."),
    (ErrorCode.NOT_FOUND, 404, "Not found."),
    (ErrorCode.METHOD_NOT_ALLOWED, 405, "This method is not allowed."),
    (ErrorCode.NOT_ACCEPTABLE, 406, "The requested format is not available."),
    (ErrorCode.CONFLICT, 409, "The request conflicts with the current state."),
    (ErrorCode.PAYLOAD_TOO_LARGE, 413, "The request is too large."),
    (ErrorCode.UNSUPPORTED_MEDIA_TYPE, 415, "This media type is not supported."),
    (ErrorCode.RATE_LIMITED, 429, "Too many requests. Try again later."),
    (ErrorCode.SERVER_ERROR, 500, "The server could not process the request."),
    (ErrorCode.SERVICE_UNAVAILABLE, 503, "The service is not available."),
    # Instance administration
    (ErrorCode.INSTANCE_ADMIN_REQUIRED, 403, "Administrator access is required."),
    (ErrorCode.CANNOT_REMOVE_OWN_ADMIN, 400, "You cannot remove your own administrator access."),
    (ErrorCode.CANNOT_DELETE_OWN_ACCOUNT, 400, "You cannot delete your own account."),
    (ErrorCode.LAST_ADMIN_REQUIRED, 400, "The instance must keep at least one administrator."),
    (ErrorCode.INVALID_MODULE_LIST, 400, "Provide a list of module names."),
    (ErrorCode.MODULE_UNAVAILABLE, 400, "One or more modules are unavailable."),
    (ErrorCode.RELEASE_INFO_UNAVAILABLE, 503, "Could not fetch release information."),
    # Requests of the inventory API
    (ErrorCode.PARAMETER_REQUIRED, 400, "A required parameter is missing."),
    (ErrorCode.INVALID_PARAMETER, 400, "A parameter has an invalid value."),
    (ErrorCode.FILE_REQUIRED, 400, "A file is required."),
    (ErrorCode.INVALID_IMAGE, 400, "Upload a valid JPEG or PNG image."),
    (ErrorCode.INVENTORY_NOT_ACCESSIBLE, 400, "Select an inventory you can access."),
    (ErrorCode.INACCESSIBLE_ITEMS, 400, "Some selected items are invalid or inaccessible."),
    (ErrorCode.CODE_NOT_FOUND, 404, "No inventory item was found for this code."),
    (ErrorCode.PRODUCT_NOT_FOUND, 404, "No product was found for this barcode."),
    (ErrorCode.PROVIDER_NOT_CONFIGURED, 503, "No suitable provider is configured in the inventory settings."),
    (ErrorCode.PROVIDER_API_KEY_MISSING, 503, "The provider of this inventory has no API key."),
    (ErrorCode.UPSTREAM_UNREACHABLE, 502, "An external service could not be reached."),
    (ErrorCode.IMAGE_ANALYSIS_FAILED, 502, "Image analysis failed."),
    # Login
    (ErrorCode.CREDENTIALS_REQUIRED, 400, "Credentials are required."),
    (ErrorCode.INVALID_CREDENTIALS, 401, "Invalid credentials."),
    (ErrorCode.EMAIL_LOGIN_DISABLED, 403, "Email login is disabled for this instance."),
    (ErrorCode.SIGNUP_DISABLED, 403, "Public signup is disabled for this instance."),
    # Inventories and uploads
    (ErrorCode.INVITES_DISABLED, 403, "Inventory user invites are disabled."),
    (ErrorCode.MANAGED_MEMBERS_FORBIDDEN, 403, "Members of this inventory are managed by single sign-on."),
    (ErrorCode.FILE_TOO_LARGE, 400, "The file is too large."),
    # Targets of outgoing requests
    (ErrorCode.TARGET_NOT_ALLOWED, 400, "The target address is not allowed."),
    (ErrorCode.TARGET_UNRESOLVABLE, 400, "The host name of the target cannot be resolved."),
)

def _definition(code):
    """The definition of a code. Only ``ErrorCode`` members are accepted, so a mistyped code fails early."""
    if not isinstance(code, ErrorCode):
        raise TypeError(f"Expected an ErrorCode, got {code!r}.")
    return API_ERRORS[code]


DEFAULT_CODE_BY_STATUS = {
    400: ErrorCode.BAD_REQUEST,
    401: ErrorCode.NOT_AUTHENTICATED,
    403: ErrorCode.PERMISSION_DENIED,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    406: ErrorCode.NOT_ACCEPTABLE,
    409: ErrorCode.CONFLICT,
    413: ErrorCode.PAYLOAD_TOO_LARGE,
    415: ErrorCode.UNSUPPORTED_MEDIA_TYPE,
    429: ErrorCode.RATE_LIMITED,
    500: ErrorCode.SERVER_ERROR,
    503: ErrorCode.SERVICE_UNAVAILABLE,
}


def default_code_for_status(status):
    """The code an error response gets when nothing more specific is known."""
    if status in DEFAULT_CODE_BY_STATUS:
        return DEFAULT_CODE_BY_STATUS[status]
    return ErrorCode.SERVER_ERROR if status >= 500 else ErrorCode.BAD_REQUEST


class ApiError(exceptions.APIException):
    """An error with a code from API_ERRORS, optional parameters and optional field errors."""

    def __init__(self, code, detail=None, params=None, fields=None, old_keys=None):
        definition = _definition(code)
        self.code = code
        self.status_code = definition.status
        self.params = params
        self.fields = fields
        self.old_keys = old_keys
        self.detail_text = detail if detail is not None else definition.detail
        super().__init__(detail=self.detail_text, code=code)


def api_error(code, detail=None, params=None, fields=None, old_keys=None):
    """Build an error for ``raise api_error(ErrorCode.SOME_CODE)``. Anything but an ``ErrorCode`` raises a TypeError.

    ``old_keys`` are further top-level keys of the body an endpoint answered with before this format, kept for the
    transition (see ``_with_old_keys``).
    """
    return ApiError(code, detail, params, fields, old_keys)


def field_error(code):
    """The ``fields`` entry of one field with this code."""
    return [{"code": code.value, "detail": _definition(code).detail}]


def required_parameter(name):
    """A required parameter, query parameter or field of the request is missing."""
    return api_error(
        ErrorCode.PARAMETER_REQUIRED,
        params={"parameter": name},
        fields={name: field_error(ErrorCode.PARAMETER_REQUIRED)},
    )


def invalid_parameter(name, **params):
    """A parameter has a value the endpoint does not accept. Further parameters name the limits."""
    return api_error(
        ErrorCode.INVALID_PARAMETER,
        params={"parameter": name, **params},
        fields={name: field_error(ErrorCode.INVALID_PARAMETER)},
    )


def error_body(code, detail=None, params=None, fields=None):
    """The JSON body of an error response."""
    text = detail if detail is not None else _definition(code).detail
    body = {"detail": text, "code": code.value, "error": text}
    if params:
        body["params"] = params
    if fields:
        body["fields"] = fields
    return body


FORMAT_KEYS = frozenset({"detail", "code", "error", "params", "fields"})


def _with_old_keys(body, fields, old_keys):
    """Keep the keys that endpoints built by hand before this format answered with, like ``error``.

    Each field name also stands at the top level with the English text, as in ``{"image": "..."}``, and ``old_keys``
    are added as they are. Keys of the format are never replaced. Validation errors keep their own old shape instead.
    """
    for name, items in (fields or {}).items():
        if name not in FORMAT_KEYS and items:
            body.setdefault(name, items[0]["detail"])
    for name, value in (old_keys or {}).items():
        if name not in FORMAT_KEYS:
            body.setdefault(name, value)
    return body


def _field_errors(value):
    """Turn the full details of a DRF validation error into ``{"code": ..., "detail": ...}`` items."""
    if isinstance(value, dict) and set(value) == {"message", "code"}:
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
    body = error_body(ErrorCode.VALIDATION_ERROR, fields=fields)
    if isinstance(exc.detail, dict):
        for key, value in exc.detail.items():
            body.setdefault(key, value)  # old shape, for clients that are not switched yet
    return body


def _plain_text(exc, code):
    return exc.detail if isinstance(exc.detail, str) else _definition(code).detail


def _body_from_exception(exc):
    if isinstance(exc, ApiError):
        return _with_old_keys(error_body(exc.code, exc.detail_text, exc.params, exc.fields), exc.fields, exc.old_keys)
    if isinstance(exc, exceptions.ValidationError):
        return _validation_body(exc)
    if isinstance(exc, exceptions.Throttled):
        wait = int(exc.wait) if exc.wait else None
        return error_body(ErrorCode.RATE_LIMITED, params={"retry_after": wait} if wait else None)
    if isinstance(exc, exceptions.PermissionDenied) and str(exc.detail).startswith("CSRF Failed"):
        # The text names the reason, for example a rejected origin. The frontend reads it.
        return error_body(ErrorCode.CSRF_FAILED, str(exc.detail))
    code = default_code_for_status(exc.status_code)
    return error_body(code, _plain_text(exc, code))


def exception_handler(exc, context):
    """DRF exception handler: the default handling with the body of the format above."""
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    response.data = _body_from_exception(exc)
    return response


def csrf_failure(request, reason=""):
    """View for a failed CSRF check of Django: JSON below /api/, Django's page elsewhere."""
    if request.path.startswith("/api/"):
        # The frontend recognises "CSRF verification failed" and retries once with a new token.
        detail = f"CSRF verification failed. {reason}".strip()
        return JsonResponse(error_body(ErrorCode.CSRF_FAILED, detail), status=403)
    return django_csrf_failure(request, reason=reason)
