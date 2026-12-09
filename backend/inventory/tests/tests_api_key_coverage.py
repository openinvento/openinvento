from django.test import TestCase
from rest_framework.test import APIClient

from account_auth.models import CustomUser, UserAPIKey
from test_support import CREDENTIAL

from ..models import ArticleCategory, Inventory, InventoryEntry


class ApiKeyCoverageTests(TestCase):
    """Search, categories and provider settings work with an API key and stay inside the inventories of the user."""

    def setUp(self):
        self.user = CustomUser.objects.create_user(username="coverage-user", password=CREDENTIAL)
        self.other_user = CustomUser.objects.create_user(username="coverage-other", password=CREDENTIAL)
        self.inventory = Inventory.objects.create(name="Mine")
        self.inventory.users.add(self.user)
        self.other_inventory = Inventory.objects.create(name="Theirs")
        self.other_inventory.users.add(self.other_user)
        InventoryEntry.objects.create(name="Kitchen drill", type="article", inventory=self.inventory)
        InventoryEntry.objects.create(name="Kitchen scale", type="article", inventory=self.other_inventory)
        _, secret = UserAPIKey.objects.create_key(name="automation", user=self.user)
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f"Api-Key {secret}")

    @staticmethod
    def items(response):
        data = response.json()
        return data["results"] if isinstance(data, dict) and "results" in data else data

    def test_key_searches_its_own_inventory(self):
        response = self.client.get("/api/search/", {"q": "Kitchen", "inventory": str(self.inventory.uuid)})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn("Kitchen drill", response.content.decode())
        self.assertNotIn("Kitchen scale", response.content.decode())

    def test_key_cannot_search_a_foreign_inventory(self):
        response = self.client.get("/api/search/", {"q": "Kitchen", "inventory": str(self.other_inventory.uuid)})
        self.assertNotIn("Kitchen scale", response.content.decode())

    def test_key_creates_lists_and_deletes_a_category(self):
        created = self.client.post(
            "/api/article-categories/", {"name": "Power tools", "inventory": str(self.inventory.uuid)}, format="json"
        )
        self.assertEqual(created.status_code, 201, created.content)
        listed = self.client.get("/api/article-categories/", {"inventory": str(self.inventory.uuid)})
        self.assertIn("Power tools", [item["name"] for item in self.items(listed)])
        deleted = self.client.delete(f"/api/article-categories/{created.json()['uuid']}/")
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(ArticleCategory.objects.filter(name="Power tools").exists())

    def test_key_cannot_create_a_category_in_a_foreign_inventory(self):
        response = self.client.post(
            "/api/article-categories/", {"name": "Sneaky", "inventory": str(self.other_inventory.uuid)}, format="json"
        )
        self.assertIn(response.status_code, (400, 403, 404))
        self.assertFalse(ArticleCategory.objects.filter(name="Sneaky").exists())

    def test_key_creates_a_provider_and_never_gets_the_secret_back(self):
        response = self.client.post(
            "/api/third-party-providers/",
            {
                "inventory": str(self.inventory.uuid),
                "provider": "gemini",
                "type": "object_detection_llm",
                "name": "Gemini",
                "api_key": "super-secret-value",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()["has_api_key"])
        self.assertNotIn("super-secret-value", response.content.decode())
        listed = self.client.get("/api/third-party-providers/", {"inventory": str(self.inventory.uuid)})
        self.assertEqual(listed.status_code, 200)
        self.assertNotIn("super-secret-value", listed.content.decode())

    def test_key_does_not_list_the_providers_of_another_inventory(self):
        other_client = APIClient()
        other_client.force_authenticate(self.other_user)
        created = other_client.post(
            "/api/third-party-providers/",
            {"inventory": str(self.other_inventory.uuid), "provider": "ollama", "type": "llm", "name": "Theirs", "model_name": "m"},
            format="json",
        )
        self.assertEqual(created.status_code, 201, created.content)
        listed = self.client.get("/api/third-party-providers/")
        self.assertEqual(listed.status_code, 200)
        self.assertNotIn("Theirs", listed.content.decode())
