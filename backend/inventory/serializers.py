import re
import uuid
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.reverse import reverse

from .barcodes import BarcodeKind, detect_kind, is_valid, normalize
from .models import (
    CATEGORY_PREFIX_MAX_LENGTH,
    CODE_CHARACTERS,
    ArticleAttachment,
    ArticleCategory,
    ArticleFieldValue,
    Barcode,
    CategoryField,
    Inventory,
    InventoryEntry,
    InventoryEntryType,
    Tag,
)
from .stock import is_low_stock


def _trusted_media_url(request, media_path):
    configured_origins = set(getattr(settings, "APP_URLS", []))
    if getattr(settings, "APP_URL", ""):
        configured_origins.add(settings.APP_URL)
    origin = request.headers.get("Origin") if request is not None else None
    if origin and origin in configured_origins:
        parsed_origin = urlsplit(origin)
        return f"{parsed_origin.scheme}://{parsed_origin.netloc}{media_path}"
    return media_path


class InventorySerializer(serializers.ModelSerializer):
    # Members come from the OpenID provider; the members page shows a hint instead of invite/remove.
    oidc_managed = serializers.BooleanField(read_only=True)

    class Meta:
        model = Inventory
        fields = ("uuid", "name", "identifier", "label_code_grouping", "updated_at", "oidc_managed")
        read_only_fields = ("uuid", "identifier", "updated_at")


class InventoryCreateSerializer(serializers.ModelSerializer):
    """Accept only the user supplied inventory name; ownership is assigned by the view."""

    identifier = serializers.CharField(read_only=True)

    def to_internal_value(self, data):
        allowed = {"name", "label_code_grouping"}
        if hasattr(data, "keys"):
            unexpected = set(data.keys()) - allowed
            if unexpected:
                raise serializers.ValidationError({key: "This field is not allowed." for key in unexpected})
        return super().to_internal_value(data)

    class Meta:
        model = Inventory
        fields = ("uuid", "name", "identifier", "label_code_grouping", "updated_at", "oidc_managed")
        read_only_fields = ("uuid", "identifier", "updated_at", "oidc_managed")

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("This field may not be blank.")
        return value


class ProtectedImageField(serializers.ImageField):
    """ Custom ImageField that returns a full URL for the image """
    """Expand this later for adding support for nginx or S3 storage buckets """
    def to_representation(self, value):
        if not value:
            return None
        media_path = reverse("media", kwargs={"path": value.name})
        return _trusted_media_url(self.context.get("request"), media_path)


