import base64
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import TestCase
from PIL import Image

from inventory.models import Inventory

from ai_features.object_detection.main import analyze_image_to_json_objects
from ..catalog import get_provider_configuration
from ..models import ThirdPartyProvider
from ..serializers import ThirdPartyProviderSerializer


class BarcodeLookupCatalogTests(TestCase):
    def test_all_chat_providers_are_available_as_llms(self):
        for provider_name in ("ollama", "gemini", "openai"):
            with self.subTest(provider=provider_name):
                configuration = get_provider_configuration(provider_name, "llm")
                self.assertIsNotNone(configuration)
                self.assertEqual(configuration["type_label"], "LLM")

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


class OpenAIObjectDetectionTests(TestCase):
    def test_sends_image_to_vision_model_and_parses_objects(self):
        result = {"objects": [{"name": "Drill", "quantity": 1, "description": "Blue drill", "icon": "Drill"}]}
        response = SimpleNamespace(
            status_code=200,
            json=lambda: {"choices": [{"message": {"content": json.dumps(result)}}]},
            raise_for_status=Mock(),
        )
        with tempfile.TemporaryDirectory() as directory:
            image_path = Path(directory) / "image.png"
            Image.new("RGB", (4, 4), color="blue").save(image_path)
            with patch("requests.post", return_value=response) as post:
                actual = analyze_image_to_json_objects(
                    "openai", str(image_path), api_key="test-key", model="gpt-4.1-mini"
                )

        self.assertEqual(actual, result)
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://api.openai.com/v1/chat/completions")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-key")
        content = kwargs["json"]["messages"][0]["content"]
        encoded_image = content[1]["image_url"]["url"].split(",", 1)[1]
        self.assertTrue(base64.b64decode(encoded_image))

    def test_requires_an_api_key(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "OPENAI_API_KEY is required"):
                analyze_image_to_json_objects("openai", "image.png")
