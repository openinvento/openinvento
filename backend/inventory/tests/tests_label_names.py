import io
import zipfile
from contextlib import contextmanager
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image
from reportlab import rl_config
from reportlab.lib.pagesizes import A4, A5, LETTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from rest_framework.test import APIClient

from account_auth.models import CustomUser
from test_support import CREDENTIAL

from .. import labels
from ..code_utils import (
	ELLIPSIS,
	PDF_BARCODE_BOTTOM,
	PDF_BARCODE_HEIGHT,
	PDF_CODE_SCALE,
	PDF_NAME_FONT,
	PDF_NAME_FONT_NAME,
	PDF_NAME_MARGIN,
	PDF_NAME_TOP_OFFSET,
	fit_name,
)
from ..labels import (
	FONT_PATH,
	MEDIA,
	LabelContent,
	LabelError,
	check_printable,
	printable_characters,
	render_label,
	unprintable_characters,
)
from ..models import Inventory, InventoryEntry, Label
from .tests_label_codes import LabelCodeTestCase

TAPE = MEDIA["tze-36-360"]
FONT, SIZE = PDF_NAME_FONT
LONG_NAME = "Large box with Christmas decorations and fairy lights from the cellar and the attic " * 2
FOREIGN_NAMES = ("Łódź", "Příliš", "Şişli", "Αθήνα", "Москва")
NAME_CODE = "label_name_unprintable"
NOT_BOOLEAN = ("yes", 1, None, "true")
PAGES = {"a4": A4, "a5": A5, "letter": LETTER}
@contextmanager
def recorded_canvas():
	"""Records setFont and drawCentredString calls in order, and calls through."""
	events = []
	set_font, draw = Canvas.setFont, Canvas.drawCentredString
	def record_font(self, name, size, *args, **kwargs):
		events.append(("font", name, size))
		return set_font(self, name, size, *args, **kwargs)
	def record_draw(self, x, y, text, *args, **kwargs):
		events.append(("draw", x, y, text))
		return draw(self, x, y, text, *args, **kwargs)
	with patch.object(Canvas, "setFont", record_font), patch.object(Canvas, "drawCentredString", record_draw):
		yield events
def drawn_names(events):
	"""The texts drawn at the top of a cell, the ones that are not the code line."""
	return [event[3] for event in events if event[0] == "draw" and not event[3].startswith(("area:", "item:", "location:"))]
@contextmanager
def readable_pdf():
	"""Uncompressed, deterministic PDFs, so that a test can read the structure of the response."""
	compression, invariant = rl_config.pageCompression, rl_config.invariant
	rl_config.pageCompression, rl_config.invariant = 0, 1
	try:
		yield
	finally:
		rl_config.pageCompression, rl_config.invariant = compression, invariant
def body(response):
	return b"".join(response.streaming_content)
class FitNameTests(SimpleTestCase):
	def fit(self, text, width=100):
		return fit_name(text, FONT, SIZE, width)
	def test_req_1_2_name_that_fits_is_unchanged(self):
		self.assertEqual(self.fit("Kitchen"), "Kitchen")
		self.assertEqual(self.fit("  Kitchen   cables "), "Kitchen cables")
	def test_req_1_2_name_that_fits_exactly_has_no_ellipsis(self):
		width = stringWidth("Kitchen", FONT, SIZE)
		self.assertEqual(self.fit("Kitchen", width), "Kitchen")
		shortened = self.fit("Kitchens", width)
		self.assertTrue(shortened.endswith(ELLIPSIS))
		self.assertLessEqual(stringWidth(shortened, FONT, SIZE), width)
	def test_req_1_2_empty_and_blank_names_give_nothing(self):
		self.assertEqual(self.fit(""), "")
		self.assertEqual(self.fit(" \t\n "), "")
	def test_req_1_2_only_the_ellipsis_fits(self):
		self.assertEqual(self.fit("Kitchen", stringWidth(ELLIPSIS, FONT, SIZE) - 0.5), "")
		self.assertEqual(self.fit("Kitchen", stringWidth(ELLIPSIS, FONT, SIZE)), ELLIPSIS)
	def test_req_1_2_wide_characters_fit(self):
		for text in ("W" * 200, "M W " * 80, "Ж" * 100):
			with self.subTest(text=text[:6]):
				shortened = self.fit(text)
				self.assertTrue(shortened.endswith(ELLIPSIS))
				self.assertLessEqual(stringWidth(shortened, FONT, SIZE), 100)
	def test_a_decomposed_name_is_composed_as_on_labels(self):
		self.assertEqual(fit_name("Cafe\u0301", *PDF_NAME_FONT, 500), "Caf\u00e9")

	def test_req_1_2_very_long_name(self):
		shortened = self.fit("Kitchen cables " * 400)
		self.assertTrue(shortened.endswith(ELLIPSIS))
		self.assertLessEqual(stringWidth(shortened, FONT, SIZE), 100)
	def test_req_1_2_result_always_fits(self):
		text = "Wiiimm Gjpy Öl 123 "
		for length in range(120):
			for width in (20, 55.5, 100, 142):
				with self.subTest(length=length, width=width):
					name = (text * 8)[:length]
					self.assertLessEqual(stringWidth(self.fit(name, width), FONT, SIZE), width)
