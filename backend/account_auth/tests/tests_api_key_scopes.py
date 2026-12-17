"""Scopes of API keys: read, write and admin (see dev-docs/api-key-scopes.md)."""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import get_resolver
from rest_framework.test import APIClient

from inventory.category_defaults import ensure_default_categories
from inventory.models import Inventory, InventoryEntry
from test_support import CREDENTIAL

from ..api_key_scopes import READ_WRITE, SCOPES, required_scope, scope_allows
from ..authentication import StandardOrAPIKeyAuthMixin
from ..models import CustomUser, UserAPIKey


class ScopeHelperTests(SimpleTestCase):
	def test_a_higher_scope_includes_the_lower_ones(self):
		expected = {
			("read", "read"): True, ("read", "write"): False, ("read", "admin"): False,
			("write", "read"): True, ("write", "write"): True, ("write", "admin"): False,
			("admin", "read"): True, ("admin", "write"): True, ("admin", "admin"): True,
		}
		for (key_scope, needed), allowed in expected.items():
			with self.subTest(key=key_scope, needed=needed):
				self.assertEqual(scope_allows(key_scope, needed), allowed)

	def test_an_unknown_scope_allows_nothing(self):
		self.assertFalse(scope_allows("root", "read"))
		self.assertFalse(scope_allows("read", "root"))

	def test_the_declaration_of_a_view_gives_the_needed_scope(self):
		class All:
			api_key_scope = "write"

		class PerMethod:
			api_key_scope = READ_WRITE

		class Nothing:
			api_key_scope = None

		self.assertEqual(required_scope(All, "GET"), "write")
		self.assertEqual(required_scope(PerMethod, "GET"), "read")
		self.assertEqual(required_scope(PerMethod, "HEAD"), "read")
		self.assertEqual(required_scope(PerMethod, "OPTIONS"), "read")
		self.assertEqual(required_scope(PerMethod, "POST"), "write")
		self.assertEqual(required_scope(PerMethod, "DELETE"), "write")
		self.assertEqual(required_scope(Nothing, "GET"), "admin")

	def test_the_scopes_are_ordered(self):
		self.assertEqual(list(SCOPES), ["read", "write", "admin"])


class KeyApiTests(TestCase):
	def setUp(self):
		self.user = CustomUser.objects.create_user(username="owner", password=CREDENTIAL)
		self.client = APIClient()
		self.client.force_login(self.user)

	def test_a_new_model_instance_has_the_scope_write(self):
		key, _ = UserAPIKey.objects.create_key(name="plain", user=self.user)
		self.assertEqual(key.scope, "write")

	def test_a_key_without_a_scope_gets_write_and_the_response_names_it(self):
		response = self.client.post("/api/api-keys/", {"name": "script"}, format="json")
		self.assertEqual(response.status_code, 201, response.content)
		self.assertEqual(response.json()["scope"], "write")

	def test_a_key_can_be_created_with_every_scope(self):
		for scope in ("read", "write", "admin"):
			with self.subTest(scope=scope):
				response = self.client.post("/api/api-keys/", {"name": f"key {scope}", "scope": scope}, format="json")
				self.assertEqual(response.status_code, 201, response.content)
				self.assertEqual(response.json()["scope"], scope)
				self.assertEqual(UserAPIKey.objects.get(prefix=response.json()["prefix"]).scope, scope)

	def test_an_unknown_scope_is_rejected_with_a_code(self):
		response = self.client.post("/api/api-keys/", {"name": "script", "scope": "root"}, format="json")
		self.assertEqual(response.status_code, 400)
		self.assertEqual(response.json()["code"], "invalid_api_key_scope")
		self.assertFalse(UserAPIKey.objects.filter(user=self.user).exists())

	def test_the_list_and_the_rename_show_the_scope(self):
		created = self.client.post("/api/api-keys/", {"name": "script", "scope": "read"}, format="json").json()
		listing = self.client.get("/api/api-keys/").json()
		self.assertEqual([item["scope"] for item in listing], ["read"])
		renamed = self.client.patch(f"/api/api-keys/{created['id']}/", {"name": "other"}, format="json")
		self.assertEqual(renamed.status_code, 200)
		self.assertEqual(renamed.json()["scope"], "read")

	def test_the_scope_of_a_key_can_be_changed_and_applies_at_once(self):
		created = self.client.post("/api/api-keys/", {"name": "script", "scope": "read"}, format="json").json()
		key_client = APIClient()
		key_client.credentials(HTTP_AUTHORIZATION=f"Api-Key {created['key']}")
		inventory = Inventory.objects.create(name="Home")
		inventory.users.add(self.user)
		body = {"inventory": str(inventory.uuid), "type": "article", "name": "Tea"}
		self.assertEqual(key_client.post("/api/entries/", body, format="json").status_code, 403)
		changed = self.client.patch(f"/api/api-keys/{created['id']}/", {"scope": "write"}, format="json")
		self.assertEqual(changed.status_code, 200, changed.content)
		self.assertEqual(changed.json()["scope"], "write")
		self.assertEqual(key_client.post("/api/entries/", body, format="json").status_code, 201)

	def test_an_unknown_scope_cannot_be_set_on_an_existing_key(self):
		created = self.client.post("/api/api-keys/", {"name": "script", "scope": "read"}, format="json").json()
		response = self.client.patch(f"/api/api-keys/{created['id']}/", {"scope": "root"}, format="json")
		self.assertEqual(response.status_code, 400)
		self.assertEqual(response.json()["code"], "invalid_api_key_scope")
		self.assertEqual(UserAPIKey.objects.get(prefix=created["id"]).scope, "read")


