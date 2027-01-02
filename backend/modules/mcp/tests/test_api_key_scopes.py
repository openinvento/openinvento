from django.test import TestCase
from rest_framework.test import APIClient

from account_auth.models import CustomUser, InstanceSettings, UserAPIKey
from inventory.models import Inventory
from modules.mcp.models import MCPAccessToken


class MCPApiKeyScopeTests(TestCase):
    """An MCP token outlives the API key that created it, so only an admin key manages tokens."""

    def setUp(self):
        settings = InstanceSettings.get_solo()
        settings.enabled_modules = ["mcp"]
        settings.save()
        self.user = CustomUser.objects.create_user(username="mcp-key-user")
        self.inventory = Inventory.objects.create(name="Key inventory")
        self.inventory.users.add(self.user)
        self.base = f"/api/mcp/inventories/{self.inventory.uuid}"
        self.client = APIClient()

    def use_scope(self, scope):
        _, secret = UserAPIKey.objects.create_key(name=f"{scope} key", user=self.user, scope=scope)
        self.client.credentials(HTTP_AUTHORIZATION=f"Api-Key {secret}")

    def test_read_and_write_keys_do_not_reach_tokens_and_settings(self):
        token, _ = MCPAccessToken.issue(inventory=self.inventory, user=self.user, name="Existing")
        for scope in ("read", "write"):
            self.use_scope(scope)
            responses = {
                "list": self.client.get(f"{self.base}/tokens/"),
                "create": self.client.post(f"{self.base}/tokens/", {"name": "New"}, format="json"),
                "delete": self.client.delete(f"{self.base}/tokens/{token.pk}/"),
                "settings": self.client.patch(f"{self.base}/settings/", {"enabled": True}, format="json"),
            }
            for name, response in responses.items():
                with self.subTest(scope=scope, request=name):
                    self.assertEqual(response.status_code, 403, response.content)
                    self.assertEqual(response.json()["code"], "api_key_scope_insufficient")
        self.assertEqual(list(MCPAccessToken.objects.all()), [token])

    def test_admin_key_manages_tokens(self):
        self.use_scope("admin")
        created = self.client.post(f"{self.base}/tokens/", {"name": "New"}, format="json")
        self.assertEqual(created.status_code, 201, created.content)
        deleted = self.client.delete(f"{self.base}/tokens/{created.json()['id']}/")
        self.assertEqual(deleted.status_code, 204)
