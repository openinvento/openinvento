# Design Document

## Overview

The spec delivers four modules (collections, purchase details, comments, fit check) and two small core additions (dimensions as default fields and an owner on the entry). The modules plug in through the manifest, slots and `registerPage`. The core only changes where the issues classify the feature as core (dimensions, owner).

Decisions:

- Each module is a package of its own under `backend/modules/<name>` with `module.json`, its own table and its own frontend under `frontend/modules/<name>`.
- Public collections declare `public-page`. The system check from `platform-infrastructure` ensures that anonymous views are not allowed otherwise.
- Collections belong to exactly one inventory, as agreed in #214. An optional parent field is prepared but not offered in the UI.
- Purchase details stay a module with a table of its own. The global default field `purchase_date` stays in core and is shown by the module as well.
- The fit check is pure calculation on dimensions and placement. It only suggests and changes nothing.
- Property-based testing fits the fit check (capacity formula, rotation) and the value totals. Properties are therefore added.

## Architecture

```mermaid
flowchart TD
  Manifest[module.json] --> Registry
  Registry --> Collections
  Registry --> Purchase
  Registry --> Comments
  Registry --> Fit[Fit check]
  Collections -->|entry-details slot| EntryPage
  Purchase -->|entry-details slot| EntryPage
  Comments -->|entry-details slot| EntryPage
  Fit --> Dim[Dimensions: global fields]
  Purchase --> Att[Attachment receipt]
  Comments --> Notif[Notifications]
  Collections --> Public[Public route]
```

## Components and Interfaces

### Collections (Req. 1 to 3)

Models `Collection(inventory, name, description, cover, is_public, parent nullable, tag_rule nullable)` and `CollectionEntry(collection, entry, excluded_from_public)`. Endpoints `/api/collections/`, `/api/collections/<uuid>/entries/` and, public, `/api/collections/public/<uuid>/`. Rule-based entries are computed from the tag at query time and not stored, so that they follow the tag.

### Purchase details (Req. 4, 5)

Model `Purchase(entry 1:1, price, vendor, order_number, receipt FK nullable, sold_at, sold_price, sold_to)` and `InventoryCurrency(inventory 1:1, code)`. The value service sums over a location's subtree with a recursive query and leaves out archived entries. Report through `reportlab` (PDF) and CSV.

### Comments (Req. 6)

Model `Comment(entry, author, text, photo nullable, created_at, edited_at)`. Mentions are resolved from `@name` against the inventory's members on save and delivered through the same notification path as core. Comments are written as events.

### Dimensions, placement, fit check (Req. 7 to 8)

Dimensions are default fields `height`, `width`, `depth` (number with unit) in `category_defaults`. The module `fitcheck` stores `Placement(entry 1:1, column, row, stack, rotated)`. Pure functions in `fitcheck/geometry.py`:

```text
capacity   = floor(W_level / W_box) * floor(D_level / D_box) * floor(H_level / H_box)
free width = W_level - sum(column widths)
```

`rotated` swaps width and depth. `suggest(level, box)` tries both orientations. Optional type fields `margin_mm` and `stacking_height_mm` (in the type defaults from `entry-model-core`) are applied before the calculation: the margin increases width and depth, and the stacking height replaces the height from the second container of a stack onwards. The grid endpoint creates entries in one transaction.

### Owner (Req. 9)

`InventoryEntry.owner_user` (FK nullable) and `owner_name` (text). The serializer checks the membership. When moving to another inventory, the API answers with a question if the owner is not a member there.

### API contract

All modules deliver their features as an API and accept sessions and API keys: `/api/collections/`, `/api/purchase/` (purchase details, currency, `GET /api/purchase/values/?location=<uuid>`, report), `/api/comments/`, `/api/fitcheck/` (placement, check, grid). The frontend cards only call these endpoints. Moving with the owner question uses the parameter `owner_action` (`remove`, `keep_as_text`). API changes: additions only.

