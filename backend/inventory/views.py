import os
import tempfile
import uuid
from datetime import timedelta
from typing import ClassVar
from urllib.parse import quote
from venv import logger

import requests
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Case, Count, Prefetch, When
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from account_auth.authentication import StandardOrAPIKeyAuthMixin
from account_auth.models import CustomUser, InstanceSettings
from account_auth.serializers import UserSerializer
from ai_features.object_detection.main import LUCIDE_ARTICLE_ICONS

from .barcodes import BarcodeKind, normalize
from .code_utils import (
    CONTENT_LABEL_CODE,
    CONTENTS,
    generate_codes_pdf,
    label_code_scan_url,
    printed_code,
    qr_code_value,
    scan_base_url,
)
from .export_utils import generate_inventory_csv_export
from .importers import import_inventory
from .label_codes import format_label_code, generate_label_code, get_or_create_label, normalize_label_code
from .labels import (
    DEFAULT_MEDIA,
    MAX_LABELS,
    MEDIA,
    LabelContent,
    LabelError,
    check_label,
    check_printable,
    labels_zip,
    png,
    render_label,
    unprintable_characters,
)
from .models import (
    ArticleAttachment,
    ArticleCategory,
    CategoryField,
    Inventory,
    InventoryEntry,
    Label,
    LabelCodeGrouping,
    Tag,
)
from .params import validate_inventory_uuid_param
from .permissions import IsInventoryMember
from .serializers import (
    ArticleAttachmentSerializer,
    ArticleCategorySerializer,
    CategoryFieldSerializer,
    InventoryCreateSerializer,
    InventoryEntrySerializer,
    InventorySerializer,
    TagSerializer,
)

ARTICLE_LUCIDE_ICONS = frozenset(LUCIDE_ARTICLE_ICONS)


class InventoryViewSet(StandardOrAPIKeyAuthMixin, viewsets.ReadOnlyModelViewSet):
    """ Viewset for listing and retrieving inventories. """
    serializer_class = InventorySerializer
    permission_classes = (IsAuthenticated, IsInventoryMember)
    http_method_names = ("get", "post", "head", "options")

    def create(self, request, *args, **kwargs):
        serializer = InventoryCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            inventory = serializer.save()
            request.user.inventories.add(inventory)
        return Response(InventorySerializer(inventory).data, status=201)

    def get_queryset(self):
        return Inventory.objects.filter(users=self.request.user).order_by("name")


class InventoryAccessMixin:
    """ Mixin to provide inventory access methods for API views. """
    def get_inventory(self, request, inventory_uuid):
        return get_object_or_404(request.user.inventories.all(), uuid=inventory_uuid)


# region Base classses
class InventoryScopedViewSet(viewsets.ModelViewSet):
    """ Base class for viewsets that are scoped to a specific inventory.  (Handle inventory + authentication)"""
    permission_classes = (IsAuthenticated, IsInventoryMember)
    select_related_fields = ("inventory",)
    prefetch_related_fields = ()
    ordering = ("name",)

    def get_accessible_inventories(self):
        return self.request.user.inventories.all()

    def get_queryset(self):
        """ Get the queryset for the viewset, filtered by accessible inventories and optional query parameters. """
        # Basic scoping for GET, PUT, PATCH, DELETE
        queryset = super().get_queryset().filter(inventory__in=self.get_accessible_inventories())
        inventory_uuid = validate_inventory_uuid_param(self.request.query_params.get("inventory"))
        if inventory_uuid:
            queryset = queryset.filter(inventory__uuid=inventory_uuid)

        if queryset.model is InventoryEntry:
            # For InventoryEntry, we support additional filtering by parent/ancestor and type.
            accessible_entries = InventoryEntry.objects.filter(inventory__in=self.get_accessible_inventories())
            if inventory_uuid:
                accessible_entries = accessible_entries.filter(inventory__uuid=inventory_uuid)
            
            # If the payload includes a `within` parameter, we filter to only include entries that are descendants of the specified entry.
            if self.request.query_params.get("within"):
                try:
                    root_id = uuid.UUID(self.request.query_params["within"])
                except (ValueError, TypeError, AttributeError):
                    return queryset.none()
                if not accessible_entries.filter(pk=root_id).exists():
                    return queryset.none()
                descendant_ids = {root_id}
                frontier = {root_id}
                while frontier:
                    children = set(accessible_entries.filter(parent_id__in=frontier).values_list("pk", flat=True))
                    frontier = children - descendant_ids
                    descendant_ids.update(frontier)
                queryset = queryset.filter(pk__in=descendant_ids)

            # If the payload includes an `ids` parameter, we filter to only include entries with the specified IDs.
            if self.request.query_params.get("ids"):
                try:
                    entry_ids = [uuid.UUID(value) for value in self.request.query_params["ids"].split(",") if value]
                except (ValueError, TypeError, AttributeError):
                    return queryset.none()
                queryset = queryset.filter(pk__in=entry_ids)

            if getattr(self, "entry_type", None):
                queryset = queryset.filter(type=self.entry_type)
            # If the payload includes a `type` parameter, we filter to only include entries of the specified type.
            elif self.request.query_params.get("type"):
                queryset = queryset.filter(type=self.request.query_params["type"])

            # If the payload includes `root=true`, we only include entries without a parent.
            if self.request.query_params.get("root") == "true":
                queryset = queryset.filter(parent__isnull=True)

            # If the payload includes an `include_ancestors` parameter, we include all ancestor entries of the specified entries.
            if self.request.query_params.get("include_ancestors") == "true":
                result_ids = set(queryset.values_list("pk", flat=True))
                frontier = set(queryset.exclude(parent_id__isnull=True).values_list("parent_id", flat=True)) # frontier is the set of parent IDs of the current result set
                while frontier:
                    parents = list(
                        accessible_entries.filter(pk__in=frontier).values_list("pk", "parent_id")
                    )
                    next_frontier = set()
                    for parent_id, grandparent_id in parents:
                        result_ids.add(parent_id)
                        if grandparent_id and grandparent_id not in result_ids:
                            next_frontier.add(grandparent_id)
                    frontier = next_frontier
                queryset = accessible_entries.filter(pk__in=result_ids)
        
        if self.select_related_fields:
            queryset = queryset.select_related(*self.select_related_fields)
        if self.prefetch_related_fields:
            queryset = queryset.prefetch_related(*self.prefetch_related_fields)
                
        return queryset

    def perform_create(self, serializer):
        inventory = serializer.validated_data.get('inventory')
        
        if inventory is None or not self.get_accessible_inventories().filter(pk=inventory.pk).exists():
            raise PermissionDenied("You do not have permission to create objects in this inventory.")
            
        serializer.save()

    def perform_update(self, serializer):
        inventory = serializer.validated_data.get('inventory', serializer.instance.inventory)
        
        if inventory is None or not self.get_accessible_inventories().filter(pk=inventory.pk).exists():
            raise PermissionDenied("You do not have permission to update objects in this inventory.")
            
        serializer.save()


