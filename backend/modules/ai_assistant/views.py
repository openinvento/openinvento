from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from account_auth.authentication import StandardOrAPIKeyAuthMixin
from .models import AIAssistantSettings
from .serializers import AIAssistantSettingsSerializer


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
