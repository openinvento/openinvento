from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase

from ..importers import import_inventory
from ..models import ArticleFieldValue, CategoryField, Inventory, InventoryEntry, Tag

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


def _node(entity_id, name, node_type="item", children=()):
    """A tree node as HomeBox v0.26+ sends it: only id, name, type and children."""
    return {"id": entity_id, "name": name, "type": node_type, "children": list(children)}


def _import_tree(inventory, tree, details=None):
    details = details or {}
    with (
        patch(f"{HOMEBOX}._get_entity_tree", return_value=tree),
        patch(f"{HOMEBOX}._entity_details",
              side_effect=lambda base_url, token, entity_id: {"attachments": [], "fields": [], **details.get(entity_id, {})}),
    ):
        return import_inventory("homebox", inventory, CREDENTIALS)


class HomeboxTreeTests(TestCase):
    def setUp(self):
        self.inventory = Inventory.objects.create(name="Home")

    def _entry(self, name):
        return InventoryEntry.objects.get(inventory=self.inventory, name=name)

    def test_asset_id_description_and_quantity_come_from_the_details(self):
        _import_tree(self.inventory, [_node("i1", "Drill")],
                     {"i1": {"assetId": "000-042", "description": "Cordless", "quantity": 3}})

        entry = self._entry("Drill")
        self.assertEqual((entry.identifier, entry.description, entry.quantity), ("000-042", "Cordless", 3))

    def test_decimal_quantity_is_rounded_down(self):
        _import_tree(self.inventory, [_node("i1", "Cable")], {"i1": {"quantity": 2.5}})

        self.assertEqual(self._entry("Cable").quantity, 2)

    def test_nested_locations_become_boxes(self):
        tree = [_node("l1", "Garage", "location", [
            _node("l2", "Shelf 1", "location", [
                _node("l3", "Bin A", "location", [_node("i1", "Drill")]),
            ]),
        ])]

        result = _import_tree(self.inventory, tree)

        self.assertEqual(result, {"created": 4, "area": 1, "box": 2, "article": 1, "tags": 0})
        self.assertEqual(
            [(self._entry(name).type, self._entry(name).parent and self._entry(name).parent.name)
             for name in ("Garage", "Shelf 1", "Bin A", "Drill")],
            [("area", None), ("box", "Garage"), ("box", "Shelf 1"), ("article", "Bin A")],
        )

    def test_everything_below_an_item_becomes_an_article(self):
        tree = [_node("i1", "Toolbox", "item", [_node("l1", "Drawer", "location", [_node("i2", "Screwdriver")])])]

        _import_tree(self.inventory, tree)

        self.assertEqual(self._entry("Drawer").type, "article")
        self.assertEqual(self._entry("Screwdriver").parent, self._entry("Drawer"))

    def test_a_used_asset_id_is_kept_in_a_field(self):
        existing = InventoryEntry.objects.create(inventory=self.inventory, name="Existing", type="article",
                                                 identifier="000-042")

        _import_tree(self.inventory, [_node("i1", "Drill")], {"i1": {"assetId": "000-042"}})

        entry = self._entry("Drill")
        self.assertNotEqual(entry.identifier, existing.identifier)
        self.assertEqual(_values(entry), {"homebox_asset_id": ("text", "000-042")})

    def test_the_asset_id_field_does_not_overwrite_a_custom_field_with_the_same_key(self):
        InventoryEntry.objects.create(inventory=self.inventory, name="Existing", type="article", identifier="000-042")

        _import_tree(self.inventory, [_node("i1", "Drill")], {"i1": {
            "assetId": "000-042",
            "fields": [{"name": "homebox_asset_id", "type": "text", "textValue": "custom"}],
        }})

        self.assertEqual(_values(self._entry("Drill")), {"homebox_asset_id": ("text", "custom")})

    def test_validation_errors_name_the_entry_and_roll_back(self):
        tree = [_node("i1", "Drill"), _node("i2", "Broken")]

        with (
            patch.object(InventoryEntry, "full_clean", autospec=True,
                         side_effect=lambda entry, *args, **kwargs: _fail_for(entry, "Broken")),
            self.assertRaisesMessage(ValueError, 'Could not import "Broken"'),
        ):
            _import_tree(self.inventory, tree)

        self.assertFalse(InventoryEntry.objects.filter(inventory=self.inventory).exists())


def _fail_for(entry, name):
    if entry.name == name:
        raise ValidationError({"name": ["Invalid."]})


class HomeboxTagTests(TestCase):
    def setUp(self):
        self.inventory = Inventory.objects.create(name="Home")

    def _tags(self, name):
        entry = InventoryEntry.objects.get(inventory=self.inventory, name=name)
        return sorted(tag.name for tag in entry.tags.all())

    def test_tags_are_created_once_and_shared(self):
        power_tools = {"id": "t1", "name": "Power tools", "color": "#FF8800"}
        result = _import_tree(self.inventory, [_node("i1", "Drill"), _node("i2", "Saw")], {
            "i1": {"tags": [power_tools, {"id": "t2", "name": "Cordless", "color": "#0a0"}]},
            "i2": {"tags": [power_tools]},
        })

        self.assertEqual(result["tags"], 2)
        self.assertEqual(self._tags("Drill"), ["Cordless", "Power tools"])
        self.assertEqual(self._tags("Saw"), ["Power tools"])
        self.assertEqual(
            {tag.name: tag.color for tag in Tag.objects.filter(inventory=self.inventory)},
            {"Power tools": "#ff8800", "Cordless": "#00aa00"},
        )

    def test_an_existing_tag_is_reused_regardless_of_case_and_keeps_its_color(self):
        existing = Tag.objects.create(inventory=self.inventory, name="Power Tools", color="#123456")

        result = _import_tree(self.inventory, [_node("i1", "Drill")],
                              {"i1": {"tags": [{"name": "power tools", "color": "#ff8800"}]}})

        self.assertEqual(result["tags"], 0)
        self.assertEqual(list(InventoryEntry.objects.get(name="Drill").tags.all()), [existing])
        existing.refresh_from_db()
        self.assertEqual(existing.color, "#123456")

    def test_an_invalid_color_falls_back_to_the_default(self):
        _import_tree(self.inventory, [_node("i1", "Drill")], {"i1": {"tags": [{"name": "Red", "color": "red"}]}})

        self.assertEqual(Tag.objects.get(inventory=self.inventory, name="Red").color, "#6b7280")

    def test_locations_get_tags_too(self):
        _import_tree(self.inventory, [_node("l1", "Garage", "location", [_node("l2", "Shelf", "location")])], {
            "l1": {"tags": [{"name": "Outside"}]},
            "l2": {"tags": [{"name": "Outside"}]},
        })

        self.assertEqual(self._tags("Garage"), ["Outside"])
        self.assertEqual(self._tags("Shelf"), ["Outside"])
