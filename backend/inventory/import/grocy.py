"""Import Grocy products, stock quantities, groups, locations and user fields."""

from django.db import transaction

from ..models import ArticleCategory, InventoryEntry
from ._common import UPSTREAM_UNAVAILABLE, field_values, get_json, preview_result, request_budget


def _list(data, label):
    if not isinstance(data, list):
        raise ValueError(UPSTREAM_UNAVAILABLE)
    return data


def _read(base_url, token, endpoint):
    return get_json(f"{base_url.rstrip('/')}/api/{endpoint}", {"Accept": "application/json", "GROCY-API-KEY": token})


def _rows(base_url, token):
    products = _list(_read(base_url, token, "objects/products"), "products")
    stock = _list(_read(base_url, token, "stock"), "stock")
    groups = {str(r.get("id")): r.get("name", "") for r in _list(_read(base_url, token, "objects/product_groups"), "groups") if isinstance(r, dict)}
    locations = {str(r.get("id")): r.get("name", "") for r in _list(_read(base_url, token, "objects/locations"), "locations") if isinstance(r, dict)}
    by_id = {str(p.get("id")): p for p in products if isinstance(p, dict)}
    grouped = {}
    for item in stock:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("product_id", ""))
        grouped.setdefault(pid, []).append(item)
    rows = []
    for pid, product in by_id.items():
        entries = grouped.get(pid) or [{"amount": 0}]
        for stock_item in entries:
            group_id = product.get("product_group_id")
            location_id = stock_item.get("location_id") or stock_item.get("location_id_current")
            rows.append({"name": product.get("name") or "Unnamed product", "description": product.get("description") or "",
                "category": groups.get(str(group_id), ""), "location": locations.get(str(location_id), ""),
                "quantity": stock_item.get("amount", 0), "product": product, "stock": stock_item})
    if len(rows) > 10000:
        raise ValueError(UPSTREAM_UNAVAILABLE)
    return rows


def import_inventory(inventory, credentials, preview=True):
    if not isinstance(credentials, dict):
        raise ValueError("A Grocy URL and API key are required.")
    base_url, token = credentials.get("base_url"), credentials.get("token")
    if not isinstance(base_url, str) or not isinstance(token, str) or not token.strip():
        raise ValueError("A Grocy URL and API key are required.")
    with request_budget():
        rows = _rows(base_url, token.strip())
    if preview:
        return preview_result(rows)
    created = 0
    with transaction.atomic():
        categories = {name.casefold(): ArticleCategory.objects.get_or_create(inventory=inventory, name=name)[0]
                      for name in sorted({str(r["category"]).strip()[:100] for r in rows if str(r["category"]).strip()})}
        locations = {name.casefold(): InventoryEntry.objects.create(inventory=inventory, name=name, type="area")
                     for name in sorted({str(r["location"]).strip()[:255] for r in rows if str(r["location"]).strip()})}
        for row in rows:
            try:
                quantity = max(0, int(float(row["quantity"])))
            except (TypeError, ValueError, OverflowError):
                quantity = 0
            entry = InventoryEntry.objects.create(inventory=inventory, name=str(row["name"])[:255], type="article",
                parent=locations.get(str(row["location"]).casefold()), category=categories.get(str(row["category"]).casefold()),
                description=str(row["description"])[:750] or None, quantity=quantity, stock_tracking=True)
            product = row["product"]
            field_values(inventory, entry, [("Barcode", product.get("barcode")), ("Product code", product.get("product_code")),
                ("Minimum stock", product.get("min_stock_amount")), ("Quantity unit", product.get("qu_name")),
                ("Best before", row["stock"].get(" best_before_date"))])
            created += 1
    return {"preview": False, "created": created, "area": len(locations), "article": created, "box": 0}
