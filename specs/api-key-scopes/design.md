# Design Document

## Overview

A key gets a field `scope`. A permission class compares the scope of the key of the request with the scope that the view needs. Views that accept keys declare the scope as a class attribute. The key endpoints, the members and the management of an inventory change as described below. The Frontend gets a selection of the scope when a key is created.

Decisions:

- Three levels in a fixed order, because a user chooses between "look", "work" and "manage", and a free list of rights would be hard to explain and to test.
- Existing keys become `write`, because that is exactly what they can do today. No function moves to a higher scope, so no existing script breaks. The provider settings stay in `write` for this reason, even though they hold secrets. This is a known risk and a candidate for a later change with a notice.
- A key that is created without a scope gets `write`, so that scripts keep working. The Frontend selects `read` first.
- A view without a declaration is `admin`, so a forgotten declaration closes a function instead of opening it.
- Members and the management of an inventory need `admin`. The list of members shows the users of the whole instance with their e-mail addresses, so even the read access to it belongs to `admin`.

## Architecture

| File | Task |
| --- | --- |
| `account_auth/models.py` | `UserAPIKey.scope` with the choices `read`, `write`, `admin` and the default `write`, and the migration. |
| `account_auth/api_key_scopes.py` | The scope order, the constant `READ_WRITE`, `scope_allows(key_scope, needed)`, `required_scope(view, method)` and the two error codes. |
| `account_auth/authentication.py` | `ApiKeyScopePermission`, and `StandardOrAPIKeyAuthMixin`, which adds the permission class to the permissions of the view. |
| `account_auth/views.py` | Key list, create, rename and change of the scope. |
| `inventory/views.py`, `third_party_providers/views.py`, `modules/metrics/views.py` | The declaration of the needed scope per view. The members and the management of an inventory accept keys with `admin`. |
| `frontend/src/components/settings/UserSettings.tsx`, `frontend/src/utils/api/` | Selection and display of the scope. |

## Components and Interfaces

### Declaration (Requirement 4)

A view that accepts keys sets `api_key_scope` to one of the names (`"read"`, `"write"`, `"admin"`) for all methods, or to a mapping from the HTTP method to a name, with `"*"` for all other methods. Two constants cover the usual cases: `READ_WRITE` (safe methods need `read`, all others need `write`) and the plain names. The helper returns the needed scope of a request, and `admin` when nothing is declared.

| View | Declaration |
| --- | --- |
| Inventory list (read-only), dashboard, search, export, QR code settings, metrics | `read` |
| Code lookup, PDF rendering, barcode lookup (`POST`) | `read`, because they change no data |
| Entries, categories, category fields, attachments, provider settings | `READ_WRITE` |
| Inventory import, image import | `write` |
| Members, management of an inventory | `admin` |

### Permission (Requirements 1, 3)

`ApiKeyScopePermission.has_permission` returns true when the request has no key (a session or an anonymous request is handled by the other permissions). With a key, it compares the scope of the key with the needed scope. If the key is too low, it raises a `PermissionDenied` with `{"detail": "...", "code": "api_key_scope_insufficient", "required": "<scope>"}`. The permission class runs together with the existing ones, so the inventory membership check stays in force and a key still reaches only the inventories of its owner.

### Keys (Requirement 2)

`POST /api/api-keys/` reads `scope`, validates it and stores it. The responses of listing, creating and renaming contain `scope`. `PATCH /api/api-keys/<id>/` accepts `name` and `scope`. The key endpoints use only session authentication, so a key cannot change a key.

### Interface (Requirement 5)

`UserSettings.tsx` gets a selection with the three scopes for the create form, with `read` selected first, and shows the scope next to each key. The names and explanations are keys under `settings.apiKeys.scopes` (and `scopeLabel` and `scopeShown`) in `en`, `de`, `es` and `fr`. The error code `api_key_scope_insufficient` is translated as `errors.api_key_scope_insufficient` as soon as the Frontend translates API error codes (`platform-conformance`).

## Data Models

| Model | Change |
| --- | --- |
| `UserAPIKey` | New field `scope` (`CharField`, max length 10, choices `read`, `write`, `admin`, default `write`). The migration gives all existing rows the default. |

## Error Handling

- Unknown scope when creating or changing a key: HTTP 400, `invalid_api_key_scope`.
- A key with a scope that is too low: HTTP 403, `api_key_scope_insufficient`, parameter `required`.
- Missing, wrong, revoked or expired key: HTTP 401, as before.
- All texts of the API are English. The Frontend translates the codes.

## Testing Strategy

Tests first. API tests per scope and per view group (requests that are allowed and requests that are rejected, and that a rejected request changes nothing), tests for the keys API (default, validation, change of the scope, session-only), a test that a session is not restricted, a test for the migration default, and a test that goes through all URL patterns and fails for a view that accepts keys without a declaration. Frontend: the build, the check of the language files and the check of hard-coded texts. IPv6 is not covered, because the change has no address handling.

## Correctness Properties

**Property 1: The scope decides**
*For any* key scope and any request to a view that accepts keys: the request passes the scope check if and only if the scope of the key is at least the scope that the view needs for the method of the request.
**Validates: Requirements 3.1, 3.2, 3.3, 3.4**

**Property 2: A session is not restricted**
*For any* request that is authenticated with a session: the scope check does not change the answer.
**Validates: Requirements 1.4**

**Property 3: A rejected request changes nothing**
*For any* request that is rejected because of the scope: the data of the inventory is the same afterward.
**Validates: Requirements 3.4**

**Property 4: Existing keys keep their functions**
*For any* key that exists before the change: after the migration its scope is `write`, and every request that it could send before is allowed, except the members and the management of an inventory, which it could not use before either.
**Validates: Requirements 1.3**

**Property 5: Session-only functions stay closed**
*For any* scope: requests with a key to the key management, user management, instance settings, backup and version check are rejected.
**Validates: Requirements 2.5, 3.5**

**Property 6: No view without a declaration**
*For any* view that accepts keys: it declares the scope that it needs.
**Validates: Requirements 4.1, 4.3**
