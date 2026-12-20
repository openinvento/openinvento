from django.urls import path

from .views import MCPSettingsView

urlpatterns = [path("inventories/<uuid:inventory_uuid>/settings/", MCPSettingsView.as_view(), name="mcp-settings")]
