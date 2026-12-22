import json
from importlib import import_module
from unittest.mock import Mock, patch

import requests
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.test import override_settings

from ..importers import import_inventory
from ..models import ArticleFieldValue, CategoryField, Inventory, InventoryEntry, Tag

HOMEBOX = "inventory.import.homebox"
# A placeholder for the mocked HomeBox API, not a real credential.
CREDENTIALS = {"base_url": "https://homebox.example", "token": "token"}  # nosec B105


def _run_import(inventory, details):
    """Import one HomeBox item with the given entity details, without a HomeBox server."""
    tree = [{"id": "item-1", "name": "Drill", "type": "item", "quantity": 1}]
    with (
        patch(f"{HOMEBOX}._get_entity_tree", return_value=tree),
        patch(f"{HOMEBOX}._get_items", return_value=[]),
        patch(f"{HOMEBOX}._entity_details", return_value={"attachments": [], "fields": [], **details}),
    ):
        import_inventory("homebox", inventory, CREDENTIALS)
    return InventoryEntry.objects.get(inventory=inventory, name="Drill")


def _values(entry):
    return {row.field.key: (row.field.field_type, row.value) for row in ArticleFieldValue.objects.filter(entry=entry)}


class HomeboxBuiltinFieldsTests(TestCase):
    def setUp(self):
        self.inventory = Inventory.objects.create(name="Home")

    def test_manufacturer_model_serial_and_purchase_date_are_imported(self):
        entry = _run_import(self.inventory, {
            "manufacturer": "Bosch",
            "modelNumber": "GSR 12V-15",
            "serialNumber": "SN-4711",
            "purchaseDate": "2024-05-01",
        })

        self.assertEqual(_values(entry), {
            "manufacturer": ("text", "Bosch"),
            "model_number": ("text", "GSR 12V-15"),
            "serial_number": ("barcode", "SN-4711"),
            "purchase_date": ("date", "2024-05-01"),
        })

    def test_purchase_date_uses_the_default_date_field(self):
        default_field = CategoryField.objects.get(inventory=self.inventory, category=None, key="purchase_date")

        _run_import(self.inventory, {"purchaseDate": "2024-05-01"})

        self.assertEqual(default_field.field_type, "date")
        self.assertEqual(
            list(CategoryField.objects.filter(inventory=self.inventory, category=None, key__startswith="purchase_date")),
            [default_field],
        )
        self.assertEqual(ArticleFieldValue.objects.get(field=default_field).value, "2024-05-01")

    def test_empty_values_are_skipped(self):
        # HomeBox sends "" for unset text properties and dates.
        entry = _run_import(self.inventory, {
            "manufacturer": "",
            "modelNumber": "",
            "serialNumber": "",
            "purchaseDate": "",
        })

        self.assertEqual(_values(entry), {})
        self.assertFalse(CategoryField.objects.filter(inventory=self.inventory, category=None, key__in=("model_number", "serial_number")).exists())

    def test_custom_time_field_still_becomes_a_date_field(self):
        entry = _run_import(self.inventory, {
            "fields": [{"name": "Warranty end", "type": "time", "timeValue": "2027-01-31T00:00:00Z"}],
        })

        self.assertEqual(_values(entry), {"warranty-end": ("date", "2027-01-31")})


def _node(entity_id, name, node_type="item", children=()):
    """A tree node as HomeBox v0.26+ sends it: only id, name, type and children."""
    return {"id": entity_id, "name": name, "type": node_type, "children": list(children)}


def _import_tree(inventory, tree, details=None, items=()):
    details = details or {}
    with (
        patch(f"{HOMEBOX}._get_entity_tree", return_value=tree),
        patch(f"{HOMEBOX}._get_items", return_value=list(items)),
        patch(f"{HOMEBOX}._entity_details",
              side_effect=lambda base_url, token, entity_id: {"attachments": [], "fields": [], **details.get(entity_id, {})}),
    ):
        return import_inventory("homebox", inventory, CREDENTIALS)


