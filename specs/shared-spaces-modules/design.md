# Design Document

## Overview

The spec extends the loans module (reservations, calendar, kits, requests, borrowed items) and adds the modules `stocktake`, `maintenance`, `shopping` and `floorplan`. The offline mode is core in the frontend and only needs a version check for changes in the backend.

Decisions:

- Reservations and loans share one overlap check with half-open intervals `[start, end)`. A loan without a return date counts as open until it is returned.
- Kits are a table of their own in the loans module. If collections are enabled, a kit can be created from a collection. It stays a copy of the list, though, so that kits don't depend on the second module.
- iCal feeds use a random token per feed. The token is revocable and reveals only periods and entry names.
- The stocktake stores marks per entry with `unique(stocktake, entry)`. Concurrent scans use `update_or_create` and don't overwrite each other.
- Offline changes send the last known `updated_at` as a value similar to `If-Unmodified-Since` in the body (`expected_updated_at`). The backend compares it and answers with HTTP 409 if it differs. The offline store uses IndexedDB through the service worker from `vite-plugin-pwa`.
- Property-based testing fits the overlap check, the maintenance due date calculation, the missing amount of the shopping list and the stocktake classification. Properties are therefore added.

## Architecture

```mermaid
flowchart TD
  Loans[Module loans] --> Overlap[Overlap check]
  Loans --> ICal[iCal feed]
  Loans --> Kits
  Stocktake[Module stocktake] --> Scan[Scan flow]
  Stocktake --> Status[Status lost]
  Maint[Module maintenance] --> Reminders[Notification service]
  Shopping[Module shopping] --> LowStock[low_stock_sync]
  Floor[Module floorplan] --> Places[Locations]
  PWA[Service worker + IndexedDB] --> Queue[Queue]
  Queue -->|expected_updated_at| API[Backend]
```

## Components and Interfaces

### Loans extension (Req. 1 to 3)

`Reservation(entry, user, start, end, status)`, `Kit(inventory, name)`, `KitItem(kit, entry)`, `LoanRequest(entry or kit, requester, start, end, state)`, `CalendarToken(user or inventory, token_hash)`. `Loan` gets `return_note`, `return_photo`, `borrowed_from` (text) and `direction` (`out`, `in`). Endpoints: `/api/loans/reservations/`, `/api/loans/kits/`, `/api/loans/requests/`, `/api/loans/calendar/<token>.ics`. Permissions come through `get_role` and the role actions: `borrow` for lending and returning, `request` (viewer level, see `access-auth-notifications`) for requests, `edit` for confirming requests and managing kits and reservations of others. The module `loans` declares `public-page` in its manifest, because the iCal feed `/api/loans/calendar/<token>.ics` is anonymous (token only). Enabling `loans` therefore shows the confirmation dialog of `platform-infrastructure` Requirement 4.4. If collections are enabled, a function `availability(entry)` returns only `free`, `lent` or `reserved` for the public view. Collections call it without depending on loans.

### Module `stocktake` (Req. 4)

`Stocktake(inventory, location, started_by, started_at, closed_at)`, `StocktakeMark(stocktake, entry, state, counted_quantity, marked_by)`. The expected entries are stored as a snapshot at the start. The result is computed when the stocktake is closed. The scan flow uses the slot `scan-actions` from `labels-printing-scan`.

### Module `maintenance` (Req. 5)

`MaintenancePlan(entry, interval_value, interval_unit, next_due)`, `MaintenanceRecord(entry, plan nullable, date, title, notes, cost, performed_by, attachment nullable)`. `next_due = add_interval(date, value, unit)` with an end-of-month rule (31 January plus 1 month gives the last day of February). Reminders go through the notification service. Costs are stored as decimals and shown in the frontend with the currency from the purchase module, if it is enabled.

### Module `shopping` (Req. 6)

`ShoppingItem(inventory, entry nullable, text, amount, auto, checked)`. A hook in `low_stock_sync` updates the automatic items. `missing = max(target or minimum, 0) - quantity`, only if positive. "Put away" uses the core stock API. `ShoppingShareLink(inventory, token_hash, revoked_at)` returns only the open items under a public route. The module declares `public-page` in its manifest for this. The anonymous token routes (iCal feed and share link) get a throttle of their own, modeled on `ContactThrottle` and based on the shared throttle base class from `platform-conformance` (IPv6 per /64). Grouping by vendor is offered only where the purchase module is enabled.

### Module `floorplan` (Req. 7)

`FloorPlan(location, image nullable, shapes JSON)`, `FloorPlanPin(plan, entry, x, y)`. The frontend draws SVG with focusable elements and `aria-label`. If location and entries have dimensions from `entry-modules-collections-purchase`, it converts the rectangles to millimeters and draws to scale. Otherwise, it uses the relative coordinates.

### Offline mode (Req. 8)

Frontend: service worker with `vite-plugin-pwa` (already present), IndexedDB store per inventory, queue as a list of operations. Backend: the write endpoints for quantity, move and stocktake marks accept `expected_updated_at`.

Deleted entries in the delta sync: entries in the trash carry `deleted_at` and are returned in `deleted`. Permanently deleted entries are gone from the entry table, so the permanent deletion (trash purge and `DELETE /api/trash/<uuid>/` from `entry-history-lifecycle-stock`) writes a tombstone `EntryTombstone(uuid, inventory, deleted_at)`. This small table has its own short retention: the instance setting `tombstone_retention_days` (default 30) and a cleanup in the daily scheduler. `GET /api/entries/?inventory=&updated_since=` returns the UUIDs of the tombstones since `updated_since` in `deleted`. If a client was offline longer than the retention, the tombstones may be incomplete. The API then answers with HTTP 410 and `sync_too_old`, and the client reloads the inventory completely.

