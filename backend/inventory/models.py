import os
import secrets
import uuid
from io import BytesIO

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.validators import FileExtensionValidator, RegexValidator
from django.db import models
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils.text import slugify
from PIL import Image, ImageOps, UnidentifiedImageError

from openinvento.api_errors import ApiError

from .barcodes import BarcodeKind

MAX_IMAGE_PIXELS = 40_000_000

INVENTORY_ENTRY_TYPE_CONFIG = {
    "area": {
        "name": "Area",
        "allowed_parent_types": [],
        "allowed_child_types": ["shelf", "box", "article"],
        "allow_root": True, # Areas can be root entries in the inventory tree
    },
    "shelf": {
        "name": "Shelf",
        "allowed_parent_types": ["area"],
        "allowed_child_types": ["box", "article"],
        "allow_root": False,
    },
    "box": {
        "name": "Box",
        "allowed_parent_types": ["area", "shelf", "box"],
        "allowed_child_types": ["box", "article"],
        "allow_root": False,
    },
    "article": {
        "name": "Article",
        "allowed_parent_types": ["area", "shelf", "box", "article"],
        "allowed_child_types": ["article"],
        "allow_root": True,
    },
}


def validate_image_pixel_count(image):
    if image.width * image.height > MAX_IMAGE_PIXELS:
        raise ValidationError(f"Image must not exceed {MAX_IMAGE_PIXELS:,} pixels.")


def validate_file_size(value):
    if value.size > settings.MAX_FILE_SIZE:
        raise ValidationError(
            f"The file must not be larger than {settings.MAX_FILE_SIZE / (1024 * 1024):g} MB.", code=ApiError.FILE_TOO_LARGE.code,
        )

def validate_pure_image(image_file):
    reopened = getattr(image_file, "closed", False) or getattr(getattr(image_file, "file", None), "closed", False)
    if reopened:
        image_file.open("rb")
    image_file.seek(0)
    try:
        with Image.open(image_file) as img:
            if img.format not in ("JPEG", "PNG"):
                raise ValidationError("Invalid image format. Only JPEG and PNG are allowed.")
            validate_image_pixel_count(img)
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise ValidationError("Invalid image file.")
    finally:
        image_file.seek(0)
        if reopened:
            image_file.close()

def validate_attachment_content(value):
    ext = os.path.splitext(value.name)[1].lower()
    if ext in [".jpg", ".jpeg", ".png"]:
        validate_pure_image(value)


def strip_image_metadata(image_file):
    """Re-encode JPEG/PNG uploads without carrying source metadata forward."""
    image_file.seek(0)
    try:
        with Image.open(image_file) as image:
            image_format = image.format
            validate_image_pixel_count(image)
            image = ImageOps.exif_transpose(image)
            image.load()
            if image_format == "JPEG":
                image = image.convert("RGB")
            elif image_format == "PNG":
                has_transparency = "A" in image.getbands() or image.info.get("transparency") is not None
                image = image.convert("RGBA" if has_transparency else "RGB")
            image.info = {}
            output = BytesIO()
            options = {"quality": 85} if image_format == "JPEG" else {}
            image.save(output, format=image_format, **options)
    except Image.DecompressionBombError as exc:
        raise ValidationError("Image exceeds the maximum supported dimensions.") from exc
    image_file.seek(0)
    return ContentFile(output.getvalue(), name=os.path.basename(image_file.name))


def article_image_upload_path(instance, filename):
    file_ext = os.path.splitext(os.path.basename(filename))[1].lower()
    if file_ext not in {".jpg", ".jpeg", ".png"}:
        file_ext = ".jpg"
    new_filename = f"{uuid.uuid4()}{file_ext}"  
    return os.path.join("articles", new_filename)

def article_attachment_upload_path(instance, filename):
    file_ext = os.path.splitext(os.path.basename(filename))[1].lower()
    safe_name = slugify(os.path.splitext(os.path.basename(filename))[0])[:80] or "attachment"
    return os.path.join("article-attachments", str(instance.entry.uuid), f"{uuid.uuid4()}-{safe_name}{file_ext}")

