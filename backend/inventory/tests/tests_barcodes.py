import csv
import importlib
import io
import json
import zipfile
from unittest.mock import Mock, patch

from django.apps import apps
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from account_auth.models import CustomUser
from test_support import CREDENTIAL
from third_party_providers.models import ThirdPartyProvider

from ..barcodes import (
	BarcodeKind,
	detect_kind,
	gtin_is_valid,
	isbn_is_valid,
	normalize,
	pzn_is_valid,
)
from ..category_defaults import ensure_default_categories
from ..export_utils import generate_inventory_csv_export
from ..models import (
	ArticleCategory,
	ArticleFieldValue,
	Barcode,
	CategoryField,
	Inventory,
	InventoryEntry,
)

move_barcode_fields = importlib.import_module("inventory.migrations.0019_move_barcode_fields").move_barcode_fields


class CheckDigitTests(SimpleTestCase):
	def test_gtin(self):
		for value in ("4006381333931", "036000291452", "96385074", "10614141000415"):
			with self.subTest(value=value):
				self.assertTrue(gtin_is_valid(value))
		for value in ("4006381333932", "400638133393", "abc", ""):
			with self.subTest(value=value):
				self.assertFalse(gtin_is_valid(value))

	def test_isbn(self):
		for value in ("9780306406157", "0306406152", "080442957X"):
			with self.subTest(value=value):
				self.assertTrue(isbn_is_valid(value))
		# 4006381333931 is a valid EAN, but not an ISBN.
		for value in ("9780306406158", "0306406153", "4006381333931"):
			with self.subTest(value=value):
				self.assertFalse(isbn_is_valid(value))

	def test_pzn(self):
		for value in ("08585997", "4908802"):
			with self.subTest(value=value):
				self.assertTrue(pzn_is_valid(value))
		for value in ("08585998", "123"):
			with self.subTest(value=value):
				self.assertFalse(pzn_is_valid(value))

	def test_normalize_drops_separators_and_the_pzn_prefix(self):
		self.assertEqual(normalize(BarcodeKind.ISBN, "978-0-306-40615-7"), "9780306406157")
		self.assertEqual(normalize(BarcodeKind.ISBN, "080442957x"), "080442957X")
		self.assertEqual(normalize(BarcodeKind.PZN, "-08585997"), "08585997")
		self.assertEqual(normalize(BarcodeKind.PZN, "PZN-08585997"), "08585997")
		self.assertEqual(normalize(BarcodeKind.OTHER, "  A-1 b "), "A-1 b")

	def test_detect_kind(self):
		self.assertEqual(detect_kind("978-0-306-40615-7"), BarcodeKind.ISBN)
		self.assertEqual(detect_kind("0306406152"), BarcodeKind.ISBN)
		self.assertEqual(detect_kind("4006381333931"), BarcodeKind.EAN)
		self.assertEqual(detect_kind("96385074"), BarcodeKind.EAN)
		self.assertEqual(detect_kind("SN-1234"), BarcodeKind.OTHER)


