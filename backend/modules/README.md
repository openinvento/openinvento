# Backend modules

Modules are optional Django apps stored as packages in this directory. Instance
administrators can enable or disable available modules under Instance Settings.
`OPENINVENTO_MODULES` provides the initial enabled-module list when the instance
settings row is first created. It defaults to `ai_assistant,mcp`; set it to a
comma-separated list such as `OPENINVENTO_MODULES=loans` to choose another
initial set. Each module also owns its upgrade migration and enables itself for
existing instances when first installed; administrators can change that later
in Instance Settings.

Each module must provide a `module.json` and one `AppConfig` subclass in
`apps.py`.

## Manifest

`module.json` sits next to `apps.py`. It says what the module is called, what
it does and which extension points it uses. The instance settings show this
before an administrator enables the module, and it can be read and checked
without running the module's code:

```json
{
  "name": "Public page",
  "description": "Shows a contact page to people who scan a label without signing in.",
  "uses": ["entry-card", "public-page"]
}
```

- `name` (required) and `description` are English. The frontend shows the
  translations from its locale files, `modules.<module-name>.name` and
  `modules.<module-name>.description`, and falls back to these texts.
- `uses` lists the extension points: `entry-card` (a card in the
  `entry-details` slot), `entry-actions` (buttons in the action bar of an
  entry), `page` (its own page with a sidebar entry),
  `setting-page` (a per-inventory settings page), `print-actions` (ways to
  print labels, in the `print-actions` slot), and `public-page` (pages or
  API endpoints for people who aren't signed in). The
  instance settings show a fixed sentence for each, and enabling a module with
  `public-page` asks for confirmation.

The manifest is read strictly: a missing file, unknown keys, unknown `uses`
values or a missing `name` stop the start with a message that names the module
and the problem.

Two checks keep `uses` honest. `<Slot>` only shows a module's components if its
manifest lists the slot's value (`entry-card` for `entry-details`,
`print-actions` for `print-actions`), and the action bar does the same with
`entry-actions`. And a
Django system check (`modules.E001`) fails if a module's API has a view that
may be opened without signing in while its manifest doesn't list
`public-page`. A view passes if its `permission_classes` include one of DRF's
`IsAuthenticated`, `IsAdminUser`, `DjangoModelPermissions` or
`DjangoObjectPermissions` (the classes themselves, not subclasses; a module's
own permission class goes next to one of them). Views that override
`get_permissions()` and plain Django views count as anonymous, because the
check can't follow them.

Views that may be opened without signing in must not send stored photos as they
are, because a photo can hold the coordinates of where it was taken. Use
`public_image_response()` from `inventory/public_images.py`, which sends a copy
without metadata.

## Django app

Each enabled module must provide one `AppConfig` subclass in `apps.py`.
Django then loads its models, migrations, admin registrations, and `ready()`
hooks as it would for any other installed app. A module may provide a
`urls.py`; when present, its routes are included below `/api/<module-name>/`.
Set `url_prefix` or `urlconf` on the app config to customize those defaults.

Apply module migrations with `python manage.py migrate` after installing a new
module. Disabling a module hides its frontend and API routes; its database
tables and data are retained.

## Frontend

A module's frontend lives in `frontend/modules/<module-name>/`. To show a
component in a core page, register it for a slot in the module's `index.ts`,
which the frontend loads at startup:

```ts
import { registerSlot } from "@/slots/slot-manager"
import MyCard from "./MyCard"

registerSlot("entry-details", "<module-name>", MyCard)
```

`<Slot>` renders the registered components only while the module is enabled
and lists the slot's `uses` value in its `module.json`.
The available slots and the props they pass are listed in
`frontend/src/slots/slot-manager.ts`; `entry-details` is shown on the article,
box and area pages and in the shelf edit dialog.

The slot `print-actions` is for modules that print labels on a printer. It is
shown above the label download on the code page. A component gets the
selected entries (`entryUuids`), the `inventoryUuid` and the chosen `options`
(`media`, `layout`, `name`, `content`, `grouping`), which are what the
download sends to `/api/codes/label-printer/`. A printer has one label size
in it: `onMediaChange(media)` chooses that size on the page, so the layouts
and the preview are the ones of the label that comes out. After printing, the
component calls `onPrinted()`, and the page loads label codes that were
created.

