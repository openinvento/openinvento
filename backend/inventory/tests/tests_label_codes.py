import re
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib import admin
from django.contrib.admin.utils import get_deleted_objects
from django.test import RequestFactory, TestCase, override_settings
from reportlab.graphics.barcode import createBarcodeDrawing
from reportlab.graphics.barcode.qr import QrCodeWidget
from rest_framework.test import APIClient

from account_auth.models import CustomUser, InstanceSettings
from test_support import CREDENTIAL

from ..code_utils import qr_code_value
from ..label_codes import (
	check_character,
	format_label_code,
	generate_label_code,
	get_or_create_label,
	is_valid_label_code,
	normalize_label_code,
)
from ..labels import qr_matrix
from ..models import CODE_CHARACTERS, Inventory, InventoryEntry, Label


class LabelCodeFormatTests(TestCase):
	def test_example_from_the_issue_is_valid(self):
		self.assertEqual(check_character("G65JJKS"), "J")
		self.assertTrue(is_valid_label_code("G65JJKSJ"))

	def test_generated_codes_are_valid(self):
		for _ in range(200):
			code = generate_label_code()
			self.assertEqual(len(code), 8)
			self.assertTrue(set(code) <= set(CODE_CHARACTERS))
			self.assertTrue(is_valid_label_code(code))

	def test_every_single_character_typo_is_rejected(self):
		code = "G65JJKSJ"
		for position in range(len(code)):
			for character in CODE_CHARACTERS:
				if character != code[position]:
					typo = code[:position] + character + code[position + 1:]
					self.assertFalse(is_valid_label_code(typo), typo)

	def test_swapped_neighbours_are_rejected(self):
		code = "G65JJKSJ"
		for position in range(len(code) - 1):
			swapped = code[:position] + code[position + 1] + code[position] + code[position + 2:]
			if swapped != code:
				self.assertFalse(is_valid_label_code(swapped), swapped)

	def test_wrong_length_and_characters_are_rejected(self):
		for value in ("G65JJKS", "G65JJKSJ0", "G65JJKSU", "", "g65jjksj"):
			self.assertFalse(is_valid_label_code(value), value)

	def test_normalize_accepts_what_people_type(self):
		for value in ("G65J-JKSJ", "g6-5j-jk-sj", " G65J JKSJ ", "G65JJKSJ"):
			self.assertEqual(normalize_label_code(value), "G65JJKSJ", value)

	def test_normalize_reads_crockford_aliases_as_digits(self):
		code = "0" + "1" * 6
		code += check_character(code)
		self.assertEqual(normalize_label_code("O" + "Il1lI1" + code[-1]), code)

	def test_normalize_rejects_anything_else(self):
		for value in ("BOX-1", "G65JJKSK", "https://example.com/i/G65JJKSJ", "7GQ2MX4"):
			self.assertIsNone(normalize_label_code(value), value)

	def test_format_groups(self):
		self.assertEqual(format_label_code("G65JJKSJ", "4-4"), "G65J-JKSJ")
		self.assertEqual(format_label_code("G65JJKSJ", "2-2-2-2"), "G6-5J-JK-SJ")
		self.assertEqual(format_label_code("G65JJKSJ", "none"), "G65JJKSJ")


