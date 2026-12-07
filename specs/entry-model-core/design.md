# Design Document

## Overview

The spec replaces the hard-coded type configuration with data, opens attachments and fields to all entry types, and adds duplicating, templates and identifier prefixes. It follows the staged plan from #139 (stages 1 and 2) and keeps the steps small, because one large rework caused many regressions in other projects.

Decisions:

- The base type (`location`, `container`, `article`) carries the behavior. Custom types inherit it. This keeps loans and "delete with contents" explainable without extra switches.
- The type rules are fixed for all types: locations in locations, containers in locations and containers, articles in locations, containers and articles. Containers in articles stay forbidden. Locations, containers and articles may sit directly in the inventory without a parent (all base types get the root permission; today only area and article have it). Existing combinations stay valid (Requirement 1.8). Custom rules (stage 3) are excluded.
- `InventoryEntry.image` is not removed right away. The migration copies it into `EntryImage`, and the field stays for backwards compatibility until frontend and API have switched.
- Type defaults and templates share one mechanism (`apply_defaults`).
- Property-based testing fits the hierarchy validation (no cycles, type rules) and the identifier generation. Properties are therefore added.

## Architecture

```mermaid
flowchart TD
  EntryType -->|base_type| Rules[Hierarchy rules]
  Entry[InventoryEntry] -->|type FK| EntryType
  Entry --> Images[EntryImage]
  Entry --> Att[ArticleAttachment: kind, url]
  Entry --> FV[ArticleFieldValue]
  Template[EntryTemplate] --> Apply[apply_defaults]
  EntryType --> Apply
  Apply --> Entry
  Category -->|identifier_prefix| IdGen[Identifier generation]
  IdGen --> Entry
```

## Components and Interfaces

### Type rules (Req. 1, 2)

`INVENTORY_ENTRY_TYPE_CONFIG` is replaced by a rule table per base type. `InventoryEntry.clean()` checks through `entry.type.base_type` and `parent.type.base_type`. The table is derived from today's `INVENTORY_ENTRY_TYPE_CONFIG` (`backend/inventory/models.py`): area allows shelf, box and article; shelf allows box and article; box allows box and article; article allows article. Stage 1 adds locations inside locations and sets `allow_root` to true for all types (today area and article true, shelf and box false). The migration changes no existing entry. New endpoints: `/api/entry-types/` (viewset, filtered by inventory). The entry's `type` field is migrated in two steps: first a new field `entry_type` (FK) with a data migration, then backend and frontend switch to it. The database column may be dropped afterward, but the API field `type` stays with the short name (read and write), so that scripts don't break.

Frontend: `mapEntryLocations` and the special logic for areas and boxes are replaced by one location page that works on `base_type`.

### Attachments, fields, images (Req. 3, 4)

`ArticleAttachmentsView` loses the restriction to articles. `ArticleAttachment` gets `kind` and `url` (nullable). `file` becomes nullable, with the constraint: exactly one of `file` or `url`. New model `EntryImage(entry, file, is_main, position)` with a constraint for at most one main image per entry. `CategoryField` gets `entry_types` (many-to-many, empty means all types).

### Duplicating and templates (Req. 5)

`POST /api/entries/<uuid>/duplicate/` with `count`. `EntryTemplate(inventory, name, payload JSON)`. `apply_defaults(entry_type | template)` returns the form prefill.

### Prefix (Req. 6)

`ArticleCategory.identifier_prefix` (at most 4 characters). The generation appends random characters to the prefix so that the total length stays 7. Uniqueness per inventory stays guaranteed by the existing constraint.

### API contract

- `/api/entry-types/` returns `{uuid, short_name, name, icon, base_type, allowed_parent_types, capabilities: {field_values, attachments, loanable, delete_with_contents}}`. With this, the frontend replaces its about 42 fixed type comparisons and the rules in `inventory-move.ts`.
- `GET /api/entries/prefill/?entry_type=<uuid>&template=<uuid>` returns the prefill from `apply_defaults`.
- `POST /api/entries/<uuid>/duplicate/`, `/api/entry-templates/` and the image endpoints accept sessions and API keys.
- API changes: additions only. `type` and `image` stay as fields, `entry_type` and `images` are added.