class HomeboxTreeTests(TestCase):
    def setUp(self):
        self.inventory = Inventory.objects.create(name="Home")

    def _entry(self, name):
        return InventoryEntry.objects.get(inventory=self.inventory, name=name)

    def test_asset_id_description_and_quantity_come_from_the_details(self):
        _import_tree(self.inventory, [_node("i1", "Drill")],
                     {"i1": {"assetId": "000-042", "description": "Cordless", "quantity": 3}})

        entry = self._entry("Drill")
        self.assertEqual((entry.identifier, entry.description, entry.quantity), ("000-042", "Cordless", 3))

    def test_decimal_quantity_is_rounded_down(self):
        _import_tree(self.inventory, [_node("i1", "Cable")], {"i1": {"quantity": 2.5}})

        self.assertEqual(self._entry("Cable").quantity, 2)

    def test_nested_locations_become_boxes(self):
        tree = [_node("l1", "Garage", "location", [
            _node("l2", "Shelf 1", "location", [
                _node("l3", "Bin A", "location", [_node("i1", "Drill")]),
            ]),
        ])]

        result = _import_tree(self.inventory, tree)

        self.assertEqual(result, {"created": 4, "area": 1, "box": 2, "article": 1, "tags": 0})
        self.assertEqual(
            [(self._entry(name).type, self._entry(name).parent and self._entry(name).parent.name)
             for name in ("Garage", "Shelf 1", "Bin A", "Drill")],
            [("area", None), ("box", "Garage"), ("box", "Shelf 1"), ("article", "Bin A")],
        )

    def test_everything_below_an_item_becomes_an_article(self):
        tree = [_node("i1", "Toolbox", "item", [_node("l1", "Drawer", "location", [_node("i2", "Screwdriver")])])]

        _import_tree(self.inventory, tree)

        self.assertEqual(self._entry("Drawer").type, "article")
        self.assertEqual(self._entry("Screwdriver").parent, self._entry("Drawer"))

    def test_a_used_asset_id_is_kept_in_a_field(self):
        existing = InventoryEntry.objects.create(inventory=self.inventory, name="Existing", type="article",
                                                 identifier="000-042")

        _import_tree(self.inventory, [_node("i1", "Drill")], {"i1": {"assetId": "000-042"}})

        entry = self._entry("Drill")
        self.assertNotEqual(entry.identifier, existing.identifier)
        self.assertEqual(_values(entry), {"homebox_asset_id": ("text", "000-042")})

    def test_the_asset_id_field_does_not_overwrite_a_custom_field_with_the_same_key(self):
        InventoryEntry.objects.create(inventory=self.inventory, name="Existing", type="article", identifier="000-042")

        _import_tree(self.inventory, [_node("i1", "Drill")], {"i1": {
            "assetId": "000-042",
            "fields": [{"name": "homebox_asset_id", "type": "text", "textValue": "custom"}],
        }})

        self.assertEqual(_values(self._entry("Drill")), {"homebox_asset_id": ("text", "custom")})

    def test_validation_errors_name_the_entry_and_roll_back(self):
        tree = [_node("i1", "Drill"), _node("i2", "Broken")]

        with (
            patch.object(InventoryEntry, "full_clean", autospec=True,
                         side_effect=lambda entry, *args, **kwargs: _fail_for(entry, "Broken")),
            self.assertRaisesMessage(ValueError, 'Could not import "Broken"'),
        ):
            _import_tree(self.inventory, tree)

        self.assertFalse(InventoryEntry.objects.filter(inventory=self.inventory).exists())


def _fail_for(entry, name):
    if entry.name == name:
        raise ValidationError({"name": ["Invalid."]})


