"""Fill a running OpenInvento instance with sample data, for manual tests and screenshots.

The script is a client of the API. It needs a reachable instance and an API key
(Settings > API keys), and it works against any instance, local or in a container:

    OPENINVENTO_API_KEY=... python scripts/seed_test_data.py --base-url http://localhost:8000

It creates areas, shelves, boxes (also a box in a box), articles (also an article in an article),
images, an attachment, barcodes, category field values, a date that triggers a reminder, an article
below its minimum quantity, a long description and names with non-ASCII characters. A second run
creates nothing twice: an entry counts as present when the same parent holds an entry of the same
type and name. Use --bulk N to add N extra articles for lists and paging.

Do not run it against an instance with real data. The sample entries are ordinary entries.
"""
import argparse
import datetime
import os
import struct
import sys
import time
import zlib
from urllib.parse import urlsplit

import requests

DEFAULT_URL = "http://localhost:8000"
TIMEOUT = (5, 60)  # connect and read, in seconds
MAX_RETRIES = 6


class SeedError(Exception):
    """A problem that the user can fix; main() prints it without a traceback."""


def normalize_base_url(url):
    """Return the base URL without a trailing slash. IPv6 addresses keep their square brackets."""
    parts = urlsplit((url or "").strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"The URL must start with http:// or https:// and name a host: {url!r}")
    return f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}"


def build_png(width, height, color):
    """Return a PNG with a vertical gradient of the given RGB color. Uses the standard library only."""
    red, green, blue = color
    rows = []
    for y in range(height):
        shade = y * 70 // height
        pixel = bytes((max(red - shade, 0), max(green - shade, 0), max(blue - shade, 0)))
        rows.append(b"\x00" + pixel * width)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b"")


def color_for(name):
    value = zlib.crc32(name.encode("utf-8"))
    return (80 + (value & 0x7F), 80 + ((value >> 7) & 0x7F), 80 + ((value >> 14) & 0x7F))


class Client:
    """A small API client. It retries when the instance answers 429 (too many requests)."""

    def __init__(self, base_url, api_key):
        self.base_url = normalize_base_url(base_url)
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Api-Key {api_key}"
        self.session.headers["Accept"] = "application/json"

    def request(self, method, path, **kwargs):
        for attempt in range(MAX_RETRIES):
            try:
                response = self.session.request(method, f"{self.base_url}{path}", timeout=TIMEOUT, **kwargs)
            except requests.RequestException as error:
                raise SeedError(f"Could not reach {self.base_url}: {type(error).__name__}.") from None
            if response.status_code == 429 and attempt < MAX_RETRIES - 1:
                time.sleep(min(float(response.headers.get("Retry-After", 5) or 5), 60))
                continue
            break
        if response.status_code in (401, 403):
            raise SeedError(
                f"The API key was not accepted (HTTP {response.status_code}). "
                "Create a key under Settings > API keys and pass it with --api-key or OPENINVENTO_API_KEY."
            )
        if response.status_code >= 400:
            raise SeedError(f"{method} {path} failed with HTTP {response.status_code}: {self.describe(response)}")
        return response

    @staticmethod
    def describe(response):
        try:
            data = response.json()
        except ValueError:
            return response.text[:200]
        if isinstance(data, dict) and data.get("code"):
            return f"{data['code']}: {data.get('detail', '')}".strip()
        return str(data)[:300]

    def get(self, path, **params):
        return self.request("GET", path, params=params).json()

    def post(self, path, payload):
        return self.request("POST", path, json=payload).json()

    def upload(self, method, path, field, name, content, content_type, params=None):
        return self.request(method, path, params=params, files={field: (name, content, content_type)}).json()


def today_plus(days):
    return (datetime.date.today() + datetime.timedelta(days=days)).isoformat()


def notify(value):
    """A date value with a reminder."""
    return {"value": value, "notify_on_date": True}


def node(type_, name, children=(), **attributes):
    return {"type": type_, "name": name, "children": list(children), **attributes}


def article(name, quantity=1, category=None, fields=None, barcodes=None, image=True, **attributes):
    return node(
        "article", name, quantity=quantity, category=category, fields=fields or {}, barcodes=barcodes or [], image=image,
        **attributes,
    )


LONG_DESCRIPTION = (
    "Business laptop with a 14 inch display. Bought together with a docking station, a second charger and a "
    "carrying sleeve. The warranty can be extended once. Keep the invoice and the manual with the device. "
    "The serial number is on the underside and on the box. The battery was replaced once, the receipt of the "
    "service is attached. Use this long text to see how lists, cards and the detail page cut and wrap long "
    "descriptions. " * 2
)[:740]


