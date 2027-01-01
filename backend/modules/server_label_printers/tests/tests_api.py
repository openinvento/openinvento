import base64
import json
from io import BytesIO
from unittest import mock

from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from account_auth.models import CustomUser, InstanceSettings, UserAPIKey
from inventory.models import Inventory, InventoryEntry, Label
from test_support import CLIENT_VALUE, CREDENTIAL, EMPTY_VALUE, HMAC_CLIENT_VALUE

from ..models import LabelPrinter
from ..problems import STATUS, Problem
from ..webhook import Result
from .receiver import PRINTER_ADDRESS, Receiver, status
from .tests_addresses import answers

BASE = "/api/server-label-printers"
URL = f"http://{PRINTER_ADDRESS}:8123/api/webhook/a-secret-id"
# The name of the field, so the values below are not taken for passwords of ours.
SIGNING_KEY = "secret"


@override_settings(APP_URL="https://go2x.de", SCAN_BASE_URL="")
class PrinterTestCase(TestCase):
    def setUp(self):
        settings = InstanceSettings.get_solo()
        settings.enabled_modules = ["server_label_printers"]
        settings.qr_codes_include_url = True
        settings.save()

        self.admin = CustomUser.objects.create_user(username="admin", password=CREDENTIAL, is_superuser=True, is_staff=True)
        self.member = CustomUser.objects.create_user(username="member", password=CREDENTIAL)
        self.stranger = CustomUser.objects.create_user(username="stranger", password=CREDENTIAL)
        self.inventory = Inventory.objects.create(name="Workshop")
        self.inventory.users.add(self.member)
        self.other_inventory = Inventory.objects.create(name="Home")
        self.other_inventory.users.add(self.member, self.stranger)
        self.drill = InventoryEntry.objects.create(name="Drill", type="article", inventory=self.inventory)
        self.saw = InventoryEntry.objects.create(name="Säge", type="article", inventory=self.inventory)
        self.sofa = InventoryEntry.objects.create(name="Sofa", type="article", inventory=self.other_inventory)
        self.printer = LabelPrinter(inventory=self.inventory, name="Tape printer", media="tze-12-360")
        self.printer.url = URL
        self.printer.secret = HMAC_CLIENT_VALUE
        self.printer.save()
        self.client = APIClient()

    def sign_in(self, user):
        self.client.force_login(user)

    def print_url(self, printer=None):
        return f"{BASE}/printers/{(printer or self.printer).uuid}/print/"

    def print(self, *entries, **options):
        return self.client.post(self.print_url(), {"uuids": [str(entry.uuid) for entry in entries], **options}, format="json")


class MemberTests(PrinterTestCase):
    def test_members_see_names_and_label_sizes_only(self):
        self.sign_in(self.member)
        response = self.client.get(f"{BASE}/printers/", {"inventory": str(self.inventory.uuid)})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"printers": [{"uuid": str(self.printer.uuid), "name": "Tape printer", "media": "tze-12-360"}]})
        self.assertNotIn("a-secret-id", response.content.decode())

    def test_only_members_of_the_inventory_see_and_use_its_printers(self):
        self.sign_in(self.stranger)
        self.assertEqual(self.client.get(f"{BASE}/printers/", {"inventory": str(self.inventory.uuid)}).status_code, 404)
        with mock.patch("modules.server_label_printers.views.send_labels") as send:
            self.assertEqual(self.print(self.drill).status_code, 404)
        send.assert_not_called()

    def test_the_list_needs_an_inventory(self):
        self.sign_in(self.member)
        self.assertEqual(self.client.get(f"{BASE}/printers/").status_code, 400)
        self.assertEqual(self.client.get(f"{BASE}/printers/", {"inventory": "x"}).status_code, 400)

    def test_nobody_gets_in_without_signing_in(self):
        for method, path in (("get", "/printers/"), ("post", f"/printers/{self.printer.uuid}/print/"), ("get", "/manage/"), ("post", f"/manage/{self.printer.uuid}/test/")):
            with self.subTest(path=path):
                self.assertIn(getattr(self.client, method)(BASE + path).status_code, (401, 403))

    def test_an_api_key_is_not_enough(self):
        _, secret = UserAPIKey.objects.create_key(name="automation", user=self.admin)
        self.inventory.users.add(self.admin)
        self.client.credentials(HTTP_AUTHORIZATION=f"Api-Key {secret}")
        with mock.patch("modules.server_label_printers.views.send_labels") as send:
            self.assertIn(self.print(self.drill).status_code, (401, 403))
            self.assertIn(self.client.get(f"{BASE}/manage/", {"inventory": str(self.inventory.uuid)}).status_code, (401, 403))
        send.assert_not_called()

    def test_members_cannot_manage_printers(self):
        self.sign_in(self.member)
        requests = (
            ("get", "/manage/", {"inventory": str(self.inventory.uuid)}),
            ("post", "/manage/", {"inventory": str(self.inventory.uuid), "name": "Mine", "media": "tze-12-360", "url": URL}),
            ("patch", f"/manage/{self.printer.uuid}/", {"url": "http://10.0.0.9/mine"}),
            ("delete", f"/manage/{self.printer.uuid}/", None),
            ("post", f"/manage/{self.printer.uuid}/test/", None),
        )
        with mock.patch("modules.server_label_printers.views.send_labels") as send:
            for method, path, data in requests:
                with self.subTest(method=method, path=path):
                    response = getattr(self.client, method)(BASE + path, data, format=None if method == "get" else "json")
                    self.assertEqual(response.status_code, 403)
                    self.assertEqual(response.json()["code"], "instance_admin_required")
        send.assert_not_called()
        self.printer.refresh_from_db()
        self.assertEqual(self.printer.url, URL)
        self.assertEqual(LabelPrinter.objects.count(), 1)

    def test_a_disabled_module_has_no_api(self):
        settings = InstanceSettings.get_solo()
        settings.enabled_modules = []
        settings.save()
        self.sign_in(self.member)
        self.assertEqual(self.client.get(f"{BASE}/printers/", {"inventory": str(self.inventory.uuid)}).status_code, 404)


