# API key scopes

An API key has one of three scopes. The scope limits what a script can do with the key, so a leaked key does as little harm as possible. This page records the rules and the reasons behind them. The code is in `backend/account_auth/api_key_scopes.py` and `backend/account_auth/authentication.py`.

## Scopes

The scopes are ordered. A higher scope includes the lower ones.

| Scope | Allows |
| --- | --- |
| `read` | Safe requests (`GET`, `HEAD`, `OPTIONS`) on the views that accept keys. It also covers the `POST` requests that only look something up or render a document: code lookup, PDF rendering, label printer images and barcode lookup. |
| `write` | Everything in `read`, creating an inventory, and creating, changing and deleting entries, categories, category fields, tags, attachments, public page settings and provider settings, lending and returning entries, and marking notifications as read. It also covers the inventory import, the image import, the AI quick creation, which only returns a draft, and the AI chat, which can change entries. |
| `admin` | Everything in `write`, listing, adding and removing members of an inventory, reading, renaming and deleting an inventory, and managing the AI assistant settings, the MCP settings and the MCP access tokens of an inventory. |

Key management, user management, instance settings, the instance backup and the version check never accept keys. They need a session, whatever the scope.

A scope only applies to requests with a key. Sessions are not restricted. A key never reaches more than its owner: it sees only the inventories the owner is a member of. The exceptions are those of the owner: the key of an instance administrator may delete an inventory managed by single sign-on without being a member, and reads the metrics of all inventories.

## Why these rules

- **Three fixed levels.** A user chooses between look, work and manage. A free list of rights would be harder to explain and to test.
- **Members need `admin`.** A key that can add a member gives an attacker access that survives the revocation of the key. The member list also shows the e-mail addresses of all users on the instance, so even reading it needs `admin`.
- **MCP access tokens need `admin`.** A token is a credential of its own, so one created with a leaked key would keep working after the key is revoked.
- **Existing keys became `write`.** That is exactly what they could do before, so no script breaks. The provider settings stay in `write`, although they hold secrets. This is a known risk and a candidate for a later change with a notice.
- **A key created without a scope gets `write`.** This keeps scripts that create keys working. The settings page selects `read` first.
- **A view without a declaration needs `admin`.** A forgotten declaration closes a function instead of opening it.

## Using the API

Keys are created and changed with a session under `/api/api-keys/`. A key cannot create a key or change its own scope.

- `POST /api/api-keys/` takes `name` and the optional `scope` (`read`, `write` or `admin`, default `write`).
- `PATCH /api/api-keys/<id>/` takes `name` and `scope`. The new scope applies to the next request.
- The responses of listing, creating and renaming contain `scope`.

Errors carry a stable `code`, as in the rest of the API:

| Situation | Status | Code |
| --- | --- | --- |
| Unknown scope when creating or changing a key | 400 | `invalid_api_key_scope` |
| The scope of the key is too low for the request | 403 | `api_key_scope_insufficient`, `params.required` names the needed scope |

A rejected request changes nothing. Missing, wrong, revoked and expired keys still answer with 401.

## Adding a view that accepts keys

A view that uses `StandardOrAPIKeyAuthMixin` sets `api_key_scope`:

- one name (`"read"`, `"write"` or `"admin"`) for all methods, or
- a mapping from the HTTP method to a name, with `"*"` for all other methods, or
- `READ_WRITE`, which means safe methods need `read` and all others need `write`.

Choose the lowest scope that is safe. Do not let a key reach anything that lets it widen its own permissions, such as members or key management. A test goes through the URL patterns and fails for a view that accepts keys without a declaration.
