# Design Document

## Overview

The spec builds on the label renderer from PR #204. All outputs (PDF sheets, tape labels, printer drivers, Niimbot) use the same layout. Preprinted sheets extend the label model with reserved codes. Printer drivers and NFC are modules. Quick actions are core with a slot for modules.

Decisions:

- The webhook driver comes first. It is the simplest one and, according to the discussion in #153, also covers Niimbot through Home Assistant. A direct Home Assistant driver follows only if needed.
- Reserved codes are a table of their own, `ReservedLabel`, not a `Label` without an entry. This keeps `Label.entry` required and existing queries valid.
- Printer drivers check every target with the shared target check, follow no redirects and connect only to the checked address. Printers in private networks (the usual case for label printers) need the per-printer flag `allow_private`, which only instance administrators set. Without the flag, private targets are rejected with `target_not_allowed`. The risk of probing the local network through the server is bounded by the flag, the fixed port 9100 for Zebra and Brother, the missing redirects and the missing second name lookup.
- Property-based testing fits the code assignment (uniqueness across labels and reservations) and the HMAC signature. Properties are therefore added. Rendering and UI are checked with example and snapshot tests.

## Architecture

```mermaid
flowchart TD
  Renderer[Label renderer PR 204] --> PDF[PDF sheets and contents list]
  Renderer --> PNG[PNG endpoint]
  PNG --> Niimbot[Niimbot in the browser]
  PNG --> Drivers[label_printers: webhook, Zebra, Brother]
  Reserved[ReservedLabel] --> Scan[Scan route /i/code]
  Scan --> Sheet[Action sheet]
  Sheet --> Slot[Slot scan-actions]
  Slot --> Loans[Loans: lend, return]
  NFC[Module nfc] --> ScanURL[Scan URL]
```

## Components and Interfaces

### Renderer options (Req. 1, 3)

The tape endpoint and `CodePdfView` take the boolean `name`. On the tape endpoint it exists already and is `false` without it. On the PDF endpoint it is `true` without it, and the old cut after 32 characters is gone. The name on a sheet is drawn in the font of the tape labels (registered once with `reportlab`), measured with `reportlab.pdfbase.pdfmetrics.stringWidth` and shortened with "…" to the width of the cell. `printable_characters()` of the tape font decides which characters can be drawn. A name with characters outside it is left out of its label on a sheet, and the tape endpoint refuses it with HTTP 400. `CodePdfView` also takes `check_only`: with `true` it answers `{"unprintable": [{"uuid", "name", "characters"}]}` and creates neither a PDF nor a label code. The frontend asks first when the name is selected, and shows a warning with the affected names before the member continues. The contents list is a new endpoint `GET /api/entries/<uuid>/contents.pdf` with `page_size`, `depth`, `images` and `lang`.

### Preprinted sheets (Req. 2)

`ReservedLabel(inventory, code unique, created_at)`. `generate_label_code()` checks uniqueness against `Label` and `ReservedLabel`. Endpoints: `POST /api/codes/reserve/` (returns a PDF), `POST /api/codes/assign/` with `code` and `entry`. The scan route recognizes reserved codes and answers members with `{"reserved": true}`.

### Module `label_printers` (Req. 4 to 6)

`Printer(name, driver, target, profile, encrypted_secret)` and `PrinterInventory(printer, inventory)`. Drivers under `label_printers/drivers/` with `send(label_png, label_data, printer)`. The webhook uses `requests.post(..., allow_redirects=False, timeout=5)`. The signature comes from `openinvento/outbound.py` (`sign_body`), the target check from `resolve_allowed_target` in `openinvento/net_targets.py` (`platform-conformance` Requirement 6). `access-auth-notifications` uses both as well. Both are created in `platform-conformance` (Requirement 6) and only referenced here. Zebra and Brother call `resolve_allowed_target(host, 9100, allow_private=printer.allow_private)` and then `socket.create_connection((checked_address, 9100), timeout=5)` with the checked address, so that no second name lookup happens (`platform-conformance` Requirement 6.5). The printer record has no port field, so the port is always 9100. Brother uses `brother_ql` with an exact version. Manifest: `uses: ["page", "inventory-settings"]`.

### Quick actions (Req. 7)

New frontend component `ScanActionSheet` in the scan route. The action sheet calls `POST /api/entries/<uuid>/take/` and `POST /api/entries/<uuid>/add/` from `entry-history-lifecycle-stock` (this spec has no endpoints of its own for them) and `POST /api/entries/<uuid>/move/`, which stays in the entry management and is described here. New slot `scan-actions` with the props `{ entry, onDone }`. `GET /api/entries/<uuid>/actions/` returns the available actions. Modules register their actions in a backend registry, and the slot components only call their endpoints. The list is filtered by the member's role. `move` uses the same logic as the entry management, including the owner conflict (`owner_action`, see `entry-modules-collections-purchase` Requirement 9.5).

### Module `nfc` (Req. 8)

