# Requirements Document

## Introduction

This spec combines the issues about permissions, sign-in and notifications: #219 (role-based access control for members, with OIDC groups), #237 (passkeys and two-factor authentication for local accounts) and #215 (notifications outside the app: email, ntfy, Matrix and webhooks). Today every member can do everything in an inventory, local accounts only have a password, and notifications only appear inside the app. As assessed in #215, the central notification path stays in core, and channels and webhooks become a module.

## Glossary

- **Backend**: The Django REST API of OpenInvento.
- **Frontend**: The React application of OpenInvento.
- **Membership**: The assignment of a user to an inventory.
- **Role**: One of the fixed levels viewer, borrower, editor or admin of a membership.
- **Role permission**: An action that a role may carry out. The actions are `read`, `request`, `borrow`, `edit` and `admin`.
- **Inventory admin**: A member with the role admin in an inventory.
- **Instance administrator**: A user with `is_superuser`.
- **OIDC group mapping**: The mapping of a provider group onto an inventory and a role.
- **Local account**: An account that signs in with a password instead of OIDC.
- **Passkey**: A WebAuthn credential of a local account.
- **TOTP**: A time-based one-time password according to RFC 6238.
- **Second factor**: A passkey or TOTP after the password.
- **Recovery code**: A single-use code for the case that the second factor is missing.
- **Notification service**: The central core path through which all notifications are created.
- **Channel**: A user's personal target as an Apprise URL or email.
- **Webhook**: A target of an inventory that receives events as signed JSON.
- **Outbox**: The table of pending deliveries with retries.
- **API key**: A user-bound key (`UserAPIKey`).

## Requirements

### Requirement 1: Roles

**User Story:** As a club, I want to grade permissions, so that most members can only look things up and borrow them.

#### Acceptance Criteria

1. THE Backend SHALL store exactly one role viewer, borrower, editor or admin per membership.
2. WHEN the update with roles is applied, THE Backend SHALL set every existing membership to admin.
3. WHILE a member has the role viewer, THE Backend SHALL allow only reading, searching, scanning and making requests in the module Loans (role action `request`).
4. WHILE a member has the role borrower, THE Backend SHALL additionally allow borrowing and returning in the loans module.
5. WHILE a member has the role editor, THE Backend SHALL additionally allow creating, editing, moving, changing quantities and printing labels.
6. WHILE a member has the role admin, THE Backend SHALL additionally allow deleting, categories and fields, entry types, templates, third-party providers, members, inventory settings and import.
7. IF a member requests an action outside their role, THEN THE Backend SHALL reject it with HTTP 403.
8. THE Frontend SHALL hide actions that the role does not allow.
9. THE Backend SHALL provide modules with a function that returns a member's role.
10. IF the last admin of an inventory is to be demoted or removed, THEN THE Backend SHALL reject the change.
11. THE Backend SHALL assign exactly one role action to every endpoint with an inventory reference, including endpoints from other specs and modules.
12. THE Backend SHALL check instance administrators consistently through `is_superuser`, also on the endpoints that check `is_staff` today; the implementation (`IsInstanceAdmin`) is covered by `platform-conformance` Requirement 1.
13. THE Backend SHALL return the role and the allowed actions per inventory through `/api/me/`.

### Requirement 2: Roles for API keys and OIDC

**User Story:** As an operator, I want read-only API keys and roles from OIDC groups.

#### Acceptance Criteria

1. THE Backend SHALL give an API key the role of its user.
2. WHERE an API key is restricted to "read only", THE Backend SHALL give it only the role action `read`, not `request`.
3. WHERE an OIDC group mapping names a role, THE Backend SHALL create the membership with this role.
4. WHEN a user is in several mapped groups of the same inventory, THE Backend SHALL use the highest role.
5. WHERE an OIDC group mapping names no role, THE Backend SHALL use the role admin, which keeps all permissions as before.
6. THE Backend SHALL store the flag `can_manage_keys` on every `UserAPIKey`, with `false` as the default.
7. THE Backend SHALL allow only a session, not an API key, to set or change `can_manage_keys`.
8. WHERE an API key has `can_manage_keys`, THE Backend SHALL allow it to create, list and revoke API keys of the same user. A key created this way SHALL never have more rights than the creating key and SHALL never get `can_manage_keys`.
9. THE Backend SHALL never let a read-only API key manage API keys, regardless of `can_manage_keys`.
10. IF an API key without permission tries to create, list or revoke API keys, THEN THE Backend SHALL answer with HTTP 403 and the error code `api_key_management_not_allowed`.
11. THE Backend SHALL keep the management of passkeys, TOTP, recovery codes and the second factor reachable only with a session (documented exception, see `platform-conformance` Requirement 4.6).

### Requirement 3: Passkeys

**User Story:** As a user of a local account, I want to sign in with a passkey.

#### Acceptance Criteria

