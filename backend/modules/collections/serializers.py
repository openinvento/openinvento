from pathlib import Path

from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import NotFound

from inventory.models import Inventory, InventoryEntry, strip_image_metadata
from inventory.serializers import ProtectedImageField

from .models import Collection, EditMode


def has_current_owner(collection):
    """Whether the collection's owner is set and still a member of its inventory."""
    owner_is_member = getattr(collection, "owner_is_member", None)
    if owner_is_member is None:
        return collection.current_owner_id() is not None
    return bool(collection.owner_id and owner_is_member)


def collection_permissions(collection, user):
    is_owner = has_current_owner(collection) and collection.owner_id == user.pk
    return {
        "is_owner": is_owner,
        "can_edit": collection.edit_mode == EditMode.SHARED or is_owner,
        "can_take_over": not has_current_owner(collection),
    }


def save_fields(collection, *fields):
    """Writes the fields and updated_at.

    A collection that was deleted since it was loaded stays deleted, and the answer is 404.
    """
    try:
        # In a transaction of its own, so that one around it can go on after the 404.
        with transaction.atomic():
            collection.save(update_fields=(*fields, "updated_at"))
    except Collection.NotUpdated:
        raise NotFound from None


class ChangedFieldsMixin:
    """Writes only the fields of the request.

    A change made after the request loaded the collection, such as passing it on, stays.
    """

    def update(self, instance, validated_data):
        for field, value in validated_data.items():
            setattr(instance, field, value)
        save_fields(instance, *validated_data)
        return instance


class CollectionSerializer(ChangedFieldsMixin, serializers.ModelSerializer):
    inventory = serializers.PrimaryKeyRelatedField(queryset=Inventory.objects.none())
    owner = serializers.SerializerMethodField()
    cover = serializers.SerializerMethodField()
    entry_count = serializers.IntegerField(read_only=True, default=0)
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = Collection
        fields = (
            "uuid", "inventory", "name", "description", "cover", "owner", "edit_mode", "entry_count",
            "permissions", "created_at", "updated_at",
        )
        read_only_fields = ("uuid", "created_at", "updated_at")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and request.user.is_authenticated:
            self.fields["inventory"].queryset = request.user.inventories.all()
        if self.instance is not None and not isinstance(self.instance, (list, tuple)) and hasattr(self.instance, "pk"):
            # A collection stays in the inventory it was created in.
            self.fields["inventory"].read_only = True

    def get_owner(self, collection):
        if not has_current_owner(collection):
            return None
        owner = collection.owner
        return {"uuid": str(owner.uuid), "username": owner.username, "name": owner.name}

    def get_cover(self, collection):
        if not collection.cover:
            return None
        # The version makes browsers load a replaced cover instead of the cached one. Every file has a name of its own.
        return f"/api/collections/{collection.uuid}/cover/?v={Path(collection.cover.name).stem}"

    def get_permissions(self, collection):
        return collection_permissions(collection, self.context["request"].user)

    def to_representation(self, collection):
        data = super().to_representation(collection)
        if hasattr(collection, "has_entry"):
            data["has_entry"] = collection.has_entry
        return data


class CollectionDetailSerializer(CollectionSerializer):
    entries = serializers.SerializerMethodField()

    class Meta(CollectionSerializer.Meta):
        fields = CollectionSerializer.Meta.fields + ("entries",)

    def get_entries(self, collection):
        items = list(collection.visible_items().select_related("entry"))
        # Everything that has something in it, to show where each entry is without a query per level.
        parents = {
            pk: (name, entry_type, parent_id)
            for pk, name, entry_type, parent_id in InventoryEntry.objects.filter(
                inventory_id=collection.inventory_id, children__isnull=False,
            ).distinct().values_list("pk", "name", "type", "parent_id")
        }
        image_field = ProtectedImageField()
        image_field.bind("image", self)
        result = []
        for item in items:
            entry = item.entry
            location = []
            parent_id = entry.parent_id
            seen = set()
            while parent_id in parents and parent_id not in seen:
                seen.add(parent_id)
                name, entry_type, parent_id = parents[parent_id]
                # An article inside another one is where that one is, as on its own page.
                if entry_type != "article":
                    location.insert(0, name)
            result.append({
                "uuid": str(entry.uuid),
                "name": entry.name,
                "type": entry.type,
                "identifier": entry.identifier,
                "image": image_field.to_representation(entry.image),
                "location": location,
                "added_at": item.added_at,
            })
        return result


class CoverSerializer(ChangedFieldsMixin, serializers.ModelSerializer):
    # A declared field doesn't get the model field's validators, so pass them on: JPEG and PNG only
    # and the size limit.
    cover = serializers.ImageField(validators=Collection._meta.get_field("cover").validators)

    def validate_cover(self, cover):
        # Stored encoded anew, like entry images: without metadata and without data appended to the image.
        try:
            return strip_image_metadata(cover)
        except (OSError, SyntaxError) as exc:
            raise serializers.ValidationError("Invalid image file.") from exc

    def update(self, collection, validated_data):
        try:
            return super().update(collection, validated_data)
        except NotFound:
            # The file is stored before the row is written, and the row is gone.
            collection.cover.storage.delete(collection.cover.name)
            raise

    class Meta:
        model = Collection
        fields = ("cover",)