class InventoryScopedAPIView(APIView):
    """ Base class for API views that are scoped to a specific inventory.  (Handle inventory + authentication)"""
    """ Advanced filterings like entryType is handled in the specific APIViews"""
    permission_classes = (IsAuthenticated, IsInventoryMember)

    def get_accessible_inventories(self):
        return self.request.user.inventories.all()

# endregion Base classes

# region Inventory Settings/ Management Views
MANAGED_MEMBERS_ERROR = "Members of this inventory are managed by single sign-on."


class InventoryMembersView(InventoryAccessMixin, APIView):
    """ API view for managing members of a specific inventory."""
    permission_classes = (IsAuthenticated, IsInventoryMember)

    def get(self, request, inventory_uuid):
        inventory = self.get_inventory(request, inventory_uuid)
        members = inventory.users.order_by("name", "username")
        # In a managed inventory the sync owns the members that log in through single sign-on.
        sso_members = (
            set(members.filter(oidc_identities__isnull=False).values_list("pk", flat=True))
            if inventory.oidc_managed
            else set()
        )
        available_users = (
            CustomUser.objects.exclude(inventories=inventory).order_by("name", "username")
            if settings.ALLOW_INVENTORY_USER_INVITES
            else CustomUser.objects.none()
        )
        return Response({
            "inventory": InventorySerializer(inventory).data,
            "members": [
                {**UserSerializer(member).data, "removable": member.pk not in sso_members}
                for member in members
            ],
            "available_users": UserSerializer(available_users, many=True).data,
            "can_invite": settings.ALLOW_INVENTORY_USER_INVITES and not inventory.oidc_managed,
        })

    def post(self, request, inventory_uuid):
        if not settings.ALLOW_INVENTORY_USER_INVITES:
            return Response({"error": "Inventory user invites are disabled."}, status=403)
        inventory = self.get_inventory(request, inventory_uuid)
        if inventory.oidc_managed:
            return Response({"error": MANAGED_MEMBERS_ERROR}, status=403)
        user = get_object_or_404(CustomUser, uuid=request.data.get("user_uuid"))
        inventory.users.add(user)
        return Response(UserSerializer(user).data, status=201)

    def delete(self, request, inventory_uuid, user_uuid):
        inventory = self.get_inventory(request, inventory_uuid)
        user = get_object_or_404(CustomUser, uuid=user_uuid)
        # The sync only handles accounts that log in through single sign-on, so members without an
        # OIDC identity (e.g. added before the group was mapped) can still be removed here.
        # Also covers leaving: the next login would add an OIDC member again.
        if inventory.oidc_managed and user.oidc_identities.exists():
            return Response({"error": MANAGED_MEMBERS_ERROR}, status=403)
        inventory.users.remove(user)

        # A managed inventory keeps its data without members, like after the sync removed the last one.
        if not inventory.oidc_managed and not inventory.users.exists():
            inventory.delete()
            return Response({"message": "Inventory deleted as it has no remaining members."}, status=204)
        return Response(status=204)


