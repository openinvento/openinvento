# Design Document

## Overview

The spec introduces roles per membership, adds passkeys, TOTP and recovery codes for local accounts, and creates a central notification service with an outbox. Channels (Apprise, email) and webhooks live in a module `channels`.

Decisions:

- The existing M2M `CustomUser.inventories` is routed through a `through` model `Membership(user, inventory, role)`. The migration sets all existing rows to admin. This keeps the behavior the same after the update.
- Permissions are a fixed table `ROLE_PERMISSIONS` in the code, not an editor. A DRF permission `HasInventoryRole(action)` replaces `IsInventoryMember` step by step. Modules can use `get_role(user, inventory)`.
- WebAuthn uses the library `webauthn` (py_webauthn), TOTP uses `pyotp`, both with exact versions. Recovery codes are stored with Django's password hashers.
- The outbox is processed by the daily scheduler process every few seconds, as proposed in #215. A separate worker process is not needed.
- SSRF protection: channels and webhooks use the shared target check from `platform-conformance` Requirement 6 (`resolve_allowed_target`). The global release is `OUTBOUND_ALLOW_PRIVATE_NETWORKS=true`. The check runs on save and on send. Webhooks connect to the checked address. For Apprise channels, a known limitation remains (see Module `channels`).
- Property-based testing fits the role matrix (monotonicity), the highest-role rule, the SSRF check and the signature. Properties are therefore added.

## Architecture

```mermaid
flowchart TD
  Req[Request] --> Perm[HasInventoryRole]
  Perm --> Membership[(Membership: role)]
  OIDC[OIDC groups] --> Membership
  Login[Login] --> MFA{Second factor?}
  MFA --> Passkey[WebAuthn]
  MFA --> TOTP[TOTP / recovery]
  Jobs[Jobs and modules] --> Notify[create_notification]
  Notify --> InApp[(Notification)]
  Notify --> Outbox[(Outbox)]
  Scheduler[Daily scheduler loop] --> Outbox
  Outbox --> Apprise[Channels]
  Outbox --> Hooks[Webhooks]
```

## Components and Interfaces

### Roles (Req. 1, 2)

`Membership(user, inventory, role)` with `Role` as `IntegerChoices` (viewer=10, borrower=20, editor=30, admin=40), so that "highest role" is a comparison. `ROLE_PERMISSIONS = {"read": 10, "request": 10, "borrow": 20, "edit": 30, "admin": 40}`. The action `request` sits at viewer level, so viewers can make requests in the loans module (`shared-spaces-modules` Requirement 2.4). Views declare `required_action`. The table under "Endpoint to action table" assigns an action to every endpoint of all specs. A test walks all registered URLs with an inventory reference and fails if a view has no `required_action`. This way endpoints from other specs get a role as well: entry types, categories, fields, templates, import and third-party providers need `admin`; editing, quick actions and printing need `edit`; bulk actions need `edit` and bulk deletion needs `admin` (moving to another inventory needs `edit` in both inventories); borrowing and returning need `borrow`; requests need `request`.

The administrator check is inconsistent today (`is_staff` for instance settings and backup, `is_superuser` elsewhere, see `openinvento-baseline`). The spec unifies it on `is_superuser` through `platform-conformance`. The unification lives in `platform-conformance` Requirement 1 and stays a separate PR. `UserAPIKey.read_only` limits a key to `read` (not `request`). `UserAPIKey.can_manage_keys` (default `false`) lets a key create, list and revoke keys of the same user. Only a session may set it. A key created by a key has at most the rights of the creating key and never gets `can_manage_keys`. Read-only keys never manage keys. Otherwise, the answer is HTTP 403 with `api_key_management_not_allowed`. `OIDC_GROUP_INVENTORIES` additionally accepts `group=inventory:role`. `/api/me/` returns the roles per inventory for the frontend.

### Endpoint to action table

Every endpoint with an inventory reference gets exactly one action (Requirement 1.11). Reading a resource needs `read` unless stated otherwise. Rows without a requirement of their own (saved filters, kits, stocktake marks, comment creation) were confirmed by the maintainer on 2026-12-07.

