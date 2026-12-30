"""The module.json manifest of an optional module.

Every module has a module.json next to its apps.py. It says what the module is called, what it does
and which extension points it uses, so the instance settings can show this before an administrator
enables the module, and so it can be read and checked without running the module's code:

    {
        "name": "Public page",
        "description": "Shows a contact page to people who scan a label without signing in.",
        "uses": ["entry-card", "public-page"]
    }

name and description are English. The frontend shows translations from its locale files
(modules.<name>.name and modules.<name>.description) and falls back to these texts.
"""

import json
from dataclasses import dataclass
from pathlib import Path

MANIFEST_FILE = "module.json"

# The extension points a module can use. The instance settings show a fixed, translated sentence for
# each one (settings.admin.modules.uses.<value> in the frontend locale files).
USES = (
    # A card in the entry-details slot on the pages of articles, boxes, shelves and areas.
    "entry-card",
    # Buttons in the action bar on the pages of articles, boxes and areas.
    "entry-actions",
    # Its own page in the app, with an entry in the sidebar.
    "page",
    # A page in the per-inventory settings menu.
    "setting-page",
    # Ways to print labels, in the print-actions slot next to the label download on the code page.
    "print-actions",
    # Pages or API endpoints that people can open without signing in.
    "public-page",
)

_KEYS = {"name", "description", "uses"}


class ManifestError(ValueError):
    """A module.json that is missing or invalid. Stops the start, naming the module and the problem."""


@dataclass(frozen=True)
class ModuleManifest:
    name: str
    description: str
    uses: tuple[str, ...]


def load_manifest(module_name, module_dir):
    """Read and check the module.json in module_dir. Raises ManifestError for any problem."""
    path = Path(module_dir) / MANIFEST_FILE

    def fail(problem):
        raise ManifestError(f"Module {module_name!r}: {MANIFEST_FILE} {problem}")

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        fail("is missing; every module needs one next to its apps.py.")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        fail(f"can't be read: {error}")

    if not isinstance(data, dict):
        fail("must contain a JSON object.")
    unknown = sorted(set(data) - _KEYS)
    if unknown:
        fail(f"has unknown keys: {', '.join(unknown)}. Allowed: {', '.join(sorted(_KEYS))}.")

    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        fail('needs "name": a non-empty English text.')
    description = data.get("description", "")
    if not isinstance(description, str):
        fail('has a "description" that is not a text.')

    uses = data.get("uses", [])
    if not isinstance(uses, list) or not all(isinstance(value, str) for value in uses):
        fail('has a "uses" that is not a list of texts.')
    unknown_uses = sorted(set(uses) - set(USES))
    if unknown_uses:
        fail(f'has unknown "uses" values: {", ".join(unknown_uses)}. Allowed: {", ".join(USES)}.')
    if len(uses) != len(set(uses)):
        fail('lists a "uses" value more than once.')

    return ModuleManifest(name=name.strip(), description=description.strip(), uses=tuple(uses))
