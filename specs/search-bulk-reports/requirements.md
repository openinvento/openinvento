# Requirements Document

## Introduction

This spec combines the issues about finding and changing many entries: #20 (advanced search, filters, saved filters), #217 (multi-selection and bulk actions) and #242 (reports for tidying up). Today `SearchView` only searches with `name__icontains` and only returns articles and boxes. The search must work on SQLite and PostgreSQL (see `platform-infrastructure`). Tags, status and events come from `entry-history-lifecycle-stock`.

## Glossary

- **Backend**: The Django REST API of OpenInvento.
- **Frontend**: The React application of OpenInvento.
- **Search**: The query through `/api/search/` with search text and filters.
- **Search text**: One or more words that are combined with AND, in any order.
- **Normalization**: Treating upper and lower case and umlauts alike (`ü` = `ue`).
- **Filter**: A condition on type, category, location, tag, collection, field value, stock, image, attachment or loan.
- **Saved filter**: A named combination of search text and filters.
- **Selection**: The set of marked entries in a list.
- **Bulk action**: An action that applies to all entries of the selection in one request.
- **Scan mode**: A mode in which every scanned label adds its entry to the selection.
- **Report**: A fixed, filtered list in the reports module.
- **Member**: A user who belongs to an inventory.
- **Inventory**: A container (`Inventory`) with members and entries.

## Requirements

### Requirement 1: Full-text search

**User Story:** As a member, I want to search across all details of an entry, so that I find things without knowing the exact name.

#### Acceptance Criteria

1. THE Backend SHALL search entries of all types.
2. THE Backend SHALL search the name, description, identifier, label code, barcodes and values of text fields.
3. WHEN the search text contains several words, THE Backend SHALL return only entries that contain all words, in any order.
4. THE Backend SHALL normalize the search text and the contents before comparing them.
5. THE Backend SHALL return only entries from inventories the user is a member of.
6. WHERE the option "all inventories" is selected, THE Backend SHALL search across all of the user's inventories and name the inventory for each result.
7. THE Backend SHALL return the same results on SQLite and PostgreSQL.
8. WHERE filters are set, THE Backend SHALL allow the search without the parameter `q`.
9. THE Backend SHALL keep all existing response fields of the search unchanged.

### Requirement 2: Filters

**User Story:** As a member, I want to filter results, also without a search text.

#### Acceptance Criteria

1. THE Backend SHALL offer filters for type, category and location including all nested entries.
2. WHERE tags or collections are available, THE Backend SHALL filter by them.
3. THE Backend SHALL filter date fields by before and after, number fields by range, booleans and select options.
4. THE Backend SHALL filter by stock below minimum, stock zero, and stock tracking on or off.
5. THE Backend SHALL filter by "has image", "has attachment" and "without category".
6. WHERE the loans module is enabled, THE Backend SHALL filter by "lent out" and "overdue".
7. WHEN several filters are set, THE Backend SHALL return only entries that match all filters.
8. IF a filter value is invalid, THEN THE Backend SHALL reject the request with a validation error naming the filter.
9. THE Backend SHALL report invalid filters with the code `invalid_filter` and the filter name in `params`.

### Requirement 3: Saved filters and result view

**User Story:** As a member, I want to save frequent searches and see them as a table.

#### Acceptance Criteria

1. WHEN a member saves a filter under a name, THE Backend SHALL store it for this member.
2. WHERE a saved filter is shared with the inventory, THE Backend SHALL show it to all members of the inventory.
3. THE Frontend SHALL show saved filters in the sidebar.
4. THE Frontend SHALL reflect the search text and filters in the URL, so that a search works as a bookmark.
5. THE Frontend SHALL show results either as cards or as a table with selectable columns and sorting.
6. WHEN a member exports the results, THE Backend SHALL output only the filtered entries as the spreadsheet CSV from `data-exchange-backup` Requirement 2, with the same filter parameters as `/api/search/`.
7. THE Backend SHALL provide saved filters through `/api/saved-filters/` with sessions and API keys.

### Requirement 4: Multi-selection

**User Story:** As a member, I want to mark several entries, so that I can change them together.

#### Acceptance Criteria

1. THE Frontend SHALL offer checkboxes, "select all" and range selection with shift-click in all entry lists and search results.
2. WHILE a selection exists, THE Frontend SHALL show a bar with the count and the available actions.
3. WHEN a member long-presses on a touch device, THE Frontend SHALL start the selection.
4. WHILE scan mode is active, THE Frontend SHALL add every scanned entry to the selection.
5. THE Frontend SHALL open the action bar to modules as the slot `list-actions`.

### Requirement 5: Bulk actions

**User Story:** As a member, I want to move, categorize or delete many entries at once.

#### Acceptance Criteria

1. THE Backend SHALL offer bulk actions for moving, setting or removing the category, setting a field value, changing tags, changing stock tracking, setting the minimum quantity, moving to another inventory and deleting (into the trash).
2. THE Backend SHALL use exactly one request per bulk action.
3. IF a bulk action is not possible for one entry, THEN THE Backend SHALL change no entry and name the affected entry in the error message.
4. THE Backend SHALL set field values only for fields that all selected entries have.
5. THE Backend SHALL check, for every bulk action, the role action of the matching single operation: `edit` for moving, category, field value, tags, stock tracking and minimum quantity, and `admin` for deleting. For moving to another inventory, THE Backend SHALL require `edit` in the source inventory and in the target inventory.
6. WHEN a member requests a bulk deletion, THE Frontend SHALL ask for confirmation, naming the number of entries and the affected nested entries.
7. WHERE the event log is available, THE Backend SHALL write one event per changed entry that refers to the bulk action.
8. THE Frontend SHALL offer label printing and CSV export for the selection.
9. IF the selection contains more than 1000 entries, THEN THE Backend SHALL reject the request with a validation error.
10. WHEN a client requests a preview of a bulk action, THE Backend SHALL return the number of affected and nested entries without changing anything.
11. THE Backend SHALL report failed bulk actions with a stable `code` and the UUID of the affected entry in `params`.

### Requirement 6: Reports for tidying up

**User Story:** As a member, I want to find unused, duplicate and incomplete entries.

#### Acceptance Criteria

1. WHERE the reports module is enabled, THE Frontend SHALL show a page with fixed reports per inventory.
2. WHERE the event log is available, THE Backend SHALL return entries without any event in the last 12 or 24 months in the report "Unused".
3. THE Backend SHALL return entries with the same barcode or a very similar name in the same category in the report "Possible duplicates".
4. THE Backend SHALL return entries without image, category or label code in the report "Incomplete".
5. THE Backend SHALL return date fields with a reminder in the next 30 days in the report "Expiring soon".
6. WHEN a member selects results of a report, THE Frontend SHALL offer the bulk actions.
7. THE Backend SHALL generate reports read-only.
8. THE Backend SHALL provide the reports `unused`, `duplicates`, `incomplete` and `expiring` through `/api/reports/<name>/` with sessions and API keys. The display names come from the frontend (`reports.*`).
