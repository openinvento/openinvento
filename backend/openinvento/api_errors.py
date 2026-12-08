"""One error format for the API.

Every error response below ``/api/`` is a JSON object with an English ``detail`` and a stable ``code``. Errors with
parameters carry them in ``params``, errors of single fields carry a code and a text per field in ``fields``.
The code is the only thing a client should rely on. The frontend translates it (``errors.<code>``) and shows
``detail`` as a fallback.

While the frontend is not switched yet, ``error`` repeats ``detail`` and the field errors of a validation error also
stay at the top level under their field names.

All codes are listed in ``API_ERRORS``. A new endpoint uses a code from this list (``raise api_error("code")``).
"""

from dataclasses import dataclass

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404, JsonResponse
from django.views.csrf import csrf_failure as django_csrf_failure
from rest_framework import exceptions
from rest_framework.views import exception_handler as drf_exception_handler


@dataclass(frozen=True)
class ErrorDefinition:
    code: str
    status: int
    detail: str


def _definitions(*entries):
    return {code: ErrorDefinition(code, status, detail) for code, status, detail in entries}


# code, HTTP status, English default text
API_ERRORS = _definitions(
    # Default codes of the HTTP statuses
    ("validation_error", 400, "The request contains invalid data."),
    ("bad_request", 400, "The request could not be processed."),
    ("not_authenticated", 401, "Authentication is required."),
    ("permission_denied", 403, "You do not have permission to perform this action."),
    ("csrf_failed", 403, "The CSRF check failed."),
    ("not_found", 404, "Not found."),
    ("method_not_allowed", 405, "This method is not allowed."),
    ("not_acceptable", 406, "The requested format is not available."),
    ("conflict", 409, "The request conflicts with the current state."),
    ("payload_too_large", 413, "The request is too large."),
    ("unsupported_media_type", 415, "This media type is not supported."),
    ("rate_limited", 429, "Too many requests. Try again later."),
    ("server_error", 500, "The server could not process the request."),
    ("service_unavailable", 503, "The service is not available."),
    # Instance administration
    ("instance_admin_required", 403, "Administrator access is required."),
    ("cannot_remove_own_admin", 400, "You cannot remove your own administrator access."),
    ("cannot_delete_own_account", 400, "You cannot delete your own account."),
    ("last_admin_required", 400, "The instance must keep at least one administrator."),
    ("invalid_module_list", 400, "Provide a list of module names."),
    ("module_unavailable", 400, "One or more modules are unavailable."),
    ("release_info_unavailable", 503, "Could not fetch release information."),
    # Requests of the inventory API
    ("parameter_required", 400, "A required parameter is missing."),
    ("invalid_parameter", 400, "A parameter has an invalid value."),
    ("file_required", 400, "A file is required."),
    ("invalid_image", 400, "Upload a valid JPEG or PNG image."),
    ("inventory_not_accessible", 400, "Select an inventory you can access."),
    ("inaccessible_items", 400, "Some selected items are invalid or inaccessible."),
    ("code_not_found", 404, "No inventory item was found for this code."),
    ("product_not_found", 404, "No product was found for this barcode."),
    ("provider_not_configured", 503, "No suitable provider is configured in the inventory settings."),
    ("provider_api_key_missing", 503, "The provider of this inventory has no API key."),
    ("upstream_unreachable", 502, "An external service could not be reached."),
    ("image_analysis_failed", 502, "Image analysis failed."),
    # Login
    ("credentials_required", 400, "Credentials are required."),
    ("invalid_credentials", 401, "Invalid credentials."),
    # Inventories and uploads
    ("invites_disabled", 403, "Inventory user invites are disabled."),
    ("managed_members_forbidden", 403, "Members of this inventory are managed by single sign-on."),
    ("file_too_large", 400, "The file is too large."),
    # Targets of outgoing requests
    ("target_not_allowed", 400, "The target address is not allowed."),
    ("target_unresolvable", 400, "The host name of the target cannot be resolved."),
)

DEFAULT_CODE_BY_STATUS = {
    400: "bad_request", 401: "not_authenticated", 403: "permission_denied", 404: "not_found",
    405: "method_not_allowed", 406: "not_acceptable", 409: "conflict", 413: "payload_too_large",
    415: "unsupported_media_type", 429: "rate_limited", 500: "server_error", 503: "service_unavailable",
}


def default_code_for_status(status):
    """The code an error response gets when nothing more specific is known."""
    if status in DEFAULT_CODE_BY_STATUS:
        return DEFAULT_CODE_BY_STATUS[status]
    return "server_error" if status >= 500 else "bad_request"


class ApiError(exceptions.APIException):
    """An error with a code from API_ERRORS, optional parameters and optional field errors."""

    def __init__(self, code, detail=None, params=None, fields=None, old_keys=None):
        definition = API_ERRORS[code]
        self.code = code
        self.status_code = definition.status
        self.params = params
        self.fields = fields
        self.old_keys = old_keys
        self.detail_text = detail if detail is not None else definition.detail
        super().__init__(detail=self.detail_text, code=code)


def api_error(code, detail=None, params=None, fields=None, old_keys=None):
    """Build an error for ``raise api_error("code")``. An unknown code raises a KeyError.

    ``old_keys`` are further top-level keys of the body an endpoint answered with before this format, kept for the
    transition (see ``_with_old_keys``).
    """
    return ApiError(code, detail, params, fields, old_keys)


def _field_error(code):
    return [{"code": code, "detail": API_ERRORS[code].detail}]


def required_parameter(name):
    """A required parameter, query parameter or field of the request is missing."""
    return api_error("parameter_required", params={"parameter": name}, fields={name: _field_error("parameter_required")})


def invalid_parameter(name, **params):
    """A parameter has a value the endpoint does not accept. Further parameters name the limits."""
    return api_error(
        "invalid_parameter", params={"parameter": name, **params}, fields={name: _field_error("invalid_parameter")},
    )


def error_body(code, detail=None, params=None, fields=None):
    """The JSON body of an error response."""
    text = detail if detail is not None else API_ERRORS[code].detail
    body = {"detail": text, "code": code, "error": text}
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
    body = error_body("validation_error", fields=fields)
    if isinstance(exc.detail, dict):
        for key, value in exc.detail.items():
            body.setdefault(key, value)  # old shape, for clients that are not switched yet
    return body


def _plain_text(exc, code):
    return exc.detail if isinstance(exc.detail, str) else API_ERRORS[code].detail


def _body_from_exception(exc):
    if isinstance(exc, ApiError):
        return _with_old_keys(error_body(exc.code, exc.detail_text, exc.params, exc.fields), exc.fields, exc.old_keys)
    if isinstance(exc, exceptions.ValidationError):
        return _validation_body(exc)
    if isinstance(exc, exceptions.Throttled):
        wait = int(exc.wait) if exc.wait else None
        return error_body("rate_limited", params={"retry_after": wait} if wait else None)
    if isinstance(exc, exceptions.PermissionDenied) and str(exc.detail).startswith("CSRF Failed"):
        # The text names the reason, for example a rejected origin. The frontend reads it.
        return error_body("csrf_failed", str(exc.detail))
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
        return JsonResponse(error_body("csrf_failed", detail), status=403)
    return django_csrf_failure(request, reason=reason)
