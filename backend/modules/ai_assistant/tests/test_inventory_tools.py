from django.test import TestCase

from account_auth.models import CustomUser
from inventory.models import Inventory, InventoryEntry
from modules.ai_assistant.inventory_tools import execute_inventory_tool


class InventoryToolTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username="inventory-tool-user")
        self.inventory = Inventory.objects.create(name="Tool inventory")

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
