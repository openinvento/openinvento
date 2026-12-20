from django.urls import path

from .views import AIAssistantSettingsView, LLMChatView

urlpatterns = [
    path("chat/", LLMChatView.as_view({"post": "create"}), name="ai-assistant-chat"),
    path("inventories/<uuid:inventory_uuid>/settings/", AIAssistantSettingsView.as_view(), name="ai-assistant-settings"),
]
