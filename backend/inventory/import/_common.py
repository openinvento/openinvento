"""Small shared helpers used by the source specific import adapters."""

import json
from urllib.parse import urlsplit

import requests
from django.utils.text import slugify

MAX_ITEMS = 10000


def get_json(url, headers):
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Enter a valid source HTTP or HTTPS URL without embedded credentials.")
    try:
        response = requests.get(url, headers=headers, timeout=(5, 30), allow_redirects=False)
        if response.status_code != 200 or len(response.content) > 64 * 1024 * 1024:
            raise ValueError
        return response.json()
    except (requests.RequestException, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("Could not retrieve source data. Check the URL, token and export format.") from exc


def field_values(inventory, entry, pairs):
    """Store source-specific fields as shared OpenInvento global fields."""
    from ..models import ArticleFieldValue, CategoryField

    for label, value in pairs:
        if value in (None, "", [], {}):
            continue
        label = str(label).strip()[:100]
        if not label:
            continue
        key_base = slugify(label)[:45] or "source-field"
        field = CategoryField.objects.filter(inventory=inventory, category__isnull=True, key=key_base).first()
        if field is None:
            key = key_base
            suffix = 1
            while CategoryField.objects.filter(inventory=inventory, category__isnull=True, key=key).exists():
                key = f"{key_base[:44]}-{suffix}"
                suffix += 1
            field = CategoryField.objects.create(inventory=inventory, label=label, key=key, field_type="text")
        if field.field_type == "text":
            ArticleFieldValue.objects.update_or_create(entry=entry, field=field,
                defaults={"value": str(value)[:4000], "notify_on_date": False})


def preview_result(rows):
    categories = sorted({str(row.get("category") or "").strip()[:100] for row in rows if str(row.get("category") or "").strip()})
    locations = sorted({str(row.get("location") or "").strip()[:255] for row in rows if str(row.get("location") or "").strip()})
    return {"preview": True, "entries": len(rows), "categories": categories, "locations": locations,
            "unmapped": 0, "message": "Review the source fields and counts, then apply the import."}