class InventoryManageView(InventoryAccessMixin, APIView):
    permission_classes = (IsAuthenticated, IsInventoryMember)

    def get(self, request, inventory_uuid):
        inventory = self.get_inventory(request, inventory_uuid)
        return Response(InventorySerializer(inventory).data)

    def patch(self, request, inventory_uuid):
        inventory = self.get_inventory(request, inventory_uuid)
        # Only these two can be changed here; the identifier is printed on labels and stays.
        data = {key: request.data[key] for key in ("name", "label_code_grouping") if key in request.data}
        serializer = InventorySerializer(
            inventory,
            data=data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, inventory_uuid):
        if request.user.is_superuser:
            # Instance admins also reach managed inventories they are no member of, e.g. one left
            # without members after everybody left its group.
            inventory = get_object_or_404(Inventory, uuid=inventory_uuid)
            if not inventory.oidc_managed and not inventory.users.filter(pk=request.user.pk).exists():
                raise Http404
        else:
            inventory = self.get_inventory(request, inventory_uuid)
        # Members have no roles, so any group member could delete a managed inventory for the whole group.
        if inventory.oidc_managed and not request.user.is_superuser:
            return Response({"error": "Only instance administrators can delete an inventory managed by single sign-on."}, status=403)
        inventory.delete()
        return Response(status=204)

class ExportInventoryView(StandardOrAPIKeyAuthMixin, InventoryAccessMixin, APIView):
    permission_classes = (IsAuthenticated, IsInventoryMember)

    def get(self, request, inventory_uuid):
        inventory = self.get_inventory(request, inventory_uuid)
        archive_file = generate_inventory_csv_export(inventory)
        archive_file.seek(0)
        response = FileResponse(archive_file, content_type="application/zip")
        response["Content-Disposition"] = f'attachment; filename="inventory-{inventory.uuid}-csv-export.zip"'
        return response


class ImportInventoryView(StandardOrAPIKeyAuthMixin, InventoryAccessMixin, APIView):
    permission_classes = (IsAuthenticated, IsInventoryMember)

    def post(self, request, inventory_uuid):
        inventory = self.get_inventory(request, inventory_uuid)
        source = request.data.get("source")
        if source != "homebox":
            raise ValidationError({"source": "Unsupported import source."})
        credentials = request.data.get("credentials", {})
        if not isinstance(credentials, dict):
            raise ValidationError({"credentials": "Expected an object of source-specific credentials."})
        try:
            result = import_inventory(source, inventory, credentials)
        except ValueError as exc:
            raise ValidationError({"import": str(exc)}) from exc
        return Response(result)

# endregion Inventory Settings/ Management Views


class DashboardView(StandardOrAPIKeyAuthMixin, InventoryScopedAPIView):
    def get(self, request, *args, **kwargs):
        inventories = self.get_accessible_inventories()
        inventory_uuid = validate_inventory_uuid_param(request.query_params.get("inventory"))
        if inventory_uuid:
            inventories = inventories.filter(uuid=inventory_uuid)

        entries = InventoryEntry.objects.filter(inventory__in=inventories)
        articles = entries.filter(type="article")
        category_counts = (
            articles.values("category__name")
            .annotate(count=Count("uuid"))
            .order_by("-count", "category__name")
        )
        last_added = entries.order_by("-created_at").values("uuid", "name", "type", "parent_id", "created_at")[:4]

        return Response({
            "counts": {
                "areas": entries.filter(type="area").count(),
                "articles": articles.count(),
                "categories": ArticleCategory.objects.filter(inventory__in=inventories).count(),
                "added_last_7_days": entries.filter(created_at__gte=timezone.now() - timedelta(days=7)).count(),
            },
            # Name is null for articles without a category; the frontend translates that.
            "category_counts": [
                {"name": item["category__name"], "count": item["count"]}
                for item in category_counts
            ],
            "last_added": [
                {
                    "uuid": str(item["uuid"]),
                    "name": item["name"],
                    "type": item["type"],
                    "parent": str(item["parent_id"]) if item["parent_id"] else None,
                    "created_at": item["created_at"],
                }
                for item in last_added
            ],
        })


class InventoryEntryViewSet(StandardOrAPIKeyAuthMixin, InventoryScopedViewSet):
    queryset = InventoryEntry.objects.all() # We use a base queryset here, but the actual queryset is filtered in get_queryset() based on accessible inventories and query parameters.
    serializer_class = InventoryEntrySerializer
    select_related_fields = ("inventory", "parent", "category", "label")
    prefetch_related_fields = (
        "field_values__field",
        "barcodes",
        "tags",
        Prefetch("inventory__categoryfield_set", queryset=CategoryField.objects.all(), to_attr="_category_fields"),
    )
    ordering = ("name",)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.type == "box":
            delete_contents = request.query_params.get("delete_contents", "false").lower() in ("true", "1", "on")
            if not delete_contents:
                instance.children.update(parent_id=instance.parent_id)
        self.perform_destroy(instance)
        return Response(status=204)


class ArticleCategoryViewSet(StandardOrAPIKeyAuthMixin, InventoryScopedViewSet):
    queryset = ArticleCategory.objects.all()
    serializer_class = ArticleCategorySerializer


