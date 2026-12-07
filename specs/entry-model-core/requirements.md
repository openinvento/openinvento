# Requirements Document

## Introduction

This spec combines the issues that change the core data model of entries: #139 (nested locations and custom entry types, stages 1 and 2), #80 (attachments, fields and several images for all entry types), #225 (duplicating and templates) and #180 (identifier prefixes per category). Today the type rules are hard-coded in `INVENTORY_ENTRY_TYPE_CONFIG`. Attachments and field values exist only for articles, and each entry has exactly one image. Stage 3 of #139 (custom nesting rules) is not part of this spec.

## Glossary

- **Backend**: The Django REST API of OpenInvento.
- **Frontend**: The React application of OpenInvento.
- **Entry**: A node in the inventory tree (`InventoryEntry`).
- **Location**: An entry that may contain other entries (base type `location`).
- **Base type**: A fixed basic kind (`location`, `container`, `article`) from which an entry type inherits its behavior.
- **Entry type**: A type defined per inventory with name, icon and base type (`EntryType`).
- **Default type**: The built-in types area, shelf, box and article.
- **Type default**: A preset field value that an entry type sets for new entries.
- **Attachment**: A file or a link bound to an entry.
- **Attachment kind**: The classification of an attachment (manual, receipt, warranty, photo, other).
- **Main image**: The image used in lists, on labels and on the public page.
- **Template**: A draft for new entries stored per inventory (`EntryTemplate`).
- **Prefix**: An optional leading text that the identifiers of a category's entries get.
- **Inventory**: A container (`Inventory`) with members, entries and categories.
- **Member**: A user who belongs to an inventory.

## Requirements

### Requirement 1: Nested locations

**User Story:** As a user, I want to nest locations to any depth, so that I can model room, cabinet, compartment and box as they really are.

#### Acceptance Criteria

1. THE Backend SHALL allow locations inside locations at any depth.
2. THE Backend SHALL allow containers inside locations and inside containers, articles inside locations, containers and articles, and locations inside locations (new in stage 1). THE Backend SHALL keep rejecting containers inside articles.
3. THE Backend SHALL allow locations, containers and articles without a parent entry directly in the inventory. Existing root entries (areas and articles) stay valid, and shelves and boxes may now also be placed directly in the inventory (new in stage 1).
4. IF an entry would become its own ancestor, THEN THE Backend SHALL reject the operation with a validation error.
5. IF a parent entry belongs to another inventory, THEN THE Backend SHALL reject the operation with a validation error.
6. WHEN a location is moved, THE Backend SHALL move all nested entries with it.
7. THE Frontend SHALL show one shared location page for all locations, with sub-locations, containers and articles.
8. THE Backend SHALL keep showing existing data without changing its hierarchy. Existing combinations (articles in containers, containers in containers, articles in articles) stay valid.

### Requirement 2: Entry types as data

**User Story:** As a user, I want to define entry types of my own, so that the UI uses my terms, such as cabinet, level or basket.

#### Acceptance Criteria

1. THE Backend SHALL store entry types with name, icon and base type per inventory.
2. WHEN an inventory is created, THE Backend SHALL create the default types area, shelf, box and article for this inventory.
3. THE Backend SHALL assign existing entries to their default types without data loss.
4. WHEN a user creates, changes or deletes an entry type, THE Backend SHALL store the change.
5. IF an entry type is still used by entries, THEN THE Backend SHALL reject its deletion with a validation error.
6. THE Backend SHALL use the base type of the entry type for behavior such as being loanable and "delete with contents".
7. WHEN a client calls the API with `?type=area`, THE Backend SHALL keep filtering by the short name of the default type.
8. WHERE an entry type defines type defaults, THE Backend SHALL preset these field values for new entries of this type.
9. THE Frontend SHALL show the names and icons of the entry types instead of fixed labels.
10. THE Backend SHALL limit the management of entry types to members of the inventory.
11. WHERE roles are available, THE Backend SHALL limit the management of entry types to the admin role.
12. THE Backend SHALL return per type the name, icon, short name, base type, allowed parent types and capabilities (field values, attachments, loanable, delete with contents) through `/api/entry-types/`.
13. THE Frontend SHALL read type rules and capabilities only from `/api/entry-types/` and keep no type table or move rules of its own.
14. THE Backend SHALL keep returning the type's short name in the API field `type` and additionally return `entry_type`.
15. THE Backend SHALL create default types with an English name and a stable short name.
16. THE Frontend SHALL translate default types by their short name and show custom type names unchanged.

