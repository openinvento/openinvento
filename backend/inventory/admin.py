from django.contrib import admin

from .models import *

# Register your models here.


admin.site.register(Inventory)
admin.site.register(InventoryEntry)


@admin.register(Label)
class LabelAdmin(admin.ModelAdmin):
    # Printed on labels, so it must not change.
    list_display = ("code", "entry", "created_at")
    search_fields = ("code",)
    readonly_fields = ("code", "entry", "created_at")

    def has_add_permission(self, request):
        return False
