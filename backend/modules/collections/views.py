import uuid

from django.db import transaction
from django.db.models import Count, Exists, F, OuterRef, Q
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response

from account_auth.authentication import StandardOrAPIKeyAuthMixin
from account_auth.models import CustomUser
from inventory.models import InventoryEntry
from inventory.params import validate_inventory_uuid_param
from openinvento.api_errors import ApiError, api_error

from .models import COLLECTABLE_TYPES, Collection, CollectionEntry
from .serializers import (
    CollectionDetailSerializer,
    CollectionSerializer,
    CoverSerializer,
    collection_permissions,
    save_fields,
)


class EntryListSerializer(serializers.Serializer):
    entries = serializers.ListField(child=serializers.UUIDField(), allow_empty=False, max_length=500)


class TransferSerializer(serializers.Serializer):
    owner = serializers.UUIDField()


def owner_memberships():
    """In a query of collections: the membership of the owner in the inventory, if there is one."""
    return CustomUser.inventories.through.objects.filter(
        inventory_id=OuterRef("inventory_id"), customuser_id=OuterRef("owner_id"),
    )


def parse_uuid(value, field):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({field: ["Must be a valid UUID."]}) from None


class CollectionViewSet(StandardOrAPIKeyAuthMixin, viewsets.ModelViewSet):
    """Collections of the inventories the user is a member of.

    ?inventory=<uuid> lists the collections of one inventory. ?entry=<uuid> lists the collections of
    that entry's inventory, each with has_entry.
    """

    permission_classes = (IsAuthenticated,)
    parser_classes = (JSONParser, MultiPartParser, FormParser)

    def get_serializer_class(self):
        return CollectionDetailSerializer if self.action != "list" else CollectionSerializer

    def get_queryset(self):
        user = self.request.user
        queryset = (
            Collection.objects.filter(inventory__in=user.inventories.all())
            .select_related("owner", "inventory")
            .annotate(
                owner_is_member=Exists(owner_memberships()),
                entry_count=Count("items", filter=Q(items__entry__inventory_id=F("inventory_id")), distinct=True),
            )
            # Meta.ordering doesn't apply to queries with an aggregate.
            .order_by("name", "uuid")
        )
        if self.action != "list":
            return queryset

        inventory_uuid = validate_inventory_uuid_param(self.request.query_params.get("inventory"))
        if inventory_uuid:
            queryset = queryset.filter(inventory_id=inventory_uuid)
        entry_param = self.request.query_params.get("entry")
        if entry_param:
            entry = InventoryEntry.objects.filter(
                pk=parse_uuid(entry_param, "entry"), inventory__in=user.inventories.all(),
            ).first()
            if entry is None:
                return queryset.none()
            queryset = queryset.filter(inventory_id=entry.inventory_id).annotate(
                has_entry=Exists(CollectionEntry.objects.filter(collection=OuterRef("pk"), entry=entry)),
            )
        return queryset

    def check_can_edit(self, collection):
        if not collection_permissions(collection, self.request.user)["can_edit"]:
            raise api_error(ApiError.COLLECTION_READ_ONLY)

    def check_is_owner(self, collection):
        if not collection_permissions(collection, self.request.user)["is_owner"]:
            raise api_error(ApiError.COLLECTION_OWNER_ONLY)

    def respond_with(self, collection, status_code=status.HTTP_200_OK):
        collection = get_object_or_404(self.get_queryset(), pk=collection.pk)
        return Response(CollectionDetailSerializer(collection, context=self.get_serializer_context()).data, status=status_code)

    def create(self, request, *args, **kwargs):
        serializer = CollectionSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        collection = serializer.save(owner=request.user)
        return self.respond_with(collection, status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        collection = self.get_object()
        self.check_can_edit(collection)
        serializer = CollectionSerializer(
            collection, data=request.data, partial=kwargs.get("partial", False), context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        if "edit_mode" in serializer.validated_data:
            if serializer.validated_data["edit_mode"] == collection.edit_mode:
                # Not written: it would undo a change the owner made since the collection was loaded.
                del serializer.validated_data["edit_mode"]
            else:
                self.check_is_owner(collection)
        serializer.save()
        return self.respond_with(collection)

    def perform_destroy(self, collection):
        self.check_is_owner(collection)
        cover = collection.cover
        collection.delete()
        if cover:
            cover.delete(save=False)

    @action(detail=True, methods=("post",))
    def entries(self, request, pk=None):
        """Adds the entries in {"entries": [<uuid>, ...]}; entries already in the collection stay as they are."""
        collection = self.get_object()
        self.check_can_edit(collection)
        serializer = EntryListSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        wanted = set(serializer.validated_data["entries"])
        found = list(InventoryEntry.objects.filter(pk__in=wanted, inventory__in=request.user.inventories.all()))
        if len(found) != len(wanted):
            raise api_error(ApiError.COLLECTION_ENTRY_NOT_FOUND)
        for entry in found:
            if entry.inventory_id != collection.inventory_id:
                raise api_error(ApiError.COLLECTION_ENTRY_WRONG_INVENTORY)
            if entry.type not in COLLECTABLE_TYPES:
                raise api_error(ApiError.COLLECTION_ENTRY_TYPE)
        with transaction.atomic():
            # First, because rows for a collection that was deleted in the meantime would be an error.
            save_fields(collection)
            CollectionEntry.objects.bulk_create(
                [CollectionEntry(collection=collection, entry=entry, added_by=request.user) for entry in found],
                ignore_conflicts=True,
            )
        return self.respond_with(collection)

    @action(detail=True, methods=("delete",), url_path=r"entries/(?P<entry_uuid>[^/.]+)")
    def remove_entry(self, request, pk=None, entry_uuid=None):
        collection = self.get_object()
        self.check_can_edit(collection)
        deleted, _ = collection.items.filter(entry_id=parse_uuid(entry_uuid, "entry")).delete()
        if not deleted:
            raise NotFound()
        save_fields(collection)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=("post",))
    def transfer(self, request, pk=None):
        """Passes the collection on to another member of its inventory: {"owner": <user uuid>}."""
        collection = self.get_object()
        self.check_is_owner(collection)
        serializer = TransferSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_owner = collection.inventory.users.filter(uuid=serializer.validated_data["owner"]).first()
        if new_owner is None:
            raise api_error(ApiError.COLLECTION_OWNER_NOT_MEMBER)
        collection.owner = new_owner
        save_fields(collection, "owner")
        return self.respond_with(collection)

    @action(detail=True, methods=("post",), url_path="take-over")
    def take_over(self, request, pk=None):
        """Makes the user the owner of a collection whose owner is gone."""
        collection = self.get_object()
        # Checked by the update itself: since the collection was loaded, somebody else may have taken it over, or its
        # owner may have come back.
        taken = Collection.objects.filter(~Exists(owner_memberships()), pk=collection.pk).update(
            owner=request.user, updated_at=timezone.now(),
        )
        if not taken:
            raise api_error(ApiError.COLLECTION_HAS_OWNER)
        return self.respond_with(collection)

    @action(detail=True, methods=("get", "put", "delete"))
    def cover(self, request, pk=None):
        collection = self.get_object()
        # HEAD arrives here like GET and must not reach the branch that removes the cover.
        if request.method in SAFE_METHODS:
            if not collection.cover:
                raise Http404
            try:
                return FileResponse(collection.cover.open("rb"))
            except FileNotFoundError:
                raise Http404 from None

        self.check_can_edit(collection)
        old_cover = collection.cover.name if collection.cover else None
        if request.method == "PUT":
            serializer = CoverSerializer(collection, data=request.data)
            serializer.is_valid(raise_exception=True)
            serializer.save()
        else:
            collection.cover = None
            save_fields(collection, "cover")
        if old_cover and old_cover != collection.cover.name:
            collection.cover.storage.delete(old_cover)
        return self.respond_with(collection)
