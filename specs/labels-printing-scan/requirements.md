# Requirements Document

## Introduction

This spec combines the issues about labels, printing and scanning: #212 (entry name on the label), #186 (preprinted label sheets), #235 (contents list of a box), #153 (printing on label printers, steps 2 and 3), #234 (quick actions after scanning) and #240 (writing NFC tags). Step 1 of #153, rendering a label as PNG, is open as PR #204 and is required here. #232 (barcode lookup in all Open Facts databases and Open Library) is handled by separate barcode lookup changes and is not part of this spec.

## Glossary

- **Backend**: The Django REST API of OpenInvento.
- **Frontend**: The React application of OpenInvento.
- **Label**: A printed label with QR code, code and optionally the name of an entry.
- **Label profile**: Width, height in mm and dpi of a label.
- **Label renderer**: The function from PR #204 that draws a label as an image.
- **Label code**: The fixed 8-character code of a label (`Label`).
- **Preprinted sheet**: A PDF with reserved label codes that don't belong to an entry yet.
- **Reserved code**: A label code without an entry, assigned on the first scan.
- **Contents list**: A PDF with the contents of a container or location.
- **Printer**: An output device configured in the instance in the module `label_printers`.
- **Driver**: The implementation of sending to a printer family (webhook, Zebra ZPL, Brother raster, Home Assistant).
- **Quick action**: An action in the action sheet after a scan (take, add, move here, open).
- **Action sheet**: The bar with quick actions above the scanned entry.
- **NFC tag**: An NFC sticker that stores the scan URL as an NDEF URL record.
- **Scan URL**: The URL `/i/<label code>` of an entry.
- **Administrator**: A user with `is_superuser`.
- **Member**: A user who belongs to an inventory.

## Requirements

### Requirement 1: Name on the label

**User Story:** As a member, I want to see the name on the label, so that I know what's inside without a phone.

#### Acceptance Criteria

1. WHERE the option "print name" is selected, THE Backend SHALL print the entry's name on PDF and tape labels.
2. IF the name does not fit into the available space, THEN THE Backend SHALL shorten it and mark it with an ellipsis.
3. WHERE the option is not selected, THE Backend SHALL print labels without a name as before.

### Requirement 2: Preprinted label sheets

**User Story:** As a member, I want to print labels in advance and assign them to entries later.

#### Acceptance Criteria

1. WHEN a member requests n preprinted labels, THE Backend SHALL create n unique reserved codes for the inventory and output them as a PDF.
2. IF n is less than 1 or greater than 500, THEN THE Backend SHALL reject the request with a validation error.
3. WHEN a member scans a reserved code, THE Frontend SHALL offer to create a new entry with it or to pick an existing entry without a label.
4. WHEN a reserved code is assigned to an entry, THE Backend SHALL store it as the label code of this entry and remove the reservation.
5. IF the entry already has a label code, THEN THE Backend SHALL reject the assignment with a validation error.
6. IF a user without membership scans a reserved code, THEN THE Backend SHALL not return any data of the inventory.

### Requirement 3: Contents list of a box

**User Story:** As a member, I want to print a list of the contents that can be read without the app.

#### Acceptance Criteria

1. WHEN a member requests the contents list of a container or location, THE Backend SHALL generate a PDF in A4, A5 or Letter with the container's name, label code and QR code.
2. THE Backend SHALL output the name, quantity and label code of each content item in the contents list and indent nested containers.
3. WHERE the option "first level only" is selected, THE Backend SHALL output only direct contents.
4. WHERE the option "with images" is selected, THE Backend SHALL output the main image of each content item.
5. THE Backend SHALL output the creation date on the contents list.
6. WHERE a printer with tape labels is selected, THE Backend SHALL output a short version with the container's code and the first names.
7. WHERE a member gives a language `lang` out of `en`, `de`, `es` or `fr` for the contents list, THE Backend SHALL output its fixed texts in this language.
8. IF `lang` is missing or unknown, THEN THE Backend SHALL output the fixed texts of the contents list in English.
9. THE Backend SHALL output dates in PDFs in ISO format.

### Requirement 4: Printer module

**User Story:** As an administrator, I want to set up label printers, so that members can print directly.

#### Acceptance Criteria

1. WHERE the module `label_printers` is enabled, THE Backend SHALL let administrators create printers with name, driver, target, label profile, an optional secret and the flag `allow_private` (default `false`).
2. THE Backend SHALL store printer secrets encrypted like the third-party provider keys and not return them in API responses.
3. THE Backend SHALL assign printers to one or more inventories.
4. THE Backend SHALL allow members of an assigned inventory to print without showing them the target or the secret.
5. IF a user without administrator rights creates or changes a printer, THEN THE Backend SHALL deny access.
6. THE Frontend SHALL show a "Print" button with printer selection next to "Print codes" and on entry pages.

