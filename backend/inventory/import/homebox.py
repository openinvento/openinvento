"""Import a HomeBox v0.26+ entity tree into an OpenInvento inventory."""

import os
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from PIL import Image, UnidentifiedImageError

from ..models import ArticleAttachment, InventoryEntry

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
    try:
        return int(value)
    except (TypeError, ValueError):
        return 1


def import_inventory(inventory, base_url, token):
    roots = _get_entity_tree(base_url, token)
    created = {"area": 0, "article": 0}

    def create_tree(nodes, parent=None):
        for node in nodes:
            if not isinstance(node, dict) or not str(node.get("name", "")).strip():
                continue
            # TreeItem.type uses the entity type label; a HomeBox location is any
            # entity type configured to act as a container, while other nodes are items.
            node_type = _entity_type(node)
            entry = InventoryEntry(
                inventory=inventory,
                name=str(node["name"]).strip()[:255],
                type=node_type,
                parent=parent,
                description=(str(node.get("description") or "").strip()[:750] or None),
                quantity=max(1, _quantity(node.get("quantity", 1))) if node_type == "article" else 1,
            )
            entry.save()
            created[node_type] += 1
            entity_id = node.get("id")
            if entity_id:
                details = _entity_details(base_url, token, entity_id)
                _save_attachments(entry, base_url, token, entity_id, details.get("attachments", []))
            create_tree(_children(node), entry)

    with transaction.atomic():
        create_tree(roots)
    return {"created": created["area"] + created["article"], **created}
