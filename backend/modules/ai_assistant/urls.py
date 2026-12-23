from django.urls import path

from .views import AIAssistantSettingsView, AIQuickCreationView, LLMChatView

urlpatterns = [
    path("chat/", LLMChatView.as_view({"post": "create"}), name="ai-assistant-chat"),
    path("quick-creation/", AIQuickCreationView.as_view(), name="ai-assistant-quick-creation"),
    path("inventories/<uuid:inventory_uuid>/settings/", AIAssistantSettingsView.as_view(), name="ai-assistant-settings"),
]
