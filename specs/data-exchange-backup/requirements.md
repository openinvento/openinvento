# Requirements Document

## Introduction

This spec combines the issues about data exchange and backups: #218 (import that accepts our own export), #226 (restore and scheduled backups), #245 (importers for Snipe-IT, Grocy and Part-DB) and #244 (personal data export, account deletion and retention of public page messages). The ground rule from #218: an unchanged export is a valid import. The bug fix #229 for the Homebox import is covered by its own spec `homebox-import-builtin-fields`.

## Glossary

- **Backend**: The Django REST API of OpenInvento.
- **Frontend**: The React application of OpenInvento.
- **Inventory archive**: The ZIP of an inventory with entries, categories, fields, images and attachments.
- **Spreadsheet CSV**: The flat CSV file with one row per entry for spreadsheet programs.
- **Dry run**: An import pass that only counts and checks and writes nothing.
- **Clear marker**: The cell value `<empty>`, which explicitly clears a value.
- **Importer registry**: The registration of import sources in `inventory/importers.py`.
- **Foreign importer**: An importer for Snipe-IT, Grocy or Part-DB.
- **Instance backup**: The ZIP of the whole instance with database and media.
- **Scheduled backup**: An instance backup created automatically by the daily scheduler.
- **Retention count**: The number of scheduled backups that are kept.
- **Daily scheduler**: The daily job runner in `openinvento/daily_scheduler.py`.
- **Data export**: The JSON file with a user's personal data.
- **Public page message**: A contact message sent through the public page of an entry.
- **Administrator**: A user with `is_superuser`.
- **Member**: A user who belongs to an inventory.

## Requirements

### Requirement 1: Restoring an inventory archive

**User Story:** As a member, I want to import an inventory archive into an empty inventory, so that I can move or restore inventories.

#### Acceptance Criteria

1. THE Backend SHALL store, for each attachment in the inventory archive, the entry it belongs to and the file itself.
2. THE Backend SHALL not output empty columns for write-only fields in the inventory archive.
3. WHEN a member imports an inventory archive into an empty inventory, THE Backend SHALL take over entries, categories, fields, images, attachments, identifiers and label codes.
4. IF a label code from the archive is already used in the instance, THEN THE Backend SHALL reject the import with an error message before writing anything.
5. IF the target inventory is not empty, THEN THE Backend SHALL reject the archive import with an error message.

### Requirement 2: Exporting and importing the spreadsheet CSV

**User Story:** As a member, I want to edit a spreadsheet and read it back in, so that I can maintain many entries at once.

#### Acceptance Criteria

1. THE Backend SHALL export the spreadsheet CSV with the columns `identifier`, `type`, `name`, `description`, `quantity`, `stock_tracking`, `location`, `category`, `field:<key>` and `barcodes`, plus the columns that other features add through the schema (for example `unit`, `status`, `tags`, `value`).
2. THE Backend SHALL use the same column names for export and import.
3. WHEN a row has a known `identifier`, THE Backend SHALL update this entry.
4. WHEN a row has no `identifier`, THE Backend SHALL create a new entry.
5. WHEN a cell is empty, THE Backend SHALL leave the value unchanged.
6. WHEN a cell contains the clear marker, THE Backend SHALL clear the value.
7. THE Backend SHALL read and write dates as ISO dates, decimals with a dot, booleans as `true` or `false` and select fields by their option key, independent of the UI language.
8. THE Backend SHALL ignore columns the import cannot set, such as `created_at` or image URLs.
9. THE Backend SHALL export the CSV as UTF-8 with BOM and accept comma and semicolon as separators on import.
10. WHEN a spreadsheet CSV is exported and imported again unchanged, THE Backend SHALL not change any entry.
11. THE Backend SHALL output fixed texts in exports, such as column names, in English.

### Requirement 3: Dry run and error handling

**User Story:** As a member, I want to see what will happen before importing, so that I don't damage any data.

#### Acceptance Criteria

1. WHEN a member uploads a file, THE Backend SHALL first return a dry run with the number of new, changed and skipped entries.
2. THE Backend SHALL list every error with row number and reason in the dry run.
3. THE Backend SHALL list missing categories and fields in the dry run.
4. WHERE a member agrees to create missing categories and fields, THE Backend SHALL create them during the import.
5. IF an error occurs during the import, THEN THE Backend SHALL not store any change.
6. THE Backend SHALL allow the import and the saving of a column mapping only to members with the role action `admin`, also through API keys. Creating missing categories and fields (`create_missing`) needs the same action. The export needs `read`.
7. WHERE the event log is available, THE Backend SHALL write one event per changed entry that refers to the import.
8. THE Backend SHALL return every error in the dry run with a stable `code`, an English `detail`, `params` and the row number.

### Requirement 4: Column mapping for foreign files

**User Story:** As a member, I want to read in a CSV from another tool.

#### Acceptance Criteria

