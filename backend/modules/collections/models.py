import os
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver

from inventory.models import InventoryEntry, validate_file_size, validate_pure_image

# Entry types a collection can hold.
COLLECTABLE_TYPES = ("article", "box")


def cover_upload_path(instance, filename):
    ext = os.path.splitext(os.path.basename(filename))[1].lower()
    if ext not in {".jpg", ".jpeg", ".png"}:
        ext = ".jpg"
    return os.path.join("collections", f"{uuid.uuid4()}{ext}")


class EditMode(models.TextChoices):
    # Every member of the inventory edits the collection and its entries.
    SHARED = "shared", "Shared"
    # Only the owner does.
    OWNER = "owner", "Owner only"


class Collection(models.Model):
    """A group of articles and boxes of one inventory, wherever they are stored.

    Members of the inventory see every collection. Who may change it depends on edit_mode; changing
    the mode, passing the collection on and deleting it stay with the owner.
    """

    uuid = models.UUIDField(default=uuid.uuid4, primary_key=True, editable=False)
    inventory = models.ForeignKey("inventory.Inventory", on_delete=models.CASCADE, related_name="collections")
    # For nesting later; not used by the API yet.
    parent = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="children")
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=750, blank=True)
    cover = models.ImageField(null=True, blank=True, upload_to=cover_upload_path, validators=[
        FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png"]), validate_file_size, validate_pure_image,
    ])
    # Only counts while the user is a member of the inventory, see current_owner_id().
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="owned_collections",
    )
    edit_mode = models.CharField(max_length=10, choices=EditMode.choices, default=EditMode.SHARED)
    entries = models.ManyToManyField(
        "inventory.InventoryEntry", through="CollectionEntry", related_name="collections", blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)

    def clean(self):
        super().clean()
        if self.parent_id and self.parent.inventory_id != self.inventory_id:
            raise ValidationError({"parent": "The parent collection must belong to the same inventory."})

    def current_owner_id(self):
        """The owner's id, or None when there is none or they are no longer a member of the inventory."""
        if self.owner_id and self.inventory.users.filter(pk=self.owner_id).exists():
            return self.owner_id
        return None

    def visible_items(self):
        """Its entries that are in its inventory.

        Saving an entry in another inventory takes it out of the collection, see
        leave_collections_of_other_inventories(). The filter covers the rows that get past that.
        """
        return self.items.filter(entry__inventory_id=self.inventory_id)

    def __str__(self):
        return self.name


class CollectionEntry(models.Model):
    collection = models.ForeignKey(Collection, on_delete=models.CASCADE, related_name="items")
    entry = models.ForeignKey("inventory.InventoryEntry", on_delete=models.CASCADE, related_name="collection_items")
    added_at = models.DateTimeField(auto_now_add=True)
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    class Meta:
        ordering = ("entry__name",)
        verbose_name_plural = "Collection entries"
        constraints = (
            models.UniqueConstraint(fields=("collection", "entry"), name="unique_collection_entry"),
        )

    def clean(self):
        super().clean()
        if not self.entry_id or not self.collection_id:
            return  # The required-field errors say what's missing.
        if self.entry.type not in COLLECTABLE_TYPES:
            raise ValidationError({"entry": "Only articles and boxes can be in a collection."})
        if self.entry.inventory_id != self.collection.inventory_id:
            raise ValidationError({"entry": "The entry must belong to the collection's inventory."})

    def __str__(self):
        return f"{self.entry} in {self.collection}"


@receiver(post_save, sender=InventoryEntry)
def leave_collections_of_other_inventories(sender, instance, created, raw, update_fields, **kwargs):
    """Takes an entry that moved to another inventory out of the collections of the old one.

    Otherwise it would be back in them, without anybody adding it, once it returns.
    """
    if created or raw or (update_fields is not None and "inventory" not in update_fields):
        return
    CollectionEntry.objects.filter(entry=instance).exclude(collection__inventory_id=instance.inventory_id).delete()
