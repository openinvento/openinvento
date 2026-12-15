"""Import a HomeBox v0.26+ entity tree into an OpenInvento inventory."""

import os
import re
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.utils.text import slugify
from PIL import Image, UnidentifiedImageError

from ..models import (
    ArticleAttachment,
    ArticleFieldValue,
    CategoryField,
    InventoryEntry,
    Tag,
)

API_TIMEOUT = (5, 60)


def _api_url(base_url):
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
        raise ValueError("Enter a valid HomeBox HTTP or HTTPS base URL.")
    root = base_url.rstrip("/")
    return root if root.endswith("/api") else f"{root}/api"


def _get_entity_tree(base_url, token):
    try:
        response = requests.get(
            f"{_api_url(base_url)}/v1/entities/tree?withItems=true",
            headers={"Authorization": f"Bearer {token}"},
            timeout=API_TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.Timeout as exc:
        raise ValueError("HomeBox did not respond in time.") from exc
    except requests.RequestException as exc:
        status = exc.response.status_code if exc.response is not None else None
        if status in {401, 403}:
            message = "HomeBox rejected the API token."
        elif status == 404:
            message = "HomeBox entity tree endpoint was not found. HomeBox v0.26 or newer is required."
        else:
            message = "Could not retrieve entities from HomeBox. Check the URL and connection."
        raise ValueError(message) from exc
    except (ValueError, requests.JSONDecodeError) as exc:
        raise ValueError("HomeBox returned invalid JSON.") from exc

    if isinstance(payload, dict):
        payload = payload.get("items", payload.get("entities", payload.get("children", [])))
    if not isinstance(payload, list):
        raise ValueError("HomeBox returned an unsupported entity tree format.")
    return payload


ITEM_PAGE_SIZE = 100


def _get_items(base_url, token):
    """Return every item from the paginated item list.

    The entity tree leaves out items without a location, everything inside them and items more
    than ten levels below a location, so the importer adds those from this list.
    """
    items = []
    page = 1
    while True:
        try:
            response = requests.get(
                f"{_api_url(base_url)}/v1/entities",
                params={"page": page, "pageSize": ITEM_PAGE_SIZE},
                headers={"Authorization": f"Bearer {token}"},
                timeout=API_TIMEOUT,
            )
            response.raise_for_status()
            payload = response.json()
        except requests.Timeout as exc:
            raise ValueError("HomeBox did not respond in time.") from exc
        except (requests.RequestException, ValueError) as exc:
            raise ValueError("Could not retrieve the HomeBox item list.") from exc
        batch = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(batch, list):
            raise ValueError("HomeBox returned an unsupported item list format.")
        items.extend(item for item in batch if isinstance(item, dict))
        total = payload.get("total")
        if not batch or not isinstance(total, int) or len(items) >= total:
            return items
        page += 1


def _tree_nodes(nodes, found=None):
    """Map the id of every node in the entity tree to the node."""
    found = {} if found is None else found
    for node in nodes:
        if isinstance(node, dict):
            if node.get("id"):
                found[node["id"]] = node
            _tree_nodes(_children(node), found)
    return found


def _add_missing_items(roots, items):
    """Put the items the tree left out into it, below their parent or at the top level."""
    known = _tree_nodes(roots)
    missing = {}
    for item in items:
        item_id = item.get("id")
        if item_id and item_id not in known and item_id not in missing:
            missing[item_id] = {"id": item_id, "name": item.get("name", ""), "type": "item", "children": []}
    parent_ids = {}
    for item in items:
        parent = item.get("parent")
        if item.get("id") in missing and isinstance(parent, dict) and parent.get("id"):
            parent_ids.setdefault(item["id"], parent["id"])

    def in_cycle(item_id):
        seen = set()
        while item_id in missing and item_id not in seen:
            seen.add(item_id)
            item_id = parent_ids.get(item_id)
        return item_id in seen

    for item_id, node in missing.items():
        parent_node = None if in_cycle(item_id) else missing.get(parent_ids.get(item_id)) or known.get(
            parent_ids.get(item_id)
        )
        if parent_node is None:
            roots.append(node)
            continue
        children = _children(parent_node)
        if children is not parent_node.get("children"):
            children = list(children)
            parent_node["children"] = children
        children.append(node)
    return roots


def _entity_details(base_url, token, entity_id):
    try:
        response = requests.get(
            f"{_api_url(base_url)}/v1/entities/{entity_id}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=API_TIMEOUT,
        )
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as exc:
        raise ValueError(f"Could not retrieve HomeBox entity {entity_id} and its attachments.") from exc


def _entity_field_value(field):
    field_type = str(field.get("type", "text")).lower()
    if field_type == "boolean":
        return field.get("booleanValue", False)
    if field_type == "number":
        return field.get("numberValue")
    if field_type in {"time", "date"}:
        value = field.get("timeValue") or field.get("textValue")
        return str(value)[:10] if value else None
    return field.get("textValue")


# HomeBox custom field types, plus the OpenInvento types used for HomeBox's built-in
# entity properties (see _builtin_field_values).
FIELD_TYPES = {
    "text": "text",
    "number": "number",
    "boolean": "boolean",
    "time": "date",
    "date": "date",
    "barcode": "barcode",
}


def _field_type(field):
    return FIELD_TYPES.get(str(field.get("type", "text")).lower(), "text")


def _prepare_custom_fields(inventory, entity_details):
    """Create shared inventory fields once, then return values to save per article."""
    fields = entity_details.get("fields", [])
    if not isinstance(fields, list):
        return []
    prepared = []
    for item in fields:
        if not isinstance(item, dict) or not str(item.get("name", "")).strip():
            continue
        label = str(item["name"]).strip()[:100]
        key_base = str(item.get("key") or slugify(label))[:45] or "custom-field"
        field_type = _field_type(item)
        category_field = CategoryField.objects.filter(
            inventory=inventory, category__isnull=True, key=key_base
        ).first()
        if category_field is None:
            key = key_base
            suffix = 1
            while CategoryField.objects.filter(inventory=inventory, category__isnull=True, key=key).exists():
                key = f"{key_base[:44]}-{suffix}"
                suffix += 1
            category_field = CategoryField.objects.create(
                inventory=inventory,
                label=label,
                key=key,
                field_type=field_type,
            )
        value = _entity_field_value(item)
        if category_field.field_type != field_type:
            # Keep conflicting HomeBox field names distinct instead of coercing a value into
            # an incompatible field already used by this inventory.
            disambiguated_label = f"{label} ({field_type})"[:100]
            category_field = CategoryField.objects.filter(
                inventory=inventory, category__isnull=True, label=disambiguated_label
            ).first()
            if category_field is None:
                key = f"{key_base[:39]}-{field_type}"
                suffix = 1
                base_key = key[:45]
                while CategoryField.objects.filter(inventory=inventory, category__isnull=True, key=key).exists():
                    key = f"{base_key[:44]}-{suffix}"
                    suffix += 1
                category_field = CategoryField.objects.create(
                    inventory=inventory,
                    label=disambiguated_label,
                    key=key,
                    field_type=field_type,
                )
        if value is not None:
            prepared.append((category_field, value))
    return prepared


def _builtin_field_values(entity_details):
    """HomeBox exposes manufacturer, model, serial number and purchase date as entity properties.

    The keys and types match OpenInvento's defaults, so the purchase date lands in the
    global ``purchase_date`` date field every inventory has, and the serial number is a
    scannable barcode field like ``serial_number`` in the default electronics category.
    HomeBox sends an empty string for an unset date, which is skipped like other empty values.
    """
    names = {
        "manufacturer": ("manufacturer", "manufacturer", "text"),
        "modelNumber": ("model_number", "model_number", "text"),
        "serialNumber": ("serial_number", "serial_number", "barcode"),
        "purchaseDate": ("purchase_date", "purchase_date", "date"),
    }
    return [
        {"key": field_key, "name": label, "type": field_type, "textValue": str(entity_details[key])}
        for key, (field_key, label, field_type) in names.items()
        if entity_details.get(key) not in (None, "", 0)
    ]


def _download_attachment(base_url, token, entity_id, attachment):
    attachment_id = attachment.get("id")
    if not attachment_id:
        return None
    try:
        response = requests.get(
            f"{_api_url(base_url)}/v1/entities/{entity_id}/attachments/{attachment_id}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=API_TIMEOUT,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ValueError("Could not download a HomeBox attachment.") from exc

    title = os.path.basename(str(attachment.get("title") or attachment.get("name") or f"attachment-{attachment_id}"))
    if not os.path.splitext(title)[1]:
        content_type = response.headers.get("Content-Type", "").split(";")[0].lower()
        extension = {"image/jpeg": ".jpg", "image/png": ".png", "application/pdf": ".pdf"}.get(content_type, ".bin")
        title += extension
    if len(response.content) > settings.MAX_FILE_SIZE:
        return None
    return title[:255], response.content


def _is_image(filename, content):
    if os.path.splitext(filename)[1].lower() not in {".jpg", ".jpeg", ".png"}:
        return False
    try:
        with Image.open(ContentFile(content)) as image:
            image.verify()
            return image.format in {"JPEG", "PNG"}
    except (UnidentifiedImageError, OSError, SyntaxError):
        return False


def _save_primary_image(entry, filename, content):
    uploaded = SimpleUploadedFile(filename, content)
    try:
        entry.image = uploaded
        entry.full_clean()
        entry.save(update_fields=["image"])
    except DjangoValidationError:
        entry.image = None
        return False
    return True


def _save_attachments(entry, base_url, token, entity_id, attachments):
    if entry.type != "article" or not isinstance(attachments, list):
        return
    primary = next((item for item in attachments if isinstance(item, dict) and item.get("primary")), None)
    downloaded = []
    for attachment in attachments:
        if not isinstance(attachment, dict):
            continue
        payload = _download_attachment(base_url, token, entity_id, attachment)
        if payload:
            downloaded.append((attachment, *payload))
    primary_saved = False
    if primary:
        primary_id = str(primary.get("id"))
        for metadata, filename, content in downloaded:
            if str(metadata.get("id")) == primary_id and _is_image(filename, content):
                primary_saved = _save_primary_image(entry, filename, content)
                break
    for metadata, filename, content in downloaded:
        if primary_saved and str(metadata.get("id")) == str((primary or {}).get("id")):
            continue
        if os.path.splitext(filename)[1].lower() not in {".jpg", ".jpeg", ".png", ".pdf", ".doc", ".docx", ".odt", ".txt", ".rtf", ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".zip"}:
            continue
        attachment = ArticleAttachment(entry=entry, original_name=filename, file=SimpleUploadedFile(filename, content))
        try:
            attachment.full_clean()
        except DjangoValidationError:
            continue
        attachment.save()


def _entity_type(entity):
    tree_type = entity.get("type")
    if isinstance(tree_type, str) and tree_type.lower() in {"location", "item"}:
        return "area" if tree_type.lower() == "location" else "article"
    raw_type = entity.get("entityType") or entity.get("entity_type") or entity.get("type") or {}
    if isinstance(raw_type, dict):
        if raw_type.get("isLocation") or raw_type.get("is_location"):
            return "area"
        name = raw_type.get("name", "")
    else:
        name = str(raw_type)
    return "area" if name.strip().lower() in {"location", "locations", "area", "areas"} else "article"


def _children(entity):
    value = entity.get("children", entity.get("entities", []))
    return value if isinstance(value, list) else []


def _quantity(value):
    """HomeBox stores quantities as decimals; OpenInvento counts whole pieces."""
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return 1


def _entry_type(is_location, parent):
    """Map a HomeBox entity onto the entry types OpenInvento allows at this place in the tree.

    HomeBox nests locations freely, while an OpenInvento area can't have a parent and only
    articles may sit inside articles. So a top-level location becomes an area, a location inside
    another location a box (boxes nest to any depth), and everything below an item an article.
    """
    if parent is not None and parent.type == "article":
        return "article"
    if not is_location:
        return "article"
    return "area" if parent is None else "box"


HEX_COLOR = re.compile(r"#(?:[0-9a-fA-F]{3}){1,2}")


def _tag_color(value):
    """Return a #rrggbb color, or None to keep OpenInvento's default."""
    value = str(value or "").strip()
    if not HEX_COLOR.fullmatch(value):
        return None
    if len(value) == 4:
        value = "#" + "".join(character * 2 for character in value[1:])
    return value.lower()


def _entry_tags(inventory, tags, tag_cache):
    """Return OpenInvento tags for HomeBox tags, created by name once per inventory.

    HomeBox tags can be nested; OpenInvento tags are flat, so each tag keeps its own name only.
    An existing tag with the same name (in any case) is reused and keeps its color.
    """
    if not isinstance(tags, list):
        return [], 0
    result, created = [], 0
    for item in tags:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()[:100]
        if not name:
            continue
        key = name.casefold()
        tag = tag_cache.get(key)
        if tag is None:
            tag = Tag.objects.filter(inventory=inventory, name__iexact=name).first()
            if tag is None:
                color = _tag_color(item.get("color"))
                tag = Tag.objects.create(inventory=inventory, name=name, **({"color": color} if color else {}))
                created += 1
            tag_cache[key] = tag
        if tag not in result:
            result.append(tag)
    return result, created


def _validation_message(name, exc):
    messages = getattr(exc, "messages", None) or [str(exc)]
    return f'Could not import "{name}": {" ".join(messages)}'


def import_inventory(inventory, credentials):
    base_url = credentials.get("base_url", "")
    token = credentials.get("token", "")
    if not isinstance(base_url, str) or not isinstance(token, str) or not token.strip():
        raise ValueError("A HomeBox URL and API token are required.")
    roots = _add_missing_items(_get_entity_tree(base_url, token), _get_items(base_url, token))
    created = {"area": 0, "box": 0, "article": 0}
    tag_cache = {}
    created_tags = 0

    def create_tree(nodes, parent=None):
        nonlocal created_tags
        for node in nodes:
            if not isinstance(node, dict) or not str(node.get("name", "")).strip():
                continue
            name = str(node["name"]).strip()[:255]
            entity_id = node.get("id")
            # The tree only carries id, name, type and children; everything else, including the
            # asset ID, description and quantity, comes from the entity's own details.
            details = _entity_details(base_url, token, entity_id) if entity_id else {}
            merged = {**node, **details}
            # TreeItem.type uses the entity type label; a HomeBox location is any
            # entity type configured to act as a container, while other nodes are items.
            entry_type = _entry_type(_entity_type(node) == "area", parent)
            asset_id = str(merged.get("assetId") or "").strip()[:30]
            # The asset ID becomes the identifier unless this inventory already uses it, e.g. after
            # a second import; then it is kept in a field instead of being lost.
            use_asset_id = bool(asset_id) and not InventoryEntry.objects.filter(
                inventory=inventory, identifier__iexact=asset_id
            ).exists()
            entry = InventoryEntry(
                inventory=inventory,
                name=name,
                identifier=asset_id if use_asset_id else "",
                type=entry_type,
                parent=parent,
                description=(str(merged.get("description") or "").strip()[:750] or None),
                quantity=max(1, _quantity(merged.get("quantity", 1))) if entry_type == "article" else 1,
            )
            try:
                entry.save()
                created[entry_type] += 1
                if details:
                    _save_attachments(entry, base_url, token, entity_id, details.get("attachments", []))
                    # Built-in identity/purchase metadata is presented in OpenInvento as regular
                    # global fields so it remains visible and editable alongside custom values.
                    details = {**details, "fields": [*(details.get("fields") or []), *_builtin_field_values(details)]}
                    for category_field, value in _prepare_custom_fields(inventory, details):
                        ArticleFieldValue.objects.update_or_create(
                            entry=entry,
                            field=category_field,
                            defaults={"value": value, "notify_on_date": False},
                        )
                tags, new_tags = _entry_tags(inventory, details.get("tags"), tag_cache)
                created_tags += new_tags
                if tags:
                    entry.tags.set(tags)
                if asset_id and not use_asset_id:
                    asset_field = {"key": "homebox_asset_id", "name": "HomeBox asset ID", "type": "text",
                                   "textValue": asset_id}
                    # get_or_create, so a HomeBox custom field with the same key keeps its own value.
                    for category_field, value in _prepare_custom_fields(inventory, {"fields": [asset_field]}):
                        ArticleFieldValue.objects.get_or_create(
                            entry=entry,
                            field=category_field,
                            defaults={"value": value, "notify_on_date": False},
                        )
            except DjangoValidationError as exc:
                raise ValueError(_validation_message(name, exc)) from exc
            create_tree(_children(node), entry)

    with transaction.atomic():
        create_tree(roots)
    return {"created": sum(created.values()), **created, "tags": created_tags}
