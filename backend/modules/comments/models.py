import os
import uuid

from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from inventory.models import strip_image_metadata, validate_file_size, validate_pure_image


def comment_photo_path(instance, filename):
    return f"entry-comments/{instance.entry.inventory.uuid}/{instance.uuid}{os.path.splitext(filename)[1].lower()}"


class EntryComment(models.Model):
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, primary_key=True)
    entry = models.ForeignKey("inventory.InventoryEntry", on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="entry_comments")
    body = models.TextField(max_length=4000)
    photo = models.ImageField(
        upload_to=comment_photo_path,
        null=True,
        blank=True,
        validators=[FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png"]), validate_file_size, validate_pure_image],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-uuid")

    def save(self, *args, **kwargs):
        stored = type(self).objects.filter(pk=self.pk).values_list("photo", flat=True).first() if self.pk else None
        if self.photo and self.photo.name != stored:
            self.photo = strip_image_metadata(self.photo)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Comment by {self.author} on {self.entry}"


@receiver(pre_delete, sender=EntryComment)
def delete_comment_photo(sender, instance, **kwargs):
    if instance.photo:
        instance.photo.delete(save=False)
