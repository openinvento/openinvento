# Design Document

## Overview

This design describes the existing architecture of OpenInvento and defines how the baseline behavior from the requirements is secured by characterization tests. It does not change production code. The goal is a reliable safety net for future changes.

Key decisions:

- The behavior is secured with the existing Django tests (`manage.py test`). No new test framework is added.
- Property-based testing is not used. The baseline behavior consists of configuration, CRUD, integration and UI. Example-based tests fit it better.
- The frontend has no test suite in CI (`--passWithNoTests`). It is secured by the build, type checking and `i18n:check`.
- Statements derived only from models and URLs are confirmed by a test first. If the result differs, the difference is named as a deviation. The baseline stays a snapshot, and a replacing spec sets the target behavior.
- All checks can run in a container test environment that mirrors the CI. The plain commands work on the host as well.
- Characterization tests for criteria that the scope table in requirements.md marks as replaced get the prefix `baseline_` in their test name and a comment naming the replacing spec. The replacing spec adjusts them in its first test task.

## Findings to clarify

The check for administrator rights is inconsistent in the code. This is only recorded here, not changed:

| Endpoint | Check |
| --- | --- |
| `PATCH /api/instance-settings/` | `is_staff` |
| `GET /api/instance-settings/backup/` | `IsAdminUser` (`is_staff`) |
| `GET /api/instance-settings/version-check/` | `is_superuser` |
| Deleting an inventory managed through OIDC | `is_superuser` |

In practice, the serializer, the OIDC group sync and `create_superuser` always set both flags together. The difference is therefore an inconsistency, not a bug.

Findings on API-first (every feature reachable through the API, rules delivered by the backend):

- API keys are only accepted on views with `StandardOrAPIKeyAuthMixin` (Requirement 3.7). The export accepts API keys, the import does not.
- `ShelfSection.tsx` and `AreaDetailScreen.tsx` compare `minimum_quantity` in the frontend themselves. The API has no field for this today.
- The frontend contains about 42 comparisons against type names, and `inventory-move.ts` has move rules of its own next to `INVENTORY_ENTRY_TYPE_CONFIG`.

Findings on dual stack and languages:

- nginx only listens on IPv4 (`listen 80 default_server;`), gunicorn binds `0.0.0.0:8000`, `TRUSTED_PROXY_IPS` defaults to `127.0.0.1` only, and there is no container health check.
- Anonymous rate limits count per single address. With IPv6 this can be bypassed within a /64.
- `validate_file_size` returns a German text. No error response contains a code.
- The frontend has hard-coded English `aria-label`, `placeholder` and `title` values, for example in `article-icon-picker.tsx`.
- Already fine: `_host_from_url` puts IPv6 in square brackets, OIDC knows `::1`, `gettext` is not used, and `en`, `de`, `es` and `fr` are complete.


## Architecture

```mermaid
flowchart LR
  Browser[Frontend PWA<br/>React + Vite] -->|/api, session + CSRF| Nginx
  Client[Scripts] -->|API key| Nginx
  Nginx --> Django[Backend<br/>Django + DRF]
  Django --> DB[(Database)]
  Django --> Media[(Media storage)]
  Django -->|HTTP| Ext[Third-party providers<br/>Gemini, OpenAI, Ollama, barcode services]
  Django -->|OIDC| IdP[OIDC provider]
  Sched[Daily scheduler] --> Django
```

The backend is split into Django apps:

| App | Purpose |
| --- | --- |
| `account_auth` | Users, sessions, OIDC, API keys, notifications, instance settings |
| `inventory` | Inventories, entries, categories, fields, attachments, codes, search, import and export |
| `third_party_providers` | Management of external services and encrypted credentials |
| `ai_features` | Object detection through Gemini, OpenAI and Ollama |
| `openinvento` | Settings, root URLs, health, backup, version check, scheduler, protected media |
| `modules` | Registry and the optional modules `loans`, `publicpage`, `metrics` |

The frontend lives in `frontend/src` (routes, layouts, components, locales, slots). Module UIs live in `frontend/modules/<name>` and plug in through `registerSlot`.

## Components and Interfaces

### Authentication (Requirements 1 to 3)

Endpoints under `/api/`: `signup/`, `login/`, `logout/`, `csrf/`, `me/`, `login-config/`, `credentials/reset/`, `api-keys/`, `users/`. OIDC uses `oidc/authenticate/` and `oidc/callback/`, based on `mozilla-django-oidc`. `account_auth/authentication.py` provides the API key authentication. `oidc_groups.py` syncs groups with inventories.

### Inventory (Requirements 4 to 10)

`IsInventoryMember` checks for inventories and objects with an `inventory` reference whether the user is a member. There are no roles. Third-party providers (`ThirdPartyProviderViewSet`) are also per inventory and can be managed by all members. Field values and attachments are limited to articles. `SearchView` only searches with `name__icontains` in articles and boxes. `/api/codes/qr-settings/` is read-only. The setting itself is `InstanceSettings.qr_codes_include_url`. `InventoryEntry.save()` calls `full_clean()`. `clean()` enforces the type rules from `INVENTORY_ENTRY_TYPE_CONFIG`, the same inventory and the absence of cycles.

| Entry type | Allowed parents | Root allowed |
| --- | --- | --- |
| area | none | yes |
| shelf | area | no |
| box | area, shelf, box | no |
| article | area, shelf, box, article | yes |

