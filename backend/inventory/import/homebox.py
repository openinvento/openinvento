"""Import a HomeBox v0.26+ entity tree into an OpenInvento inventory."""

import ipaddress
import json
import os
import re
import socket
import threading
import time
from urllib.parse import quote, urlsplit

import requests
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.utils.text import get_valid_filename, slugify
from PIL import Image, UnidentifiedImageError
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError

from ..models import (
    ArticleAttachment,
    ArticleFieldValue,
    CategoryField,
    InventoryEntry,
    Tag,
)

API_TIMEOUT = (5, 30)
MAX_REQUEST_DURATION = 90
MAX_RESPONSE_SIZE = 8 * 1024 * 1024
MAX_IMPORT_RESPONSE_SIZE = 128 * 1024 * 1024
MAX_IMPORT_DURATION = 600
MAX_IMPORT_ITEMS = 5000
MAX_ATTACHMENTS_PER_ITEM = 10
MAX_TOTAL_ATTACHMENTS = 250
MAX_TOTAL_ATTACHMENT_BYTES = 64 * 1024 * 1024
MAX_TREE_DEPTH = 100
MAX_ENTITY_METADATA = 500
MAX_CONCURRENT_IMPORTS = 2
_IMPORT_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_IMPORTS)
_DNS_PINS = threading.local()
_REQUEST_BUDGET = threading.local()
_PRIVATE_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("fc00::/7"),
)
# The one answer for every address that does not turn out to be HomeBox. Different texts for a
# closed port, a web page, a 404 or other JSON would let members explore the server's network.
HOMEBOX_UNREACHABLE = (
    "Could not retrieve entities from HomeBox. Check the URL and connection. HomeBox v0.26 or newer "
    "is required, and HTTPS unless it runs in the local network."
)


def _api_url(base_url):
    parsed = None
    try:
        parsed = urlsplit(base_url)
        hostname = parsed.hostname
    except (TypeError, ValueError):
        hostname = None
    if (
        parsed is None
        or parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or not hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or "%" in hostname
    ):
        raise ValueError("Enter a valid HomeBox HTTP or HTTPS base URL.")
    root = base_url.rstrip("/")
    return root if root.endswith("/api") else f"{root}/api"


class _PinnedHTTPConnection(HTTPConnection):
    def _new_conn(self):
        pinned_addresses = _DNS_PINS.hosts.get(self.host)
        if not pinned_addresses:
            raise requests.ConnectionError("HomeBox host was not validated.")
        last_error = None
        for address in pinned_addresses:
            self._dns_host = address
            try:
                return super()._new_conn()
            except (ConnectTimeoutError, NewConnectionError) as exc:
                last_error = exc
        if last_error is None:
            raise requests.ConnectionError("HomeBox host has no usable address.")
        raise last_error


class _PinnedHTTPSConnection(HTTPSConnection):
    def _new_conn(self):
        pinned_addresses = _DNS_PINS.hosts.get(self.host)
        if not pinned_addresses:
            raise requests.ConnectionError("HomeBox host was not validated.")
        last_error = None
        for address in pinned_addresses:
            self._dns_host = address
            try:
                return super()._new_conn()
            except (ConnectTimeoutError, NewConnectionError) as exc:
                last_error = exc
        if last_error is None:
            raise requests.ConnectionError("HomeBox host has no usable address.")
        raise last_error


class _PinnedHTTPConnectionPool(HTTPConnectionPool):
    ConnectionCls = _PinnedHTTPConnection


class _PinnedHTTPSConnectionPool(HTTPSConnectionPool):
    ConnectionCls = _PinnedHTTPSConnection


class _PinnedHTTPAdapter(HTTPAdapter):
    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        super().init_poolmanager(connections, maxsize, block, **pool_kwargs)
        self.poolmanager.pool_classes_by_scheme = {
            **self.poolmanager.pool_classes_by_scheme,
            "http": _PinnedHTTPConnectionPool,
            "https": _PinnedHTTPSConnectionPool,
        }


def _resolve_destination(url):
    parsed = urlsplit(url)
    hostname = parsed.hostname
    port = parsed.port if parsed.port is not None else (443 if parsed.scheme == "https" else 80)
    try:
        literal = ipaddress.ip_address(hostname)
        addresses = [literal]
    except ValueError:
        try:
            records = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except (OSError, socket.gaierror) as exc:
            raise ValueError("Could not resolve the HomeBox host.") from exc
        addresses = []
        for record in records:
            try:
                addresses.append(ipaddress.ip_address(record[4][0].split("%")[0]))
            except ValueError:
                raise ValueError("HomeBox resolved to an invalid network address.") from None
    if not addresses:
        raise ValueError("Could not resolve the HomeBox host.")

    def is_allowed(address):
        if address.is_global or address.is_loopback:
            return True
        return any(address in network for network in _PRIVATE_NETWORKS)

    if not all(is_allowed(address) for address in addresses):
        raise ValueError("HomeBox host resolves to a disallowed network address.")
    is_local = all(address.is_private or address.is_loopback for address in addresses)
    if parsed.scheme == "http" and not is_local:
        raise ValueError("Use HTTPS when connecting to a non-local HomeBox installation.")
    return list(dict.fromkeys(str(address) for address in addresses))


