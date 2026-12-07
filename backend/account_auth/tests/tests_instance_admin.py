from unittest.mock import Mock, patch

from django.contrib.auth.models import AnonymousUser
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from inventory.models import Inventory
from test_support import CREDENTIAL

from ..models import CustomUser
from ..permissions import IsInstanceAdmin, is_instance_admin


class InstanceAdminHelperTests(TestCase):
	def test_only_is_superuser_counts(self):
		superuser = CustomUser.objects.create_user(username="super", password=CREDENTIAL, is_superuser=True)
		staff_only = CustomUser.objects.create_user(username="staff", password=CREDENTIAL, is_staff=True)
		member = CustomUser.objects.create_user(username="member", password=CREDENTIAL)

		self.assertTrue(is_instance_admin(superuser))
		self.assertFalse(is_instance_admin(staff_only))
		self.assertFalse(is_instance_admin(member))

	def test_anonymous_and_missing_users_are_no_instance_admins(self):
		self.assertFalse(is_instance_admin(AnonymousUser()))
		self.assertFalse(is_instance_admin(None))

	def test_permission_class_checks_the_same_flag(self):
		staff_only = CustomUser.objects.create_user(username="staff", password=CREDENTIAL, is_staff=True)
		request = Mock(user=staff_only)

		with self.assertRaises(PermissionDenied) as raised:
			IsInstanceAdmin().has_permission(request, None)
		self.assertEqual(raised.exception.detail["code"], "instance_admin_required")
		self.assertTrue(IsInstanceAdmin().has_permission(Mock(user=CustomUser.objects.create_superuser(
			username="root", password=CREDENTIAL,
		)), None))
		self.assertFalse(IsInstanceAdmin().has_permission(Mock(user=AnonymousUser()), None))


@override_settings(OIDC_GROUP_SYNC=True, OIDC_GROUP_INVENTORIES=["managed-group"])
class InstanceAdminEndpointTests(TransactionTestCase):
	"""Instance functions need is_superuser. A user with only is_staff gets HTTP 403 and a stable code.

	A transaction test case, because the backup endpoint reads the database through its own connection.
	"""

	def setUp(self):
		self.admin = CustomUser.objects.create_superuser(username="admin", password=CREDENTIAL, name="Admin")
		self.staff_only = CustomUser.objects.create_user(
			username="staff", password=CREDENTIAL, name="Staff", is_staff=True,
		)
		self.member = CustomUser.objects.create_user(username="member", password=CREDENTIAL, name="Member")
		self.managed = Inventory.objects.create(name="Managed", oidc_group="managed-group")
		self.managed.users.add(self.staff_only, self.member)

	def endpoints(self):
		return (
			("get", "/api/users/", None),
			("post", "/api/users/", {"username": "new", "name": "New", "password": CREDENTIAL}),
			("get", f"/api/users/{self.member.uuid}/", None),
			("patch", f"/api/users/{self.member.uuid}/", {"name": "Renamed"}),
			("delete", f"/api/users/{self.member.uuid}/", None),
			("patch", "/api/instance-settings/", {"allow_email_login": True}),
			("get", "/api/instance-settings/backup/", None),
			("get", "/api/instance-settings/version-check/", None),
			("delete", f"/api/inventories/{self.managed.uuid}/", None),
		)

	def call(self, user, method, url, payload):
		client = APIClient()
		client.force_login(user)
		return getattr(client, method)(url, payload, format="json") if payload else getattr(client, method)(url)

	def test_users_without_is_superuser_are_rejected_with_a_code(self):
		for user in (self.staff_only, self.member):
			for method, url, payload in self.endpoints():
				with self.subTest(user=user.username, method=method, url=url):
					response = self.call(user, method, url, payload)

					self.assertEqual(response.status_code, 403)
					self.assertEqual(response.json()["code"], "instance_admin_required")
					self.assertTrue(response.json()["detail"])

	def test_rejected_calls_change_nothing(self):
		self.call(self.staff_only, "patch", "/api/instance-settings/", {"allow_email_login": True})
		self.call(self.staff_only, "delete", f"/api/users/{self.member.uuid}/", None)
		self.call(self.staff_only, "delete", f"/api/inventories/{self.managed.uuid}/", None)

		self.assertTrue(CustomUser.objects.filter(pk=self.member.pk).exists())
		self.assertTrue(Inventory.objects.filter(pk=self.managed.pk).exists())

	def test_instance_admin_reaches_the_endpoints(self):
		fetcher = Mock()
		fetcher.fetch_latest_release.return_value = {}
		fetcher.fetch_changelog_since_version.return_value = []
		with patch("openinvento.views.VersionFetcher", return_value=fetcher):
			self.assertEqual(self.call(self.admin, "get", "/api/users/", None).status_code, 200)
			self.assertEqual(
				self.call(self.admin, "patch", "/api/instance-settings/", {"allow_email_login": True}).status_code, 200,
			)
			self.assertEqual(self.call(self.admin, "get", "/api/instance-settings/version-check/", None).status_code, 200)
			self.assertEqual(self.call(self.admin, "delete", f"/api/inventories/{self.managed.uuid}/", None).status_code, 204)


class AdminFlagPairTests(TestCase):
	"""The Django admin portal needs is_staff, so is_superuser and is_staff are still set together."""

	def setUp(self):
		self.admin = CustomUser.objects.create_superuser(username="admin", password=CREDENTIAL, name="Admin")
		self.client = APIClient()
		self.client.force_login(self.admin)

	def test_creating_and_demoting_an_admin_sets_both_flags(self):
		response = self.client.post("/api/users/", {
			"username": "second", "name": "Second", "password": CREDENTIAL, "is_superuser": True,
		}, format="json")
		self.assertEqual(response.status_code, 201, response.content)
		second = CustomUser.objects.get(username="second")
		self.assertTrue(second.is_superuser)
		self.assertTrue(second.is_staff)

		response = self.client.patch(f"/api/users/{second.uuid}/", {"is_superuser": False}, format="json")
		self.assertEqual(response.status_code, 200, response.content)
		second.refresh_from_db()
		self.assertFalse(second.is_superuser)
		self.assertFalse(second.is_staff)
