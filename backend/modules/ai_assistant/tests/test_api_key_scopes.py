from django.test import TestCase
from rest_framework.test import APIClient

from account_auth.models import CustomUser, InstanceSettings, UserAPIKey
from inventory.models import Inventory


class AIAssistantApiKeyScopeTests(TestCase):
    """The chat can create, change and delete entries, so a read key must not reach it."""

    def setUp(self):
        settings = InstanceSettings.get_solo()
        settings.enabled_modules = ["ai_assistant"]
        settings.save()
        self.user = CustomUser.objects.create_user(username="chat-key-user")
        self.inventory = Inventory.objects.create(name="Key inventory")
        self.inventory.users.add(self.user)
        self.client = APIClient()

    def status(self, scope, method, path, data):
        _, secret = UserAPIKey.objects.create_key(name=f"{scope} key", user=self.user, scope=scope)
        self.client.credentials(HTTP_AUTHORIZATION=f"Api-Key {secret}")
        return getattr(self.client, method)(path, data, format="json").status_code

    def test_the_chat_needs_write(self):
        body = {"inventory": str(self.inventory.uuid), "message": "Hello"}
        self.assertEqual(self.status("read", "post", "/api/ai_assistant/chat/", body), 403)
        # The write key passes the scope check and gets to the missing provider.
        self.assertEqual(self.status("write", "post", "/api/ai_assistant/chat/", body), 400)

    def test_quick_creation_needs_write(self):
        body = {"inventory": str(self.inventory.uuid), "prompt": "A cordless drill"}
        self.assertEqual(self.status("read", "post", "/api/ai_assistant/quick-creation/", body), 403)
        # The write key passes the scope check; quick creation is not enabled for the inventory.
        self.assertEqual(self.status("write", "post", "/api/ai_assistant/quick-creation/", body), 400)

    def test_the_settings_need_admin(self):
        path = f"/api/ai_assistant/inventories/{self.inventory.uuid}/settings/"
        self.assertEqual(self.status("write", "patch", path, {"enabled": False}), 403)
        self.assertEqual(self.status("admin", "patch", path, {"enabled": False}), 200)