The labels come from core, so every printer prints the label that the
download gives:

```python
from inventory.label_contents import label_error, make_labels, read_label_options, read_label_uuids
from inventory.labels import LabelError, render_label

options = read_label_options(request.data, media="tze-12-360")  # the label size in the printer
entries, invalid_uuids = self.selected_entries(read_label_uuids(request.data))
if invalid_uuids:  # print all of the selection or nothing
    raise api_error(ApiError.INACCESSIBLE_ITEMS, params={"uuids": invalid_uuids})
use_urls = InstanceSettings.get_solo().qr_codes_include_url
try:
    labels = make_labels(entries, options, use_urls)  # creates the label codes that are missing
    images = [render_label(label, options.layout, options.media).image for label in labels]
except LabelError as error:
    raise label_error(error) from error
```

`make_labels()` doesn't check who may see the entries: `selected_entries()`
of `inventory.views.SelectedEntriesMixin` does, for a view that is an
`InventoryScopedAPIView`. An image is black and white, with one pixel for
each dot of the printer.

The dialog behind "Print label" in the action bar of an entry shows the same
slot, with that one entry.

A module can put buttons into the action bar on the article, box and area
pages, next to the QR code and the label. The module lists `entry-actions` and
registers each button in its `index.ts`:

```ts
import { HandHelpingIcon } from "lucide-react"
import { registerEntryAction } from "@/slots/slot-manager"
import LendDialog from "./LendDialog"

registerEntryAction({
  module: "<module-name>",
  name: "lend",
  labelKey: "<module-name>.lend",
  icon: HandHelpingIcon,
  entryTypes: ["article", "box"],  // all three pages if left out
  component: LendDialog,
})
```

The bar shows only the icon, with the translated label as its tooltip. On a
phone or tablet, the "…" button at the end of the bar lists every action by
its label, also those without room in the bar. A click renders the component,
usually a dialog, until it calls `onClose()`. It also gets the `entryUuid`,
the `entryType` and the `inventoryUuid`.

A module can also have pages of its own. Register them in the same
`index.ts`; each page gets a route below `/app/<path>` and, with `sidebar`,
an entry in the main sidebar menu after the areas entry:

```ts
import { BoxesIcon } from "lucide-react"
import { registerPage } from "@/slots/slot-manager"
import MyPage from "./MyPage"

registerPage({
  module: "<module-name>",
  path: "<module-name>",
  component: MyPage,
  titleKey: "modules.<module-name>.name",
  sidebar: { icon: BoxesIcon },
})
```

The route and the sidebar entry only work while the module is enabled and
lists `page` in its `module.json`; otherwise the route sends the user to the
dashboard. A module page can't take over the path of a core page. `titleKey`
is a translation key for the page title in the header and the sidebar label,
so both follow the current language.

A module can register a per-inventory settings page with `registerSettingPage`.
Inventory settings renders it while the module is enabled and lists
`setting-page` in its manifest:

```ts
registerSettingPage({
  module: "<module-name>",
  path: "<module-name>",
  component: MySettingsPage,
  titleKey: "modules.<module-name>.name",
  descriptionKey: "modules.<module-name>.description",
  icon: SettingsIcon,
})
```

The component receives the active `inventoryUuid` and can use a module-owned
settings API and model for its configuration.

The scan routes `/i/<code>` and `/i/<inventory>/<identifier>` are core routes,
since their URLs are printed on labels. One module can handle them before the
login with `registerScanHandler("<module-name>", MyScanRoute)`, as publicpage
does to show its public page to visitors who aren't signed in. When it doesn't
handle a scan, the component renders `<SessionGuard mode="protected" />`, so the
scan goes on to the entry or the login. Visitors aren't signed in, so the
frontend can't tell whether the module is enabled: the handler asks the
module's public API, which answers 404 while the module is disabled. Such a
module lists `public-page`, which the system check enforces for that API.