### Texts and dual stack

- Codes: `invalid_parent_type`, `entry_cycle`, `cross_inventory_parent`, `cross_inventory_category`, `entry_type_in_use`, `invalid_link`, `invalid_image`, `file_too_large`, `duplicate_count_out_of_range`, `invalid_identifier_prefix`.
- Default types and attachment kinds have English keys. The frontend translates them under `entryTypes.<short_name>` and `attachmentKinds.<kind>`. Custom type names are data and stay untranslated.
- When duplicating, the frontend sends the translated name of the copy. Without a name, the backend appends " (copy)".
- Link attachments are checked with `urllib.parse` and accept IPv6 literals in square brackets. A test uses `https://[2001:db8::1]/manual.pdf`.

## Data Models

| Model | New or changed fields |
| --- | --- |
| `EntryType` | `inventory`, `name`, `icon`, `base_type`, `defaults` (JSON), `is_default` |
| `InventoryEntry` | `entry_type` (FK), later without the `type` text column |
| `EntryImage` | `entry`, `file`, `is_main`, `position` |
| `ArticleAttachment` | `kind`, `url`, `file` nullable |
| `CategoryField` | `entry_types` (M2M) |
| `EntryTemplate` | `inventory`, `name`, `payload` |
| `ArticleCategory` | `identifier_prefix` |

## Error Handling

- Hierarchy and type rule violations return HTTP 400 with the field names.
- Deleting a type in use returns HTTP 409 with the number of entries.
- Invalid links, files or prefixes return HTTP 400.
- A failed data migration aborts and leaves the database unchanged (transaction).

## Testing Strategy

Tests first, then the full backend suite (`python manage.py test`), `ruff check`, `bandit`, and for the frontend `pnpm run build` and `pnpm run lint`.

Property-based testing with Hypothesis (at least 100 examples per property) for the hierarchy and identifier logic. Everything else uses example-based tests (CRUD, migration, UI).

## Correctness Properties

**Property 1: The hierarchy stays free of cycles and follows the type rules**

*For any* sequence of create and move operations on the entries of an inventory: every successfully saved hierarchy is free of cycles, stays within the same inventory and follows the type rules of the base type.

**Validates: Requirements 1.2, 1.4, 1.5**

**Property 2: Moving keeps subtrees intact**

*For any* location with any subtree: after the move, the set of descendants is the same and every descendant has the same parent entry as before.

**Validates: Requirements 1.6**

**Property 3: The type migration is lossless**

*For any* set of entries with an old type: after the data migration, every entry refers to the default type with the same name, and parent-child relationships are unchanged.

**Validates: Requirements 2.3, 1.8**

**Property 4: At most one main image**

*For any* sequence of image operations (add, set as main image, delete) on an entry: after each operation, the entry has no images or exactly one main image.

**Validates: Requirements 4.2, 4.3, 4.4**

**Property 5: Duplicating keeps the content and creates new identifiers**

*For any* entry and any `n` between 1 and 100: duplicating creates `n` new entries in the same place with the same category and field values, and all identifiers and label codes differ from each other and from the original.

**Validates: Requirements 5.1, 5.2, 5.3**

**Property 6: Prefixed identifiers are valid and unique**

*For any* category with a valid prefix: every newly generated identifier starts with the prefix, consists only of characters from the alphabet and is unique in the inventory.

**Validates: Requirements 6.1, 6.2, 6.5**

**Property 7: Link validation**

*For any* string: a link is stored exactly when the string is a valid URL with the scheme `http` or `https`.

**Validates: Requirements 3.5, 3.6**

### Further tests

| Requirement | Strategy |
| --- | --- |
| 1.1, 1.3, 1.7 | Example tests and build |
| 2.1, 2.2, 2.4 to 2.16 | API example tests, build |
| 3.1 to 3.4, 3.7 to 3.9 | API tests, component check |
| 4.1, 4.5 to 4.9 | Migration and API tests |
| 5.4 to 5.11 | API tests |
| 6.3, 6.4, 6.6 | Example tests |