class InventoryEntrySerializer(serializers.ModelSerializer):
    """ Serializer for InventoryEntry model, including validation for parent-child relationships and field values. """
    type = serializers.ChoiceField(choices=InventoryEntryType.choices)
    parent = serializers.PrimaryKeyRelatedField(queryset=InventoryEntry.objects.none(), required=False, allow_null=True)
    category = serializers.PrimaryKeyRelatedField(queryset=ArticleCategory.objects.none(), required=False, allow_null=True)
    tags = serializers.JSONField(required=False, write_only=True)
    tag_details = serializers.SerializerMethodField()
    image = ProtectedImageField(required=False, allow_null=True)
    field_values = serializers.SerializerMethodField()
    category_fields = serializers.SerializerMethodField()
    field_values_input = serializers.JSONField(required=False, write_only=True, source="_field_values")
    field_values_remove_input = serializers.JSONField(required=False, write_only=True, source="_field_values_remove")
    barcodes = serializers.SerializerMethodField()
    # Replaces all barcodes of the entry: [{"kind": "ean" | "isbn" | "pzn" | "other" | "", "value": "..."}].
    # An empty kind is detected from the value.
    barcodes_input = serializers.JSONField(required=False, write_only=True, source="_barcodes")
    # The fixed code on printed labels, or null until the entry is first printed with it.
    label_code = serializers.SerializerMethodField()
    # Whether an article with stock tracking has no more than its minimum quantity left. Read only.
    low_stock = serializers.SerializerMethodField()

    class Meta:
        model = InventoryEntry
        fields = ("uuid", "identifier", "label_code", "low_stock", "inventory", "created_at", "updated_at", "name", "type", "parent",
                  "description", "quantity", "stock_tracking", "image", "icon", "category", "field_values", "field_values_input",
                  "category_fields", "barcodes", "barcodes_input", "field_values_remove_input", "tags", "tag_details")
        read_only_fields = ("uuid", "created_at", "updated_at")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        inventories = request.user.inventories.all() if request and request.user.is_authenticated else Inventory.objects.none()
        self.fields["inventory"].queryset = inventories
        self.fields["parent"].queryset = InventoryEntry.objects.filter(inventory__in=inventories)
        self.fields["category"].queryset = ArticleCategory.objects.filter(inventory__in=inventories)

    def validate(self, attrs):
        """Validate the inventory entry, ensuring that the parent and type are consistent with the inventory and that field values are valid for articles."""
        if self.instance is not None: # self.instance is the current db object
            if "type" in attrs and attrs["type"] != self.instance.type:
                raise serializers.ValidationError({"type": "The entry type cannot be changed."})
            if "inventory" in attrs and attrs["inventory"].pk != self.instance.inventory_id:
                if self.instance.children.exists():
                    raise serializers.ValidationError({"inventory": "Entries with children cannot change inventory."})
                if self.instance.field_values.exists():
                    raise serializers.ValidationError({"inventory": "Entries with field values cannot change inventory."})
        inventory = attrs.get("inventory", getattr(self.instance, "inventory", None))
        if inventory is None:
            raise serializers.ValidationError({"inventory": "Inventory is required."})
        
        if "tags" in attrs:
            tag_ids = attrs["tags"]
            if not isinstance(tag_ids, list):
                raise serializers.ValidationError({"tags": "Expected a JSON list of tag UUIDs."})
            try:
                tag_ids = [uuid.UUID(str(tag_id)) for tag_id in tag_ids]
            except (ValueError, TypeError, AttributeError) as exc:
                raise serializers.ValidationError({"tags": "Each tag must be a valid UUID."}) from exc
            if len(set(tag_ids)) != len(tag_ids):
                raise serializers.ValidationError({"tags": "Duplicate tags are not allowed."})
            
            tags_by_id = {
                tag.pk: tag
                for tag in Tag.objects.filter(inventory=inventory, pk__in=tag_ids)
            }
            if len(tags_by_id) != len(tag_ids):
                raise serializers.ValidationError({"tags": "One or more tags are invalid."})
            attrs["tags"] = [tags_by_id[tag_id] for tag_id in tag_ids]
        
        tags = attrs.get("tags")
        if tags is not None and any(tag.inventory_id != inventory.pk for tag in tags):
            raise serializers.ValidationError({"tags": "Tags must belong to the same inventory."})
        parent = attrs.get("parent", getattr(self.instance, "parent", None))
        entry_type = attrs.get("type", getattr(self.instance, "type", None))
        entry_type_key = entry_type
        candidate = self.instance or InventoryEntry()
        candidate.inventory = inventory
        candidate.parent = parent
        candidate.type = entry_type_key
        candidate.category = attrs.get("category", getattr(self.instance, "category", None))
        if self.instance:
            candidate.pk = self.instance.pk
        try:
            candidate.full_clean(exclude=["image", "name"], validate_unique=False)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict) from exc
        
        values = attrs.get("_field_values")
        fields_to_remove = attrs.get("_field_values_remove")
        if values is not None or fields_to_remove is not None:
            if values is not None and not isinstance(values, list):
                raise serializers.ValidationError({"field_values_input": "Expected a JSON list."})
            if fields_to_remove is not None and not isinstance(fields_to_remove, list):
                raise serializers.ValidationError({"field_values_remove_input": "Expected a JSON list."})
            if entry_type_key != "article":
                raise serializers.ValidationError({"field_values_input": "Only articles can have field values."})
            fields = {str(field.pk): field for field in CategoryField.objects.filter(inventory=inventory)}
            seen_fields = set()
            for value in values or []:
                if not isinstance(value, dict):
                    raise serializers.ValidationError({"field_values_input": "Each item must be an object."})
                field_id = str(value.get("field", ""))
                field = fields.get(field_id)
                if field is None or field_id in seen_fields:
                    raise serializers.ValidationError({"field_values_input": "Invalid or duplicate field."})
                notify = value.get("notify_on_date", False)
                if not isinstance(notify, bool) or (notify and field.field_type != "date"):
                    raise serializers.ValidationError({"field_values_input": "Invalid date notification setting."})
                seen_fields.add(field_id)
            for field_id in fields_to_remove or []:
                field_id = str(field_id)
                if field_id not in fields or field_id in seen_fields:
                    raise serializers.ValidationError({"field_values_remove_input": "Invalid or duplicate field."})
                seen_fields.add(field_id)

        if attrs.get("_barcodes") is not None:
            attrs["_barcodes"] = self._clean_barcodes(attrs["_barcodes"])

        return attrs

    @staticmethod
    def _clean_barcodes(values):
        """Normalize the barcodes and check them against their type's check digit."""
        if not isinstance(values, list):
            raise serializers.ValidationError({"barcodes_input": "Expected a JSON list."})
        cleaned = {}
        for item in values:
            if not isinstance(item, dict) or not isinstance(item.get("value"), str):
                raise serializers.ValidationError({"barcodes_input": "Each barcode must be an object with a value."})
            kind = item.get("kind") or detect_kind(item["value"])
            if kind not in BarcodeKind.values:
                raise serializers.ValidationError({"barcodes_input": f"Unknown barcode type: {kind}."})
            value = normalize(kind, item["value"])
            if not value or len(value) > 80:
                raise serializers.ValidationError({"barcodes_input": "A barcode needs 1 to 80 characters."})
            if not is_valid(kind, value):
                raise serializers.ValidationError(
                    {"barcodes_input": f"{value} is not a valid {BarcodeKind(kind).label} barcode. Check the number, or save it as Other."}
                )
            if value in cleaned:
                raise serializers.ValidationError({"barcodes_input": f"{value} is listed twice."})
            cleaned[value] = kind
        return [(kind, value) for value, kind in cleaned.items()]

    def get_label_code(self, obj):
        try:
            return obj.label.code
        except ObjectDoesNotExist:
            return None

    def get_low_stock(self, obj):
        return is_low_stock(obj)

    def get_barcodes(self, obj):
        return [{"kind": barcode.kind, "value": barcode.value} for barcode in obj.barcodes.all()]

    def get_tag_details(self, obj):
        return TagSerializer(obj.tags.all(), many=True, context=self.context).data

    def get_field_values(self, obj):
        return [{"field": str(row.field_id), "key": row.field.key, "value": row.value,
                 "notify_on_date": row.notify_on_date}
                for row in obj.field_values.all()] if obj.type == "article" else []

    def get_category_fields(self, obj):
        if obj.type != "article":
            return []
        fields = getattr(obj.inventory, "_category_fields", None)
        if fields is None:
            fields = CategoryField.objects.filter(inventory=obj.inventory)
        fields = (
            [field for field in fields if field.category_id is None or field.category_id == obj.category_id]
            if obj.category_id
            else [field for field in fields if field.category_id is None]
        )
        return CategoryFieldSerializer(fields, many=True).data

    def create(self, validated_data):
        """Save field values for an article entry. This method is called during create operations."""
        values = validated_data.pop("_field_values", None)
        fields_to_remove = validated_data.pop("_field_values_remove", None)
        barcodes = validated_data.pop("_barcodes", None)
        tags = validated_data.pop("tags", None)
        entry = super().create(validated_data)
        if tags is not None:
            entry.tags.set(tags)
        self._save_field_values(entry, values)
        self._remove_field_values(entry, fields_to_remove)
        self._save_barcodes(entry, barcodes)
        return entry

    def update(self, instance, validated_data):
        """Save field values for an article entry. This method is called during update operations."""
        values = validated_data.pop("_field_values", None)
        fields_to_remove = validated_data.pop("_field_values_remove", None)
        barcodes = validated_data.pop("_barcodes", None)
        tags = validated_data.pop("tags", None)
        entry = super().update(instance, validated_data)
        if tags is not None:
            entry.tags.set(tags)
        self._save_field_values(entry, values)
        self._remove_field_values(entry, fields_to_remove)
        self._save_barcodes(entry, barcodes)
        return entry

    @staticmethod
    def _save_barcodes(entry, barcodes):
        if barcodes is None:
            return
        entry.barcodes.all().delete()
        Barcode.objects.bulk_create(Barcode(entry=entry, kind=kind, value=value) for kind, value in barcodes)

    def _save_field_values(self, entry, values):
        """Save field values for an article entry. This method is called during create and update operations."""
        if values is None:
            return
        if entry.type != "article":
            raise serializers.ValidationError({"field_values_input": "Only articles can have field values."})
        allowed = {str(field.uuid): field for field in CategoryField.objects.filter(inventory=entry.inventory)}
        seen = set()
        for item in values:
            field_id = str(item.get("field", ""))
            field = allowed.get(field_id)
            if field is None or field_id in seen:
                raise serializers.ValidationError({"field_values_input": "Invalid or duplicate field."})
            seen.add(field_id)
            notify = item.get("notify_on_date", False)
            if not isinstance(notify, bool) or (notify and field.field_type != "date"):
                raise serializers.ValidationError({"field_values_input": "Invalid date notification setting."})
            ArticleFieldValue.objects.update_or_create(
                entry=entry, field=field,
                defaults={"value": item.get("value"), "notify_on_date": notify},
            )

    @staticmethod
    def _remove_field_values(entry, fields_to_remove):
        if fields_to_remove is None:
            return
        ArticleFieldValue.objects.filter(entry=entry, field_id__in=fields_to_remove).delete()