Backend endpoints `POST /api/nfc/entries/<uuid>/payload/` (returns the scan URL and creates the label code if needed) and `POST /api/nfc/entries/<uuid>/written/` (event). The frontend writes the tag with `NDEFReader.write({ records: [{ recordType: "url", data }] })` and optionally `makeReadOnly()`. The label code is created through `get_or_create_label`.

### API contract

All endpoints of this specification accept sessions and API keys. The two browser-only functions (Web Bluetooth and Web NFC) are described in the next section. API changes are additions only: new endpoints (`contents.pdf`, `codes/reserve/`, `codes/assign/`, the printer and NFC endpoints, `actions/`, `move/`) and optional parameters (`include_name`, `page_size`, `depth`, `images`, `lang`). Existing calls stay valid. Errors use the stable codes in "Texts and dual stack".

### Exceptions to the API key rule

Web Bluetooth (Niimbot) and Web NFC can technically only run in the browser. The business logic still lives in the API: the PNG comes from the label endpoint, and the NFC payload and the event come from the module `nfc`. Both endpoints accept API keys. API changes: additions only.

### Texts and dual stack

- Codes: `label_count_out_of_range`, `label_already_assigned`, `reserved_code_unknown`, `move_not_allowed`, `target_not_allowed`, `target_unresolvable`, `printer_unreachable`, `printer_rejected`, `printer_timeout`, `nfc_unsupported`, `label_name_unprintable`. The code `quantity_exceeded` comes from `entry-history-lifecycle-stock`, and `invalid_parameter` from `platform-conformance`.
- Deliberate, documented exception to "API texts are always English": the contents list and other printable PDFs accept `lang`, because they are printed documents read without the app. `inventory/pdf_texts.py` contains `PDF_TEXTS = {"en": …, "de": …, "es": …, "fr": …}`. A test checks that every language has all keys of `en`. Unknown languages fall back to English. The exception is also written in `platform-conformance` Requirement 3.2. Labels themselves contain only data (name, code) and no fixed texts.
- Printer targets go through `resolve_allowed_target` (`platform-conformance` Requirement 6), which resolves host names over both families and returns the checked address. Tests use `::1`, `fc00::1`, `::ffff:127.0.0.1` and `[2001:db8::1]:9100`, with and without `allow_private`.

## Data Models

| Model | Fields |
| --- | --- |
| `ReservedLabel` | `inventory`, `code`, `created_at` |
| `Printer` | `name`, `driver`, `target`, `width_mm`, `height_mm`, `dpi`, `encrypted_secret`, `allow_private` |
| `PrinterInventory` | `printer`, `inventory` |

## Error Handling

- Print errors (timeout, connection refused, non-2xx) return HTTP 502 with the cause, without target or secret.
- Invalid quantities, hierarchy violations and duplicate assignments return HTTP 400.
- Reserved codes of other inventories return HTTP 404 for non-members.

## Testing Strategy

Tests first, then the full backend suite (`python manage.py test`), `ruff check`, `bandit`, and for the frontend `pnpm run build` and `pnpm run lint`. Property-based testing with Hypothesis (at least 100 examples) for the code assignment and the signature. Drivers are tested with mocked sockets and `requests`.

## Correctness Properties

**Property 1: Label codes are unique across labels and reservations**

*For any* sequence of reservations, assignments and first prints: each code occurs at most once, either as a `Label` or as a `ReservedLabel`, and each code is a valid label code.

**Validates: Requirements 2.1, 2.4**

**Property 2: The webhook signature can be verified**

*For any* body and any secret: the header `X-OpenInvento-Signature` equals `sha256=` plus the HMAC-SHA256 of the body with the secret.

**Validates: Requirements 5.2**

**Property 3: Shortened names fit**

*For any* name and any label profile: the printed text fits into the available width, and a shortened text ends with an ellipsis.

**Validates: Requirements 1.2**

**Property 4: Withdrawals keep the quantity non-negative**

*For any* sequence of withdrawals and additions: the quantity is never negative, and rejected withdrawals do not change the quantity.

**Validates: Requirements 7.6**

**Property 5: A name that cannot be drawn never fails a sheet**
*For any* selection of entries and any names: a sheet request with `name: true` outputs a PDF, a label whose name has characters that the font cannot draw carries no name, and the check reports exactly the entries with such names, without creating a PDF or a label code.
**Validates: Requirements 1.6, 1.7**

### Further tests

| Requirement | Strategy |
| --- | --- |
| 1.1, 1.3 | Example tests on the renderer |
| 2.2, 2.3, 2.5, 2.6 | API tests |
| 3 | PDF example tests (text extraction), language fallback |
| 4 | API tests for permissions and secrets |
| 5.1, 5.3 to 5.10 | Driver tests with mocks, IPv6 targets, target check with and without `allow_private` |
| 6, 8 | Build, ESLint, manual check on Android |
| 7.1 to 7.5, 7.7 to 7.9 | API tests, build |
