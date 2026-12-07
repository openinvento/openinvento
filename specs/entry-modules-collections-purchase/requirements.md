# Requirements Document

## Introduction

This spec combines issues that work as optional modules or small core additions on the entry: #214 (collections), #216 (purchase details and inventory value), #241 (comments), #140 (dimensions, placement and fit check) and #236 (owner). The modules use the module manifest and `registerPage` from `platform-infrastructure` and the slot `entry-details`. #140 requires `entry-model-core`, and #236 and #241 benefit from the event log in `entry-history-lifecycle-stock`. Borrowing things from other people (also #236) belongs to the spec `shared-spaces-modules`.

## Glossary

- **Backend**: The Django REST API of OpenInvento.
- **Frontend**: The React application of OpenInvento.
- **Module**: An optional package under `backend/modules/` with a manifest.
- **Collection**: A curated group of entries of an inventory with name, description and cover image.
- **Public collection**: A collection that is visible without signing in.
- **Purchase details**: Price per piece, purchase date, vendor, order or invoice number and receipt of an article.
- **Receipt**: An attachment of the entry with the attachment kind receipt.
- **Currency**: The ISO 4217 code set per inventory for display.
- **Value**: Price times quantity with stock tracking, otherwise the price.
- **Comment**: A text post by a member about an entry.
- **Mention**: An `@name` in a comment that notifies a member.
- **Dimensions**: Height, width and depth of an entry in a unit.
- **Placement**: Column, row, stack position and orientation of a container in its location.
- **Fit check**: The calculation of the capacity and free space of a location.
- **Owner**: A member or a free-text name to whom an entry belongs.
- **Member**: A user who belongs to an inventory.
- **Entry**: A node in the inventory tree (`InventoryEntry`).

## Requirements

### Requirement 1: Collections

**User Story:** As a member, I want to put entries together into collections, so that I can look at or share a selection.

#### Acceptance Criteria

1. WHERE the collections module is enabled, THE Backend SHALL store collections with name, description and an optional cover image per inventory.
2. THE Backend SHALL assign each collection to exactly one inventory.
3. IF an entry belongs to another inventory than the collection, THEN THE Backend SHALL reject the assignment with a validation error.
4. THE Backend SHALL assign an entry to any number of collections.
5. THE Frontend SHALL show a page of its own with the list of collections, and a page per collection with its entries and their locations.
6. THE Frontend SHALL show the entry's collections in the slot `entry-details` on the entry page and allow adding and removing them.
7. THE Backend SHALL provide an optional parent field within the same inventory in the data structure, without offering nesting in the UI.

### Requirement 2: Public collections

**User Story:** As a member, I want to share a collection with people who have no account.

#### Acceptance Criteria

1. THE Backend SHALL create new collections as not public.
2. WHERE a collection is public, THE Backend SHALL return to anonymous clients only the collection's name and description and the entries' names and photos.
3. THE Backend SHALL not return the locations of entries in the public view.
4. WHERE an entry is excluded from the public view, THE Backend SHALL not return it to anonymous clients.
5. WHEN a member makes a collection public, THE Frontend SHALL ask for confirmation first.
6. IF a collection is not public, THEN THE Backend SHALL answer anonymous requests with HTTP 404.
7. THE Backend SHALL declare `public-page` in the manifest of the module.

### Requirement 3: Rules for collections

**User Story:** As a member, I want entries with a tag to be added to a collection automatically.

#### Acceptance Criteria

1. WHERE tags are available and a collection has a tag rule, THE Backend SHALL count all entries with this tag as part of the collection.
2. WHEN an entry loses the tag, THE Backend SHALL remove it from the rule-based assignment and keep manual assignments.

### Requirement 4: Purchase details and inventory value

**User Story:** As a member, I want to record purchase details and see the value of my inventory, for example for insurance.

#### Acceptance Criteria

1. WHERE the purchase module is enabled, THE Backend SHALL store a price per piece, purchase date, vendor, order or invoice number and a receipt for each article.
2. IF the price is negative, THEN THE Backend SHALL reject it with a validation error.
3. IF a receipt is not one of the same entry's attachments, THEN THE Backend SHALL reject it with a validation error.
4. THE Backend SHALL store a currency as an ISO 4217 code per inventory, with EUR as the default.
5. THE Backend SHALL compute the value of an entry from price and quantity.
6. THE Backend SHALL compute the total value per location and inventory including nested entries.
7. THE Backend SHALL leave out archived entries from the totals.
8. THE Backend SHALL report the number of entries without a price separately.
9. THE Frontend SHALL show value totals on location and inventory pages and on the dashboard.
10. WHERE an entry was sold, THE Backend SHALL store the sale date, sale price and recipient.
11. THE Backend SHALL return value totals per location, inventory and dashboard through an endpoint of its own, also with an API key.
12. THE Frontend SHALL format prices and value totals with `Intl.NumberFormat` in the inventory's currency and the selected language.