| Endpoint (spec) | Action |
| --- | --- |
| `GET /api/entries/`, `/api/search/`, label resolve, `GET /api/entries/<uuid>/events/`, `GET /api/entries/<uuid>/actions/`, `/api/reports/<name>/`, `GET /api/loans/calendar/`, `GET /api/maintenance/due/`, `GET /api/shopping/`, `GET /api/floorplan/entries/<uuid>/`, `GET /api/purchase/values/`, exports (core, `data-exchange-backup`, `entry-history-lifecycle-stock`, `search-bulk-reports`, `shared-spaces-modules`, `entry-modules-collections-purchase`) | `read` |
| `/api/saved-filters/`: own filters | `read` |
| `/api/saved-filters/`: filters shared with the inventory | `edit` |
| Create, change, move, duplicate entries, `GET /api/entries/prefill/`, images and attachments (`entry-model-core`) | `edit` |
| `/api/entry-types/`, `/api/entry-templates/`: write | `admin` |
| Categories, fields, members, inventory settings, module settings of an inventory, webhooks | `admin` |
| `POST /api/entries/<uuid>/status/`, `/restore/`, `GET /api/trash/` (`entry-history-lifecycle-stock`) | `edit` |
| `DELETE /api/entries/<uuid>/`, `DELETE /api/trash/<uuid>/` | `admin` |
| `/api/tags/`, `/api/entry-relations/`, `/api/lots/`: write | `edit` |
| `POST /api/entries/<uuid>/take/`, `/add/` (`entry-history-lifecycle-stock`, used by `labels-printing-scan`) | `edit` |
| `POST /api/entries/<uuid>/move/` (`labels-printing-scan`) | `edit` (also in the target inventory when moving across inventories) |
| `POST /api/entries/bulk/` (`search-bulk-reports`) | `edit`; `admin` for delete; `edit` in source and target inventory for moving to another inventory |
| `POST /api/codes/reserve/`, `/api/codes/assign/`, label PDF and PNG, `contents.pdf`, printing on a printer, NFC `payload` and `written` (`labels-printing-scan`) | `edit` |
| Printer management (`label_printers`) | `IsInstanceAdmin` |
| Import (`POST /api/inventories/<uuid>/import/`, mapping, `create_missing`, foreign importers) (`data-exchange-backup`) | `admin` |
| `/api/loans/` borrow and return, reservations, lending a kit | `borrow` |
| `POST /api/loans/requests/` (create a request) | `request` |
| Confirm or reject a request | `borrow` (the right to lend, `shared-spaces-modules` Requirement 2.5) |
| Manage kits (`/api/loans/kits/`: write) | `edit` |
| Stocktake: start and close | `edit` (`shared-spaces-modules` Requirement 4.10) |
| Stocktake: set marks | `edit` |
| Maintenance records and plans, shopping items, putting away, share links, floor plan: write | `edit` |
| `/api/collections/`: write; fit check: placement and grid | `edit` |
| `/api/purchase/`: write purchase details | `edit` |
| Purchase settings (currency) | `admin` |
| `/api/comments/`: create | `edit` |
| `/api/comments/`: change | author only |
| `/api/comments/`: delete | author or `admin` (`entry-modules-collections-purchase` Requirement 6.4) |
| `GET /api/entries/?updated_since=` (offline sync) | `read` |
| `/api/instance-settings/` (retention settings, backups, restore, tombstone retention), `/api/users/`, `POST /api/users/<uuid>/mfa-reset/`, version check | `IsInstanceAdmin` |
| `/api/me/`, `/api/me/export/`, `DELETE /api/me/`, notifications, channels, API keys, passkeys, TOTP | the signed-in user (no inventory reference); API keys and the second factor see the rules above |
| Anonymous token routes (iCal feed, share link of the shopping list, public collections, public page) | none (`public-page`, token) |

### Passkeys and second factor (Req. 3, 4)