class CategoryFieldViewSet(StandardOrAPIKeyAuthMixin, InventoryScopedViewSet):
    queryset = CategoryField.objects.all()
    serializer_class = CategoryFieldSerializer
    select_related_fields = ("inventory", "category")


class TagViewSet(StandardOrAPIKeyAuthMixin, InventoryScopedViewSet):
    queryset = Tag.objects.all()
    serializer_class = TagSerializer


class ArticleAttachmentsView(StandardOrAPIKeyAuthMixin, InventoryScopedAPIView):
    """ API view for managing attachments for inventory entries of type 'article'."""
    parser_classes = (MultiPartParser, FormParser)

    def get_entry(self, request):
        entry_uuid = request.query_params.get("entry")
        if not entry_uuid:
            return None
        return get_object_or_404(
            InventoryEntry.objects.filter(inventory__in=self.get_accessible_inventories(), type="article"),
            uuid=entry_uuid,
        )

    def get(self, request):
        entry = self.get_entry(request)
        if entry is None:
            return Response({"entry": "An entry UUID is required."}, status=400)
        items = entry.attachments.order_by("created_at")
        return Response(ArticleAttachmentSerializer(items, many=True, context={"request": request}).data)

    def post(self, request):
        entry = self.get_entry(request)
        if entry is None:
            return Response({"entry": "An entry UUID is required."}, status=400)
        uploaded = request.FILES.get("file")
        if uploaded is None:
            return Response({"file": "A file is required."}, status=400)
        attachment = ArticleAttachment(entry=entry, original_name=uploaded.name[:255], file=uploaded)
        try:
            attachment.full_clean()
        except DjangoValidationError as error:
            return Response({"file": error.messages}, status=400)
        attachment.save()
        return Response(ArticleAttachmentSerializer(attachment, context={"request": request}).data, status=201)


    def delete(self, request):
        attachment_id = request.query_params.get("id")
        if not attachment_id:
            return Response({"id": "An attachment ID is required."}, status=400)
        attachment = get_object_or_404(
            ArticleAttachment.objects.filter(entry__inventory__in=self.get_accessible_inventories()),
            pk=attachment_id,
        )
        attachment.file.delete(save=False)
        attachment.delete()
        return Response(status=204)


class SearchView(StandardOrAPIKeyAuthMixin, InventoryScopedAPIView):
    """
    Search for articles in the inventory.
    """
    def get(self, request, *args, **kwargs):
        query = request.query_params.get("q", "")
        if not query:
            return Response({"error": "Query parameter 'q' is required."}, status=400)

        inventory = validate_inventory_uuid_param(request.query_params.get("inventory"))
        if not inventory:
            return Response({"error": "Query parameter 'inventory' is required."}, status=400)
        entries = InventoryEntry.objects.filter(
            inventory__in=self.get_accessible_inventories(),
            inventory__uuid=inventory,
            name__icontains=query
        ).filter(type__in=("article", "box")).select_related("inventory", "parent", "category", "label").prefetch_related("field_values__field", "barcodes")
        results = InventoryEntrySerializer(entries, many=True, context={"request": request}).data
        return Response(results)


# region QR/ BARCODE VIEWS

