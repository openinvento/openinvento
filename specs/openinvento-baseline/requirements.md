# Requirements Document

## Introduction

This document describes the existing behavior of OpenInvento as a reference (baseline). OpenInvento is a self-hosted inventory manager. The backend uses Django with Django REST Framework. The frontend uses React, Vite and i18next. The requirements were derived from the code, routes, models and README. They serve as the basis for regression tests and future changes. Statements that come only from models or URLs are confirmed by characterization tests before they count as baseline behavior.

Snapshot: the `main` branch of the project repository (`4c05416`) plus the barcode lookup extensions of issue #232 (search in all Open Facts databases and in Open Library), which are not part of `main` yet. This only affects the barcode lookup (Requirement 8.8).

Scope: The baseline describes the behavior before the feature specs. The following criteria are deliberately replaced by later specs. Their characterization tests are adjusted in the spec that changes the behavior and must not block it.

| Baseline | Replaced by |
| --- | --- |
| 4.5, 6.1, 6.2, 10.2, 11.1 | `access-auth-notifications` (roles) |
| 5.1, 5.2, 5.3, 6.6, 7.1, 7.8 | `entry-model-core` (locations, types, attachments and fields for all types, several images) |
| 5.7, 5.9 | `entry-history-lifecycle-stock` (trash, decimal quantities) |
| 9.1, 9.4, 9.5 | `search-bulk-reports` |
| 10.1, 10.2, 10.4 | `data-exchange-backup` |
| 12.6 | `access-auth-notifications` (central notification service) |
| 3.7 | `platform-infrastructure` (access by API key) |
| 7.3 (German error text) | `platform-conformance` (Requirements 2 and 3: English text with the code `file_too_large`) |
| 13.3 | `platform-infrastructure` (module manifest) |
| 15.4 | `data-exchange-backup` (retention of messages) |
| 8.10, 13.8, 17.2, 17.3, 17.5 | `platform-conformance` (Requirement 1: `is_staff` is replaced by `is_superuser`, a staff user without `is_superuser` gets HTTP 403) |
| 4.6, 4.7, 4.9, 4.11, 17.8 | `platform-conformance` (Requirement 2: same status codes, error responses additionally carry `code`) |
| 17.6, 17.7, 19.1 | `platform-conformance` (Requirement 5: dual stack with IPv4 and IPv6) |

## Glossary

- **OpenInvento**: The whole system of backend, frontend and database.
- **Backend**: The Django REST API under the path `/api/`.
- **Frontend**: The React application (PWA) under `/app`, `/auth` and `/i/`.
- **User**: An account of type `CustomUser`.
- **Administrator**: A user with the flag `is_superuser` set.
- **Staff user**: A user with the flag `is_staff` set. Some endpoints check this flag instead of `is_superuser` (see Requirement 17).
- **Inventory**: A named container (`Inventory`) with members, entries, categories and fields.
- **Entry**: A node in the inventory tree (`InventoryEntry`) of type area, shelf, box or article.
- **Category**: An article category (`ArticleCategory`) within an inventory.
- **Category field**: A custom field (`CategoryField`) of type text, number, boolean, date, barcode or select.
- **Attachment**: A file (`ArticleAttachment`) bound to an entry.
- **Identifier**: A random code from the Crockford Base32 alphabet. Inventories have 5 characters, entries 7.
- **Label code**: A fixed 8-character code (`Label`) printed on labels.
- **Barcode**: A product barcode (`Barcode`) bound to an entry.
- **Module**: An optional Django package under `backend/modules/` that administrators can enable.
- **Third-party provider**: A configured external service (`ThirdPartyProvider`), for example for AI object detection.
- **OIDC**: OpenID Connect as a sign-in method through an external provider.
- **Instance settings**: The global record `InstanceSettings` with login, module and QR options.
- **Notification**: A `Notification` record assigned to a user.
- **API key**: A user-bound key (`UserAPIKey`) for access without a session.
- **CI**: The GitHub Actions pipeline in `.github/workflows`.
- **Test environment**: A container environment that runs the CI checks locally and reproducibly.
- **Daily scheduler**: The daily job runner in `openinvento/daily_scheduler.py`.

## Requirements

### Requirement 1: Sign-in and sessions

**User Story:** As a user, I want to sign in and out, so that only I can access my inventories.

