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
        self.assertEqual(response.json(), {"reply": "Check the workshop.", "entries": []})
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
            response = genai.Client.return_value.models.generate_content.return_value
            response.text = "Check the workshop."
            response.function_calls = None
            response = self.chat(provider)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {"reply": "Check the workshop.", "entries": []})
        kwargs = genai.Client.return_value.models.generate_content.call_args.kwargs
        self.assertEqual(kwargs["model"], "test-model")
        self.assertEqual(kwargs["contents"][0]["role"], "model")
        self.assertIn("available inventory tools", kwargs["config"].system_instruction)

    def test_gemini_chat_allows_more_than_five_tool_rounds(self):
        provider = self.create_provider("gemini", api_key="test-key")
        genai = types.ModuleType("google.genai")
        genai_types = types.ModuleType("google.genai.types")
        genai_types.GenerateContentConfig = lambda **kwargs: SimpleNamespace(**kwargs)
        genai_types.FunctionDeclaration = lambda **kwargs: SimpleNamespace(**kwargs)
        genai_types.Tool = lambda **kwargs: SimpleNamespace(**kwargs)
        genai_types.AutomaticFunctionCallingConfig = lambda **kwargs: SimpleNamespace(**kwargs)
        genai_types.FunctionResponse = lambda **kwargs: SimpleNamespace(**kwargs)
        genai_types.Part = lambda **kwargs: SimpleNamespace(**kwargs)
        genai_types.Content = lambda **kwargs: SimpleNamespace(**kwargs)
        genai.types = genai_types
        genai.Client = Mock()
        tool_responses = [
            SimpleNamespace(
                function_calls=[SimpleNamespace(name="list_categories", args={})],
                candidates=[SimpleNamespace(content=SimpleNamespace())],
            )
            for _ in range(11)
        ]
        tool_responses.append(SimpleNamespace(function_calls=None, text="Here are the categories."))
        genai.Client.return_value.models.generate_content.side_effect = tool_responses

        with (
            patch.dict(sys.modules, {"google.genai": genai, "google.genai.types": genai_types}),
            patch("modules.ai_assistant.inventory_tools.execute_inventory_tool", return_value=[]),
            self.assertLogs("modules.ai_assistant.views", level="INFO") as tool_logs,
        ):
            response = self.chat(provider)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {"reply": "Here are the categories.", "entries": []})
        self.assertEqual(genai.Client.return_value.models.generate_content.call_count, 12)
        self.assertEqual(
            sum("provider=gemini name=list_categories" in message for message in tool_logs.output),
            11,
        )

    def test_openai_chat_allows_more_than_five_tool_rounds(self):
        provider = self.create_provider("openai", api_key="test-key")

        def tool_response(call_id):
            return SimpleNamespace(
                status_code=200,
                json=lambda: {"choices": [{"message": {
                    "role": "assistant",
                    "tool_calls": [{
                        "id": call_id,
                        "type": "function",
                        "function": {"name": "list_categories", "arguments": "{}"},
                    }],
                }}]},
                raise_for_status=Mock(),
            )

        final_response = SimpleNamespace(
            status_code=200,
            json=lambda: {"choices": [{"message": {"content": "Here are the categories."}}]},
            raise_for_status=Mock(),
        )
        with (
            patch("requests.post", side_effect=[
                *(tool_response(f"call-{index}") for index in range(6)),
                final_response,
            ]) as post,
            patch("modules.ai_assistant.inventory_tools.execute_inventory_tool", return_value=[]),
        ):
            response = self.chat(provider)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["reply"], "Here are the categories.")
        self.assertEqual(post.call_count, 7)

    def test_openai_chat_includes_search_results_for_entry_cards(self):
        provider = self.create_provider("openai", api_key="test-key")
        search_response = SimpleNamespace(
            status_code=200,
            json=lambda: {"choices": [{"message": {
                "role": "assistant",
                "tool_calls": [{
                    "id": "search-1",
                    "type": "function",
                    "function": {"name": "search_entries", "arguments": "{\"query\":\"drill\"}"},
                }],
            }}]},
            raise_for_status=Mock(),
        )
        reply_response = SimpleNamespace(
            status_code=200,
            json=lambda: {"choices": [{"message": {"content": "I found your drill."}}]},
            raise_for_status=Mock(),
        )
        search_result = {
            "uuid": "entry-uuid",
            "identifier": "DRILL1",
            "name": "Cordless drill",
            "type": "article",
            "parent": "area-uuid",
            "image": "/media/drill.jpg",
            "icon": "drill",
            "quantity": 2,
            "description": "Cordless power tool",
        }

        with (
            patch("requests.post", side_effect=[search_response, reply_response]),
            patch("modules.ai_assistant.inventory_tools.execute_inventory_tool", return_value=[search_result]),
        ):
            response = self.chat(provider)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {
            "reply": "I found your drill.",
            "entries": [{
                "uuid": "entry-uuid",
                "identifier": "DRILL1",
                "name": "Cordless drill",
                "type": "article",
                "parent": "area-uuid",
                "image": "/media/drill.jpg",
                "icon": "drill",
                "quantity": 2,
            }],
        })

    def test_created_entries_replace_search_results_in_chat_cards(self):
        provider = self.create_provider("openai", api_key="test-key")

        def tool_response(call_id, name, arguments):
            return SimpleNamespace(
                status_code=200,
                json=lambda: {"choices": [{"message": {
                    "role": "assistant",
                    "tool_calls": [{
                        "id": call_id,
                        "type": "function",
                        "function": {"name": name, "arguments": arguments},
                    }],
                }}]},
                raise_for_status=Mock(),
            )

        reply_response = SimpleNamespace(
            status_code=200,
            json=lambda: {"choices": [{"message": {"content": "Created the box and its contents."}}]},
            raise_for_status=Mock(),
        )
        found_shelf = {
            "uuid": "shelf-uuid",
            "identifier": "SHELF1",
            "name": "Basement shelf",
            "type": "shelf",
            "parent": "basement-uuid",
            "image": None,
            "icon": None,
            "quantity": 1,
        }
        created_box = {
            "uuid": "box-uuid",
            "identifier": "BOX1",
            "name": "Christmas decorations",
            "type": "box",
            "parent": "shelf-uuid",
            "image": None,
            "icon": None,
            "quantity": 1,
        }
        created_article = {
            "uuid": "article-uuid",
            "identifier": "ARTICLE1",
            "name": "LED snowman",
            "type": "article",
            "parent": "box-uuid",
            "image": None,
            "icon": None,
            "quantity": 1,
        }
        with (
            patch(
                "requests.post",
                side_effect=[
                    tool_response("search-1", "search_entries", "{\"query\":\"basement shelf\"}"),
                    tool_response("create-1", "create_entries", "{\"entries\":[]}"),
                    reply_response,
                ],
            ),
            patch(
                "modules.ai_assistant.inventory_tools.execute_inventory_tool",
                side_effect=[[found_shelf], [created_box, created_article]],
            ),
        ):
            response = self.chat(provider)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(
            [entry["uuid"] for entry in response.json()["entries"]],
            ["box-uuid", "article-uuid"],
        )

    def test_chat_includes_nested_location_contents_for_entry_cards(self):
        provider = self.create_provider("openai", api_key="test-key")
        def tool_response(call_id, name, arguments):
            return SimpleNamespace(
                status_code=200,
                json=lambda: {"choices": [{"message": {
                    "role": "assistant",
                    "tool_calls": [{
                        "id": call_id,
                        "type": "function",
                        "function": {"name": name, "arguments": arguments},
                    }],
                }}]},
                raise_for_status=Mock(),
            )
        reply_response = SimpleNamespace(
            status_code=200,
            json=lambda: {"choices": [{"message": {"content": "Your garage contains a toolbox and a drill."}}]},
            raise_for_status=Mock(),
        )
        garage = {
            "uuid": "garage-uuid",
            "identifier": "GARAGE1",
            "name": "Garage",
            "type": "area",
            "parent": None,
            "image": None,
            "icon": None,
            "quantity": 1,
        }
        toolbox = {
            "uuid": "toolbox-uuid",
            "identifier": "TOOLBOX1",
            "name": "Toolbox",
            "type": "box",
            "parent": "garage-uuid",
            "image": None,
            "icon": None,
            "quantity": 1,
        }
        drill = {
            "uuid": "drill-uuid",
            "identifier": "DRILL1",
            "name": "Cordless drill",
            "type": "article",
            "parent": "toolbox-uuid",
            "image": None,
            "icon": "drill",
            "quantity": 1,
        }

        with (
            patch(
                "requests.post",
                side_effect=[
                    tool_response("search-1", "search_entries", "{\"query\":\"garage\"}"),
                    tool_response("contents-1", "list_contents", "{\"identifier\":\"garage-uuid\"}"),
                    reply_response,
                ],
            ),
            patch(
                "modules.ai_assistant.inventory_tools.execute_inventory_tool",
                side_effect=[
                    [garage],
                    {"location": garage, "entries": [toolbox, drill], "truncated": False},
                ],
            ),
        ):
            response = self.chat(provider)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["reply"], "Your garage contains a toolbox and a drill.")
        self.assertEqual(
            [entry["uuid"] for entry in response.json()["entries"]],
            ["garage-uuid"],
        )
