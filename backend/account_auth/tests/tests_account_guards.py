"""Rules of accounts that hold for every way to send a request, not only for the one of the app."""

from django.test import TestCase
from rest_framework.test import APIClient

from test_support import ALTERNATE_CREDENTIAL, CREDENTIAL, EMPTY_VALUE

from ..models import CustomUser


class NewPasswordAfterTheFirstSignInTests(TestCase):
    """An account with require_reset keeps the flag until its password is another one."""

    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username="admin", password=CREDENTIAL, name="Admin", require_reset=True,
        )
        self.client = APIClient()
        self.client.force_login(self.user)

    def reset(self, **data):
        response = self.client.post("/api/credentials/reset/", data, format="json")
        self.user.refresh_from_db()
        return response

    def assert_still_to_do(self, response):
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("password", response.data)
        self.assertEqual(self.user.username, "admin")
        self.assertEqual(self.user.name, "Admin")
        self.assertTrue(self.user.require_reset)
        self.assertTrue(self.user.check_password(CREDENTIAL))

    def test_the_password_cant_be_left_out(self):
        self.assert_still_to_do(self.reset(username="renamed", name="Renamed"))

    def test_an_empty_password_doesnt_count(self):
        self.assert_still_to_do(self.reset(username="renamed", password=EMPTY_VALUE))
        self.assert_still_to_do(self.reset(username="renamed", password=None))

    def test_the_initial_password_cant_be_kept(self):
        self.assert_still_to_do(self.reset(username="renamed", password=CREDENTIAL))

    def test_a_new_password_ends_it(self):
        response = self.reset(username="renamed", password=ALTERNATE_CREDENTIAL)

        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data["user"]["require_reset"])
        self.assertFalse(self.user.require_reset)
        self.assertEqual(self.user.username, "renamed")
        self.assertTrue(self.user.check_password(ALTERNATE_CREDENTIAL))

    def test_afterwards_the_name_can_be_changed_without_a_password(self):
        self.reset(username="admin", password=ALTERNATE_CREDENTIAL)

        response = self.reset(username="renamed", name="Renamed")

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.user.username, "renamed")
        self.assertTrue(self.user.check_password(ALTERNATE_CREDENTIAL))

    def test_an_account_without_a_password_isnt_asked_for_one(self):
        self.user.set_unusable_password()
        self.user.save()
        self.client.force_login(self.user)

        response = self.reset(username="admin", name="Renamed")

        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(self.user.require_reset)


class LastAdministratorTests(TestCase):
    """However a request writes "no", the instance keeps an administrator."""

    FALSE = (False, "false", "False", "0", 0, "off", "no")

    def setUp(self):
        self.admin = CustomUser.objects.create_superuser(username="admin", password=CREDENTIAL, name="Admin")
        self.client = APIClient()
        self.client.force_login(self.admin)

    def demote(self, user, value, **options):
        options.setdefault("format", "json")
        return self.client.patch(f"/api/users/{user.uuid}/", {"is_superuser": value}, **options)

    def assert_refused(self, response, user, code):
        user.refresh_from_db()
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data["code"], code)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)

    def test_nobody_removes_their_own_admin_rights(self):
        CustomUser.objects.create_superuser(username="second", password=CREDENTIAL, name="Second")
        for value in self.FALSE:
            with self.subTest(value=value):
                self.assert_refused(self.demote(self.admin, value), self.admin, "cannot_remove_own_admin")

    def test_form_data_is_no_way_around_it(self):
        self.assert_refused(
            self.demote(self.admin, "false", format="multipart"), self.admin, "cannot_remove_own_admin",
        )

    def test_the_last_administrator_stays_one(self):
        # Two administrators who remove each other at the same time: the second request still has the old account.
        second = CustomUser.objects.create_superuser(username="second", password=CREDENTIAL, name="Second")
        self.client.logout()
        self.client.force_authenticate(user=self.admin)
        CustomUser.objects.filter(pk=self.admin.pk).update(is_superuser=False, is_staff=False)

        for value in self.FALSE:
            with self.subTest(value=value):
                self.assert_refused(self.demote(second, value), second, "last_admin_required")

    def test_another_administrator_can_be_demoted(self):
        for value in self.FALSE:
            with self.subTest(value=value):
                second = CustomUser.objects.create_superuser(username=f"second-{value!r}", password=CREDENTIAL)
                response = self.demote(second, value)
                second.refresh_from_db()
                self.assertEqual(response.status_code, 200, response.data)
                self.assertFalse(second.is_superuser)
                self.assertFalse(second.is_staff)

    def test_other_changes_to_the_own_account_still_work(self):
        response = self.client.patch(
            f"/api/users/{self.admin.uuid}/", {"name": "Renamed", "is_superuser": True}, format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.name, "Renamed")
        self.assertTrue(self.admin.is_superuser)
