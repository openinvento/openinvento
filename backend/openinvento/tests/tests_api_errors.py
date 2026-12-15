import json
import re
from http import HTTPStatus
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from rest_framework import exceptions
from rest_framework.test import APIClient

from account_auth.models import CustomUser, InstanceSettings
from inventory.models import Inventory, InventoryEntry, validate_file_size
from inventory.views import InventoryViewSet
from test_support import CREDENTIAL, SHORT_CREDENTIAL

from ..api_errors import (
	ApiError,
	ApiException,
	api_error,
	csrf_failure,
	error_body,
	exception_handler,
	field_error,
	status_body,
)
from ..middleware import ApiErrorMiddleware

REQUIRED_CODES = (
    "validation_error", "csrf_failed", "instance_admin_required", "file_too_large",
    "target_not_allowed", "target_unresolvable", "cannot_remove_own_admin", "cannot_delete_own_account",
    "last_admin_required", "invalid_module_list", "module_unavailable", "release_info_unavailable",
    "invites_disabled", "managed_members_forbidden",
)


class ErrorListTests(SimpleTestCase):
	def test_the_list_holds_every_required_code(self):
		codes = {error.code for error in ApiError}
		for code in REQUIRED_CODES:
			with self.subTest(code=code):
				self.assertIn(code, codes)

	def test_the_code_is_the_lowercase_name(self):
		for error in ApiError:
			with self.subTest(error=error.name):
				self.assertEqual(error.code, error.name.lower())
				self.assertRegex(error.code, r"^[a-z][a-z0-9_]*$")

	def test_every_member_has_a_status_and_an_english_text(self):
		for error in ApiError:
			with self.subTest(error=error.name):
				self.assertGreaterEqual(error.status, 400)
				self.assertLess(error.status, 600)
				self.assertTrue(error.detail.isascii() and error.detail.endswith("."), error.detail)

	def test_no_member_is_an_alias_of_another(self):
		# Members with the same status and text would be one member under two names.
		self.assertEqual(len(ApiError), len(ApiError.__members__))

	def test_target_codes_have_the_status_of_the_target_check(self):
		self.assertEqual(ApiError.TARGET_NOT_ALLOWED.status, 400)
		self.assertEqual(ApiError.TARGET_UNRESOLVABLE.status, 400)

	def test_api_error_uses_the_default_text_and_status(self):
		error = api_error(ApiError.LAST_ADMIN_REQUIRED)
		self.assertIsInstance(error, ApiException)
		self.assertEqual(error.status_code, ApiError.LAST_ADMIN_REQUIRED.status)
		self.assertEqual(error.detail_text, ApiError.LAST_ADMIN_REQUIRED.detail)

	def test_api_error_accepts_another_text_parameters_and_fields(self):
		error = api_error(ApiError.INVITES_DISABLED, "Slow down.", params={"retry_after": 5}, fields={"name": [{"code": "x", "detail": "y"}]})
		self.assertEqual(error.detail_text, "Slow down.")
		self.assertEqual(error.params, {"retry_after": 5})
		self.assertEqual(error.fields, {"name": [{"code": "x", "detail": "y"}]})

	def test_a_plain_string_is_rejected(self):
		for code in ("this_code_does_not_exist", "last_admin_required"):
			with self.subTest(code=code), self.assertRaises(TypeError):
				api_error(code)
		with self.assertRaises(TypeError):
			error_body("not_found")
		with self.assertRaises(TypeError):
			field_error("not_found")

	def test_the_backend_raises_errors_with_constants_only(self):
		pattern = re.compile(r"""(?:api_error|error_body|field_error|_enabled_modules_error)\(\s*["']""")
		hardcoded = []
		for path in sorted(Path(settings.BASE_DIR).rglob("*.py")):
			relative = path.relative_to(settings.BASE_DIR)
			if {"tests", "migrations", ".venv"}.intersection(relative.parts):
				continue
			for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
				if pattern.search(line):
					hardcoded.append(f"{relative}:{number}")
		self.assertEqual(hardcoded, [])


