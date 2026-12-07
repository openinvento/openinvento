from unittest.mock import patch

from django.test import TestCase

from ..importers import import_inventory
from ..models import ArticleFieldValue, CategoryField, Inventory, InventoryEntry

HOMEBOX = "inventory.import.homebox"
# A placeholder for the mocked HomeBox API, not a real credential.
CREDENTIALS = {"base_url": "https://homebox.example", "token": "token"}  # nosec B105


def _run_import(inventory, details):
    """Import one HomeBox item with the given entity details, without a HomeBox server."""
    tree = [{"id": "item-1", "name": "Drill", "type": "item", "quantity": 1}]
    with (
        patch(f"{HOMEBOX}._get_entity_tree", return_value=tree),
        patch(f"{HOMEBOX}._entity_details", return_value={"attachments": [], "fields": [], **details}),
    ):
        import_inventory("homebox", inventory, CREDENTIALS)
    return InventoryEntry.objects.get(inventory=inventory, name="Drill")


def _values(entry):
    return {row.field.key: (row.field.field_type, row.value) for row in ArticleFieldValue.objects.filter(entry=entry)}


class HomeboxBuiltinFieldsTests(TestCase):
    def setUp(self):
        self.inventory = Inventory.objects.create(name="Home")

    def test_manufacturer_model_serial_and_purchase_date_are_imported(self):
        entry = _run_import(self.inventory, {
            "manufacturer": "Bosch",
            "modelNumber": "GSR 12V-15",
            "serialNumber": "SN-4711",
            "purchaseDate": "2024-05-01",
        })

        self.assertEqual(_values(entry), {
            "manufacturer": ("text", "Bosch"),
            "model_number": ("text", "GSR 12V-15"),
            "serial_number": ("barcode", "SN-4711"),
            "purchase_date": ("date", "2024-05-01"),
        })

    def test_purchase_date_uses_the_default_date_field(self):
        default_field = CategoryField.objects.get(inventory=self.inventory, category=None, key="purchase_date")

        _run_import(self.inventory, {"purchaseDate": "2024-05-01"})

        self.assertEqual(default_field.field_type, "date")
        self.assertEqual(
            list(CategoryField.objects.filter(inventory=self.inventory, category=None, key__startswith="purchase_date")),
            [default_field],
        )
        self.assertEqual(ArticleFieldValue.objects.get(field=default_field).value, "2024-05-01")

    def test_empty_values_are_skipped(self):
        # HomeBox sends "" for unset text properties and dates.
        entry = _run_import(self.inventory, {
            "manufacturer": "",
            "modelNumber": "",
            "serialNumber": "",
            "purchaseDate": "",
        })

        self.assertEqual(_values(entry), {})
        self.assertFalse(CategoryField.objects.filter(inventory=self.inventory, category=None, key__in=("model_number", "serial_number")).exists())

    def test_custom_time_field_still_becomes_a_date_field(self):
        entry = _run_import(self.inventory, {
            "fields": [{"name": "Warranty end", "type": "time", "timeValue": "2027-01-31T00:00:00Z"}],
        })

        self.assertEqual(_values(entry), {"warranty-end": ("date", "2027-01-31")})