class BarcodeApiTests(TestCase):
	def setUp(self):
		self.user = CustomUser.objects.create_user(username="owner", password=CREDENTIAL)
		self.inventory = Inventory.objects.create(name="Home")
		self.inventory.users.add(self.user)
		self.client = APIClient()
		self.client.force_login(self.user)

	def create_article(self, barcodes, **extra):
		return self.client.post(
			"/api/entries/",
			{"type": "article", "name": "Tea", "inventory": str(self.inventory.uuid), "barcodes_input": barcodes, **extra},
			format="json",
		)

	def test_barcodes_are_saved_with_detected_types(self):
		response = self.create_article([
			{"value": "4006381333931"},
			{"value": "978-0-306-40615-7"},
			{"kind": "pzn", "value": "-08585997"},
			{"kind": "other", "value": "Shop 42"},
		])

		self.assertEqual(response.status_code, 201, response.data)
		self.assertEqual(response.data["barcodes"], [
			{"kind": "ean", "value": "4006381333931"},
			{"kind": "isbn", "value": "9780306406157"},
			{"kind": "pzn", "value": "08585997"},
			{"kind": "other", "value": "Shop 42"},
		])

	def test_wrong_check_digit_is_rejected(self):
		for barcodes in ([{"value": "4006381333932"}], [{"kind": "pzn", "value": "08585998"}]):
			with self.subTest(barcodes=barcodes):
				response = self.create_article(barcodes)

				self.assertEqual(response.status_code, 400)
				self.assertIn("Other", str(response.data["barcodes_input"]))

	def test_duplicates_and_unknown_types_are_rejected(self):
		self.assertEqual(self.create_article([{"value": "4006381333931"}, {"value": "4006 3813 33931"}]).status_code, 400)
		self.assertEqual(self.create_article([{"kind": "upc", "value": "036000291452"}]).status_code, 400)
		self.assertEqual(self.create_article({"value": "4006381333931"}).status_code, 400)

	def test_update_replaces_the_list_and_leaves_it_alone_without_input(self):
		entry_id = self.create_article([{"value": "4006381333931"}]).data["uuid"]

		renamed = self.client.patch(f"/api/entries/{entry_id}/", {"name": "Green tea"}, format="json")
		self.assertEqual(renamed.data["barcodes"], [{"kind": "ean", "value": "4006381333931"}])

		replaced = self.client.patch(f"/api/entries/{entry_id}/", {"barcodes_input": [{"value": "96385074"}]}, format="json")
		self.assertEqual(replaced.data["barcodes"], [{"kind": "ean", "value": "96385074"}])

		cleared = self.client.patch(f"/api/entries/{entry_id}/", {"barcodes_input": []}, format="json")
		self.assertEqual(cleared.data["barcodes"], [])

	def test_multipart_form_sends_the_list_as_json(self):
		entry_id = self.create_article([]).data["uuid"]

		response = self.client.patch(
			f"/api/entries/{entry_id}/",
			{"barcodes_input": json.dumps([{"value": "4006381333931"}])},
			format="multipart",
		)

		self.assertEqual(response.status_code, 200, response.data)
		self.assertEqual(response.data["barcodes"], [{"kind": "ean", "value": "4006381333931"}])

	def test_any_entry_type_can_have_barcodes(self):
		area = InventoryEntry.objects.create(inventory=self.inventory, type="area", name="Study")

		response = self.client.post(
			"/api/entries/",
			{"type": "box", "name": "Crate", "inventory": str(self.inventory.uuid), "parent": str(area.uuid),
			 "barcodes_input": [{"value": "4006381333931"}]},
			format="json",
		)

		self.assertEqual(response.status_code, 201, response.data)
		self.assertEqual(response.data["barcodes"], [{"kind": "ean", "value": "4006381333931"}])

	def test_the_same_barcode_can_be_on_several_entries(self):
		self.assertEqual(self.create_article([{"value": "4006381333931"}]).status_code, 201)
		self.assertEqual(self.create_article([{"value": "4006381333931"}]).status_code, 201)

	def test_csv_export_contains_the_barcodes(self):
		self.create_article([{"value": "4006381333931"}])

		with zipfile.ZipFile(generate_inventory_csv_export(self.inventory)) as archive:
			rows = list(csv.DictReader(io.StringIO(archive.read("entries.csv").decode("utf-8-sig"))))

		self.assertEqual(json.loads(rows[0]["barcodes"]), [{"kind": "ean", "value": "4006381333931"}])


