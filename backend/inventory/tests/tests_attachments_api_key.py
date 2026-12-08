from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from account_auth.models import CustomUser, UserAPIKey
from test_support import CREDENTIAL

from ..models import ArticleAttachment, Inventory, InventoryEntry


class AttachmentApiKeyTests(TestCase):
	"""Everything the browser can do with attachments is possible with an API key (API-first rule)."""

	def setUp(self):
		self.user = CustomUser.objects.create_user(username="owner", password=CREDENTIAL)
		self.inventory = Inventory.objects.create(name="Home")
		self.inventory.users.add(self.user)
		self.article = InventoryEntry.objects.create(inventory=self.inventory, type="article", name="Laptop")
		_, secret = UserAPIKey.objects.create_key(name="attachments", user=self.user)
		self.client = APIClient()
		self.client.credentials(HTTP_AUTHORIZATION=f"Api-Key {secret}")

	def upload(self, name="manual.txt"):
		return self.client.post(
			f"/api/article-attachments/?entry={self.article.uuid}",
			{"file": SimpleUploadedFile(name, b"Quick start", content_type="text/plain")},
			format="multipart",
		)

	def test_upload_list_and_delete_work_with_an_api_key(self):
		response = self.upload()
		self.assertEqual(response.status_code, 201, response.content)
		listing = self.client.get(f"/api/article-attachments/?entry={self.article.uuid}")
		self.assertEqual(listing.status_code, 200)
		self.assertEqual([item["original_name"] for item in listing.json()], ["manual.txt"])
		attachment = ArticleAttachment.objects.get(entry=self.article)
		deleted = self.client.delete(f"/api/article-attachments/?id={attachment.pk}")
		self.assertIn(deleted.status_code, (200, 204))
		self.assertFalse(ArticleAttachment.objects.filter(entry=self.article).exists())

	def test_without_credentials_the_answer_is_401_with_the_api_key_challenge(self):
		response = APIClient().get(f"/api/article-attachments/?entry={self.article.uuid}")
		self.assertEqual(response.status_code, 401)
		self.assertIn("Api-Key", response.headers.get("WWW-Authenticate", ""))
