# Requirements Document

## Introduction

This spec combines issues that describe how entries behave over time: #158 (event log, "who changed what"), #233 (status, archive and trash), #203 (tags), #238 (relations between entries) and #222 (units, decimal quantities and lots). The event log is the basis for notifications, bulk actions, imports and the maintenance and stocktake modules. Profile images from #158 are a separate, small part. The spec requires `entry-model-core`, because that spec opens attachments and fields to all types.

## Glossary

- **Backend**: The Django REST API of OpenInvento.
- **Frontend**: The React application of OpenInvento.
- **Entry**: A node in the inventory tree (`InventoryEntry`).
- **Event**: A record in the event log (`EntryEvent`) with entry, actor, time, kind, and the values before and after.
- **Actor**: A user or an API key that triggers a change.
- **Event kind**: The kind of an event, for example created, updated, deleted, moved, quantity_changed.
- **Status**: The lifecycle state of an entry (active, broken, lost, sold, given_away, disposed).
- **Archive**: The set of entries with a status other than active and broken.
- **Trash**: The state of deleted entries that can still be restored.
- **Retention period**: The time in days that entries stay in the trash (30 by default).
- **Tag**: A marker (`Tag`) that can be assigned to an entry several times.
- **Relation**: A directed link between two entries of an inventory (`EntryRelation`).
- **Relation kind**: accessory_of, spare_part_for, fits or see_also.
- **Unit**: The unit of an article's quantity (piece, m, cm, l, ml, kg, g or custom).
- **Lot**: A part of an article's stock with its own quantity, expiry date, batch number and optional location (`Lot`).
- **Inventory**: A container (`Inventory`) with members and entries.
- **Member**: A user who belongs to an inventory.
- **Administrator**: A user with `is_superuser`.

## Requirements

### Requirement 1: Event log

**User Story:** As a member, I want to see who changed an entry and when, so that changes can be traced.

#### Acceptance Criteria

1. WHEN an entry is created, changed, deleted or moved, THE Backend SHALL store an event with actor, time, kind, and the values before and after.
2. WHEN the quantity of an entry changes, THE Backend SHALL store an event `quantity_changed` with the old and the new value.
3. WHEN an image or attachment is added or removed, THE Backend SHALL store an event.
4. WHEN an entry is moved to another inventory, THE Backend SHALL store an event `moved` with the old and the new inventory.
5. WHEN an entry is deleted, THE Backend SHALL keep its events and copy the entry's name into each event.
6. WHEN a client requests the history of an entry, THE Backend SHALL return the events only to members of the inventory.
7. THE Backend SHALL write events in the service and serializer layer, not through signals on every `save`.
8. WHERE a module writes events of its own kind, THE Backend SHALL store them in the same log.
9. THE Frontend SHALL show a "History" section as well as "Created by" and "Last changed by" on the entry page.
10. WHERE a retention period in days is set for events, THE Backend SHALL delete older events daily. THE Backend SHALL let only instance administrators (`IsInstanceAdmin`) set this period, through `PATCH /api/instance-settings/`.
11. WHERE no retention period is set, THE Backend SHALL keep events without limit.
12. THE Backend SHALL store events with a stable English kind and values, without translated texts.
13. THE Frontend SHALL show events translated by their kind and values.
14. THE Backend SHALL deliver `created_by` and `updated_by` for each entry in the API (as `{"kind": "user" | "api_key", "name": …}`, `null` after the account or the API key is deleted), independent of the retention period of the events.

### Requirement 2: Profile images

**User Story:** As a user, I want to set a profile image, so that I can be recognized in the history.

#### Acceptance Criteria

1. WHEN a user uploads a profile image as JPEG or PNG, THE Backend SHALL assign it to the user.
2. IF a profile image is invalid or exceeds `MAX_FILE_SIZE`, THEN THE Backend SHALL reject it with a validation error.
3. THE Frontend SHALL show the profile image in the history and in the member list.

### Requirement 3: Status and archive

**User Story:** As a member, I want to mark an entry as sold, lost or disposed of, so that its data is kept.

#### Acceptance Criteria

1. THE Backend SHALL store a status for each entry, with `active` as the default.
2. WHEN a member changes the status, THE Backend SHALL optionally store a date and a note for the change and write an event.
3. WHILE an entry has the status sold, given_away, disposed or lost, THE Backend SHALL hide it from lists, search and counts by default.
4. WHERE a filter "show archive" is set, THE Backend SHALL include archived entries.
5. WHEN a client resolves the label code of an archived entry, THE Backend SHALL return the entry together with its status.
6. WHILE an entry has the status broken, THE Backend SHALL keep showing it in lists and counts.
7. THE Frontend SHALL show a banner with the status for archived entries.

### Requirement 4: Trash

**User Story:** As a member, I want to be able to restore deleted entries.

#### Acceptance Criteria

