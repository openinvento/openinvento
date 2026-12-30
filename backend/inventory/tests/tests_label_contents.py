from django.test import TestCase, override_settings
from rest_framework.exceptions import APIException

from ..label_codes import get_or_create_label
from ..label_contents import (
    LabelOptions,
    make_labels,
    read_label_options,
    read_label_uuids,
)
from ..labels import MAX_LABELS, LabelError, render_label
from ..models import Inventory, InventoryEntry, Label

OPTIONS = LabelOptions("tze-36-360", "large")
WITH_NAME = LabelOptions("tze-36-360", "large", name=True)


@override_settings(APP_URL="https://inventory.example")
class MakeLabelsTests(TestCase):
    def setUp(self):
        self.inventory = Inventory.objects.create(name="Workshop", label_code_grouping="2-2-2-2")
        self.drill, self.saw = (
            InventoryEntry.objects.create(name=name, type="article", inventory=self.inventory) for name in ("Drill", "Saw")
        )

    def test_one_label_for_each_entry_in_their_order(self):
        labels = make_labels([self.saw, self.drill, self.saw], WITH_NAME, False)
        saw, drill = (Label.objects.get(entry=entry).code for entry in (self.saw, self.drill))
        self.assertEqual([label.value for label in labels], [saw, drill, saw])
        self.assertEqual([label.name for label in labels], ["Saw", "Drill", "Saw"])
        self.assertTrue(all(label.label_code for label in labels))

    def test_the_labels_can_be_rendered(self):
        label = make_labels([self.drill], WITH_NAME, False)[0]
        image = render_label(label, WITH_NAME.layout, WITH_NAME.media).image
        self.assertEqual((image.mode, image.height), ("1", 454))

    def test_the_code_has_the_grouping_of_the_inventory_or_the_chosen_one(self):
        code = get_or_create_label(self.drill).code
        self.assertEqual(make_labels([self.drill], OPTIONS, False)[0].identifier, "-".join(code[i:i + 2] for i in range(0, 8, 2)))
        chosen = LabelOptions("tze-36-360", "large", grouping="none")
        self.assertEqual(make_labels([self.drill], chosen, False)[0].identifier, code)

    def test_the_code_holds_the_scan_url_if_the_instance_wants_it(self):
        label = make_labels([self.drill], OPTIONS, True)[0]
        # In capitals, which a QR code stores in less room.
        self.assertEqual(label.value, f"HTTPS://INVENTORY.EXAMPLE/I/{Label.objects.get(entry=self.drill).code}")

    def test_a_preview_creates_no_codes(self):
        label = make_labels([self.drill], OPTIONS, False, preview=True)[0]
        self.assertEqual((len(label.value), len(label.identifier), label.label_code), (8, 11, True))
        self.assertFalse(Label.objects.exists())

    def test_a_preview_shows_the_code_an_entry_has(self):
        code = get_or_create_label(self.drill).code
        self.assertEqual(make_labels([self.drill], OPTIONS, False, preview=True)[0].value, code)

    def test_no_code_is_created_if_one_of_the_names_cant_be_printed(self):
        self.saw.name = "鋸"
        self.saw.save()
        with self.assertRaises(LabelError) as caught:
            make_labels([self.drill, self.saw], WITH_NAME, False)
        self.assertEqual(caught.exception.characters, "鋸")
        self.assertFalse(Label.objects.exists())

    def test_the_identifier_needs_no_code(self):
        labels = make_labels([self.drill], LabelOptions("tze-36-360", "large", content="identifier"), False)
        self.assertEqual((labels[0].identifier, labels[0].label_code), (self.drill.identifier, False))
        self.assertFalse(Label.objects.exists())

    def test_nothing_gives_nothing(self):
        self.assertEqual(make_labels([], OPTIONS, False), [])


class ReadLabelOptionsTests(TestCase):
    def test_the_defaults(self):
        self.assertEqual(read_label_options({}), LabelOptions("tze-36-360", "large", False, "label_code", None))

    def test_a_fixed_label_size_wins_over_the_one_of_the_request(self):
        options = read_label_options({"media": "tze-36-360"}, media="tze-9-360")
        self.assertEqual((options.media, options.layout), ("tze-9-360", "narrow"))
        # The layout has to fit the fixed size, not the one of the request.
        with self.assertRaises(APIException):
            read_label_options({"media": "tze-36-360", "layout": "compact"}, media="tze-9-360")

    def test_invalid_options_are_refused(self):
        for data in ({"media": "a4"}, {"layout": "narrow"}, {"name": "yes"}, {"content": "name"}, {"grouping": "3-3"}):
            with self.subTest(data=data), self.assertRaises(APIException):
                read_label_options(data)

    def test_the_selection_is_a_list_with_a_limit(self):
        self.assertEqual(read_label_uuids({"uuids": ["a", "b"]}), ["a", "b"])
        for uuids in (None, [], "a", ["a"] * (MAX_LABELS + 1)):
            with self.subTest(uuids=uuids), self.assertRaises(APIException):
                read_label_uuids({"uuids": uuids})
