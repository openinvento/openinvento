from django.test import TestCase

from account_auth.models import CustomUser
from inventory.models import Inventory
from modules.mcp.models import MCPAccessToken


class MCPAccessTokenTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username="mcp-token-user")
        self.inventory = Inventory.objects.create(name="Token inventory")
        self.inventory.users.add(self.user)
        self.token, self.secret = MCPAccessToken.issue(
            inventory=self.inventory,
            user=self.user,
            name="Test integration",
        )

    def test_authentication_requires_creator_to_remain_an_inventory_member(self):
        self.assertEqual(MCPAccessToken.authenticate(self.secret), self.token)

        self.inventory.users.remove(self.user)

        self.assertIsNone(MCPAccessToken.authenticate(self.secret))

    def test_authentication_rejects_an_inactive_creator(self):
        self.user.is_active = False
        self.user.save(update_fields=("is_active",))

        self.assertIsNone(MCPAccessToken.authenticate(self.secret))
