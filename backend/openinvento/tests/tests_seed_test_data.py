"""Tests for scripts/seed_test_data.py, which fills a running instance with sample data through the API."""
import importlib.util
import io
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from django.test import LiveServerTestCase, SimpleTestCase
from PIL import Image

from account_auth.models import CustomUser, UserAPIKey
from inventory.category_defaults import ensure_default_categories
from inventory.models import (
	ArticleAttachment,
	ArticleFieldValue,
	Barcode,
	Inventory,
	InventoryEntry,
)
from test_support import CREDENTIAL

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "seed_test_data.py"


def load_script():
	spec = importlib.util.spec_from_file_location("seed_test_data", SCRIPT)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


class SeedHelperTests(SimpleTestCase):
	def test_png_helper_returns_a_png_of_the_requested_size(self):
		seed = load_script()
		image = Image.open(io.BytesIO(seed.build_png(64, 48, (200, 30, 30))))
		self.assertEqual(image.format, "PNG")
		self.assertEqual(image.size, (64, 48))

	def test_base_url_keeps_ipv4_ipv6_and_host_names_and_drops_the_trailing_slash(self):
		seed = load_script()
		for given, expected in (
			("http://127.0.0.1:8000/", "http://127.0.0.1:8000"),
			("http://[::1]:8000/", "http://[::1]:8000"),
			("https://[2001:db8::1]/", "https://[2001:db8::1]"),
			("http://localhost:5173", "http://localhost:5173"),
		):
			with self.subTest(url=given):
				self.assertEqual(seed.normalize_base_url(given), expected)

	def test_base_url_accepts_only_http_and_https(self):
		seed = load_script()
		for given in ("file:///etc/passwd", "ftp://example.test", "localhost:8000", ""):
			with self.subTest(url=given), self.assertRaises(ValueError):
				seed.normalize_base_url(given)