#### Acceptance Criteria

1. WHEN a user sends valid credentials to `/api/login/`, THE Backend SHALL create an authenticated session for this user.
2. IF a user sends invalid credentials to `/api/login/`, THEN THE Backend SHALL reject the sign-in.
3. WHEN a signed-in user calls `/api/logout/`, THE Backend SHALL end the session.
4. WHEN a client calls `/api/csrf/`, THE Backend SHALL provide a CSRF token.
5. WHEN a client calls `/api/me/`, THE Backend SHALL return the data of the signed-in user.
6. WHILE `require_reset` is set for a user, THE Frontend SHALL send the user to the page `/auth/reset`.
7. WHEN a user calls `/api/credentials/reset/` with new credentials, THE Backend SHALL change the credentials.
8. WHEN `CREATE_INIT_ADMIN` is `true` and the server starts, THE Backend SHALL create an initial administrator through the command `create_initial_admin`.
9. WHEN a client calls `/api/login-config/`, THE Backend SHALL return the active sign-in methods.
10. WHERE `allow_email_login` is active in the instance settings, THE Backend SHALL allow signing in with an email address.

### Requirement 2: Sign-in through OIDC

**User Story:** As an administrator, I want to connect an OIDC provider, so that users sign in centrally and get inventories through groups.

#### Acceptance Criteria

1. WHERE OIDC is configured, THE Backend SHALL provide `/api/oidc/authenticate/` to start the sign-in and `/api/oidc/callback/` to complete it.
2. WHEN an OIDC sign-in completes successfully, THE Backend SHALL match the user by issuer and subject through `OIDCIdentity`.
3. THE Backend SHALL store at most one `OIDCIdentity` per combination of issuer and subject.
4. WHERE `OIDC_GROUP_SYNC` is active and an inventory has an `oidc_group`, THE Backend SHALL derive the members of this inventory from the provider's groups.
5. WHERE `OIDC_INVENTORY_GROUP_PREFIX` is set, THE Backend SHALL provide an inventory of its own for groups with this prefix.

### Requirement 3: User and API key management

**User Story:** As an administrator, I want to manage users, and as a user, I want to create API keys, so that I can run automations.

#### Acceptance Criteria

1. WHEN an administrator calls `/api/users/`, THE Backend SHALL list the users of the instance.
2. WHEN an administrator changes or deletes a user through `/api/users/<uuid>/`, THE Backend SHALL carry out the change.
3. IF a user without administrator rights calls the user management, THEN THE Backend SHALL deny access.
4. WHEN a user creates an API key through `/api/api-keys/`, THE Backend SHALL assign the key to the user.
5. WHEN a user revokes an API key through `/api/api-keys/<id>/`, THE Backend SHALL invalidate the key.
6. WHEN a client sends a valid API key, THE Backend SHALL authenticate the client as the key's user.
7. THE Backend SHALL currently accept API keys only on views with `StandardOrAPIKeyAuthMixin`. Not reachable with an API key are, among others, import, attachments, magic import, members, inventory management, loans, public page settings, notifications, `me`, users, API keys, instance settings, backup and version check.

### Requirement 4: Inventories and membership

**User Story:** As a user, I want to create inventories and share them with others, so that we can keep track of things together.

#### Acceptance Criteria

1. WHEN a user creates an inventory, THE Backend SHALL generate a unique 5-character identifier.
2. THE Backend SHALL keep the identifier of an inventory unchanged after it is generated.
3. WHEN an inventory is saved, THE Backend SHALL ensure the default categories for this inventory.
4. IF a user who is not a member calls an inventory or its objects, THEN THE Backend SHALL deny access.
5. WHEN a member adds or removes a user through `/api/inventories/<uuid>/members/`, THE Backend SHALL change the member list accordingly.
6. WHILE an inventory is managed through OIDC (`oidc_managed`), THE Backend SHALL reject adding members manually with HTTP 403.
7. WHILE an inventory is managed through OIDC, THE Backend SHALL reject manually removing members with an OIDC identity with HTTP 403.
8. THE Backend SHALL store a label code grouping (`4-4`, `2-2-2-2` or `none`) for each inventory, with `4-4` as the default.
9. WHERE `ALLOW_INVENTORY_USER_INVITES` is not active, THE Backend SHALL reject adding members with HTTP 403.
10. WHEN the last member leaves an inventory that is not managed through OIDC, THE Backend SHALL delete the inventory.
11. IF a user without `is_superuser` tries to delete an inventory managed through OIDC, THEN THE Backend SHALL reject the deletion with HTTP 403.