class InventoryScopedSerializer(serializers.ModelSerializer):
    """ Base serializer for models that are scoped to a specific inventory.  (Handle inventory + authentication) """
    inventory = serializers.PrimaryKeyRelatedField(queryset=Inventory.objects.none())

    def _accessible_inventories(self):
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return Inventory.objects.none()
        return request.user.inventories.all()

    def _inventory_queryset(self, model):
        return model.objects.filter(inventory__in=self._accessible_inventories())

    def _validate_inventory_belongs_to_user(self, inventory):
        if not self._accessible_inventories().filter(pk=inventory.pk).exists():
            raise serializers.ValidationError({"inventory": "You do not have access to this inventory."})
        return inventory

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["inventory"].queryset = self._accessible_inventories()

    def validate(self, attrs):
        """Validate access and ownership for submitted and existing relations."""
        inventory = attrs.get("inventory") or getattr(self.instance, "inventory", None)
        if inventory is None:
            raise serializers.ValidationError({"inventory": "Inventory is required."})
        self._validate_inventory_belongs_to_user(inventory)

        for model_field in self.Meta.model._meta.get_fields():
            if not model_field.is_relation or model_field.auto_created or model_field.name == "inventory":
                continue
            field_name = model_field.name
            related_obj = attrs.get(field_name, getattr(self.instance, field_name, None))
            if related_obj is None:
                continue
            related_inventory = getattr(related_obj, "inventory", None)
            if related_inventory is not None and related_inventory.pk != inventory.pk:
                raise serializers.ValidationError(
                    {field_name: "This object must belong to the same inventory."}
                )
        return attrs


