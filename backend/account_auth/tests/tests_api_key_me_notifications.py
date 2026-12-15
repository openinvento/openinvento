from django.test import TestCase
from rest_framework.test import APIClient

from test_support import CREDENTIAL

from ..models import CustomUser, Notification, UserAPIKey


class ApiKeyMeAndNotificationsTests(TestCase):
    """The current user and the notifications are reachable with an API key, like in the browser."""

    def setUp(self):
        self.user = CustomUser.objects.create_user(username="key-user", password=CREDENTIAL)
        self.other_user = CustomUser.objects.create_user(username="key-other", password=CREDENTIAL)
        _, self.secret = UserAPIKey.objects.create_key(name="automation", user=self.user)
        _, self.other_secret = UserAPIKey.objects.create_key(name="other", user=self.other_user)
        self.notification = Notification.objects.create(user=self.user, kind="info", title="Hello")
        self.other_notification = Notification.objects.create(user=self.other_user, kind="info", title="Not yours")
        self.client = APIClient()

    def use_key(self, secret):
        self.client.credentials(HTTP_AUTHORIZATION=f"Api-Key {secret}")

    def test_me_names_the_user_of_the_key(self):
        self.use_key(self.secret)
        response = self.client.get("/api/me/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["authenticated"])
        self.assertEqual(response.data["user"]["username"], "key-user")

    def test_me_without_credentials_still_answers_not_authenticated(self):
        response = self.client.get("/api/me/")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["authenticated"])

    def test_me_rejects_an_invalid_key(self):
        self.use_key("not-a-valid-key")
        self.assertEqual(self.client.get("/api/me/").status_code, 401)

    def test_key_lists_the_unread_notifications_of_its_user(self):
        self.use_key(self.secret)
        response = self.client.get("/api/notifications/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["title"] for item in response.json()], ["Hello"])

    def test_key_marks_a_notification_as_read(self):
        self.use_key(self.secret)
        response = self.client.patch(f"/api/notifications/{self.notification.uuid}/", {"read": True}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.notification.refresh_from_db()
        self.assertTrue(self.notification.read)
        self.assertEqual(self.client.get("/api/notifications/").json(), [])

    def test_key_cannot_touch_the_notification_of_another_user(self):
        self.use_key(self.secret)
        response = self.client.patch(
            f"/api/notifications/{self.other_notification.uuid}/", {"read": True}, format="json"
        )
        self.assertEqual(response.status_code, 404)
        self.other_notification.refresh_from_db()
        self.assertFalse(self.other_notification.read)

    def test_notifications_without_credentials_get_the_api_key_challenge(self):
        response = self.client.get("/api/notifications/")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response["WWW-Authenticate"], "Api-Key")
