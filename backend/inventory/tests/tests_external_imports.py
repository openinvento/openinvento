import json
from importlib import import_module
from unittest.mock import patch

from django.test import TestCase
from django.test import override_settings
from rest_framework.test import APIClient
from account_auth.models import CustomUser
from test_support import CREDENTIAL

from inventory.models import ArticleCategory, ArticleFieldValue, CategoryField, Inventory, InventoryEntry, Tag
from inventory.importers import import_inventory


class ExternalImportTests(TestCase):
    def setUp(self):
        self.inventory = Inventory.objects.create(name="Import target")
        self.initial_category_count = ArticleCategory.objects.filter(inventory=self.inventory).count()

    def test_partdb_preview_does_not_create_records_and_lists_mapping(self):
        data = [{"name": "Resistor", "category": "Passive", "location": "Drawer 1", "quantity": 20}]
        result = import_inventory("partdb", self.inventory, {"export_json": json.dumps(data)})
        self.assertTrue(result["preview"])
        self.assertEqual(result["entries"], 1)
        self.assertEqual(result["categories"], ["Passive"])
        self.assertEqual(InventoryEntry.objects.filter(inventory=self.inventory).count(), 0)

    def test_partdb_apply_creates_location_category_and_article(self):
        data = [{"name": "Resistor", "category": "Passive", "location": "Drawer 1", "quantity": 20}]
        result = import_inventory("partdb", self.inventory, {"export_json": json.dumps(data)}, preview=False)
        article = InventoryEntry.objects.get(inventory=self.inventory, type="article")
        self.assertEqual(result["created"], 1)
        self.assertEqual(article.parent.name, "Drawer 1")
        self.assertEqual(article.category.name, "Passive")
        self.assertEqual(article.quantity, 20)
        self.assertTrue(article.stock_tracking)

    def test_partdb_supports_named_full_export_table_and_scalar_custom_properties(self):
        data = {"part_entity": [{"name": "Capacitor", "categories": [{"name": "Passive"}],
                                  "storageLocation": {"name": "Bin A"}, "quantity": "4",
                                  "mpn": "C-10", "voltage": 25}]}
        result = import_inventory("partdb", self.inventory, {"export_json": json.dumps(data)}, preview=False)
        article = InventoryEntry.objects.get(inventory=self.inventory, type="article")
        self.assertEqual(result["created"], 1)
        self.assertEqual(article.category.name, "Passive")
        self.assertEqual(article.parent.name, "Bin A")
        self.assertEqual(article.quantity, 4)
        self.assertTrue(article.field_values.filter(field__label="Mpn", value="C-10").exists())
        self.assertTrue(article.field_values.filter(field__label="Voltage", value="25").exists())

    def test_partdb_preview_lists_distinct_mappings_without_side_effects(self):
        data = [{"name": "R1", "category": "Passive", "location": "Bin 1"},
                {"name": "R2", "category": "Passive", "location": "Bin 2"}]
        result = import_inventory("partdb", self.inventory, {"export_json": json.dumps(data)})
        self.assertEqual(result["entries"], 2)
        self.assertEqual(result["categories"], ["Passive"])
        self.assertEqual(result["locations"], ["Bin 1", "Bin 2"])
        self.assertEqual(InventoryEntry.objects.filter(inventory=self.inventory).count(), 0)
        self.assertEqual(ArticleCategory.objects.filter(inventory=self.inventory).count(), self.initial_category_count)

    def test_partdb_rejects_missing_invalid_and_wrong_shape_exports(self):
        for credentials, message in (({}, "Paste the Part-DB"), ({"export_json": "{"}, "valid JSON"),
                                     ({"export_json": "{}"}, "does not contain a parts list")):
            with self.subTest(message=message), self.assertRaisesMessage(ValueError, message):
                import_inventory("partdb", self.inventory, credentials)

    def test_partdb_rejects_exports_over_record_limit(self):
        payload = {"export_json": json.dumps([{}] * 10001)}
        with self.assertRaisesMessage(ValueError, "10,000 part limit"):
            import_inventory("partdb", self.inventory, payload)

    def test_partdb_rejects_oversized_and_deeply_nested_exports(self):
        partdb = import_module("inventory.import.partdb")
        with patch.object(partdb, "MAX_EXPORT_BYTES", 4):
            with self.assertRaisesMessage(ValueError, "64 MB size limit"):
                import_inventory("partdb", self.inventory, {"export_json": '[{"name":"Item"}]'})
        with self.assertRaisesMessage(ValueError, "must be valid JSON"):
            import_inventory("partdb", self.inventory, {"export_json": "[" * 10000 + "]" * 10000})

    def test_partdb_apply_rolls_back_locations_and_categories_on_failure(self):
        data = [{"name": "Resistor", "category": "Passive", "location": "Drawer 1"}]
        original_create = InventoryEntry.objects.create
        calls = 0

        def fail_on_article(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise ValueError("simulated entry failure")
            return original_create(*args, **kwargs)

        with patch.object(InventoryEntry.objects, "create", side_effect=fail_on_article):
            with self.assertRaisesMessage(ValueError, "simulated entry failure"):
                import_inventory("partdb", self.inventory, {"export_json": json.dumps(data)}, preview=False)
        self.assertEqual(InventoryEntry.objects.filter(inventory=self.inventory).count(), 0)
        self.assertEqual(ArticleCategory.objects.filter(inventory=self.inventory).count(), self.initial_category_count)

    @patch("inventory.import.grocy.get_json")
    def test_grocy_reads_stock_api_with_api_key(self, get_json):
        get_json.side_effect = [[{"id": 4, "name": "Milk"}], [{"product_id": 4, "amount": 2}],
                                [{"id": 2, "name": "Food", "active": 1}], [{"id": 3, "name": "Pantry"}]]
        result = import_inventory("grocy", self.inventory,
            {"base_url": "https://grocy.example", "token": "secret"})
        self.assertEqual(result["entries"], 1)
        self.assertEqual(get_json.call_args_list[0].args[1]["GROCY-API-KEY"], "secret")
        self.assertEqual([call.args[0].rsplit("/", 1)[-1] for call in get_json.call_args_list],
                         ["products", "stock", "product_groups", "locations"])

    @patch("inventory.import.grocy._read")
    def test_grocy_maps_every_stock_row_product_category_location_and_fields(self, read):
        read.side_effect = [
            [{"id": 4, "name": "Milk", "description": "Oat", "product_group_id": 2,
              "barcode": "123", "product_code": "MILK", "min_stock_amount": 3, "qu_name": "liter"}],
            [{"product_id": 4, "amount": 2, "location_id": 9}, {"product_id": 4, "amount": 5, "location_id": 10}],
            [{"id": 2, "name": "Drinks"}], [{"id": 9, "name": "Fridge"}, {"id": 10, "name": "Cellar"}],
        ]
        result = import_inventory("grocy", self.inventory, {"base_url": "https://grocy.example", "token": "key"}, preview=False)
        articles = list(InventoryEntry.objects.filter(inventory=self.inventory, type="article").order_by("quantity"))
        self.assertEqual(result["created"], 2)
        self.assertEqual([entry.quantity for entry in articles], [2, 5])
        self.assertTrue(all(entry.stock_tracking and entry.category.name == "Drinks" for entry in articles))
        self.assertEqual({entry.parent.name for entry in articles}, {"Fridge", "Cellar"})
        self.assertTrue(articles[0].field_values.filter(field__label="Barcode", value="123").exists())

    @patch("inventory.import.grocy._read")
    def test_grocy_product_without_stock_is_imported_with_zero_quantity(self, read):
        read.side_effect = [[{"id": 1, "name": "Empty product"}], [], [], []]
        result = import_inventory("grocy", self.inventory, {"base_url": "https://grocy.example", "token": "key"}, preview=False)
        article = InventoryEntry.objects.get(inventory=self.inventory, type="article")
        self.assertEqual(result["created"], 1)
        self.assertEqual(article.quantity, 0)

    @patch("inventory.import.grocy._read")
    def test_grocy_rejects_malformed_collection_response(self, read):
        read.return_value = {"rows": []}
        with self.assertRaisesMessage(ValueError, "Could not retrieve source data"):
            import_inventory("grocy", self.inventory, {"base_url": "https://grocy.example", "token": "key"})

    def test_snipeit_preview_has_counts_and_is_read_only(self):
        snipeit = import_module("inventory.import.snipeit")
        assets = [{"name": "Laptop", "category": {"name": "IT"}, "location": {"name": "Office"}},
                  {"name": "Monitor", "category": {"name": "IT"}, "location": {"name": "Office"}}]
        with patch.object(snipeit, "_all_assets", return_value=assets):
            result = snipeit.import_inventory(self.inventory, {"base_url": "https://snipe.example", "token": "key"})
        self.assertEqual(result["entries"], 2)
        self.assertEqual(result["categories"], ["IT"])
        self.assertEqual(result["locations"], ["Office"])
        self.assertFalse(InventoryEntry.objects.filter(inventory=self.inventory).exists())
        self.assertEqual(ArticleCategory.objects.filter(inventory=self.inventory).count(), self.initial_category_count)

    def test_snipeit_maps_custom_fields_on_apply(self):
        snipeit = import_module("inventory.import.snipeit")

        asset = {"name": "Laptop", "asset_tag": "A-12", "serial": "SN-5", "category": {"name": "IT"},
                 "location": {"name": "Office"}, "status_label": {"name": "Ready"},
                 "custom_fields": {"Owner note": {"value": "Shared"}}}
        with patch.object(snipeit, "_all_assets", return_value=[asset]):
            result = snipeit.import_inventory(self.inventory, {"base_url": "https://snipe.example", "token": "key"}, preview=False)
        self.assertEqual(result["created"], 1)
        entry = InventoryEntry.objects.get(inventory=self.inventory, type="article")
        self.assertEqual(entry.parent.name, "Office")
        self.assertTrue(entry.field_values.filter(field__label="Owner note", value="Shared").exists())
        self.assertTrue(entry.field_values.filter(field__label="Asset tag", value="A-12").exists())
        self.assertTrue(entry.tags.filter(name="Ready").exists())
        self.assertEqual(entry.description, None)

    def test_snipeit_falls_back_to_model_name_and_asset_tag(self):
        snipeit = import_module("inventory.import.snipeit")
        with patch.object(snipeit, "_all_assets", return_value=[{"model": {"name": "Workstation"}, "asset_tag": "TAG"}]):
            snipeit.import_inventory(self.inventory, {"base_url": "https://snipe.example", "token": "key"}, preview=False)
        self.assertTrue(InventoryEntry.objects.filter(inventory=self.inventory, name="Workstation").exists())

    def test_snipeit_validates_credentials_before_request(self):
        snipeit = import_module("inventory.import.snipeit")
        with patch.object(snipeit, "_all_assets") as read:
            with self.assertRaisesMessage(ValueError, "Snipe-IT URL and API token"):
                snipeit.import_inventory(self.inventory, {"base_url": "https://snipe.example", "token": " "})
        read.assert_not_called()

    @patch("inventory.import.snipeit.get_json")
    def test_snipeit_reads_all_pages_with_bearer_token(self, get_json):
        get_json.side_effect = [{"rows": [{"name": "One"}], "total": 2}, {"rows": [{"name": "Two"}], "total": 2}]
        snipeit = import_module("inventory.import.snipeit")
        rows = snipeit._all_assets("https://snipe.example/", "secret")
        self.assertEqual([row["name"] for row in rows], ["One", "Two"])
        self.assertEqual(get_json.call_args_list[0].args[0], "https://snipe.example/api/v1/hardware")
        self.assertEqual(get_json.call_args_list[0].kwargs["params"], {"limit": 500, "offset": 0})
        self.assertEqual(get_json.call_args_list[1].kwargs["params"], {"limit": 500, "offset": 1})
        self.assertEqual(get_json.call_args.args[1]["Authorization"], "Bearer secret")

    @patch("inventory.import.snipeit.get_json")
    def test_snipeit_rejects_malformed_response_and_enforces_limit(self, get_json):
        snipeit = import_module("inventory.import.snipeit")
        get_json.return_value = {"rows": "no"}
        with self.assertRaisesMessage(ValueError, "Could not retrieve source data"):
            snipeit._all_assets("https://snipe.example", "key")
        get_json.return_value = {"rows": [{}] * 10001, "total": 20000}
        with self.assertRaisesMessage(ValueError, "Could not retrieve source data"):
            snipeit._all_assets("https://snipe.example", "key")


class ImportSourceRequestTests(TestCase):
    def setUp(self):
        self.inventory = Inventory.objects.create(name="Request tests")
        self.user = CustomUser.objects.create_user(username="external-import-test", password=CREDENTIAL)
        self.inventory.users.add(self.user)
        self.client = APIClient()
        self.client.force_login(self.user)

    def test_import_sources_follow_independent_feature_flags(self):
        url = f"/api/inventories/{self.inventory.uuid}/import/"
        self.assertEqual(self.client.get(url).json()["sources"], ["homebox", "snipeit", "grocy", "partdb"])
        with override_settings(ENABLE_SNIPEIT_IMPORT=True, ENABLE_GROCY_IMPORT=False, ENABLE_PARTDB_IMPORT=True):
            self.assertEqual(self.client.get(url).json()["sources"], ["homebox", "snipeit", "partdb"])

    @override_settings(ENABLE_PARTDB_IMPORT=True)
    def test_endpoint_runs_preview_then_apply(self):
        url = f"/api/inventories/{self.inventory.uuid}/import/"
        payload = {"source": "partdb", "credentials": {"export_json": '[{"name":"R1"}]'}}
        preview = self.client.post(url, {**payload, "preview": True}, format="json")
        self.assertEqual(preview.status_code, 200)
        self.assertTrue(preview.json()["preview"])
        self.assertEqual(InventoryEntry.objects.filter(inventory=self.inventory, type="article").count(), 0)
        applied = self.client.post(url, {**payload, "preview": False}, format="json")
        self.assertEqual(applied.status_code, 200)
        self.assertEqual(applied.json()["created"], 1)
        self.assertEqual(InventoryEntry.objects.filter(inventory=self.inventory, type="article").count(), 1)

    @override_settings(ENABLE_PARTDB_IMPORT=False)
    def test_disabled_source_is_not_advertised_or_run(self):
        url = f"/api/inventories/{self.inventory.uuid}/import/"
        self.assertNotIn("partdb", self.client.get(url).json()["sources"])
        response = self.client.post(url, {"source": "partdb", "credentials": {"export_json": "[]"}}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_shared_json_reader_rejects_unsafe_urls_before_request(self):
        get_json = import_module("inventory.import._common").get_json

        for url in ("file:///etc/passwd", "https://user:pass@example.com", "invalid"):
            with self.subTest(url=url), patch("inventory.import._common.requests.Session.get") as get:
                with self.assertRaisesMessage(ValueError, "Could not retrieve source data"):
                    get_json(url, {})
                get.assert_not_called()

    @patch("inventory.import._common._resolve_destination", return_value=["93.184.216.34"])
    @patch("inventory.import._common.requests.Session.get")
    def test_shared_json_reader_rejects_errors_redirects_oversize_and_invalid_json(self, get, resolve):
        get_json = import_module("inventory.import._common").get_json

        def response(status=200, content=b"{}", json_error=False):
            item = type("Response", (), {})()
            item.status_code = status
            item.headers = {"Content-Type": "application/json"}
            if json_error:
                content = b"{"
            item.iter_content = lambda chunk_size: [content]
            item.close = lambda: None
            return item
        failures = []
        for item in (response(status=302), response(status=500), response(content=b"x" * (8 * 1024 * 1024 + 1)), response(json_error=True)):
            get.return_value = item
            with self.assertRaises(ValueError) as raised:
                get_json("https://source.example/api", {})
            failures.append(str(raised.exception))
        self.assertEqual(failures, ["Could not retrieve source data. Check the URL, credentials and response format."] * 4)
        self.assertEqual(get.call_args.kwargs["allow_redirects"], False)
        self.assertTrue(get.call_args.kwargs["stream"])
        resolve.assert_called()

    @patch("inventory.import._common._resolve_destination", side_effect=ValueError("blocked internal address"))
    @patch("inventory.import._common.requests.Session.get")
    def test_shared_reader_does_not_connect_when_destination_is_blocked(self, get, resolve):
        get_json = import_module("inventory.import._common").get_json
        with self.assertRaisesMessage(ValueError, "Could not retrieve source data"):
            get_json("https://source.example/api", {"Authorization": "Bearer token"})
        resolve.assert_called_once()
        get.assert_not_called()

    @patch("inventory.import._common._resolve_destination", return_value=["10.20.30.40"])
    @patch("inventory.import._common.requests.Session.get")
    def test_api_imports_block_private_host_and_container_addresses(self, get, _resolve):
        get_json = import_module("inventory.import._common").get_json
        with self.assertRaisesMessage(ValueError, "require an HTTPS URL on a public address"):
            get_json("https://source.example/api", {})
        get.assert_not_called()

    @patch("inventory.import._common._resolve_destination", return_value=["93.184.216.34"])
    @patch("inventory.import._common.requests.Session.get")
    def test_api_imports_require_https_even_for_a_public_destination(self, get, _resolve):
        get_json = import_module("inventory.import._common").get_json
        with self.assertRaisesMessage(ValueError, "require an HTTPS URL on a public address"):
            get_json("http://source.example/api", {})
        get.assert_not_called()

    @patch("inventory.import._common._resolve_destination", return_value=["10.20.30.40"])
    @patch("inventory.import._common.requests.Session.get")
    def test_api_import_error_explains_public_https_requirement(self, get, _resolve):
        get_json = import_module("inventory.import._common").get_json
        with self.assertRaisesMessage(ValueError, "require an HTTPS URL on a public address"):
            get_json("https://source.example/api", {})
        get.assert_not_called()

    @patch("inventory.import._common._resolve_destination", return_value=["93.184.216.34"])
    @patch("inventory.import._common.requests.Session.get")
    def test_shared_json_reader_passes_query_parameters_separately(self, get, _resolve):
        common = import_module("inventory.import._common")
        item = type("Response", (), {})()
        item.status_code = 200
        item.headers = {"Content-Type": "application/json"}
        item.iter_content = lambda chunk_size: [b"{}"]
        item.close = lambda: None
        get.return_value = item
        common.get_json("https://source.example/api", {}, params={"offset": 500})
        self.assertEqual(get.call_args.args[0], "https://source.example/api")
        self.assertEqual(get.call_args.kwargs["params"], {"offset": 500})

    @patch("inventory.import.homebox.socket.getaddrinfo")
    @patch("inventory.import._common.requests.Session.get")
    def test_shared_reader_blocks_metadata_and_link_local_addresses(self, get, getaddrinfo):
        common = import_module("inventory.import._common")
        getaddrinfo.return_value = [(2, 1, 6, "", ("169.254.169.254", 443))]
        with self.assertRaisesMessage(ValueError, "Could not retrieve source data"):
            common.get_json("https://source.example/api", {"Authorization": "Bearer token"})
        getaddrinfo.assert_called_once()
        get.assert_not_called()

    @patch("inventory.import._common._resolve_destination", return_value=["93.184.216.34"])
    @patch("inventory.import._common.requests.Session.get")
    def test_shared_reader_accepts_json_and_clears_dns_pins(self, get, _resolve):
        common = import_module("inventory.import._common")
        item = type("Response", (), {})()
        item.status_code = 200
        item.headers = {"Content-Type": "application/problem+json", "Content-Length": "7"}
        item.iter_content = lambda chunk_size: [b'{"ok":1}']
        item.close = lambda: None
        get.return_value = item
        with common.request_budget():
            self.assertEqual(common.get_json("https://source.example/api", {}), {"ok": 1})
        self.assertEqual(common._DNS_PINS.hosts, {})

    def test_source_field_values_reuse_existing_global_field(self):
        field_values = import_module("inventory.import._common").field_values

        entry = InventoryEntry.objects.create(inventory=self.inventory, name="Item", type="article")
        existing = CategoryField.objects.create(inventory=self.inventory, label="Serial", key="serial", field_type="text")
        field_values(self.inventory, entry, [("Serial", "S-1"), ("Empty", "")])
        self.assertEqual(CategoryField.objects.filter(inventory=self.inventory, category=None, key="serial").count(), 1)
        self.assertEqual(ArticleFieldValue.objects.get(entry=entry, field=existing).value, "S-1")
        self.assertFalse(CategoryField.objects.filter(inventory=self.inventory, key="empty").exists())
