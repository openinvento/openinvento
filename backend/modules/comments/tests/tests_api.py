from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image
from io import BytesIO
from rest_framework.test import APIClient

from account_auth.models import CustomUser, InstanceSettings, Notification
from inventory.models import Inventory, InventoryEntry

from ..models import EntryComment


class EntryCommentAPITests(TestCase):
    def setUp(self):
        settings = InstanceSettings.get_solo()
        settings.enabled_modules = ["comments"]
        settings.save()
        self.author = CustomUser.objects.create_user(username="commenter", name="Casey", password="test-pass")
        self.mentioned = CustomUser.objects.create_user(username="teammate", name="Taylor", password="test-pass")
        self.stranger = CustomUser.objects.create_user(username="stranger", name="Sam", password="test-pass")
        self.inventory = Inventory.objects.create(name="Shared tools")
        self.inventory.users.add(self.author, self.mentioned)
        self.entry = InventoryEntry.objects.create(inventory=self.inventory, name="Drill", type="article")
        self.client = APIClient()
        self.client.force_authenticate(self.author)
        self.url = f"/api/comments/?entry={self.entry.uuid}"

    def test_create_lists_newest_first_and_notifies_mentioned_members(self):
        response = self.client.post("/api/comments/", {"entry": str(self.entry.uuid), "body": "@TEAMMATE check this before lending"})
        self.assertEqual(response.status_code, 201, response.data)
        comment = EntryComment.objects.get()
        self.assertEqual(comment.author, self.author)
        self.assertEqual(response.data["author_username"], "commenter")
        notification = Notification.objects.get(user=self.mentioned)
        self.assertEqual(notification.kind, "comment_mention")
        self.assertEqual(notification.metadata["comment_uuid"], str(comment.uuid))
        self.assertEqual(self.client.get(self.url).data[0]["uuid"], str(comment.uuid))

    def test_comments_are_scoped_to_inventory_members(self):
        response = self.client.get(f"/api/comments/?entry={InventoryEntry.objects.create(inventory=Inventory.objects.create(name='Other'), name='Hidden', type='article').uuid}")
        self.assertEqual(response.status_code, 404)

    def test_only_author_can_edit_or_delete_unless_staff(self):
        comment = EntryComment.objects.create(entry=self.entry, author=self.mentioned, body="Keep this note")
        response = self.client.patch(f"/api/comments/{comment.uuid}/", {"body": "changed"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.delete(f"/api/comments/{comment.uuid}/").status_code, 403)
        self.author.is_staff = True
        self.author.save(update_fields=("is_staff",))
        self.assertEqual(self.client.delete(f"/api/comments/{comment.uuid}/").status_code, 204)

    def test_author_can_edit_and_delete_comment(self):
        comment = EntryComment.objects.create(entry=self.entry, author=self.author, body="Old note")
        response = self.client.patch(f"/api/comments/{comment.uuid}/", {"body": "Updated note"})
        self.assertEqual(response.status_code, 200, response.data)
        comment.refresh_from_db()
        self.assertEqual(comment.body, "Updated note")
        self.assertEqual(self.client.delete(f"/api/comments/{comment.uuid}/").status_code, 204)

    def test_comment_accepts_optional_valid_photo(self):
        stream = BytesIO()
        Image.new("RGB", (2, 2), "red").save(stream, format="PNG")
        response = self.client.post("/api/comments/", {"entry": str(self.entry.uuid), "body": "Photo note", "photo": SimpleUploadedFile("tool.png", stream.getvalue(), content_type="image/png")}, format="multipart")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data["photo_url"].endswith(".png"))