def _request(base_url, path, token, *, params=None, max_bytes=MAX_RESPONSE_SIZE, content_types):
    url = f"{_api_url(base_url)}{path}"
    parsed = urlsplit(url)
    pinned_ips = _resolve_destination(url)
    remaining = getattr(_REQUEST_BUDGET, "bytes_remaining", None)
    if remaining is not None:
        max_bytes = min(max_bytes, remaining)
    if max_bytes <= 0:
        raise ValueError("HomeBox import exceeded the aggregate response-size limit.")
    session = requests.Session()
    session.trust_env = False
    session.mount("http://", _PinnedHTTPAdapter())
    session.mount("https://", _PinnedHTTPAdapter())
    _DNS_PINS.hosts = {parsed.hostname: pinned_ips}
    response = None
    deadline = time.monotonic() + MAX_REQUEST_DURATION
    import_deadline = getattr(_REQUEST_BUDGET, "deadline", None)
    timeout = API_TIMEOUT
    if import_deadline is not None:
        remaining_time = import_deadline - time.monotonic()
        if remaining_time <= 0:
            raise ValueError("HomeBox import exceeded the time limit.")
        deadline = min(deadline, import_deadline)
        timeout = (min(API_TIMEOUT[0], remaining_time), min(API_TIMEOUT[1], remaining_time))
    try:
        response = session.get(
            url,
            params=params,
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout,
            allow_redirects=False,
            stream=True,
        )
        if response.status_code != 200:
            raise requests.HTTPError(response=response)
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type not in content_types and not (
            "application/json" in content_types
            and content_type.startswith("application/")
            and content_type.endswith("+json")
        ):
            raise ValueError("HomeBox returned an unsupported content type.")
        content_length = response.headers.get("Content-Length")
        if content_length is not None:
            try:
                if not content_length.isdecimal():
                    raise ValueError
                declared_length = int(content_length)
            except ValueError:
                raise ValueError("HomeBox returned an invalid response size.") from None
            if declared_length < 0 or declared_length > max_bytes:
                raise ValueError("HomeBox response exceeded the size limit.")
        content = bytearray()
        for chunk in response.iter_content(chunk_size=64 * 1024):
            if time.monotonic() > deadline:
                raise ValueError("HomeBox response timed out.")
            if not chunk:
                continue
            content.extend(chunk)
            if len(content) > max_bytes:
                raise ValueError("HomeBox response exceeded the size limit.")
        if remaining is not None:
            _REQUEST_BUDGET.bytes_remaining -= len(content)
        return bytes(content), content_type
    finally:
        _DNS_PINS.hosts = {}
        if response is not None:
            response.close()
        session.close()


