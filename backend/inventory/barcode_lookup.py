"""Product catalogs behind the barcode lookup, one adapter per provider.

An adapter takes the scanned barcode and returns the product as a dict with the keys
``name``, ``brand``, ``description``, ``image`` and ``source``, or ``None`` when the catalog
doesn't know it. It raises ``CatalogUnavailable`` when the catalog can't be reached or
answers something unexpected.
"""

from urllib.parse import quote

import requests

from .barcodes import BarcodeKind, isbn_is_valid, normalize

USER_AGENT = "OpenInvento/1.0 (barcode lookup)"
TIMEOUT_SECONDS = 8

# Open Food Facts, Open Products Facts, Open Beauty Facts and Open Pet Food Facts share one API.
# The product's product_type tells which of the databases has it.
OPEN_FACTS_SOURCES = {
    "food": "Open Food Facts",
    "product": "Open Products Facts",
    "beauty": "Open Beauty Facts",
    "petfood": "Open Pet Food Facts",
}


class CatalogUnavailable(Exception):
    def __init__(self, catalog):
        super().__init__(f"{catalog} could not be reached.")
        self.catalog = catalog


def lookup_open_food_facts(barcode):
    catalog = "Open Food Facts"
    try:
        response = requests.get(
            f"https://world.openfoodfacts.org/api/v2/product/{quote(barcode, safe='')}.json",
            # Without product_type=all, a product from another database answers 404.
            params={"product_type": "all"},
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT_SECONDS,
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as error:
        raise CatalogUnavailable(catalog) from error
    product = payload.get("product") or {}
    if payload.get("status") != 1 or not product:
        return None
    return {
        "name": product.get("product_name") or product.get("product_name_en") or "",
        "brand": product.get("brands") or "",
        "description": product.get("generic_name") or product.get("quantity") or "",
        "image": product.get("image_front_url") or product.get("image_url"),
        "source": OPEN_FACTS_SOURCES.get(product.get("product_type"), catalog)
        if isinstance(product.get("product_type"), str)
        else catalog,
    }


def _names(items):
    if items is None:
        return []
    if not isinstance(items, list):
        raise TypeError("Unexpected collection from Open Library.")
    names = []
    for item in items:
        if not isinstance(item, dict):
            raise TypeError("Unexpected entry from Open Library.")
        name = item.get("name")
        if name is not None:
            if not isinstance(name, str):
                raise TypeError("Unexpected name from Open Library.")
            if name:
                names.append(name)
    return names


def lookup_open_library(barcode):
    catalog = "Open Library"
    isbn = normalize(BarcodeKind.ISBN, barcode)
    if not isbn_is_valid(isbn):
        return None
    bibkey = f"ISBN:{isbn}"
    try:
        response = requests.get(
            "https://openlibrary.org/api/books",
            params={"bibkeys": bibkey, "jscmd": "data", "format": "json"},
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise TypeError("Unexpected answer from Open Library.")
    except (requests.RequestException, ValueError, TypeError) as error:
        raise CatalogUnavailable(catalog) from error
    # Open Library answers 200 with an empty object when it doesn't know the ISBN.
    book = payload.get(bibkey)
    if not isinstance(book, dict) or not book.get("title"):
        return None
    try:
        title = str(book["title"])
        if book.get("subtitle"):
            title = f"{title}: {book['subtitle']}"
        authors = _names(book.get("authors"))
        publishers = _names(book.get("publishers"))
        details = publishers
        if book.get("publish_date"):
            details.append(str(book["publish_date"]))
        if book.get("number_of_pages") is not None:
            details.append(f"{book['number_of_pages']} pages")
        covers = book.get("cover") if isinstance(book.get("cover"), dict) else {}
    except (TypeError, ValueError) as error:
        raise CatalogUnavailable(catalog) from error
    return {
        "name": title,
        "brand": ", ".join(authors),
        "description": ", ".join(details),
        "image": covers.get("large") or covers.get("medium") or covers.get("small"),
        "source": catalog,
    }


# Keyed by the provider in the catalog of third_party_providers.
ADAPTERS = {
    "openfoodfacts": lookup_open_food_facts,
    "openlibrary": lookup_open_library,
}
