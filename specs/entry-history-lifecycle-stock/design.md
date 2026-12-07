# Design Document

## Overview

The spec adds an event log, a lifecycle (status, archive, trash), tags, relations, and units and lots to the data model. The event log is the shared basis. All other parts write events through the same service.

Decisions:

- Events are created in an `events.record(...)` service that serializers, imports and modules call. Signals on every `save` are not used, so that bulk actions can write one event per changed entry in one step.
- The trash uses a field `deleted_at` on the entry. A default manager hides deleted entries. This keeps every existing query correct without adjusting each one.
- The status is a field on the entry. The archive is a filter on the status.
- The quantity of an article with lots is derived (sum). There is no second stored source of truth.
- Property-based testing is left out. The behavior is mostly CRUD, state transitions and integration. The sum rule of lots is checked with example tests using several lots.

## Architecture

```mermaid
flowchart TD
  API[Serializer / service] -->|record| Events[(EntryEvent)]
  Import[Importer / bulk] -->|record_many| Events
  Module[Modules: loans, ...] -->|record| Events
  Entry[InventoryEntry] -->|status, deleted_at| Lifecycle
  Entry --> Lot[Lot]
  Entry --> Tag[Tag M2M]
  Entry --> Rel[EntryRelation]
  Daily[Daily scheduler] --> Purge[Empty trash]
  Daily --> Retention[Clean up events]
```

## Components and Interfaces

### Events (Req. 1, 2)

`inventory/events.py` with `record(entry, actor, kind, before, after)` and `record_many`. The actor is a user or the name of an API key. Endpoint `GET /api/entries/<uuid>/events/` with pagination. A daily job in `openinvento/daily_scheduler.py` deletes events after the retention period from the instance settings. Profile image: `CustomUser.avatar` with the same validators as images.

### Lifecycle (Req. 3, 4)

`InventoryEntry.status`, `status_note`, `status_changed_at`, `deleted_at`, `deleted_by`. `created_by` and `updated_by`, each with a user and an API key reference (Requirement 1.14), are set in the service layer on create and update. The default manager `objects` filters `deleted_at IS NULL`. `all_objects` shows everything. Endpoints: `POST /entries/<uuid>/status/`, `POST /entries/<uuid>/restore/`, `GET /trash/`. An archive filter `?archived=1`. The label lookup allows archived entries but not entries in the trash. The daily job deletes expired entries permanently (`pre_delete` signals remove the files). Every permanent deletion (daily job and `DELETE /api/trash/<uuid>/`) also writes a tombstone for the offline delta sync (`shared-spaces-modules` Requirement 8.10).

### Tags, relations (Req. 5, 6)

`Tag(inventory, name)` with a constraint on `Lower(name)` per inventory, `InventoryEntry.tags` as M2M. `EntryRelation(source, target, kind)` with constraints. The serializer names the opposite direction through a fixed table of relation kinds.

### Units and lots (Req. 7, 8)

`InventoryEntry.quantity` and `min_quantity` become `DecimalField`. `unit` and `pack_size` on the entry. `Lot(entry, quantity, expires_on, batch_number, location nullable)`. The derived quantity is computed by a method `total_quantity()` that sums the lots. A service `consume(entry, amount, lot=None)` picks the earliest lot. `low_stock_sync` and `date_field_sync` use the sum and the earliest expiry date.

### API contract

- Quantities use `serializers.DecimalField(coerce_to_string=False)`, so that clients keep receiving numbers.
- `below_minimum` is computed in the serializer from the quantity (or the lot sum) and the minimum quantity. `ShelfSection.tsx` and `AreaDetailScreen.tsx` only read this field.
- Named behavior change: `DELETE /api/entries/<uuid>/` moves the entry to the trash instead of deleting it right away. Status code and response shape stay the same. Permanent deletion goes through `DELETE /api/trash/<uuid>/`.
- History, status, trash, tags, relations and lots accept sessions and API keys.
- `created_by` and `updated_by` are returned for every entry as `{"kind": "user" | "api_key", "name": …}` (the username, or the name of the API key), and are `null` after the account or the key is deleted. They are stored on the entry, so they do not depend on the event retention.
- Endpoints for the features of this spec: `/api/lots/` (create, change, delete lots), `/api/tags/`, `/api/entry-relations/`, `POST /api/entries/<uuid>/take/` and `POST /api/entries/<uuid>/add/`.
  - `take` uses the service `consume` and accepts an optional `lot`. Without `lot` it takes from the lot with the earliest expiry date.
  - `add` accepts `amount` or the optional `packs` (the amount is then `packs * pack_size`) and an optional new lot (quantity, expiry date, batch number, location).
  - `labels-printing-scan` has no `take` or `add` endpoint of its own and calls these two endpoints from the action sheet.
  - `move` stays in the entry management (`POST /api/entries/<uuid>/move/`, see `labels-printing-scan`).

### Texts and dual stack

- Codes: `entry_not_in_trash`, `restore_target_missing`, `negative_quantity`, `whole_quantity_required`, `quantity_exceeded` (one code for withdrawals above the available quantity, with or without lots), `duplicate_tag`, `cross_inventory_tag`, `invalid_relation`.
- Event kinds (`created`, `updated`, `moved`, …), statuses (`active`, `broken`, …), relation kinds and units are English keys. The frontend translates them under `events.*`, `status.*`, `relations.*` and `units.*` and formats quantities with `Intl.NumberFormat`.
- No network features, so nothing specific to IPv6.

## Data Models

| Model | Fields |
| --- | --- |
| `EntryEvent` | `inventory`, `entry` (nullable), `entry_name`, `actor_user`, `actor_key`, `kind`, `before`, `after`, `created_at` |
| `InventoryEntry` (new) | `status`, `status_note`, `status_changed_at`, `deleted_at`, `deleted_by`, `unit`, `pack_size`, `tags`, `created_by`, `created_by_key`, `updated_by`, `updated_by_key` (foreign keys to the user and to `UserAPIKey`, all `SET_NULL`, like `deleted_by`; the same pair of references as `actor_user` and `actor_key` of `EntryEvent`) |
| `Tag` | `inventory`, `name` |
| `EntryRelation` | `source`, `target`, `kind` |
| `Lot` | `entry`, `quantity`, `expires_on`, `batch_number`, `location` |
| `CustomUser` (new) | `avatar` |

## Error Handling

- Invalid state transitions (restoring an entry that is not deleted) return HTTP 409.
- Exceeding the available quantity (`quantity_exceeded`), negative quantities and non-whole quantities for "piece" return HTTP 400.
- Relations across inventories or to the entry itself return HTTP 400.
- If writing an event fails, the whole change is rolled back (shared transaction).

## Testing Strategy

Tests first, then the full backend suite (`python manage.py test`), `ruff check`, `bandit`, and for the frontend `pnpm run build` and `pnpm run lint`. Property-based testing is left out for the reasons above. Example tests with the Django test suite apply.

| Requirement | Strategy |
| --- | --- |
| 1, 2 | API tests, job test with a fixed time |
| 3, 4 | API and manager tests, test of the permanent deletion |
| 5, 6 | API tests |
| 7, 8 | API and migration tests, tests of the stock and expiry jobs |
| Frontend | `pnpm build`, ESLint, `i18n:check` |
