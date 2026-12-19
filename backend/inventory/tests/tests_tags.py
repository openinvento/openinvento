import json

from django.test import TestCase
from rest_framework.test import APIClient

from account_auth.models import CustomUser
from test_support import CREDENTIAL

from ..models import Inventory, InventoryEntry, Tag


class ArticleTagApiTests(TestCase):
	def setUp(self):
		self.client = APIClient()
		self.user = CustomUser.objects.create_user(username="tag-owner", password=CREDENTIAL)
		self.inventory = Inventory.objects.create(name="Tagged inventory")
		self.inventory.users.add(self.user)
		self.client.force_login(self.user)
		self.tag = Tag.objects.create(inventory=self.inventory, name="Fragile")

	def test_article_can_be_created_with_tags_in_multipart_request(self):
		response = self.client.post(
			"/api/entries/",
			{
				"type": "article",
				"name": "Glass vase",
				"inventory": str(self.inventory.uuid),
				"tags": json.dumps([str(self.tag.uuid)]),
			},
			format="multipart",
		)

		self.assertEqual(response.status_code, 201, response.data)
		article = InventoryEntry.objects.get(uuid=response.data["uuid"])
		self.assertEqual(list(article.tags.all()), [self.tag])
		self.assertEqual(response.data["tag_details"][0]["uuid"], str(self.tag.uuid))

	def test_article_tags_can_be_cleared_with_empty_list(self):
		article = InventoryEntry.objects.create(
			inventory=self.inventory,
			type="article",
			name="Glass vase",
		)
		article.tags.add(self.tag)

		response = self.client.patch(
			f"/api/entries/{article.uuid}/",
			{"tags": "[]"},
			format="multipart",
		)

		self.assertEqual(response.status_code, 200, response.data)
		article.refresh_from_db()
		self.assertFalse(article.tags.exists())
		self.assertEqual(response.data["tag_details"], [])
