from rest_framework import serializers

from .models import MCPSettings


class MCPSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = MCPSettings
        fields = ("enabled",)
