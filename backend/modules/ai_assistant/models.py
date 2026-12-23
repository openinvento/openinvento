from django.db import models


class AIAssistantSettings(models.Model):
    # per-inventory settings for the AI assistant module
    
    inventory = models.OneToOneField("inventory.Inventory", on_delete=models.CASCADE, related_name="ai_assistant_settings")
    enabled = models.BooleanField(default=False)
    provider = models.ForeignKey(
        "third_party_providers.ThirdPartyProvider", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="selected_for_ai_assistant",
    )
    quick_creation_enabled = models.BooleanField(default=False)
    quick_creation_provider = models.ForeignKey(
        "third_party_providers.ThirdPartyProvider", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="selected_for_ai_quick_creation",
    )

    def __str__(self):
        return f"AI assistant settings for {self.inventory}"