class FontTests(SimpleTestCase):
	def test_req_1_5_the_font_draws_the_ellipsis_and_the_space(self):
		self.assertIn(ord(ELLIPSIS), printable_characters())
		self.assertIn(32, printable_characters())
	def test_req_1_5_the_name_font_is_the_tape_font(self):
		self.assertEqual(FONT, PDF_NAME_FONT_NAME)
		self.assertEqual(pdfmetrics.getFont(PDF_NAME_FONT_NAME).face.name, b"JetBrainsMono-ExtraBold")
	def test_req_1_5_registering_the_font_twice_does_not_raise(self):
		pdfmetrics.registerFont(TTFont(PDF_NAME_FONT_NAME, str(FONT_PATH)))
		pdfmetrics.registerFont(TTFont(PDF_NAME_FONT_NAME, str(FONT_PATH)))
		self.assertGreater(stringWidth("Kitchen", PDF_NAME_FONT_NAME, SIZE), 0)
	def test_req_1_6_unprintable_characters_are_listed_once_in_order(self):
		self.assertEqual(unprintable_characters("Box 東京 東"), "東京")
		self.assertEqual(unprintable_characters("Kitchen \t Łódź"), "")
		self.assertEqual(unprintable_characters(""), "")
	def test_req_1_6_check_printable_carries_the_code_only_when_given(self):
		with self.assertRaises(LabelError) as identifier:
			check_printable("東京", "code")
		self.assertIsNone(identifier.exception.code)
		with self.assertRaises(LabelError) as name:
			check_printable("東京", "name", code=NAME_CODE)
		self.assertEqual(name.exception.code, NAME_CODE)
		self.assertEqual(name.exception.characters, "東京")
		self.assertEqual(str(name.exception), "The label font can't print these characters of the name: 東京")
class GeometryTests(SimpleTestCase):
	def test_req_1_2_the_name_is_above_the_code_on_every_format(self):
		face = pdfmetrics.getFont(PDF_NAME_FONT_NAME).face
		for size, (page_width, page_height) in PAGES.items():
			for layout, (columns, rows) in (("horizontal", (2, 4)), ("vertical", (4, 2))):
				cell_width, cell_height = page_width / columns, page_height / rows
				baseline = cell_height - PDF_NAME_TOP_OFFSET
				name_bottom = baseline + face.descent / 1000 * SIZE
				qr_top = (cell_height + PDF_CODE_SCALE * min(cell_width, cell_height)) / 2
				barcode_top = (PDF_BARCODE_BOTTOM + PDF_BARCODE_HEIGHT) * cell_height
				with self.subTest(size=size, layout=layout):
					self.assertGreater(name_bottom, qr_top)
					self.assertGreater(name_bottom, barcode_top)