class StatusBodyTests(SimpleTestCase):
	def test_the_code_is_the_name_of_the_http_status(self):
		for status, code in ((401, "unauthorized"), (403, "forbidden"), (404, "not_found"), (429, "too_many_requests"), (500, "internal_server_error")):
			with self.subTest(status=status):
				self.assertEqual(status_body(status)["code"], code)

	def test_an_unknown_status_counts_as_a_generic_client_or_server_error(self):
		self.assertEqual(status_body(499)["code"], "bad_request")
		self.assertEqual(status_body(599)["code"], "internal_server_error")


class ErrorBodyTests(SimpleTestCase):
	def test_body_has_detail_code_and_the_transition_key(self):
		self.assertEqual(
			error_body(ApiError.LAST_ADMIN_REQUIRED),
			{"detail": ApiError.LAST_ADMIN_REQUIRED.detail, "code": "last_admin_required", "error": ApiError.LAST_ADMIN_REQUIRED.detail},
		)

	def test_body_carries_parameters_and_fields(self):
		body = error_body(ApiError.INVITES_DISABLED, params={"retry_after": 5}, fields={"a": [{"code": "x", "detail": "y"}]})
		self.assertEqual(body["params"], {"retry_after": 5})
		self.assertEqual(body["fields"], {"a": [{"code": "x", "detail": "y"}]})


class ExceptionHandlerTests(SimpleTestCase):
	def handle(self, exception):
		return exception_handler(exception, {})

	def test_an_api_error_becomes_the_format(self):
		response = self.handle(api_error(ApiError.INVITES_DISABLED, params={"retry_after": 5}))
		self.assertEqual(response.status_code, ApiError.INVITES_DISABLED.status)
		self.assertEqual(response.data["code"], "invites_disabled")
		self.assertEqual(response.data["params"], {"retry_after": 5})
		self.assertEqual(response.data["error"], response.data["detail"])

	def test_validation_errors_get_the_code_the_fields_and_the_old_keys(self):
		response = self.handle(exceptions.ValidationError({"name": ["This field is required."]}))
		self.assertEqual(response.status_code, 400)
		self.assertEqual(response.data["code"], "validation_error")
		self.assertEqual(response.data["fields"], {"name": [{"code": "invalid", "detail": "This field is required."}]})
		# The field errors stay at the top level while the frontend is not switched yet.
		self.assertEqual(response.data["name"], ["This field is required."])
		self.assertEqual(response.data["error"], response.data["detail"])

	def test_the_codes_of_the_validators_are_kept(self):
		serializer_error = exceptions.ValidationError({"password": [exceptions.ErrorDetail("Too short.", code="password_too_short")]})
		response = self.handle(serializer_error)
		self.assertEqual(response.data["fields"]["password"], [{"code": "password_too_short", "detail": "Too short."}])

	def test_a_field_called_code_does_not_replace_the_error_code(self):
		response = self.handle(exceptions.ValidationError({"code": ["Not valid."]}))
		self.assertEqual(response.data["code"], "validation_error")
		self.assertEqual(response.data["fields"]["code"][0]["detail"], "Not valid.")

	def test_a_plain_validation_message_has_no_field(self):
		response = self.handle(exceptions.ValidationError("Something is wrong."))
		self.assertEqual(response.data["code"], "validation_error")
		self.assertEqual(response.data["fields"], {"non_field_errors": [{"code": "invalid", "detail": "Something is wrong."}]})

	def test_standard_exceptions_get_their_default_codes(self):
		cases = (
			(exceptions.NotAuthenticated(), "unauthorized"),
			(exceptions.PermissionDenied(), "forbidden"),
			(exceptions.NotFound(), "not_found"),
			(exceptions.MethodNotAllowed("PUT"), "method_not_allowed"),
			(exceptions.ParseError(), "bad_request"),
		)
		for exception, code in cases:
			with self.subTest(code=code):
				response = self.handle(exception)
				self.assertEqual(response.data["code"], code)
				self.assertEqual(response.data["error"], response.data["detail"])

	def test_throttling_gets_the_wait_time_as_a_parameter(self):
		response = self.handle(exceptions.Throttled(wait=7))
		self.assertEqual(response.status_code, 429)
		self.assertEqual(response.data["code"], "too_many_requests")
		self.assertEqual(response.data["params"], {"retry_after": 7})

	def test_a_failed_csrf_check_of_the_session_login_has_its_own_code(self):
		response = self.handle(exceptions.PermissionDenied("CSRF Failed: CSRF token missing."))
		self.assertEqual(response.data["code"], "csrf_failed")

	def test_the_csrf_text_stays_readable_for_the_frontend(self):
		# The frontend recognises a rejected origin by this text and shows how to fix the setting.
		message = "CSRF Failed: Origin checking failed - https://app.example does not match any trusted origins."
		response = self.handle(exceptions.PermissionDenied(message))
		self.assertEqual(response.data["code"], "csrf_failed")
		self.assertEqual(response.data["detail"], message)

	def test_other_exceptions_are_left_to_django(self):
		self.assertIsNone(self.handle(RuntimeError("boom")))


