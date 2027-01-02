"""Small shared helpers used by the source specific import adapters."""

import json
import ipaddress
import threading
import time
from contextlib import contextmanager
from urllib.parse import urlsplit

import requests
from django.utils.text import slugify

from .homebox import _DNS_PINS, _PinnedHTTPAdapter, _resolve_destination

MAX_ITEMS = 10000
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_IMPORT_BYTES = 128 * 1024 * 1024
MAX_IMPORT_SECONDS = 600
MAX_REQUEST_SECONDS = 90
UPSTREAM_UNAVAILABLE = "Could not retrieve source data. Check the URL, credentials and response format."
PUBLIC_HTTPS_REQUIRED = "Grocy and Snipe-IT imports require an HTTPS URL on a public address."
_BUDGET = threading.local()


@contextmanager
def request_budget():
    """Bound aggregate bytes and duration across every API call in one import."""
    _BUDGET.bytes_remaining = MAX_IMPORT_BYTES
    _BUDGET.deadline = time.monotonic() + MAX_IMPORT_SECONDS
    try:
        yield
    finally:
        _BUDGET.bytes_remaining = None
        _BUDGET.deadline = None


def get_json(url, headers, params=None):
    response = None
    session = requests.Session()
    session.trust_env = False
    try:
        parsed = urlsplit(url)
        if (parsed.scheme not in {"http", "https"} or not parsed.netloc or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment or "%" in parsed.hostname):
            raise ValueError
        pinned_addresses = _resolve_destination(url)
        # These importers must never contact an OpenInvento host, container, LAN device,
        # loopback service, or link-local metadata endpoint. HomeBox permits local targets
        # for its established self-hosted workflow, so apply this additional rule here.
        if parsed.scheme != "https" or not all(ipaddress.ip_address(address).is_global for address in pinned_addresses):
            raise ValueError(PUBLIC_HTTPS_REQUIRED)
        session.mount("http://", _PinnedHTTPAdapter())
        session.mount("https://", _PinnedHTTPAdapter())
        _DNS_PINS.hosts = {parsed.hostname: pinned_addresses}
        remaining = getattr(_BUDGET, "bytes_remaining", None)
        if remaining is None:
            remaining = MAX_IMPORT_BYTES
        import_deadline = getattr(_BUDGET, "deadline", None)
        if import_deadline is None:
            import_deadline = time.monotonic() + MAX_IMPORT_SECONDS
        deadline = min(time.monotonic() + MAX_REQUEST_SECONDS, import_deadline)
        remaining_time = deadline - time.monotonic()
        if remaining <= 0 or remaining_time <= 0:
            raise ValueError
        response = session.get(url, headers=headers, params=params, timeout=(min(5, remaining_time), min(30, remaining_time)),
                               allow_redirects=False, stream=True)
        if response.status_code != 200:
            raise ValueError
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if not (content_type == "application/json" or
                (content_type.startswith("application/") and content_type.endswith("+json"))):
            raise ValueError
        response_length = response.headers.get("Content-Length")
        if response_length is not None and (not response_length.isdecimal() or int(response_length) > min(MAX_RESPONSE_BYTES, remaining)):
            raise ValueError
        body = bytearray()
        for chunk in response.iter_content(chunk_size=64 * 1024):
            if time.monotonic() > deadline:
                raise ValueError
            if chunk:
                body.extend(chunk)
                if len(body) > min(MAX_RESPONSE_BYTES, remaining):
                    raise ValueError
        _BUDGET.bytes_remaining = remaining - len(body)
        return json.loads(body)
    except (requests.RequestException, json.JSONDecodeError, UnicodeDecodeError, ValueError, RecursionError, OverflowError) as exc:
        message = str(exc) if str(exc) in {UPSTREAM_UNAVAILABLE, PUBLIC_HTTPS_REQUIRED} else UPSTREAM_UNAVAILABLE
        raise ValueError(message) from exc
    finally:
        _DNS_PINS.hosts = {}
        if response is not None:
            response.close()
        session.close()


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