Models `Passkey(user, credential_id, public_key, sign_count, name)`, `TOTPDevice(user, encrypted_secret, confirmed)`, `RecoveryCode(user, code_hash, used_at)`. Endpoints under `/api/auth/passkeys/` (registration and sign-in with the challenge in the session), `/api/auth/totp/`, `/api/auth/recovery-codes/`, `/api/auth/mfa/verify/`. After the password, the login stores an intermediate state `mfa_pending` in the session and only grants the full session after the second factor. Failed attempts use the existing DRF throttles. `InstanceSettings.require_mfa` controls the requirement.

### Notification service (Req. 5)

`notify` is the existing `create_notification` from `account_auth/services.py`, extended with the outbox (`create_notification(user, kind, title, message, link, metadata, source_key)`). No second function with another name is added. Existing producers (`low_stock_sync`, `date_field_sync`, loans, public page) are switched to it. The service checks whether the module `channels` is enabled and then creates outbox entries.

### Shared outbound helper

`openinvento/outbound.py` provides `sign_body(body, *, secret)` (HMAC-SHA256, header `X-OpenInvento-Signature: sha256=…`). The secret is a keyword-only argument (see the `platform-conformance` design). It is created in `platform-conformance` (Requirement 6.8) and only referenced here. The SSRF check is `resolve_allowed_target` from `openinvento/net_targets.py` (`platform-conformance` Requirement 6). The webhook driver in `labels-printing-scan` uses the same helpers.

### Module `channels` (Req. 6, 7)

`Channel(user, encrypted_url, kinds, kind_email)`, `Webhook(inventory, encrypted_url, encrypted_secret, events)`, `Delivery(target, payload, attempts, next_attempt_at, last_status)`. `apprise` with an exact version. The webhook body contains only the fields named in Req. 7.2. Apprise targets are checked with `resolve_allowed_target` before every send. Apprise opens its own connection and resolves the name again, so a second name lookup (DNS rebinding) cannot be excluded. This is a known limitation: the residual risk is stated openly here and is named in the PR. Channels are not restricted to own drivers. Manifest: `uses: ["notify", "inventory-settings", "page"]`.

### API contract

- `/api/me/` returns `memberships: [{inventory, role, actions}]`. The frontend only hides actions based on this and computes no permissions itself.
- `/api/instance-settings/` returns `passkey_hints: {https, multiple_origins, ip_literal}`. `ip_literal` is also set for IPv6 literals such as `https://[2001:db8::1]/`.
- `POST /api/users/<uuid>/mfa-reset/` (`IsInstanceAdmin`) removes the passkeys, TOTP and recovery codes of a user (Requirement 4.8).
- Passkeys, TOTP and recovery codes are session endpoints. The second factor applies to sessions, API keys are not affected. These endpoints are the documented exceptions to `api-first` rule 3 and are on the exception list of `platform-infrastructure` Requirement 8.2 (an API key would bypass the second factor).
- API keys: `can_manage_keys` can be set only in a session. See the rules under Roles.
- Named behavior change: roles create new 403 cases. Because the migration sets everyone to admin, the behavior stays the same for existing memberships.

### Texts and dual stack

- Codes: `role_forbidden`, `last_admin_role`, `read_only_key`, `mfa_required`, `mfa_invalid`, `passkey_invalid`, `recovery_code_invalid`, `api_key_management_not_allowed`, `target_not_allowed`, `target_unresolvable`, `delivery_failed`.
- Notifications are English, with `kind` and `metadata`. In the app, the frontend translates them. Channels such as email, ntfy and Matrix get the English text, because they don't pass through the frontend.
- The target check is `resolve_allowed_target` from `openinvento/net_targets.py` (`platform-conformance` Requirement 6). It resolves over both families, checks every address with `ipaddress` and returns the checked address. Webhooks connect to it. `target_unresolvable` is part of the central error list through `platform-conformance` Requirement 2.7. Webhooks and channels therefore stay reachable for IPv6-only targets too.
- Throttles for the second factor count IPv6 per /64, as in `platform-conformance` Requirement 5.8.
- `passkey_hints` also reports `ip_literal`, because WebAuthn does not allow IP addresses as an origin.