class ApiErrorMiddlewareTests(SimpleTestCase):
	"""Error responses that a view builds by hand get the format from the middleware."""

	def run_middleware(self, response, path="/api/anything/"):
		middleware = ApiErrorMiddleware(lambda request: response)
		return middleware(RequestFactory().get(path))

	def test_an_error_key_becomes_detail_and_code(self):
		response = self.run_middleware(JsonResponse({"error": "Hand made."}, status=400))
		body = json.loads(response.content)
		self.assertEqual(body["detail"], "Hand made.")
		self.assertEqual(body["code"], "bad_request")
		self.assertEqual(body["error"], "Hand made.")

	def test_a_detail_key_keeps_its_text_and_gets_the_default_code_of_the_status(self):
		body = json.loads(self.run_middleware(JsonResponse({"detail": "Gone."}, status=404)).content)
		self.assertEqual((body["detail"], body["code"]), ("Gone.", "not_found"))

	def test_field_keys_become_fields_and_stay_at_the_top_level(self):
		body = json.loads(self.run_middleware(JsonResponse({"file": "A file is required."}, status=400)).content)
		self.assertEqual(body["code"], "validation_error")
		self.assertEqual(body["fields"], {"file": [{"code": "invalid", "detail": "A file is required."}]})
		self.assertEqual(body["file"], "A file is required.")

	def test_the_wait_time_of_a_rate_limit_becomes_a_parameter(self):
		response = JsonResponse({"detail": "Slow down."}, status=429)
		response["Retry-After"] = "12"
		body = json.loads(self.run_middleware(response).content)
		self.assertEqual(body["code"], "too_many_requests")
		self.assertEqual(body["params"], {"retry_after": 12})

	def test_a_body_that_already_has_the_format_is_kept(self):
		original = {"detail": "Nope.", "code": "forbidden", "error": "Nope."}
		body = json.loads(self.run_middleware(JsonResponse(original, status=403)).content)
		self.assertEqual(body, original)

	def test_a_html_error_page_becomes_json(self):
		response = self.run_middleware(HttpResponse("<h1>Server Error</h1>", status=500))
		self.assertEqual(response["Content-Type"], "application/json")
		self.assertEqual(json.loads(response.content)["code"], "internal_server_error")
		self.assertEqual(response["Content-Length"], str(len(response.content)))

	def test_success_and_other_paths_are_not_touched(self):
		ok = JsonResponse({"x": 1})
		self.assertEqual(self.run_middleware(ok).content, ok.content)
		page = HttpResponse("<h1>Not found</h1>", status=404)
		self.assertEqual(self.run_middleware(page, path="/app/missing").content, b"<h1>Not found</h1>")

	def test_streamed_files_are_not_touched(self):
		stream = StreamingHttpResponse(iter([b"data"]), status=404)
		self.assertIs(self.run_middleware(stream), stream)


