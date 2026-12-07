# Requirements Document

## Introduction

This spec combines the workflows for shared spaces such as clubs, hack and maker spaces and households: #224 (reservations, calendar and kits in the loans module), #236 (borrowing from others, the loans part), #221 (stocktake by scanning), #220 (maintenance log with intervals), #223 (shopping list from low stock), #243 (floor plan view) and #239 (offline mode). According to the roadmap in #228, these parts need the roles from `access-auth-notifications`, the event log from `entry-history-lifecycle-stock` and module pages from `platform-infrastructure`. The owner on the entry from #236 is covered by `entry-modules-collections-purchase`.

## Glossary

- **Backend**: The Django REST API of OpenInvento.
- **Frontend**: The React application of OpenInvento (PWA).
- **Loan**: A record in the loans module (`Loan`).
- **Reservation**: A planned loan for a period in the future.
- **Kit**: A fixed group of entries that is lent out together.
- **Request**: A reservation or loan that a member without the right to lend asks for.
- **Borrowed item**: An entry that a member has borrowed from another person.
- **Stocktake**: A check that compares the expected entries of a location with the ones found.
- **Stocktake status**: One of the stable English keys `found`, `missing`, `unexpected` or `moved`.
- **Maintenance**: A logged intervention on an entry with date, title, note, cost and the person who did it.
- **Maintenance plan**: A recurring interval for the maintenance of an entry.
- **Shopping list**: The list of missing quantities and manual items of an inventory.
- **Floor plan**: An image or simple rectangles for a location on which entries are placed.
- **Offline store**: The entries and images kept locally in the browser.
- **Queue**: The locally stored changes that are sent when a connection is available.
- **Member**: A user who belongs to an inventory.

## Requirements

### Requirement 1: Reservations

**User Story:** As a member, I want to reserve a device for a period, so that it is free then.

#### Acceptance Criteria

1. WHERE the loans module is enabled, THE Backend SHALL store reservations with entry, start and end.
2. IF a reservation overlaps an existing loan or reservation of the same entry, THEN THE Backend SHALL reject it with a validation error.
3. IF the end of a reservation is not after its start, THEN THE Backend SHALL reject it with a validation error.
4. WHEN the period of a reservation starts and a member confirms it, THE Backend SHALL create a loan from it.
5. THE Frontend SHALL show the loans and reservations of an inventory in a month and a week view.
6. THE Backend SHALL provide an iCal feed per user and per inventory with a secret, revocable token.
7. THE Backend SHALL send reminders through the notification service before a reservation starts and before a loan is due.
8. WHEN a client requests loans and reservations with an inventory and a period, THE Backend SHALL return only the items in this period.
9. THE Backend SHALL output iCal feeds with English fixed texts and untranslated entry names.
10. THE Backend SHALL build links in the iCal feed from `APP_URL` and put IPv6 hosts in square brackets.
11. THE Backend SHALL protect the iCal feed and the share links of the shopping list with a rate limit of their own per client address (IPv6 per /64, see `platform-conformance` Requirement 5.8) and answer above the limit with HTTP 429 and the error code `rate_limited`.

### Requirement 2: Kits, requests and returns

**User Story:** As a club, I want to lend out things that belong together as one and to confirm requests.

#### Acceptance Criteria

1. THE Backend SHALL store kits with a name and a fixed list of entries of one inventory.
2. WHEN a kit is lent out, THE Backend SHALL create a loan for each entry of the kit.
3. WHILE a kit is partly returned, THE Frontend SHALL show the entries that are still missing.
4. WHILE a member has the role viewer, THE Backend SHALL allow the member to make requests, through the role action `request` (see `access-auth-notifications` Requirement 1.3).
5. WHEN a member with the right to lend confirms a request, THE Backend SHALL create a reservation or a loan from it.
6. WHEN a loan is returned, THE Backend SHALL optionally store a note on the condition and a photo.
7. WHERE the collections module is enabled and a public collection shows availability, THE Backend SHALL return only the stable keys `free`, `lent` or `reserved` per entry, without person and without period.
8. THE Backend SHALL return the entries that are still open for a partly returned kit.

### Requirement 3: Borrowed items

**User Story:** As a member, I want to record what I have borrowed, so that I return it in time.

#### Acceptance Criteria

1. WHERE the loans module is enabled, THE Backend SHALL mark an entry as borrowed with lender, start and return date.
2. THE Backend SHALL create the same reminders for borrowed items as for loans.
3. THE Frontend SHALL show borrowed items separately from own loans.

### Requirement 4: Stocktake

**User Story:** As a club, I want to check a storage room by scanning, so that the inventory matches reality.

#### Acceptance Criteria

1. WHERE the stocktake module is enabled, THE Backend SHALL start a stocktake for a location with all expected entries including nested entries.
2. WHEN a member scans or ticks an expected entry in a running stocktake, THE Backend SHALL mark it as found.
3. WHERE an entry uses stock tracking, THE Backend SHALL store the counted quantity.
4. WHEN a member scans an entry that is not expected, THE Backend SHALL mark it as unexpected and offer "Move here".
5. WHEN a member closes the stocktake, THE Backend SHALL report the entries that were not found as missing.
6. WHEN a member chooses "lost" for missing entries, THE Backend SHALL set their status to lost.
7. THE Backend SHALL allow several members to work on the same stocktake at the same time without losing marks.
8. THE Backend SHALL output a summary with the statuses `found`, `missing`, `unexpected` and `moved` and the quantity changes as CSV.
9. WHERE a check interval is set for the inventory, THE Backend SHALL store the last check date per entry and send reminders for locations that are due.
10. THE Backend SHALL limit starting and closing a stocktake to members with the role editor or higher.
11. THE Backend SHALL output the stocktake summary with English column names.