class HomeboxTagTests(TestCase):
    def setUp(self):
        self.inventory = Inventory.objects.create(name="Home")

    def _tags(self, name):
        entry = InventoryEntry.objects.get(inventory=self.inventory, name=name)
        return sorted(tag.name for tag in entry.tags.all())

    def test_tags_are_created_once_and_shared(self):
        power_tools = {"id": "t1", "name": "Power tools", "color": "#FF8800"}
        result = _import_tree(self.inventory, [_node("i1", "Drill"), _node("i2", "Saw")], {
            "i1": {"tags": [power_tools, {"id": "t2", "name": "Cordless", "color": "#0a0"}]},
            "i2": {"tags": [power_tools]},
        })

        self.assertEqual(result["tags"], 2)
        self.assertEqual(self._tags("Drill"), ["Cordless", "Power tools"])
        self.assertEqual(self._tags("Saw"), ["Power tools"])
        self.assertEqual(
            {tag.name: tag.color for tag in Tag.objects.filter(inventory=self.inventory)},
            {"Power tools": "#ff8800", "Cordless": "#00aa00"},
        )

    def test_an_existing_tag_is_reused_regardless_of_case_and_keeps_its_color(self):
        existing = Tag.objects.create(inventory=self.inventory, name="Power Tools", color="#123456")

        result = _import_tree(self.inventory, [_node("i1", "Drill")],
                              {"i1": {"tags": [{"name": "power tools", "color": "#ff8800"}]}})

        self.assertEqual(result["tags"], 0)
        self.assertEqual(list(InventoryEntry.objects.get(name="Drill").tags.all()), [existing])
        existing.refresh_from_db()
        self.assertEqual(existing.color, "#123456")

    def test_an_invalid_color_falls_back_to_the_default(self):
        _import_tree(self.inventory, [_node("i1", "Drill")], {"i1": {"tags": [{"name": "Red", "color": "red"}]}})

        self.assertEqual(Tag.objects.get(inventory=self.inventory, name="Red").color, "#6b7280")

    def test_locations_get_tags_too(self):
        _import_tree(self.inventory, [_node("l1", "Garage", "location", [_node("l2", "Shelf", "location")])], {
            "l1": {"tags": [{"name": "Outside"}]},
            "l2": {"tags": [{"name": "Outside"}]},
        })

        self.assertEqual(self._tags("Garage"), ["Outside"])
        self.assertEqual(self._tags("Shelf"), ["Outside"])


def _item(entity_id, name, parent_id=None):
    """An entry of the HomeBox item list; parent is null for an item without a location."""
    return {"id": entity_id, "name": name, "parent": {"id": parent_id, "name": ""} if parent_id else None}


class HomeboxMissingItemTests(TestCase):
    """The entity tree leaves out items without a location; the item list fills them in."""

    def setUp(self):
        self.inventory = Inventory.objects.create(name="Home")

    def _entry(self, name):
        return InventoryEntry.objects.get(inventory=self.inventory, name=name)

    def test_an_item_without_a_location_is_imported_at_the_top_level(self):
        tree = [_node("loc", "Garage", "location", [_node("drill", "Drill")])]
        items = [_item("drill", "Drill", "loc"), _item("cable", "Loose cable")]
        result = _import_tree(self.inventory, tree, items=items)

        cable = self._entry("Loose cable")
        self.assertEqual((cable.type, cable.parent), ("article", None))
        self.assertEqual(result["article"], 2)
        self.assertEqual(InventoryEntry.objects.filter(inventory=self.inventory, name="Drill").count(), 1)

    def test_items_inside_a_missing_item_stay_inside_it(self):
        items = [_item("bits", "Bit set", "case"), _item("case", "Tool case")]
        _import_tree(self.inventory, [], items=items)

        self.assertIsNone(self._entry("Tool case").parent)
        self.assertEqual(self._entry("Bit set").parent, self._entry("Tool case"))

    def test_an_item_missing_below_a_known_node_is_put_there(self):
        # The tree stops ten levels below a location.
        drill = {"id": "drill", "name": "Drill", "type": "item", "children": None}
        tree = [_node("loc", "Garage", "location", [drill])]
        _import_tree(self.inventory, tree, items=[_item("drill", "Drill", "loc"), _item("bit", "Bit", "drill")])

        self.assertEqual(self._entry("Bit").parent, self._entry("Drill"))

    def test_details_and_tags_are_imported_for_missing_items(self):
        details = {"cable": {"assetId": "000-007", "tags": [{"name": "Cables", "color": "#123456"}]}}
        _import_tree(self.inventory, [], details=details, items=[_item("cable", "Loose cable")])

        cable = self._entry("Loose cable")
        self.assertEqual(cable.identifier, "000-007")
        self.assertEqual([t.name for t in cable.tags.all()], ["Cables"])

    def test_items_whose_parents_form_a_loop_go_to_the_top_level(self):
        _import_tree(self.inventory, [], items=[_item("a", "A", "b"), _item("b", "B", "a")])

        self.assertIsNone(self._entry("A").parent)
        self.assertIsNone(self._entry("B").parent)


