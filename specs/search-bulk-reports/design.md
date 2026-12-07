# Design Document

## Overview

The spec replaces the simple name search with a search over a normalized search index and adds combinable filters, saved filters, multi-selection with bulk actions and a reports module. A shared filter building block returns querysets. Search, export, bulk actions and reports all use it.

Decisions:

- No external search service. A field `search_text` on the entry holds the normalized contents (name, description, identifier, label code, barcodes, text fields). It is recomputed on save, when barcodes and field values change and when a `Label` is created (first print, `assign`, NFC, duplicating), because the label code is part of the index. The search uses `icontains` per word. This returns the same results on SQLite and PostgreSQL. FTS5 and PostgreSQL full-text search can follow later as acceleration behind the same interface.
- Normalization: lower case, `ä→ae`, `ö→oe`, `ü→ue`, `ß→ss`, then Unicode NFKD without combining characters.
- Bulk actions run in `transaction.atomic()` and check all entries first, before writing.
- Property-based testing fits normalization, the AND combination and the filter combination against a reference model in Python. Properties are therefore added.

## Architecture

```mermaid
flowchart LR
  UI[Search / lists / reports] --> API[/api/search/]
  API --> Filters[inventory/filters.py]
  Filters --> Index[search_text]
  Bulk[/api/entries/bulk/] --> Filters
  Bulk --> Events[Events]
  Reports[Module reports] --> Filters
  Saved[SavedFilter] --> API
```

## Components and Interfaces

### Search and filters (Req. 1, 2)

`inventory/filters.py` with `normalize(text)`, `apply_text(qs, text)` and `apply_filters(qs, params)`. Parameters: `q`, `type`, `category`, `location` (including descendants through a recursive query), `tag`, `collection`, `field.<key>.<op>` (`lt`, `gt`, `eq`, `between`), `stock` (`below_min`, `zero`, `tracked`, `untracked`), `has_image`, `has_attachment`, `no_category`, `loan` (`lent`, `overdue`), `all_inventories`. The membership check is always the first filter.

### Saved filters (Req. 3)

`SavedFilter(owner, inventory, name, query JSON, shared)`. Endpoint `/api/saved-filters/`. The frontend serializes its state into `URLSearchParams`. The table view uses the existing UI components. The column choice is stored in `localStorage`.

### Bulk actions (Req. 4, 5)

`POST /api/entries/bulk/` with `{ action, entries: [uuid], params }`. A registry `BULK_ACTIONS` assigns a check function and an execute function to each action. Modules add their own actions through the same registry and the slot `list-actions`. Each registry entry names the role action of the matching single operation (`edit`, `admin` for deleting). For moving to another inventory, the check function tests `edit` in both inventories and runs before anything is written.

### Module `reports` (Req. 6)

Read-only endpoints under `/api/reports/<name>/`. Similar names through normalized names and `difflib.SequenceMatcher` with a threshold of 0.9 within a category. The results are lists of entry UUIDs that the frontend combines with the selection.

### API contract

- `/api/search/` stays backwards compatible: the same response fields, and `q` becomes optional as soon as filters are set. New results (all types, more fields) are a named extension.
- `POST /api/entries/bulk/` with `dry_run=true` returns `{affected, nested}` for the delete confirmation. A failed bulk action returns `code: bulk_action_failed` and `params: {entry, code}` with the UUID of the affected entry and the code of the cause.
- The CSV of the search results comes from the exporter of `data-exchange-backup` Requirement 2 with the same filter parameters as `/api/search/`. The report names are `unused`, `duplicates`, `incomplete` and `expiring`.
- Selection, scan mode and table columns are pure UI state. All actions go through the API, also with API keys.

### Texts and dual stack

- Codes: `invalid_filter`, `module_inactive`, `bulk_action_failed`, `selection_too_large`, `field_not_shared`.
- The normalization (NFKD without combining characters plus transliteration of `ä`, `ö`, `ü`, `ß`) also covers Spanish and French accents. Report names are English keys, the frontend translates them under `reports.*`.
- No network features, so nothing specific to IPv6.

## Data Models

| Model | Fields |
| --- | --- |
| `InventoryEntry` (new) | `search_text` (text, indexed) |
| `SavedFilter` | `owner`, `inventory`, `name`, `query`, `shared` |

## Error Handling

- Invalid filters return HTTP 400 with the filter's name.
- Failed bulk actions return HTTP 400 with the code and the affected entry and change nothing.
- Selections that are too large return HTTP 400.
- A missing module (loans, collections) leads to HTTP 400 for its filter, not to a crash.

## Testing Strategy

Tests first, then the full backend suite (`python manage.py test`), `ruff check`, `bandit`, and for the frontend `pnpm run build` and `pnpm run lint`. The search tests run in the CI matrix against SQLite and PostgreSQL. Property-based testing with Hypothesis (at least 100 examples) against a Python reference model.

## Correctness Properties

**Property 1: Normalization is idempotent**

*For any* string: `normalize(normalize(s)) == normalize(s)`, and variants with an umlaut or its transliteration (`ü` and `ue`) and with different case produce the same normal form.

**Validates: Requirements 1.4**

**Property 2: Search matches the reference model**

*For any* set of entries and any search text: the search results are exactly the entries whose normalized search text contains every normalized word, regardless of the word order.

**Validates: Requirements 1.2, 1.3**

**Property 3: Filters are an intersection**

*For any* combination of filters: the result of the combination is the intersection of the results of the single filters.

**Validates: Requirements 2.7**

**Property 4: No results from other inventories**

*For any* user, search text and filters: every result belongs to an inventory the user is a member of.

**Validates: Requirements 1.5, 1.6**

**Property 5: Bulk actions are all or nothing**

*For any* selection with at least one entry for which the action is not allowed: after the request, all entries are unchanged.

**Validates: Requirements 5.3**

### Further tests

| Requirement | Strategy |
| --- | --- |
| 1.1, 1.7 to 1.9 | Example tests in the CI matrix |
| 2.1 to 2.6, 2.8, 2.9 | API example tests |
| 3 | API tests, build |
| 4 | Build, ESLint, component check |
| 5.1, 5.2, 5.4 to 5.11 | API tests |
| 6 | API tests with sample data |
