import json
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from account_auth.models import CustomUser, InstanceSettings
from inventory.models import ArticleCategory, CategoryField, Inventory
from modules.ai_assistant.models import AIAssistantSettings
from test_support import CREDENTIAL
from third_party_providers.models import ThirdPartyProvider


class AIQuickCreationTests(TestCase):
    def setUp(self):
        instance_settings = InstanceSettings.get_solo()
        instance_settings.enabled_modules = ["ai_assistant"]
        instance_settings.save()

        self.user = CustomUser.objects.create_user(username="quick-create-user", password=CREDENTIAL)
        self.inventory = Inventory.objects.create(name="Quick creation inventory")
        self.inventory.users.add(self.user)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

        self.provider = ThirdPartyProvider.objects.create(
            inventory=self.inventory,
            provider="openai",
            type="llm",
            name="OpenAI",
            model_name="test-model",
        )
        self.settings = AIAssistantSettings.objects.create(
            inventory=self.inventory,
            quick_creation_enabled=True,
            quick_creation_provider=self.provider,
        )

    def request_quick_creation(self, prompt="A cordless drill"):
        return self.client.post(
            reverse("ai-assistant-quick-creation"),
            {"inventory": str(self.inventory.uuid), "prompt": prompt},
            format="json",
        )

    def test_quick_creation_returns_article_fields_and_uses_inventory_catalog(self):
        category = ArticleCategory.objects.create(inventory=self.inventory, name="Power tools")
        CategoryField.objects.create(
            inventory=self.inventory,
            category=category,
            key="voltage",
            label="Voltage",
            field_type="select",
            options=["18 V", "20 V"],
        )
        generated = {
            "name": "Cordless drill",
            "description": "A drill with two batteries.",
            "quantity": 1,
            "category_uuid": str(category.uuid),
            "custom_fields": {"voltage": "18 V", "unknown": "ignored"},
        }

        with patch("ai_features.llm.main.generate_reply", return_value=json.dumps(generated)) as generate_reply:
            response = self.request_quick_creation()

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {
            **generated,
            "custom_fields": {"voltage": "18 V"},
        })
        self.assertEqual(generate_reply.call_args.args[0], "openai")
        self.assertEqual(generate_reply.call_args.args[1], "test-model")
        request_context = json.loads(generate_reply.call_args.args[3][1]["content"])
        self.assertEqual(request_context["request"], "A cordless drill")
        self.assertIn(str(category.uuid), [item["uuid"] for item in request_context["categories"]])

    def test_quick_creation_requires_its_own_enable_setting(self):
        self.settings.quick_creation_enabled = False
        self.settings.save(update_fields=["quick_creation_enabled"])

        response = self.request_quick_creation()

        self.assertEqual(response.status_code, 400)
        self.assertIn("not enabled", str(response.data))

    def test_quick_creation_rejects_empty_prompt(self):
        response = self.request_quick_creation(prompt=" ")

        self.assertEqual(response.status_code, 400)
