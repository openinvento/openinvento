"""Gives all error responses below /api/ the format of api_errors.py (spec platform-conformance, Requirement 2.9)."""

import json

from .api_errors import default_code_for_status, error_body

NEW_KEYS = {"detail", "code", "error", "params", "fields"}


def _field_items(value):
    if isinstance(value, dict):
        return {key: _field_items(item) for key, item in value.items()}
    values = value if isinstance(value, list) else [value]
    return [{"code": "invalid", "detail": str(item)} for item in values]


def _body_from_legacy(body, status, retry_after):
    """Build the new body for an error that a view built by hand, for example {"error": "..."}."""
    text = body.get("detail") if isinstance(body.get("detail"), str) else body.get("error")
    text = text if isinstance(text, str) else None
    others = {key: value for key, value in body.items() if key not in NEW_KEYS}
    if others and status == 400:
        fields = {key: _field_items(value) for key, value in others.items()}
        built = error_body("validation_error", text, fields=fields)
    else:
        params = {"retry_after": int(retry_after)} if status == 429 and str(retry_after or "").isdigit() else None
        built = error_body(default_code_for_status(status), text, params=params)
    for key, value in body.items():
        built.setdefault(key, value)  # keep the old keys for clients that are not switched yet
    return built


class ApiErrorMiddleware:
    """Rewrites error responses of /api/: JSON bodies without a code, and the error pages of Django."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not request.path.startswith("/api/") or response.status_code < 400 or getattr(response, "streaming", False):
            return response
        body = self.new_body(response)
        if body is not None:
            content = json.dumps(body).encode("utf-8")
            response.content = content
            response["Content-Type"] = "application/json"
            response["Content-Length"] = str(len(content))
        return response

    @staticmethod
    def new_body(response):
        status = response.status_code
        if "json" not in response.get("Content-Type", ""):
            return error_body(default_code_for_status(status))
        try:
            body = json.loads(response.content)
        except ValueError:
            return error_body(default_code_for_status(status))
        if not isinstance(body, dict):
            return error_body(default_code_for_status(status), fields={"non_field_errors": _field_items(body)})
        if "code" in body and "detail" in body:
            return None if "error" in body else {**body, "error": body["detail"]}
        return _body_from_legacy(body, status, response.get("Retry-After"))