def _json_response(content):
    try:
        return json.loads(content, parse_constant=_reject_json_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
        raise ValueError("HomeBox returned invalid JSON.") from None


def _reject_json_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def _validate_tree(nodes):
    count = 0

    def visit(items, depth):
        nonlocal count
        if depth > MAX_TREE_DEPTH:
            raise ValueError("HomeBox entity tree exceeded the nesting limit.")
        for node in items:
            if not isinstance(node, dict):
                raise ValueError(HOMEBOX_UNREACHABLE)
            if not isinstance(node.get("name"), str) or not node["name"].strip():
                raise ValueError(HOMEBOX_UNREACHABLE)
            if (
                not isinstance(node.get("id"), (str, int))
                or isinstance(node.get("id"), bool)
                or not str(node["id"]).strip()
            ):
                raise ValueError(HOMEBOX_UNREACHABLE)
            children = node.get("children", node.get("entities", []))
            if children is None:
                children = []
            if not isinstance(children, list):
                raise ValueError(HOMEBOX_UNREACHABLE)
            count += 1
            if count > MAX_IMPORT_ITEMS:
                raise ValueError("HomeBox import exceeds the item limit.")
            visit(children, depth + 1)

    visit(nodes, 1)


def _get_entity_tree(base_url, token):
    _api_url(base_url)  # Report a malformed URL as such; that depends on the input only.
    try:
        content, _ = _request(
            base_url, "/v1/entities/tree?withItems=true", token,
            content_types={"application/json"},
        )
        payload = _json_response(content)
    except requests.Timeout:
        raise ValueError("HomeBox did not respond in time.") from None
    except requests.RequestException as exc:
        status = exc.response.status_code if exc.response is not None else None
        message = "HomeBox rejected the API token." if status in {401, 403} else HOMEBOX_UNREACHABLE
        raise ValueError(message) from None
    except ValueError:
        raise ValueError(HOMEBOX_UNREACHABLE) from None
    if isinstance(payload, dict):
        for key in ("items", "entities", "children"):
            if key in payload:
                payload = payload[key]
                break
    if not isinstance(payload, list):
        raise ValueError(HOMEBOX_UNREACHABLE)
    _validate_tree(payload)
    return payload


ITEM_PAGE_SIZE = 100


def _get_items(base_url, token):
    """Return every item from the paginated item list.

    The entity tree leaves out items without a location, everything inside them and items more
    than ten levels below a location, so the importer adds those from this list.

    Another service can pass for an empty entity tree, so failures here get the same answer.
    """
    items = []
    page = 1
    while True:
        try:
            content, _ = _request(
                base_url, "/v1/entities", token,
                params={"page": page, "pageSize": ITEM_PAGE_SIZE},
                content_types={"application/json"},
            )
            payload = _json_response(content)
        except requests.Timeout:
            raise ValueError("HomeBox did not respond in time.") from None
        except (requests.RequestException, ValueError):
            raise ValueError(HOMEBOX_UNREACHABLE) from None
        batch = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(batch, list):
            raise ValueError(HOMEBOX_UNREACHABLE)
        if any(
            not isinstance(item, dict)
            or not isinstance(item.get("id"), (str, int))
            or isinstance(item.get("id"), bool)
            or not str(item["id"]).strip()
            or not isinstance(item.get("name"), str)
            or (item.get("parent") is not None and not isinstance(item["parent"], dict))
            or (
                isinstance(item.get("parent"), dict)
                and item["parent"].get("id") is not None
                and (
                    not isinstance(item["parent"]["id"], (str, int))
                    or isinstance(item["parent"]["id"], bool)
                )
            )
            for item in batch
        ):
            raise ValueError(HOMEBOX_UNREACHABLE)
        if len(batch) > ITEM_PAGE_SIZE:
            raise ValueError(HOMEBOX_UNREACHABLE)
        items.extend(batch)
        if len(items) > MAX_IMPORT_ITEMS:
            raise ValueError("HomeBox import exceeds the item limit.")
        total = payload.get("total")
        if total is not None and (not isinstance(total, int) or isinstance(total, bool) or total < 0):
            raise ValueError(HOMEBOX_UNREACHABLE)
        if total is not None and total > MAX_IMPORT_ITEMS:
            raise ValueError("HomeBox import exceeds the item limit.")
        if total is not None and len(items) > total:
            raise ValueError(HOMEBOX_UNREACHABLE)
        if not batch or total is None or len(items) >= total:
            return items
        page += 1
        if page > MAX_IMPORT_ITEMS // ITEM_PAGE_SIZE + 1:
            raise ValueError("HomeBox item list exceeded the page limit.")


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
        while item_id in missing and item_id not in seen and len(seen) <= MAX_TREE_DEPTH:
            seen.add(item_id)
            item_id = parent_ids.get(item_id)
        return item_id in seen or item_id in missing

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
    if not isinstance(entity_id, (str, int)) or isinstance(entity_id, bool):
        raise ValueError("HomeBox returned an invalid entity ID.")
    try:
        content, _ = _request(
            base_url, f"/v1/entities/{quote(str(entity_id), safe='')}", token,
            content_types={"application/json"},
        )
    except requests.Timeout:
        raise ValueError("HomeBox did not respond in time.") from None
    except requests.RequestException:
        raise ValueError("Could not retrieve a HomeBox entity and its attachments.") from None
    details = _json_response(content)
    if not isinstance(details, dict):
        raise ValueError("HomeBox returned an invalid entity response.")
    for key in ("attachments", "fields", "tags"):
        value = details.get(key, [])
        if (
            not isinstance(value, list)
            or len(value) > MAX_ENTITY_METADATA
            or any(not isinstance(item, dict) for item in value)
        ):
            raise ValueError(f"HomeBox returned invalid entity {key}.")
    for attachment in details.get("attachments", []):
        if not isinstance(attachment.get("id"), (str, int)) or isinstance(attachment.get("id"), bool):
            raise ValueError("HomeBox returned an invalid attachment.")
    return details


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


ATTACHMENT_CONTENT_TYPES = {
    "application/octet-stream",
    "application/pdf",
    "application/msword",
    "application/vnd.ms-excel",
    "application/vnd.ms-powerpoint",
    "application/vnd.oasis.opendocument.text",
    "application/rtf",
    "application/zip",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "image/jpeg",
    "image/png",
    "text/csv",
    "text/plain",
}


def _safe_filename(value, attachment_id, content_type):
    filename = str(value or f"attachment-{attachment_id}").replace("\\", "/").rsplit("/", 1)[-1]
    filename = "".join(character for character in filename if character >= " " and character != "\x7f")
    filename = get_valid_filename(filename).strip(" .")
    if not filename or filename in {".", ".."}:
        filename = f"attachment-{attachment_id}"
    if not os.path.splitext(filename)[1]:
        extension = {
            "image/jpeg": ".jpg",
            "image/png": ".png",
            "application/pdf": ".pdf",
        }.get(content_type, ".bin")
        filename += extension
    stem, extension = os.path.splitext(filename)
    return f"{stem[:255 - len(extension)]}{extension}"[:255]


def _download_attachment(base_url, token, entity_id, attachment, max_bytes=None):
    attachment_id = attachment.get("id")
    if not attachment_id:
        return None
    try:
        content, content_type = _request(
            base_url,
            f"/v1/entities/{quote(str(entity_id), safe='')}/attachments/{quote(str(attachment_id), safe='')}",
            token,
            max_bytes=min(
                settings.MAX_FILE_SIZE,
                settings.MAX_FILE_SIZE if max_bytes is None else max_bytes,
            ),
            content_types=ATTACHMENT_CONTENT_TYPES,
        )
    except requests.Timeout:
        raise ValueError("HomeBox did not respond in time.") from None
    except requests.RequestException:
        raise ValueError("Could not download a HomeBox attachment.") from None
    filename = _safe_filename(attachment.get("title") or attachment.get("name"), attachment_id, content_type)
    return filename, content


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


def _save_attachments(
    entry, base_url, token, entity_id, attachments, remaining_attachments, remaining_attachment_bytes
):
    if entry.type != "article" or not isinstance(attachments, list):
        return
    if len(attachments) > MAX_ATTACHMENTS_PER_ITEM or len(attachments) > remaining_attachments[0]:
        raise ValueError("HomeBox import exceeds the attachment limit.")
    remaining_attachments[0] -= len(attachments)
    primary = next((item for item in attachments if isinstance(item, dict) and item.get("primary")), None)
    downloaded = []
    for attachment in attachments:
        if not isinstance(attachment, dict):
            continue
        if remaining_attachment_bytes[0] <= 0:
            raise ValueError("HomeBox import exceeds the attachment size limit.")
        payload = _download_attachment(
            base_url, token, entity_id, attachment, remaining_attachment_bytes[0]
        )
        if payload:
            remaining_attachment_bytes[0] -= len(payload[1])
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
    if not _IMPORT_SLOTS.acquire(blocking=False):
        raise ValueError("Too many HomeBox imports are running. Try again shortly.")
    try:
        return _import_inventory(inventory, credentials)
    finally:
        _IMPORT_SLOTS.release()


def _import_inventory(inventory, credentials):
    if not isinstance(credentials, dict):
        raise ValueError("A HomeBox URL and API token are required.")
    base_url = credentials.get("base_url", "")
    token = credentials.get("token", "")
    if not isinstance(base_url, str) or not isinstance(token, str) or not token.strip():
        raise ValueError("A HomeBox URL and API token are required.")
    token = token.strip()
    _REQUEST_BUDGET.bytes_remaining = MAX_IMPORT_RESPONSE_SIZE
    _REQUEST_BUDGET.deadline = time.monotonic() + MAX_IMPORT_DURATION
    try:
        return _run_import_inventory(inventory, base_url, token)
    finally:
        _REQUEST_BUDGET.bytes_remaining = None
        _REQUEST_BUDGET.deadline = None


def _run_import_inventory(inventory, base_url, token):
    roots = _add_missing_items(_get_entity_tree(base_url, token), _get_items(base_url, token))
    created = {"area": 0, "box": 0, "article": 0}
    tag_cache = {}
    created_tags = 0
    processed_count = 0
    remaining_attachments = [MAX_TOTAL_ATTACHMENTS]
    remaining_attachment_bytes = [MAX_TOTAL_ATTACHMENT_BYTES]

    def create_tree(nodes, parent=None, depth=1):
        nonlocal created_tags, processed_count
        if depth > MAX_TREE_DEPTH:
            raise ValueError("HomeBox entity tree exceeded the nesting limit.")
        for node in nodes:
            if not isinstance(node, dict) or not str(node.get("name", "")).strip():
                continue
            processed_count += 1
            if processed_count > MAX_IMPORT_ITEMS:
                raise ValueError("HomeBox import exceeds the item limit.")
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
                    _save_attachments(
                        entry,
                        base_url,
                        token,
                        entity_id,
                        details.get("attachments", []),
                        remaining_attachments,
                        remaining_attachment_bytes,
                    )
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
            create_tree(_children(node), entry, depth + 1)

    with transaction.atomic():
        create_tree(roots)
    return {"created": sum(created.values()), **created, "tags": created_tags}
