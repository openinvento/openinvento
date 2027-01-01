import uuid

from django.db import models

from inventory.models import Inventory
from third_party_providers.secrets import decrypt_secret, encrypt_secret


class LabelPrinter(models.Model):
    """A printer the server sends labels to. An instance administrator sets it up for one inventory.

    The URL is stored encrypted like the secret: for receivers like Home Assistant the webhook ID in
    the URL is the only thing that protects the printer.
    """

    DRIVERS = (("webhook", "Webhook"),)

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, primary_key=True, editable=False)
    inventory = models.ForeignKey(Inventory, on_delete=models.CASCADE, related_name="server_label_printers")
    name = models.CharField(max_length=100)
    driver = models.CharField(max_length=20, choices=DRIVERS, default="webhook")
    # The label size in the printer, an ID of inventory.labels.MEDIA.
    media = models.CharField(max_length=40)
    encrypted_url = models.TextField()
    encrypted_secret = models.TextField(blank=True)
    verify_ssl = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name", "created_at")
        constraints = (
            models.UniqueConstraint(fields=("inventory", "name"), name="unique_server_label_printer_name"),
        )

    def __str__(self):
        return self.name

    @property
    def url(self):
        return decrypt_secret(self.encrypted_url)

    @url.setter
    def url(self, value):
        self.encrypted_url = encrypt_secret(value)

    @property
    def secret(self):
        return decrypt_secret(self.encrypted_secret) if self.encrypted_secret else ""

    @secret.setter
    def secret(self, value):
        self.encrypted_secret = encrypt_secret(value) if value else ""
