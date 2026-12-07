# Design Document

## Overview

The spec builds export and import as two sides of the same format. A shared column schema in `inventory/exchange/schema.py` defines names and value formats. Exporter and importer use only this schema, so that they cannot drift apart. On top come scheduled backups, restore, foreign importers as modules and privacy features.

Decisions:

- One schema, two directions. Each column has `format(value)` and `parse(text)`. A round-trip test guards their equality.
- Imports run in two phases: dry run (plan without writing) and execution in one transaction.
- Foreign importers are one module per source and register in the existing importer registry. They map onto the spreadsheet schema, so that dry run and validation are shared.
- The restore does not replace data inside the running request. It writes a marker file, and the entrypoint applies the backup on restart. This way no worker runs with a half-replaced database.
- Archives are checked for paths on extraction (no `..`, no absolute paths) to prevent zip slip.
- Property-based testing fits the schema (parser and formatter) and the round trip. Properties are therefore added.

## Architecture

```mermaid
flowchart LR
  Export[Exporter] --> Schema[exchange/schema.py]
  Import[Importer] --> Schema
  Import --> Plan[Dry run]
  Plan --> Apply[Execution, one transaction]
  Foreign[Foreign importer modules] --> Registry[importers.py]
  Registry --> Import
  Scheduler[Daily scheduler] --> Backup[Scheduled backup]
  Admin[Admin UI / restore_backup] --> Restore[Check + marker]
  Restore --> Entrypoint[Entrypoint on restart]
```

## Components and Interfaces

### Schema (Req. 1, 2)

`Column(name, getter, format, parse, writable)`. Columns `field:<key>` are created dynamically from the category fields. `location` is the path of the parent entries, separated by ` / `. An optional `location_identifier` resolves duplicate names. The clear marker `<empty>` is a constant.

### Import API (Req. 3, 4)

`POST /api/inventories/<uuid>/import/` with `mode=dry_run|apply`, `format=archive|csv|mapped`, and optionally `mapping` and `create_missing`. The dry run response contains `created`, `updated`, `skipped`, `errors[{row, code, detail, params}]`, `missing_categories`, `missing_fields`. Saved mappings: `ImportMapping(inventory, source, mapping JSON)`.

### Archive (Req. 1)

The export adds `entry` to `attachments.csv` and stores the files under `attachments/`. Write-only fields are removed from the export serializers. The archive import checks beforehand that the target is empty and that no label codes conflict.

### Foreign importers (Req. 5)

Modules `import_snipeit`, `import_grocy`, `import_partdb`. Each provides `fetch(url, token)` and `map(source) -> rows`. Tokens stay in request memory. HTTP calls use short timeouts. `fetch` connects only through `resolve_allowed_target` from `platform-conformance` Requirement 6 and follows no redirects. The import request carries the flag `allow_private` (default `false`) for the source. It is passed to `resolve_allowed_target` and is honored only for members with the role action `admin`, who are the only ones allowed to import (Requirement 3.6). A rejected URL returns HTTP 400 with `target_not_allowed`.

### Backups (Req. 6, 7)

Job `scheduled_backup` in the daily scheduler with the instance settings `backup_schedule` (`off`, `daily`, `weekly`), `backup_keep`, `backup_path`. The creation uses `create_instance_backup()` in `openinvento/backup.py` (the code moved out of `InstanceBackupView`, which stays a thin view). The backup contains a `manifest.json` with version, date, `database_engine` and a hash of the `SECRET_KEY`. WHERE PostgreSQL is active, the backup holds the database dump from `platform-infrastructure` (Requirements 1.5 and 1.6) and the restore applies it with a PostgreSQL method. A backup of another engine is rejected with `backup_version_incompatible`. Restore: endpoint `POST /api/instance-settings/restore/` and command `restore_backup`.

### Privacy (Req. 8, 9)