class PrintTests(PrinterTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in(self.member)

    def sent(self, *entries, **options):
        """Print and return the response and the payloads the driver got."""
        with mock.patch("modules.server_label_printers.views.send_labels", side_effect=lambda printer, payloads: Result(len(payloads), len(payloads))) as send:
            response = self.print(*entries, **options)
        return response, (send.call_args.args[1] if send.called else None)

    def test_prints_the_selection_in_its_order_on_the_label_size_of_the_printer(self):
        # The size chosen on the page doesn't count: the printer has one tape in it.
        response, payloads = self.sent(self.saw, self.drill, media="tze-36-360", name=True)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {"sent": 2, "total": 2, "problem": None})
        self.assertEqual([payload["name"] for payload in payloads], ["Säge", "Drill"])
        self.assertEqual([(payload["position"], payload["total"]) for payload in payloads], [(1, 2), (2, 2)])
        self.assertEqual(len({payload["job"] for payload in payloads}), 1)
        first = payloads[0]
        self.assertEqual((first["media"], first["layout"], first["dpi"], first["test"]), ("tze-12-360", "narrow", 360, False))
        self.assertEqual(first["entry"], str(self.saw.uuid))
        # The label code that was created for the entry, grouped as the inventory prints it.
        code = Label.objects.get(entry=self.saw).code
        self.assertEqual(first["code"], f"{code[:4]}-{code[4:]}")
        self.assertEqual(first["qr_value"], f"HTTPS://GO2X.DE/I/{code}")
        image = Image.open(BytesIO(base64.b64decode(first["image"].split(",", 1)[1])))
        self.assertEqual((image.width, image.height), (first["image_width"], first["image_height"]))
        self.assertEqual(image.height, 150)

    def test_takes_the_options_of_the_label_download(self):
        response, payloads = self.sent(self.drill, content="identifier")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(payloads[0]["code"], self.drill.identifier)
        self.assertFalse(Label.objects.exists())

    def test_refuses_a_layout_that_does_not_fit_the_printer(self):
        response, payloads = self.sent(self.drill, layout="large")
        self.assertEqual((response.status_code, response.json()["code"]), (400, "invalid_parameter"))
        self.assertIsNone(payloads)

    def test_prints_nothing_of_another_inventory(self):
        # The member may see the sofa, but this printer belongs to the workshop.
        response, payloads = self.sent(self.drill, self.sofa)

        self.assertEqual((response.status_code, response.json()["code"]), (400, "inaccessible_items"))
        self.assertEqual(response.json()["params"]["uuids"], [str(self.sofa.uuid)])
        self.assertIsNone(payloads)
        self.assertFalse(Label.objects.exists())

    def test_sends_nothing_if_one_label_cannot_be_drawn(self):
        self.saw.name = "鋸"
        self.saw.save()
        response, payloads = self.sent(self.drill, self.saw, name=True)

        self.assertEqual((response.status_code, response.json()["code"]), (400, "label_name_unprintable"))
        self.assertIsNone(payloads)
        self.assertFalse(Label.objects.exists())

    def test_needs_a_selection(self):
        for data in ({}, {"uuids": []}, {"uuids": "x"}, [1]):
            with self.subTest(data=data):
                with mock.patch("modules.server_label_printers.views.send_labels") as send:
                    response = self.client.post(self.print_url(), data, format="json")
                self.assertEqual(response.status_code, 400)
                send.assert_not_called()

    def test_says_how_many_labels_were_sent_when_the_receiver_fails(self):
        with mock.patch("modules.server_label_printers.views.send_labels", return_value=Result(1, 2, Problem(STATUS, 500))):
            response = self.print(self.drill, self.saw)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"sent": 1, "total": 2, "problem": {"code": "status", "status": 500}})

    def test_a_printer_with_an_unknown_label_size_does_not_print(self):
        LabelPrinter.objects.filter(pk=self.printer.pk).update(media="gone-1-100")
        response, payloads = self.sent(self.drill)
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(payloads)

    def test_the_labels_reach_the_receiver(self):
        receiver = Receiver(status(200), status(503))
        self.addCleanup(receiver.close)
        with receiver.reachable():
            response = self.print(self.drill, self.saw)

        self.assertEqual(response.json(), {"sent": 1, "total": 2, "problem": {"code": "status", "status": 503}})
        self.assertEqual(receiver.connected_to, [(PRINTER_ADDRESS, 8123)] * 2)
        first = receiver.requests[0]
        self.assertEqual(first.path, "/api/webhook/a-secret-id")
        self.assertTrue(first.headers["x-openinvento-signature"].startswith("sha256="))
        self.assertEqual(json.loads(first.body)["name"], "Drill")
        # Nothing of the receiver or the address is in the answer.
        self.assertNotIn("a-secret-id", response.content.decode())