### Requirement 5: Maintenance log

**User Story:** As a member, I want to log maintenance and be reminded of the next one.

#### Acceptance Criteria

1. WHERE the maintenance module is enabled, THE Backend SHALL store maintenance records with date, title, note, cost, the person who did it and an optional attachment for entries of all types.
2. THE Backend SHALL store maintenance plans with an interval in days, months or years.
3. WHEN a maintenance is logged for a plan, THE Backend SHALL compute the next due date from the date and the interval.
4. THE Backend SHALL notify about due maintenance through the existing reminder mechanism.
5. THE Frontend SHALL show an overview of due maintenance per inventory, overdue ones first.
6. IF a cost is negative, THEN THE Backend SHALL reject it with a validation error.
7. WHERE the purchase module is enabled, THE Frontend SHALL show maintenance costs in the inventory's currency.
8. THE Backend SHALL return due maintenance per inventory sorted by due date, overdue ones first.
9. THE Frontend SHALL format dates and costs through `Intl` in the selected language.

### Requirement 6: Shopping list

**User Story:** As a member, I want a shopping list that fills itself from low stock.

#### Acceptance Criteria

1. WHERE the shopping list module is enabled, THE Backend SHALL put entries below their minimum quantity on the list with the missing amount.
2. WHERE a target quantity is set, THE Backend SHALL compute the missing amount up to the target quantity.
3. WHEN the stock of an entry reaches the minimum quantity again, THE Backend SHALL remove the automatic item.
4. THE Backend SHALL allow manual items as an existing article or as free text.
5. THE Frontend SHALL group items by category and, WHERE the purchase module is enabled, by vendor.
6. WHEN a member "puts away" ticked items, THE Backend SHALL add the bought amount to the stock.
7. WHERE lots are available, THE Backend SHALL create a new lot with an expiry date when putting items away.
8. THE Backend SHALL output the list as text and through an API endpoint.
9. WHEN a member creates a share link, THE Backend SHALL create a revocable link with a secret token that shows only the open items of the list.
10. WHEN a client requests the shopping list with `group_by`, THE Backend SHALL return the items grouped by category and, WHERE the purchase module is enabled, by vendor.
11. THE Backend SHALL build the text output of the shopping list only from quantity, unit and name, without fixed texts.

### Requirement 7: Floor plan

**User Story:** As a new member, I want to see on a plan where a shelf stands.

#### Acceptance Criteria

1. WHERE the floor plan module is enabled, THE Backend SHALL store a floor plan per location as an image or as a list of rectangles.
2. THE Backend SHALL place entries on the floor plan with relative coordinates.
3. IF coordinates are outside the range 0 to 1, THEN THE Backend SHALL reject them with a validation error.
4. WHEN a member clicks a placement on the floor plan, THE Frontend SHALL open the entry.
5. WHEN an entry is searched for or scanned and lies on a floor plan, THE Frontend SHALL highlight its place on the floor plan.
6. THE Frontend SHALL make placements reachable by keyboard and label them with their names.
7. WHERE the location and its placed entries have dimensions, THE Frontend SHALL draw the entries to scale on the floor plan.
8. WHEN a client requests the floor plan of an entry, THE Backend SHALL return the floor plan and the placement of the entry or of its nearest placed ancestor.

### Requirement 8: Offline mode

**User Story:** As a member, I want to look things up and change quantities in the basement without Wi-Fi.

#### Acceptance Criteria

1. THE Frontend SHALL keep the entries of the inventories used on the device with reduced images in the offline store and update them in the background.
2. WHILE there is no connection, THE Frontend SHALL show entries from the offline store and resolve labels.
3. WHILE there is no connection, THE Frontend SHALL put quantity changes, moves, stocktake marks and quick actions into the queue.
4. WHEN the connection is back, THE Frontend SHALL send the queue in the order of recording.
5. IF an entry was changed since the last sync, THEN THE Backend SHALL reject the queued change with HTTP 409.
6. WHEN the backend rejects a queued change with HTTP 409, THE Frontend SHALL keep it for review instead of discarding it.
7. THE Frontend SHALL show the state online or offline and the number of waiting changes.
8. WHEN a user signs out, THE Frontend SHALL delete the offline store and the queue.
9. WHEN a client requests entries with `updated_since`, THE Backend SHALL return only the entries changed since then and the UUIDs of the entries deleted since then, including permanently deleted entries (from the tombstones of Requirement 8.10).
10. WHEN an entry is permanently deleted, THE Backend SHALL write a tombstone with the UUID, the inventory and the time of deletion.
11. THE Backend SHALL keep tombstones for a retention period in days, set through the instance setting `tombstone_retention_days` (default 30, changed through `PATCH /api/instance-settings/` by instance administrators only), and remove older tombstones in the daily job.
12. IF the value of `updated_since` is older than the retention period of the tombstones, THEN THE Backend SHALL answer with HTTP 410 and the error code `sync_too_old`.
13. WHEN the backend answers with `sync_too_old`, THE Frontend SHALL discard the offline store of the inventory and reload the inventory completely, and keep queued changes for review as in Requirement 8.6.
