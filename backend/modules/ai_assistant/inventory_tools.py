"""Shared inventory tool definitions and execution for chat and MCP adapters."""

import json
import uuid
from types import SimpleNamespace

from django.db import transaction
from django.db.models import Q

from inventory.models import ArticleCategory, InventoryEntry, Tag
from inventory.serializers import InventoryEntrySerializer


def inventory_tool_specs():
    """JSON-schema representation required by OpenAI-compatible and Gemini APIs."""
    return [
        {"type": "function", "function": {"name": "search_entries", "description": "Find entries or locations by name or description. Use this first to find a location, then call list_contents to see everything stored inside it.", "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "entry_type": {"type": "string", "enum": ["", "area", "shelf", "box", "article"]}, "limit": {"type": "integer"}}}}},
        {"type": "function", "function": {"name": "list_contents", "description": "List all nested entries inside an area, shelf, or box. Use the location UUID or printed identifier returned by search_entries. Returns up to the requested limit and reports whether results were truncated.", "parameters": {"type": "object", "properties": {"identifier": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["identifier"]}}},
        {"type": "function", "function": {"name": "list_categories", "description": "List categories in this inventory.", "parameters": {"type": "object", "properties": {}}}},
        {"type": "function", "function": {"name": "list_tags", "description": "List tags in this inventory.", "parameters": {"type": "object", "properties": {}}}},
        {"type": "function", "function": {"name": "get_entry", "description": "Get an entry by UUID or printed identifier.", "parameters": {"type": "object", "properties": {"identifier": {"type": "string"}}, "required": ["identifier"]}}},
        {"type": "function", "function": {"name": "create_entry", "description": "Create an area, shelf, box, or article. Before creating an entry in an existing named location, use search_entries and pass the found location UUID as parent to avoid creating a duplicate.", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "entry_type": {"type": "string", "enum": ["area", "shelf", "box", "article"]}, "parent": {"type": "string"}, "description": {"type": "string"}, "quantity": {"type": "integer"}}, "required": ["name", "entry_type"]}}},
        _create_entries_tool_spec(),
        {"type": "function", "function": {"name": "update_entry", "description": "Update an existing entry.", "parameters": {"type": "object", "properties": {"identifier": {"type": "string"}, "name": {"type": "string"}, "parent": {"type": "string"}, "description": {"type": "string"}, "quantity": {"type": "integer"}, "stock_tracking": {"type": "boolean"}}, "required": ["identifier"]}}},
        {"type": "function", "function": {"name": "delete_entry", "description": "Delete an entry and all descendants. Confirm with the user before calling.", "parameters": {"type": "object", "properties": {"identifier": {"type": "string"}}, "required": ["identifier"]}}},
    ]


def _create_entries_tool_spec():
    entry_properties = {
        "ref": {"type": "string"},
        "name": {"type": "string"},
        "entry_type": {"type": "string", "enum": ["area", "shelf", "box", "article"]},
        "parent": {"type": "string"},
        "parent_ref": {"type": "string"},
        "description": {"type": "string"},
        "quantity": {"type": "integer"},
        "stock_tracking": {"type": "boolean"},
        "category": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "icon": {"type": "string"},
    }
    return {
        "type": "function",
        "function": {
            "name": "create_entries",
            "description": (
                "Create multiple related entries in one operation. Process entries in order; "
                "each needs a unique ref. Use parent for an existing entry UUID/identifier and "
                "parent_ref for the ref of an earlier entry. Use this to create a box and its contents together."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entries": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": entry_properties,
                            "required": ["ref", "name", "entry_type"],
                        },
                    },
                },
                "required": ["entries"],
            },
        },
    }


def execute_inventory_tool(inventory, user, name, arguments):
    result = _execute_inventory_tool(inventory, user, name, arguments)
    # DRF UUID fields and Django values can remain Python objects in serializer data.
    # Both LLM function responses and MCP tool results require plain JSON values.
    return json.loads(json.dumps(result, default=str))


