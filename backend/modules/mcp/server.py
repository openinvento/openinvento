"""MCP protocol adapters for shared inventory operations."""

from typing import Literal

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from modules.ai_assistant.inventory_tools import execute_inventory_tool


class EntryBatchItem(BaseModel):
    ref: str
    name: str
    entry_type: Literal["area", "shelf", "box", "article"]
    parent: str | None = Field(default=None, description="UUID or printed identifier of an existing parent.")
    parent_ref: str | None = Field(default=None, description="Ref of an earlier entry in this batch.")
    description: str = ""
    quantity: int = 1
    stock_tracking: bool = False
    category: str = ""
    tags: list[str] = Field(default_factory=list)
    icon: str = ""


def create_server(inventory):
    # These typed wrappers define MCP's public JSON schemas. All operation logic
    # delegates to the same functions used by the internal AI chat.
    server = FastMCP("OpenInvento", json_response=True, stateless_http=True)
    user = inventory.users.first()

    @server.tool()
    def search_entries(query: str = "", entry_type: str = "", limit: int = 20) -> list[dict]:
        """Find entries or locations by name or description. Use list_contents to see everything inside a location."""
        return execute_inventory_tool(inventory, user, "search_entries", {"query": query, "entry_type": entry_type, "limit": limit})

    @server.tool()
    def list_contents(identifier: str, limit: int = 50) -> dict:
        """List nested entries inside an area, shelf, or box by its UUID or printed identifier."""
        return execute_inventory_tool(inventory, user, "list_contents", {"identifier": identifier, "limit": limit})

    @server.tool()
    def get_entry(identifier: str) -> dict:
        """Get a full inventory entry by UUID or printed identifier."""
        return execute_inventory_tool(inventory, user, "get_entry", {"identifier": identifier})

    @server.tool()
    def list_categories() -> list[dict]:
        """List article categories in this inventory."""
        return execute_inventory_tool(inventory, user, "list_categories", {})

    @server.tool()
    def list_tags() -> list[dict]:
        """List tags in this inventory."""
        return execute_inventory_tool(inventory, user, "list_tags", {})

    @server.tool()
    def create_entry(name: str, entry_type: str, parent: str = "", description: str = "", quantity: int = 1,
                     stock_tracking: bool = False, category: str = "", tags: list[str] | None = None,
                     icon: str = "") -> dict:
        """Create an area, shelf, box, or article. For shelf/box, supply a compatible parent UUID; articles may be root entries."""
        return execute_inventory_tool(inventory, user, "create_entry", {
            "name": name, "entry_type": entry_type, "parent": parent, "description": description,
            "quantity": quantity, "stock_tracking": stock_tracking, "category": category,
            "tags": tags or [], "icon": icon,
        })

    @server.tool()
    def create_entries(entries: list[EntryBatchItem]) -> list[dict]:
        """Create related entries in one operation. Each entry needs a unique ref; use parent for an existing location and parent_ref to link to an earlier entry's ref."""
        return execute_inventory_tool(
            inventory,
            user,
            "create_entries",
            {"entries": [entry.model_dump(exclude_unset=True, exclude_none=True) for entry in entries]},
        )

    @server.tool()
    def update_entry(identifier: str, name: str | None = None, parent: str | None = None,
                     description: str | None = None, quantity: int | None = None,
                     stock_tracking: bool | None = None, category: str | None = None,
                     tags: list[str] | None = None, icon: str | None = None) -> dict:
        """Update an entry. Only supplied non-empty fields are changed; pass tags to replace all tags."""
        return execute_inventory_tool(inventory, user, "update_entry", {
            "identifier": identifier, "name": name, "parent": parent, "description": description,
            "quantity": quantity, "stock_tracking": stock_tracking, "category": category,
            "tags": tags, "icon": icon,
        })

    @server.tool()
    def delete_entry(identifier: str) -> dict:
        """Delete an entry and its descendants. This action cannot be undone."""
        return execute_inventory_tool(inventory, user, "delete_entry", {"identifier": identifier})

    return server