### Requirement 5: Drivers

**User Story:** As an administrator, I want to use webhook, Zebra and Brother printers.

#### Acceptance Criteria

1. WHEN a member prints on a webhook printer, THE Backend SHALL send one POST per label with the label as a base64 PNG, size, dpi, name, identifier, label code and scan URL.
2. WHERE a webhook printer has a secret, THE Backend SHALL sign the body with HMAC-SHA256 in the header `X-OpenInvento-Signature`.
3. WHEN a member prints on a Zebra printer, THE Backend SHALL send the label as ZPL to port 9100 of the configured host.
4. WHEN a member prints on a Brother printer, THE Backend SHALL send the label in Brother raster format to port 9100 of the configured host.
5. THE Backend SHALL contact only the configured target, follow no redirects and use short timeouts.
6. IF the printer does not answer successfully within the timeout, THEN THE Frontend SHALL show a print error with its cause.
7. THE Backend SHALL accept printer targets as a host name, an IPv4 address or an IPv6 address and put IPv6 literals in URLs in square brackets.
8. THE Backend SHALL report print errors with a stable `code` and an English `detail`.
9. THE Backend SHALL check the target of every printer with the target check from `platform-conformance` Requirement 6 before connecting, and connect to the checked address without resolving the name a second time. For Zebra and Brother printers, THE Backend SHALL connect only to port 9100, because the printer record has no port field.
10. THE Backend SHALL allow a printer target in a private network only WHERE the flag `allow_private` of the printer is set, and only instance administrators (`IsInstanceAdmin`) may set or change this flag. IF the target check rejects the target, THEN THE Backend SHALL answer with HTTP 400 and the error code `target_not_allowed`.

### Requirement 6: Printing from the browser

**User Story:** As a member, I want to use a Bluetooth printer with my phone.

#### Acceptance Criteria

1. WHERE the browser supports Web Bluetooth, THE Frontend SHALL output the PNG label on a Niimbot printer.
2. WHERE the browser does not support Web Bluetooth, THE Frontend SHALL hide the button.
3. THE Backend SHALL serve the PNG label that the browser prints through the same endpoint with an API key as well.

### Requirement 7: Quick actions after scanning

**User Story:** As a member, I want to take something out or move it with one tap after scanning.

#### Acceptance Criteria

1. WHEN a member scans a label, THE Frontend SHALL show an action sheet with "Take", "Add", "Move here" and "Open" above the entry.
2. WHERE the entry uses stock tracking, THE Frontend SHALL offer a quantity stepper for "Take" and "Add" and save with one tap.
3. WHEN a member selects "Move here" and then scans a location or container, THE Backend SHALL move the entry there with the same move logic (including `owner_action`) as the entry management.
4. IF the move violates the hierarchy rules, THEN THE Frontend SHALL show the error and leave the entry unchanged.
5. WHERE the option "remember last action" is active, THE Frontend SHALL run the last action automatically for further scans.
6. IF a withdrawal exceeds the available quantity, THEN THE Backend SHALL reject it with HTTP 400 and the error code `quantity_exceeded`. The withdrawal and addition run through `POST /api/entries/<uuid>/take/` and `POST /api/entries/<uuid>/add/` of `entry-history-lifecycle-stock`.
7. THE Frontend SHALL provide a slot for quick actions in which modules such as loans add their own actions.
8. WHERE the event log is available, THE Backend SHALL store each quick action as an event.
9. WHEN a client requests the quick actions of an entry, THE Backend SHALL return the actions that the member's role allows, including those of enabled modules.

### Requirement 8: NFC tags

**User Story:** As a member, I want to write NFC stickers that are more robust than paper.

#### Acceptance Criteria

1. WHERE the NFC module is enabled and the browser supports Web NFC, THE Frontend SHALL write the entry's scan URL as an NDEF URL record to a tag.
2. WHERE the entry has no label code yet, THE Backend SHALL create a label code before writing.
3. WHERE the option "lock tag" is selected, THE Frontend SHALL make the tag read-only after writing.
4. WHERE the browser does not support Web NFC, THE Frontend SHALL show a note and the scan URL to copy.
5. WHERE the NFC module is enabled, THE Backend SHALL return the entry's scan URL through `POST /api/nfc/entries/<uuid>/payload/` and create a label code if needed.
6. WHEN a client reports that an NFC tag was written successfully, THE Backend SHALL store an event `nfc_written`.
