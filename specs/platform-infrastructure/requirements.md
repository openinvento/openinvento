# Requirements Document

## Introduction

This spec combines the platform issues #102 (PostgreSQL), #170 (Redis or database cache) and #231 (module manifest, stage 1). Today OpenInvento uses SQLite and a file cache. Modules are `AppConfig` packages without a description, and only the slot `entry-details` is documented. The other feature specs build on these foundations. Stages 2 and 3 of #231 (versioned contract, external modules) are not part of this spec. The error format, English API texts, dual stack in operation and the target check are covered by `platform-conformance`, which this spec refers to.

## Glossary

- **Backend**: The Django REST API of OpenInvento.
- **Frontend**: The React application of OpenInvento.
- **Database configuration**: The environment variables that define the database type and connection.
- **Instance backup**: The ZIP with database and media, created by `create_instance_backup()` in `openinvento/backup.py` and served by `InstanceBackupView`.
- **Cache configuration**: The environment variables that define the cache backend.
- **Module manifest**: The file `module.json` next to a module's `apps.py`.
- **Registry**: The module `modules/registry.py` that finds and checks modules.
- **Uses value**: An entry in the manifest's `uses` (`entry-card`, `page`, `inventory-settings`, `list-actions`, `notify`, `public-page`).
- **Instance settings**: The admin UI with the module list and `InstanceSettings`.
- **Administrator**: A user with `is_superuser`.

## Requirements

### Requirement 1: PostgreSQL as database

**User Story:** As an operator of a larger instance, I want to use PostgreSQL, so that I can scale and run it to my own standards.

#### Acceptance Criteria

1. WHERE the database configuration selects PostgreSQL, THE Backend SHALL set up the Django database with the configured connection data.
2. WHERE no PostgreSQL configuration is set, THE Backend SHALL keep using SQLite at `DATABASE_PATH`.
3. IF the database configuration is incomplete or invalid, THEN THE Backend SHALL abort the start with a message naming the missing variable.
4. WHERE PostgreSQL is active, THE Backend SHALL run all migrations without SQLite-specific statements.
5. WHERE PostgreSQL is active, THE Backend SHALL back up the database with a PostgreSQL method for an instance backup instead of the SQLite backup API.
6. WHERE PostgreSQL is active, THE Backend SHALL keep returning a ZIP with the database dump and media from the instance backup endpoint.
7. THE CI SHALL run the backend tests against SQLite and against PostgreSQL.
8. WHERE `DATABASE_HOST` is an IPv6 literal, THE Backend SHALL connect to PostgreSQL.

### Requirement 2: Cache backends

**User Story:** As an operator, I want to configure Redis or a database cache, so that rate limits apply across several instances.

#### Acceptance Criteria

1. WHERE the cache configuration selects Redis, THE Backend SHALL use Redis as the Django cache.
2. WHERE the cache configuration selects a database cache, THE Backend SHALL use the Django database cache.
3. WHERE no cache configuration is set, THE Backend SHALL keep the current behavior (file cache, `LocMemCache` locally).
4. IF Redis is selected in the configuration and cannot be reached, THEN THE Backend SHALL log a warning with the cause at start-up.
5. WHERE a database cache is active, THE Backend SHALL create the cache table through a migration or a documented command.
6. WHERE `REDIS_URL` contains an IPv6 host in square brackets, THE Backend SHALL connect to Redis.

### Requirement 3: Module manifest

**User Story:** As an administrator, I want to see what a module does before I enable it.

#### Acceptance Criteria

1. THE Registry SHALL read a `module.json` with name, description and `uses` for each module.
2. IF a manifest is missing, contains unknown keys, names an unknown uses value or has no English text, THEN THE Registry SHALL abort the start with a message naming the module and the problem.
3. THE Backend SHALL return the name, description and uses values from the manifest in `available_modules`.
4. THE Registry SHALL require name and description in the manifest in English only, together with a stable translation key `i18n_key`.
5. WHEN the Django system checks run, THE Backend SHALL report an error if a module without the uses value `public-page` contains a view with anonymous access.
6. THE Backend SHALL provide manifests for `loans`, `metrics` and `publicpage` without changing the behavior for users. The manifest of `loans` declares the uses value `public-page`, because the module serves the anonymous iCal feed.
7. THE Backend SHALL return the list of allowed uses values through `/api/modules/`, so that the frontend keeps no list of its own.

