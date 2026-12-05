"""Registry for inventory import adapters.

Each adapter exposes ``import_inventory(inventory, base_url, token)`` and returns
a small summary suitable for the inventory settings UI.
"""

from importlib import import_module

IMPORTERS = {"homebox": "inventory.import.homebox"}


def import_inventory(source, inventory, base_url, token):
    importer_module = IMPORTERS.get(source)
    if importer_module is None:
        raise ValueError("Unsupported import source.")
    importer = import_module(importer_module)
    return importer.import_inventory(inventory, base_url, token)
