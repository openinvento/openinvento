from django.test import TestCase
from rest_framework.exceptions import ValidationError

from account_auth.models import CustomUser
from inventory.models import Inventory, InventoryEntry
from modules.ai_assistant.inventory_tools import execute_inventory_tool


class InventoryToolTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username="inventory-tool-user")
        self.inventory = Inventory.objects.create(name="Tool inventory")
        self.inventory.users.add(self.user)

    def test_list_contents_includes_nested_entries_and_reports_truncation(self):
        garage = InventoryEntry.objects.create(
            inventory=self.inventory,
            name="Garage",
            type="area",
        )
        toolbox = InventoryEntry.objects.create(
            inventory=self.inventory,
            name="Toolbox",
            type="box",
            parent=garage,
        )
        drill = InventoryEntry.objects.create(
            inventory=self.inventory,
            name="Drill",
            type="article",
            parent=toolbox,
        )
        InventoryEntry.objects.filter(pk=drill.pk).update(image="articles/drill.jpg")

        result = execute_inventory_tool(
            self.inventory,
            self.user,
            "list_contents",
            {"identifier": str(garage.uuid)},
        )

        self.assertEqual(result["location"]["uuid"], str(garage.uuid))
        self.assertEqual(
            {entry["uuid"] for entry in result["entries"]},
            {str(toolbox.uuid), str(drill.uuid)},
        )
        self.assertIsNotNone(next(entry for entry in result["entries"] if entry["uuid"] == str(drill.uuid))["image"])
        self.assertFalse(result["truncated"])

        limited_result = execute_inventory_tool(
            self.inventory,
            self.user,
            "list_contents",
            {"identifier": str(garage.uuid), "limit": 1},
        )
        self.assertEqual(len(limited_result["entries"]), 1)
        self.assertTrue(limited_result["truncated"])

    def test_create_entries_creates_nested_entries_in_one_batch(self):
        basement = InventoryEntry.objects.create(
            inventory=self.inventory,
            name="Basement",
            type="area",
        )
        shelf = InventoryEntry.objects.create(
            inventory=self.inventory,
            name="Basement shelf",
            type="shelf",
            parent=basement,
        )

        result = execute_inventory_tool(
            self.inventory,
            self.user,
            "create_entries",
            {
                "entries": [
                    {
                        "ref": "decor-box",
                        "name": "Christmas decorations",
                        "entry_type": "box",
                        "parent": str(shelf.uuid),
                    },
                    {
                        "ref": "lights",
                        "name": "String of lights",
                        "entry_type": "article",
                        "parent_ref": "decor-box",
                        "description": "12m string of lights",
                    },
                    {
                        "ref": "snowman",
                        "name": "LED snowman",
                        "entry_type": "article",
                        "parent_ref": "decor-box",
                    },
                    {
                        "ref": "tree",
                        "name": "Christmas tree",
                        "entry_type": "article",
                        "parent_ref": "decor-box",
                        "description": "1.5m Christmas tree",
                    },
                ],
            },
        )

        box = InventoryEntry.objects.get(name="Christmas decorations")
        self.assertEqual(box.parent, shelf)
        self.assertEqual(len(result), 4)
        self.assertEqual(
            set(box.children.values_list("name", flat=True)),
            {"String of lights", "LED snowman", "Christmas tree"},
        )
        self.assertEqual(result[1]["parent"], str(box.uuid))

    def test_create_entries_rolls_back_the_batch_when_an_entry_is_invalid(self):
        with self.assertRaises(ValidationError):
            execute_inventory_tool(
                self.inventory,
                self.user,
                "create_entries",
                {
                    "entries": [
                        {"ref": "first", "name": "First", "entry_type": "area"},
                        {"ref": "invalid", "name": "Invalid", "entry_type": "unknown"},
                    ],
                },
            )

        self.assertFalse(InventoryEntry.objects.filter(name="First").exists())

    def test_tools_accept_printed_identifiers(self):
        area = InventoryEntry.objects.create(inventory=self.inventory, name="Workshop", type="area")

        def run(tool, **arguments):
            return execute_inventory_tool(self.inventory, self.user, tool, arguments)

        outer = run("create_entry", name="Toolbox", entry_type="box", parent=area.identifier)
        inner = run("create_entry", name="Screws", entry_type="box", parent=area.identifier)
        moved = run("update_entry", identifier=inner["identifier"], parent=outer["identifier"])
        [created] = run("create_entries", entries=[
            {"ref": "drills", "name": "Drills", "entry_type": "box", "parent": outer["identifier"]},
        ])

        self.assertEqual(outer["parent"], str(area.uuid))
        self.assertEqual(moved["parent"], outer["uuid"])
        self.assertEqual(created["parent"], outer["uuid"])
        self.assertEqual(run("get_entry", identifier=outer["identifier"])["uuid"], outer["uuid"])
        self.assertEqual(run("get_entry", identifier=outer["uuid"])["uuid"], outer["uuid"])

    def test_unknown_identifier_is_reported(self):
        with self.assertRaisesMessage(ValueError, "Entry not found in this inventory."):
            execute_inventory_tool(self.inventory, self.user, "get_entry", {"identifier": "NOPE123"})