class CsrfFailureViewTests(SimpleTestCase):
	def test_api_paths_answer_with_json_and_the_reason(self):
		request = RequestFactory().post("/api/login/")
		response = csrf_failure(request, reason="CSRF token missing.")
		self.assertEqual(response.status_code, 403)
		self.assertEqual(response["Content-Type"], "application/json")
		body = json.loads(response.content)
		self.assertEqual(body["code"], "csrf_failed")
		# The frontend retries once after it recognises this text.
		self.assertRegex(body["detail"], r"(?i)csrf verification failed")
		self.assertIn("CSRF token missing.", body["detail"])
		self.assertEqual(body["error"], body["detail"])

	def test_other_paths_keep_the_page_of_django(self):
		response = csrf_failure(RequestFactory().post("/app/"), reason="CSRF token missing.")
		self.assertEqual(response.status_code, 403)
		self.assertIn("text/html", response["Content-Type"])


class ErrorResponsesBelowApiTests(TestCase):
	def setUp(self):
		self.user = CustomUser.objects.create_user(username="member", password=CREDENTIAL, name="Member")
		self.client = APIClient()
		self.client.force_login(self.user)

	def test_field_errors_of_a_view_are_listed_per_field(self):
		response = self.client.post("/api/article-attachments/", {}, format="multipart")
		self.assertEqual(response.status_code, 400)
		body = response.json()
		self.assertEqual(body["code"], "parameter_required")
		self.assertEqual(body["params"], {"parameter": "entry"})
		self.assertEqual(body["fields"]["entry"][0]["code"], "parameter_required")

	def test_a_missing_object_is_not_found(self):
		response = self.client.get("/api/entries/00000000-0000-4000-8000-000000000000/")
		self.assertEqual(response.status_code, 404)
		self.assertEqual(response.json()["code"], "not_found")
		self.assertEqual(response.json()["detail"], "Not found.")

	def test_an_unknown_api_path_answers_with_json_instead_of_html(self):
		response = self.client.get("/api/this-does-not-exist/")
		self.assertEqual(response.status_code, 404)
		self.assertEqual(response["Content-Type"], "application/json")
		self.assertEqual(response.json()["code"], "not_found")

	def test_the_texts_stay_english_for_other_languages(self):
		response = self.client.get("/api/this-does-not-exist/", HTTP_ACCEPT_LANGUAGE="de")
		self.assertEqual(response.json()["detail"], HTTPStatus.NOT_FOUND.phrase)
		response = self.client.get("/api/entries/00000000-0000-4000-8000-000000000000/", HTTP_ACCEPT_LANGUAGE="de-DE,de;q=0.9")
		self.assertEqual(response.json()["detail"], "Not found.")

	def test_an_unhandled_exception_answers_with_json(self):
		self.client.raise_request_exception = False
		with patch.object(InventoryViewSet, "list", side_effect=RuntimeError("boom")):
			response = self.client.get("/api/inventories/")
		self.assertEqual(response.status_code, 500)
		self.assertEqual(response["Content-Type"], "application/json")
		self.assertEqual(response.json()["code"], "internal_server_error")
		self.assertNotIn("boom", response.content.decode())

	def test_a_failed_csrf_check_has_its_own_code(self):
		client = APIClient(enforce_csrf_checks=True)
		client.force_login(self.user)
		response = client.post("/api/api-keys/", {"name": "key"}, format="json")
		self.assertEqual(response.status_code, 403)
		self.assertEqual(response.json()["code"], "csrf_failed")

	def test_requests_without_login_get_a_code_too(self):
		response = APIClient().get("/api/users/")
		self.assertIn(response.status_code, (401, 403))
		self.assertIn(response.json()["code"], ("unauthorized", "forbidden"))

	def test_successful_responses_are_not_touched(self):
		response = self.client.get("/api/health")
		self.assertEqual(response.json(), {"status": "healthy"})

	def test_pages_outside_api_stay_as_they_are(self):
		response = self.client.get("/definitely-not-a-route")
		self.assertEqual(response.status_code, 404)
		self.assertNotEqual(response["Content-Type"], "application/json")