class SeedScriptTests(LiveServerTestCase):
	def setUp(self):
		self.seed = load_script()
		self.user = CustomUser.objects.create_user(username="seeder", password=CREDENTIAL)
		self.inventory = Inventory.objects.create(name="Seed target")
		self.inventory.users.add(self.user)
		ensure_default_categories(self.inventory)
		_, self.secret = UserAPIKey.objects.create_key(name="seed", user=self.user)

	def run_seed(self, *extra):
		out, err = io.StringIO(), io.StringIO()
		with redirect_stdout(out), redirect_stderr(err):
			code = self.seed.main(["--base-url", self.live_server_url, "--api-key", self.secret, "--inventory", str(self.inventory.uuid), *extra])
		return code, out.getvalue(), err.getvalue()

	def entries(self, type_):
		return InventoryEntry.objects.filter(inventory=self.inventory, type=type_)

	def test_creates_areas_shelves_boxes_and_articles(self):
		code, out, err = self.run_seed()
		self.assertEqual(code, 0, err)
		self.assertGreaterEqual(self.entries("area").count(), 4)
		self.assertGreaterEqual(self.entries("shelf").count(), 4)
		self.assertGreaterEqual(self.entries("box").count(), 4)
		self.assertGreaterEqual(self.entries("article").count(), 20)
		self.assertIn("created", out)

	def test_creates_a_box_inside_a_box(self):
		self.run_seed()
		self.assertTrue(self.entries("box").filter(parent__type="box").exists())

	def test_articles_have_images_attachments_barcodes_and_field_values(self):
		self.run_seed()
		articles = self.entries("article")
		self.assertTrue(articles.exclude(image="").exclude(image=None).exists(), "an article with an image")
		self.assertTrue(articles.filter(image__isnull=True).exists() or articles.filter(image="").exists(), "an article without an image")
		self.assertTrue(ArticleAttachment.objects.filter(entry__inventory=self.inventory).exists())
		self.assertGreaterEqual(Barcode.objects.filter(entry__inventory=self.inventory).count(), 3)
		self.assertTrue(ArticleFieldValue.objects.filter(entry__inventory=self.inventory, notify_on_date=True).exists())

	def test_has_an_article_below_its_minimum_quantity(self):
		self.run_seed()
		low = [
			value.entry for value in ArticleFieldValue.objects.filter(entry__inventory=self.inventory, field__key="minimum_quantity")
			if value.value is not None and value.entry.quantity < value.value
		]
		self.assertTrue(low, "an article that triggers the low stock notification")

	def test_has_one_long_description_and_names_with_non_ascii_characters(self):
		self.run_seed()
		self.assertTrue(InventoryEntry.objects.filter(inventory=self.inventory).extra(where=["LENGTH(description) > 600"]).exists())
		self.assertTrue(any(not name.isascii() for name in InventoryEntry.objects.filter(inventory=self.inventory).values_list("name", flat=True)))

	def test_a_second_run_creates_nothing_new(self):
		self.run_seed()
		before = InventoryEntry.objects.filter(inventory=self.inventory).count()
		code, out, err = self.run_seed()
		self.assertEqual(code, 0, err)
		self.assertEqual(InventoryEntry.objects.filter(inventory=self.inventory).count(), before)
		self.assertIn("0 created", out)

	def test_bulk_adds_the_requested_number_of_extra_articles(self):
		self.run_seed()
		base = self.entries("article").count()
		code, _, err = self.run_seed("--bulk", "12")
		self.assertEqual(code, 0, err)
		self.assertEqual(self.entries("article").count(), base + 12)
		code, _, _ = self.run_seed("--bulk", "12")
		self.assertEqual(self.entries("article").count(), base + 12, "bulk articles are not created twice")

	def test_uses_the_only_inventory_when_none_is_given(self):
		out, err = io.StringIO(), io.StringIO()
		with redirect_stdout(out), redirect_stderr(err):
			code = self.seed.main(["--base-url", self.live_server_url, "--api-key", self.secret])
		self.assertEqual(code, 0, err.getvalue())
		self.assertGreaterEqual(self.entries("article").count(), 20)

	def test_reads_the_api_key_from_the_environment(self):
		out, err = io.StringIO(), io.StringIO()
		with patch.dict(os.environ, {"OPENINVENTO_API_KEY": self.secret}), redirect_stdout(out), redirect_stderr(err):
			code = self.seed.main(["--base-url", self.live_server_url, "--bulk", "1"])
		self.assertEqual(code, 0, err.getvalue())
		self.assertTrue(self.entries("article").filter(name="Bulk article 001").exists())

	def test_without_any_api_key_it_explains_where_to_get_one(self):
		out, err = io.StringIO(), io.StringIO()
		with patch.dict(os.environ, {"OPENINVENTO_API_KEY": ""}), redirect_stdout(out), redirect_stderr(err):
			code = self.seed.main(["--base-url", self.live_server_url])
		self.assertEqual(code, 1)
		self.assertIn("API key", err.getvalue())

	def test_a_wrong_api_key_fails_with_a_message_and_without_a_traceback(self):
		out, err = io.StringIO(), io.StringIO()
		with redirect_stdout(out), redirect_stderr(err):
			code = self.seed.main(["--base-url", self.live_server_url, "--api-key", "not-a-valid-key"])
		self.assertEqual(code, 1)
		self.assertIn("API key", err.getvalue())
		self.assertNotIn("Traceback", err.getvalue())
		self.assertEqual(InventoryEntry.objects.filter(inventory=self.inventory).count(), 0)

	def test_an_unknown_inventory_fails_with_a_message(self):
		out, err = io.StringIO(), io.StringIO()
		with redirect_stdout(out), redirect_stderr(err):
			code = self.seed.main([
				"--base-url", self.live_server_url, "--api-key", self.secret,
				"--inventory", "00000000-0000-0000-0000-000000000000",
			])
		self.assertEqual(code, 1)
		self.assertIn("inventory", err.getvalue().lower())

	def test_an_unreachable_server_fails_with_a_message(self):
		out, err = io.StringIO(), io.StringIO()
		with redirect_stdout(out), redirect_stderr(err):
			code = self.seed.main(["--base-url", "http://[::1]:9", "--api-key", self.secret])
		self.assertEqual(code, 1)
		self.assertNotIn("Traceback", err.getvalue())