### Requirement 5: Entry hierarchy

**User Story:** As a user, I want to nest areas, shelves, boxes and articles, so that my inventory reflects the physical layout.

#### Acceptance Criteria

1. THE Backend SHALL save an entry only if the combination of entry type and parent type is allowed by the type configuration.
2. THE Backend SHALL allow entries of type area and article without a parent entry.
3. IF an entry of type shelf or box is saved without a parent entry, THEN THE Backend SHALL reject it with a validation error.
4. IF a parent entry belongs to another inventory, THEN THE Backend SHALL reject the operation with a validation error.
5. IF an entry would become its own ancestor, THEN THE Backend SHALL reject the operation with a validation error.
6. IF a category belongs to another inventory than the entry, THEN THE Backend SHALL reject the operation with a validation error.
7. WHEN an entry is deleted, THE Backend SHALL also delete all nested entries and its image file.
8. THE Backend SHALL assign each entry identifier at most once per inventory.
9. WHERE `stock_tracking` is active for an article, THE Backend SHALL use the quantity (`quantity`) for stock checks.

### Requirement 6: Categories and custom fields

**User Story:** As a user, I want to define categories and fields of my own, so that I can describe articles flexibly.

#### Acceptance Criteria

1. WHEN a user creates a category through `/api/article-categories/`, THE Backend SHALL assign it to the inventory.
2. WHEN a user creates a field through `/api/category-fields/`, THE Backend SHALL store a field of one of the types text, number, boolean, date, barcode or select.
3. IF a category field is created without a key, THEN THE Backend SHALL derive the key from the label.
4. IF a key already exists in the same inventory and category, THEN THE Backend SHALL generate a unique key with a counter suffix.
5. WHERE the category of a field is empty, THE Backend SHALL treat the field as global for all categories.
6. IF field values are sent for an entry that is not an article, THEN THE Backend SHALL reject them with the error "Only articles can have field values.".
7. THE Backend SHALL store at most one field value per entry and field.
8. WHERE `notify_on_date` is set for a date value, THE Backend SHALL create notifications for this value (see Requirement 12).

### Requirement 7: Images and attachments

**User Story:** As a user, I want to attach images and files to entries, so that receipts and photos stay with the article.

#### Acceptance Criteria

1. THE Backend SHALL accept entry images only as JPEG or PNG.
2. IF an image file is not a valid JPEG or PNG, THEN THE Backend SHALL reject it with a validation error.
3. IF a file exceeds the maximum size `MAX_FILE_SIZE`, THEN THE Backend SHALL reject it with a validation error.
4. THE Backend SHALL allow only the extensions jpg, jpeg, png, pdf, doc, docx, odt, txt, rtf, xls, xlsx, csv, ppt, pptx and zip for attachments.
5. WHEN a file is stored, THE Backend SHALL replace the file name with a UUID-based name.
6. WHEN an attachment is deleted, THE Backend SHALL remove the file from storage.
7. WHEN a client calls `/media/<path>`, THE Backend SHALL serve the file only to authorized users.
8. IF an attachment is uploaded for an entry that is not an article, THEN THE Backend SHALL reject the upload.

### Requirement 8: Codes, labels and barcodes

**User Story:** As a user, I want to print labels with QR codes and scan barcodes, so that I find entries quickly.

#### Acceptance Criteria

1. THE Backend SHALL build identifiers and label codes only from the alphabet `0123456789ABCDEFGHJKMNPQRSTVWXYZ`.
2. WHEN an entry is printed with a label code for the first time, THE Backend SHALL create a `Label` with a unique code.
3. THE Backend SHALL keep an entry's label code unchanged after it is created, also when the entry is moved to another inventory.
4. WHEN a client calls `/api/codes/lookup/` with a code, THE Backend SHALL return the matching entry.
5. WHEN a client calls `/api/codes/pdf/`, THE Backend SHALL generate a PDF with the requested labels.
6. WHEN a signed-in user calls `/api/codes/qr-settings/`, THE Backend SHALL return whether QR codes contain a URL, and the base URL used.
7. THE Backend SHALL store each barcode value at most once per entry and allow the same value on several entries.
8. WHEN a client calls `/api/barcodes/lookup/`, THE Backend SHALL look up product data for the barcode through a configured third-party provider.
9. WHEN a user grants camera access in the frontend, THE Frontend SHALL detect barcodes and QR codes with `barcode-detector`.
10. WHEN a staff user changes `qr_codes_include_url` through `PATCH /api/instance-settings/`, THE Backend SHALL store the setting for the URL in QR codes.