class MoveBarcodeFieldsTests(TestCase):
	def setUp(self):
		self.inventory = Inventory.objects.create(name="Home")
		self.article = InventoryEntry.objects.create(inventory=self.inventory, type="article", name="Thing")

	def old_field(self, category_name, key):
		category = ArticleCategory.objects.get(inventory=self.inventory, name=category_name)
		return CategoryField.objects.create(inventory=self.inventory, category=category, key=key, label=key, field_type="barcode")

	def set_value(self, field, value, entry=None):
		entry = entry or InventoryEntry.objects.create(inventory=self.inventory, type="article", name=f"Article {value!r}")
		ArticleFieldValue.objects.create(entry=entry, field=field, value=value)
		return entry

	def test_values_move_into_the_table_and_the_fields_are_removed(self):
		food = self.set_value(self.old_field("food", "barcode"), "4006381333931")
		book = self.set_value(self.old_field("books", "isbn"), "978-0-306-40615-7")
		medicine = self.set_value(self.old_field("medicine", "pzn_barcode"), "-08585997")
		number = self.set_value(CategoryField.objects.get(inventory=self.inventory, key="barcode"), 96385074)

		move_barcode_fields(apps, None)

		self.assertEqual(
			{(barcode.entry_id, barcode.kind, barcode.value) for barcode in Barcode.objects.all()},
			{
				(food.pk, "ean", "4006381333931"),
				(book.pk, "isbn", "9780306406157"),
				(medicine.pk, "pzn", "08585997"),
				(number.pk, "ean", "96385074"),
			},
		)
		self.assertFalse(CategoryField.objects.filter(key__in=("barcode", "isbn", "pzn_barcode")).exists())

	def test_invalid_values_move_as_other_and_empty_ones_are_skipped(self):
		field = self.old_field("food", "barcode")
		invalid = self.set_value(field, "12345")
		self.set_value(field, "")
		self.set_value(field, None)

		move_barcode_fields(apps, None)

		self.assertEqual(list(Barcode.objects.values_list("entry_id", "kind", "value")), [(invalid.pk, "other", "12345")])

	def test_a_valid_value_of_another_type_keeps_that_type(self):
		entry = self.set_value(self.old_field("food", "barcode"), "9780306406157")

		move_barcode_fields(apps, None)

		self.assertEqual(list(Barcode.objects.values_list("entry_id", "kind")), [(entry.pk, "ean")])

	def test_other_fields_stay(self):
		custom = CategoryField.objects.create(inventory=self.inventory, key="barcode", label="Barcode", field_type="barcode")
		serial = CategoryField.objects.get(inventory=self.inventory, key="serial_number")

		move_barcode_fields(apps, None)

		self.assertTrue(CategoryField.objects.filter(pk__in=(custom.pk, serial.pk)).count() == 2)

	def test_default_categories_no_longer_add_the_fields(self):
		ensure_default_categories(self.inventory)

		self.assertFalse(CategoryField.objects.filter(inventory=self.inventory, key__in=("barcode", "isbn", "pzn_barcode")).exists())


