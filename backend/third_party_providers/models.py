import uuid

from django.db import models

from inventory.models import Inventory


class ThirdPartyProvider(models.Model):
    PROVIDERS = (
        ("gemini", "Google Gemini"),
        ("openfoodfacts", "Open Food Facts"),
        ("openlibrary", "Open Library"),
        ("ollama", "Ollama"),
    )
    TYPES = (
        ("barcode_lookup", "Barcode lookup"),
        ("object_detection_llm", "Object detection LLM"),
        ("llm", "LLM"),
    )

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, primary_key=True, editable=False)
    inventory = models.ForeignKey(Inventory, on_delete=models.CASCADE, related_name="third_party_providers")
    provider = models.CharField(max_length=40, choices=PROVIDERS)
    type = models.CharField(max_length=40, choices=TYPES)
    name = models.CharField(max_length=100)
    # For DB operations use the api_key property, which will encrypt/decrypt automatically
    encrypted_api_key = models.TextField()
    model_name = models.CharField(max_length=200, blank=True)
    api_url = models.URLField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "inventory_thirdpartyprovider"
        constraints = (models.UniqueConstraint(fields=("inventory", "provider", "name"), name="unique_inventory_provider_name"),)

    @property
    def api_key(self):
        from .secrets import decrypt_secret
        # Providers such as Ollama need no key, so there may be nothing to decrypt.
        return decrypt_secret(self.encrypted_api_key) if self.encrypted_api_key else ""

    @api_key.setter
    def api_key(self, value):
        from .secrets import encrypt_secret
        # Save the encrypted value to the database field
        self.encrypted_api_key = encrypt_secret(value)
