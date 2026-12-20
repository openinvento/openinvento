from django.db import models


class MCPSettings(models.Model):
    # per-inventory settings for the MCP module
    inventory = models.OneToOneField("inventory.Inventory", on_delete=models.CASCADE, related_name="mcp_settings")
    enabled = models.BooleanField(default=False)

    def __str__(self):
        return f"MCP settings for {self.inventory}"