### Requirement 9: Search and dashboard

**User Story:** As a user, I want to search and see an overview, so that I keep track of stock and deadlines.

#### Acceptance Criteria

1. WHEN a user calls `/api/search/`, THE Backend SHALL return only results from inventories the user is a member of.
2. WHEN a user calls `/api/dashboard/`, THE Backend SHALL return the overview data of the user's inventories.
3. THE Frontend SHALL provide the dashboard, search and area views under `/app/dashboard`, `/app/search` and `/app/areas`.
4. WHEN a user calls `/api/search/` with `q` and `inventory`, THE Backend SHALL return only articles and boxes whose name contains `q`, ignoring case.
5. IF `q` or `inventory` is missing, THEN THE Backend SHALL reject the search with HTTP 400.

### Requirement 10: Import and export

**User Story:** As a user, I want to export and import inventories, so that I can back up data and take it over from other systems.

#### Acceptance Criteria

1. WHEN a member calls `/api/inventories/<uuid>/export/`, THE Backend SHALL output the inventory data as a file.
2. WHEN a member calls `/api/inventories/<uuid>/import/` with a valid file, THE Backend SHALL take over the entries into the inventory.
3. WHERE the import file comes from Homebox, THE Backend SHALL process it with the Homebox importer.
4. IF an import file is invalid, THEN THE Backend SHALL abort the import with an error message.

### Requirement 11: AI features and third-party providers

**User Story:** As a member, I want to configure third-party providers for my inventory, so that articles can be created from a photo or a barcode.

#### Acceptance Criteria

1. WHEN a member creates a provider for an inventory through `/api/third-party-providers/`, THE Backend SHALL store the credentials encrypted.
2. THE Backend SHALL not return a provider's stored credentials in plain text in API responses.
3. WHEN a user calls `/api/entries/magic-import/` with an image, THE Backend SHALL create an article suggestion through the configured AI provider (Gemini, OpenAI or Ollama).
4. IF no suitable provider is configured, THEN THE Backend SHALL reject the AI feature with an error message.
5. THE Backend SHALL assign third-party providers to an inventory and show them only to members of this inventory.

### Requirement 12: Notifications and background jobs

**User Story:** As a user, I want to be told about low stock, deadlines and updates, so that I act in time.

#### Acceptance Criteria

1. WHEN a user calls `/api/notifications/`, THE Backend SHALL return only the user's own notifications.
2. WHEN a user marks a notification as read or deletes it through `/api/notifications/<uuid>/`, THE Backend SHALL store the change.
3. THE Backend SHALL store at most one notification per user and non-empty `source_key`.
4. THE Backend SHALL run the jobs for low stock, date fields and the update check daily through the daily scheduler.
5. WHEN a new OpenInvento version is available, THE Backend SHALL notify the administrators.
6. THE Backend SHALL store notifications only in the app, through `create_notification` in `account_auth/services.py`.

### Requirement 13: Module system

**User Story:** As an administrator, I want to enable optional modules, so that the instance only offers the features it needs.

#### Acceptance Criteria

1. WHEN an administrator saves the instance settings, THE Backend SHALL update the list `enabled_modules`.
2. IF the registry finds an invalid module name or a missing package, THEN THE Backend SHALL abort the start with a `ValueError`.
3. THE Backend SHALL require exactly one `AppConfig` class in `apps.py` for each module.
4. WHEN a module has a `urls.py`, THE Backend SHALL include its routes under `/api/<url_prefix>`.
5. WHEN a module is disabled, THE OpenInvento SHALL hide its frontend and API routes and keep its data.
6. WHEN the instance creates its settings for the first time, THE Backend SHALL use `OPENINVENTO_MODULES` as the initial list of enabled modules.
7. WHILE a module is enabled, THE Frontend SHALL render the slot components registered for the module.
8. IF a staff user enables an unavailable or duplicate module through `PATCH /api/instance-settings/`, THEN THE Backend SHALL reject the change with HTTP 400.