class CodeLookupView(StandardOrAPIKeyAuthMixin, InventoryScopedAPIView):
    """Find the entries for a scanned code: a label code, an entry identifier or a product barcode.

    POST body:
    - label_code: for a label code scan URL (/i/<label_code>). Only label codes are searched; separators,
      lowercase and the letters Crockford reads as digits are accepted. Not combined with identifier.
    - identifier: the scanned code. Required without label_code. A valid label code (correct check character)
      is looked up as one first, then as an identifier, then as a barcode.
    - inventory_identifier: for a scan URL (/i/<inventory_identifier>/<identifier>), which names
      its inventory. Only this inventory's identifiers are searched. An unknown inventory and one the user
      is not a member of get the same 404, which does not reveal whether it exists.
    - inventory or inventory_uuid: for a bare code, which does not name its inventory. It's searched first,
      then all other inventories the user can access.

    Response: {"matches": [{uuid, identifier, name, type, inventory: {uuid, name}, matched_by}]}, where
    matched_by is "label_code", "identifier" or "barcode". A label code and an identifier are unique, so they
    come back alone. A barcode can be
    on several entries, so all of them come back, those of the given inventory first. No match is a 404.
    """

    MAX_BARCODE_MATCHES = 50

    def post(self, request, *args, **kwargs):
        accessible_inventories = self.get_accessible_inventories()
        label_code = str(request.data.get("label_code", "")).strip()
        if label_code:
            item = self.find_by_label_code(label_code, accessible_inventories)
            if item is None:
                return Response({"error": "No inventory item was found for this code."}, status=404)
            return Response({"matches": [self.serialize_match(item, "label_code")]})

        code = str(request.data.get("identifier", "")).strip()
        if not code:
            return Response({"error": "identifier is required."}, status=400)

        inventory_identifier = str(request.data.get("inventory_identifier", "")).strip()
        label_match = None if inventory_identifier else self.find_by_label_code(code, accessible_inventories)

        if label_match is not None:
            matches = [(label_match, "label_code")]
        elif inventory_identifier:
            item = self.find_by_inventory_and_identifier(code, inventory_identifier, accessible_inventories)
            matches = [(item, "identifier")] if item else []
        else:
            preferred_inventory = self.preferred_inventory(request)
            item = self.find_by_bare_identifier(code, accessible_inventories, preferred_inventory)
            matches = (
                [(item, "identifier")]
                if item
                else [(entry, "barcode") for entry in self.find_by_barcode(code, accessible_inventories, preferred_inventory)]
            )

        if not matches:
            return Response({"error": "No inventory item was found for this code."}, status=404)
        return Response({"matches": [self.serialize_match(entry, matched_by) for entry, matched_by in matches]})

    @staticmethod
    def preferred_inventory(request):
        value = request.data.get("inventory") or request.data.get("inventory_uuid")
        try:
            return uuid.UUID(str(value)) if value else None
        except ValueError:
            return None

    # Identifiers are case-sensitive, so an exact match always wins. Without one, a case-insensitive match
    # is used if it's the only one, so labels printed before `manage.py uppercase_identifiers` keep working.

    @staticmethod
    def only_match(queryset):
        matches = list(queryset[:2])
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    def find_by_label_code(value, accessible_inventories):
        """The entry with this label code, or None. A code that fails its check is never looked up."""
        code = normalize_label_code(value)
        if code is None:
            return None
        label = (
            Label.objects.filter(code=code, entry__inventory__in=accessible_inventories)
            .select_related("entry__inventory")
            .first()
        )
        return label.entry if label else None

    @classmethod
    def find_by_inventory_and_identifier(cls, code, inventory_identifier, accessible_inventories):
        entries = InventoryEntry.objects.filter(inventory__in=accessible_inventories).select_related("inventory")
        item = entries.filter(inventory__identifier=inventory_identifier, identifier=code).first()
        if item is not None:
            return item
        inventory = cls.only_match(accessible_inventories.filter(identifier__iexact=inventory_identifier))
        return cls.only_match(entries.filter(inventory=inventory, identifier__iexact=code)) if inventory else None

    @classmethod
    def find_by_bare_identifier(cls, code, accessible_inventories, preferred_inventory):
        entries = InventoryEntry.objects.filter(inventory__in=accessible_inventories).select_related("inventory")
        exact = entries.filter(identifier=code)
        loose = entries.filter(identifier__iexact=code)
        if preferred_inventory:
            item = exact.filter(inventory__uuid=preferred_inventory).first()
            if item is not None:
                return item
        item = exact.first()
        if item is not None:
            return item
        if preferred_inventory:
            item = cls.only_match(loose.filter(inventory__uuid=preferred_inventory))
            if item is not None:
                return item
        return cls.only_match(loose)

    @classmethod
    def find_by_barcode(cls, code, accessible_inventories, preferred_inventory):
        # Barcodes are stored normalized per type, so try every normalized form of the scanned code.
        candidates = {code} | {normalize(kind, code) for kind in BarcodeKind.values}
        entries = (
            InventoryEntry.objects.filter(inventory__in=accessible_inventories, barcodes__value__in=candidates)
            .select_related("inventory")
            .distinct()
            .annotate(preferred=Case(When(inventory__uuid=preferred_inventory, then=0), default=1))
            .order_by("preferred", "name", "uuid")
        )
        return list(entries[:cls.MAX_BARCODE_MATCHES])

    @staticmethod
    def serialize_match(entry, matched_by):
        return {
            "uuid": str(entry.uuid),
            "identifier": entry.identifier,
            "name": entry.name,
            "type": entry.type,
            "inventory": {"uuid": str(entry.inventory.uuid), "name": entry.inventory.name},
            "matched_by": matched_by,
        }

class QrCodeSettingsView(StandardOrAPIKeyAuthMixin, APIView):
    """Whether printed QR codes hold a URL, and which origin it points at.

    The code page shows it before printing: labels stop working if that address changes.
    """
    permission_classes = (IsAuthenticated,)

    def get(self, request, *args, **kwargs):
        base_url = scan_base_url()
        include_url = InstanceSettings.get_solo().qr_codes_include_url and bool(base_url)
        return Response({"include_url": include_url, "base_url": base_url if include_url else ""})


class SelectedEntriesMixin:
    """Resolve the entries selected on the code page, in the order given."""

    def selected_entries(self, item_uuids):
        accessible = self.get_accessible_inventories()
        entries = []
        invalid_uuids = []
        for raw_uuid in item_uuids:
            try:
                item_uuid = uuid.UUID(str(raw_uuid))
            except (ValueError, AttributeError):
                invalid_uuids.append(str(raw_uuid))
                continue

            match = InventoryEntry.objects.filter(
                uuid=item_uuid,
                inventory__in=accessible,
            ).select_related("inventory").first()
            if match is None:
                invalid_uuids.append(str(raw_uuid))
            else:
                entries.append(match)
        return entries, invalid_uuids


