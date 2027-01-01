"""Registry for inventory import adapters.

Each adapter exposes ``import_inventory(inventory, base_url, token)`` and returns
a small summary suitable for the inventory settings UI.
"""

from importlib import import_module

IMPORTERS = {
    "homebox": "inventory.import.homebox",
    "snipeit": "inventory.import.snipeit",
    "grocy": "inventory.import.grocy",
    "partdb": "inventory.import.partdb",
}


def import_inventory(source, inventory, credentials, preview=True):
    importer_module = IMPORTERS.get(source)
    if importer_module is None:
        raise ValueError("Unsupported import source.")
    importer = import_module(importer_module)
    if source == "homebox":
        return importer.import_inventory(inventory, credentials)
    return importer.import_inventory(inventory, credentials, preview=preview)
