import sys
import types
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from account_auth.models import CustomUser, InstanceSettings
from inventory.models import Inventory
from modules.ai_assistant.models import AIAssistantSettings
from test_support import CREDENTIAL
from third_party_providers.models import ThirdPartyProvider


class LLMChatProviderTests(TestCase):
    def setUp(self):
        settings = InstanceSettings.get_solo()
        settings.enabled_modules = ["ai_assistant"]
        settings.save()

        self.user = CustomUser.objects.create_user(username="llm-chat-user", password=CREDENTIAL)
        self.inventory = Inventory.objects.create(name="Chat inventory")
        self.inventory.users.add(self.user)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def create_provider(self, provider_name, api_key=""):
        provider = ThirdPartyProvider(
            inventory=self.inventory,
            provider=provider_name,
            type="llm",
            name=provider_name,
            model_name="test-model",
        )
        if api_key:
            provider.api_key = api_key
        provider.save()
        AIAssistantSettings.objects.create(inventory=self.inventory, enabled=True, provider=provider)
        return provider

    def chat(self, provider):
        return self.client.post(
            reverse("ai-assistant-chat"),
            {
                "inventory": str(self.inventory.uuid),
                "provider": str(provider.uuid),
                "message": "Where is my drill?",
                "messages": [{"role": "assistant", "content": "Hello"}],
            },
            format="json",
        )

    def test_openai_chat_uses_chat_completions_api(self):
        provider = self.create_provider("openai", api_key="test-key")
        upstream = SimpleNamespace(
            status_code=200,
            json=lambda: {"choices": [{"message": {"content": "Check the workshop."}}]},
            raise_for_status=Mock(),
        )

        with patch("requests.post", return_value=upstream) as post:
            response = self.chat(provider)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {"reply": "Check the workshop."})
        self.assertEqual(post.call_args.args[0], "https://api.openai.com/v1/chat/completions")
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer test-key")

    def test_chat_error_includes_upstream_message_without_api_key(self):
        provider = self.create_provider("openai", api_key="test-key")

        with patch("requests.post", side_effect=RuntimeError("upstream rejected test-key")):
            response = self.chat(provider)

        self.assertEqual(response.status_code, 500)
        self.assertIn("upstream rejected [redacted]", str(response.data["detail"]))
        self.assertNotIn("test-key", str(response.data["detail"]))

    @override_settings(OLLAMA_API_URL="http://ollama.test:11434")
    def test_ollama_chat_uses_openai_compatible_endpoint(self):
        provider = self.create_provider("ollama")
        upstream = SimpleNamespace(
            status_code=200,
            json=lambda: {"choices": [{"message": {"content": "Try the workshop."}}]},
            raise_for_status=Mock(),
        )

        with patch("requests.post", return_value=upstream) as post:
            response = self.chat(provider)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(post.call_args.args[0], "http://ollama.test:11434/v1/chat/completions")
        self.assertEqual(post.call_args.kwargs.get("headers", {}), {})
        self.assertEqual(post.call_args.kwargs["json"]["messages"][1]["role"], "assistant")

    def test_gemini_chat_calls_generate_content(self):
        provider = self.create_provider("gemini", api_key="test-key")
        genai = types.ModuleType("google.genai")
        genai_types = types.ModuleType("google.genai.types")
        genai_types.GenerateContentConfig = lambda **kwargs: SimpleNamespace(**kwargs)
        genai.types = genai_types
        genai.Client = Mock()

        with patch.dict(sys.modules, {"google.genai": genai, "google.genai.types": genai_types}):
            genai.Client.return_value.models.generate_content.return_value.text = "Check the workshop."
            response = self.chat(provider)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {"reply": "Check the workshop."})
        kwargs = genai.Client.return_value.models.generate_content.call_args.kwargs
        self.assertEqual(kwargs["model"], "test-model")
        self.assertEqual(kwargs["contents"][0]["role"], "model")
        self.assertIn("cannot access or change inventory items", kwargs["config"].system_instruction)