# Crockford Base32: without I, L, O and U, so 0 and 1 can't be mistaken for letters on a label.
# Uppercase only, because QR codes store that in alphanumeric mode, which takes 5.5 instead of 8 bits per character.
CODE_CHARACTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
# Both are part of every QR code URL, so short enough to keep the code small.
INVENTORY_IDENTIFIER_LENGTH = 5  # About 33 million combinations.
ENTRY_IDENTIFIER_LENGTH = 7  # About 34 billion combinations per inventory.
# A category's prefix comes in front of those 7 characters, so it doesn't reduce the combinations.
CATEGORY_PREFIX_MAX_LENGTH = 4

def generate_random_code(length=10):
    return ''.join(secrets.choice(CODE_CHARACTERS) for _ in range(length))

def is_prefix_group(group):
    """Whether a group gets its own inventory through OIDC_INVENTORY_GROUP_PREFIX."""
    prefix = settings.OIDC_INVENTORY_GROUP_PREFIX
    return bool(prefix) and len(group) > len(prefix) and group.startswith(prefix)


class LabelCodeGrouping(models.TextChoices):
    """How label codes are printed for people to read. Scans always contain the code without separators."""
    GROUPS_OF_FOUR = "4-4", "XXXX-XXXX"
    GROUPS_OF_TWO = "2-2-2-2", "XX-XX-XX-XX"
    NONE = "none", "XXXXXXXX"


