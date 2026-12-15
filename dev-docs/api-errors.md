# API error format

Every error response below `/api/` is a JSON object with a stable `code`. A client should rely on the code, not on the English text. Every error is a member of `ApiError` in `backend/openinvento/api_errors.py`. A member holds its HTTP status and English default text, and its code is the lowercase name of the member, so this page does not repeat them.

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
- `params`: values that belong in a translated text, for example `{"retry_after": 30}` for `too_many_requests`. Only present when not empty.
- `fields`: one list of `{code, detail}` items per field for validation errors. Only present when not empty.
- `error`: repeats `detail`. It stays during the transition for existing clients.

Field errors of a validation error (`validation_error`) also stay at the top level under their field names, as before, so existing clients keep working.

Errors that an endpoint built by hand before this format keep their old keys too. Each name in `fields` also stands at the top level with the English text, for example `"image": "A required parameter is missing."`. Where an endpoint answered with more data, such as the list `uuids` of inaccessible items, that key stays as well (`old_keys` in `api_error`). The keys of the format itself (`detail`, `code`, `error`, `params`, `fields`) are never replaced. These copies go away together with `error`.

## Default codes

An error without a member of its own gets the name of its HTTP status in lowercase as code, for example `bad_request` (400), `unauthorized` (401), `forbidden` (403), `not_found` (404), `too_many_requests` (429) and `internal_server_error` (500). The text is the reason phrase of the status unless the exception brings its own. Statuses Python does not know fall back to `bad_request` or `internal_server_error`.

## Where the format comes from

- `openinvento.api_errors.exception_handler` is the DRF exception handler. It turns exceptions into the body above.
- `openinvento.middleware.ApiErrorMiddleware` covers everything that does not go through DRF: every response with status 400 or higher below `/api/` gets the format, JSON bodies without a `code` are converted, and HTML error pages become JSON. Streaming responses (such as file downloads) stay as they are.
- A failed CSRF check returns `csrf_failed`. The text names the reason, because the frontend reads it to retry once with a new token.

## Adding an error

1. Add a member to `ApiError` with its HTTP status and an English default text, for example `ITEM_LOCKED = (409, "The item is locked.")`. The code `item_locked` follows from the name. Every member needs a text of its own, a test fails for two members with the same status and text.
2. Raise it in the view: `raise api_error(ApiError.ITEM_LOCKED)`. Pass `params=` for values a client may need. For a missing or invalid parameter, use `required_parameter(name)` or `invalid_parameter(name, **limits)`; for the entry of a single field, `field_error(ApiError.ITEM_LOCKED)`.
3. Test the status and the code, not the English text.

`api_error`, `error_body` and `field_error` accept only `ApiError` members. A plain string raises a `TypeError`, and a test fails if a view passes a string literal. `api_error` returns an `ApiException`.

Response texts of the API are always English. A client translates by `code`.
