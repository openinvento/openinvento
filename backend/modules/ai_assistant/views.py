import logging

from django.shortcuts import get_object_or_404
from rest_framework import serializers, viewsets
from rest_framework.exceptions import APIException, NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from account_auth.authentication import StandardOrAPIKeyAuthMixin
from inventory.models import Inventory
from inventory.permissions import IsInventoryMember
from third_party_providers.models import ThirdPartyProvider

from .models import AIAssistantSettings
from .serializers import AIAssistantSettingsSerializer

logger = logging.getLogger(__name__)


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
                "content": "You are an assistant for an inventory app. Use the available inventory tools when needed. To answer questions about what is inside a location, first search for that location, then call list_contents with its UUID to inspect its nested entries. If the results are truncated, say so. Ask before deleting anything. Never claim an operation succeeded unless the tool confirms it. If tools are unavailable, say so plainly.",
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

            def execute_tool(name, arguments):
                logger.info(
                    "LLM requested inventory tool: provider=%s name=%s",
                    provider.provider,
                    name,
                )
                output = execute_inventory_tool(inventory, request.user, name, arguments)
                if name == "search_entries" and isinstance(output, list):
                    found_entries = output
                elif name == "list_contents" and isinstance(output, dict):
                    found_entries = output.get("entries", [])
                else:
                    found_entries = []
                if isinstance(found_entries, list):
                    for entry in found_entries:
                        if not isinstance(entry, dict) or entry.get("type") not in ("area", "shelf", "box", "article"):
                            continue
                        identifier = entry.get("uuid")
                        if not isinstance(identifier, str) or identifier in searched_entries:
                            continue
                        searched_entries[identifier] = {
                            key: entry.get(key)
                            for key in ("uuid", "identifier", "name", "type", "parent", "image", "icon", "quantity")
                        }
                return output

            if provider.provider in ("openai", "ollama"):
                for _ in range(5):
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
        return Response({"reply": reply.strip(), "entries": list(searched_entries.values())})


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
