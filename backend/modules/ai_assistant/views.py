import json
import logging
import math
from datetime import date

from django.shortcuts import get_object_or_404
from rest_framework import serializers, viewsets
from rest_framework.exceptions import APIException, NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from account_auth.authentication import StandardOrAPIKeyAuthMixin
from inventory.models import ArticleCategory, CategoryField, Inventory
from inventory.permissions import IsInventoryMember
from third_party_providers.models import ThirdPartyProvider

from .models import AIAssistantSettings
from .serializers import AIAssistantSettingsSerializer

logger = logging.getLogger(__name__)

MAX_TOOL_CALL_ROUNDS = 10


class LLMChatView(StandardOrAPIKeyAuthMixin, viewsets.ViewSet):
    permission_classes = (IsAuthenticated, IsInventoryMember)

    def create(self, request):
        inventory_uuid = serializers.UUIDField().run_validation(request.data.get("inventory"))
        inventory = Inventory.objects.filter(users=request.user, uuid=inventory_uuid).first()
        if inventory is None:
            raise NotFound("Inventory not found.")
        provider_uuid = serializers.UUIDField().run_validation(request.data.get("provider"))
        provider = ThirdPartyProvider.objects.filter(inventory=inventory, uuid=provider_uuid, type="llm").first()
        if provider is None:
            raise NotFound("LLM provider not found for this inventory.")
        settings_obj = getattr(inventory, "ai_assistant_settings", None)
        if not settings_obj or not settings_obj.enabled or settings_obj.provider_id != provider.pk:
            raise serializers.ValidationError({"provider": "AI Chat is not enabled with this provider for the inventory."})
        message = serializers.CharField(max_length=12000, allow_blank=False).run_validation(request.data.get("message"))
        history = request.data.get("messages", [])
        if not isinstance(history, list) or len(history) > 40:
            raise serializers.ValidationError({"messages": "Provide up to 40 previous messages."})
        messages = [
            {
                "role": "system",
                "content": "You are an assistant for an inventory app. Use the available inventory tools when needed. To answer questions about what is inside a location, first search for that location, then call list_contents with its UUID to inspect its nested entries. If the results are truncated, say so. Before creating an entry in a named existing location, use search_entries to find it and use its UUID as the parent; do not create a duplicate location. To create several related entries, use create_entries in one call: put the parent before its children, give each entry a unique ref, and use parent_ref to link a child to an earlier entry. Search once for any existing parent location, then use its UUID as the first entry's parent. Do not repeat a successful create_entries call; use its result to report what was created. Ask before deleting anything. Never claim an operation succeeded unless the tool confirms it. If tools are unavailable, say so plainly.",
            }
        ]
        for item in history:
            if not isinstance(item, dict) or item.get("role") not in ("user", "assistant") or not isinstance(item.get("content"), str):
                raise serializers.ValidationError({"messages": "Each message needs a user or assistant role and text content."})
            messages.append({"role": item["role"], "content": item["content"][:12000]})
        messages.append({"role": "user", "content": message})

        if provider.provider not in ("gemini", "openai", "ollama"):
            raise serializers.ValidationError({"provider": "This provider does not support chat."})
        try:
            from ai_features.llm.main import generate_reply

            from .inventory_tools import execute_inventory_tool, inventory_tool_specs
            tools = inventory_tool_specs()
            searched_entries = {}
            created_entries = {}

            def remember_entries(target, output):
                """Remember entries from a tool output, which may be a single entry or a list of entries. Only remember valid entries that have a UUID and are not already remembered."""
                result_entries = output if isinstance(output, list) else [output]
                for entry in result_entries:
                    if not isinstance(entry, dict) or entry.get("type") not in ("area", "shelf", "box", "article"):
                        continue
                    identifier = entry.get("uuid")
                    if not isinstance(identifier, str) or identifier in target:
                        continue
                    target[identifier] = {
                        key: entry.get(key)
                        for key in ("uuid", "identifier", "name", "type", "parent", "image", "icon", "quantity")
                    }

            def execute_tool(name, arguments):
                logger.info(
                    "LLM requested inventory tool: provider=%s name=%s",
                    provider.provider,
                    name,
                )
                output = execute_inventory_tool(inventory, request.user, name, arguments)
                if name == "search_entries" and isinstance(output, list):
                    remember_entries(searched_entries, output)
                elif name in ("create_entry", "create_entries"):
                    remember_entries(created_entries, output)
                return output

            if provider.provider in ("openai", "ollama"):
                for _ in range(MAX_TOOL_CALL_ROUNDS):
                    result = generate_reply(provider.provider, provider.model_name, provider.api_key, messages, tools=tools, tool_executor=execute_tool)
                    if not isinstance(result, dict) or not result.get("tool_calls"):
                        reply = result.get("content") if isinstance(result, dict) else result
                        break
                    messages.append(result)
                    for call in result["tool_calls"]:
                        import json
                        try:
                            arguments = json.loads(call["function"].get("arguments", "{}"))
                            output = execute_tool(call["function"]["name"], arguments)
                            tool_result = {"ok": True, "result": output}
                        except Exception as tool_error:
                            tool_result = {"ok": False, "error": str(tool_error)}
                        messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(tool_result, default=str)})
                else:
                    raise APIException("The assistant exceeded its inventory tool-call limit.")
            else:
                reply = generate_reply(provider.provider, provider.model_name, provider.api_key, messages, tools=tools, tool_executor=execute_tool)
        except serializers.ValidationError:
            raise
        except Exception as exc:
            logger.exception("LLM provider %s request failed", provider.provider)
            error_message = str(exc)
            if provider.api_key:
                error_message = error_message.replace(provider.api_key, "[redacted]")
            raise APIException(
                f"The configured LLM provider could not complete the request: {error_message}"
            ) from exc
        if not isinstance(reply, str) or not reply.strip():
            raise APIException("The configured LLM provider returned an empty reply.")
        entries = created_entries if created_entries else searched_entries
        return Response({"reply": reply.strip(), "entries": list(entries.values())})