class ManageTests(PrinterTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in(self.admin)

    def create(self, **fields):
        data = {"inventory": str(self.inventory.uuid), "name": "Niimbot", "media": "tze-24-360", "url": "https://hooks.example/label", **fields}
        with mock.patch("socket.getaddrinfo", return_value=answers("1.1.1.1")):
            return self.client.post(f"{BASE}/manage/", data, format="json")

    def test_administrators_see_the_address_but_never_the_secret(self):
        response = self.client.get(f"{BASE}/manage/", {"inventory": str(self.inventory.uuid)})

        self.assertEqual(response.status_code, 200)
        [listed] = response.json()["printers"]
        self.assertTrue(listed.pop("has_secret"))
        self.assertEqual(
            listed,
            {
                "uuid": str(self.printer.uuid),
                "name": "Tape printer",
                "media": "tze-12-360",
                "driver": "webhook",
                "url": URL,
                "verify_ssl": True,
            },
        )
        self.assertNotIn(HMAC_CLIENT_VALUE, response.content.decode())

    def test_creates_a_printer_and_stores_address_and_secret_encrypted(self):
        # An administrator needs no membership to set a printer up.
        response = self.create(**{SIGNING_KEY: CLIENT_VALUE})

        self.assertEqual(response.status_code, 201, response.content)
        printer = LabelPrinter.objects.get(pk=response.json()["uuid"])
        self.assertEqual((printer.inventory, printer.name, printer.media, printer.driver), (self.inventory, "Niimbot", "tze-24-360", "webhook"))
        self.assertEqual((printer.url, printer.secret), ("https://hooks.example/label", CLIENT_VALUE))
        self.assertNotIn("hooks.example", printer.encrypted_url)
        self.assertNotIn(CLIENT_VALUE, printer.encrypted_secret)
        self.assertTrue(response.json()["has_secret"])
        self.assertNotIn(CLIENT_VALUE, response.content.decode())

    def test_ssl_validation_can_be_disabled_only_with_a_boolean(self):
        response = self.create(verify_ssl=False)

        self.assertEqual(response.status_code, 201, response.content)
        printer = LabelPrinter.objects.get(pk=response.json()["uuid"])
        self.assertFalse(printer.verify_ssl)
        self.assertFalse(response.json()["verify_ssl"])

        invalid = self.client.patch(f"{BASE}/manage/{printer.uuid}/", {"verify_ssl": "false"}, format="json")
        self.assertEqual(invalid.status_code, 400, invalid.content)
        self.assertEqual(invalid.json()["params"]["parameter"], "verify_ssl")

    def test_refuses_fields_that_are_not_valid(self):
        cases = (
            ({"name": " "}, "name", None),
            ({"name": "x" * 101}, "name", None),
            ({"name": "Tape printer"}, "name", "taken"),
            ({"media": "a4"}, "media", None),
            ({"url": "ftp://10.0.0.5/x"}, "url", "invalid_url"),
            ({"url": "http://user:pw@10.0.0.5/x"}, "url", "invalid_url"),
            ({"url": "http://127.0.0.1:8000/api/"}, "url", "address_refused"),
            ({"url": "http://169.254.169.254/latest/meta-data/"}, "url", "address_refused"),
            ({"url": "http://1.1.1.1/hook"}, "url", "https_required"),
            ({SIGNING_KEY: 5}, SIGNING_KEY, None),
            ({SIGNING_KEY: "x" * 201}, SIGNING_KEY, None),
        )
        for fields, parameter, problem in cases:
            with self.subTest(fields=fields):
                response = self.create(**fields)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(response.json()["params"].get("parameter"), parameter)
                self.assertEqual(response.json()["params"].get("problem"), problem)
        self.assertEqual(LabelPrinter.objects.count(), 1)

    def test_needs_an_inventory_that_exists(self):
        self.assertEqual(self.create(inventory="").status_code, 400)
        self.assertEqual(self.create(inventory="6f1f7c7e-58f9-4f2e-b7de-0d0a4c6b6a01").status_code, 404)
        self.assertEqual(self.client.post(f"{BASE}/manage/", [], format="json").status_code, 400)

    def test_an_inventory_has_a_limit_of_printers(self):
        with mock.patch("modules.server_label_printers.views.MAX_PRINTERS", 2):
            self.assertEqual(self.create().status_code, 201)
            self.assertEqual(self.create(name="One more").status_code, 400)

    def test_changes_only_what_was_sent(self):
        url = f"{BASE}/manage/{self.printer.uuid}/"
        response = self.client.patch(url, {"name": "36 mm", "media": "tze-36-360"}, format="json")

        self.assertEqual(response.status_code, 200, response.content)
        self.printer.refresh_from_db()
        self.assertEqual((self.printer.name, self.printer.media, self.printer.url, self.printer.secret), ("36 mm", "tze-36-360", URL, HMAC_CLIENT_VALUE))
        # The own name is not taken, another printer's is.
        self.assertEqual(self.client.patch(url, {"name": "36 mm"}, format="json").status_code, 200)
        self.create()
        self.assertEqual(self.client.patch(url, {"name": "Niimbot"}, format="json").status_code, 400)
        with mock.patch("socket.getaddrinfo", return_value=answers("127.0.0.1")):
            self.assertEqual(self.client.patch(url, {"url": "http://localhost:8000/"}, format="json").status_code, 400)
        with mock.patch("socket.getaddrinfo", return_value=answers("192.168.1.10")):
            self.assertEqual(self.client.patch(url, {"url": "http://homeassistant.example:8123/api/webhook/x"}, format="json").status_code, 200)
        self.printer.refresh_from_db()
        self.assertEqual((self.printer.url, self.printer.secret), ("http://homeassistant.example:8123/api/webhook/x", HMAC_CLIENT_VALUE))
        # An empty secret removes it.
        self.assertFalse(self.client.patch(url, {SIGNING_KEY: EMPTY_VALUE}, format="json").json()["has_secret"])

    def test_deletes_a_printer(self):
        self.assertEqual(self.client.delete(f"{BASE}/manage/{self.printer.uuid}/").status_code, 204)
        self.assertFalse(LabelPrinter.objects.exists())
        self.assertEqual(self.client.delete(f"{BASE}/manage/{self.printer.uuid}/").status_code, 404)

    def test_sends_a_test_label_and_stores_nothing(self):
        with mock.patch("modules.server_label_printers.views.send_labels", side_effect=lambda printer, payloads: Result(1, 1)) as send:
            response = self.client.post(f"{BASE}/manage/{self.printer.uuid}/test/")

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {"sent": 1, "total": 1, "problem": None})
        [payload] = send.call_args.args[1]
        self.assertEqual((payload["test"], payload["entry"], payload["name"], payload["media"], payload["layout"]), (True, None, "", "tze-12-360", "narrow"))
        self.assertRegex(payload["qr_value"], r"^HTTPS://GO2X\.DE/I/[0-9A-Z]{8}$")
        self.assertRegex(payload["code"], r"^[0-9A-Z]{4}-[0-9A-Z]{4}$")
        self.assertFalse(Label.objects.exists())

    def test_a_printer_stored_with_another_key_has_to_be_set_up_again(self):
        LabelPrinter.objects.filter(pk=self.printer.pk).update(encrypted_url="not encrypted")
        listed = self.client.get(f"{BASE}/manage/", {"inventory": str(self.inventory.uuid)}).json()["printers"][0]
        self.assertEqual(listed["url"], "")
        tested = self.client.post(f"{BASE}/manage/{self.printer.uuid}/test/").json()
        self.assertEqual(tested, {"sent": 0, "total": 1, "problem": {"code": "invalid_url", "status": None}})