class CodesOfConvertedEndpointsTests(TestCase):
	def setUp(self):
		self.admin = CustomUser.objects.create_superuser(username="admin", password=CREDENTIAL, name="Admin")
		self.member = CustomUser.objects.create_user(username="member", password=CREDENTIAL, name="Member")
		self.inventory = Inventory.objects.create(name="Home")
		self.inventory.users.add(self.admin, self.member)
		self.client = APIClient()
		self.client.force_login(self.admin)

	def assert_error(self, response, status, code):
		self.assertEqual(response.status_code, status, response.content)
		body = response.json()
		self.assertEqual(body["code"], code)
		self.assertEqual(body["detail"], ApiError[code.upper()].detail)
		self.assertEqual(body["error"], body["detail"])
		return body

	def test_an_administrator_cannot_remove_their_own_administrator_access(self):
		response = self.client.patch(f"/api/users/{self.admin.uuid}/", {"is_superuser": False}, format="json")
		self.assert_error(response, 400, "cannot_remove_own_admin")

	def test_an_administrator_cannot_delete_their_own_account(self):
		response = self.client.delete(f"/api/users/{self.admin.uuid}/")
		self.assert_error(response, 400, "cannot_delete_own_account")

	def test_the_module_list_must_be_a_list(self):
		response = self.client.patch("/api/instance-settings/", {"enabled_modules": "loans"}, format="json")
		body = self.assert_error(response, 400, "invalid_module_list")
		self.assertEqual(body["fields"]["enabled_modules"][0]["code"], "invalid_module_list")

	def test_unavailable_modules_are_rejected_with_a_code(self):
		response = self.client.patch("/api/instance-settings/", {"enabled_modules": ["does_not_exist"]}, format="json")
		self.assert_error(response, 400, "module_unavailable")

	def test_a_failed_release_check_has_a_code(self):
		fetcher = Mock()
		fetcher.fetch_latest_release.side_effect = RuntimeError("offline")
		with patch("openinvento.views.VersionFetcher", return_value=fetcher):
			response = self.client.get("/api/instance-settings/version-check/")
		self.assert_error(response, 503, "release_info_unavailable")

	def test_a_disabled_email_login_has_a_code(self):
		InstanceSettings.objects.update_or_create(pk=1, defaults={"allow_email_login": False})
		response = APIClient().post("/api/login/", {"identifier": "admin@example.com", "password": CREDENTIAL}, format="json")
		self.assert_error(response, 403, "email_login_disabled")

	@override_settings(ENABLE_SIGNUP=False)
	def test_a_disabled_signup_has_a_code(self):
		response = APIClient().post("/api/signup/", {"username": "new", "password": CREDENTIAL}, format="json")
		self.assert_error(response, 403, "signup_disabled")

	@override_settings(ALLOW_INVENTORY_USER_INVITES=False)
	def test_disabled_invites_have_a_code(self):
		response = self.client.post(f"/api/inventories/{self.inventory.uuid}/members/", {"user_uuid": str(self.member.uuid)}, format="json")
		self.assert_error(response, 403, "invites_disabled")

	@override_settings(OIDC_GROUP_SYNC=True, OIDC_GROUP_INVENTORIES=["managed-group"], ALLOW_INVENTORY_USER_INVITES=True)
	def test_members_of_a_managed_inventory_cannot_be_changed_by_hand(self):
		self.inventory.oidc_group = "managed-group"
		self.inventory.save()
		response = self.client.post(f"/api/inventories/{self.inventory.uuid}/members/", {"user_uuid": str(self.member.uuid)}, format="json")
		self.assert_error(response, 403, "managed_members_forbidden")

	@override_settings(OIDC_GROUP_SYNC=True, OIDC_GROUP_INVENTORIES=["managed-group"])
	def test_only_instance_administrators_delete_a_managed_inventory(self):
		self.inventory.oidc_group = "managed-group"
		self.inventory.save()
		self.client.force_login(self.member)
		response = self.client.delete(f"/api/inventories/{self.inventory.uuid}/")
		self.assertEqual(response.status_code, 403)
		body = response.json()
		self.assertEqual(body["code"], "instance_admin_required")
		self.assertEqual(body["detail"], "Only instance administrators can delete an inventory managed by single sign-on.")
		self.assertEqual(body["error"], body["detail"])