class GetOrCreateLabelTests(TestCase):
	def setUp(self):
		self.inventory = Inventory.objects.create(name="Home")
		self.entry = InventoryEntry.objects.create(inventory=self.inventory, type="area", name="Kitchen")

	def test_creates_once_and_reuses_the_code(self):
		label = get_or_create_label(self.entry)

		self.assertTrue(is_valid_label_code(label.code))
		self.assertEqual(get_or_create_label(self.entry).code, label.code)
		self.assertEqual(Label.objects.count(), 1)

	def test_taken_code_is_retried(self):
		other = InventoryEntry.objects.create(inventory=self.inventory, type="area", name="Garage")
		Label.objects.create(entry=other, code="G65JJKSJ")

		with patch("inventory.label_codes.generate_label_code", side_effect=["G65JJKSJ", "7GQ2MX43"]):
			label = get_or_create_label(self.entry)

		self.assertEqual(label.code, "7GQ2MX43")
		self.assertEqual(self.entry.label.code, "7GQ2MX43")

	def test_gives_up_when_no_free_code_is_found(self):
		other = InventoryEntry.objects.create(inventory=self.inventory, type="area", name="Garage")
		Label.objects.create(entry=other, code="G65JJKSJ")

		with patch("inventory.label_codes.generate_label_code", return_value="G65JJKSJ"), self.assertRaises(RuntimeError):
			get_or_create_label(self.entry)
		self.assertFalse(Label.objects.filter(entry=self.entry).exists())

	def test_concurrent_print_returns_the_label_that_won(self):
		def code_while_another_job_prints():
			# Another print job saves its label between our check and our insert.
			Label.objects.create(entry=self.entry, code="G65JJKSJ")
			return "7GQ2MX43"

		with patch("inventory.label_codes.generate_label_code", side_effect=code_while_another_job_prints):
			label = get_or_create_label(self.entry)

		self.assertEqual(label.code, "G65JJKSJ")
		self.assertEqual(list(Label.objects.values_list("code", flat=True)), ["G65JJKSJ"])
		self.assertEqual(self.entry.label.code, "G65JJKSJ")

	def test_code_stays_when_the_entry_moves_or_is_renamed(self):
		code = get_or_create_label(self.entry).code
		office = Inventory.objects.create(name="Office")

		self.entry.inventory = office
		self.entry.identifier = "RENAMED"
		self.entry.save()

		self.assertEqual(Label.objects.get(entry=self.entry).code, code)

	def test_label_is_deleted_with_its_entry(self):
		get_or_create_label(self.entry)

		self.entry.delete()

		self.assertFalse(Label.objects.exists())


class LabelCodeTestCase(TestCase):
	def setUp(self):
		self.user = CustomUser.objects.create_user(username="labels", password=CREDENTIAL)
		self.home = Inventory.objects.create(name="Home", identifier="HOME1")
		self.office = Inventory.objects.create(name="Office", identifier="OFFC1", label_code_grouping="2-2-2-2")
		self.foreign = Inventory.objects.create(name="Foreign")
		self.home.users.add(self.user)
		self.office.users.add(self.user)
		self.entry = InventoryEntry.objects.create(inventory=self.home, type="area", name="Kitchen", identifier="KITCHEN")
		self.client = APIClient()
		self.client.force_authenticate(self.user)

	def pdf(self, entries=None, **options):
		uuids = [str(entry.uuid) for entry in (entries or [self.entry])]
		return self.client.post("/api/codes/pdf/", {"uuids": uuids, **options}, format="json")


@override_settings(APP_URL="https://inventory.example", SCAN_BASE_URL="")
class QrCodeTests(LabelCodeTestCase):
	def qr_code(self, body):
		return self.client.post("/api/codes/qr/", body, format="json")

	def matrix(self, svg):
		"""The modules drawn in the SVG, without the quiet zone."""
		count = int(re.search(r'viewBox="0 0 (\d+) \1"', svg).group(1)) - 8
		matrix = [[False] * count for _ in range(count)]
		for x, y, length in re.findall(r"M(\d+) (\d+)h(\d+)v1h-\3z", svg):
			for column in range(int(x), int(x) + int(length)):
				matrix[int(y) - 4][column - 4] = True
		return matrix

	def test_shows_the_code_of_the_printed_labels(self):
		response = self.qr_code({"uuid": str(self.entry.uuid)})
		self.assertEqual(response.status_code, 200, response.content)
		code = Label.objects.get(entry=self.entry).code
		self.assertEqual(response.data["code"], format_label_code(code, "4-4"))
		self.assertEqual(self.matrix(response.data["svg"]), qr_matrix(f"HTTPS://INVENTORY.EXAMPLE/I/{code}", "M"))

	def test_holds_the_bare_code_without_links(self):
		InstanceSettings.objects.update_or_create(pk=InstanceSettings.get_solo().pk, defaults={"qr_codes_include_url": False})
		response = self.qr_code({"uuid": str(self.entry.uuid)})
		self.assertEqual(self.matrix(response.data["svg"]), qr_matrix(Label.objects.get(entry=self.entry).code, "M"))

	def test_keeps_the_label_code_of_the_entry(self):
		code = get_or_create_label(self.entry).code
		self.assertEqual(self.qr_code({"uuid": str(self.entry.uuid)}).data["code"], format_label_code(code, "4-4"))
		self.assertEqual(Label.objects.count(), 1)

	def test_groups_the_code_like_the_inventory(self):
		entry = InventoryEntry.objects.create(inventory=self.office, type="area", name="Studio")
		code = self.qr_code({"uuid": str(entry.uuid)}).data["code"]
		self.assertEqual(code, format_label_code(Label.objects.get(entry=entry).code, "2-2-2-2"))

	def test_rejects_a_request_without_an_entry(self):
		for body in ({}, {"uuid": ""}, {"uuid": None}, [], ["uuid"], "uuid"):
			with self.subTest(body=body):
				self.assertEqual(self.qr_code(body).status_code, 400)

	def test_rejects_entries_of_other_inventories_and_unknown_ones(self):
		foreign = InventoryEntry.objects.create(inventory=self.foreign, type="area", name="Foreign area")
		for value in (str(foreign.uuid), "00000000-0000-0000-0000-000000000000", "no-uuid", ["x"], {"a": 1}):
			with self.subTest(uuid=value):
				self.assertEqual(self.qr_code({"uuid": value}).data["code"], "inaccessible_items")
		self.assertFalse(Label.objects.exists())

	def test_needs_a_login(self):
		self.assertIn(APIClient().post("/api/codes/qr/", {"uuid": str(self.entry.uuid)}, format="json").status_code, (401, 403))


