"""Import the parts table from a Part-DB JSON export."""

import json

from django.db import transaction

from ..models import ArticleCategory, InventoryEntry
from ._common import field_values, preview_result

MAX_EXPORT_BYTES = 64 * 1024 * 1024


def _records(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("parts", "items", "rows"):
            if isinstance(data.get(key), list):
                return data[key]
        # Part-DB full JSON exports are grouped by entity type.
        for key, value in data.items():
            if "part" in str(key).casefold() and isinstance(value, list):
                return value
    raise ValueError("The Part-DB JSON export does not contain a parts list.")


def _name(value):
    if isinstance(value, dict):
        return value.get("name") or value.get("fullName") or value.get("label") or ""
    return value or ""


def _rows(data):
    parts = _records(data)
    if len(parts) > 10000:
        raise ValueError("Part-DB import exceeds the 10,000 part limit.")
    rows = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        categories = part.get("category") or part.get("categories") or ""
        if isinstance(categories, list):
            categories = ", ".join(str(_name(v)) for v in categories if _name(v))
        location = part.get("storageLocation") or part.get("location") or part.get("storage_location") or ""
        rows.append({"name": str(part.get("name") or part.get("description") or "Unnamed part"),
            "description": str(part.get("comment") or part.get("note") or ""),
            "category": str(_name(categories)), "location": str(_name(location)),
            "quantity": part.get("quantity", part.get("stock", 1)), "part": part})
    return rows


def import_inventory(inventory, credentials, preview=True):
    raw = credentials.get("export_json") if isinstance(credentials, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Paste the Part-DB JSON export to continue.")
    if len(raw.encode("utf-8")) > MAX_EXPORT_BYTES:
        raise ValueError("The Part-DB export exceeds the 64 MB size limit.")
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("The Part-DB export must be valid JSON.") from exc
    rows = _rows(data)
    if preview:
        return preview_result(rows)
    created = 0
    with transaction.atomic():
        categories = {name.casefold(): ArticleCategory.objects.get_or_create(inventory=inventory, name=name)[0]
                      for name in sorted({r["category"][:100] for r in rows if r["category"].strip()})}
        locations = {name.casefold(): InventoryEntry.objects.create(inventory=inventory, name=name, type="area")
                     for name in sorted({r["location"][:255] for r in rows if r["location"].strip()})}
        for row in rows:
            try:
                quantity = max(0, int(float(row["quantity"])))
            except (TypeError, ValueError, OverflowError):
                quantity = 1
            entry = InventoryEntry.objects.create(inventory=inventory, name=row["name"][:255], type="article",
                parent=locations.get(row["location"].casefold()), category=categories.get(row["category"].casefold()),
                description=row["description"][:750] or None, quantity=quantity, stock_tracking=True)
            part = row["part"]
            fields = [(key.replace("_", " ").title(), value) for key, value in part.items()
                      if key not in {"id", "name", "description", "comment", "note", "category", "categories", "location", "storageLocation", "storage_location", "quantity", "stock"}
                      and isinstance(value, (str, int, float, bool))]
            field_values(inventory, entry, fields)
            created += 1
    return {"preview": False, "created": created, "area": len(locations), "article": created, "box": 0}