### Requirement 4: Module list in the instance settings

**User Story:** As an administrator, I want to see an understandable description for each module.

#### Acceptance Criteria

1. THE Frontend SHALL show the name and description of each module in the current language in the instance settings.
2. THE Frontend SHALL show one fixed, translated sentence for each uses value below the module.
3. THE Frontend SHALL show the sentence for `public-page` in bold.
4. WHEN an administrator wants to enable a module with `public-page`, THE Frontend SHALL ask for confirmation first.
5. THE Frontend SHALL render a slot component registration only if the slot's uses value is listed in the module's manifest.
6. THE Frontend SHALL translate the name and description of a module through `modules.<i18n_key>` from the locale files and show the English text from the manifest only as a fallback.

### Requirement 5: Pages from modules

**User Story:** As a module developer, I want to register a page of my own without changing the core.

#### Acceptance Criteria

1. THE Frontend SHALL provide a function `registerPage` that registers a module's path, title, icon and component.
2. WHEN a module is enabled and uses `page`, THE Frontend SHALL show its page in the router and an entry in the sidebar.
3. WHILE a module is disabled, THE Frontend SHALL hide its route and sidebar entry.
4. WHERE a page is registered as public, THE Frontend SHALL offer it outside `/app` and require `public-page` in the manifest.
5. THE Frontend SHALL include the loans page and the public scan route of the public page module through `registerPage`, so that `main.tsx` and `app-sidebar.tsx` no longer name any module.

### Requirement 6: Typed module settings

**User Story:** As a module developer, I want to declare settings, so that the core takes care of the form and storage.

#### Acceptance Criteria

1. WHERE a manifest declares `settings`, THE Backend SHALL store fields of the types `string`, `secret`, `bool`, `number` and `select` per instance or per inventory.
2. THE Backend SHALL not return the value of a field of type `secret` in any API response.
3. THE Frontend SHALL show a form for declared settings in the instance settings or the inventory settings.
4. IF a sent value does not match the declared type, THEN THE Backend SHALL reject it with a validation error.
5. THE Backend SHALL store values of the type `secret` encrypted, with the same method as the credentials of the third-party providers (`third_party_providers/secrets.py`).
6. THE Backend SHALL allow changing instance settings only for instance administrators (`IsInstanceAdmin`) and inventory settings only for members with the role action `admin`, with sessions and API keys.

### Requirement 7: Documentation

**User Story:** As a module developer, I want to read up on how modules are built.

#### Acceptance Criteria

1. THE OpenInvento SHALL extend `backend/modules/README.md` with the manifest, uses values, page registration and settings.
2. THE OpenInvento SHALL describe the environment variables for database and cache in the documentation.

### Requirement 8: Access by API key

**User Story:** As an operator, I want to use every feature with an API key, so that automations can do everything the UI can do.

#### Acceptance Criteria

1. THE Backend SHALL make every endpoint outside the exception list reachable both with a session and with an API key.
2. THE Backend SHALL keep only login, signup, CSRF, OIDC, the public routes of modules with `public-page`, and the endpoints for passkeys, TOTP, recovery codes and the second factor in the exception list in the code. The endpoints for the second factor accept only a session, because an API key would bypass the second factor (documented in `platform-conformance` Requirement 4.6).
3. WHEN the test suite runs, THE Backend SHALL check for every registered URL that its view accepts an API key or is on the exception list.
4. THE Backend SHALL allow creating, listing and revoking API keys with an API key only WHERE the key has the flag `can_manage_keys`. The flag and its rules are defined in `access-auth-notifications` Requirement 2. IF an API key without this permission tries it, THEN THE Backend SHALL answer with HTTP 403 and the error code `api_key_management_not_allowed`.
5. THE Backend SHALL apply the same permission checks with an API key as with a session.
