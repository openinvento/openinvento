import json

import httpx2
from django.test import TestCase
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from account_auth.models import CustomUser, InstanceSettings
from inventory.models import Inventory, InventoryEntry
from modules.mcp.models import MCPAccessToken, MCPSettings
from openinvento.asgi import application


def through_asgi(headers=None, timeout=None, auth=None):
    return httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=application), headers=headers, timeout=timeout, auth=auth,
    )


class MCPClientTests(TestCase):
    """The client of the MCP library does what other clients do: connect, list the tools and use each of them."""

    def setUp(self):
        user = CustomUser.objects.create_user(username="mcp-client-user")
        self.inventory = Inventory.objects.create(name="MCP inventory")
        self.inventory.users.add(user)
        self.area = InventoryEntry.objects.create(inventory=self.inventory, name="Garage", type="area")
        MCPSettings.objects.update_or_create(inventory=self.inventory, defaults={"enabled": True})
        _, self.secret = MCPAccessToken.issue(inventory=self.inventory, user=user, name="Test")
        instance = InstanceSettings.get_solo()
        instance.enabled_modules = [*{*instance.enabled_modules, "mcp"}]
        instance.save()

    async def test_every_tool(self):
        used = set()
        async with (
            streamablehttp_client(
                "https://inventory.example.org/api/mcp/server",
                headers={"Authorization": f"Bearer {self.secret}"}, httpx_client_factory=through_asgi,
            ) as (read, write, _),
            ClientSession(read, write) as client,
        ):
            await client.initialize()
            tools = {tool.name for tool in (await client.list_tools()).tools}

            async def call(tool, **arguments):
                used.add(tool)
                result = await client.call_tool(tool, arguments)
                self.assertFalse(result.isError, result.content)
                return [json.loads(item.text) for item in result.content]

            [box] = await call("create_entry", name="Toolbox", entry_type="box", parent=str(self.area.uuid))
            await call("create_entries", entries=[
                {"ref": "a", "name": "Cordless drill", "entry_type": "article", "parent": box["uuid"]},
            ])
            [found] = await call("search_entries", query="drill")
            await call("update_entry", identifier=found["uuid"], quantity=3)
            [entry] = await call("get_entry", identifier=found["uuid"])
            self.assertEqual((entry["name"], entry["quantity"]), ("Cordless drill", 3))
            [contents] = await call("list_contents", identifier=box["uuid"])
            self.assertEqual([entry["name"] for entry in contents["entries"]], ["Cordless drill"])
            await call("list_categories")
            await call("list_tags")
            if "delete_entry" in tools:
                await call("delete_entry", identifier=found["uuid"])
        # A new tool has to be added here.
        self.assertEqual(used, tools)
