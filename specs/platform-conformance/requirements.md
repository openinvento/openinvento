# Requirements Document

## Introduction

This spec brings the existing code in line with the project conventions for API-first, dual stack and languages, and replaces some baseline criteria in doing so. The baseline stays the snapshot of the current state. The differences are recorded in its "Replaced by" table. They were found while reviewing the specs and the code on 2026-12-07:

- `docker/nginx.conf` only listens on IPv4 (`listen 80;`), and `docker/entrypoint.sh` binds the application server to `0.0.0.0:8000`.
- Instance endpoints sometimes check `is_staff` (`InstanceSettingsView.patch`, `IsAdminUser` in `InstanceBackupView` and in the user management) and sometimes `is_superuser` (`VersionCheckView`, deleting inventories managed through OIDC).
- API errors have no stable format. They use either `error` or `detail` and carry no machine-readable code.

The other specs refer to the requirements of this spec (for example `access-auth-notifications` 1.12 and the check of private networks in Requirements 5 and 6).

## Glossary

- **Backend**: The Django REST API of OpenInvento under `/api/`.
- **Frontend**: The React application of OpenInvento.
- **Instance administrator**: A user with `is_superuser`.
- **Error code**: A stable, English, machine-readable identifier in `snake_case` (for example `inventory_not_empty`).
- **Error response**: A JSON body with `detail` (English text), `code` and optionally `params` and `fields`.
- **Dual stack**: Operation with IPv4, IPv6 and both at the same time.
- **Target check**: The check whether a target configured by a user (webhook, printer, foreign source) is allowed.
- **Private target**: An address in loopback, private, link-local or reserved ranges of IPv4 or IPv6.

## Requirements

### Requirement 1: One check for instance administrators

**User Story:** As an operator, I want all instance features to use the same permission check, so that no role can do too much or too little by accident.

#### Acceptance Criteria

1. THE Backend SHALL provide a permission `IsInstanceAdmin` that checks only `is_superuser`.
2. THE Backend SHALL use `IsInstanceAdmin` for the user management, instance settings, instance backup, version check and deleting inventories managed through OIDC.
3. THE Backend SHALL no longer evaluate `is_staff` in any API permission check.
4. IF a user without `is_superuser` calls one of these endpoints, THEN THE Backend SHALL answer with HTTP 403 and the error code `instance_admin_required`.
5. WHEN an instance administrator is created or changed, THE Backend SHALL keep setting `is_superuser` and `is_staff` together, so that the Django admin site stays reachable.
6. THE Backend SHALL check metrics, notification jobs and other places that detect instance administrators through the same helper function `is_instance_admin(user)`.

### Requirement 2: One error format for the API

**User Story:** As a developer of an API client, I want to evaluate errors in a machine-readable way, so that I don't depend on texts.

#### Acceptance Criteria

1. THE Backend SHALL return every error response (HTTP 4xx and 5xx) as JSON with `detail` and `code`.
2. THE Backend SHALL always return `detail` in English.
3. WHERE an error has parameters (for example an upper limit), THE Backend SHALL return them in `params`.
4. WHERE an error concerns individual fields, THE Backend SHALL return a code and an English text per field in `fields`.
5. THE Backend SHALL set the code `validation_error` for Django REST Framework validation errors and return the field errors in `fields`.
6. WHILE the frontend has not been switched yet, THE Backend SHALL additionally return the existing key `error` with the same text as `detail`, and the field errors of a validation error under their field names at the top level, with the same content as before.
7. THE Backend SHALL keep all error codes in a single list (`api_errors.py`) with code, HTTP status and English default text. The list includes `target_not_allowed` and `target_unresolvable` from Requirement 6.
8. WHEN a new endpoint returns an error, THE Backend SHALL use a code from this list.
9. THE Backend SHALL also give error responses that views build directly (for example `Response({"error": …}, status=400)`) and error pages of Django (404, 403 from the CSRF check, 500) for paths below `/api/` the format of criterion 1, with the default code of the HTTP status when the view names none.

### Requirement 3: English API and translation in the frontend

**User Story:** As a user, I want to see errors and notes in my language without the API changing.

#### Acceptance Criteria

1. THE Backend SHALL always return response texts in English, regardless of `Accept-Language`, the user's language and Django's `LANGUAGE_CODE`.
2. THE Backend SHALL create notification titles and texts, event descriptions, report names, export headers and texts in iCal and text outputs in English. The only exceptions are the PDF outputs that a spec names explicitly (the content list in `labels-printing-scan` and the insurance report in `entry-modules-collections-purchase`). They may be rendered in the language given by an explicit `lang` request parameter. All JSON responses stay English.
3. THE Backend SHALL return reports, event kinds, statuses and relation kinds as stable English keys.
4. THE Frontend SHALL translate every error code of the list from Requirement 2 under `errors.<code>` in all locale files.
5. WHEN an error code has no translation in the frontend, THE Frontend SHALL show the English `detail`.
6. WHEN `pnpm run i18n:check` runs, THE Frontend SHALL report when a code of the error list is missing in a locale file.
7. THE Frontend SHALL show notifications translated by `kind` and `metadata` and use the stored English text as a fallback.
8. THE Frontend SHALL format date, number and currency values with `Intl` in the selected language.

