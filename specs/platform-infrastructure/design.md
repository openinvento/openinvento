# Design Document

## Overview

The spec delivers three independent building blocks: PostgreSQL support, configurable caches, and a module manifest with page registration and typed settings. The blocks do not change existing behavior as long as no new environment variables are set.

Decisions:

- The manifest is JSON. It can be read and checked without importing the module. This keeps the door open for a reviewed module catalog (stage 3 of #231).
- Module discovery stays behind the registry. A second source can be added there later.
- The proposal from the comment on #231 (three PRs) is adopted. The open questions about JSON versus `AppConfig` attributes and about translations in the manifest are answered with "JSON" and "English only plus `i18n_key`, translations in the locale files", unless the maintainers decide otherwise. This keeps all frontend translations in one place.
- Property-based testing is left out. The blocks are configuration, integration and UI. Example-based tests and system checks fit better.

## Architecture

```mermaid
flowchart TD
  Settings[settings.py] -->|DATABASE_ENGINE, DATABASE_*| DB[(SQLite or PostgreSQL)]
  Settings -->|CACHE_BACKEND, REDIS_URL| Cache[(File, Redis, DB cache)]
  Registry[modules/registry.py] -->|reads| Manifest[module.json]
  Registry --> Check[Django system check]
  Registry --> API[available_modules API]
  API --> AdminUI[Instance settings]
  Reg2[registerPage / registerSlot] --> Router[main.tsx / sidebar]
```

## Components and Interfaces

### Database (Req. 1)

`settings.py` reads `DATABASE_ENGINE` (`sqlite` by default, `postgresql`) and `DATABASE_HOST`, `DATABASE_PORT`, `DATABASE_NAME`, `DATABASE_USER`, `DATABASE_PASSWORD`. Passwords come only from the environment. The driver `psycopg` is added to `pyproject.toml` with an exact version. `create_instance_backup()` in `openinvento/backup.py` chooses by database engine between `copy_database` (SQLite, also in `backup.py`) and a path based on `pg_dump`. `InstanceBackupView` stays thin: it checks permissions and calls `create_instance_backup()`. The code moves into this module first, in a refactoring that does not change the behavior. The Docker build must include `pg_dump`. The migrations are checked for SQLite-specific operations.

### Cache (Req. 2)

`settings.py` reads `CACHE_BACKEND` (`file` by default, `redis`, `database`) and `REDIS_URL`. For `database`, `entrypoint.sh` calls `createcachetable`. The existing rule for local and test runs (`LocMemCache`) stays.

### Manifest and registry (Req. 3, 4)

`module.json`:

```json
{
  "name": "Public page",
  "description": "Shows a contact page to people who scan a label.",
  "i18n_key": "publicpage",
  "uses": ["entry-card", "public-page"],
  "settings": {"instance": [], "inventory": []}
}
```

`registry.py` validates strictly (known keys, known uses values, English text required). A system check through `django.core.checks.register` walks each module's `urlconf` and reports views with `AllowAny` or empty `authentication_classes` without `public-page`.

### Frontend (Req. 4, 5)

`slot-manager.ts` gets `registerPage(module, {path, title, icon, component, public?})`. Router and sidebar read the registrations. The existing `EnabledModuleRoute` wraps each page. The translations of the sentences live under `settings.admin.modules.uses.<value>` in all locales.

### Module settings (Req. 6)

New model `ModuleSetting(module, inventory nullable, key, value JSON)` with a unique constraint on `(module, inventory, key)`. A serializer enforces the type from the manifest and never returns `secret`. It is built together with the first module that needs it (collections, #214). Instance settings are writable only for `IsInstanceAdmin`, inventory settings only with the role action `admin` (Requirement 6.6).

### Access by API key (Req. 8)

The API key authentication from `account_auth/authentication.py` is added to `DEFAULT_AUTHENTICATION_CLASSES` next to `SessionAuthentication`. All views then accept API keys without each one needing `StandardOrAPIKeyAuthMixin`. Exceptions set `authentication_classes` explicitly and are listed in `openinvento/api_access.py` (`API_KEY_EXEMPT_VIEWS`). The list contains login, signup, CSRF, OIDC, the public routes and the session-only endpoints for passkeys, TOTP, recovery codes and `mfa/verify`. Managing API keys with an API key needs the flag `can_manage_keys` on `UserAPIKey` (default `false`, only a session may set it); without it the answer is HTTP 403 with `api_key_management_not_allowed`. A test walks `get_resolver().url_patterns` recursively, resolves each view and checks both. Upstream, API keys are currently missing on, among others, import, attachments, magic import, members, loans, public page settings, notifications, `me`, instance settings, backup and version check (see `openinvento-baseline` 3.7).

API changes: the spec only extends the API. New fields (`description`, `uses` in `available_modules`) are added, existing fields stay.

### Texts and dual stack

- Error format, codes and English texts follow `platform-conformance` Requirements 2 and 3. Codes of this spec: `invalid_module_setting`, `module_unavailable`, `invalid_setting_type`, `api_key_management_not_allowed`, `database_config_missing` (start-up only, not in the API).
- Name and description in the manifest are English, the translation lives under `modules.<i18n_key>` in all four locale files.
- Database and Redis addresses may be IPv6 literals. Tests use `DATABASE_HOST=::1` and `REDIS_URL=redis://[::1]:6379/0`. Dual stack for nginx and gunicorn is covered by `platform-conformance` Requirement 5.

## Data Models

| Model | Fields |
| --- | --- |
| `ModuleSetting` | `module`, `inventory` (nullable), `key`, `value` (JSON), unique on `(module, inventory, key)` |
| `UserAPIKey` (new field) | `can_manage_keys` (default `false`) |

The manifest fields are configuration only and not stored in the database.

## Error Handling

- An invalid database or cache configuration aborts the start with the variable name (database) or logs a warning (Redis unreachable).
- Invalid manifests raise `ImproperlyConfigured` with module and problem.
- Invalid setting values return HTTP 400.
- A failed `pg_dump` returns HTTP 500 with an error message and does not write an incomplete ZIP.

## Testing Strategy

Property-based testing is left out (configuration, integration, UI). Tests are written first.

- Unit tests: registry with valid manifests and one invalid variant per rule, system check, settings serializer (types, `secret`).
- Integration: SQLite and PostgreSQL test matrix in CI. Backup test for both databases. Cache test with a Redis service container.
- Frontend: `pnpm build`, ESLint, `i18n:check`. A browser test only for the confirmation dialog and the module list, if a test environment is available.
- Locally, the checks run in a container or on the host: backend tests, `ruff check`, `bandit`.

| Requirement | Strategy |
| --- | --- |
| 1 | Integration (CI matrix), example tests |
| 2 | Example tests, smoke |
| 3 | Unit and system check |
| 4, 5 | Build, ESLint, component check |
| 6 | Unit and API |
| 7 | Review |
| 8 | URL walk test, API tests |
