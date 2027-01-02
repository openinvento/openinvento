import re
from functools import reduce
from operator import or_

from django.db.models import Q
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from account_auth.authentication import StandardOrAPIKeyAuthMixin
from account_auth.services import create_notification
from inventory.models import InventoryEntry

from .models import EntryComment
from .serializers import EntryCommentSerializer

MENTION = re.compile(r"(?<![\w@])@([A-Za-z0-9_.-]{1,150})")


class EntryCommentListCreateView(StandardOrAPIKeyAuthMixin, generics.ListCreateAPIView):
    serializer_class = EntryCommentSerializer
    permission_classes = (permissions.IsAuthenticated,)
    parser_classes = (JSONParser, MultiPartParser, FormParser)

    def get_entry(self):
        return get_object_or_404(
            InventoryEntry.objects.filter(inventory__users=self.request.user),
            uuid=self.request.query_params.get("entry") or self.request.data.get("entry"),
        )

    def get_queryset(self):
        entry_uuid = self.request.query_params.get("entry")
        return EntryComment.objects.filter(entry__inventory__users=self.request.user, entry__uuid=entry_uuid).select_related("author", "entry")

    def list(self, request, *args, **kwargs):
        self.get_entry()
        return super().list(request, *args, **kwargs)

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        entry = self.get_entry()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = serializer.save(entry=entry, author=request.user)
        names = {username.casefold() for username in MENTION.findall(comment.body)}
        recipients = entry.inventory.users.filter(reduce(or_, (Q(username__iexact=name) for name in names), Q())).exclude(pk=request.user.pk) if names else entry.inventory.users.none()
        for recipient in recipients:
            create_notification(
                recipient,
                kind="comment_mention",
                title=f"{request.user.name or request.user.username} mentioned you",
                message=f"{entry.name}: {comment.body[:500]}",
                link=f"/i/{entry.inventory.identifier}/{entry.identifier}",
                metadata={"entry_uuid": str(entry.uuid), "comment_uuid": str(comment.uuid), "inventory_uuid": str(entry.inventory.uuid)},
            )
        return Response(EntryCommentSerializer(comment, context=self.get_serializer_context()).data, status=201)


class EntryCommentDetailView(StandardOrAPIKeyAuthMixin, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = EntryCommentSerializer
    permission_classes = (permissions.IsAuthenticated,)
    parser_classes = (JSONParser, MultiPartParser, FormParser)
    lookup_field = "uuid"

    def get_queryset(self):
        return EntryComment.objects.filter(entry__inventory__users=self.request.user).select_related("author", "entry")

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        if request.method in {"PUT", "PATCH", "DELETE"} and obj.author_id != request.user.pk and not request.user.is_staff:
            self.permission_denied(request)

    def perform_update(self, serializer):
        old_photo = self.get_object().photo
        comment = serializer.save()
        if old_photo and old_photo.name != (comment.photo.name if comment.photo else None):
            old_photo.delete(save=False)

    def perform_destroy(self, instance):
        if instance.photo:
            instance.photo.delete(save=False)
        instance.delete()