`GET /api/me/export/` and `DELETE /api/me/`. References to the user in events are set to `NULL` (existing `SET_NULL` pattern). The public page module gets the setting `message_retention_days` and a daily job that removes contact fields from `Notification.metadata`.

### API contract

Import, dry run, mapping, foreign importers, backups (`GET/DELETE /api/instance-settings/backups/<name>/`), restore, data export and account deletion accept sessions and API keys. The mapping dialog in the frontend only sends `mapping` to the import. API changes: the import endpoint gets `mode`, `format`, `mapping` and `create_missing`. Without `mode`, it behaves as before (direct import), so that existing clients don't break.

### Texts and dual stack

- Codes: `inventory_not_empty`, `label_code_conflict`, `import_row_invalid`, `missing_category`, `missing_field`, `unknown_columns`, `source_unreachable`, `source_auth_failed`, `target_not_allowed`, `target_unresolvable`, `backup_invalid`, `backup_version_incompatible`, `backup_not_found`, `backup_unsafe_path`, `secret_key_mismatch`, `last_admin`.
- Exports, the data export and archives are English. The value formats are already language-independent (ISO date, dot as decimal separator, `true`/`false`).
- Foreign importers address sources by host name and connect through the shared target check. Tests with mocked sources at `http://[2001:db8::1]:3000` check the URL handling. Target tests use `::1`, `fc00::1` and `::ffff:127.0.0.1`, with and without `allow_private`.

## Data Models

| Model | Fields |
| --- | --- |
| `ImportMapping` | `inventory`, `source`, `mapping`, `updated_at` |
| `InstanceSettings` (new) | `backup_schedule`, `backup_keep`, `backup_path` |
| Public page setting | `message_retention_days` |

## Error Handling

- Dry run errors are collected and do not abort at the first error.
- The execution runs in `transaction.atomic()`. Any error rolls everything back.
- Invalid archives, zip slip paths and incompatible versions return HTTP 400 with the reason.
- Failed scheduled backups create a notification and a log entry, without secrets.

## Testing Strategy

Tests first, then the full backend suite (`python manage.py test`), `ruff check`, `bandit`, and for the frontend `pnpm run build` and `pnpm run lint`. Property-based testing with Hypothesis (at least 100 examples) for the schema and the round trip. The other requirements use example and integration tests with mocked foreign sources.

## Correctness Properties

**Property 1: Round trip of the spreadsheet CSV**

*For any* generated inventory: exporting as spreadsheet CSV and then importing it unchanged produces a dry run with zero new and zero changed entries.

**Validates: Requirements 2.2, 2.10**

**Property 2: Value formats are reversible**

*For any* value of a supported field type (text, number, boolean, date, barcode, select): `parse(format(value)) == value`, independent of the selected language.

**Validates: Requirements 2.7**

**Property 3: Empty cells change nothing**

*For any* entry and any subset of columns: an import in which only these columns have values and all others are empty changes only the filled columns.

**Validates: Requirements 2.5, 2.6**

**Property 4: Archive round trip**

*For any* generated inventory: exporting as inventory archive and importing it into an empty inventory gives the same entries, hierarchy, identifiers, label codes, field values and attachment files.

**Validates: Requirements 1.1, 1.3**

**Property 5: Errors leave no trace**

*For any* import file with at least one invalid row: after the import attempt, the stored data is identical to the state before.

**Validates: Requirements 3.5**

### Further tests

| Requirement | Strategy |
| --- | --- |
| 1.2, 1.4, 1.5 | Example tests |
| 2.1, 2.3, 2.4, 2.8, 2.9, 2.11 | Example tests, also with a semicolon file |
| 3.1 to 3.4, 3.6 to 3.8 | API tests |
| 4 | API tests, build |
| 5 | Integration with mocked sources, target check with IPv6 addresses |
| 6 | Job tests with a temporary folder |
| 7 | Tests with valid, invalid and zip slip archives |
| 8, 9 | API and job tests |
