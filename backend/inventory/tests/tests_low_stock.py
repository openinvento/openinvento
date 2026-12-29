from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from account_auth.models import CustomUser, Notification, UserAPIKey
from test_support import CREDENTIAL

from ..export_utils import generate_inventory_csv_export
from ..jobs.low_stock_sync import sync_low_stock_notifications
from ..models import ArticleFieldValue, CategoryField, Inventory, InventoryEntry


class LowStockApiTests(TestCase):
    """An entry says itself whether its stock is low, so clients do not repeat the rule."""

    def setUp(self):
        self.user = CustomUser.objects.create_user(username="stock-user", password=CREDENTIAL)
        self.inventory = Inventory.objects.create(name="Stock")
        self.inventory.users.add(self.user)
        # Every new inventory gets the default field minimum_quantity (category_defaults.py).
        self.field = CategoryField.objects.get(inventory=self.inventory, key="minimum_quantity", category=None)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def article(self, name, quantity, minimum="none", stock_tracking=True):
        entry = InventoryEntry.objects.create(
            name=name, type="article", inventory=self.inventory, quantity=quantity, stock_tracking=stock_tracking
        )
        if minimum != "none":
            ArticleFieldValue.objects.create(entry=entry, field=self.field, value=minimum)
        return entry

    def low_stock(self, entry):
        response = self.client.get(f"/api/entries/{entry.uuid}/")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["low_stock"]

    def test_stock_at_the_minimum_is_low(self):
        self.assertTrue(self.low_stock(self.article("At minimum", quantity=5, minimum=5)))

    def test_stock_below_the_minimum_is_low(self):
        self.assertTrue(self.low_stock(self.article("Below", quantity=2, minimum=5)))

    def test_stock_above_the_minimum_is_not_low(self):
        self.assertFalse(self.low_stock(self.article("Above", quantity=6, minimum=5)))

    def test_a_decimal_minimum_counts(self):
        self.assertTrue(self.low_stock(self.article("Decimal", quantity=2, minimum=2.5)))

    def test_without_stock_tracking_it_is_never_low(self):
        self.assertFalse(self.low_stock(self.article("Untracked", quantity=0, minimum=5, stock_tracking=False)))

    def test_without_a_minimum_it_is_not_low(self):
        self.assertFalse(self.low_stock(self.article("No minimum", quantity=0)))
        self.assertFalse(self.low_stock(self.article("Empty minimum", quantity=0, minimum=None)))

    def test_a_minimum_that_is_not_a_number_is_ignored(self):
        self.assertFalse(self.low_stock(self.article("Text minimum", quantity=0, minimum="five")))
        self.assertFalse(self.low_stock(self.article("Boolean minimum", quantity=0, minimum=True)))

    def test_entries_that_are_not_articles_are_never_low(self):
        area = InventoryEntry.objects.create(name="Area", type="area", inventory=self.inventory, quantity=0)
        self.assertFalse(self.low_stock(area))

    def test_the_list_carries_the_flag(self):
        self.article("Low one", quantity=1, minimum=5)
        self.article("Fine one", quantity=9, minimum=5)
        response = self.client.get("/api/entries/", {"inventory": str(self.inventory.uuid)})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        items = data["results"] if isinstance(data, dict) and "results" in data else data
        self.assertEqual({item["name"]: item["low_stock"] for item in items}, {"Low one": True, "Fine one": False})

    def test_the_flag_cannot_be_set_by_a_client(self):
        entry = self.article("Fine", quantity=9, minimum=5)
        response = self.client.patch(f"/api/entries/{entry.uuid}/", {"low_stock": True}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(response.json()["low_stock"])

    def test_the_flag_follows_a_change_of_the_quantity(self):
        entry = self.article("Moving", quantity=9, minimum=5)
        self.assertFalse(self.low_stock(entry))
        response = self.client.patch(f"/api/entries/{entry.uuid}/", {"quantity": 3}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()["low_stock"])

    def test_a_key_sees_the_flag(self):
        entry = self.article("Low one", quantity=1, minimum=5)
        _, secret = UserAPIKey.objects.create_key(name="automation", user=self.user)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Api-Key {secret}")
        response = client.get(f"/api/entries/{entry.uuid}/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["low_stock"])

    def test_the_notifications_follow_the_same_rule(self):
        cases = {
            "At minimum": self.article("At minimum", quantity=5, minimum=5),
            "Above": self.article("Above", quantity=6, minimum=5),
            "Text minimum": self.article("Text minimum", quantity=0, minimum="five"),
            "Boolean minimum": self.article("Boolean minimum", quantity=0, minimum=True),
            "Untracked": self.article("Untracked", quantity=0, minimum=5, stock_tracking=False),
        }
        sync_low_stock_notifications(self.user)
        notified = {
            notification.metadata["article_name"]
            for notification in Notification.objects.filter(user=self.user, kind="low_stock")
        }
        flagged = {name for name, entry in cases.items() if self.low_stock(entry)}
        self.assertEqual(notified, flagged)
        self.assertEqual(flagged, {"At minimum"})

    def test_the_flag_costs_the_export_no_queries(self):
        for number in range(3):
            self.article(f"Screws {number}", quantity=1, minimum=5, stock_tracking=False)

        def export_queries():
            with CaptureQueriesContext(connection) as queries:
                generate_inventory_csv_export(self.inventory).close()
            return [query["sql"] for query in queries]

        untracked = export_queries()
        InventoryEntry.objects.filter(inventory=self.inventory).update(stock_tracking=True)
        tracked = export_queries()

        # The export loads the field values of all entries at once, so reading the minimum adds nothing.
        self.assertEqual(len(tracked), len(untracked))
        field_value_reads = [sql for sql in tracked if f'FROM "{ArticleFieldValue._meta.db_table}"' in sql]
        self.assertEqual(len(field_value_reads), 1, field_value_reads)