@override_settings(APP_URL="https://inventory.example", SCAN_BASE_URL="")
class LabelCodePdfTests(LabelCodeTestCase):
	def test_label_code_is_the_default_and_created_on_first_print(self):
		with patch("inventory.code_utils.QrCodeWidget", wraps=QrCodeWidget) as widget:
			self.assertEqual(self.pdf().status_code, 200)

		code = Label.objects.get(entry=self.entry).code
		widget.assert_called_once_with(f"HTTPS://INVENTORY.EXAMPLE/I/{code}", barLevel="M")

	def test_later_prints_reuse_the_code(self):
		self.pdf()
		code = Label.objects.get(entry=self.entry).code

		self.pdf(content="label_code")

		self.assertEqual(list(Label.objects.values_list("code", flat=True)), [code])

	def test_identifier_creates_no_label(self):
		self.assertEqual(self.pdf(content="identifier").status_code, 200)

		self.assertFalse(Label.objects.exists())

	def test_content_is_not_stored(self):
		self.pdf(content="identifier")

		self.home.refresh_from_db()
		self.assertEqual(Inventory.objects.get(pk=self.home.pk).label_code_grouping, "4-4")

	def test_other_contents_are_rejected(self):
		self.assertEqual(self.pdf(content="uuid").status_code, 400)
		self.assertFalse(Label.objects.exists())

	def test_inaccessible_entries_get_no_label(self):
		foreign_entry = InventoryEntry.objects.create(inventory=self.foreign, type="area", name="Foreign")

		self.assertEqual(self.pdf([self.entry, foreign_entry]).status_code, 400)
		self.assertFalse(Label.objects.exists())

	def test_barcode_holds_the_bare_code(self):
		with patch("inventory.code_utils.createBarcodeDrawing", wraps=createBarcodeDrawing) as drawing:
			self.assertEqual(self.pdf(code_type="barcode").status_code, 200)

		self.assertEqual(drawing.call_args.kwargs["value"], Label.objects.get(entry=self.entry).code)

	def test_printed_text_follows_the_current_inventory(self):
		Label.objects.create(entry=self.entry, code="G65JJKSJ")
		with patch("reportlab.pdfgen.canvas.Canvas.drawCentredString") as draw:
			self.pdf()
		self.assertIn("area: G65J-JKSJ", [call.args[2] for call in draw.call_args_list])

		self.entry.inventory = self.office
		self.entry.save()
		with patch("reportlab.pdfgen.canvas.Canvas.drawCentredString") as draw:
			self.pdf()
		self.assertIn("area: G6-5J-JK-SJ", [call.args[2] for call in draw.call_args_list])

	def test_grouping_can_be_overridden_per_print_job(self):
		Label.objects.create(entry=self.entry, code="G65JJKSJ")
		for grouping, printed in (("none", "area: G65JJKSJ"), ("2-2-2-2", "area: G6-5J-JK-SJ"), (None, "area: G65J-JKSJ"), ("", "area: G65J-JKSJ")):
			with self.subTest(grouping=grouping), patch("reportlab.pdfgen.canvas.Canvas.drawCentredString") as draw:
				self.assertEqual(self.pdf(grouping=grouping).status_code, 200)
				self.assertIn(printed, [call.args[2] for call in draw.call_args_list])

		self.home.refresh_from_db()
		self.assertEqual(self.home.label_code_grouping, "4-4")

	def test_grouping_override_keeps_scans_ungrouped(self):
		Label.objects.create(entry=self.entry, code="G65JJKSJ")
		with patch("inventory.code_utils.QrCodeWidget", wraps=QrCodeWidget) as widget:
			self.pdf(grouping="2-2-2-2")
		widget.assert_called_once_with("HTTPS://INVENTORY.EXAMPLE/I/G65JJKSJ", barLevel="M")

	def test_grouping_override_does_not_touch_identifiers(self):
		with patch("reportlab.pdfgen.canvas.Canvas.drawCentredString") as draw:
			self.assertEqual(self.pdf(content="identifier", grouping="2-2-2-2").status_code, 200)
		self.assertIn("area: KITCHEN", [call.args[2] for call in draw.call_args_list])

	def test_unknown_grouping_overrides_are_rejected(self):
		for grouping in ("3-5", ["4-4"]):
			with self.subTest(grouping=grouping):
				self.assertEqual(self.pdf(grouping=grouping).status_code, 400)
		self.assertFalse(Label.objects.exists())

	def test_qr_value_without_urls_is_the_bare_code(self):
		label = Label.objects.create(entry=self.entry, code="G65JJKSJ")
		self.entry.label = label

		self.assertEqual(qr_code_value(self.entry, False, "label_code"), "G65JJKSJ")
		with override_settings(APP_URL=""):
			self.assertEqual(qr_code_value(self.entry, True, "label_code"), "G65JJKSJ")
		with override_settings(APP_URL="http://[::1]:8000"):
			self.assertEqual(qr_code_value(self.entry, True, "label_code"), "http://[::1]:8000/i/G65JJKSJ")

		InstanceSettings.objects.update_or_create(pk=1, defaults={"qr_codes_include_url": False})
		with patch("inventory.code_utils.QrCodeWidget", wraps=QrCodeWidget) as widget:
			self.pdf()
		widget.assert_called_once_with("G65JJKSJ", barLevel="M")

	@override_settings(APP_URL="https://inv.example.de")
	def test_label_codes_give_small_qr_codes(self):
		label = Label.objects.create(entry=self.entry, code="G65JJKSJ")
		self.entry.label = label
		for use_urls, level, version in ((True, "M", 2), (False, "H", 1)):
			with self.subTest(use_urls=use_urls):
				code = QrCodeWidget(qr_code_value(self.entry, use_urls, "label_code"), barLevel=level)
				code.qr.make()

				self.assertEqual([type(data).__name__ for data in code.qr.dataList], ["QRAlphaNum"])
				self.assertEqual(code.qr.version, version)