def structure():
    """The sample data. The dates are relative to today, so reminders always lie ahead or behind."""
    return [
        node("area", "Kitchen", description="Cooking, baking and everything for the table", children=[
            node("shelf", "Spice rack", children=[
                article("Smoked paprika", 3, "food", {"expiration_date": today_plus(120), "manufacturer": "Gewürzmühle"}),
                article("Sea salt", 1, "food", {"expiration_date": today_plus(700)}),
                article("Vanilla extract", 2, "food", {"expiration_date": notify(today_plus(10))}, stock_tracking=True),
            ]),
            node("box", "Pantry box", children=[
                article("Cola 0.33 l", 12, "food", {"expiration_date": today_plus(200)}, barcodes=[{"kind": "ean", "value": "5449000000996"}]),
                article("Penne 500 g", 6, "food", {"expiration_date": today_plus(400), "stock_level": "high"}),
                node("box", "Baking supplies", children=[
                    article("Flour", 2, "food", {"expiration_date": today_plus(90)}),
                    article("Baking powder", 4, "food", {"expiration_date": notify(today_plus(-10))}, image=False),
                ]),
            ]),
            article("Matilda (Roald Dahl)", 1, "books", {"author": "Roald Dahl", "pages": 240, "read_status": True},
                    barcodes=[{"kind": "isbn", "value": "9780140328721"}]),
        ]),
        node("area", "Garage", description="Tools, bikes and garden supplies", children=[
            node("shelf", "Tool wall", children=[
                article("Cordless drill", 1, "electronics", {
                    "serial_number": "DRL-2041-77", "purchase_date": today_plus(-400), "warranty_months": 24, "has_insurance": True,
                }, children=[
                    article("Battery pack 18 V", 2, image=False, barcodes=[{"kind": "other", "value": "BAT-18V-0001"}]),
                    article("Drill bit set", 1),
                ]),
            ]),
            node("box", "Screws box", children=[
                article("Wood screws 4x40", 120, None, {"minimum_quantity": 50}, stock_tracking=True),
                article("Wall plugs 8 mm", 8, None, {"minimum_quantity": 25}, stock_tracking=True),
                article("Duct tape", 3, image=False),
            ]),
            article("Bicycle pump", 1, image=False, icon="Wrench"),
        ]),
        node("area", "Büro / Oficina / Bureau", description="Work desk and bookshelf", children=[
            node("box", "Desk drawer", children=[
                article("Printer paper A4", 2, None, {"minimum_quantity": 5}, stock_tracking=True),
                article("Stapler", 1),
                article("Highlighter", 4, barcodes=[{"kind": "ean", "value": "4006381333931"}]),
                article("Sticky notes", 9, image=False),
            ]),
            node("shelf", "Bookshelf", children=[
                article("Clean Code", 1, "books", {"author": "Robert C. Martin", "pages": 464, "read_status": True}),
                article("Die Verwandlung", 1, "books", {"author": "Franz Kafka", "pages": 96, "read_status": False}),
                article("L’Étranger", 1, "books", {"author": "Albert Camus", "pages": 159, "read_status": False}, image=False),
            ]),
            article("Laptop 14 inch", 1, "electronics", {
                "serial_number": "SN-4711-ÄÖ", "purchase_date": today_plus(-200), "warranty_months": 36, "has_insurance": False,
            }, description=LONG_DESCRIPTION, attachments=[("manual.txt", b"Quick start\n1. Charge the battery.\n2. Press the power button.\n", "text/plain")]),
        ]),
        node("area", "Keller / Sótano", description="Basement storage", children=[
            node("shelf", "Wine rack", children=[
                article("Riesling 2019", 6, "food", {"manufacturer": "Weingut Müller"}),
            ]),
            node("box", "Winter clothes", children=[
                article("Wool sweater", 2, "clothing", {"brand": "Nordlicht", "size": "M"}),
                article("Rain jacket", 1, "clothing", {"brand": "Stormy", "size": "L"}),
                article("Gloves", 3, "clothing", {"size": "S"}, image=False),
            ]),
            node("box", "First-aid kit", children=[
                article("Ibuprofen 400 mg", 1, "medicine", {"expiry": notify(today_plus(20)), "prescription_required": False}),
                article("Bandages", 12, "medicine", {"expiry": today_plus(600)}, image=False),
            ]),
        ]),
        article("Umbrella", 1),
        article("Spare keys", 3, image=False, icon="Package"),
    ]


