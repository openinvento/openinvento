import hashlib
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone


class MCPSettings(models.Model):
    # per-inventory settings for the MCP module
    inventory = models.OneToOneField("inventory.Inventory", on_delete=models.CASCADE, related_name="mcp_settings")
    enabled = models.BooleanField(default=False)

    def __str__(self):
        return f"MCP settings for {self.inventory}"


class MCPAccessToken(models.Model):
    """Revocable, inventory-scoped bearer credential. Raw values are never stored."""

    inventory = models.ForeignKey("inventory.Inventory", on_delete=models.CASCADE, related_name="mcp_tokens")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="mcp_tokens")
    name = models.CharField(max_length=100)
    prefix = models.CharField(max_length=12, db_index=True)
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    @staticmethod
    def hash_token(token):
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @classmethod
    def issue(cls, *, inventory, user, name):
        secret = f"oi_mcp_{secrets.token_urlsafe(32)}"
        token = cls.objects.create(
            inventory=inventory,
            created_by=user,
            name=name,
            prefix=secret[:12],
            token_hash=cls.hash_token(secret),
        )
        return token, secret

    @classmethod
    def authenticate(cls, secret):
        if not isinstance(secret, str) or not secret.startswith("oi_mcp_"):
            return None
        token = cls.objects.select_related("inventory", "created_by").filter(
            prefix=secret[:12], token_hash=cls.hash_token(secret)
        ).first()
        if (
            token is None
            or token.created_by is None
            or not token.created_by.is_active
            or not token.inventory.users.filter(pk=token.created_by_id).exists()
        ):
            return None
        cls.objects.filter(pk=token.pk).update(last_used_at=timezone.now())
        return token