## Data Models

| Model | Fields |
| --- | --- |
| `Membership` | `user`, `inventory`, `role` |
| `UserAPIKey` (new) | `read_only`, `can_manage_keys` (default `false`) |
| `Passkey` | `user`, `credential_id`, `public_key`, `sign_count`, `name`, `created_at` |
| `TOTPDevice` | `user`, `encrypted_secret`, `confirmed` |
| `RecoveryCode` | `user`, `code_hash`, `used_at` |
| `InstanceSettings` (new) | `require_mfa` |
| `Channel` | `user`, `encrypted_url`, `kinds`, `kind_email` |
| `Webhook` | `inventory`, `encrypted_url`, `encrypted_secret`, `events` |
| `Delivery` | `channel` or `webhook`, `payload`, `attempts`, `next_attempt_at`, `last_status` |

## Error Handling

- Missing role permissions return HTTP 403 with the required action.
- Key management without permission returns HTTP 403 with `api_key_management_not_allowed`.
- Invalid WebAuthn or TOTP responses return HTTP 400 without details on the reason, so as not to give hints.
- Delivery failures are stored with their status code and retried up to five times with growing intervals.
- Rejected targets (SSRF) return HTTP 400 with a note on the environment variable.
- Secrets, channel URLs and tokens never appear in logs.

## Testing Strategy

Tests first, then the full backend suite (`python manage.py test`), `ruff check`, `bandit`, and for the frontend `pnpm run build` and `pnpm run lint`. Property-based testing with Hypothesis (at least 100 examples) for pure functions. WebAuthn is checked with test vectors from py_webauthn, Apprise and HTTP with mocks. Because authentication and permissions are security-relevant, every existing view is additionally covered by one test per role.

## Correctness Properties

**Property 1: Role permissions are monotonic**

*For any* role and any action: if a role may carry out the action, every higher role may as well, and the check rejects every action above the role.

**Validates: Requirements 1.3, 1.4, 1.5, 1.6, 1.7**

**Property 2: The highest role wins**

*For any* set of a user's mapped OIDC groups: the role of the membership per inventory is the maximum of the roles of that inventory's groups.

**Validates: Requirements 2.3, 2.4**

**Property 3: Read-only API keys never write**

*For any* read-only API key and any action other than `read` (including `request` and key management): the check rejects the action, regardless of the user's role.

**Validates: Requirements 2.1, 2.2**

**Property 4: Private targets are rejected**

*For any* IPv4 or IPv6 address, including IPv4-mapped ones: the target check rejects it exactly when it is private, loopback or link-local (including `::1`, `fc00::/7` and `fe80::/10`) and no release applies (`OUTBOUND_ALLOW_PRIVATE_NETWORKS=true` for channels and webhooks).

**Validates: Requirements 6.6, 6.10, 6.11, 7.6**

**Property 5: Recovery codes are single-use**

*For any* set of generated codes: each code is accepted exactly once, and only a hash that differs from the plain text is stored.

**Validates: Requirements 4.4, 4.5**

**Property 6: The webhook signature can be verified**

*For any* body and any secret: the header `X-OpenInvento-Signature` equals `sha256=` plus the HMAC-SHA256 of the body.

**Validates: Requirements 7.3**

### Further tests

| Requirement | Strategy |
| --- | --- |
| 1.1, 1.2, 1.8 to 1.13 | Migration and API tests, build |
| 2.5 | OIDC example test |
| 2.6 to 2.11 | API tests: default `false`, only a session sets the flag, key-created keys never exceed the creating key, read-only keys never manage keys, HTTP 403 `api_key_management_not_allowed` |
| 3 | WebAuthn test vectors, API tests |
| 4.1 to 4.3, 4.6 to 4.9 | API tests with a fixed time, IPv6 throttle test |
| 5 | Tests of the switched producers |
| 6.1 to 6.5, 6.7 to 6.9 | API tests with mocked Apprise |
| 7.1, 7.2, 7.4, 7.5 | API tests with mocked HTTP |
