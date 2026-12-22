from rest_framework import serializers

from third_party_providers.models import ThirdPartyProvider

from .models import AIAssistantSettings


class AIAssistantSettingsSerializer(serializers.ModelSerializer):
    provider = serializers.PrimaryKeyRelatedField(queryset=ThirdPartyProvider.objects.none(), allow_null=True, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        inventory = self.context.get("inventory")
        if request and inventory:
            self.fields["provider"].queryset = ThirdPartyProvider.objects.filter(inventory=inventory, type="llm")

    def validate(self, attrs):
        enabled = attrs.get("enabled", getattr(self.instance, "enabled", False))
        provider = attrs.get("provider", getattr(self.instance, "provider", None))
        if enabled and provider is None:
            raise serializers.ValidationError({"provider": "Choose an LLM provider before enabling the AI assistant."})
        return attrs

    class Meta:
        model = AIAssistantSettings
        fields = ("enabled", "provider")