class CodePdfView(SelectedEntriesMixin, StandardOrAPIKeyAuthMixin, InventoryScopedAPIView):
    """Code sheets as PDF.

    name: true (the default) prints the name shortened to the cell in the tape font, false prints
    none. A name with characters the font can't draw is left out of its label.
    check_only: true returns {"unprintable": [{uuid, name, characters}]}, the entries whose names are
    left out, and creates neither label codes nor a PDF.
    """
    page_sizes: ClassVar[dict[str, tuple[str, int, int]]] = {
        "a4": ("A4", 210, 297),
        "a5": ("A5", 148, 210),
        "letter": ("Letter", 216, 279),
    }
    code_types = ("qr", "barcode")
    layouts = ("horizontal", "vertical")
    error_corrections = ("M", "L")

    def post(self, request, *args, **kwargs):
        item_uuids = request.data.get("uuids")
        # Per print job, never stored. A label code is created for entries that don't have one yet.
        content = request.data.get("content", CONTENT_LABEL_CODE)
        # Overrides the inventory's default grouping for this print job only, e.g. to suit the label size.
        grouping = request.data.get("grouping") or None
        code_type = request.data.get("code_type", "qr")
        page_size_name = str(request.data.get("size", "a4")).lower()
        layout = request.data.get("layout", "vertical")
        error_correction = request.data.get("error_correction", "M")
        name = request.data.get("name", True)
        check_only = request.data.get("check_only", False)

        if not isinstance(item_uuids, list) or not item_uuids:
            return Response({"error": "uuids must be a non-empty list."}, status=400)
        for option, value in (("name", name), ("check_only", check_only)):
            if not isinstance(value, bool):
                return Response({"error": f"{option} must be true or false.", "code": "invalid_parameter"}, status=400)
        if code_type not in self.code_types:
            return Response({"error": "code_type must be qr or barcode."}, status=400)
        if page_size_name not in self.page_sizes:
            return Response({"error": "size must be a4, a5, or letter."}, status=400)
        if layout not in self.layouts:
            return Response({"error": "layout must be horizontal or vertical."}, status=400)
        if error_correction not in self.error_corrections:
            return Response({"error": "error_correction must be M or L."}, status=400)
        if content not in CONTENTS:
            return Response({"error": "content must be label_code or identifier."}, status=400)
        if grouping is not None and grouping not in LabelCodeGrouping.values:
            return Response({"error": f"grouping must be one of: {', '.join(LabelCodeGrouping.values)}."}, status=400)

        entries, invalid_uuids = self.selected_entries(item_uuids)
        if invalid_uuids:
            return Response({"error": "Some selected items are invalid or inaccessible.", "uuids": invalid_uuids}, status=400)
        if check_only:
            seen: set[uuid.UUID] = set()
            unprintable = []
            for entry in entries:
                if entry.uuid in seen:
                    continue
                seen.add(entry.uuid)
                characters = unprintable_characters(entry.name)
                if characters:
                    unprintable.append({"uuid": str(entry.uuid), "name": entry.name, "characters": characters})
            return Response({"unprintable": unprintable})

        if content == CONTENT_LABEL_CODE:
            for entry in entries:
                get_or_create_label(entry)

        pdf_buffer = generate_codes_pdf(
            [(entry, entry.type) for entry in entries],
            code_type,
            page_size_name,
            layout,
            error_correction=error_correction,
            use_urls=InstanceSettings.get_solo().qr_codes_include_url,
            content=content,
            grouping=grouping,
            name=name,
        )
        response = FileResponse(pdf_buffer, content_type="application/pdf")
        response["Content-Disposition"] = 'attachment; filename="openinvento-codes.pdf"'
        return response


class CodeLabelOptionsView(StandardOrAPIKeyAuthMixin, APIView):
    """The tapes that labels can be rendered for, each with the layouts that fit on it."""

    def get(self, request, *args, **kwargs):
        return Response({
            "default_media": DEFAULT_MEDIA,
            "max_labels": MAX_LABELS,
            "media": [
                {
                    "id": media_id,
                    "system": media.system,
                    "width_mm": media.width_mm,
                    "dpi": media.dpi,
                    "layouts": list(media.layouts),
                }
                for media_id, media in MEDIA.items()
            ],
        })


