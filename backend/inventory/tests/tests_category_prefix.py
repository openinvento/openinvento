from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from account_auth.models import CustomUser
from test_support import CREDENTIAL

from ..code_utils import qr_code_value
from ..label_codes import is_valid_label_code
from ..models import (
	CODE_CHARACTERS,
	ENTRY_IDENTIFIER_LENGTH,
	ArticleCategory,
	Inventory,
	InventoryEntry,
)


class CategoryPrefixIdentifierTests(TestCase):
	def setUp(self):
		self.inventory = Inventory.objects.create(name="Home", identifier="URB29")
		self.tools = ArticleCategory.objects.create(inventory=self.inventory, name="Tools", prefix="WZ")

	def article(self, category=None, **kwargs):
		return InventoryEntry.objects.create(inventory=self.inventory, type="article", name="Drill", category=category, **kwargs)

	def test_new_entry_starts_with_the_prefix_of_its_category(self):
		identifier = self.article(self.tools).identifier

		self.assertTrue(identifier.startswith("WZ"))
		# The prefix comes in front of the random part, so it doesn't reduce the combinations.
		self.assertEqual(len(identifier), 2 + ENTRY_IDENTIFIER_LENGTH)
		self.assertTrue(set(identifier) <= set(CODE_CHARACTERS))

	def test_without_category_or_prefix_the_identifier_has_no_prefix(self):
		plain = ArticleCategory.objects.create(inventory=self.inventory, name="Plain")

		for category in (None, plain):
			with self.subTest(category=category):
				self.assertEqual(len(self.article(category).identifier), ENTRY_IDENTIFIER_LENGTH)

	def test_an_identifier_set_by_hand_gets_no_prefix(self):
		# Like asset IDs from the Homebox import.
		self.assertEqual(self.article(self.tools, identifier="000-042").identifier, "000-042")

	def test_changing_the_prefix_keeps_existing_identifiers(self):
		entry = self.article(self.tools)
		identifier = entry.identifier

		self.tools.prefix = "MS"
		self.tools.save()
		entry.refresh_from_db()
		entry.save()

		self.assertEqual(entry.identifier, identifier)

	def test_moving_to_another_category_keeps_the_identifier(self):
		entry = self.article(self.tools)
		identifier = entry.identifier

		entry.category = ArticleCategory.objects.create(inventory=self.inventory, name="Office", prefix="BR")
		entry.save()
		entry.refresh_from_db()

		self.assertEqual(entry.identifier, identifier)

	def test_a_taken_identifier_is_not_assigned_twice(self):
		self.article(self.tools, identifier="WZABCDEFG")

		with patch("inventory.models.generate_random_code", side_effect=["ABCDEFG", "HJKMNPQ"]):
			entry = self.article(self.tools)

		self.assertEqual(entry.identifier, "WZHJKMNPQ")

	def test_a_generated_identifier_is_never_a_valid_label_code(self):
		# With a one-character prefix the identifier has the length of a label code, and a bare scan
		# checks label codes first. "00000000" passes the label code check, "00000001" doesn't.
		self.assertTrue(is_valid_label_code("00000000"))
		self.assertFalse(is_valid_label_code("00000001"))
		single = ArticleCategory.objects.create(inventory=self.inventory, name="Single", prefix="0")

		with patch("inventory.models.generate_random_code", side_effect=["0000000", "0000001"]):
			entry = self.article(single)

		self.assertEqual(entry.identifier, "00000001")

	def test_two_categories_may_share_a_prefix(self):
		cables = ArticleCategory.objects.create(inventory=self.inventory, name="Cables", prefix="WZ")

		with patch("inventory.models.generate_random_code", side_effect=["ABCDEFG", "ABCDEFG", "HJKMNPQ"]):
			first = self.article(self.tools)
			second = self.article(cables)

		self.assertEqual((first.identifier, second.identifier), ("WZABCDEFG", "WZHJKMNPQ"))

	def test_model_rejects_an_invalid_prefix(self):
		for prefix in ("WZXYZ", "IL", "wz", "A-B"):
			with self.subTest(prefix=prefix), self.assertRaises(ValidationError):
				ArticleCategory(inventory=self.inventory, name="Bad", prefix=prefix).full_clean()

	@override_settings(APP_URL="https://inventory.example", SCAN_BASE_URL="")
	def test_scan_url_with_a_prefixed_identifier_stays_uppercase(self):
		entry = self.article(self.tools)

		self.assertEqual(
			qr_code_value(entry, use_urls=True),
			f"HTTPS://INVENTORY.EXAMPLE/I/URB29/{entry.identifier}",
		)


class CategoryPrefixApiTests(TestCase):
	def setUp(self):
		self.user = CustomUser.objects.create_user(username="keeper", password=CREDENTIAL)
		self.inventory = Inventory.objects.create(name="Home")
		self.inventory.users.add(self.user)
		self.client = APIClient()
		self.client.force_login(self.user)

	def create(self, **data):
		return self.client.post(
			"/api/article-categories/",
			{"name": "Tools", "inventory": str(self.inventory.uuid), **data},
			format="json",
		)

	def test_prefix_is_stored_in_uppercase(self):
		response = self.create(prefix=" wz ")

		self.assertEqual(response.status_code, 201, response.data)
		self.assertEqual(response.data["prefix"], "WZ")
		self.assertEqual(ArticleCategory.objects.get(uuid=response.data["uuid"]).prefix, "WZ")

	def test_prefix_is_optional(self):
		for data in ({}, {"prefix": ""}):
			with self.subTest(data=data):
				response = self.create(**data)

				self.assertEqual(response.status_code, 201, response.data)
				self.assertEqual(response.data["prefix"], "")

	def test_invalid_prefix_is_rejected(self):
		for prefix in ("WZXYZ", "IL", "OU", "A-B", "ß"):
			with self.subTest(prefix=prefix):
				response = self.create(prefix=prefix)

				self.assertEqual(response.status_code, 400)
				self.assertIn("prefix", response.data["fields"])

	def test_prefix_can_be_changed_and_removed(self):
		uuid = self.create(prefix="WZ").data["uuid"]

		for prefix in ("MS", ""):
			with self.subTest(prefix=prefix):
				response = self.client.patch(f"/api/article-categories/{uuid}/", {"prefix": prefix}, format="json")

				self.assertEqual(response.status_code, 200, response.data)
				self.assertEqual(ArticleCategory.objects.get(uuid=uuid).prefix, prefix)
