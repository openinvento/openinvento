import re
import uuid
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from account_auth.models import CustomUser, UserAPIKey
from test_support import CREDENTIAL

from .. import contents_list
from ..contents_list import (
    MAX_CODES_PER_ROW,
    TEXTS,
    contents,
    font_for,
    printable,
    rows_of,
)
from ..label_codes import format_label_code, get_or_create_label
from ..models import (
    ArticleCategory,
    ArticleFieldValue,
    CategoryField,
    Inventory,
    InventoryEntry,
    Label,
)


class ContentsListTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username="contents", password=CREDENTIAL)
        self.inventory = Inventory.objects.create(name="Home")
        self.inventory.users.add(self.user)
        self.area = self.entry("Attic", "area")
        self.shelf = self.entry("Shelf", "shelf", self.area)
        self.box = self.entry("Camping", "box", self.shelf)
        self.inner = self.entry("Cooking", "box", self.box)
        self.tent = self.entry("Tent", "article", self.box, quantity=2)
        self.stove = self.entry("Stove", "article", self.inner, quantity=3)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def entry(self, name, kind, parent=None, inventory=None, **fields):
        return InventoryEntry.objects.create(
            name=name, type=kind, parent=parent, inventory=inventory or self.inventory, **fields
        )

    def url(self, entry):
        return f"/api/entries/{entry.uuid}/contents-pdf/"

    def post(self, entry, **options):
        return self.client.post(self.url(entry), options, format="json")

    def printed(self, entry, **options):
        """The PDF's response, and every text that was put into it."""
        texts = []
        original = contents_list.paragraph

        def record(text, *args, **kwargs):
            texts.append(text)
            return original(text, *args, **kwargs)

        with patch.object(contents_list, "paragraph", record):
            response = self.post(entry, **options)
        self.assertEqual(response.status_code, 200)
        return b"".join(response.streaming_content), texts

    def names(self, container, **options):
        return [(level, entry.name) for level, entry in contents(container, **options)]

    def test_entries_are_followed_by_their_own_contents(self):
        self.assertEqual(
            self.names(self.area),
            [(0, "Shelf"), (1, "Camping"), (2, "Tent"), (2, "Cooking"), (3, "Stove")],
        )
        self.assertEqual(self.names(self.box), [(0, "Tent"), (0, "Cooking"), (1, "Stove")])

    def test_first_level_only(self):
        self.assertEqual(self.names(self.box, first_level_only=True), [(0, "Tent"), (0, "Cooking")])

    def test_articles_come_first_and_names_ignore_case(self):
        self.entry("axe", "article", self.box)
        self.entry("Zip ties", "article", self.box)
        names = [name for _, name in self.names(self.box, first_level_only=True)]
        self.assertEqual(names, ["axe", "Tent", "Zip ties", "Cooking"])

    def test_more_entries_need_no_more_queries(self):
        with self.assertNumQueries(3):
            contents(self.box)
        for number in range(10):
            self.entry(f"Cup {number}", "article", self.inner)
        with self.assertNumQueries(3):
            rows = contents(self.box)
            for _, entry in rows:
                contents_list.entry_code(entry)

    def test_pdf_lists_name_quantity_and_code(self):
        label = get_or_create_label(self.tent)
        pdf, texts = self.printed(self.box)
        self.assertTrue(pdf.startswith(b"%PDF"))
        container_code = format_label_code(Label.objects.get(entry=self.box).code, self.inventory.label_code_grouping)
        self.assertEqual(texts[:3], ["Camping", container_code, f"As of {timezone.localdate().isoformat()}"])
        self.assertEqual(texts[3:6], ["Name", "Quantity", "Code"])
        self.assertEqual(texts[6:9], ["Tent", "2", format_label_code(label.code, self.inventory.label_code_grouping)])
        # A container has no quantity.
        self.assertEqual(texts[9:11], ["Cooking", self.inner.identifier])

    def rows(self, container):
        # Equal names are sorted by their random identifiers, so any of their spellings can come first.
        return [(entries[0].name.strip().lower(), len(entries)) for _, entries in rows_of(contents(container))]

    def test_equal_articles_share_a_row_with_all_codes(self):
        box = self.entry("Light", "box", self.area)
        lamps = [self.entry(name, "article", box) for name in ("Headlamp", "Headlamp", "headlamp", "Headlamp ")]
        self.entry("Sleeping bag", "article", box, quantity=3)
        codes = {format_label_code(get_or_create_label(lamp).code, self.inventory.label_code_grouping) for lamp in lamps}
        self.assertEqual(self.rows(box), [("headlamp", 4), ("sleeping bag", 1)])
        texts = self.printed(box)[1]
        self.assertEqual(texts[7], "4")
        self.assertEqual(set(texts[8:12]), codes)
        self.assertEqual(texts[12:14], ["Sleeping bag", "3"])

    def test_only_equal_articles_share_a_row(self):
        tools = ArticleCategory.objects.create(name="Tools", inventory=self.inventory)
        # Every new inventory has this field for all categories.
        maker = CategoryField.objects.get(key="manufacturer", inventory=self.inventory, category=None)
        box = self.entry("Light", "box", self.area)
        self.entry("Lamp", "article", box)
        self.entry("Lamp", "article", box, quantity=2)
        self.entry("Lamp", "article", box, quantity=0)
        self.entry("Lamp", "article", box, category=tools)
        for value in ("Petzl", " petzl", "Ledlenser", 5):
            ArticleFieldValue.objects.create(entry=self.entry("Lamp", "article", box), field=maker, value=value)
        inner = self.entry("Lamp", "box", box)
        self.entry("Lamp", "box", box)
        self.entry("Lamp", "article", inner)
        # Together: the two by Petzl, and the two without a manufacturer that is text.
        self.assertEqual(sorted(count for _, count in self.rows(box)), [1] * 7 + [2, 2])

    def test_a_manufacturer_field_of_the_category(self):
        tools = ArticleCategory.objects.create(name="Tools", inventory=self.inventory)
        maker = CategoryField.objects.create(
            key="manufacturer", label="Manufacturer", inventory=self.inventory, category=tools
        )
        box = self.entry("Light", "box", self.area)
        for value in ("Petzl", "Petzl", "Ledlenser"):
            lamp = self.entry("Lamp", "article", box, category=tools)
            ArticleFieldValue.objects.create(entry=lamp, field=maker, value=value)
        self.assertEqual(sorted(self.rows(box)), [("lamp", 1), ("lamp", 2)])

    def test_many_equal_articles_fit_on_every_page_size(self):
        box = self.entry("Light", "box", self.area)
        for _ in range(2 * MAX_CODES_PER_ROW + 1):
            self.entry("Lamp", "article", box)
        self.assertEqual(self.rows(box), [("lamp", MAX_CODES_PER_ROW), ("lamp", MAX_CODES_PER_ROW), ("lamp", 1)])
        for size in contents_list.PAGE_SIZES:
            with self.subTest(size=size):
                self.assertTrue(self.printed(box, size=size)[0].startswith(b"%PDF"))

    def test_rows_need_one_query_at_most(self):
        listed = contents(self.box)
        with self.assertNumQueries(0):
            rows_of(listed)
        for _ in range(3):
            self.entry("Lamp", "article", self.box)
            self.entry("Rope", "article", self.box)
        listed = contents(self.box)
        with self.assertNumQueries(1):
            rows_of(listed)

    def test_only_the_container_gets_a_label_code(self):
        self.post(self.box)
        self.post(self.box)
        self.assertEqual(list(Label.objects.values_list("entry", flat=True)), [self.box.pk])

    def test_page_sizes(self):
        for size, box in (("a4", (595, 841)), ("a5", (419, 595)), ("letter", (612, 792))):
            with self.subTest(size=size):
                pdf, _ = self.printed(self.box, size=size)
                media_box = re.search(rb"/MediaBox \[ 0 0 ([\d.]+) ([\d.]+) \]", pdf)
                self.assertEqual(tuple(int(float(value)) for value in media_box.groups()), box)

    def test_long_list_has_several_pages(self):
        for number in range(120):
            self.entry(f"Article {number}", "article", self.box)
        pdf, _ = self.printed(self.box)
        self.assertGreater(int(re.search(rb"/Count (\d+)", pdf).group(1)), 1)

    def test_long_names_and_deep_nesting_fit_on_every_page_size(self):
        parent = self.box
        for level in range(25):
            parent = self.entry(f"{level:02}" + "W" * 253, "box", parent)
        for size in contents_list.PAGE_SIZES:
            for images in (False, True):
                with self.subTest(size=size, images=images):
                    pdf, _ = self.printed(self.box, size=size, images=images)
                    self.assertTrue(pdf.startswith(b"%PDF"))

    def test_fixed_texts_follow_lang(self):
        for lang, expected in (("de", "Anzahl"), ("es", "Cantidad"), ("fr", "Quantité"), ("DE", "Anzahl")):
            with self.subTest(lang=lang):
                self.assertIn(expected, self.printed(self.box, lang=lang)[1])
        for lang in ("xx", "", None, ["de"], {"de": 1}):
            with self.subTest(lang=lang):
                self.assertIn("Quantity", self.printed(self.box, lang=lang)[1])

    def test_every_language_has_every_text(self):
        for lang, texts in TEXTS.items():
            with self.subTest(lang=lang):
                self.assertEqual(texts.keys(), TEXTS["en"].keys())
                self.assertIn("{date}", texts["as_of"])
                for text in texts.values():
                    self.assertEqual(printable(text), text)

    def test_empty_container(self):
        self.assertIn(TEXTS["en"]["empty"], self.printed(self.entry("Empty", "box", self.area))[1])

    def test_names_are_text_and_never_markup(self):
        name = '<img src="http://127.0.0.1/x.png"/> <b>Nuts & bolts'
        self.entry(name, "article", self.box)
        self.assertIn(name, self.printed(self.box)[1])
        self.assertEqual(contents_list.paragraph(name, 10).getPlainText(), name)

    def test_characters_without_glyph_are_replaced_and_explained(self):
        self.assertEqual(printable("工具 box"), "?? box")
        self.assertNotIn(TEXTS["en"]["unprintable"], self.printed(self.box)[1])
        self.entry("工具 box", "article", self.box)
        texts = self.printed(self.box)[1]
        self.assertIn("?? box", texts)
        self.assertIn(TEXTS["en"]["unprintable"], texts)

    def test_names_outside_latin_1_use_the_label_font(self):
        self.assertEqual(font_for("Größe €"), "Helvetica")
        self.assertEqual(font_for("Łódź"), contents_list.PDF_NAME_FONT_NAME)

    def test_invalid_options(self):
        for options in (
            {"size": "a3"}, {"size": None}, {"first_level_only": "yes"}, {"first_level_only": None},
            {"images": "yes"}, {"images": 1}, {"images": None},
        ):
            with self.subTest(options=options):
                response = self.post(self.box, **options)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "invalid_parameter")
        self.assertEqual(self.client.post(self.url(self.box), [], format="json").status_code, 400)
        self.assertFalse(Label.objects.exists())

    def test_articles_and_unknown_entries_are_not_found(self):
        self.assertEqual(self.post(self.tent).status_code, 404)
        self.assertEqual(self.client.post(f"/api/entries/{uuid.uuid4()}/contents-pdf/").status_code, 404)

    def test_entry_of_another_inventory_is_not_found(self):
        area = self.entry("Theirs", "area", inventory=Inventory.objects.create(name="Other"))
        self.assertEqual(self.post(area).status_code, 404)
        self.assertFalse(Label.objects.exists())

    def test_login_or_api_key_is_required(self):
        client = APIClient()
        self.assertEqual(client.post(self.url(self.box)).status_code, 401)
        _, secret = UserAPIKey.objects.create_key(name="printer", user=self.user)
        client.credentials(HTTP_AUTHORIZATION=f"Api-Key {secret}")
        self.assertEqual(client.post(self.url(self.box)).status_code, 200)