class LabelCodeLookupTests(LabelCodeTestCase):
	def setUp(self):
		super().setUp()
		self.label = Label.objects.create(entry=self.entry, code="G65JJKSJ")

	def lookup(self, **data):
		return self.client.post("/api/codes/lookup/", data, format="json")

	def test_label_code_finds_the_entry(self):
		response = self.lookup(label_code="G65JJKSJ")

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["matches"][0]["uuid"], str(self.entry.uuid))
		self.assertEqual(response.data["matches"][0]["matched_by"], "label_code")

	def test_label_code_accepts_typed_forms(self):
		for value in ("g65j-jksj", "G6-5J-JK-SJ"):
			self.assertEqual(self.lookup(label_code=value).data["matches"][0]["uuid"], str(self.entry.uuid), value)

	def test_label_code_follows_the_entry_to_another_inventory(self):
		self.entry.inventory = self.office
		self.entry.save()

		response = self.lookup(label_code="G65JJKSJ")

		self.assertEqual(response.data["matches"][0]["inventory"]["uuid"], str(self.office.uuid))

	def test_foreign_unknown_and_invalid_codes_get_the_same_answer(self):
		foreign_entry = InventoryEntry.objects.create(inventory=self.foreign, type="area", name="Foreign")
		Label.objects.create(entry=foreign_entry, code="7GQ2MX43")
		self.assertTrue(Label.objects.filter(code="7GQ2MX43").exists())

		foreign = self.lookup(label_code="7GQ2MX43")
		unknown = self.lookup(label_code=generate_label_code())
		invalid = self.lookup(label_code="G65JJKSK")

		self.assertEqual(foreign.status_code, 404)
		self.assertEqual(foreign.data, unknown.data)
		self.assertEqual(foreign.data, invalid.data)

	def test_bare_scan_finds_the_label_code_first(self):
		InventoryEntry.objects.create(inventory=self.office, type="area", name="Same identifier", identifier="G65JJKSJ")

		response = self.lookup(identifier="G65JJKSJ", inventory=str(self.office.uuid))

		self.assertEqual(response.data["matches"][0]["uuid"], str(self.entry.uuid))
		self.assertEqual(response.data["matches"][0]["matched_by"], "label_code")

	def test_bare_scan_falls_back_to_identifiers(self):
		response = self.lookup(identifier="KITCHEN")

		self.assertEqual(response.data["matches"][0]["matched_by"], "identifier")

	def test_old_scan_urls_keep_working(self):
		response = self.lookup(identifier="KITCHEN", inventory_identifier="HOME1")

		self.assertEqual(response.data["matches"][0]["uuid"], str(self.entry.uuid))
		self.assertEqual(response.data["matches"][0]["matched_by"], "identifier")

	def test_entries_show_their_label_code(self):
		other = InventoryEntry.objects.create(inventory=self.home, type="area", name="Garage")

		response = self.client.get(f"/api/entries/?inventory={self.home.uuid}")

		codes = {item["uuid"]: item["label_code"] for item in response.data}
		self.assertEqual(codes[str(self.entry.uuid)], "G65JJKSJ")
		self.assertIsNone(codes[str(other.uuid)])

	def test_label_code_is_read_only(self):
		response = self.client.patch(f"/api/entries/{self.entry.uuid}/", {"label_code": "7GQ2MX43"}, format="json")

		self.assertEqual(response.status_code, 200)
		self.assertEqual(Label.objects.get(entry=self.entry).code, "G65JJKSJ")


