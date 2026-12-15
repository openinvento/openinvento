from types import SimpleNamespace

from django.test import TestCase

from inventory.models import Inventory

from ..catalog import get_provider_configuration
from ..models import ThirdPartyProvider
from ..serializers import ThirdPartyProviderSerializer


class BarcodeLookupCatalogTests(TestCase):
    def test_open_library_is_a_barcode_lookup_provider_without_a_key(self):
        configuration = get_provider_configuration("openlibrary", "barcode_lookup")

        self.assertIsNotNone(configuration)
        self.assertEqual(configuration["display_name"], "Open Library")
        self.assertFalse(configuration["requires_api_key"])

    def test_open_library_can_be_stored_as_a_provider(self):
        inventory = Inventory.objects.create(name="Home")

        provider = ThirdPartyProvider(
            inventory=inventory, provider="openlibrary", type="barcode_lookup", name="Open Library"
        )
        provider.full_clean(exclude=("encrypted_api_key",))

    def test_model_accepts_a_provider_not_listed_in_the_catalog(self):
        inventory = Inventory.objects.create(name="Home")
        provider = ThirdPartyProvider(
            inventory=inventory, provider="custom-provider", type="llm", name="Custom"
        )

        provider.full_clean(exclude=("encrypted_api_key",))

    def test_serializer_rejects_a_provider_not_listed_in_the_catalog(self):
        inventory = Inventory.objects.create(name="Home")
        request = SimpleNamespace(
            user=SimpleNamespace(is_authenticated=True, inventories=Inventory.objects)
        )
        serializer = ThirdPartyProviderSerializer(
            data={
                "inventory": str(inventory.pk),
                "provider": "custom-provider",
                "type": "llm",
                "name": "Custom",
            },
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("provider", serializer.errors)


class ProviderApiKeyTests(TestCase):
    def setUp(self):
        self.inventory = Inventory.objects.create(name="Home")

    def provider(self, name):
        return ThirdPartyProvider(inventory=self.inventory, provider="ollama", type="llm", name=name, model_name="m")

    def test_provider_without_key_returns_empty(self):
        provider = self.provider("no key")
        provider.save()
        provider.refresh_from_db()
        self.assertEqual(provider.api_key, "")

    def test_provider_with_key_returns_it(self):
        provider = self.provider("key")
        provider.api_key = "secret"
        provider.save()
        provider.refresh_from_db()
        self.assertNotIn("secret", provider.encrypted_api_key)
        self.assertEqual(provider.api_key, "secret")
