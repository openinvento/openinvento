from django.urls import path

from third_party_providers.views import LLMChatView
from .views import AIAssistantSettingsView

urlpatterns = [
    path("chat/", LLMChatView.as_view({"post": "create"}), name="ai-assistant-chat"),
    path("inventories/<uuid:inventory_uuid>/settings/", AIAssistantSettingsView.as_view(), name="ai-assistant-settings"),
]