### Requirement 3: Attachments and field values for all types

**User Story:** As a user, I want to attach files and fields to locations and containers too, so that, for example, the floor plan of a room stays with the room.

#### Acceptance Criteria

1. THE Backend SHALL accept attachments for entries of all types.
2. THE Backend SHALL accept field values for entries of all types.
3. WHERE a category field applies only to certain entry types, THE Backend SHALL offer it only for these types.
4. THE Backend SHALL store an attachment kind for each attachment, with `other` as the default.
5. WHERE an attachment is a link, THE Backend SHALL store a URL and a title instead of a file.
6. IF the URL of a link does not use the `http` or `https` scheme, THEN THE Backend SHALL reject the link with a validation error.
7. WHEN a user drags a file into the attachment area or pastes it from the clipboard, THE Frontend SHALL upload it as an attachment.
8. THE Frontend SHALL show attachments grouped by attachment kind.
9. THE Frontend SHALL show attachment kinds translated through their English keys.

### Requirement 4: Several images per entry

**User Story:** As a user, I want to attach several images to an entry, so that the front, the back or the type plate can be seen.

#### Acceptance Criteria

1. THE Backend SHALL store several images per entry.
2. THE Backend SHALL mark at most one image per entry as the main image.
3. WHEN an entry has a single image, THE Backend SHALL treat it as the main image.
4. WHEN a user deletes the main image, THE Backend SHALL make the next image the main image.
5. THE Backend SHALL take over the existing field `image` of each entry as the first image and main image during the migration.
6. IF an image file is not a valid JPEG or PNG or exceeds `MAX_FILE_SIZE`, THEN THE Backend SHALL reject it with a validation error.
7. WHEN an image is deleted or an entry is deleted permanently, THE Backend SHALL remove the file from storage. Moving an entry to the trash keeps its files (see `entry-history-lifecycle-stock` Requirement 4).
8. THE Frontend SHALL use the main image in lists, on labels and on the public page.
9. THE Backend SHALL keep returning the main image in the API field `image`.

### Requirement 5: Duplicating and templates

**User Story:** As a user, I want to duplicate entries and create them from templates, so that I don't type similar things several times.

#### Acceptance Criteria

1. WHEN a member duplicates an entry, THE Backend SHALL create a new entry in the same place with the name plus " (copy)", the category, field values, description, image, minimum quantity and stock tracking.
2. WHEN an entry is duplicated, THE Backend SHALL generate a new identifier and label code and not copy barcodes, loans or history.
3. WHERE a member gives a count n, THE Backend SHALL create n copies.
4. IF n is less than 1 or greater than 100, THEN THE Backend SHALL reject the request with a validation error.
5. WHEN a member saves an entry as a template, THE Backend SHALL create a template with the entry's copyable values.
6. WHEN a member creates an entry from a template, THE Frontend SHALL prefill the form with the values from the prefill endpoint.
7. THE Backend SHALL allow templates for articles and for containers.
8. WHERE an entry type has type defaults, THE Backend SHALL use the same prefill for type defaults and templates.
9. THE Backend SHALL show templates only to members of their inventory.
10. WHEN a client requests the prefill for a type or a template, THE Backend SHALL return the form values from the type defaults and the template.
11. WHERE the client sends a name for the copy, THE Backend SHALL use it instead of the English suffix " (copy)".

### Requirement 6: Identifier prefixes

**User Story:** As a user, I want to give identifiers a prefix per category, so that I can tell entries apart more easily on labels.

#### Acceptance Criteria

1. WHERE a category has a prefix, THE Backend SHALL start new identifiers of this category with the prefix.
2. THE Backend SHALL limit the prefix to at most 4 characters from the Crockford Base32 alphabet.
3. IF a prefix contains invalid characters or is too long, THEN THE Backend SHALL reject it with a validation error.
4. THE Backend SHALL keep existing identifiers unchanged when the prefix changes.
5. THE Backend SHALL assign each entry identifier at most once per inventory.
6. IF an entry changes its category, THEN THE Backend SHALL keep its identifier unchanged.
