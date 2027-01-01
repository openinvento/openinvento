from django.test import TestCase

from inventory.models import Inventory
from third_party_providers.models import ThirdPartyProvider
from third_party_providers.services import get_inventory_provider_api_key


class ProviderServiceTests(TestCase):
    def setUp(self):
        self.inventory = Inventory.objects.create(name="Provider service inventory")

    def test_selects_latest_provider_of_requested_type(self):
        first = ThirdPartyProvider.objects.create(
            inventory=self.inventory, provider="openai", type="llm", name="OpenAI", api_key="first",
        )
        latest = ThirdPartyProvider.objects.create(
            inventory=self.inventory, provider="gemini", type="llm", name="Gemini", api_key="latest",
        )
        ThirdPartyProvider.objects.filter(pk=latest.pk).update(updated_at="2030-01-01T00:00:00Z")

        self.assertEqual(
            get_inventory_provider_api_key(self.inventory.uuid, provider_type="llm"),
            ("gemini", "latest"),
        )
        self.assertEqual(
            get_inventory_provider_api_key(self.inventory.uuid, provider="openai", provider_type="llm"),
            ("openai", "first"),
        )

    def test_returns_none_when_no_matching_provider_exists(self):
        self.assertEqual(
            get_inventory_provider_api_key(self.inventory.uuid, provider="openai", provider_type="embedding"),
            (None, None),
        )
