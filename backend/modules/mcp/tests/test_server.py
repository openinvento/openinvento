import json

import httpx2
from asgiref.sync import sync_to_async
from django.test import TestCase

from account_auth.models import CustomUser, InstanceSettings
from inventory.models import Inventory, InventoryEntry
from modules.mcp.models import MCPAccessToken, MCPSettings
from openinvento.asgi import application


class MCPServerTests(TestCase):
    """Requests through the ASGI application, like an MCP client sends them."""

    def setUp(self):
        user = CustomUser.objects.create_user(username="mcp-server-user")
        self.inventory = Inventory.objects.create(name="MCP inventory")
        self.inventory.users.add(user)
        self.area = InventoryEntry.objects.create(inventory=self.inventory, name="Garage", type="area")
        MCPSettings.objects.update_or_create(inventory=self.inventory, defaults={"enabled": True})
        _, self.secret = MCPAccessToken.issue(inventory=self.inventory, user=user, name="Test")
        instance = InstanceSettings.get_solo()
        instance.enabled_modules = [*{*instance.enabled_modules, "mcp"}]
        instance.save()

    async def request(self, method, params, secret=None):
        transport = httpx2.ASGITransport(app=application)
        async with httpx2.AsyncClient(transport=transport, base_url="https://inventory.example.org") as client:
            return await client.post(
                "/api/mcp/server",
                headers={
                    "Authorization": f"Bearer {secret or self.secret}",
                    "Accept": "application/json, text/event-stream",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            )

    async def call_tool(self, name, **arguments):
        response = await self.request("tools/call", {"name": name, "arguments": arguments})
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()["result"]
        self.assertFalse(result.get("isError"), result)
        return [json.loads(item["text"]) for item in result["content"]]

    async def test_client_can_connect_with_the_host_name_of_the_instance(self):
        response = await self.request("initialize", {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        })

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["result"]["serverInfo"]["name"], "OpenInvento")

    async def test_request_needs_a_valid_token(self):
        response = await self.request("tools/list", {}, secret=self.secret + "x")

        self.assertEqual(response.status_code, 401)

    async def test_tools_create_and_list_nested_boxes(self):
        outer, inner, article = await self.call_tool("create_entries", entries=[
            {"ref": "outer", "name": "Toolbox", "entry_type": "box", "parent": self.area.identifier},
            {"ref": "inner", "name": "Screws", "entry_type": "box", "parent_ref": "outer"},
            {"ref": "article", "name": "M3 screw", "entry_type": "article", "parent_ref": "inner"},
        ])
        [contents] = await self.call_tool("list_contents", identifier=outer["identifier"])

        self.assertEqual(outer["parent"], str(self.area.uuid))
        self.assertEqual(
            [(entry["name"], entry["parent"]) for entry in contents["entries"]],
            [("Screws", outer["uuid"]), ("M3 screw", inner["uuid"])],
        )
        stored = await sync_to_async(InventoryEntry.objects.get)(name="M3 screw")
        self.assertEqual(str(stored.uuid), article["uuid"])
