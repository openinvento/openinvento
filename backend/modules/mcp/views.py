from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from account_auth.authentication import StandardOrAPIKeyAuthMixin

from .models import MCPAccessToken, MCPSettings
from .serializers import MCPSettingsSerializer


class MCPSettingsView(StandardOrAPIKeyAuthMixin, APIView):
    api_key_scope = "admin"
    permission_classes = (IsAuthenticated,)

    def get_settings(self, request, inventory_uuid):
        inventory = get_object_or_404(request.user.inventories.all(), uuid=inventory_uuid)
        settings_obj, _ = MCPSettings.objects.get_or_create(inventory=inventory)
        return settings_obj

    def get(self, request, inventory_uuid):
        return Response(MCPSettingsSerializer(self.get_settings(request, inventory_uuid)).data)

    def patch(self, request, inventory_uuid):
        settings_obj = self.get_settings(request, inventory_uuid)
        serializer = MCPSettingsSerializer(settings_obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class MCPTokenListCreateView(StandardOrAPIKeyAuthMixin, APIView):
    api_key_scope = "admin"
    permission_classes = (IsAuthenticated,)

    def get_inventory(self, request, inventory_uuid):
        return get_object_or_404(request.user.inventories.all(), uuid=inventory_uuid)

    def get(self, request, inventory_uuid):
        inventory = self.get_inventory(request, inventory_uuid)
        tokens = MCPAccessToken.objects.filter(inventory=inventory).order_by("-created_at")
        return Response([{
            "id": token.pk,
            "name": token.name,
            "prefix": token.prefix,
            "created_at": token.created_at,
            "last_used_at": token.last_used_at,
        } for token in tokens])

    def post(self, request, inventory_uuid):
        inventory = self.get_inventory(request, inventory_uuid)
        name = serializers.CharField(max_length=100, allow_blank=False).run_validation(request.data.get("name"))
        token, secret = MCPAccessToken.issue(inventory=inventory, user=request.user, name=name.strip())
        return Response({"id": token.pk, "name": token.name, "prefix": token.prefix, "token": secret}, status=201)


class MCPTokenDeleteView(StandardOrAPIKeyAuthMixin, APIView):
    api_key_scope = "admin"
    permission_classes = (IsAuthenticated,)

    def delete(self, request, inventory_uuid, token_id):
        inventory = get_object_or_404(request.user.inventories.all(), uuid=inventory_uuid)
        token = get_object_or_404(MCPAccessToken, inventory=inventory, pk=token_id)
        token.delete()
        return Response(status=204)