class ScopeEnforcementTests(TestCase):
	def setUp(self):
		self.user = CustomUser.objects.create_superuser(username="owner", password=CREDENTIAL)
		self.colleague = CustomUser.objects.create_user(username="colleague", password=CREDENTIAL)
		self.guest = CustomUser.objects.create_user(username="guest", password=CREDENTIAL)
		self.inventory = Inventory.objects.create(name="Home")
		self.inventory.users.add(self.user, self.colleague)
		ensure_default_categories(self.inventory)
		self.entry = InventoryEntry.objects.create(inventory=self.inventory, type="article", name="Tea")
		self.strangers = Inventory.objects.create(name="Strangers")
		self.strangers.users.add(self.colleague)
		self.clients = {scope: self.client_for(scope) for scope in ("read", "write", "admin")}
		self.session = APIClient()
		self.session.force_login(self.user)
		self.new_entry = {"inventory": str(self.inventory.uuid), "type": "article", "name": "Coffee"}
		self.members_url = f"/api/inventories/{self.inventory.uuid}/members/"
		self.manage_url = f"/api/inventories/{self.inventory.uuid}/"

	def client_for(self, scope):
		_, secret = UserAPIKey.objects.create_key(name=f"{scope} key", user=self.user, scope=scope)
		client = APIClient()
		client.credentials(HTTP_AUTHORIZATION=f"Api-Key {secret}")
		return client

	def assert_scope_error(self, response, needed):
		self.assertEqual(response.status_code, 403, response.content)
		body = response.json()
		self.assertEqual(body["code"], "api_key_scope_insufficient")
		self.assertEqual(body["params"]["required"], needed)

	def test_read_reads_but_does_not_change(self):
		client = self.clients["read"]
		self.assertEqual(client.get(f"/api/entries/?inventory={self.inventory.uuid}").status_code, 200)
		self.assertEqual(client.get(f"/api/inventories/{self.inventory.uuid}/export/").status_code, 200)
		self.assertEqual(client.get("/api/inventories/").status_code, 200)
		self.assert_scope_error(client.post("/api/entries/", self.new_entry, format="json"), "write")
		self.assert_scope_error(client.patch(f"/api/entries/{self.entry.uuid}/", {"name": "Other"}, format="json"), "write")
		self.assert_scope_error(client.delete(f"/api/entries/{self.entry.uuid}/"), "write")

	def test_creating_an_inventory_needs_write(self):
		count = Inventory.objects.count()
		self.assert_scope_error(self.clients["read"].post("/api/inventories/", {"name": "New"}), "write")
		self.assertEqual(Inventory.objects.count(), count)
		self.assertEqual(self.clients["write"].post("/api/inventories/", {"name": "New"}).status_code, 201)

	def test_a_rejected_request_changes_nothing(self):
		client = self.clients["read"]
		client.post("/api/entries/", self.new_entry, format="json")
		client.patch(f"/api/entries/{self.entry.uuid}/", {"name": "Other"}, format="json")
		client.delete(f"/api/entries/{self.entry.uuid}/")
		client.delete(self.manage_url)
		self.assertEqual(InventoryEntry.objects.filter(inventory=self.inventory).count(), 1)
		self.entry.refresh_from_db()
		self.assertEqual(self.entry.name, "Tea")
		self.assertTrue(Inventory.objects.filter(pk=self.inventory.pk).exists())

	def test_read_may_send_lookup_requests(self):
		client = self.clients["read"]
		for url, body in (
			("/api/codes/lookup/", {"code": "ZZZZZZZ"}),
			("/api/codes/pdf/", {}),
			("/api/barcodes/lookup/", {"barcode": "4006381333931", "inventory": str(self.inventory.uuid)}),
		):
			with self.subTest(url=url):
				response = client.post(url, body, format="json")
				self.assertNotIn(response.status_code, (401, 403), response.content)

	def test_write_changes_entries_attachments_and_imports(self):
		client = self.clients["write"]
		created = client.post("/api/entries/", self.new_entry, format="json")
		self.assertEqual(created.status_code, 201, created.content)
		self.assertEqual(client.patch(f"/api/entries/{created.json()['uuid']}/", {"name": "Mocha"}, format="json").status_code, 200)
		upload = client.post(
			f"/api/article-attachments/?entry={self.entry.uuid}",
			{"file": SimpleUploadedFile("manual.txt", b"Quick start", content_type="text/plain")},
			format="multipart",
		)
		self.assertEqual(upload.status_code, 201, upload.content)
		imported = client.post(f"/api/inventories/{self.inventory.uuid}/import/", {"source": "unknown"}, format="json")
		self.assertEqual(imported.status_code, 400)
		self.assertEqual(client.delete(f"/api/entries/{created.json()['uuid']}/").status_code, 204)

	def test_write_does_not_manage_members_or_the_inventory(self):
		client = self.clients["write"]
		self.assert_scope_error(client.get(self.members_url), "admin")
		self.assert_scope_error(client.post(self.members_url, {"user_uuid": str(self.guest.uuid)}, format="json"), "admin")
		self.assert_scope_error(client.delete(f"{self.members_url}{self.colleague.uuid}/"), "admin")
		self.assert_scope_error(client.get(self.manage_url), "admin")
		self.assert_scope_error(client.patch(self.manage_url, {"name": "Flat"}, format="json"), "admin")
		self.assert_scope_error(client.delete(self.manage_url), "admin")
		self.assertEqual(set(self.inventory.users.values_list("username", flat=True)), {"owner", "colleague"})
		self.assertTrue(Inventory.objects.filter(pk=self.inventory.pk, name="Home").exists())

	def test_read_reaches_the_current_user_notifications_and_tags(self):
		client = self.clients["read"]
		self.assertEqual(client.get("/api/me/").status_code, 200)
		self.assertEqual(client.get("/api/notifications/").status_code, 200)
		self.assertEqual(client.get(f"/api/tags/?inventory={self.inventory.uuid}").status_code, 200)
		new_tag = {"inventory": str(self.inventory.uuid), "name": "Fragile"}
		self.assert_scope_error(client.post("/api/tags/", new_tag, format="json"), "write")
		created = self.clients["write"].post("/api/tags/", new_tag, format="json")
		self.assertEqual(created.status_code, 201, created.content)

	def test_read_is_also_refused_the_members(self):
		self.assert_scope_error(self.clients["read"].get(self.members_url), "admin")

	def test_admin_manages_members_and_the_inventory(self):
		client = self.clients["admin"]
		listing = client.get(self.members_url)
		self.assertEqual(listing.status_code, 200, listing.content)
		self.assertEqual({member["username"] for member in listing.json()["members"]}, {"owner", "colleague"})
		added = client.post(self.members_url, {"user_uuid": str(self.guest.uuid)}, format="json")
		self.assertEqual(added.status_code, 201, added.content)
		self.assertTrue(self.inventory.users.filter(pk=self.guest.pk).exists())
		self.assertEqual(client.delete(f"{self.members_url}{self.guest.uuid}/").status_code, 204)
		self.assertEqual(client.get(self.manage_url).status_code, 200)
		renamed = client.patch(self.manage_url, {"name": "Flat"}, format="json")
		self.assertEqual(renamed.status_code, 200, renamed.content)
		self.assertEqual(client.delete(self.manage_url).status_code, 204)
		self.assertFalse(Inventory.objects.filter(pk=self.inventory.pk).exists())

	def test_admin_includes_write_and_read(self):
		client = self.clients["admin"]
		self.assertEqual(client.get(f"/api/entries/?inventory={self.inventory.uuid}").status_code, 200)
		self.assertEqual(client.post("/api/entries/", self.new_entry, format="json").status_code, 201)

	def test_a_session_is_not_restricted_by_a_scope(self):
		self.assertEqual(self.session.post("/api/entries/", self.new_entry, format="json").status_code, 201)
		self.assertEqual(self.session.get(self.members_url).status_code, 200)
		self.assertEqual(self.session.patch(self.manage_url, {"name": "Flat"}, format="json").status_code, 200)

	def test_a_key_never_reaches_an_inventory_of_others(self):
		client = self.clients["admin"]
		for method, url in (
			("get", f"/api/inventories/{self.strangers.uuid}/"),
			("get", f"/api/inventories/{self.strangers.uuid}/members/"),
			("delete", f"/api/inventories/{self.strangers.uuid}/"),
		):
			with self.subTest(url=url, method=method):
				self.assertEqual(getattr(client, method)(url).status_code, 404)
		self.assertTrue(Inventory.objects.filter(pk=self.strangers.pk).exists())

	def test_session_only_functions_stay_closed_for_every_scope(self):
		for scope, client in self.clients.items():
			for url in (
				"/api/api-keys/",
				"/api/users/",
				"/api/instance-settings/",
				"/api/instance-settings/backup/",
				"/api/instance-settings/version-check/",
			):
				with self.subTest(scope=scope, url=url):
					self.assertIn(client.get(url).status_code, (401, 403))

	def test_a_key_cannot_create_or_change_keys(self):
		client = self.clients["admin"]
		self.assertIn(client.post("/api/api-keys/", {"name": "more", "scope": "admin"}, format="json").status_code, (401, 403))
		self.assertEqual(UserAPIKey.objects.filter(user=self.user).count(), 3)

	def test_missing_wrong_and_revoked_keys_are_still_401(self):
		url = f"/api/entries/?inventory={self.inventory.uuid}"
		self.assertEqual(APIClient().get(url).status_code, 401)
		wrong = APIClient()
		wrong.credentials(HTTP_AUTHORIZATION="Api-Key not-a-key")
		self.assertEqual(wrong.get(url).status_code, 401)
		key = UserAPIKey.objects.filter(user=self.user, scope="read").get()
		key.revoked = True
		key.save()
		self.assertEqual(self.clients["read"].get(url).status_code, 401)


def view_classes(patterns=None):
	for pattern in patterns if patterns is not None else get_resolver().url_patterns:
		if hasattr(pattern, "url_patterns"):
			yield from view_classes(pattern.url_patterns)
			continue
		cls = getattr(pattern.callback, "cls", None) or getattr(pattern.callback, "view_class", None)
		if cls is not None:
			yield cls


class DeclarationTests(SimpleTestCase):
	def test_every_view_that_accepts_keys_declares_its_scope(self):
		accepting = {cls for cls in view_classes() if issubclass(cls, StandardOrAPIKeyAuthMixin)}
		self.assertGreaterEqual(len(accepting), 12, "the walk over the URL patterns found too few views")
		for cls in sorted(accepting, key=lambda item: item.__name__):
			with self.subTest(view=cls.__name__):
				declared = cls.api_key_scope
				self.assertIsNotNone(declared, f"{cls.__name__} accepts keys but declares no scope")
				names = declared.values() if isinstance(declared, dict) else [declared]
				self.assertTrue(set(names) <= set(SCOPES), declared)