### Requirement 4: API coverage of the UI

**User Story:** As an operator, I want to automate everything the UI can do with an API key.

#### Acceptance Criteria

1. THE Frontend SHALL only call endpoints that exist in the backend's URL configuration.
2. THE OpenInvento SHALL provide a check that compares the API paths used by the frontend with the backend routes and fails on differences.
3. THE Backend SHALL return the role or permissions of the signed-in user per inventory in the API as soon as roles exist.
4. THE Backend SHALL deliver rules that backend and frontend both need (entry types with capabilities, allowed values, enabled modules, settings schemas) only through the API.
5. THE Backend SHALL describe, for every browser feature named in this document, through which endpoint it is reachable with an API key.
6. WHERE a feature cannot be offered with an API key, THE OpenInvento SHALL list it as a documented exception to the rule that everything possible in the browser is also possible with an API key. The documented exceptions are: (a) features that require browser hardware (Web Bluetooth, Web NFC, camera), whose inputs (PNG label, scan URL, label code) come from the API, and (b) the management of passkeys, TOTP, recovery codes and the second factor, which is reachable only with a session, because an API key would bypass the second factor.

### Requirement 5: Dual stack in operation

**User Story:** As an operator, I want to run OpenInvento in IPv4, IPv6 and mixed networks.

#### Acceptance Criteria

1. THE OpenInvento SHALL listen on IPv4 and IPv6 in the nginx configuration (`listen 80;` and `listen [::]:80;`).
2. THE OpenInvento SHALL bind the application server so that it is reachable over IPv4 and IPv6, or create one binding per family.
3. WHERE the environment does not provide IPv6, THE OpenInvento SHALL still start with IPv4 and log the missing family with a warning.
4. THE OpenInvento SHALL run the container health check through `localhost`, which covers both families.
5. THE OpenInvento SHALL accept IPv4 and IPv6 addresses and CIDR networks in `TRUSTED_PROXY_IPS` and reject invalid entries at start-up with a message.
6. THE Backend SHALL determine the client address from `X-Forwarded-For` correctly for IPv6 addresses, also with port and brackets.
7. THE Backend SHALL accept IPv6 addresses in square brackets in `ALLOWED_HOSTS`, CSRF origins and `APP_URL`.
8. THE Backend SHALL group rate limits per client address for IPv6 by `/64` network.
9. THE OpenInvento SHALL name both families in the documentation and include an example for `docker run` and Compose with IPv6.
10. WHEN the nginx configuration check of CI runs, THE CI SHALL also check the IPv6 lines.

### Requirement 6: Target check for webhooks, printers and foreign sources

**User Story:** As an operator, I want to prevent users from pointing the instance at internal targets, also through IPv6.

#### Acceptance Criteria

1. THE Backend SHALL provide one shared target check that webhooks, printers, foreign sources (including the existing Homebox importer) and channels use.
2. THE Backend SHALL resolve a target's host name and check all returned IPv4 and IPv6 addresses.
3. IF a resolved address is a private target and no release applies, THEN THE Backend SHALL reject the target with HTTP 400 and the error code `target_not_allowed`. A release is either the global setting `OUTBOUND_ALLOW_PRIVATE_NETWORKS=true` (for channels and webhooks) or the per-target flag `allow_private` (for printers and import sources). The shared check takes the release as its input parameter `allow_private`.
4. THE Backend SHALL treat as private: `127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `::1`, `fc00::/7`, `fe80::/10`, `0.0.0.0/8`, `100.64.0.0/10`, `::`, every address that `ipaddress` reports as `is_private`, `is_loopback`, `is_link_local`, `is_reserved`, `is_multicast` or `is_unspecified`, and IPv4-mapped IPv6 addresses whose IPv4 part lies in these ranges.
5. THE Backend SHALL use the checked address for the connection and allow no second name lookup.
6. THE Backend SHALL follow no redirects and offer targets only on allowed ports and schemes.
7. THE Backend SHALL accept IPv6 literals in square brackets in URLs and host fields.
8. THE Backend SHALL provide one shared helper `sign_body` in `openinvento/outbound.py` that signs outgoing request bodies with an HMAC header (the secret is a keyword-only argument), so that webhooks, printers and channels use the same signature.
9. IF the host name of a target cannot be resolved, THEN THE Backend SHALL reject the target with HTTP 400 and the error code `target_unresolvable`.

### Requirement 7: Checks for future changes

**User Story:** As a maintainer, I want new features to follow the conventions.

#### Acceptance Criteria

1. THE OpenInvento SHALL provide backend tests that check `code` and an English `detail` for every error response of an endpoint with an error case.
2. THE OpenInvento SHALL require tests with at least one IPv6 address (`::1`, `2001:db8::1`) for network code.
3. WHEN a pull request changes texts in the frontend, THE CI SHALL run `pnpm run i18n:check`.
4. THE OpenInvento SHALL describe the conventions in `CONTRIBUTING.md`.
