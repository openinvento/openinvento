from django.test import TestCase
from rest_framework.test import APIClient

from account_auth.models import CustomUser, InstanceSettings, UserAPIKey
from inventory.models import Inventory, InventoryEntry
from test_support import CREDENTIAL

from ..models import Loan


class LoanApiKeyTests(TestCase):
    """The loan endpoints accept an API key like the inventory endpoints do."""

    def setUp(self):
        settings = InstanceSettings.get_solo()
        settings.enabled_modules = ["loans"]
        settings.save()
        self.user = CustomUser.objects.create_user(username="key-lender", password=CREDENTIAL)
        self.other_user = CustomUser.objects.create_user(username="key-other", password=CREDENTIAL)
        self.inventory = Inventory.objects.create(name="Key inventory")
        self.inventory.users.add(self.user)
        self.other_inventory = Inventory.objects.create(name="Foreign inventory")
        self.other_inventory.users.add(self.other_user)
        self.article = InventoryEntry.objects.create(name="Projector", inventory=self.inventory, type="article")
        self.foreign_article = InventoryEntry.objects.create(
            name="Foreign projector", inventory=self.other_inventory, type="article"
        )
        _, self.secret = UserAPIKey.objects.create_key(name="automation", user=self.user)
        _, self.other_secret = UserAPIKey.objects.create_key(name="other", user=self.other_user)
        self.client = APIClient()

    def use_key(self, secret):
        self.client.credentials(HTTP_AUTHORIZATION=f"Api-Key {secret}")

    @staticmethod
    def items(response):
        data = response.json()
        return data["results"] if isinstance(data, dict) else data

    def test_key_lists_the_loans_of_its_user(self):
        Loan.objects.create(entry=self.article, lent_by=self.user)
        self.use_key(self.secret)
        response = self.client.get("/api/loans/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.items(response)), 1)

    def test_key_does_not_list_the_loans_of_another_user(self):
        Loan.objects.create(entry=self.article, lent_by=self.user)
        self.use_key(self.other_secret)
        response = self.client.get("/api/loans/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.items(response), [])

    def test_key_creates_a_loan_for_its_user(self):
        self.use_key(self.secret)
        response = self.client.post("/api/loans/", {"entry": str(self.article.uuid)}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(Loan.objects.get().lent_by, self.user)

    def test_key_returns_a_loan(self):
        loan = Loan.objects.create(entry=self.article, lent_by=self.user)
        self.use_key(self.secret)
        response = self.client.post(f"/api/loans/{loan.pk}/return/")
        self.assertEqual(response.status_code, 200, response.content)
        loan.refresh_from_db()
        self.assertIsNotNone(loan.returned_at)

    def test_key_cannot_loan_an_entry_of_a_foreign_inventory(self):
        self.use_key(self.secret)
        response = self.client.post("/api/loans/", {"entry": str(self.foreign_article.uuid)}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Loan.objects.exists())

    def test_invalid_key_is_rejected(self):
        self.use_key("not-a-valid-key")
        self.assertEqual(self.client.get("/api/loans/").status_code, 401)

    def test_request_without_credentials_gets_the_api_key_challenge(self):
        response = self.client.get("/api/loans/")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response["WWW-Authenticate"], "Api-Key")

    # Scopes: a read key lists loans but cannot lend or return, a write key can do both.

    def key_with_scope(self, scope):
        _, secret = UserAPIKey.objects.create_key(name=f"{scope} key", user=self.user, scope=scope)
        self.use_key(secret)

    def test_read_key_lists_loans(self):
        Loan.objects.create(entry=self.article, lent_by=self.user)
        self.key_with_scope("read")
        response = self.client.get("/api/loans/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.items(response)), 1)

    def test_read_key_cannot_lend_or_return(self):
        loan = Loan.objects.create(entry=self.article, lent_by=self.user)
        self.key_with_scope("read")
        created = self.client.post("/api/loans/", {"entry": str(self.article.uuid)}, format="json")
        self.assertEqual(created.status_code, 403)
        self.assertEqual(created.json()["code"], "api_key_scope_insufficient")
        returned = self.client.post(f"/api/loans/{loan.pk}/return/")
        self.assertEqual(returned.status_code, 403)
        loan.refresh_from_db()
        self.assertIsNone(loan.returned_at)
        self.assertEqual(Loan.objects.count(), 1)

    def test_write_key_lends_and_returns(self):
        self.key_with_scope("write")
        created = self.client.post("/api/loans/", {"entry": str(self.article.uuid)}, format="json")
        self.assertEqual(created.status_code, 201, created.content)
        returned = self.client.post(f"/api/loans/{created.json()['id']}/return/")
        self.assertEqual(returned.status_code, 200, returned.content)
