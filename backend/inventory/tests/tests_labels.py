import io
import unicodedata
import zipfile
from math import floor
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from account_auth.models import CustomUser, InstanceSettings
from test_support import CREDENTIAL

from .. import labels
from ..labels import (
	MEDIA,
	QUIET_ZONE,
	LabelContent,
	LabelError,
	qr_matrix,
	render_label,
)
from ..models import Inventory, InventoryEntry, Label

TAPE = MEDIA["tze-36-360"]
FIXED = "niimbot-d110-12-203"
URL = "HTTPS://GO2X.DE/I/URB29/{}"


def render(identifier, layout="large", media="tze-36-360", name=""):
	return render_label(LabelContent(URL.format(identifier), identifier, name), layout, media)


def dark_rows(image, left=0, right=None):
	"""Rows with at least one black dot between left and right."""
	pixels = image.convert("L").load()
	right = image.width if right is None else right
	return [y for y in range(image.height) if any(pixels[x, y] == 0 for x in range(left, right))]


def dark_columns(image):
	pixels = image.convert("L").load()
	return [x for x in range(image.width) if any(pixels[x, y] == 0 for y in range(image.height))]


class LabelRenderingTests(SimpleTestCase):
	def test_labels_cover_the_printable_tape_in_black_and_white(self):
		for media_id, media in MEDIA.items():
			for layout in media.layouts:
				with self.subTest(media=media_id, layout=layout):
					image = render("G65JJKS", layout, media_id).image
					self.assertEqual(image.mode, "1")
					self.assertEqual(image.height, media.print_dots)

	def test_png_carries_the_printer_resolution(self):
		png = labels.label_png(LabelContent(URL.format("G65JJKS"), "G65JJKS"), "large", "tze-36-360")
		image = Image.open(io.BytesIO(png))
		self.assertEqual(tuple(round(value) for value in image.info["dpi"]), (360, 360))

	def test_module_sizes_from_the_test_prints(self):
		# 36 mm tape: version 3 across the tape at 13 dots, version 3 above the identifier at 11 dots
		# (version 2 would get 13 dots there).
		self.assertEqual(labels.module_size_across(29, TAPE), 13)
		self.assertEqual(labels.module_size_with_text_below(29, TAPE, TAPE.dots(labels.MIN_CAP_MM)), 11)
		self.assertEqual(labels.module_size_with_text_below(25, TAPE, TAPE.dots(labels.MIN_CAP_MM)), 13)
		self.assertEqual(render("G65JJKS", "large").image.width, 574)
		self.assertEqual(render("G65JJKS", "compact").image.width, 407)

	def test_narrow_tape_from_the_test_prints(self):
		# 12 mm: H in version 3 at 4 dots; 9 mm: M in version 2 at 4 dots, the narrowest tape for a URL.
		twelve, nine = MEDIA["tze-12-360"], MEDIA["tze-9-360"]
		self.assertEqual(labels.module_size_across(29, twelve, labels.NARROW_EDGE_QUIET_ZONE), 4)
		self.assertLess(labels.module_size_across(29, nine, labels.NARROW_EDGE_QUIET_ZONE), labels.MIN_MODULE_DOTS)
		self.assertEqual(labels.module_size_across(25, nine, labels.NARROW_EDGE_QUIET_ZONE), 4)
		self.assertEqual(render("G65JJKS", "narrow", "tze-12-360").error_correction, "H")
		self.assertEqual(render("G65JJKS", "narrow", "tze-9-360").error_correction, "M")

	def test_each_tape_offers_the_layouts_that_fit(self):
		self.assertEqual(MEDIA["tze-36-360"].layouts, ("large", "compact"))
		# Below or beside the code, the identifier on 24 and 18 mm would get smaller than 3 mm.
		for media_id in ("tze-24-360", "tze-18-360"):
			self.assertEqual(MEDIA[media_id].layouts, ("large", "narrow"))
		for media_id in ("tze-12-360", "tze-9-360"):
			self.assertEqual(MEDIA[media_id].layouts, ("narrow",))
		niimbot = MEDIA["niimbot-d110-12-203"]
		self.assertEqual((niimbot.system, niimbot.width_mm, niimbot.dpi), ("niimbot", 12, 203))
		self.assertEqual((niimbot.tape_dots, niimbot.print_dots), (96, 96))
		self.assertEqual((niimbot.length_mm, niimbot.length_dots), (40, 320))
		self.assertEqual(niimbot.min_module_dots, 3)
		self.assertEqual(niimbot.layouts, ("narrow",))
		self.assertEqual(render("G65JJKS", "narrow", "niimbot-d110-12-203").image.width, 320)
		with self.assertRaises(LabelError):
			render("G65JJKS", "large", "tze-12-360")

	def test_36_mm_tape_gets_the_highest_error_correction_in_both_layouts(self):
		for layout in ("large", "compact"):
			with self.subTest(layout=layout), patch("inventory.labels.qr_matrix", wraps=qr_matrix) as matrix:
				label = render("G65JJKS", layout)
				self.assertEqual(label.error_correction, "H")
				matrix.assert_called_once_with(URL.format("G65JJKS"), "H")

	@patch("inventory.labels.MIN_MODULE_DOTS", 12)
	def test_error_correction_steps_down_until_the_modules_are_large_enough(self):
		# Above the identifier, H and Q need version 3 at 11 dots; M fits version 2 at 13 dots.
		with patch("inventory.labels.qr_matrix", wraps=qr_matrix) as matrix:
			label = render("G65JJKS", "compact")
		self.assertEqual(label.error_correction, "M")
		self.assertEqual([call.args[1] for call in matrix.call_args_list], ["H", "Q", "M"])
		self.assertEqual(label.image.width, 25 * 13 + 2 * QUIET_ZONE * 13)
		# Across the tape, H still gets 13 dots.
		self.assertEqual(render("G65JJKS", "large").error_correction, "H")

	@patch("inventory.labels.MIN_MODULE_DOTS", 14)
	def test_code_that_fits_at_no_level_is_an_error(self):
		with self.assertRaises(LabelError):
			render("G65JJKS", "compact")

	def test_compact_label_holds_the_qr_code_in_whole_dots(self):
		value = URL.format("YZM0S0Q")
		image = render("YZM0S0Q", "compact").image.convert("L")
		matrix = qr_matrix(value, "H")
		dots = 11
		left, top = QUIET_ZONE * dots, max(QUIET_ZONE * dots, TAPE.offset) - TAPE.offset
		pixels = image.load()
		for row, cells in enumerate(matrix):
			for col, dark in enumerate(cells):
				# Both corners of each module, so a module that's one dot off fails.
				for dx, dy in ((0, 0), (dots - 1, dots - 1)):
					self.assertEqual(pixels[left + col * dots + dx, top + row * dots + dy] == 0, dark, (row, col))

	def test_large_label_turns_the_identifier_along_the_tape(self):
		image = render("G65JJKS", "large").image
		# Code at the start, identifier after it: the last quarter of the label holds only text.
		self.assertGreater(image.width, image.height)
		self.assertTrue(dark_rows(image, left=image.width * 3 // 4))

	def test_text_keeps_a_dot_of_air_to_the_tape_edge(self):
		# A tail of Q or an accent cut off by the edge of the printable tape would leave black dots
		# in its first or last row.
		for media_id, media in MEDIA.items():
			for layout in media.layouts:
				for identifier, name in (("YZM0S0Q", ""), ("QMVKKK8", "Öl Äpfel gjpy")):
					with self.subTest(media=media_id, layout=layout, name=name):
						rows = dark_rows(render(identifier, layout, media_id, name).image)
						self.assertGreater(min(rows), 0)
						self.assertLess(max(rows), media.print_dots - 1)

	def test_compact_identifiers_with_and_without_q_look_the_same(self):
		# The code leaves room for the tail of Q, so every identifier gets the same size and position.
		text_top = max(QUIET_ZONE * 11, TAPE.offset) - TAPE.offset + 29 * 11 + QUIET_ZONE * 11

		def text(identifier):
			with patch("inventory.labels.font", wraps=labels.font) as font:
				image = render(identifier, "compact").image
			pixels = image.convert("L").load()
			rows = [y for y in range(text_top, image.height) if any(pixels[x, y] == 0 for x in range(image.width))]
			return image.size, font.call_args.args[0], min(rows)

		self.assertEqual(text("G65JJKS"), text("YZM0S0Q"))

	def test_narrow_identifier_stops_growing_on_wider_tape(self):
		limit = floor(MEDIA["tze-24-360"].dots(labels.MAX_IDENTIFIER_CAP_MM) / labels.CAP_HEIGHT)
		for media_id, expected in (("tze-24-360", limit), ("tze-18-360", limit), ("tze-12-360", 75)):
			with self.subTest(media=media_id), patch("inventory.labels.draw_lines", wraps=labels.draw_lines) as lines:
				label = render("G65JJKS", "narrow", media_id)
				self.assertEqual(lines.call_args.args[2], expected)
				self.assertEqual(label.error_correction, "H")

	def test_text_the_font_cannot_print_is_refused(self):
		with self.assertRaisesMessage(LabelError, "name: 工具"):
			render("G65JJKS", name="Kitchen 工具")
		with self.assertRaisesMessage(LabelError, "code: 工"):
			render("工工", "compact")
		# Accents, Cyrillic and the ellipsis are in the font.
		render("G65JJKS", name="Äpfel, Жук …")

	def test_zip_avoids_file_names_that_windows_cannot_hold(self):
		contents = [LabelContent(URL.format(code), code) for code in ("CON", "com1", "Box", "BOX")]
		archive = zipfile.ZipFile(io.BytesIO(labels.labels_zip(contents, "large", "tze-36-360")))
		self.assertEqual(archive.namelist(), ["CON_.png", "com1_.png", "Box.png", "BOX-2.png"])

	def test_accents_stay_out_of_the_quiet_zone(self):
		for identifier in ("\u00c1123456", "\u00c4\u00d6\u00dc1234"):
			with self.subTest(layout="large", identifier=identifier):
				matrix, dots, _ = labels.fit_code(URL.format(identifier), lambda count: labels.module_size_across(count, TAPE))
				end = (QUIET_ZONE + len(matrix)) * dots
				columns = dark_columns(render(identifier, "large").image)
				self.assertFalse(set(columns) & set(range(end, end + QUIET_ZONE * dots)))
			with self.subTest(layout="compact", identifier=identifier):
				image = render(identifier, "compact").image
				# The code is the upper part, its modules start after the quiet zone on the left.
				rows = dark_rows(image)
				dots = dark_columns(image)[0] // QUIET_ZONE
				end = max(QUIET_ZONE * dots, TAPE.offset) - TAPE.offset + image.width - 2 * QUIET_ZONE * dots
				self.assertFalse(set(rows) & set(range(end, end + QUIET_ZONE * dots)))

	def test_a_combining_mark_stays_with_its_letter(self):
		self.assertEqual(labels.identifier_lines("ABCA\u0301EF"), ["ABCA\u0301", "EF"])

	def test_a_combining_mark_after_a_hyphen_does_not_start_a_line(self):
		name = "Kitchen shelf A-\u0301Bcdefghijklmnopqrstuvwxyzabcdefgh"
		lines = labels.name_lines(name, 60, TAPE)
		self.assertFalse(unicodedata.combining(lines[1][0]), lines)

	def test_a_name_that_fits_two_lines_is_not_cut_off(self):
		name = "aaa-aaaaaaaaaaaaaa-aaaa"
		lines = labels.name_lines(name, 78, TAPE)
		self.assertEqual("".join(lines), name)
		self.assertEqual(len(lines), 2)

	def test_zip_names_the_label_that_failed(self):
		contents = [LabelContent(URL.format("G65JJKS"), "G65JJKS"), LabelContent(URL.format("YZM0S0Q"), "YZM0S0Q", "工具")]
		with self.assertRaisesMessage(LabelError, "YZM0S0Q: "):
			labels.labels_zip(contents, "large", "tze-36-360")

	def test_narrow_label_breaks_a_grouped_label_code_between_groups(self):
		self.assertEqual(labels.identifier_lines("G65J-JKSX", label_code=True), ["G65J", "JKSX"])
		self.assertEqual(labels.identifier_lines("G6-5J-JK-SX", label_code=True), ["G6-5J", "JK-SX"])
		self.assertEqual(labels.identifier_lines("G65JJKSX"), ["G65J", "JKSX"])
		self.assertEqual(labels.identifier_lines("G65JJKS"), ["G65J", "JKS"])
		self.assertEqual(labels.identifier_lines("AB12"), ["AB12"])

	def test_narrow_label_keeps_the_hyphen_of_an_identifier(self):
		# Lookup by identifier keeps hyphens, so ABC-DE printed as ABC above DE would not be found.
		self.assertEqual(labels.identifier_lines("ABC-DE"), ["ABC-", "DE"])
		self.assertEqual(labels.identifier_lines("SHELF-A-12"), ["SHELF-", "A-12"])

	def test_narrow_label_puts_the_identifier_in_two_lines(self):
		with patch("inventory.labels.draw_lines", wraps=labels.draw_lines) as lines:
			render("G65JJKS", "narrow", "tze-12-360")
		self.assertEqual(lines.call_args.args[1], ["G65J", "JKS"])

	def test_long_identifiers_get_smaller_text_not_a_larger_label(self):
		short = render("G65JJKS", "compact").image
		long = render_label(LabelContent(URL.format("G65JJKSX"), "OLD-IDENTIFIER"), "compact", "tze-36-360").image
		self.assertEqual(short.width, long.width)

	def test_name_makes_the_label_longer(self):
		for media_id, media in MEDIA.items():
			for layout in media.layouts:
				with self.subTest(media=media_id, layout=layout):
					without = render("G65JJKS", layout, media_id).image
					named = render("G65JJKS", layout, media_id, "Kitchen cables").image
					self.assertEqual(named.height, without.height)
					if media.length_dots is not None:
						# A fixed length stays as it is: the code and both texts share the label.
						self.assertEqual(named.width, without.width)
						self.assertNotEqual(named.tobytes(), without.tobytes())
						continue
					self.assertGreater(named.width, without.width)
					# The label itself stays as it was, the name comes after it.
					box = (0, 0, without.width, without.height)
					self.assertEqual(list(named.crop(box).getdata()), list(without.crop(box).getdata()))

	def test_blank_name_leaves_the_label_as_it_is(self):
		self.assertEqual(render("G65JJKS", name="   ").image.size, render("G65JJKS").image.size)

	def test_name_wraps_into_two_lines_for_a_shorter_label(self):
		self.assertEqual(labels.name_lines("Kitchen cables", 75, TAPE), ["Kitchen", "cables"])
		self.assertEqual(labels.name_lines("  Toolbox  ", 75, TAPE), ["Toolbox"])
		self.assertEqual(labels.name_lines("a-b kitchen", 78, TAPE), ["a-b", "kitchen"])

	def test_long_name_ends_in_an_ellipsis(self):
		lines = labels.name_lines("Large box with Christmas decorations and fairy lights from the cellar", 75, TAPE)
		characters = int(TAPE.dots(labels.MAX_NAME_LINE_MM) / (labels.ADVANCE * 75))
		self.assertEqual(len(lines), 2)
		self.assertTrue(lines[1].endswith("…"))
		self.assertTrue(all(len(line) <= characters for line in lines))

	def test_long_word_that_fits_in_two_lines_is_broken_not_cut_off(self):
		characters = int(TAPE.dots(labels.MAX_NAME_LINE_MM) / (labels.ADVANCE * 75))
		word = "X" * (2 * characters)
		self.assertEqual(labels.name_lines(word, 75, TAPE), [word[:characters], word[characters:]])

	def test_name_has_the_same_size_on_every_label_of_a_tape(self):
		sizes = set()
		for name in ("Kitchen cables", "Öl", "gjpy"):
			with patch("inventory.labels.font", wraps=labels.font) as font:
				render("G65JJKS", name=name)
			sizes.add(font.call_args.args[0])
		self.assertEqual(len(sizes), 1)

	def fixed(self, identifier="G65JJKS", name=""):
		"""A label with a fixed length, and the lines and font size of each text drawn on it.

		The code is the same for every identifier, so the room beside it is too.
		"""
		with patch("inventory.labels.draw_lines", wraps=labels.draw_lines) as lines:
			image = render_label(LabelContent(URL.format("G65JJKS"), identifier, name), "narrow", FIXED).image
		self.assertEqual(image.size, (320, 96))
		return image, [call.args[1:3] for call in lines.call_args_list]

	def test_fixed_length_shrinks_the_name_beside_the_identifier(self):
		for name, lines in (("Box", ["Box"]), ("Kabel", ["Kabel"]), ("Kitchen cables", ["Kitchen", "cables"])):
			with self.subTest(name=name):
				(identifier, identifier_size), (drawn, name_size) = self.fixed(name=name)[1]
				self.assertEqual((identifier, drawn), (["G65J", "JKS"], lines))
				# Both get smaller together, so the identifier stays the larger one.
				self.assertEqual(identifier_size - name_size, 5)
				self.assertGreaterEqual(
					name_size * labels.CAP_HEIGHT, MEDIA[FIXED].dots(labels.MIN_NAME_CAP_MM)
				)

	def test_fixed_length_puts_a_long_name_below_the_identifier(self):
		for name, lines in (
			("Schraubendreher", ["Schraubendreher"]),
			("Raspberry Pi 4 Model B 8 GB", ["Raspberry Pi 4", "Model B 8 GB"]),
		):
			with self.subTest(name=name):
				(identifier, _), (drawn, name_size) = self.fixed(name=name)[1]
				self.assertEqual((identifier, drawn), (["G65JJKS"], lines))
				self.assertGreaterEqual(name_size * labels.CAP_HEIGHT * 25.4 / MEDIA[FIXED].dpi, labels.MIN_NAME_CAP_MM)
		long_name = "M" * 255
		with self.subTest(name="long name"):
			(identifier, _), (drawn, name_size) = self.fixed(name=long_name)[1]
			self.assertEqual(identifier, ["G65JJKS"])
			self.assertEqual(len(drawn), 2)
			self.assertTrue(drawn[-1].endswith("…"))
			self.assertTrue(long_name.startswith("".join(drawn)[:-1]))
			self.assertGreaterEqual(name_size * labels.CAP_HEIGHT * 25.4 / MEDIA[FIXED].dpi, labels.MIN_NAME_CAP_MM)

	def test_fixed_length_keeps_a_name_below_the_identifier_off_the_edges(self):
		edge = MEDIA[FIXED].dots(labels.MIN_STACK_EDGE_MM)
		for name in ("Schraubendreher", "Raspberry Pi 4 Model B 8 GB", "Öl für Kettensäge und Übergänge", "M" * 255):
			with self.subTest(name=name[:12]):
				image, texts = self.fixed(name=name)
				self.assertEqual(texts[0][0], ["G65JJKS"])
				# The columns after the code, which is in the middle of the label anyway.
				start = min(dark_columns(image)) + 70
				rows = [row for row in range(image.height) if any(image.getpixel((column, row)) == 0 for column in range(start, image.width))]
				self.assertGreaterEqual(min(rows), edge)
				self.assertGreaterEqual(image.height - 1 - max(rows), edge)

	def test_fixed_length_cuts_a_name_off_beside_an_identifier_of_two_lines(self):
		(identifier, _), (name, _) = self.fixed("ABCDEFGHIJKLMNOPQR", "Kitchen cables")[1]
		self.assertEqual(identifier, ["ABCDEFGHI", "JKLMNOPQR"])
		self.assertTrue(name[-1].endswith("…"))

	def test_fixed_length_leaves_a_name_off_that_has_no_room(self):
		long = "ABCDEFGHIJKLMNOPQRSTUVWXYZ1234"
		plain, _ = self.fixed(long)
		named, texts = self.fixed(long, "Kitchen cables")
		self.assertEqual(len(texts), 1)
		self.assertEqual(named.tobytes(), plain.tobytes())

	def test_fixed_length_keeps_identifiers_readable(self):
		for identifier, lines in (
			("G65JJKS", 1), ("WERKZEUG-01", 2), ("ABCDEFGHIJKLMNOP", 2),
			("ABCDEFGHIJKLMNOPQRSTUVWXYZ1234", 2), ("ABCDEFGHIJKLMNOPQRSTUVWXYZ12-3", 2),
		):
			with self.subTest(identifier=identifier):
				_, texts = self.fixed(identifier)
				self.assertEqual(len(texts[0][0]), lines)
				if lines == 1:
					self.assertGreaterEqual(
						texts[0][1] * labels.CAP_HEIGHT, MEDIA[FIXED].dots(labels.MIN_CAP_MM)
					)
		with self.assertRaisesMessage(LabelError, "The identifier doesn't fit on this label."):
			self.fixed("A" * 1000)

	def test_fixed_length_spaces_the_code_and_the_texts_evenly(self):
		minimum = MEDIA[FIXED].dots(labels.MIN_FIXED_GAP_MM)
		for identifier in ("G65JJKS", "WERKZEUG-01", "ABCDEFGHIJKLMNOPQRSTUVWXYZ12-3"):
			for name in ("", "Box", "Kitchen cables", "M" * 255):
				with self.subTest(identifier=identifier, name=name[:6]):
					dark = dark_columns(self.fixed(identifier, name)[0])
					columns = [min(dark), 319 - max(dark)]
					self.assertGreaterEqual(columns[0], minimum)
					# The last letter may reach a dot or two past its advance.
					self.assertGreaterEqual(columns[1], minimum - 2)

	def test_zip_names_files_after_the_identifiers(self):
		contents = [LabelContent("a", "G65JJKS"), LabelContent("b", "G65JJKS"), LabelContent("c", "a/b ü")]
		archive = zipfile.ZipFile(io.BytesIO(labels.labels_zip(contents, "compact", "tze-36-360")))
		self.assertEqual(archive.namelist(), ["G65JJKS.png", "G65JJKS-2.png", "a_b_.png"])


@override_settings(APP_URL="https://inventory.example", SCAN_BASE_URL="")
class LabelPrinterViewTests(TestCase):
	def setUp(self):
		self.user = CustomUser.objects.create_user(username="labels", password=CREDENTIAL)
		self.inventory = Inventory.objects.create(name="Home", identifier="URB29")
		self.user.inventories.add(self.inventory)
		self.entry = InventoryEntry.objects.create(inventory=self.inventory, type="area", name="Kitchen", identifier="G65JJKS")
		self.client = APIClient()
		self.client.force_authenticate(self.user)

	def labels(self, uuids=None, **options):
		uuids = [str(self.entry.uuid)] if uuids is None else uuids
		return self.client.post("/api/codes/label-printer/", {"uuids": uuids, **options}, format="json")

	def test_a_body_that_is_no_object_is_a_bad_request(self):
		for body in ([], ["uuids"], "uuids", 1):
			with self.subTest(body=body):
				response = self.client.post("/api/codes/label-printer/", body, format="json")
				self.assertEqual(response.status_code, 400)
				self.assertEqual(response.data["code"], "validation_error")

	def test_more_labels_than_the_limit_are_refused(self):
		uuids = [str(self.entry.uuid)] * (labels.MAX_LABELS + 1)
		with patch("inventory.views.render_label") as render_mock:
			response = self.labels(uuids)
		self.assertEqual(response.status_code, 400)
		render_mock.assert_not_called()

	def test_one_entry_gives_a_png(self):
		with patch("inventory.views.render_label", wraps=labels.render_label) as render_mock:
			response = self.labels(layout="compact", content="identifier")
		self.assertEqual(response.status_code, 200)
		self.assertEqual(response["Content-Type"], "image/png")
		self.assertEqual(response["X-Label-Error-Correction"], "H")
		render_mock.assert_called_once_with(
			LabelContent("HTTPS://INVENTORY.EXAMPLE/I/URB29/G65JJKS", "G65JJKS"), "compact", "tze-36-360",
		)
		self.assertEqual(Image.open(io.BytesIO(response.content)).height, TAPE.print_dots)

	def test_defaults_are_36_mm_and_its_first_layout(self):
		with patch("inventory.views.render_label", wraps=labels.render_label) as render_mock:
			self.assertEqual(self.labels().status_code, 200)
		self.assertEqual(render_mock.call_args.args[1:], ("large", "tze-36-360"))

	def test_narrow_tape_defaults_to_its_own_layout(self):
		with patch("inventory.views.render_label", wraps=labels.render_label) as render_mock:
			self.assertEqual(self.labels(media="tze-9-360").status_code, 200)
		self.assertEqual(render_mock.call_args.args[1:], ("narrow", "tze-9-360"))

	def test_name_is_printed_only_when_asked_for(self):
		with patch("inventory.views.render_label", wraps=labels.render_label) as render_mock:
			self.labels()
			self.labels(name=True)
		self.assertEqual([call.args[0].name for call in render_mock.call_args_list], ["", "Kitchen"])

	def test_qr_code_follows_the_instance_setting(self):
		InstanceSettings.objects.update_or_create(pk=1, defaults={"qr_codes_include_url": False})
		with patch("inventory.views.render_label", wraps=labels.render_label) as render_mock:
			self.labels(content="identifier")
		self.assertEqual(render_mock.call_args.args[0].value, "G65JJKS")

	def test_several_entries_give_a_zip(self):
		other = InventoryEntry.objects.create(inventory=self.inventory, type="area", name="Other", identifier="YZM0S0Q")
		response = self.labels([str(self.entry.uuid), str(other.uuid)], name=True, content="identifier")
		self.assertEqual(response.status_code, 200)
		self.assertEqual(response["Content-Type"], "application/zip")
		self.assertEqual(zipfile.ZipFile(io.BytesIO(response.content)).namelist(), ["G65JJKS.png", "YZM0S0Q.png"])

	def test_rejects_unknown_options(self):
		self.assertEqual(self.labels(layout="huge").status_code, 400)
		self.assertEqual(self.labels(media="tze-6-360").status_code, 400)
		self.assertEqual(self.labels(media="tze-12-360", layout="large").status_code, 400)
		self.assertEqual(self.labels(name="yes").status_code, 400)
		self.assertEqual(self.labels(content="name").status_code, 400)
		self.assertEqual(self.labels(grouping="3-5").status_code, 400)
		self.assertEqual(self.labels(preview="yes").status_code, 400)
		self.assertFalse(Label.objects.exists())
		self.assertEqual(self.labels([]).status_code, 400)

	def test_label_code_is_created_and_printed_in_the_inventory_grouping(self):
		with patch("inventory.views.render_label", wraps=labels.render_label) as render_mock:
			self.assertEqual(self.labels().status_code, 200)
		code = Label.objects.get(entry=self.entry).code
		content = render_mock.call_args.args[0]
		self.assertEqual(content.value, f"HTTPS://INVENTORY.EXAMPLE/I/{code}")
		self.assertEqual(content.identifier, f"{code[:4]}-{code[4:]}")
		self.assertTrue(content.label_code)

	def test_grouping_can_be_changed_for_one_print(self):
		label = Label.objects.create(entry=self.entry, code="G65JJKSX")
		with patch("inventory.views.render_label", wraps=labels.render_label) as render_mock:
			self.labels(grouping="2-2-2-2")
			self.labels(grouping="none")
		self.assertEqual([call.args[0].identifier for call in render_mock.call_args_list], ["G6-5J-JK-SX", label.code])

	def test_preview_creates_no_label_code(self):
		with patch("inventory.views.render_label", wraps=labels.render_label) as render_mock:
			response = self.labels(preview=True)
		self.assertEqual(response.status_code, 200)
		self.assertFalse(Label.objects.exists())
		# A sample code in the inventory's grouping, as long as a real one, so the preview has the real size.
		sample = render_mock.call_args.args[0]
		self.assertRegex(sample.identifier, r"^[0-9A-Z]{4}-[0-9A-Z]{4}$")
		self.assertEqual(sample.value, "HTTPS://INVENTORY.EXAMPLE/I/" + sample.identifier.replace("-", ""))
		self.assertTrue(sample.label_code)

	def test_preview_shows_an_existing_label_code(self):
		Label.objects.create(entry=self.entry, code="G65JJKSX")
		with patch("inventory.views.render_label", wraps=labels.render_label) as render_mock:
			self.labels(preview=True)
		self.assertEqual(render_mock.call_args.args[0].identifier, "G65J-JKSX")

	@patch("inventory.labels.MIN_MODULE_DOTS", 100)
	def test_label_that_does_not_fit_is_a_bad_request(self):
		self.assertEqual(self.labels().status_code, 400)
		# Checked with a sample code first, so no label code is stored for a label that can't be printed.
		self.assertFalse(Label.objects.exists())

	def test_name_the_font_cannot_print_creates_no_label_code(self):
		self.entry.name = "工具"
		self.entry.save()
		response = self.labels(name=True)
		self.assertEqual(response.status_code, 400)
		self.assertEqual(response.data["code"], "label_name_unprintable")
		self.assertIn("工具", response.data["detail"])
		self.assertIn("G65JJKS", response.data["detail"])
		self.assertFalse(Label.objects.exists())

	def test_name_normalization_is_checked_before_creating_a_label_code(self):
		self.entry.name = "C\u0301\u0327"
		self.entry.save()
		response = self.labels(name=True)
		self.assertEqual(response.status_code, 400)
		self.assertEqual(response.data["code"], "label_name_unprintable")
		self.assertFalse(Label.objects.exists())

	def test_entries_of_other_inventories_are_rejected(self):
		other = InventoryEntry.objects.create(inventory=Inventory.objects.create(name="Other"), type="area", name="Area")
		response = self.labels([str(other.uuid)])
		self.assertEqual(response.status_code, 400)
		self.assertEqual(response.data["params"]["uuids"], [str(other.uuid)])

	def test_needs_a_login(self):
		response = APIClient().post("/api/codes/label-printer/", {"uuids": [str(self.entry.uuid)]}, format="json")
		self.assertIn(response.status_code, (401, 403))

	def test_options_list_the_tapes_and_their_layouts(self):
		response = self.client.get("/api/codes/label-printer/options/")
		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["default_media"], "tze-36-360")
		self.assertEqual(response.data["max_labels"], labels.MAX_LABELS)
		media = {item["id"]: item for item in response.data["media"]}
		self.assertEqual(list(media), ["tze-36-360", "tze-24-360", "tze-18-360", "tze-12-360", "tze-9-360", "niimbot-d110-12-203"])
		self.assertEqual(media["tze-12-360"], {"id": "tze-12-360", "system": "tze", "width_mm": 12, "dpi": 360, "layouts": ["narrow"]})
		self.assertEqual(media["niimbot-d110-12-203"], {"id": "niimbot-d110-12-203", "system": "niimbot", "width_mm": 12, "dpi": 203, "length_mm": 40, "name": "Niimbot 12 mm × 40 mm (203 dpi)", "layouts": ["narrow"]})