class CodeLabelView(SelectedEntriesMixin, StandardOrAPIKeyAuthMixin, InventoryScopedAPIView):
    """Labels for label printers as PNG images in printer dots: one entry gives a PNG, several a ZIP.

    The image can be printed through the operating system's printer driver, and later label
    printer drivers can send it straight to the printer. Each label gets the highest error
    correction that fits; a single PNG names it in the X-Label-Error-Correction header.

    content and grouping work as for the PDF: by default the label holds the entry's label code,
    created on first print. With preview, nothing is created: an entry without a label code gets a
    sample code, which has the same length, so the preview has the real size.
    """
    def post(self, request, *args, **kwargs):
        item_uuids = request.data.get("uuids")
        media = request.data.get("media", DEFAULT_MEDIA)
        if not isinstance(media, str) or media not in MEDIA:
            return Response({"error": f"media must be one of: {', '.join(MEDIA)}."}, status=400)
        layouts = MEDIA[media].layouts
        layout = request.data.get("layout", layouts[0])
        include_name = request.data.get("name", False)
        content = request.data.get("content", CONTENT_LABEL_CODE)
        grouping = request.data.get("grouping") or None
        preview = request.data.get("preview", False)

        if not isinstance(item_uuids, list) or not item_uuids:
            return Response({"error": "uuids must be a non-empty list."}, status=400)
        if len(item_uuids) > MAX_LABELS:
            return Response({"error": f"At most {MAX_LABELS} labels at once."}, status=400)
        if not isinstance(layout, str) or layout not in layouts:
            return Response({"error": f"layout must be one of: {', '.join(layouts)}."}, status=400)
        if not isinstance(include_name, bool):
            return Response({"error": "name must be true or false.", "code": "invalid_parameter"}, status=400)
        if content not in CONTENTS:
            return Response({"error": "content must be label_code or identifier."}, status=400)
        if grouping is not None and grouping not in LabelCodeGrouping.values:
            return Response({"error": f"grouping must be one of: {', '.join(LabelCodeGrouping.values)}."}, status=400)
        if not isinstance(preview, bool):
            return Response({"error": "preview must be true or false.", "code": "invalid_parameter"}, status=400)

        entries, invalid_uuids = self.selected_entries(item_uuids)
        if invalid_uuids:
            return Response({"error": "Some selected items are invalid or inaccessible.", "uuids": invalid_uuids}, status=400)

        use_urls = InstanceSettings.get_solo().qr_codes_include_url
        if content == CONTENT_LABEL_CODE and not preview:
            # Label codes are stored for good, so they are only created once the labels can be rendered:
            # every code has the same length, so a sample code shows whether the QR code fits, and the
            # names are checked for characters the font can't print.
            try:
                check_label(self.sample_content(entries[0], grouping, use_urls, ""), layout, media)
                for entry in entries if include_name else ():
                    check_printable(entry.name, f"name of {entry.identifier}", code="label_name_unprintable")
            except LabelError as error:
                return self.label_error_response(error)
            for entry in entries:
                get_or_create_label(entry)

        contents = [
            self.label_content(entry, content, grouping, use_urls, entry.name if include_name else "")
            for entry in entries
        ]
        try:
            if len(contents) == 1:
                label = render_label(contents[0], layout, media)
                response = HttpResponse(png(label, media), content_type="image/png")
                response["Content-Disposition"] = 'attachment; filename="openinvento-label.png"'
                response["X-Label-Error-Correction"] = label.error_correction
            else:
                response = HttpResponse(labels_zip(contents, layout, media), content_type="application/zip")
                response["Content-Disposition"] = 'attachment; filename="openinvento-labels.zip"'
        except LabelError as error:
            return self.label_error_response(error)
        return response

    @staticmethod
    def label_error_response(error: LabelError) -> Response:
        """The 400 for a label that can't be rendered: the English text, and the code and characters when it has them."""
        body = {"error": str(error)}
        if error.code:
            body["code"] = error.code
            body["characters"] = error.characters
        return Response(body, status=400)

    @staticmethod
    def sample_content(entry, grouping, use_urls, name):
        """A label with a sample code that is never stored, as long as a real one, so it has the real size."""
        code = generate_label_code()
        value = label_code_scan_url(code) if use_urls and scan_base_url() else code
        return LabelContent(value, format_label_code(code, grouping or entry.inventory.label_code_grouping), name)

    @staticmethod
    def label_content(entry, content, grouping, use_urls, name):
        """What one label shows: the QR code's value, the printed code and the name."""
        if content == CONTENT_LABEL_CODE and not Label.objects.filter(entry=entry).exists():
            # Only in a preview: a sample code that is never stored.
            return CodeLabelView.sample_content(entry, grouping, use_urls, name)
        return LabelContent(qr_code_value(entry, use_urls, content), printed_code(entry, content, grouping), name)


# endregion QR/ BARCODE VIEWS

# region Magic inventoy import/ barcode lookup