class Inventory(models.Model):
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, primary_key=True, editable=False)
    name = models.CharField(max_length=100)
    # Generated once and not editable; QR code URLs contain it.
    identifier = models.CharField(unique=True, max_length=30, blank=True)
    # Group at the OpenID provider this inventory is bound to (account_auth/oidc_groups.py).
    oidc_group = models.CharField(max_length=255, unique=True, null=True, blank=True)
    # Applies to every entry currently in this inventory, also to entries moved here later.
    label_code_grouping = models.CharField(
        max_length=10, choices=LabelCodeGrouping.choices, default=LabelCodeGrouping.GROUPS_OF_FOUR
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Inventories"

    @property
    def oidc_managed(self):
        """ Whether members come from the OpenID provider only. """
        return bool(
            settings.OIDC_GROUP_SYNC
            and self.oidc_group
            and (self.oidc_group in settings.OIDC_GROUP_INVENTORIES or is_prefix_group(self.oidc_group))
        )

    def save(self, *args, **kwargs):
        while not self.identifier:
            code = generate_random_code(INVENTORY_IDENTIFIER_LENGTH)
            if not Inventory.objects.filter(identifier=code).exists():
                self.identifier = code
        super().save(*args, **kwargs)
        from .category_defaults import ensure_default_categories
        ensure_default_categories(self)

    def __str__(self):
        return self.name


class InventoryComponent(models.Model):
    """
    Base class for inventory metadata components such as categories and category fields.
    """
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, primary_key=True, editable=False)
    identifier = models.CharField(max_length=30, blank=True)
    inventory = models.ForeignKey(Inventory, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self.identifier:
            self.identifier = generate_random_code()
        super().save(*args, **kwargs)


class InventoryEntryType(models.TextChoices):
    # Use it as InventoryEntry.type.AREA for example
    # AREA = "area"
    # AREA.label = "Area"
    AREA = "area", "Area"
    SHELF = "shelf", "Shelf"
    BOX = "box", "Box"
    ARTICLE = "article", "Article"


class InventoryEntry(models.Model):
    """A physical place or an article, stored in the inventory tree."""
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, primary_key=True, editable=False)
    identifier = models.CharField(max_length=30, blank=True)
    inventory = models.ForeignKey(Inventory, on_delete=models.CASCADE, related_name="entries")
    name = models.CharField(max_length=255)
    type = models.CharField(max_length=20, choices=InventoryEntryType.choices)
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="children")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    description = models.CharField(blank=True, null=True, max_length=750)
    quantity = models.IntegerField(default=1)
    stock_tracking = models.BooleanField(default=False)
    image = models.ImageField(null=True, blank=True, upload_to=article_image_upload_path, validators=[
        FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png"]), validate_file_size, validate_pure_image
    ])
    icon = models.CharField(max_length=40, blank=True, null=True)
    category = models.ForeignKey("ArticleCategory", on_delete=models.SET_NULL, null=True, blank=True)
    tags = models.ManyToManyField("Tag", blank=True, related_name="entries")

    class Meta:
        ordering = ("name",)
        constraints = (
            models.UniqueConstraint(
                fields=("identifier", "inventory"),
                name="unique_inventory_entry_identifier",
            ),
        )
    
    def save(self, *args, **kwargs):
        stored_image = type(self).objects.filter(pk=self.pk).values_list("image", flat=True).first() if self.pk else None
        if self.image and self.image.name != stored_image:
            self.image = strip_image_metadata(self.image)
        # Only a new identifier gets the prefix: changing a category's prefix or moving the entry to another
        # category keeps the identifier, because it may already be printed on labels.
        prefix = self.category.prefix if self.category_id and not self.identifier else ""
        if not self.identifier:
            # Imported here: label_codes imports this module.
            from .label_codes import is_valid_label_code
        while not self.identifier:
            code = prefix + generate_random_code(ENTRY_IDENTIFIER_LENGTH)
            # A one-character prefix gives 8 characters, the length of a label code. A bare scan looks up
            # label codes first, so a generated identifier must never be a valid one.
            if is_valid_label_code(code):
                continue
            if not InventoryEntry.objects.filter(inventory_id=self.inventory_id, identifier=code).exists():
                self.identifier = code
        self.full_clean() # Run full validation always before saving the model
        super().save(*args, **kwargs)

    def clean(self):
        """ Validate that the parent and category belong to the same inventory and that the parent-child relationship is valid."""
        super().clean()
        if self.type not in INVENTORY_ENTRY_TYPE_CONFIG:
            raise ValidationError({"type": f"Invalid entry type: {self.type}"})
        if self.parent_id:
            if self.parent.inventory_id != self.inventory_id:
                raise ValidationError({"parent": "Parent must belong to the same inventory."})
            type_config = INVENTORY_ENTRY_TYPE_CONFIG[self.type]
            parent_config = INVENTORY_ENTRY_TYPE_CONFIG[self.parent.type]
            if (self.parent.type not in type_config["allowed_parent_types"]
                    or self.type not in parent_config["allowed_child_types"]):
                raise ValidationError({"parent": "This parent type is not allowed for this entry."})
            node = self.parent
            seen = set()
            while node is not None:
                if node.pk == self.pk or node.pk in seen:
                    raise ValidationError({"parent": "An entry cannot be its own ancestor."})
                seen.add(node.pk)
                node = node.parent
        elif not INVENTORY_ENTRY_TYPE_CONFIG[self.type]["allow_root"]:
            raise ValidationError({"parent": "This entry type requires a parent."})
        if self.category_id and self.category.inventory_id != self.inventory_id:
            raise ValidationError({"category": "Category must belong to the same inventory."})

    def __str__(self):
        return self.name


class Label(models.Model):
    """The fixed code printed on an entry's labels (inventory/label_codes.py).

    Created on the first print with a label code and never changed afterwards. It belongs to the entry,
    not to its inventory, so moving the entry keeps its printed labels working.
    """
    entry = models.OneToOneField(InventoryEntry, on_delete=models.CASCADE, related_name="label")
    code = models.CharField(max_length=8, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.code} ({self.entry})"