class UploadSizeTests(TestCase):
	def test_the_validator_raises_the_code_with_an_english_text(self):
		with override_settings(MAX_FILE_SIZE=2 * 1024 * 1024), self.assertRaises(DjangoValidationError) as raised:
			validate_file_size(SimpleNamespace(size=3 * 1024 * 1024))
		self.assertEqual(raised.exception.code, "file_too_large")
		self.assertEqual(raised.exception.messages, ["The file must not be larger than 2 MB."])

	def test_a_file_within_the_limit_passes(self):
		with override_settings(MAX_FILE_SIZE=2 * 1024 * 1024):
			validate_file_size(SimpleNamespace(size=1024))

	@override_settings(MAX_FILE_SIZE=10)
	def test_an_oversized_attachment_answers_with_the_code(self):
		user = CustomUser.objects.create_user(username="uploader", password=CREDENTIAL, name="Uploader")
		inventory = Inventory.objects.create(name="Home")
		inventory.users.add(user)
		entry = InventoryEntry.objects.create(inventory=inventory, type="article", name="Manual holder")
		client = APIClient()
		client.force_login(user)

		response = client.post(
			f"/api/article-attachments/?entry={entry.uuid}",
			{"file": SimpleUploadedFile("note.txt", b"x" * 100, content_type="text/plain")},
			format="multipart",
		)

		self.assertEqual(response.status_code, 400, response.content)
		body = response.json()
		self.assertEqual(body["code"], "validation_error")
		self.assertIn("file_too_large", [item["code"] for item in body["fields"]["file"]])