### Requirement 5: Insurance report

**User Story:** As a member, I want to output a list of valuable things for my insurance.

#### Acceptance Criteria

1. WHEN a member requests a report with a minimum value, THE Backend SHALL generate a CSV or PDF with all entries above this value.
2. THE Backend SHALL include photo, purchase date, price and serial number for each entry in the report and sort it by location.
3. THE Backend SHALL add a value column to the inventory export.
4. WHERE the metrics module is enabled, THE Backend SHALL output the metric "value" in the metrics.
5. WHERE a member gives a language `lang` out of `en`, `de`, `es` or `fr` for the PDF of the insurance report, THE Backend SHALL output its fixed texts in this language.
6. IF `lang` is missing or unknown, THEN THE Backend SHALL output the fixed texts of the report in English.
7. THE Backend SHALL always output the CSV version of the report with English column names.

### Requirement 6: Comments

**User Story:** As a member, I want to leave notes on an entry that don't fit into the description.

#### Acceptance Criteria

1. WHERE the comments module is enabled, THE Backend SHALL store comments with author and time on entries.
2. THE Frontend SHALL show comments with the newest first.
3. WHEN an author changes their comment, THE Backend SHALL store the change.
4. THE Backend SHALL allow the author and members with the role admin in the inventory to delete a comment. Instance administrators may delete a comment only through their own role in that inventory (no implicit rights).
5. IF another member tries to change a comment, THEN THE Backend SHALL deny access.
6. WHEN a comment contains a mention of a member of the inventory, THE Backend SHALL deliver a notification to this member.
7. WHERE a comment has a photo, THE Backend SHALL apply the same file rules as for images.
8. WHERE the event log is active, THE Backend SHALL show comments in the history.
9. WHEN a mention triggers a notification, THE Backend SHALL create it in English with the kind `comment_mention` and the metadata entry, author and comment.

### Requirement 7: Dimensions

**User Story:** As a member, I want to record the dimensions of locations and containers.

#### Acceptance Criteria

1. THE Backend SHALL offer height, width and depth as global number fields with a unit for all entry types.
2. WHERE an entry type presets dimensions, THE Backend SHALL set them for new entries.
3. THE Backend SHALL allow a single entry to override the preset.

### Requirement 8: Placement and fit check

**User Story:** As a member, I want to know how many boxes fit on a level.

#### Acceptance Criteria

1. WHERE the fit check module is enabled, THE Backend SHALL store column, row, stack position and orientation for each container.
2. IF column, row or stack position is less than 1, THEN THE Backend SHALL reject the value with a validation error.
3. WHEN the orientation is rotated, THE Backend SHALL swap width and depth for the calculation.
4. THE Backend SHALL compute the capacity of a location as the product of the quotients per axis, each rounded down to a whole number.
5. THE Backend SHALL compute the free width, depth and height from the dimensions of the location and the placed containers.
6. WHEN a member checks a new container, THE Backend SHALL try both orientations and return the better result.
7. THE Backend SHALL never change placements automatically.
8. WHEN a member gives a grid with type, columns, rows and height, THE Backend SHALL create the entries with their placement and a naming scheme.
9. IF the grid would result in more than 500 entries, THEN THE Backend SHALL reject the request with a validation error.
10. WHERE an entry type gives a margin or a stacking height, THE Backend SHALL increase the dimensions by the margin in the fit check and use the stacking height instead of the height for stacked containers.

### Requirement 9: Owner

**User Story:** As a member, I want to record whom a thing belongs to.

#### Acceptance Criteria

1. THE Backend SHALL optionally store a member of the inventory or a free-text name as the owner of each entry.
2. IF an owner is given as a member who does not belong to the inventory, THEN THE Backend SHALL reject the value with a validation error.
3. THE Backend SHALL be able to filter and group lists by owner.
4. WHEN an entry is moved to another inventory and the owner is a member there, THE Backend SHALL keep the owner.
5. IF the owner is not a member of the target inventory and no parameter `owner_action` is sent, THEN THE Backend SHALL reject the move with HTTP 409 and the options `remove` and `keep_as_text`.
6. WHEN the backend rejects the move with HTTP 409 and options, THE Frontend SHALL show the options for selection and send the request again with `owner_action`.