class ArticleCategorySerializer(InventoryScopedSerializer):
    category_fields = serializers.SerializerMethodField()
    # Declared here so lowercase input is accepted and stored in uppercase (validate_prefix).
    prefix = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = ArticleCategory
        fields = ("uuid", "identifier", "inventory", "created_at", "updated_at", "name", "prefix", "category_fields")
        read_only_fields = ("uuid", "identifier", "created_at", "updated_at")

    def validate_prefix(self, value):
        prefix = value.upper()
        # isascii: "ß".upper() is "SS", which would otherwise pass.
        if not value.isascii() or any(character not in CODE_CHARACTERS for character in prefix):
            raise serializers.ValidationError("Use only the characters 0-9 and A-Z without I, L, O and U.")
        if len(prefix) > CATEGORY_PREFIX_MAX_LENGTH:
            raise serializers.ValidationError(f"Use at most {CATEGORY_PREFIX_MAX_LENGTH} characters.")
        return prefix

    def get_category_fields(self, obj):
        fields = CategoryField.objects.filter(inventory=obj.inventory, category=obj)
        return CategoryFieldSerializer(fields, many=True).data


class TagSerializer(InventoryScopedSerializer):
    class Meta:
        model = Tag
        fields = ("uuid", "identifier", "inventory", "created_at", "updated_at", "name", "color")
        read_only_fields = ("uuid", "identifier", "created_at", "updated_at")

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("This field may not be blank.")
        return value

    def validate_color(self, value):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise serializers.ValidationError("Enter a six digit hex color.")
        return value.lower()


class ArticleAttachmentSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()
    size = serializers.IntegerField(source="file.size", read_only=True)
    is_image = serializers.SerializerMethodField()

    class Meta:
        model = ArticleAttachment
        fields = ("id", "original_name", "url", "size", "is_image", "created_at")
        read_only_fields = fields

    def get_url(self, obj):
        media_path = reverse("media", kwargs={"path": obj.file.name})
        return _trusted_media_url(self.context.get("request"), media_path)

    def get_is_image(self, obj):
        return obj.file.name.lower().endswith((".jpg", ".jpeg", ".png"))


class CategoryFieldSerializer(InventoryScopedSerializer):
    category = serializers.PrimaryKeyRelatedField(
        queryset=ArticleCategory.objects.none(), required=False, allow_null=True
    )

    class Meta:
        model = CategoryField
        fields = (
            "uuid", "identifier", "inventory", "created_at", "updated_at",
            "key", "label", "field_type", "category",
            "options",
        )
        read_only_fields = ("uuid", "identifier", "created_at", "updated_at", "key")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = self._inventory_queryset(ArticleCategory)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        return attrs