### API contract

All modules accept sessions and API keys. Additional endpoints: `GET /api/loans/calendar/?inventory=&start=&end=`, `GET /api/loans/kits/<uuid>/open/`, `GET /api/maintenance/due/?inventory=`, `GET /api/shopping/?inventory=&group_by=vendor|category`, `GET /api/floorplan/entries/<uuid>/` and `GET /api/entries/?inventory=&updated_since=` (returns `results` and `deleted`). Calendar, kit view, maintenance overview, shopping list and floor plan only call these endpoints.

Exception to "everything is reachable with an API key": the offline store and the queue technically live in the browser. The conflict check (`expected_updated_at`, HTTP 409) and the delta sync live in the API. API changes: additions only, `expected_updated_at` is optional.

### Texts and dual stack

- Codes: `reservation_overlap`, `invalid_period`, `request_not_allowed`, `kit_incomplete`, `stocktake_closed`, `negative_cost`, `invalid_interval`, `invalid_coordinates`, `stale_entry`, `sync_too_old`, `calendar_token_invalid`, `share_link_revoked`, `rate_limited`.
- The iCal feed, the stocktake CSV and the text output of the shopping list contain no translated texts. Calendar, maintenance and shopping list format date, quantity and cost in the frontend with `Intl`.
- Links in the iCal feed and in the share link are built from `APP_URL`. IPv6 hosts are already in square brackets there (`_normalize_app_url`). A test uses `http://[2001:db8::1]:8080`.

## Data Models

| Model | Fields |
| --- | --- |
| `Reservation` | `entry`, `user`, `start`, `end`, `status` |
| `Kit`, `KitItem` | `inventory`, `name`; `kit`, `entry` |
| `LoanRequest` | `entry`, `kit`, `requester`, `start`, `end`, `state` |
| `CalendarToken` | `user`, `inventory`, `token_hash`, `revoked_at` |
| `Loan` (new) | `return_note`, `return_photo`, `borrowed_from`, `direction` |
| `Stocktake`, `StocktakeMark` | see above |
| `MaintenancePlan`, `MaintenanceRecord` | see above |
| `ShoppingItem` | `inventory`, `entry`, `text`, `amount`, `auto`, `checked` |
| `ShoppingShareLink` | `inventory`, `token_hash`, `created_at`, `revoked_at` |
| `EntryTombstone` | `uuid`, `inventory`, `deleted_at` |
| `InstanceSettings` (new) | `tombstone_retention_days` (default 30) |
| `FloorPlan`, `FloorPlanPin` | `location`, `image`, `shapes`; `plan`, `entry`, `x`, `y` |

## Error Handling

- Overlaps and invalid periods return HTTP 400 with the conflicting period.
- Outdated offline changes return HTTP 409 with the current state.
- An `updated_since` older than the tombstone retention returns HTTP 410 with `sync_too_old`.
- Revoked or unknown iCal tokens return HTTP 404.
- Missing role permissions return HTTP 403.

## Testing Strategy

Tests first, then the full backend suite (`python manage.py test`), `ruff check`, `bandit`, and for the frontend `pnpm run build` and `pnpm run lint`. Property-based testing with Hypothesis (at least 100 examples) for the pure functions. The offline behavior is checked with browser tests if the test environment provides them, otherwise manually in flight mode.

## Correctness Properties

**Property 1: The overlap check matches the reference model**

*For any* set of existing loans and reservations of an entry and any new reservation: it is rejected exactly when its half-open interval intersects one of the existing ones or its end is not after its start.

**Validates: Requirements 1.2, 1.3**

**Property 2: The next due date is after the maintenance**

*For any* date and any positive interval in days, months or years: the computed due date is after the date of the maintenance, and for months and years it falls on the same day or on the last day of the target month.

**Validates: Requirements 5.3**

**Property 3: The missing amount is never negative**

*For any* quantity, minimum quantity and optional target quantity: an automatic item exists exactly when the quantity is below the minimum quantity, and its amount is the positive difference to the target or minimum quantity.

**Validates: Requirements 6.1, 6.2, 6.3**

**Property 4: The stocktake classifies every entry exactly once**

*For any* set of expected entries and any sequence of scans: after closing, every expected entry has exactly one status, found or missing, and every scanned entry that was not expected is unexpected.

**Validates: Requirements 4.2, 4.4, 4.5**

**Property 5: Coordinates stay within the floor plan**

*For any* pair of coordinates: it is stored exactly when both values are between 0 and 1.

**Validates: Requirements 7.2, 7.3**

### Further tests

| Requirement | Strategy |
| --- | --- |
| 1.1, 1.4 to 1.10 | API tests, iCal output as an example, IPv6 host in links |
| 2, 3 | API tests with roles |
| 4.1, 4.3, 4.6 to 4.11 | API tests, test with two concurrent clients |
| 5.1, 5.2, 5.4 to 5.9 | API and job tests, build |
| 6.4 to 6.11 | API tests, share link with a revoked token |
| 7.1, 7.4 to 7.8 | API tests, build, keyboard check |
| 8.5, 8.9 to 8.12 | API tests for HTTP 409, the delta sync, tombstones, their retention and `sync_too_old` |
| 8.1 to 8.4, 8.6 to 8.8, 8.13 | Build, manual offline check in flight mode |
