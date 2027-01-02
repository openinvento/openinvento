"""Import Snipe-IT hardware assets, categories, locations and custom fields."""

from django.db import transaction

from ..models import ArticleCategory, InventoryEntry, Tag
from ._common import UPSTREAM_UNAVAILABLE, field_values, get_json, preview_result, request_budget

PAGE_SIZE = 500


def _all_assets(base_url, token):
    assets = []
    offset = 0
    while True:
        payload = get_json(f"{base_url.rstrip('/')}/api/v1/hardware",
                           {"Accept": "application/json", "Authorization": f"Bearer {token}"},
                           params={"limit": PAGE_SIZE, "offset": offset})
        rows = payload.get("rows") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise ValueError(UPSTREAM_UNAVAILABLE)
        assets.extend(row for row in rows if isinstance(row, dict))
        if len(assets) > 10000:
            raise ValueError(UPSTREAM_UNAVAILABLE)
        total = payload.get("total", len(assets))
        if not isinstance(total, int) or isinstance(total, bool) or total < 0 or total > 10000:
            raise ValueError(UPSTREAM_UNAVAILABLE)
        if not rows or len(assets) >= total:
            return assets
        offset += len(rows)


def _name(value):
    return value.get("name", "") if isinstance(value, dict) else value or ""


def _rows(assets):
    result = []
    for asset in assets:
        model = asset.get("model") if isinstance(asset.get("model"), dict) else {}
        result.append({"name": str(asset.get("name") or model.get("name") or asset.get("asset_tag") or "Unnamed asset"),
            "description": str(asset.get("notes") or ""), "category": str(_name(asset.get("category")) or ""),
            "location": str(_name(asset.get("location")) or ""), "source": asset})
    return result


def import_inventory(inventory, credentials, preview=True):
    if not isinstance(credentials, dict):
        raise ValueError("A Snipe-IT URL and API token are required.")
    base_url, token = credentials.get("base_url"), credentials.get("token")
    if not isinstance(base_url, str) or not isinstance(token, str) or not token.strip():
        raise ValueError("A Snipe-IT URL and API token are required.")
    with request_budget():
        rows = _rows(_all_assets(base_url, token.strip()))
    if preview:
        return preview_result(rows)
    created = 0
    with transaction.atomic():
        category_map = {name.casefold(): ArticleCategory.objects.get_or_create(inventory=inventory, name=name)[0]
                        for name in sorted({r["category"][:100] for r in rows if r["category"].strip()})}
        location_map = {name.casefold(): InventoryEntry.objects.create(inventory=inventory, name=name, type="area")
                        for name in sorted({r["location"][:255] for r in rows if r["location"].strip()})}
        for row in rows:
            asset = row["source"]
            location = location_map.get(row["location"].casefold())
            entry = InventoryEntry.objects.create(inventory=inventory, name=row["name"][:255], type="article",
                parent=location, category=category_map.get(row["category"].casefold()),
                description=row["description"][:750] or None)
            tag = _name(asset.get("status_label"))
            if tag:
                entry.tags.add(Tag.objects.get_or_create(inventory=inventory, name=str(tag)[:100])[0])
            values = [("Asset tag", asset.get("asset_tag")), ("Serial", asset.get("serial")),
                      ("Model number", asset.get("model_number")), ("Manufacturer", _name(asset.get("manufacturer"))),
                      ("Supplier", _name(asset.get("supplier"))), ("Purchase date", asset.get("purchase_date")),
                      ("Warranty months", asset.get("warranty_months"))]
            custom = asset.get("custom_fields")
            if isinstance(custom, dict):
                values.extend((label, value.get("value") if isinstance(value, dict) else value) for label, value in custom.items())
            field_values(inventory, entry, values)
            created += 1
    return {"preview": False, "created": created, "area": len(location_map), "article": created, "box": 0}