### Texts and dual stack

- Codes: `cross_inventory_collection`, `collection_not_public`, `negative_price`, `receipt_not_attachment`, `invalid_currency`, `comment_not_author`, `invalid_placement`, `grid_too_large`, `owner_not_member`, `owner_action_required`.
- Deliberate, documented exception to "API texts are always English": the PDF of the insurance report accepts `lang` and takes its fixed texts from `inventory/pdf_texts.py` (from `labels-printing-scan`), because it is a printed document handed to third parties. The CSV version stays English. The exception is also written in `platform-conformance` Requirement 3.2. Data such as names stays untranslated. Dates in the PDF are ISO dates, amounts carry the ISO currency code.
- Notifications for mentions are English and carry `kind` and `metadata`, the frontend translates them.
- No network features, so nothing specific to IPv6.

## Data Models

| Model | Fields |
| --- | --- |
| `Collection` | `inventory`, `name`, `description`, `cover`, `is_public`, `parent`, `tag_rule` |
| `CollectionEntry` | `collection`, `entry`, `excluded_from_public` |
| `Purchase` | `entry`, `price`, `vendor`, `order_number`, `receipt`, `sold_at`, `sold_price`, `sold_to` |
| `InventoryCurrency` | `inventory`, `code` |
| `Comment` | `entry`, `author`, `text`, `photo`, `created_at`, `edited_at` |
| `Placement` | `entry`, `column`, `row`, `stack`, `rotated` |
| `InventoryEntry` (new) | `owner_user`, `owner_name` |

## Error Handling

- Collections that are not public answer public requests with HTTP 404, so that their existence is not revealed.
- Invalid prices, placements, grids and owners return HTTP 400.
- Changing someone else's comment returns HTTP 403. Deleting a comment is allowed for the author and for members with the role admin in the inventory. Instance administrators have no implicit right and need their own admin role in that inventory. Everyone else gets HTTP 403 with `comment_not_author`.
- The grid is created in one transaction. A failure leaves no partial results.

## Testing Strategy

Tests first, then the full backend suite (`python manage.py test`), `ruff check`, `bandit`, and for the frontend `pnpm run build` and `pnpm run lint`. Property-based testing with Hypothesis (at least 100 examples) for the pure functions of the fit check and the value calculation. The other requirements use API example tests (collections, purchase details, comments, placement, owner, reports), plus a system check for `public-page`.

## Correctness Properties

**Property 1: Capacity is the product of the axis quotients**

*For any* positive dimensions of location and container: the computed capacity equals the product of the rounded-down quotients per axis and is never greater than the volume ratio.

**Validates: Requirements 8.4**

**Property 2: Rotation swaps width and depth**

*For any* container: the capacity with rotated orientation equals the capacity of the container with width and depth swapped, and `suggest` returns at least the maximum of both orientations.

**Validates: Requirements 8.3, 8.6**

**Property 3: Free space is never larger than the location**

*For any* valid placement: the free width, depth and height are at most as large as the dimensions of the location.

**Validates: Requirements 8.5**

**Property 4: The total value is the sum of the single values**

*For any* subtree with prices and quantities: the total value of the location equals the sum of the values of all non-archived descendants with a price, and entries without a price are counted separately.

**Validates: Requirements 4.5, 4.6, 4.7, 4.8**

**Property 5: Public collections reveal no locations**

*For any* public collection with any entries: the anonymous response contains no location information and no excluded entries.

**Validates: Requirements 2.2, 2.3, 2.4**

### Further tests

| Requirement | Strategy |
| --- | --- |
| 1, 3 | API example tests |
| 2.1, 2.5 to 2.7 | API example and system check |
| 4.1 to 4.3, 4.9 to 4.12, 5 | API example tests, build |
| 6 | API example tests, notification test |
| 7 | Example tests |
| 8.1, 8.2, 8.7 to 8.10 | API example tests |
| 9 | API example tests |
