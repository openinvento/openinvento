from django.urls import path

from .views import MCPSettingsView, MCPTokenDeleteView, MCPTokenListCreateView

urlpatterns = [
    path("inventories/<uuid:inventory_uuid>/settings/", MCPSettingsView.as_view(), name="mcp-settings"),
    path("inventories/<uuid:inventory_uuid>/tokens/", MCPTokenListCreateView.as_view(), name="mcp-token-list-create"),
    path("inventories/<uuid:inventory_uuid>/tokens/<int:token_id>/", MCPTokenDeleteView.as_view(), name="mcp-token-delete"),
]
