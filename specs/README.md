# Specifications

This folder describes how OpenInvento behaves and how planned changes are meant to behave, next to the code that implements it. A specification is plain Markdown. You can read it, review it and work from it by hand, and any tool can use it the same way.

## What a specification is

One folder per topic. It holds:

| File | Content |
| --- | --- |
| `requirements.md` | The behavior as numbered acceptance criteria in EARS form ("THE Backend SHALL …", "WHEN … THE Backend SHALL …"), grouped by requirement. A bug fix uses `bugfix.md` instead: the current (wrong), the expected and the unchanged behavior. |
| `design.md` | How the requirements are met: data model, endpoints, error codes, tests and the correctness properties that the tests check. |

The plan of the work is not part of a specification. The tasks of a specification are issues. A pull request names the requirements it implements.

A criterion is identified by the number of its requirement and its position, for example `2.3`. These numbers stay stable. A new criterion gets a new number at the end of its requirement.

## Conventions

- Everything in the repository is English.
- Every requirement that changes the API says how the API provides it, which stable error codes it returns instead of free text, and, for network code, how IPv6 is covered. New texts of the API are English. The frontend translates them with i18next.
- A property in `design.md` ends with a line `**Validates: Requirements 1.2, 3.4**`. The check below makes sure that these criteria exist.
- A test names the criterion it checks, in its name or in a comment ("Requirement 2.3"). So a reader finds the tests of a criterion with a text search.
- A specification that replaces criteria of another one says so in its own words (the table in `openinvento-baseline` lists which criteria of the baseline later specifications replace).

## Working on a specification

You need nothing but an editor, a terminal and the commands below.

1. Pick the requirement or the part of it that the change is about. Open or update the issue for the work.
2. Write the tests that describe the criteria. Run them and see them fail, for the right reason.
3. Implement the change until the tests pass. Then clean up without making a test fail.
4. Run the complete checks (below), not only the new tests.
5. Open the pull request. Describe what it changes and why, name the requirements, and say which checks ran and which could not.

If the code and the specification disagree, the specification leads: change the specification first, then the tests, then the code.

## Commands

Backend, in `backend/`:

```sh
python manage.py test
ruff check .
bandit -r . --exclude .venv,data,build
```

Frontend, in `frontend/`:

```sh
pnpm install
pnpm run build
pnpm run i18n:check
pnpm run lint
```

`ruff check` and `pnpm run lint` can report findings that exist already. A pull request must not add new ones.

The specifications themselves, in the repository root:

```sh
node specs/check-specs.mjs
node --test specs/check-specs.test.mjs
```

The check fails when a specification is incomplete, has a file of another kind (for example the configuration of a tool), names a tool or a container engine, refers to a local branch, to a list of tasks or to task numbers, or when a `Validates` line names a criterion that does not exist. The same check runs in the CI.

Containers are optional. The commands above work on the host. Whoever prefers a container can run the same commands in one.

## Overview

| Specification | Topic | Issues |
| --- | --- | --- |
| `openinvento-baseline` | The current behavior, as the reference for characterization tests | #276 |
| `platform-conformance` | One check for instance administrators, one error format with stable codes, English API texts, dual stack (IPv4 and IPv6), target check for outgoing requests | #277 |
| `platform-infrastructure` | PostgreSQL, cache backends, module manifest, pages and settings of modules | #278, #102, #170, #231 |
| `entry-model-core` | Nested locations, entry types as data, attachments and fields for all types, several images, duplicating and templates, identifier prefixes | #273, #139, #80, #225, #180 |
| `entry-history-lifecycle-stock` | Event log, status and archive, trash, tags, relations, units, decimal quantities, lots | #272, #158, #233, #203, #238, #222 |
| `entry-modules-collections-purchase` | Collections, purchase data and value, comments, dimensions and fit check, owner | #274, #214, #216, #241, #140, #236 |
| `access-auth-notifications` | Roles, passkeys and a second factor, notifications outside the app | #270, #219, #237, #215 |
| `data-exchange-backup` | Import of the own export, scheduled backups and restore, foreign importers, personal data | #271, #218, #226, #245, #244 |
| `labels-printing-scan` | Names on labels, pre-printed sheets, contents lists, label printers, quick actions after a scan, NFC tags | #275, #212, #186, #235, #153, #234, #240 |
| `search-bulk-reports` | Full-text search and filters, selection and bulk actions, reports | #279, #20, #217, #242 |
| `shared-spaces-modules` | Reservations, kits, stocktake, maintenance, shopping list, floor plan, offline mode | #280, #224, #236, #221, #220, #223, #243, #239 |
| `spelling-grammar-check` | Spelling and grammar check of the documentation, the specifications and the translations with a local LanguageTool server | #281 |
| `api-key-scopes` | Scopes for API keys (read, write, admin), members and the management of an inventory with a key | |
| `homebox-import-builtin-fields` | Bug fix: model number, serial number and purchase date in the Homebox import | #229 |

## Order between specifications

A specification builds on the ones in this table. The error format and the check for instance administrators (`platform-conformance`, Requirements 1 to 3) come first, because every other specification uses them.

| Specification | Needs |
| --- | --- |
| `platform-infrastructure` | `platform-conformance` Requirements 1 to 3. The backup code first moves into its own module in a refactoring that does not change the behavior. |
| `entry-model-core` | `platform-conformance` Requirements 1 to 3 |
| `entry-history-lifecycle-stock` | `platform-conformance` Requirements 1 to 3 |
| `access-auth-notifications` | `platform-conformance` Requirements 1 to 3. For channels and webhooks (network code) also Requirement 6 (target check and signature). |
| `data-exchange-backup` | `platform-conformance` Requirements 1 to 3 and, for the foreign importers (network code), Requirement 6. The backup code in its own module (see `platform-infrastructure`). |
| `labels-printing-scan` | The label renderer (pull request #204), `platform-conformance` Requirements 1 to 3 and, for the printer drivers, Requirement 6. The endpoints to take and add stock come from `entry-history-lifecycle-stock` (Requirements 7 and 8). |
| `entry-modules-collections-purchase` | `platform-infrastructure` (manifest, pages, module settings), `entry-history-lifecycle-stock` (comments, rules), `entry-model-core` (dimensions). The PDF with the `lang` parameter (Requirements 5.5 to 5.7) needs the PDF texts of `labels-printing-scan`. |
| `search-bulk-reports` | `platform-conformance` Requirements 1 to 3. The same results on PostgreSQL (Requirement 1.7) need `platform-infrastructure`, the CSV of the results (Requirement 3.6) needs `data-exchange-backup` Requirement 2. |
| `shared-spaces-modules` | `platform-infrastructure`, `access-auth-notifications` (roles, notification service), `entry-history-lifecycle-stock` (status, lots), `labels-printing-scan` (slot for quick actions in the stocktake) and the shared throttle class of `platform-conformance` Requirement 5.8. The maintenance costs (5.7), the vendor grouping (6.5, 6.10) and the availability in public collections (2.7) need `entry-modules-collections-purchase`. |
| `spelling-grammar-check` | None |
| `api-key-scopes` | None. If the error format of `platform-conformance` is in place, the two new error codes use it. |
| `homebox-import-builtin-fields` | None. Its target check follows `platform-conformance` Requirement 6.1. |