@override_settings(APP_URL="https://inventory.example", SCAN_BASE_URL="")
class PdfNameTests(LabelCodeTestCase):
	def set_name(self, name, entry=None):
		InventoryEntry.objects.filter(pk=(entry or self.entry).pk).update(name=name)
	def cell_width(self, size="a4", layout="vertical"):
		return PAGES[size][0] / (2 if layout == "horizontal" else 4)
	def test_req_1_1_name_true_draws_the_name(self):
		with recorded_canvas() as events:
			response = self.pdf(name=True)
		self.assertEqual(response.status_code, 200)
		self.assertEqual(drawn_names(events), ["Kitchen"])
		self.assertIn(("font", FONT, SIZE), events)
	def test_req_1_3_name_false_draws_no_name(self):
		with recorded_canvas() as events:
			response = self.pdf(name=False)
		self.assertEqual(response.status_code, 200)
		self.assertEqual(drawn_names(events), [])
		self.assertNotIn(("font", FONT, SIZE), events)
	def test_req_1_4_without_the_option_the_name_is_drawn(self):
		with recorded_canvas() as absent:
			self.assertEqual(self.pdf().status_code, 200)
		with recorded_canvas() as explicit:
			self.assertEqual(self.pdf(name=True).status_code, 200)
		self.assertEqual(drawn_names(absent), ["Kitchen"])
		self.assertEqual(absent, explicit)
	def test_req_1_2_a_long_name_is_shortened_to_the_cell(self):
		self.set_name(LONG_NAME)
		for size in ("a4", "a5"):
			for layout in ("vertical", "horizontal"):
				for code_type in ("qr", "barcode"):
					with self.subTest(size=size, layout=layout, code_type=code_type), recorded_canvas() as events:
						self.assertEqual(self.pdf(name=True, size=size, layout=layout, code_type=code_type).status_code, 200)
					(shown,) = drawn_names(events)
					self.assertTrue(shown.endswith(ELLIPSIS))
					self.assertLessEqual(stringWidth(shown, FONT, SIZE), self.cell_width(size, layout) - 2 * PDF_NAME_MARGIN)
	def test_req_1_2_a_5000_character_name_is_shortened(self):
		self.set_name("W" * 5000)
		with recorded_canvas() as events:
			self.assertEqual(self.pdf(name=True).status_code, 200)
		(shown,) = drawn_names(events)
		self.assertLessEqual(stringWidth(shown, FONT, SIZE), self.cell_width() - 2 * PDF_NAME_MARGIN)
	def test_req_1_2_a_name_that_only_leaves_room_for_the_ellipsis_is_not_drawn(self):
		self.set_name("Kitchen")
		with patch("inventory.code_utils.PDF_NAME_MARGIN", 1000), recorded_canvas() as events:
			self.assertEqual(self.pdf(name=True).status_code, 200)
		self.assertEqual(drawn_names(events), [])
		self.assertEqual(fit_name("Kitchen", FONT, SIZE, 0), "")
	def test_req_1_5_names_in_other_scripts_are_drawn_in_the_tape_font(self):
		for name in FOREIGN_NAMES:
			with self.subTest(name=name):
				self.set_name(name)
				with recorded_canvas() as events, readable_pdf():
					response = self.pdf(name=True)
					data = body(response)
				self.assertEqual(response.status_code, 200)
				self.assertEqual(drawn_names(events), [name])
				self.assertRegex(data, rb"/BaseFont /[A-Z]{6}\+JetBrainsMono-ExtraBold")
				self.assertNotIn(b"/BaseFont /Helvetica-Bold", data)
	def test_req_1_6_a_name_the_font_cannot_draw_is_left_out(self):
		second = InventoryEntry.objects.create(inventory=self.home, type="area", name="Garage", identifier="GARAGE")
		for name in ("東京", "Box 😀"):
			with self.subTest(name=name):
				self.set_name(name)
				with recorded_canvas() as events:
					response = self.pdf([self.entry, second], name=True)
				self.assertEqual(response.status_code, 200)
				self.assertEqual(body(response)[:4], b"%PDF")
				self.assertEqual(drawn_names(events), ["Garage"])
	def test_req_1_6_a_mixed_list_prints_the_drawable_names_and_the_check_lists_the_rest(self):
		names = ["Kitchen", "東京", "Łódź", "Box 箱", "😀"]
		entries = [
			InventoryEntry.objects.create(inventory=self.home, type="area", name=name, identifier=f"MIX{number}")
			for number, name in enumerate(names)
		]
		with recorded_canvas() as events:
			response = self.pdf(entries, name=True)
		self.assertEqual(response.status_code, 200)
		self.assertEqual(body(response)[:4], b"%PDF")
		self.assertEqual(drawn_names(events), ["Kitchen", "Łódź"])
		listed = self.pdf(entries, check_only=True).json()["unprintable"]
		self.assertEqual([item["name"] for item in listed], ["東京", "Box 箱", "😀"])
	def test_req_1_7_check_only_lists_exactly_the_affected_entries(self):
		self.set_name("Box 東京 東")
		other = InventoryEntry.objects.create(inventory=self.home, type="area", name="Garage", identifier="GARAGE")
		response = self.pdf([self.entry, other], check_only=True)
		self.assertEqual(response.status_code, 200)
		self.assertEqual(response["Content-Type"], "application/json")
		self.assertEqual(response.json(), {"unprintable": [{"uuid": str(self.entry.uuid), "name": "Box 東京 東", "characters": "東京"}]})
	def test_req_1_7_check_only_lists_a_duplicated_entry_once(self):
		self.set_name("東京")
		response = self.pdf([self.entry, self.entry], check_only=True)
		self.assertEqual(len(response.json()["unprintable"]), 1)
	def test_req_1_7_check_only_is_empty_when_nothing_is_affected(self):
		self.assertEqual(self.pdf(check_only=True).json(), {"unprintable": []})
	def test_req_1_7_check_only_creates_nothing_and_draws_nothing(self):
		self.set_name("東京")
		with (
			patch("inventory.views.generate_codes_pdf") as generate,
			patch("inventory.views.get_or_create_label") as create,
		):
			response = self.pdf(check_only=True)
		self.assertEqual(response.status_code, 200)
		generate.assert_not_called()
		create.assert_not_called()
		self.assertEqual(Label.objects.count(), 0)
	def test_req_1_7_check_only_refuses_entries_of_other_inventories(self):
		foreign_entry = InventoryEntry.objects.create(inventory=self.foreign, type="area", name="東京")
		response = self.pdf([foreign_entry], check_only=True)
		self.assertEqual(response.status_code, 400)
		self.assertEqual(response.json()["params"]["uuids"], [str(foreign_entry.uuid)])
		self.assertNotIn("東京", response.content.decode())
	def test_req_1_8_name_and_check_only_must_be_booleans(self):
		for option in ("name", "check_only"):
			for value in NOT_BOOLEAN:
				with self.subTest(option=option, value=value):
					response = self.pdf(**{option: value})
					self.assertEqual(response.status_code, 400)
					self.assertEqual(response.json()["code"], "invalid_parameter")
					self.assertEqual(response.json()["params"]["parameter"], option)
		self.assertFalse(Label.objects.exists())
	def test_blank_names_draw_nothing(self):
		for name in ("", "   "):
			with self.subTest(name=name), recorded_canvas() as events:
				self.set_name(name)
				self.assertEqual(self.pdf(name=True).status_code, 200)
				self.assertEqual(drawn_names(events), [])
	def test_req_1_1_ipv6_clients_get_the_sheet(self):
		for headers in ({"REMOTE_ADDR": "::1"}, {"HTTP_X_FORWARDED_FOR": "2001:db8::1"}):
			with self.subTest(headers=headers):
				response = self.client.post("/api/codes/pdf/", {"uuids": [str(self.entry.uuid)], "name": True}, format="json", **headers)
				self.assertEqual(response.status_code, 200)
