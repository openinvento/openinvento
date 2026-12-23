from rest_framework import serializers

from third_party_providers.models import ThirdPartyProvider

from .models import AIAssistantSettings


class AIAssistantSettingsSerializer(serializers.ModelSerializer):
    provider = serializers.PrimaryKeyRelatedField(queryset=ThirdPartyProvider.objects.none(), allow_null=True, required=False)
    quick_creation_provider = serializers.PrimaryKeyRelatedField(
        queryset=ThirdPartyProvider.objects.none(), allow_null=True, required=False
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        inventory = self.context.get("inventory")
        if request and inventory:
            providers = ThirdPartyProvider.objects.filter(inventory=inventory, type="llm")
            self.fields["provider"].queryset = providers
            self.fields["quick_creation_provider"].queryset = providers

    def validate(self, attrs):
        enabled = attrs.get("enabled", getattr(self.instance, "enabled", False))
        provider = attrs.get("provider", getattr(self.instance, "provider", None))
        if enabled and provider is None:
            raise serializers.ValidationError({"provider": "Choose an LLM provider before enabling the AI assistant."})
        quick_creation_enabled = attrs.get(
            "quick_creation_enabled", getattr(self.instance, "quick_creation_enabled", False)
        )
        quick_creation_provider = attrs.get(
            "quick_creation_provider", getattr(self.instance, "quick_creation_provider", None)
        )
        if quick_creation_enabled and quick_creation_provider is None:
            raise serializers.ValidationError(
                {"quick_creation_provider": "Choose an LLM provider before enabling AI Quick Creation."}
            )
        return attrs

    class Meta:
        model = AIAssistantSettings
        fields = ("enabled", "provider", "quick_creation_enabled", "quick_creation_provider")