def _response(payload, status=200, content_type="application/json"):
    response = Mock(status_code=status, headers={"Content-Type": content_type})
    content = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    response.iter_content.return_value = [content]
    response.close.return_value = None
    return response


class HomeboxItemListTests(TestCase):
    def setUp(self):
        self.get_items = import_module(HOMEBOX)._get_items

    def test_all_pages_are_read(self):
        pages = [
            _response({"items": [_item(f"a{n}", "A") for n in range(100)], "total": 150}),
            _response({"items": [_item(f"b{n}", "B") for n in range(50)], "total": 150}),
        ]
        with (
            patch(f"{HOMEBOX}.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]),
            patch(f"{HOMEBOX}.requests.Session.get", side_effect=pages) as get,
        ):
            items = self.get_items("https://homebox.example", "token")

        self.assertEqual(len(items), 150)
        self.assertEqual([c.kwargs["params"]["page"] for c in get.call_args_list], [1, 2])

    def test_an_empty_page_ends_the_list(self):
        with (
            patch(f"{HOMEBOX}.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]),
            patch(f"{HOMEBOX}.requests.Session.get", return_value=_response({"items": [], "total": 5})),
        ):
            self.assertEqual(self.get_items("https://homebox.example", "token"), [])

    def test_a_failed_request_is_reported(self):
        with (
            patch(f"{HOMEBOX}.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]),
            patch(f"{HOMEBOX}.requests.Session.get", return_value=_response({}, status=500)),
            self.assertRaisesMessage(ValueError, "Could not retrieve the HomeBox item list."),
        ):
            self.get_items("https://homebox.example", "token")

    def test_an_unexpected_format_is_reported(self):
        with (
            patch(f"{HOMEBOX}.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]),
            patch(f"{HOMEBOX}.requests.Session.get", return_value=_response([])),
            self.assertRaisesMessage(ValueError, "HomeBox returned an unsupported item list format."),
        ):
            self.get_items("https://homebox.example", "token")


class HomeboxRequestSecurityTests(TestCase):
    def setUp(self):
        self.inventory = Inventory.objects.create(name="Home")

    def test_redirect_responses_are_rejected_without_following_them(self):
        response = _response({}, status=302)
        with (
            patch(f"{HOMEBOX}.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]),
            patch(f"{HOMEBOX}.requests.Session.get", return_value=response) as get,
            self.assertRaisesMessage(ValueError, "Could not retrieve entities from HomeBox."),
        ):
            import_module(HOMEBOX)._get_entity_tree("https://homebox.example", "token")

        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        response.close.assert_called_once()

    def test_private_link_local_destination_is_blocked_before_request(self):
        with (
            patch(
                f"{HOMEBOX}.socket.getaddrinfo",
                return_value=[(2, 1, 6, "", ("169.254.169.254", 443))],
            ),
            patch(f"{HOMEBOX}.requests.Session.get") as get,
            self.assertRaisesMessage(ValueError, "disallowed network address"),
        ):
            import_module(HOMEBOX)._get_items("https://homebox.example", "token")

        get.assert_not_called()

    def test_local_homebox_over_http_remains_supported(self):
        addresses = [(2, 1, 6, "", ("192.168.1.20", 80))]
        with patch(f"{HOMEBOX}.socket.getaddrinfo", return_value=addresses):
            self.assertEqual(
                import_module(HOMEBOX)._resolve_destination("http://homebox.local"),
                ["192.168.1.20"],
            )

    def test_non_local_homebox_requires_https(self):
        addresses = [(2, 1, 6, "", ("93.184.216.34", 80))]
        with (
            patch(f"{HOMEBOX}.socket.getaddrinfo", return_value=addresses),
            self.assertRaisesMessage(ValueError, "Use HTTPS"),
        ):
            import_module(HOMEBOX)._resolve_destination("http://homebox.example")

    def test_resolved_address_is_pinned_for_the_request(self):
        response = _response({"items": [], "total": 0})

        def verify_pin(url, **kwargs):
            self.assertEqual(import_module(HOMEBOX)._DNS_PINS.hosts, {"homebox.example": ["93.184.216.34"]})
            return response

        with (
            patch(f"{HOMEBOX}.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]),
            patch(f"{HOMEBOX}.requests.Session.get", side_effect=verify_pin),
        ):
            self.assertEqual(import_module(HOMEBOX)._get_items("https://homebox.example", "token"), [])

    def test_oversized_response_is_stopped_while_streaming(self):
        response = _response(b"12345", content_type="application/json")
        with (
            patch(f"{HOMEBOX}.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]),
            patch(f"{HOMEBOX}.requests.Session.get", return_value=response),
            self.assertRaisesMessage(ValueError, "response exceeded the size limit"),
        ):
            import_module(HOMEBOX)._request(
                "https://homebox.example", "/v1/entities", "token", max_bytes=4,
                content_types={"application/json"},
            )

        response.close.assert_called_once()

    def test_unexpected_content_type_is_rejected(self):
        response = _response({"items": []}, content_type="text/html")
        with (
            patch(f"{HOMEBOX}.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]),
            patch(f"{HOMEBOX}.requests.Session.get", return_value=response),
            self.assertRaisesMessage(ValueError, "unsupported content type"),
        ):
            import_module(HOMEBOX)._request(
                "https://homebox.example", "/v1/entities", "token", content_types={"application/json"},
            )

    def test_request_errors_do_not_expose_the_api_token(self):
        token = "test-token-not-for-errors"
        with (
            patch(f"{HOMEBOX}.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]),
            patch(
                f"{HOMEBOX}.requests.Session.get",
                side_effect=requests.exceptions.InvalidHeader(f"invalid header contains {token}"),
            ),
            self.assertRaises(ValueError) as raised,
        ):
            import_module(HOMEBOX)._get_entity_tree("https://homebox.example", token)

        self.assertNotIn(token, str(raised.exception))

    def test_import_limit_rejects_an_excess_concurrent_request(self):
        with (
            patch.object(import_module(HOMEBOX)._IMPORT_SLOTS, "acquire", return_value=False),
            self.assertRaisesMessage(ValueError, "Too many HomeBox imports"),
        ):
            import_module(HOMEBOX).import_inventory(self.inventory, CREDENTIALS)

    @override_settings(MAX_FILE_SIZE=4)
    def test_oversized_attachment_is_stopped_at_the_download_limit(self):
        response = _response(b"12345", content_type="application/pdf")
        with (
            patch(f"{HOMEBOX}.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]),
            patch(f"{HOMEBOX}.requests.Session.get", return_value=response),
            self.assertRaisesMessage(ValueError, "response exceeded the size limit"),
        ):
            import_module(HOMEBOX)._download_attachment(
                "https://homebox.example", "token", "entity-1", {"id": "attachment-1", "title": "file.pdf"},
            )

    def test_unsafe_attachment_filenames_are_reduced_to_safe_basenames(self):
        safe = import_module(HOMEBOX)._safe_filename(r"..\..\..\folder/evil.pdf", "id", "application/pdf")

        self.assertEqual(safe, "evil.pdf")
        self.assertNotIn("/", safe)
        self.assertNotIn("\\", safe)