1. WHEN a member deletes an entry, THE Backend SHALL move it to the trash instead of deleting it permanently.
2. WHEN an entry with sub-entries is moved to the trash, THE Backend SHALL move its contents with it.
3. WHEN a member restores an entry from the trash, THE Backend SHALL put it back in its original place together with its contents.
4. IF the original place no longer exists, THEN THE Backend SHALL restore the entry directly in the inventory, as far as its type allows, and otherwise reject the restore with HTTP 409 and the error code `restore_target_missing`.
5. WHEN the retention period ends, THE Backend SHALL delete the entry permanently and remove its files.
6. THE Backend SHALL make the retention period configurable per instance, with 30 days as the default. Only instance administrators (`IsInstanceAdmin`) may change it, through `PATCH /api/instance-settings/`.
7. WHILE an entry is in the trash, THE Backend SHALL hide it from lists, search and label resolution.
8. WHEN a client sends `DELETE /api/entries/<uuid>/`, THE Backend SHALL respond with HTTP 204 as before and move the entry to the trash.
9. WHEN a member sends `DELETE /api/trash/<uuid>/`, THE Backend SHALL delete the entry permanently right away.

### Requirement 5: Tags

**User Story:** As a member, I want to mark entries with tags, so that I can filter them.

#### Acceptance Criteria

1. WHEN a member creates a tag, THE Backend SHALL assign it to the inventory.
2. THE Backend SHALL store each tag name at most once per inventory, ignoring case.
3. THE Backend SHALL assign any number of tags to an entry.
4. WHEN a client requests a list with a tag filter, THE Backend SHALL return only entries with all given tags.
5. IF a tag and an entry belong to different inventories, THEN THE Backend SHALL reject the assignment with a validation error.
6. WHEN a tag is deleted, THE Backend SHALL remove its assignment from all entries and keep the entries.

### Requirement 6: Relations between entries

**User Story:** As a member, I want to link accessories and spare parts to a device.

#### Acceptance Criteria

1. WHEN a member links two entries of the same inventory, THE Backend SHALL store a relation of one of the kinds accessory_of, spare_part_for, fits or see_also.
2. IF the entries belong to different inventories or are the same entry, THEN THE Backend SHALL reject the relation with a validation error.
3. THE Backend SHALL store at most one relation per pair and kind.
4. THE Frontend SHALL show the relation on both entries, labeled with the opposite direction on the other side.
5. WHEN an entry is lent out or moved, THE Frontend SHALL offer to take its accessories along.
6. WHEN a relation is created or deleted, THE Backend SHALL write an event.
7. WHEN an entry is deleted, THE Backend SHALL remove its relations.

### Requirement 7: Units and decimal quantities

**User Story:** As a member, I want to record 2.5 m of cable or 0.75 l of glue.

#### Acceptance Criteria

1. THE Backend SHALL store a unit for each article, with the key `piece` as the default.
2. THE Backend SHALL store the quantity and the minimum quantity as decimal numbers.
3. WHILE the unit is `piece`, THE Backend SHALL accept only whole quantities.
4. IF a quantity is negative, THEN THE Backend SHALL reject it with a validation error.
5. WHERE a pack size is set, THE Backend SHALL increase the quantity by the pack size when a pack is added.
6. THE Backend SHALL take over existing whole quantities unchanged with the unit `piece` during the migration.
7. THE Frontend SHALL show quantities with their unit and show the key `piece` translated (`units.piece`).
8. THE Backend SHALL return `quantity` and `min_quantity` in the API as JSON numbers, not as strings.
9. THE Backend SHALL return a field `below_minimum` for each article with stock tracking.
10. THE Frontend SHALL read the state "below minimum" only from `below_minimum` and not compute it itself.
11. THE Frontend SHALL format quantities with their unit through `Intl.NumberFormat` in the selected language.
12. THE Backend SHALL store units as stable English keys (`piece`, `m`, `cm`, `l`, `ml`, `kg`, `g`) and keep custom units unchanged as entered data.

### Requirement 8: Lots

**User Story:** As a member, I want to keep packs with different expiry dates apart.

#### Acceptance Criteria

1. WHERE an article uses stock tracking, THE Backend SHALL optionally store lots with quantity, expiry date, batch number and location.
2. WHILE an article has lots, THE Backend SHALL compute its quantity as the sum of the lot quantities.
3. WHILE an article has no lots, THE Backend SHALL behave as before.
4. WHEN a member takes stock, THE Backend SHALL take it from the lot with the earliest expiry date by default.
5. WHERE a member chooses another lot, THE Backend SHALL take the stock from that lot.
6. IF a withdrawal exceeds the quantity of the lot, THEN THE Backend SHALL reject it with HTTP 400 and the error code `quantity_exceeded`, which is the same code as for a withdrawal from an article without lots.
7. THE Backend SHALL use the earliest expiry date of the lots for expiry reminders.
8. WHEN a lot changes, THE Backend SHALL write an event.
