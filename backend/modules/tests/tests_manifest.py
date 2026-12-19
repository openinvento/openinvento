import json
import tempfile
from dataclasses import replace
from pathlib import Path

from django.core import checks
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from account_auth.models import CustomUser, InstanceSettings
from test_support import CREDENTIAL

from ..checks import check_anonymous_module_views, check_module
from ..manifest import ManifestError, ModuleManifest, load_manifest
from ..registry import get_available_modules


class ManifestTests(SimpleTestCase):
    def load(self, content):
        with tempfile.TemporaryDirectory() as directory:
            if content is not None:
                text = content if isinstance(content, str) else json.dumps(content)
                Path(directory, "module.json").write_text(text, encoding="utf-8")
            return load_manifest("example", directory)

    def assert_invalid(self, content, message):
        with self.assertRaisesRegex(ManifestError, message):
            self.load(content)

    def test_valid_manifest(self):
        manifest = self.load({"name": " Example ", "description": "Does things.", "uses": ["page", "entry-card"]})
        self.assertEqual(manifest, ModuleManifest(name="Example", description="Does things.", uses=("page", "entry-card")))

    def test_description_and_uses_are_optional(self):
        self.assertEqual(self.load({"name": "Example"}), ModuleManifest(name="Example", description="", uses=()))

    def test_invalid_manifests_name_the_module_and_the_problem(self):
        self.assert_invalid(None, r"^Module 'example': module.json is missing")
        self.assert_invalid("{not json", "can't be read")
        self.assert_invalid([], "must contain a JSON object")
        self.assert_invalid({"name": "Example", "label": "x"}, "unknown keys: label")
        self.assert_invalid({"description": "No name"}, '"name"')
        self.assert_invalid({"name": "  "}, '"name"')
        self.assert_invalid({"name": {"en": "Example"}}, '"name"')
        self.assert_invalid({"name": "Example", "description": 1}, '"description"')
        self.assert_invalid({"name": "Example", "uses": "page"}, '"uses" that is not a list')
        self.assert_invalid({"name": "Example", "uses": ["pages"]}, 'unknown "uses" values: pages')
        self.assert_invalid({"name": "Example", "uses": ["page", "page"]}, "more than once")

    def test_every_installed_module_has_a_manifest(self):
        modules = {module.name: module.manifest for module in get_available_modules()}
        self.assertEqual(modules["loans"].uses, ("page",))
        self.assertEqual(modules["publicpage"].uses, ("entry-card", "public-page"))
        self.assertEqual(modules["metrics"].uses, ())


class AnonymousViewCheckTests(SimpleTestCase):
    def module(self, patterns, uses=()):
        loans = next(module for module in get_available_modules() if module.name == "loans")
        return replace(
            loans,
            name="example",
            urlconf=patterns,
            manifest=ModuleManifest(name="Example", description="", uses=uses),
        )

    def check(self, patterns, uses=()):
        from modules.tests import urls_check

        module = self.module(getattr(urls_check, patterns), uses)
        return check_module(module)

    def test_views_that_need_a_login_pass(self):
        self.assertEqual(self.check("signed_in"), [])

    def test_anonymous_view_without_public_page_fails(self):
        errors = self.check("open_view")
        self.assertEqual([error.id for error in errors], ["modules.E001"])
        self.assertEqual(errors[0].level, checks.ERROR)
        self.assertIn("/api/loans/nested/open/", errors[0].msg)
        self.assertIn("AllowAny", errors[0].msg)

    def test_read_only_anonymous_view_fails(self):
        errors = self.check("read_only")
        self.assertIn("IsAuthenticatedOrReadOnly", errors[0].msg)

    def test_plain_django_view_fails(self):
        errors = self.check("plain")
        self.assertIn("not a Django REST framework view", errors[0].msg)

    def test_permissions_given_to_as_view_count(self):
        self.assertIn("AllowAny", self.check("as_view_override")[0].msg)

    def test_combined_permissions_are_followed(self):
        self.assertIn("AllowAny", self.check("or_any")[0].msg)
        self.assertEqual(self.check("and_signed_in"), [])
        self.assertIn("can't follow", self.check("negated")[0].msg)

    def test_unknown_permission_needs_a_login_permission_next_to_it(self):
        self.assertIn("OwnPermission", self.check("own_permission")[0].msg)
        self.assertEqual(self.check("own_with_login"), [])

    def test_every_listed_permission_must_allow_the_request(self):
        self.assertEqual(self.check("listed_with_allow_any"), [])

    def test_view_without_authentication_but_with_login_permission_passes(self):
        # Nobody can open it, which is a bug, but not a public view.
        self.assertEqual(self.check("no_authentication"), [])

    def test_subclass_of_a_login_permission_counts_as_unknown(self):
        self.assertIn("LoginSubclass", self.check("login_subclass")[0].msg)

    def test_overridden_get_permissions_counts_as_anonymous(self):
        self.assertIn("get_permissions()", self.check("choosing")[0].msg)
        self.assertIn("get_permissions()", self.check("choosing_in_as_view")[0].msg)

    def test_anonymous_view_with_public_page_passes(self):
        self.assertEqual(self.check("open_view", uses=("public-page",)), [])

    def test_installed_modules_pass(self):
        self.assertEqual(check_anonymous_module_views(), [])


class ModuleListAPITests(TestCase):
    def setUp(self):
        settings = InstanceSettings.get_solo()
        settings.enabled_modules = ["publicpage"]
        settings.save()
        self.client = APIClient()
        self.admin = CustomUser.objects.create_user(username="admin", password=CREDENTIAL, is_staff=True)
        self.client.force_authenticate(user=self.admin)

    def test_instance_settings_list_modules_with_their_manifest(self):
        response = self.client.get("/api/instance-settings/")
        self.assertEqual(response.status_code, 200)
        modules = {module["name"]: module for module in response.data["available_modules"]}
        self.assertEqual(modules["publicpage"]["label"], "Public page")
        self.assertTrue(modules["publicpage"]["description"])
        self.assertEqual(modules["publicpage"]["uses"], ["entry-card", "public-page"])
        self.assertEqual(modules["loans"]["uses"], ["page"])

    def test_enabled_modules_come_with_their_uses(self):
        response = self.client.get("/api/modules/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"modules": ["publicpage"], "uses": {"publicpage": ["entry-card", "public-page"]}})