class CodesOfFurtherEndpointsTests(TestCase):
	def setUp(self):
		self.user = CustomUser.objects.create_user(username="member", password=CREDENTIAL, name="Member")
		self.inventory = Inventory.objects.create(name="Home")
		self.inventory.users.add(self.user)
		self.entry = InventoryEntry.objects.create(inventory=self.inventory, type="article", name="Drill")
		self.client = APIClient()
		self.client.force_login(self.user)

	def assert_error(self, response, status, code, params=None):
		self.assertEqual(response.status_code, status, response.content)
		body = response.json()
		self.assertEqual(body["code"], code)
		self.assertEqual(body["error"], body["detail"])
		if params is not None:
			self.assertEqual(body["params"], params)
		return body

	def test_search_names_the_missing_parameter(self):
		self.assert_error(self.client.get("/api/search/", {"inventory": str(self.inventory.uuid)}), 400, "parameter_required", {"parameter": "q"})
		self.assert_error(self.client.get("/api/search/", {"q": "Drill"}), 400, "parameter_required", {"parameter": "inventory"})

	def test_an_unknown_code_is_a_404_with_its_own_code(self):
		response = self.client.post("/api/codes/lookup/", {"label_code": "ZZZZZZZZ"}, format="json")
		self.assert_error(response, 404, "code_not_found")

	def test_the_code_lookup_needs_a_code(self):
		self.assert_error(self.client.post("/api/codes/lookup/", {}, format="json"), 400, "parameter_required", {"parameter": "identifier"})

	def test_the_code_pdf_names_the_invalid_parameter(self):
		uuids = [str(self.entry.uuid)]
		response = self.client.post("/api/codes/pdf/", {"uuids": uuids, "code_type": "hologram"}, format="json")
		self.assert_error(response, 400, "invalid_parameter", {"parameter": "code_type", "allowed": ["qr", "barcode"]})
		response = self.client.post("/api/codes/pdf/", {"uuids": []}, format="json")
		self.assert_error(response, 400, "invalid_parameter", {"parameter": "uuids"})

	def test_the_code_pdf_lists_inaccessible_items(self):
		other = Inventory.objects.create(name="Other")
		foreign = InventoryEntry.objects.create(inventory=other, type="article", name="Foreign")
		response = self.client.post("/api/codes/pdf/", {"uuids": [str(foreign.uuid)]}, format="json")
		self.assert_error(response, 400, "inaccessible_items", {"uuids": [str(foreign.uuid)]})

	def test_attachments_need_an_entry_and_a_file(self):
		self.assert_error(self.client.get("/api/article-attachments/"), 400, "parameter_required", {"parameter": "entry"})
		response = self.client.post(f"/api/article-attachments/?entry={self.entry.uuid}", {}, format="multipart")
		self.assert_error(response, 400, "file_required")

	def test_an_attachment_delete_needs_an_id(self):
		response = self.client.delete(f"/api/article-attachments/?entry={self.entry.uuid}")
		self.assert_error(response, 400, "parameter_required", {"parameter": "id"})

	def test_the_barcode_lookup_checks_barcode_inventory_and_provider(self):
		self.assert_error(self.client.post("/api/barcodes/lookup/", {"barcode": ""}, format="json"), 400, "invalid_parameter", {"parameter": "barcode"})
		response = self.client.post("/api/barcodes/lookup/", {"barcode": "4006381333931", "inventory": "nope"}, format="json")
		self.assert_error(response, 400, "inventory_not_accessible")
		response = self.client.post("/api/barcodes/lookup/", {"barcode": "4006381333931", "inventory": str(self.inventory.uuid)}, format="json")
		self.assert_error(response, 503, "provider_not_configured", {"type": "barcode_lookup"})

	def test_the_image_import_checks_its_input(self):
		self.assert_error(self.client.post("/api/entries/magic-import/", {}, format="multipart"), 400, "parameter_required", {"parameter": "image"})
		bad = SimpleUploadedFile("note.png", b"not an image", content_type="image/png")
		self.assert_error(self.client.post("/api/entries/magic-import/", {"image": bad}, format="multipart"), 400, "invalid_image")
		wrong_type = SimpleUploadedFile("note.txt", b"text", content_type="text/plain")
		self.assert_error(self.client.post("/api/entries/magic-import/", {"image": wrong_type}, format="multipart"), 400, "invalid_image")

	def test_login_errors_have_codes_and_keep_their_status(self):
		anonymous = APIClient()
		self.assert_error(anonymous.post("/api/login/", {}, format="json"), 400, "credentials_required")
		response = anonymous.post("/api/login/", {"username": "member", "password": SHORT_CREDENTIAL}, format="json")
		self.assert_error(response, 401, "invalid_credentials")

	def test_api_key_names_and_notification_updates_are_checked(self):
		self.assert_error(self.client.post("/api/api-keys/", {}, format="json"), 400, "parameter_required", {"parameter": "name"})
		long_name = self.client.post("/api/api-keys/", {"name": "x" * 51}, format="json")
		self.assert_error(long_name, 400, "invalid_parameter", {"parameter": "name", "max_length": 50})