class Seeder:
    def __init__(self, client, inventory_uuid, log=print):
        self.client = client
        self.inventory = inventory_uuid
        self.log = log
        self.created = 0
        self.skipped = 0
        self.warnings = []
        self.existing = {}
        self.categories = {}
        self.fields = {}

    def load(self):
        for entry in self.client.get("/api/entries/", inventory=self.inventory):
            self.existing[(entry["parent"], entry["type"], entry["name"])] = entry["uuid"]
        for category in self.client.get("/api/article-categories/", inventory=self.inventory):
            self.categories[category["name"].lower()] = category["uuid"]
            for field in category.get("category_fields", []):
                self.fields.setdefault((category["name"].lower(), field["key"]), field["uuid"])
        for field in self.client.get("/api/category-fields/", inventory=self.inventory):
            if not field["category"]:
                self.fields.setdefault((None, field["key"]), field["uuid"])

    def field_values(self, category, wanted):
        values = []
        for key, value in wanted.items():
            field = self.fields.get((category, key)) or self.fields.get((None, key))
            if field is None:
                self.warnings.append(f"The field {key!r} does not exist in this inventory. Its value was left out.")
                continue
            item = value if isinstance(value, dict) else {"value": value}
            values.append({"field": field, **item})
        return values

    def create(self, item, parent):
        key = (parent, item["type"], item["name"])
        if key in self.existing:
            self.skipped += 1
            return self.existing[key], False
        payload = {"inventory": self.inventory, "type": item["type"], "name": item["name"], "parent": parent}
        for name in ("description", "quantity", "stock_tracking", "icon"):
            if item.get(name) is not None:
                payload[name] = item[name]
        category = (item.get("category") or "").lower() or None
        if category and category in self.categories:
            payload["category"] = self.categories[category]
        elif category:
            self.warnings.append(f"The category {category!r} does not exist in this inventory. {item['name']!r} has none.")
        if item.get("fields"):
            payload["field_values_input"] = self.field_values(category, item["fields"])
        if item.get("barcodes"):
            payload["barcodes_input"] = item["barcodes"]
        entry = self.client.post("/api/entries/", payload)
        self.existing[key] = entry["uuid"]
        self.created += 1
        if item.get("image"):
            name = f"{entry['uuid']}.png"
            self.client.upload("PATCH", f"/api/entries/{entry['uuid']}/", "image", name, build_png(400, 300, color_for(item["name"])), "image/png")
        for file_name, content, content_type in item.get("attachments", []):
            self.client.upload("POST", "/api/article-attachments/", "file", file_name, content, content_type, params={"entry": entry["uuid"]})
        return entry["uuid"], True

    def seed(self, items, parent=None, containers=None):
        for item in items:
            uuid_, _ = self.create(item, parent)
            if item["type"] in ("area", "shelf", "box") and containers is not None:
                containers.append(uuid_)
            self.seed(item["children"], uuid_, containers)

    def bulk(self, count, containers):
        categories = [None, "food", "books", "electronics", "clothing", "medicine"]
        for number in range(1, count + 1):
            parent = containers[(number - 1) % len(containers)] if containers else None
            category = categories[number % len(categories)]
            self.create(article(f"Bulk article {number:03d}", 1 + number % 17, category, image=False), parent)


def pick_inventory(client, wanted):
    inventories = client.get("/api/inventories/")
    if wanted:
        for inventory in inventories:
            if str(inventory["uuid"]) == wanted:
                return inventory
        raise SeedError(f"The inventory {wanted} does not exist or is not accessible with this API key.")
    if len(inventories) == 1:
        return inventories[0]
    if not inventories:
        raise SeedError("This API key has no inventory. Create one in the app first.")
    names = ", ".join(f"{inventory['name']} ({inventory['uuid']})" for inventory in inventories)
    raise SeedError(f"Several inventories are available. Pass one with --inventory: {names}")


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Fill a running OpenInvento instance with sample data through the API.")
    parser.add_argument("--base-url", default=os.environ.get("OPENINVENTO_URL", DEFAULT_URL), help=f"address of the instance (default {DEFAULT_URL}). IPv6: http://[::1]:8000")
    parser.add_argument("--api-key", default=os.environ.get("OPENINVENTO_API_KEY", ""), help="API key (or the environment variable OPENINVENTO_API_KEY)")
    parser.add_argument("--inventory", default="", help="UUID of the inventory (default: the only one of the key)")
    parser.add_argument("--bulk", type=int, default=0, metavar="N", help="add N extra articles")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if not args.api_key:
            raise SeedError("An API key is required. Pass --api-key or set OPENINVENTO_API_KEY (Settings > API keys).")
        if args.bulk < 0:
            raise SeedError("--bulk must not be negative.")
        client = Client(normalize_base_url(args.base_url), args.api_key)
        inventory = pick_inventory(client, args.inventory.strip().lower())
        print(f"Seeding {inventory['name']!r} ({inventory['uuid']}) at {client.base_url}")
        seeder = Seeder(client, str(inventory["uuid"]))
        seeder.load()
        containers = []
        seeder.seed(structure(), containers=containers)
        if args.bulk:
            seeder.bulk(args.bulk, containers)
    except (SeedError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    for warning in sorted(set(seeder.warnings)):
        print(f"Warning: {warning}", file=sys.stderr)
    print(f"Done: {seeder.created} created, {seeder.skipped} skipped (already there).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