class LabelCodeGroupingSettingTests(LabelCodeTestCase):
	def url(self, inventory=None):
		return f"/api/inventories/{(inventory or self.home).uuid}/"

	def test_default_is_groups_of_four(self):
		self.assertEqual(self.client.get(self.url()).data["label_code_grouping"], "4-4")

	def test_members_can_change_it(self):
		response = self.client.patch(self.url(), {"label_code_grouping": "none"}, format="json")

		self.assertEqual(response.status_code, 200)
		self.home.refresh_from_db()
		self.assertEqual(self.home.label_code_grouping, "none")
		self.assertEqual(self.home.name, "Home")

	def test_unknown_groupings_are_rejected(self):
		response = self.client.patch(self.url(), {"label_code_grouping": "3-5"}, format="json")

		self.assertEqual(response.status_code, 400)

	def test_identifier_stays_read_only(self):
		self.client.patch(self.url(), {"identifier": "NEW12", "name": "House"}, format="json")

		self.home.refresh_from_db()
		self.assertEqual((self.home.identifier, self.home.name), ("HOME1", "House"))

	def test_non_members_cannot_change_it(self):
		response = self.client.patch(self.url(self.foreign), {"label_code_grouping": "none"}, format="json")

		self.assertIn(response.status_code, (403, 404))
		self.foreign.refresh_from_db()
		self.assertEqual(self.foreign.label_code_grouping, "4-4")


class LabelAdminTests(TestCase):
	def setUp(self):
		self.admin_user = CustomUser.objects.create_user(username="root", password=CREDENTIAL, is_staff=True, is_superuser=True)
		self.entry = InventoryEntry.objects.create(inventory=Inventory.objects.create(name="Home"), type="area", name="Kitchen")
		self.label = Label.objects.create(entry=self.entry, code="G65JJKSJ")
		self.label_admin = admin.site.get_model_admin(Label)

	def request(self, url_name):
		request = RequestFactory().post("/")
		request.user = self.admin_user
		request.resolver_match = SimpleNamespace(url_name=url_name)
		return request

	def test_label_cannot_be_deleted_from_its_own_pages(self):
		for url_name in ("inventory_label_delete", "inventory_label_changelist"):
			with self.subTest(url_name=url_name):
				self.assertFalse(self.label_admin.has_delete_permission(self.request(url_name), self.label))

	def test_deleting_the_entry_may_delete_its_label(self):
		_, _, perms_needed, _ = get_deleted_objects([self.entry], self.request("inventory_inventoryentry_delete"), admin.site)

		self.assertEqual(perms_needed, set())