class OldTopLevelKeysTests(SimpleTestCase):
	"""Errors that endpoints built by hand before kept their field names at the top level. They stay there during the
	transition, like ``error``, so that existing clients keep working."""

	def handle(self, exception):
		return exception_handler(exception, {}).data

	def test_a_required_parameter_keeps_its_name_at_the_top_level(self):
		data = self.handle(api_error(ApiError.PARAMETER_REQUIRED, params={"parameter": "image"},
			fields={"image": [{"code": "parameter_required", "detail": ApiError.PARAMETER_REQUIRED.detail}]}))
		self.assertEqual(data["image"], ApiError.PARAMETER_REQUIRED.detail)
		self.assertEqual(data["fields"]["image"][0]["code"], "parameter_required")

	def test_an_invalid_parameter_keeps_its_name_at_the_top_level(self):
		data = self.handle(api_error(ApiError.INVALID_PARAMETER, params={"parameter": "name", "max_length": 50},
			fields={"name": [{"code": "invalid_parameter", "detail": ApiError.INVALID_PARAMETER.detail}]}))
		self.assertEqual(data["name"], ApiError.INVALID_PARAMETER.detail)
		self.assertEqual(data["params"], {"parameter": "name", "max_length": 50})

	def test_a_field_named_like_a_key_of_the_format_does_not_replace_it(self):
		fields = {name: [{"code": "parameter_required", "detail": "x"}] for name in ("code", "detail", "error", "params", "fields")}
		data = self.handle(api_error(ApiError.PARAMETER_REQUIRED, params={"parameter": "code"}, fields=fields))
		self.assertEqual(data["code"], "parameter_required")
		self.assertEqual(data["detail"], ApiError.PARAMETER_REQUIRED.detail)
		self.assertEqual(data["error"], data["detail"])
		self.assertEqual(data["params"], {"parameter": "code"})
		self.assertEqual(set(data["fields"]), {"code", "detail", "error", "params", "fields"})

	def test_old_keys_can_be_given_explicitly(self):
		data = self.handle(api_error(ApiError.INACCESSIBLE_ITEMS, params={"uuids": ["a"]}, old_keys={"uuids": ["a"]}))
		self.assertEqual(data["uuids"], ["a"])
		self.assertEqual(data["params"], {"uuids": ["a"]})

	def test_an_error_without_fields_gets_no_further_keys(self):
		data = self.handle(api_error(ApiError.INVITES_DISABLED, params={"retry_after": 5}))
		self.assertEqual(set(data), {"detail", "code", "error", "params"})

	def test_validation_errors_keep_their_lists_at_the_top_level(self):
		data = self.handle(exceptions.ValidationError({"name": ["This field is required."]}))
		self.assertEqual(data["name"], ["This field is required."])


class OldTopLevelKeysOfEndpointsTests(TestCase):
	def setUp(self):
		self.user = CustomUser.objects.create_user(username="old-keys", password=CREDENTIAL)
		self.inventory = Inventory.objects.create(name="Home")
		self.inventory.users.add(self.user)
		self.client = APIClient()
		self.client.force_authenticate(self.user)

	def test_the_code_pdf_still_lists_the_inaccessible_items_at_the_top_level(self):
		foreign = InventoryEntry.objects.create(name="Foreign", type="area", inventory=Inventory.objects.create(name="Other"))
		response = self.client.post("/api/codes/pdf/", {"uuids": [str(foreign.uuid)]}, format="json")
		self.assertEqual(response.status_code, 400, response.content)
		body = response.json()
		self.assertEqual(body["code"], "inaccessible_items")
		self.assertEqual(body["uuids"], [str(foreign.uuid)])

	def test_the_api_key_name_stays_at_the_top_level(self):
		self.client.force_login(self.user)
		response = self.client.post("/api/api-keys/", {"name": ""}, format="json")
		self.assertEqual(response.status_code, 400, response.content)
		self.assertIn("name", response.json())