Further endpoints: `inventories/`, `entries/`, `article-categories/`, `category-fields/`, `article-attachments/`, `inventories/<uuid>/members|export|import/`, `dashboard/`, `search/`, `codes/lookup|pdf|qr-settings/`, `barcodes/lookup/`, `entries/magic-import/`.

### Codes (Requirement 8)

`generate_random_code` uses `secrets.choice` over the Crockford alphabet. `Label` is bound to the entry with a `OneToOneField` and stays stable when the entry is moved. `label_codes.py` and `code_utils.py` encapsulate format and grouping. `barcodes.py` defines `BarcodeKind`.

### Modules (Requirements 13 to 16)

`modules/registry.py` checks module names (`^[a-z][a-z0-9_]*$`), finds the package, requires exactly one `AppConfig` and includes `urls.py` under `api/<url_prefix>`. `InstanceSettings.enabled_modules` controls activation. `modules/middleware.py` blocks the routes of disabled modules. The frontend renders slot components only for enabled modules.

### Operation (Requirements 12, 17 to 19)

`openinvento/daily_scheduler.py` runs `low_stock_sync`, `date_field_sync` and `update_check`. `protected_media_view` serves media after a permission check. Docker, nginx (`docker/nginx.conf`) and `docker-compose.yml` make up the deployment. CI runs through `ci.yml` (frontend build, `i18n:check`, Django tests, nginx check; ESLint commented out, no `ruff`) and `security.yml` (`check --deploy`, `bandit`, Trivy). Notifications are created directly through `create_notification`. Public page messages go to all members of the inventory.

### Test environment (Requirement 19.5)

For the backend, `docker/backend-test.Containerfile` and `docker/test-backend.sh` run `manage.py test`, `ruff check` and `bandit` (modes `test`, `lint`, `security`, `all`, with the repository mounted read-only). For the frontend, `docker/frontend-test.Containerfile` and `docker/test-frontend.sh` run `pnpm build`, `pnpm lint` and `pnpm i18n:check` in the same way. A failure aborts with a non-zero exit code. For the PostgreSQL matrix from `platform-infrastructure`, a pod with a PostgreSQL container is added later.

### API contract

This specification adds and changes no endpoint, field or error code. It describes the existing API under `/api/` and secures it with tests that call it as a client, with a session or with an API key where the endpoint allows it. Where the baseline differs from the target behavior, the replacing specification defines the change (see the "Replaced by" table in the requirements).

## Data Models

```mermaid
erDiagram
  CustomUser }o--o{ Inventory : inventories
  CustomUser ||--o{ UserAPIKey : api_keys
  CustomUser ||--o{ OIDCIdentity : oidc_identities
  CustomUser ||--o{ Notification : notifications
  Inventory ||--o{ InventoryEntry : entries
  Inventory ||--o{ ArticleCategory : has
  Inventory ||--o{ CategoryField : has
  InventoryEntry ||--o{ InventoryEntry : children
  InventoryEntry ||--o| Label : label
  InventoryEntry ||--o{ Barcode : barcodes
  InventoryEntry ||--o{ ArticleAttachment : attachments
  InventoryEntry ||--o{ ArticleFieldValue : field_values
  InventoryEntry ||--o{ Loan : loans
  ArticleCategory ||--o{ CategoryField : fields
  CategoryField ||--o{ ArticleFieldValue : article_values
```

Key constraints: `(identifier, inventory)` unique for entries, `(entry, field)` unique for field values, `(entry, value)` unique for barcodes, `(issuer, subject)` unique for OIDC identities, `(user, source_key)` unique for a non-empty key. `InstanceSettings` is a singleton with `pk=1`.

## Error Handling

- Model validation raises `ValidationError`. DRF turns it into HTTP 400.
- Unauthenticated requests get 401 or 403. Non-members get 403 (`IsInventoryMember`) or 404.
- Invalid module names cause a `ValueError` at start-up.
- A missing third-party configuration leads to an error response for AI and barcode features instead of a crash.
- Invalid import files abort the import with an error message.

## Testing Strategy

Property-based testing is left out because the baseline mostly describes integration, configuration and CRUD. Instead:

- Backend: Django `TestCase` with DRF `APIClient`. Existing tests live in `account_auth/tests`, `inventory/tests`, `third_party_providers/tests`, `openinvento/tests` and `modules/*/tests`. New tests close the gaps per requirement.
- Integration: tests with mocked external services for OIDC, AI and barcode lookup. There are no real network calls.
- Frontend: `pnpm run build` (including `tsc -b`) and `pnpm run i18n:check`. A component test suite is not part of this spec.
- Smoke: health endpoint, Docker build and nginx configuration check in CI.

### Requirement coverage

| Requirement | Test strategy |
| --- | --- |
| 1, 2, 3 | API tests, OIDC with a mocked provider |
| 4, 5, 6 | API and model tests |
| 7 | Model and view tests with test files |
| 8 | Unit tests for codes, API tests for PDF and lookup |
| 9, 10 | API tests with sample data and a Homebox fixture |
| 11 | API tests with mocked providers |
| 12 | Tests of the jobs and the notification API |
| 13 to 16 | Registry unit tests and module API tests |
| 17 | API tests and smoke |
| 18 | Build and `i18n:check` |
| 19.1 to 19.4 | CI run |
| 19.5 | Smoke: `docker/test-backend.sh` and `docker/test-frontend.sh` pass in a container |