class BarcodeProductLookupView(StandardOrAPIKeyAuthMixin, InventoryScopedAPIView):
    """Look up a scanned product through the inventory's configured catalog provider."""

    def post(self, request):
        barcode = str(request.data.get("barcode", "")).strip()
        inventory_uuid = request.data.get("inventory")
        if not barcode or len(barcode) > 80:
            return Response({"error": "A valid barcode is required."}, status=400)
        try:
            uuid.UUID(str(inventory_uuid))
        except (ValueError, TypeError, AttributeError):
            inventory_uuid = None
        if inventory_uuid is None or not self.get_accessible_inventories().filter(uuid=inventory_uuid).exists():
            return Response({"error": "Select an inventory you can access."}, status=400)
        from third_party_providers.models import ThirdPartyProvider
        provider_uuid = request.data.get("provider")
        try:
            provider_uuid = uuid.UUID(str(provider_uuid)) if provider_uuid else None
        except (ValueError, TypeError, AttributeError):
            provider_uuid = None
        configured_provider = ThirdPartyProvider.objects.filter(
            uuid=provider_uuid, inventory__uuid=inventory_uuid, type="barcode_lookup", provider="openfoodfacts"
        ).first() if provider_uuid else None
        if configured_provider is None:
            return Response({"error": "Select a configured barcode lookup provider in inventory settings."}, status=503)
        try:
            openfoodfacts_api_url = "https://world.openfoodfacts.org/api/v2/product/"
            response = requests.get(
                f"{openfoodfacts_api_url}{quote(barcode, safe='')}.json",
                headers={"User-Agent": "OpenInvento/1.0 (barcode lookup)"},
                timeout=8,
            )
            if response.status_code == 404:
                return Response({"error": "No product was found for this barcode."}, status=404)
            response.raise_for_status()
            payload = response.json()
            product = payload.get("product") or {}
            if payload.get("status") != 1 or not product:
                return Response({"error": "No product was found for this barcode."}, status=404)
            return Response({
                "barcode": barcode,
                "name": product.get("product_name") or product.get("product_name_en") or "",
                "brand": product.get("brands") or "",
                "description": product.get("generic_name") or product.get("quantity") or "",
                "image": product.get("image_front_url") or product.get("image_url"),
                "source": "Open Food Facts",
            })
        except (requests.RequestException, ValueError):
             return Response({"error": "Open Food Facts could not be reached."}, status=502)

class MagicArticleImportView(StandardOrAPIKeyAuthMixin, InventoryScopedAPIView):
    """Analyze an uploaded image and return article-shaped drafts for review."""
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request):
        image = request.FILES.get("image")
        if image is None:
            return Response({"image": "An image file is required."}, status=400)
        if image.content_type not in {"image/jpeg", "image/png"}:
            return Response({"image": "Upload a JPEG or PNG image."}, status=400)

        from PIL import Image, UnidentifiedImageError
        try:
            with Image.open(image) as probe:
                probe.verify()
                if probe.format not in {"JPEG", "PNG"}:
                    raise UnidentifiedImageError
            image.seek(0)
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError):
            return Response({"image": "Upload a valid JPEG or PNG image."}, status=400)
            
        
        if image.size > settings.MAX_FILE_SIZE:
            return Response({"image": "The image exceeds the maximum upload size."}, status=400)
        try:
            inventory_uuid = validate_inventory_uuid_param(request.data.get("inventory"))
        except ValidationError:
            inventory_uuid = None
        if not inventory_uuid or not self.get_accessible_inventories().filter(uuid=inventory_uuid).exists():
            return Response({"inventory": "Select an inventory you can access."}, status=400)

        from third_party_providers.models import ThirdPartyProvider
        provider_uuid = request.data.get("provider")
        try:
            provider_uuid = uuid.UUID(str(provider_uuid)) if provider_uuid else None
        except (ValueError, TypeError, AttributeError):
            provider_uuid = None
        configured_provider = ThirdPartyProvider.objects.filter(
            uuid=provider_uuid, inventory__uuid=inventory_uuid, type="object_detection_llm"
        ).first() if provider_uuid else None
        if configured_provider is None:
            return Response({"error": "Select a configured object detection provider in inventory settings."}, status=503)

        provider, api_key = configured_provider.provider, configured_provider.api_key
        if provider == "gemini" and not api_key:
            return Response({"error": "Add a Gemini API key in this inventory's settings to use image import."}, status=503)

        suffix = ".png" if image.content_type == "image/png" else ".jpg"
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary_image:
                temporary_path = temporary_image.name
                for chunk in image.chunks():
                    temporary_image.write(chunk)

            from ai_features.object_detection.main import analyze_image_to_json_objects
            result = analyze_image_to_json_objects(
                provider,
                temporary_path,
                api_key=api_key,
                model=configured_provider.model_name or None,
            )

            if not isinstance(result, dict) or not isinstance(result.get("objects"), list):
                raise ValueError("Image analysis returned an invalid response.")
            articles = []
            for item in result.get("objects", []):
                try:
                    quantity = max(1, int(item.get("quantity", 1)))
                except (TypeError, ValueError):
                    quantity = 1
                detected_icon = item.get("icon")
                articles.append({
                    "name": str(item.get("name", "")).strip()[:100],
                    "description": str(item.get("description", "")).strip()[:750],
                    "quantity": quantity,
                    "icon": detected_icon if isinstance(detected_icon, str) and detected_icon in ARTICLE_LUCIDE_ICONS else "Package",
                    "area": None,
                    "shelf": None,
                    "box": None,
                    "category": None,
                    "stock_tracking": False,
                })
            return Response({"articles": [article for article in articles if article["name"]]})
        except Exception:
            logger.exception("Error during magic article import")
            return Response({"error": "Image analysis failed."}, status=502)
        finally:
            if temporary_path and os.path.exists(temporary_path):
                os.unlink(temporary_path)

# endregion Magic inventoy import