1. WHEN the header row of a CSV matches the spreadsheet CSV, THE Backend SHALL import without a mapping step.
2. WHEN the header row is not recognized, THE Frontend SHALL offer a mapping from CSV columns to OpenInvento fields.
3. WHERE a member saves a mapping, THE Backend SHALL offer it per inventory and source for later imports.
4. THE Backend SHALL accept a mapping as the import parameter `mapping` and return the columns found for unknown header rows in the dry run.

### Requirement 5: Foreign importers

**User Story:** As someone switching from Snipe-IT, Grocy or Part-DB, I want to take over my data.

#### Acceptance Criteria

1. WHERE a foreign importer module is enabled, THE Backend SHALL offer the source in the importer registry.
2. WHEN a member gives the URL and token of a source, THE Backend SHALL map the source's locations, categories, custom fields, images and attachments.
3. THE Backend SHALL first return a dry run listing the details that cannot be mapped for each foreign importer.
4. IF the source cannot be reached or rejects the token, THEN THE Backend SHALL abort the import with an error message.
5. THE Backend SHALL neither store nor log tokens of foreign sources.
6. THE Backend SHALL accept source URLs with host names as well as IPv4 and IPv6 addresses and resolve host names over both families.
7. THE Backend SHALL check the source URL of every foreign importer with the target check from `platform-conformance` Requirement 6 before any connection and follow no redirects. WHERE a member with the role action `admin` sets the flag `allow_private` for the import source, THE Backend SHALL allow targets in private networks for this source. IF the target check rejects the URL, THEN THE Backend SHALL answer with HTTP 400 and the error code `target_not_allowed`.

### Requirement 6: Scheduled backups

**User Story:** As an administrator, I want automatic backups, so that backing up doesn't depend on someone clicking.

#### Acceptance Criteria

1. WHERE scheduled backups are enabled, THE Backend SHALL write an instance backup daily or weekly into a folder in `DATA_DIRECTORY` or a configured path.
2. WHEN a scheduled backup is finished, THE Backend SHALL keep only the newest backups up to the retention count.
3. THE Frontend SHALL list the backups with size and date for download and deletion in the instance settings.
4. IF a scheduled backup fails, THEN THE Backend SHALL notify the administrators.
5. WHERE the metrics module is enabled, THE Backend SHALL output the time of the last successful backup as a metric.
6. THE Backend SHALL serve backup files only to administrators.
7. THE Backend SHALL provide listing, downloading and deleting scheduled backups through `/api/instance-settings/backups/`, also with an administrator's API key.
8. THE Backend SHALL check `<name>` in `/api/instance-settings/backups/<name>/` against the list of existing backups and reject other values with HTTP 404 and the error code `backup_not_found`.

### Requirement 7: Restoring the instance

**User Story:** As an administrator, I want to restore a backup from the UI or with a command.

#### Acceptance Criteria

1. WHEN an administrator uploads a backup or picks one from the list, THE Backend SHALL check that it is a valid backup of a compatible version.
2. IF a backup is invalid or from an incompatible version, THEN THE Backend SHALL reject the restore and name the reason.
3. WHEN the restore starts, THE Backend SHALL first create a backup of the current state.
4. WHEN the restore is complete, THE Backend SHALL replace data and media and restart the application process.
5. THE Backend SHALL provide a command `manage.py restore_backup <file>` with the same check.
6. IF the backup was created with a different `SECRET_KEY`, THEN THE Backend SHALL warn before restoring.
7. IF a backup contains paths outside the data directory, THEN THE Backend SHALL reject the restore.
8. THE Backend SHALL allow the restore with an administrator's API key as well.
9. WHERE PostgreSQL is active, THE Backend SHALL restore the database from the dump inside the backup with a PostgreSQL method.
10. IF the database engine of the backup differs from the running instance, THEN THE Backend SHALL reject the restore with HTTP 400 and the error code `backup_version_incompatible`.

### Requirement 8: Personal data

**User Story:** As a user, I want to export my data and delete my account.

#### Acceptance Criteria

1. WHEN a user requests the data export, THE Backend SHALL return the user's account, memberships, notifications, loans and comments as JSON.
2. THE Backend SHALL not output password hashes, API key hashes or other users' data in the data export.
3. WHEN a user deletes their account, THE Backend SHALL remove the account and keep the entries the user created.
4. WHEN an account is deleted, THE Backend SHALL show "deleted user" as the actor in the history.
5. IF the last administrator tries to delete their account, THEN THE Backend SHALL reject the deletion.

### Requirement 9: Retention of public page messages

**User Story:** As a club, I want to keep finders' contact details only for a limited time.

#### Acceptance Criteria

1. WHERE the public page module is enabled, THE Backend SHALL offer a retention period for messages in days, with 90 days as the default.
2. WHEN the retention period of a message ends, THE Backend SHALL remove the finder's contact details from the notification and from pending and completed deliveries (`Delivery.payload`).
3. THE Frontend SHALL show next to the contact form that the message is stored and for how long.