1. WHEN a signed-in user registers a passkey, THE Backend SHALL bind the public key to the user's local account.
2. WHEN a user signs in with a valid passkey, THE Backend SHALL create a session without a password.
3. IF a passkey sign-in has an invalid signature or a wrong origin, THEN THE Backend SHALL reject it.
4. THE Backend SHALL count a passkey sign-in as a second factor at the same time.
5. THE Backend SHALL allow removing the password only if at least two passkeys or saved recovery codes exist.
6. WHERE `APP_URL` does not use HTTPS or several addresses are set in `APP_URLS`, THE Frontend SHALL show a note about the limits of passkeys in the settings.
7. THE Backend SHALL return through the instance settings whether `APP_URL` uses HTTPS and whether several addresses are set in `APP_URLS`.
8. THE Backend SHALL report in `passkey_hints` when `APP_URL` contains an IPv4 or IPv6 address (also in square brackets) instead of a host name, because WebAuthn does not work then.

### Requirement 4: Second factor

**User Story:** As a user, I want to protect my account with a second factor.

#### Acceptance Criteria

1. WHEN a user sets up TOTP, THE Backend SHALL activate the secret only after confirmation with a valid code.
2. WHILE a local account has a second factor, THE Backend SHALL require a passkey, a TOTP code or a recovery code after the password.
3. IF a TOTP code is invalid, THEN THE Backend SHALL reject the sign-in and limit failed attempts.
4. WHEN a user generates recovery codes, THE Backend SHALL show them once and store them only as hashes.
5. WHEN a recovery code is used, THE Backend SHALL invalidate it.
6. WHERE an instance administrator requires a second factor, THE Backend SHALL send local accounts without a second factor to the setup after sign-in.
7. THE Backend SHALL exempt OIDC accounts from the second factor requirement.
8. WHEN an instance administrator resets a user's second factor, THE Backend SHALL remove the user's passkeys, TOTP and recovery codes.
9. THE Backend SHALL limit failed second factor attempts per /64 prefix for IPv6 clients and per address for IPv4 clients.

### Requirement 5: Central notification service

**User Story:** As a developer, I want one path for all notifications, so that channels receive them uniformly.

#### Acceptance Criteria

1. THE Backend SHALL create all notifications (low stock, date reminder, loan due or overdue, public page message) through the notification service.
2. THE Backend SHALL provide the notification service to modules.
3. WHEN the notification service creates a notification, THE Backend SHALL store it in the app and put it into the outbox for active channels.
4. THE Backend SHALL create notifications with an English title and text and a stable `kind` and `metadata`.
5. THE Frontend SHALL show notifications translated by `kind` and `metadata`.

### Requirement 6: Personal channels

**User Story:** As a user, I want to receive reminders by email, ntfy or Matrix.

#### Acceptance Criteria

1. WHERE the channels module is enabled, THE Backend SHALL store several channels per user with an Apprise URL and the selected notification kinds.
2. THE Backend SHALL store channel URLs encrypted and return them only truncated in API responses.
3. WHEN a user selects "Send test", THE Backend SHALL send a test message to the channel and report the result.
4. WHERE SMTP is configured, THE Backend SHALL offer the channel "email to my account address" without further input.
5. THE Backend SHALL send deliveries from the outbox outside the request, with retries and growing intervals.
6. THE Backend SHALL check channel targets with the target check from `platform-conformance` Requirement 6. The global release is `OUTBOUND_ALLOW_PRIVATE_NETWORKS=true`.
7. THE Backend SHALL apply the public page rate limit to deliveries that result from it as well.
8. THE Backend SHALL make channels and webhooks manageable with sessions and API keys.
9. THE Backend SHALL send messages to channels in English.
10. THE Backend SHALL check channel and webhook targets with the target check from `platform-conformance` Requirement 6 (all resolved IPv4 and IPv6 addresses, IPv4-mapped addresses).
11. THE Backend SHALL apply the private ranges of `platform-conformance` Requirement 6.4 (including `::1`, `fc00::/7` and `fe80::/10`) to channels and webhooks, and release them only through `OUTBOUND_ALLOW_PRIVATE_NETWORKS=true`.

### Requirement 7: Webhooks per inventory

**User Story:** As an inventory admin, I want to send events to Home Assistant or n8n.

#### Acceptance Criteria

1. WHERE the channels module is enabled, THE Backend SHALL let inventory admins create webhooks with URL, secret and selected event kinds.
2. WHEN a selected event occurs, THE Backend SHALL send a JSON with the entry's identifier, name, type, inventory and link.
3. THE Backend SHALL sign the body with HMAC-SHA256 in the header `X-OpenInvento-Signature`.
4. THE Frontend SHALL show the last deliveries with their status code in the inventory settings.
5. WHERE the event log is available, THE Backend SHALL offer entry changes as webhook events.
6. THE Backend SHALL check webhook URLs with the target check from `platform-conformance` Requirement 6 and answer a rejected URL with HTTP 400 and the error code `target_not_allowed`.
