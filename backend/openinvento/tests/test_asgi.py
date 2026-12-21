from asgiref.sync import async_to_sync
from asgiref.testing import ApplicationCommunicator
from django.test import TestCase

from account_auth.models import CustomUser, InstanceSettings
from inventory.models import Inventory
from modules.mcp.models import MCPAccessToken, MCPSettings
from openinvento.asgi import application


class MCPModuleASGITests(TestCase):
    def test_disabled_mcp_module_returns_not_found_for_server_path(self):
        settings = InstanceSettings.get_solo()
        settings.enabled_modules = ["ai_assistant"]
        settings.save(update_fields=("enabled_modules",))
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/mcp/server",
            "raw_path": b"/api/mcp/server",
            "query_string": b"",
            "headers": [(b"host", b"testserver")],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }

        async def make_request():
            communicator = ApplicationCommunicator(application, scope)
            await communicator.send_input({"type": "http.request", "body": b"", "more_body": False})
            response_start = await communicator.receive_output(timeout=5)
            response_body = await communicator.receive_output(timeout=5)
            await communicator.wait(timeout=5)
            return response_start["status"], response_body["body"]

        status, body = async_to_sync(make_request)()
        self.assertEqual(status, 404)
        self.assertEqual(body, b'{"detail":"Not found."}')

    def test_disabled_inventory_setting_rejects_authenticated_mcp_token(self):
        settings = InstanceSettings.get_solo()
        settings.enabled_modules = ["mcp"]
        settings.save(update_fields=("enabled_modules",))
        user = CustomUser.objects.create_user(username="disabled-mcp-user")
        inventory = Inventory.objects.create(name="Disabled MCP inventory")
        inventory.users.add(user)
        _, secret = MCPAccessToken.issue(inventory=inventory, user=user, name="Test integration")
        MCPSettings.objects.create(inventory=inventory, enabled=False)
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/mcp/server",
            "raw_path": b"/api/mcp/server",
            "query_string": b"",
            "headers": [
                (b"host", b"testserver"),
                (b"authorization", f"Bearer {secret}".encode()),
            ],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }

        async def make_request():
            communicator = ApplicationCommunicator(application, scope)
            await communicator.send_input({"type": "http.request", "body": b"", "more_body": False})
            response_start = await communicator.receive_output(timeout=5)
            await communicator.receive_output(timeout=5)
            await communicator.wait(timeout=5)
            return response_start["status"]

        self.assertEqual(async_to_sync(make_request)(), 403)