def _create_entries(inventory, user, batch):
    if not isinstance(batch, list) or not batch or len(batch) > 50:
        raise ValueError("Provide between 1 and 50 entries.")

    allowed_fields = {
        "ref", "name", "entry_type", "parent", "parent_ref", "description",
        "quantity", "stock_tracking", "category", "tags", "icon",
    }
    entries = InventoryEntry.objects.filter(inventory=inventory)
    created_by_ref = {}
    results = []
    context = {"request": SimpleNamespace(user=user, headers={})}

    with transaction.atomic():
        for entry in batch:
            if not isinstance(entry, dict):
                raise ValueError("Each entry must be an object.")
            unexpected_fields = set(entry) - allowed_fields
            if unexpected_fields:
                raise ValueError(f"Unsupported entry fields: {', '.join(sorted(unexpected_fields))}.")
            if "parent" in entry and "parent_ref" in entry:
                raise ValueError("Specify either parent or parent_ref, not both.")

            reference = entry.get("ref")
            if not isinstance(reference, str) or not reference.strip():
                raise ValueError("Each entry needs a unique, non-empty ref.")
            reference = reference.strip()
            if reference in created_by_ref:
                raise ValueError("Each entry needs a unique, non-empty ref.")

            data = {
                key: value
                for key, value in entry.items()
                if key not in {"ref", "entry_type", "parent_ref"}
            }
            if "parent_ref" in entry:
                parent_ref = entry["parent_ref"]
                if not isinstance(parent_ref, str) or parent_ref.strip() not in created_by_ref:
                    raise ValueError("parent_ref must refer to an earlier entry.")
                data["parent"] = created_by_ref[parent_ref.strip()]
            elif data.get("parent") is not None:
                parent = data["parent"]
                if not isinstance(parent, str):
                    raise ValueError("Entry parent must be an existing UUID or identifier.")
                data["parent"] = _find_entry(entries, parent).uuid if parent else None

            data["inventory"] = str(inventory.uuid)
            data["type"] = entry.get("entry_type", "")
            serializer = InventoryEntrySerializer(data=data, context=context)
            serializer.is_valid(raise_exception=True)
            created_entry = serializer.save()
            created_by_ref[reference] = str(created_entry.uuid)
            results.append(InventoryEntrySerializer(created_entry, context=context).data)
    return results


def _find_entry(entries, identifier):
    matches = Q(identifier=identifier)
    try:
        matches |= Q(uuid=uuid.UUID(identifier))
    except ValueError:
        pass  # Not a UUID, so it can only be a printed identifier.
    result = entries.filter(matches).first()
    if result is None:
        raise ValueError("Entry not found in this inventory.")
    return result


def _execute_inventory_tool(inventory, user, name, arguments):
    args = arguments if isinstance(arguments, dict) else {}
    entries = InventoryEntry.objects.filter(inventory=inventory)

    def find_entry(identifier):
        return _find_entry(entries, identifier)

    context = {"request": SimpleNamespace(user=user, headers={})}
    if name == "search_entries":
        results = entries
        query = str(args.get("query", ""))[:255]
        if query:
            results = results.filter(Q(name__icontains=query) | Q(description__icontains=query))
        if args.get("entry_type"):
            results = results.filter(type=args["entry_type"])
        limit = max(1, min(int(args.get("limit", 20)), 50))
        results = results.prefetch_related("field_values__field")
        return InventoryEntrySerializer(results[:limit], many=True, context=context).data
    if name == "list_contents":
        location = _find_entry(
            entries.prefetch_related("field_values__field"),
            str(args.get("identifier", "")),
        )
        if location.type not in ("area", "shelf", "box"):
            raise ValueError("Contents can only be listed for an area, shelf, or box.")
        limit = max(1, min(int(args.get("limit", 50)), 100))
        descendants = []
        frontier = [location.pk]
        truncated = False
        while frontier:
            remaining = limit - len(descendants)
            children = list(
                entries.filter(parent_id__in=frontier)
                .order_by("name")
                .prefetch_related("field_values__field")[:remaining + 1]
            )
            if len(children) > remaining:
                descendants.extend(children[:remaining])
                truncated = True
                break
            descendants.extend(children)
            frontier = [child.pk for child in children]
            if len(descendants) == limit and frontier:
                truncated = entries.filter(parent_id__in=frontier).exists()
                break
        return {
            "location": InventoryEntrySerializer(location, context=context).data,
            "entries": InventoryEntrySerializer(descendants, many=True, context=context).data,
            "truncated": truncated,
        }
    if name == "list_categories":
        return list(ArticleCategory.objects.filter(inventory=inventory).values("uuid", "name", "prefix"))
    if name == "list_tags":
        return list(Tag.objects.filter(inventory=inventory).values("uuid", "name", "color"))
    if name == "get_entry":
        return InventoryEntrySerializer(find_entry(str(args.get("identifier", ""))), context=context).data
    if name == "delete_entry":
        item = find_entry(str(args.get("identifier", "")))
        item_name = item.name
        item.delete()
        return {"deleted": True, "name": item_name}
    if name == "update_entry":
        item = find_entry(str(args.get("identifier", "")))
        data = {key: value for key, value in args.items() if key != "identifier" and value is not None}
        if "parent" in data:
            data["parent"] = find_entry(str(data["parent"])).uuid if data["parent"] else None
        serializer = InventoryEntrySerializer(item, data=data, partial=True, context=context)
        serializer.is_valid(raise_exception=True)
        return InventoryEntrySerializer(serializer.save(), context=context).data
    if name == "create_entry":
        data = {**args, "inventory": str(inventory.uuid)}
        data["type"] = data.pop("entry_type", "")
        if data.get("parent"):
            data["parent"] = find_entry(str(data["parent"])).uuid
        serializer = InventoryEntrySerializer(data=data, context=context)
        serializer.is_valid(raise_exception=True)
        return InventoryEntrySerializer(serializer.save(), context=context).data
    if name == "create_entries":
        return _create_entries(inventory, user, args.get("entries"))
    raise ValueError("Unknown inventory tool.")