class ArticleAttachment(models.Model):
    entry = models.ForeignKey(InventoryEntry, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(
        upload_to=article_attachment_upload_path,
        validators=[
            FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png", "pdf", "doc", "docx", "odt", "txt", "rtf", "xls", "xlsx", "csv", "ppt", "pptx", "zip"]), 
            validate_file_size,
            validate_attachment_content
        ],
    )
    original_name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.original_name

    def save(self, *args, **kwargs):
        stored_name = type(self).objects.filter(pk=self.pk).values_list("file", flat=True).first() if self.pk else None
        if self.file and self.file.name != stored_name and os.path.splitext(self.file.name)[1].lower() in {".jpg", ".jpeg", ".png"}:
            self.file = strip_image_metadata(self.file)
        super().save(*args, **kwargs)


@receiver(pre_delete, sender=InventoryEntry)
def delete_article_image_file(sender, instance, **kwargs):
    if instance.image:
        instance.image.delete(save=False)


@receiver(pre_delete, sender=ArticleAttachment)
def delete_article_attachment_file(sender, instance, **kwargs):
    if instance.file:
        instance.file.delete(save=False)

class ArticleCategory(InventoryComponent):
    name = models.CharField(max_length=100)
    # Put in front of the identifiers of new entries in this category. Several categories may share one,
    # since only the whole identifier has to be unique in the inventory.
    prefix = models.CharField(
        max_length=CATEGORY_PREFIX_MAX_LENGTH,
        blank=True,
        default="",
        validators=[RegexValidator(
            f"^[{CODE_CHARACTERS}]*$",
            "Use only the characters 0-9 and A-Z without I, L, O and U.",
            code="invalid_prefix",
        )],
    )

    class Meta:
        verbose_name_plural = "Article Categories"


class Tag(InventoryComponent):
    name = models.CharField(max_length=100)
    color = models.CharField(max_length=7, default="#6b7280")

    class Meta:
        ordering = ("name",)
        constraints = (models.UniqueConstraint(fields=("inventory", "name"), name="unique_inventory_tag_name"),)

    def __str__(self):
        return self.name


class CategoryField(InventoryComponent):
    FIELD_TYPES = (
        ("text", "Text"),
        ("number", "Number"),
        ("boolean", "Boolean"),
        ("date", "Date"),
        ("barcode", "Barcode"),
        ("select", "Select"),
    )

    key = models.SlugField(max_length=50)
    label = models.CharField(max_length=100)
    field_type = models.CharField(max_length=20, choices=FIELD_TYPES, default="text")
    options = models.JSONField(default=list, blank=True)
    # A nullable category field represents a global field ("All categories")
    category = models.ForeignKey(
        ArticleCategory,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="fields",
    )

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("inventory", "key", "category"),
                name="unique_category_field",
            ),
        )

    def save(self, *args, **kwargs):
        if not self.key and self.label:
            self.key = slugify(self.label)

        if self.key:
            base_key = self.key[:45]
            counter = 1
            qs = CategoryField.objects.filter(inventory=self.inventory, category=self.category)
            if self.pk:
                qs = qs.exclude(pk=self.pk)

            while qs.filter(key=self.key).exists():
                self.key = f"{base_key}-{counter}"
                counter += 1

        super().save(*args, **kwargs)

    def __str__(self):
        return self.label


class ArticleFieldValue(models.Model):
    entry = models.ForeignKey(InventoryEntry, on_delete=models.CASCADE, related_name="field_values")
    field = models.ForeignKey(CategoryField, on_delete=models.CASCADE, related_name="article_values")
    value = models.JSONField(default=None, blank=True, null=True)
    notify_on_date = models.BooleanField(default=False)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("entry", "field"),
                name="unique_entry_field_value",
            ),
        )

    def __str__(self):
        return f"{self.entry}: {self.field.label}"


class Barcode(models.Model):
    """A product barcode of an entry. An entry can have several, and the same one can be on several entries.

    Barcodes belong to any entry type, not only articles, so custom entry types need no change later.
    """
    entry = models.ForeignKey(InventoryEntry, on_delete=models.CASCADE, related_name="barcodes")
    kind = models.CharField(max_length=10, choices=BarcodeKind.choices)
    value = models.CharField(max_length=80, db_index=True)

    class Meta:
        ordering = ("id",)
        constraints = (
            models.UniqueConstraint(fields=("entry", "value"), name="unique_entry_barcode"),
        )

    def __str__(self):
        return f"{self.entry}: {self.value}"