class AIAssistantSettingsView(StandardOrAPIKeyAuthMixin, APIView):
    permission_classes = (IsAuthenticated,)

    def get_settings(self, request, inventory_uuid):
        inventory = get_object_or_404(request.user.inventories.all(), uuid=inventory_uuid)
        settings_obj, _ = AIAssistantSettings.objects.get_or_create(inventory=inventory)
        return inventory, settings_obj

    def get(self, request, inventory_uuid):
        inventory, settings_obj = self.get_settings(request, inventory_uuid)
        return Response(AIAssistantSettingsSerializer(settings_obj, context={"request": request, "inventory": inventory}).data)

    def patch(self, request, inventory_uuid):
        inventory, settings_obj = self.get_settings(request, inventory_uuid)
        serializer = AIAssistantSettingsSerializer(settings_obj, data=request.data, partial=True, context={"request": request, "inventory": inventory})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class AIQuickCreationView(StandardOrAPIKeyAuthMixin, APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        inventory_uuid = serializers.UUIDField().run_validation(request.data.get("inventory"))
        inventory = request.user.inventories.filter(uuid=inventory_uuid).first()
        if inventory is None:
            raise NotFound("Inventory not found.")

        settings_obj = getattr(inventory, "ai_assistant_settings", None)
        provider = settings_obj.quick_creation_provider if settings_obj else None
        if not settings_obj or not settings_obj.quick_creation_enabled or provider is None:
            raise serializers.ValidationError({"detail": "AI Quick Creation is not enabled for this inventory."})
        if provider.inventory_id != inventory.pk or provider.type != "llm":
            raise serializers.ValidationError({"detail": "The configured AI Quick Creation provider is unavailable."})
        if provider.provider not in ("gemini", "openai", "ollama"):
            raise serializers.ValidationError({"provider": "This provider does not support AI Quick Creation."})

        prompt = serializers.CharField(max_length=4000, allow_blank=False).run_validation(request.data.get("prompt"))
        categories = list(
            ArticleCategory.objects.filter(inventory=inventory).values("uuid", "name").order_by("name")
        )
        fields = list(
            CategoryField.objects.filter(inventory=inventory)
            .values("key", "label", "field_type", "options", "category_id")
            .order_by("label")
        )
        field_catalog = [
            {
                "key": item["key"],
                "label": item["label"],
                "type": item["field_type"],
                "options": item["options"] if item["field_type"] == "select" else [],
                "category": str(item["category_id"]) if item["category_id"] else None,
            }
            for item in fields
        ]
        messages = [
            {
                "role": "system",
                "content": (
                    "Create a draft article for an inventory app from the user's description. "
                    "Return only a JSON object with exactly these properties: name (string), description (string), "
                    "quantity (non-negative integer), category_uuid (a category UUID from the supplied list or null), "
                    "custom_fields (object keyed by the supplied field keys). Use only fields that apply globally or "
                    "to the chosen category. Use supplied select options exactly, booleans as true/false, numbers as "
                    "numbers, and dates as YYYY-MM-DD. Do not invent details; leave unknown optional field values out. "
                    "Do not include location, tags, barcodes, or image."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "request": prompt,
                        "categories": [{"uuid": str(item["uuid"]), "name": item["name"]} for item in categories],
                        "fields": field_catalog,
                    },
                    ensure_ascii=False,
                ),
            },
        ]

        try:
            from ai_features.llm.main import generate_reply

            reply = generate_reply(provider.provider, provider.model_name, provider.api_key, messages)
            if not isinstance(reply, str) or not reply.strip():
                raise APIException("The configured LLM provider returned an empty reply.")
            start = reply.find("{")
            end = reply.rfind("}")
            if start < 0 or end < start:
                raise ValueError("The provider did not return a JSON object.")
            result = json.loads(reply[start:end + 1])
            if not isinstance(result, dict):
                raise ValueError("The provider did not return a JSON object.")
            name = result.get("name")
            description = result.get("description", "")
            quantity = result.get("quantity", 1)
            category_uuid = result.get("category_uuid")
            custom_fields = result.get("custom_fields", {})
            if not isinstance(name, str) or not name.strip() or not isinstance(description, str):
                raise ValueError("The provider returned invalid article details.")
            if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 0:
                raise ValueError("The provider returned an invalid quantity.")
            category_ids = {str(item["uuid"]) for item in categories}
            if category_uuid is not None and str(category_uuid) not in category_ids:
                category_uuid = None
            else:
                category_uuid = str(category_uuid) if category_uuid is not None else None
            if not isinstance(custom_fields, dict):
                custom_fields = {}
            applicable_fields = [
                item for item in field_catalog if item["category"] is None
            ] + [
                item for item in field_catalog if item["category"] == category_uuid and category_uuid is not None
            ]
            valid_fields = {}
            for item in applicable_fields:
                valid_fields.setdefault(item["key"], item)
            custom_fields = {
                key: value for key, value in custom_fields.items()
                if key in valid_fields and _valid_quick_creation_field_value(valid_fields[key], value)
            }
        except serializers.ValidationError:
            raise
        except APIException:
            raise
        except Exception as exc:
            logger.exception("AI Quick Creation provider %s request failed", provider.provider)
            error_message = str(exc)
            if provider.api_key:
                error_message = error_message.replace(provider.api_key, "[redacted]")
            raise APIException(
                f"The configured LLM provider could not complete AI Quick Creation: {error_message}"
            ) from exc

        return Response({
            "name": name.strip()[:255],
            "description": description.strip()[:750],
            "quantity": quantity,
            "category_uuid": category_uuid,
            "custom_fields": custom_fields,
        })


def _valid_quick_creation_field_value(field, value):
    field_type = field["type"]
    if field_type == "boolean":
        return isinstance(value, bool)
    if field_type == "number":
        if isinstance(value, int) and not isinstance(value, bool):
            return True
        return isinstance(value, float) and math.isfinite(value)
    if field_type == "select":
        return isinstance(value, str) and value in field["options"]
    if field_type == "date":
        if not isinstance(value, str):
            return False
        try:
            return date.fromisoformat(value).isoformat() == value
        except ValueError:
            return False
    return isinstance(value, str)
