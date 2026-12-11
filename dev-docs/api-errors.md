# API error format

Every error response below `/api/` is a JSON object with a stable `code`. A client should rely on the code, not on the English text. The codes are the members of `ErrorCode` in `backend/openinvento/api_errors.py`, and `API_ERRORS` gives each one its HTTP status and English default text, so this page does not repeat them.

## Response body

```json
{
  "detail": "A parameter has an invalid value.",
  "code": "invalid_parameter",
  "params": {"parameter": "count"},
  "fields": {"count": [{"code": "invalid_parameter", "detail": "A parameter has an invalid value."}]},
  "error": "A parameter has an invalid value."
}
```

- `detail`: English text. Use it only as a fallback when a client does not know the code.
- `code`: stable identifier of the error.
- `params`: values that belong in a translated text, for example `{"retry_after": 30}` for `rate_limited`. Only present when not empty.
- `fields`: one list of `{code, detail}` items per field for validation errors. Only present when not empty.
- `error`: repeats `detail`. It stays during the transition for existing clients.

Field errors of a validation error (`validation_error`) also stay at the top level under their field names, as before, so existing clients keep working.

Errors that an endpoint built by hand before this format keep their old keys too. Each name in `fields` also stands at the top level with the English text, for example `"image": "A required parameter is missing."`. Where an endpoint answered with more data, such as the list `uuids` of inaccessible items, that key stays as well (`old_keys` in `api_error`). The keys of the format itself (`detail`, `code`, `error`, `params`, `fields`) are never replaced. These copies go away together with `error`.

## Default codes

An error without a more specific code gets the code of its HTTP status: `bad_request` (400), `not_authenticated` (401), `permission_denied` (403), `not_found` (404), `method_not_allowed` (405), `not_acceptable` (406), `conflict` (409), `payload_too_large` (413), `unsupported_media_type` (415), `rate_limited` (429), `server_error` (500) and `service_unavailable` (503). Other statuses fall back to `bad_request` or `server_error`.

## Where the format comes from

- `openinvento.api_errors.exception_handler` is the DRF exception handler. It turns exceptions into the body above.
- `openinvento.middleware.ApiErrorMiddleware` covers everything that does not go through DRF: every response with status 400 or higher below `/api/` gets the format, JSON bodies without a `code` are converted, and HTML error pages become JSON. Streaming responses (such as file downloads) stay as they are.
- A failed CSRF check returns `csrf_failed`. The text names the reason, because the frontend reads it to retry once with a new token.

## Adding an error

1. Add a member to `ErrorCode`, for example `ITEM_LOCKED = "item_locked"`, and an entry for it in `API_ERRORS` with its HTTP status and an English default text. A test checks that both lists match.
2. Raise it in the view: `raise api_error(ErrorCode.ITEM_LOCKED)`. Pass `params=` for values a client may need. For a missing or invalid parameter, use `required_parameter(name)` or `invalid_parameter(name, **limits)`; for the entry of a single field, `field_error(ErrorCode.ITEM_LOCKED)`.
3. Test the status and the code, not the English text.

`api_error`, `error_body` and `field_error` accept only `ErrorCode` members. A plain string raises a `TypeError`, and a test fails if a view passes a string literal.

Response texts of the API are always English. A client translates by `code`.