@override_settings(APP_URL="https://inventory.example", SCAN_BASE_URL="")
class TapeNameTests(TestCase):
	def setUp(self):
		self.user = CustomUser.objects.create_user(username="labels", password=CREDENTIAL)
		self.inventory = Inventory.objects.create(name="Home", identifier="URB29")
		self.user.inventories.add(self.inventory)
		self.entry = InventoryEntry.objects.create(inventory=self.inventory, type="area", name="Kitchen", identifier="G65JJKS")
		self.client = APIClient()
		self.client.force_authenticate(self.user)
	def labels(self, entries=None, **options):
		uuids = [str(entry.uuid) for entry in (entries or [self.entry])]
		return self.client.post("/api/codes/label-printer/", {"uuids": uuids, **options}, format="json")
	def png(self, **options):
		response = self.labels(content="identifier", **options)
		self.assertEqual(response.status_code, 200)
		return response.content
	def test_req_1_1_png_with_the_name_is_longer_not_wider_tape(self):
		plain, named = (Image.open(io.BytesIO(self.png(**options))) for options in ({}, {"name": True}))
		self.assertEqual(named.height, plain.height)
		self.assertGreater(named.width, plain.width)
	def test_req_1_4_tape_without_the_option_has_no_name(self):
		expected = labels.label_png(LabelContent("HTTPS://INVENTORY.EXAMPLE/I/URB29/G65JJKS", "G65JJKS"), "large", "tze-36-360")
		self.assertEqual(self.png(), expected)
		self.assertEqual(self.png(name=False), expected)
		self.assertNotEqual(self.png(name=True), expected)
	def test_req_1_2_png_long_name_ends_in_an_ellipsis_and_fits(self):
		limit = TAPE.dots(labels.MAX_NAME_LINE_MM)
		lines = labels.name_lines(LONG_NAME, 75, TAPE)
		self.assertTrue(lines[-1].endswith(ELLIPSIS))
		for line in lines:
			self.assertLessEqual(labels.font(75).getlength(line), limit)
		characters = int(limit / (labels.ADVANCE * 75))
		exact = "a" * characters
		self.assertEqual(labels.name_lines(exact, 75, TAPE), [exact])
		self.assertEqual(labels.name_lines("Toolbox", 75, TAPE), ["Toolbox"])
	def test_req_1_5_wide_and_long_names_render_on_every_tape(self):
		for name in ("W" * 30, "M" * 5000, "Wide " * 1000):
			for media_id, media in MEDIA.items():
				for layout in media.layouts:
					with self.subTest(name=name[:6], media=media_id, layout=layout):
						image = render_label(LabelContent("HTTPS://X.DE/I/URB29/G65JJKS", "G65JJKS", name), layout, media_id).image
						self.assertEqual(image.height, media.print_dots)
						# A label with a fixed length keeps it, whatever the name.
						if media.length_dots is not None:
							self.assertEqual(image.width, media.length_dots)
		self.assertTrue(labels.name_lines("M" * 5000, 75, TAPE)[-1].endswith(ELLIPSIS))
	def test_req_1_6_a_name_in_cjk_is_refused_without_a_label_code(self):
		self.entry.name = "工具箱"
		self.entry.save()
		response = self.labels(name=True)
		self.assertEqual(response.status_code, 400)
		self.assertEqual(response.json()["code"], NAME_CODE)
		self.assertEqual(response.json()["params"]["characters"], "工具箱")
		self.assertIn("can't print these characters of the name", response.json()["error"])
		self.assertFalse(Label.objects.exists())
		with self.assertRaises(LabelError):
			render_label(LabelContent("HTTPS://X.DE/I/URB29/G65JJKS", "G65JJKS", "工具箱"), "large", "tze-36-360")
	def test_req_1_6_every_tape_path_reports_the_code_for_an_unprintable_name(self):
		self.entry.name = "東京"
		self.entry.save()
		second = InventoryEntry.objects.create(inventory=self.inventory, type="area", name="Garage", identifier="GARAGE")
		second_bad = InventoryEntry.objects.create(inventory=self.inventory, type="area", name="😀", identifier="SMILE")
		for entries in ([self.entry], [self.entry, second], [second, second_bad]):
			for options in ({}, {"content": "identifier"}, {"preview": True}):
				with self.subTest(entries=len(entries), options=options):
					response = self.labels(entries, name=True, **options)
					self.assertEqual(response.status_code, 400)
					self.assertEqual(response.json()["code"], NAME_CODE)
					self.assertIn("can't print these characters", response.json()["error"])
					self.assertIn("characters", response.json()["params"])
		self.assertFalse(Label.objects.exists())
	def test_req_1_6_a_zip_with_drawable_names_still_works(self):
		second = InventoryEntry.objects.create(inventory=self.inventory, type="area", name="Łódź", identifier="GARAGE")
		response = self.labels([self.entry, second], name=True, content="identifier")
		self.assertEqual(response.status_code, 200)
		self.assertEqual(len(zipfile.ZipFile(io.BytesIO(response.content)).namelist()), 2)
	def test_req_1_6_an_unprintable_identifier_has_no_name_code(self):
		with self.assertRaises(LabelError) as error:
			render_label(LabelContent("HTTPS://X.DE/I/URB29/G65JJKS", "東京"), "large", "tze-36-360")
		self.assertIsNone(error.exception.code)
	def test_req_1_6_the_tape_gets_the_invalid_parameter_code(self):
		for option in ("name", "preview"):
			with self.subTest(option=option):
				response = self.labels(**{option: "yes"})
				self.assertEqual(response.status_code, 400)
				self.assertEqual(response.json()["code"], "invalid_parameter")
	def test_an_identifier_with_a_line_break_gets_no_tape_label(self):
		for identifier in ("G65J\nJKS", "G65J\r\nJKS", "G65J\u2028JKS", "G65JJKS\n"):
			with self.subTest(identifier=identifier), self.assertRaises(LabelError):
				render_label(LabelContent("HTTPS://X.DE/I/URB29/G65JJKS", identifier), "large", "tze-36-360")
		self.entry.identifier = "G65J\nJKS"
		self.entry.save()
		response = self.labels(content="identifier")
		self.assertEqual(response.status_code, 400)
		self.assertIn("line break", response.json()["error"])
	def test_req_1_6_a_blank_name_leaves_the_png_as_it_is(self):
		plain = self.png()
		self.entry.name = "   "
		self.entry.save()
		self.assertEqual(self.png(name=True), plain)