### Requirement 14: Loans module

**User Story:** As a user, I want to lend out articles and boxes, so that I know where they are.

#### Acceptance Criteria

1. WHEN a user creates a loan through `/api/loans/`, THE Backend SHALL store `lent_by`, the quantity and the time of lending.
2. IF the lent entry is neither an article nor a box, THEN THE Backend SHALL reject the loan with a validation error.
3. WHEN `returned_at` is set, THE Backend SHALL treat the loan as returned.
4. THE Frontend SHALL provide the loans overview under `/app/loans`.

### Requirement 15: Public page module

**User Story:** As a user, I want to publish a public page for an entry, so that finders can get in touch by scanning it.

#### Acceptance Criteria

1. WHEN a member changes `/api/publicpage/entries/<uuid>/`, THE Backend SHALL store the entry's public page settings.
2. WHEN an anonymous client calls `scan/<inventory>/<identifier>/` or `label/<code>/` and the entry is published, THE Backend SHALL return the public data.
3. IF an entry is not published, THEN THE Backend SHALL not return any data of the entry to anonymous clients.
4. WHEN an anonymous client sends the contact form of a published page, THE Backend SHALL create a notification with the message for all members of the inventory.
5. WHEN a client opens `/i/:code` or `/i/:inventory/:identifier` in the frontend, THE Frontend SHALL show the matching public page or redirect.
6. THE Backend SHALL limit the contact form with a rate limit of its own (`ContactThrottle`).

### Requirement 16: Metrics module

**User Story:** As an operator, I want to fetch metrics, so that I can monitor the instance.

#### Acceptance Criteria

1. WHERE the metrics module is enabled, THE Backend SHALL provide metrics under `/api/metrics/`.

### Requirement 17: Instance management and operation

**User Story:** As an administrator, I want to configure, back up and monitor the instance.

#### Acceptance Criteria

1. WHEN a client calls `/api/health`, THE Backend SHALL return the health status.
2. WHEN a staff user calls `PATCH /api/instance-settings/`, THE Backend SHALL store the login, module and QR settings.
3. WHEN a staff user calls `/api/instance-settings/backup/`, THE Backend SHALL return a ZIP of the data directory.
4. WHEN an administrator calls `/api/instance-settings/version-check/`, THE Backend SHALL determine the available version.
5. IF a user without `is_staff` changes the instance settings or requests a backup, THEN THE Backend SHALL deny access with HTTP 403.
6. THE OpenInvento SHALL be configurable through environment variables (`PORT`, `APP_URL`, `SECRET_KEY`, `INIT_ADMIN_USERNAME`, `INIT_ADMIN_PASSWORD`, `CREATE_INIT_ADMIN`).
7. THE OpenInvento SHALL be installable with Docker and `docker-compose.yml`.
8. IF a user without `is_superuser` calls `/api/instance-settings/version-check/`, THEN THE Backend SHALL deny access with HTTP 403.

### Requirement 18: Frontend platform

**User Story:** As a user, I want to use the application on mobile and in my language.

#### Acceptance Criteria

1. THE Frontend SHALL be delivered as a progressive web app.
2. THE Frontend SHALL output texts through i18next and the locale files in `src/locales`.
3. WHEN `pnpm run i18n:check` runs, THE Frontend SHALL report missing translation keys.
4. THE Frontend SHALL provide inventory management under `/app/inventory-settings` and categories under `/app/manage-categories-and-fields`.

### Requirement 19: Quality assurance and license

**User Story:** As a maintainer, I want CI to find regressions early.

#### Acceptance Criteria

1. WHEN a push or pull request arrives, THE CI SHALL run the frontend build, the translation check, the Django tests and the nginx configuration check.
2. THE OpenInvento SHALL be licensed under the PolyForm Shield License 1.0.0.
3. WHEN the workflow `security` runs, THE CI SHALL run `manage.py check --deploy`, `bandit` and a Trivy scan.
4. WHEN the workflow `license-check` runs, THE CI SHALL check the licenses of the dependencies.
5. THE Test environment SHALL run the backend tests, `ruff check`, `bandit`, `pnpm build` and ESLint reproducibly in a container, so that a contributor gets the same result as the CI.
