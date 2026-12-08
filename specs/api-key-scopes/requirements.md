# Requirements Document

## Introduction

This specification adds scopes to API keys. Today a key has all rights of its owner on the views that accept keys. A key can read, change and delete entries, export all data and import. It cannot manage the members of an inventory or the inventory itself, because those views do not accept keys at all. With scopes, an owner can create a key that only reads, a key that also writes, and a key that also manages members and inventories. Then the members and the management of an inventory can accept keys without giving every key the right to add a user or delete an inventory.

The reason for the scopes is the member management. A key that could add a member would give an attacker access that survives the revocation of the key, and the member list shows the e-mail addresses of all users of the instance. So these functions need a scope of their own.

Existing keys keep exactly the functions they have today. Key management, user management, instance settings, the instance backup and the version check stay session-only for every scope.

API access: the scope of a key is created and changed through the API under `/api/api-keys/` (with a session, as before). Every function that a scope allows is an API function. Error codes: `invalid_api_key_scope` and `api_key_scope_insufficient`. IPv6: not applicable, because the change contains no network code and no address handling.

## Glossary

- **Backend**: The Django REST API of OpenInvento under `/api/`.
- **Frontend**: The React application of OpenInvento.
- **Key**: An API key of a user, used with the header `Authorization: Api-Key <key>`.
- **Scope**: The level of a key. One of `read`, `write` and `admin`, in this order. A higher scope includes the lower ones.
- **Safe method**: `GET`, `HEAD` or `OPTIONS`.
- **Lookup request**: A `POST` request that only looks something up or renders a document and changes no data of the inventory (code lookup, PDF rendering, barcode lookup).
- **Session-only function**: A function that does not accept keys with any scope.

## Requirements

### Requirement 1: Scopes of a key

**User Story:** As a user, I want to give a script only the rights it needs, so that a stolen key does as little harm as possible.

#### Acceptance Criteria

1. THE Backend SHALL give every key exactly one scope: `read`, `write` or `admin`.
2. THE Backend SHALL store the scope with the key.
3. WHEN the scope is introduced, THE Backend SHALL set the scope of every existing key to `write`, so that no key gains or loses a function.
4. THE Backend SHALL apply the scope only to requests that are authenticated with a key. Requests with a session SHALL not be restricted by a scope.
5. THE Backend SHALL never give a key more rights than its owner has. A key of a user reaches only the inventories of which the user is a member.

### Requirement 2: Creating and changing keys

**User Story:** As a user, I want to choose the scope when I create a key, so that I do not have to give a key more rights than needed.

#### Acceptance Criteria

1. WHEN a signed-in user creates a key, THE Backend SHALL accept the optional field `scope`. IF the field is missing, THEN THE Backend SHALL use `write`, so that scripts that create keys keep working.
2. IF `scope` is not one of `read`, `write` and `admin`, THEN THE Backend SHALL answer with HTTP 400 and the error code `invalid_api_key_scope`.
3. THE Backend SHALL return the field `scope` when it creates a key, lists keys and renames a key.
4. WHEN a signed-in user changes the scope of an own key, THE Backend SHALL apply the new scope to the next request. The same validation as in 2.2 SHALL apply.
5. THE Backend SHALL accept requests to `/api/api-keys/` only with a session, for every scope, so that a key cannot create a key or change its own scope.

### Requirement 3: What each scope allows

**User Story:** As a user, I want a clear rule for what a key can do, so that I can choose the right scope.

#### Acceptance Criteria

1. THE Backend SHALL allow a key with the scope `read` to send requests with a safe method to the views that accept keys, and lookup requests.
2. THE Backend SHALL allow a key with the scope `write` everything that `read` allows, and to create, change and delete entries, categories, category fields, attachments and provider settings, and to run the inventory import and the image import.
3. THE Backend SHALL allow a key with the scope `admin` everything that `write` allows, and to list, add and remove members of an inventory, and to read, rename and delete an inventory.
4. IF a key has a lower scope than a request needs, THEN THE Backend SHALL answer with HTTP 403, the error code `api_key_scope_insufficient` and the parameter `required` with the name of the needed scope. The request SHALL change nothing.
5. THE Backend SHALL keep key management, user management, instance settings, the instance backup and the version check session-only, for every scope.
6. THE Backend SHALL leave the answers for missing, wrong, revoked and expired keys as they are (HTTP 401).

### Requirement 4: New views declare their scope

**User Story:** As a maintainer, I want a new view that accepts keys to state which scope it needs, so that nobody opens a function to all keys by accident.

#### Acceptance Criteria

1. THE Backend SHALL require every view that accepts keys to declare the scope it needs, either for all methods or per method.
2. IF a view that accepts keys declares nothing, THEN THE Backend SHALL treat it as `admin`.
3. THE test suite SHALL fail for a view that accepts keys without a declared scope.

### Requirement 5: Interface

**User Story:** As a user, I want to choose the scope in the settings, so that I do not need the API for it.

#### Acceptance Criteria

1. THE Frontend SHALL offer the three scopes when a key is created, with the scope `read` selected first, and a short explanation of each scope.
2. THE Frontend SHALL show the scope of every key in the list.
3. THE Frontend SHALL translate the names and explanations of the scopes in every language file.
4. WHERE the Frontend translates API error codes, THE Frontend SHALL translate the error code `api_key_scope_insufficient` too.