class BarcodeLookupTests(TestCase):
	def setUp(self):
		self.user = CustomUser.objects.create_user(username="scanner", password=CREDENTIAL)
		self.home = Inventory.objects.create(name="Home")
		self.office = Inventory.objects.create(name="Office")
		self.foreign = Inventory.objects.create(name="Foreign")
		self.home.users.add(self.user)
		self.office.users.add(self.user)
		self.client = APIClient()
		self.client.force_login(self.user)

	def test_product_lookup_uses_a_timed_http_request(self):
		provider = ThirdPartyProvider.objects.create(
			inventory=self.home,
			provider="openfoodfacts",
			type="barcode_lookup",
			name="Open Food Facts",
			encrypted_api_key="",
		)
		upstream = Mock(status_code=200)
		upstream.json.return_value = {"status": 1, "product": {"product_name": "Tea"}}

		with patch("inventory.views.requests.get", return_value=upstream) as get:
			response = self.client.post(
				"/api/barcodes/lookup/",
				{
					"barcode": "A/1",
					"inventory": str(self.home.uuid),
					"provider": str(provider.uuid),
				},
				format="json",
			)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["name"], "Tea")
		self.assertEqual(get.call_args.kwargs["timeout"], 8)
		self.assertIn("A%2F1.json", get.call_args.args[0])

	def lookup_product(self, product):
		provider, _ = ThirdPartyProvider.objects.get_or_create(
			inventory=self.home,
			provider="openfoodfacts",
			type="barcode_lookup",
			defaults={"name": "Open Food Facts", "encrypted_api_key": ""},
		)
		upstream = Mock(status_code=200)
		upstream.json.return_value = {"status": 1, "product": product}
		data = {"barcode": "8714789929415", "inventory": str(self.home.uuid), "provider": str(provider.uuid)}

		with patch("inventory.views.requests.get", return_value=upstream) as get:
			response = self.client.post("/api/barcodes/lookup/", data, format="json")

		return response, get

	def test_product_lookup_searches_all_open_facts_databases(self):
		# Without product_type=all, products from Open Products Facts or Open Beauty Facts answer 404.
		response, get = self.lookup_product({"product_name": "Bathroom cleaner"})

		self.assertEqual(response.status_code, 200)
		self.assertEqual(get.call_args.kwargs["params"], {"product_type": "all"})

	def test_product_lookup_names_the_database_that_has_the_product(self):
		sources = {
			"food": "Open Food Facts",
			"product": "Open Products Facts",
			"beauty": "Open Beauty Facts",
			"petfood": "Open Pet Food Facts",
			"": "Open Food Facts",
			"unknown": "Open Food Facts",
		}
		for product_type, source in sources.items():
			with self.subTest(product_type=product_type):
				response, _ = self.lookup_product({"product_name": "Item", "product_type": product_type})

				self.assertEqual(response.status_code, 200)
				self.assertEqual(response.data["source"], source)

	def test_product_lookup_without_product_type_keeps_food_as_source(self):
		response, _ = self.lookup_product({"product_name": "Item"})

		self.assertEqual(response.data["source"], "Open Food Facts")

	def article(self, inventory, name, *barcodes, identifier=""):
		entry = InventoryEntry.objects.create(inventory=inventory, type="article", name=name, identifier=identifier)
		for kind, value in barcodes:
			Barcode.objects.create(entry=entry, kind=kind, value=value)
		return entry

	def lookup(self, code, **data):
		return self.client.post("/api/codes/lookup/", {"identifier": code, **data}, format="json")

	def names(self, response):
		return [(match["name"], match["matched_by"]) for match in response.data["matches"]]

	def test_barcode_finds_all_entries_with_the_given_inventory_first(self):
		self.article(self.home, "Tea at home", ("ean", "4006381333931"))
		self.article(self.office, "Tea at the office", ("ean", "4006381333931"))
		self.article(self.foreign, "Foreign tea", ("ean", "4006381333931"))

		response = self.lookup("4006381333931", inventory=str(self.office.uuid))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(self.names(response), [("Tea at the office", "barcode"), ("Tea at home", "barcode")])
		self.assertEqual(response.data["matches"][0]["inventory"]["uuid"], str(self.office.uuid))

	def test_identifier_wins_and_comes_back_alone(self):
		self.article(self.home, "By identifier", identifier="4006381333931")
		self.article(self.home, "By barcode", ("ean", "4006381333931"))

		self.assertEqual(self.names(self.lookup("4006381333931")), [("By identifier", "identifier")])

	def test_scanned_forms_are_normalized(self):
		self.article(self.home, "Pills", ("pzn", "08585997"))
		self.article(self.home, "Book", ("isbn", "9780306406157"))

		# A PZN barcode (Code 39) starts with "-"; ISBNs are often typed with hyphens.
		self.assertEqual(self.names(self.lookup("-08585997")), [("Pills", "barcode")])
		self.assertEqual(self.names(self.lookup("978-0-306-40615-7")), [("Book", "barcode")])

	def test_entry_with_a_matching_barcode_twice_is_listed_once(self):
		self.article(self.home, "Pills", ("pzn", "08585997"), ("other", "-08585997"))

		self.assertEqual(self.names(self.lookup("-08585997")), [("Pills", "barcode")])

	def test_scan_url_never_searches_barcodes(self):
		self.article(self.home, "Tea", ("ean", "4006381333931"))

		response = self.lookup("4006381333931", inventory_identifier=self.home.identifier)

		self.assertEqual(response.status_code, 404)

	def test_foreign_and_unknown_codes_get_the_same_404(self):
		self.article(self.foreign, "Foreign tea", ("ean", "4006381333931"))

		foreign = self.lookup("4006381333931")
		unknown = self.lookup("96385074")

		self.assertEqual(foreign.status_code, 404)
		self.assertEqual(foreign.data, unknown.data)

	def test_invalid_inventory_uuid_is_ignored(self):
		self.article(self.home, "Tea", ("ean", "4006381333931"))

		response = self.lookup("4006381333931", inventory="not-a-uuid")

		self.assertEqual(self.names(response), [("Tea", "barcode")])
