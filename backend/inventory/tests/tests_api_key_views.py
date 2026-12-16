from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from account_auth.models import CustomUser, UserAPIKey
from test_support import CREDENTIAL

from ..models import Inventory


class ApiKeyViewsTests(TestCase):
	"""The import views accept API keys. Members and the management of an inventory stay session-only on purpose (see the account tests)."""

	def setUp(self):
		self.user = CustomUser.objects.create_user(username="owner", password=CREDENTIAL)
		self.inventory = Inventory.objects.create(name="Home")
		self.inventory.users.add(self.user)
		_, secret = UserAPIKey.objects.create_key(name="views", user=self.user)
		self.client = APIClient()
		self.client.credentials(HTTP_AUTHORIZATION=f"Api-Key {secret}")
		self.import_url = f"/api/inventories/{self.inventory.uuid}/import/"

	def test_the_import_reaches_its_own_validation(self):
		response = self.client.post(self.import_url, {"source": "unknown"}, format="json")
		self.assertEqual(response.status_code, 400, response.content)
		self.assertIn("source", response.json()["fields"])

	def test_the_image_import_reaches_its_own_validation(self):
		response = self.client.post("/api/entries/magic-import/", {}, format="multipart")
		self.assertEqual(response.status_code, 400, response.content)
		self.assertIn("image", response.json()["fields"])
		wrong = self.client.post(
			"/api/entries/magic-import/",
			{"image": SimpleUploadedFile("note.txt", b"text", content_type="text/plain")},
			format="multipart",
		)
		self.assertEqual(wrong.status_code, 400)

	def test_without_credentials_every_view_answers_401_with_the_api_key_challenge(self):
		anonymous = APIClient()
		calls = (
			("post", self.import_url),
			("post", "/api/entries/magic-import/"),
		)
		for method, url in calls:
			with self.subTest(url=url):
				response = getattr(anonymous, method)(url)
				self.assertEqual(response.status_code, 401)
				self.assertIn("Api-Key", response.headers.get("WWW-Authenticate", ""))

	def test_the_key_of_a_user_does_not_import_into_an_inventory_of_others(self):
		stranger = Inventory.objects.create(name="Strangers")
		response = self.client.post(f"/api/inventories/{stranger.uuid}/import/", {"source": "homebox"}, format="json")
		self.assertEqual(response.status_code, 404)
