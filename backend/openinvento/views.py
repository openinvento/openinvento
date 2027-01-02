""" General API views for OpenInvento instance. """

import logging
import os
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.db import connection
from django.http import FileResponse, Http404, JsonResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from account_auth.models import InstanceSettings
from account_auth.permissions import (
    IsInstanceAdmin,
    instance_admin_required_error,
    is_instance_admin,
)
from account_auth.serializers import InstanceSettingsSerializer
from inventory.models import ArticleAttachment, InventoryEntry
from modules.comments.models import EntryComment
from modules.registry import get_available_modules

from .api_errors import ApiError, api_error, field_error
from .instance_notifications import get_current_version
from .version_fetching import VersionFetcher

#TODO: Add option to serve user uploads through Nginx or a connected S3 storage bucket

# Monitoring and container healthchecks call this without a session; LoginRequiredMiddleware would
# otherwise redirect them to the login page, whose 200 hides whether Django itself answers.
@login_not_required
def health_view(request):
    """Return HTTP 200 for health checks."""
    return JsonResponse({'status': 'healthy'}, status=200)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def modules_view(request):
    """Return the optional modules enabled on this instance and the extension points each one uses."""
    enabled = InstanceSettings.get_solo().enabled_modules
    uses = {module.name: list(module.manifest.uses) for module in get_available_modules() if module.name in enabled}
    return Response({"modules": enabled, "uses": uses})


# General Endpoints for instance settings

logger = logging.getLogger(__name__)


class VersionCheckView(APIView):
    """Check for the latest release of OpenInvento and notify instance admins if a newer version is available."""
    permission_classes = (IsInstanceAdmin,)

    def get(self, request):
        current_version = get_current_version()
        fetcher = VersionFetcher(current_version=current_version)
        try:
            latest_release = fetcher.fetch_latest_release()
            changelog = fetcher.fetch_changelog_since_version()
        except Exception:
            logger.exception("Could not fetch the OpenInvento release information")
            raise api_error(ApiError.RELEASE_INFO_UNAVAILABLE) from None

        return Response({
            "current_version": current_version,
            "newer_version_available": bool(latest_release and latest_release.get("newer_version_available")),
            "latest_release": latest_release,
            "changelog": changelog or [],
        })


# Name of the database copy in the backup archive, as in a default data directory.
BACKUP_DATABASE_NAME = "db.sqlite3"
# Files SQLite keeps next to the database while it is in use.
SQLITE_SIDECAR_SUFFIXES = ("", "-journal", "-wal", "-shm")


def copy_database(target_path):
    """Write a consistent copy of the database to target_path.

    Copying the database file while a request writes to it can produce a corrupt copy
    (https://www.sqlite.org/howtocorrupt.html, section 1.2). SQLite's online backup API copies
    the last committed state instead, without stopping the application. It reads through its own
    connection: Django's connection may have a transaction open, and a backup from a connection
    with an uncommitted write waits forever.
    """
    name = str(connection.settings_dict["NAME"])
    source = sqlite3.connect(name, uri=name.startswith("file:"))
    target = sqlite3.connect(target_path)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()


# Attention: This endpoint return the whole data directory
class InstanceBackupView(APIView):
    """Download a ZIP archive of the complete instance data directory."""
    permission_classes = (IsInstanceAdmin,)

    def get(self, request):
        data_dir = os.path.realpath(settings.DATA_DIR)
        # The live database file is replaced by the consistent copy below. A db.sqlite3 in the data
        # directory that is not the configured database (e.g. left over after setting DATABASE_PATH)
        # is left out too, so it can never be restored in place of the real one.
        database_path = os.path.realpath(connection.settings_dict["NAME"])
        default_path = os.path.join(data_dir, BACKUP_DATABASE_NAME)
        skipped_paths = {path + suffix for path in (database_path, default_path) for suffix in SQLITE_SIDECAR_SUFFIXES}
        archive_file = tempfile.TemporaryFile()  # noqa: SIM115 - the response streams and closes the file
        with tempfile.TemporaryDirectory() as temp_dir, zipfile.ZipFile(archive_file, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            database_copy = os.path.join(temp_dir, BACKUP_DATABASE_NAME)
            copy_database(database_copy)
            archive.write(database_copy, BACKUP_DATABASE_NAME)
            # The cache holds throttle counters, which must not be restored from a backup.
            cache_path = os.path.join(data_dir, "cache")
            for root, directories, filenames in os.walk(data_dir, followlinks=False):
                directories[:] = [
                    name for name in directories
                    if not os.path.islink(os.path.join(root, name)) and os.path.join(root, name) != cache_path
                ]
                for filename in filenames:
                    source_path = os.path.join(root, filename)
                    if os.path.islink(source_path) or source_path in skipped_paths:
                        continue
                    archive.write(source_path, os.path.relpath(source_path, data_dir))

        archive_file.seek(0)
        response = FileResponse(archive_file, content_type="application/zip")
        # Date and time (server time, UTC by default) keep several backups apart and sorted.
        timestamp = timezone.localtime().strftime("%Y-%m-%d-%H%M%S")
        response["Content-Disposition"] = f'attachment; filename="openinvento-instance-backup-{timestamp}.zip"'
        return response


def _enabled_modules_error(code):
    return api_error(code, fields={"enabled_modules": field_error(code)})


def _module_details(module):
    """Name, description and extension points of a module for the module list in the instance settings."""
    return {
        "name": module.name,
        "label": module.manifest.name,
        "description": module.manifest.description,
        "uses": list(module.manifest.uses),
    }


class InstanceSettingsView(APIView):
    def get(self, request):
        return Response({
            **InstanceSettingsSerializer(InstanceSettings.get_solo()).data,
            "allow_signup": settings.ENABLE_SIGNUP and not settings.DISABLE_LOCAL_LOGIN,
            "enabled_modules": InstanceSettings.get_solo().enabled_modules,
            "available_modules": [
                _module_details(module)
                for module in get_available_modules()
            ],
        })

    def patch(self, request):
        if not is_instance_admin(request.user):
            raise instance_admin_required_error()
        instance_settings = InstanceSettings.get_solo()
        if "enabled_modules" in request.data:
            requested = request.data["enabled_modules"]
            if not isinstance(requested, list) or not all(isinstance(name, str) for name in requested):
                raise _enabled_modules_error(ApiError.INVALID_MODULE_LIST)
            available = {module.name for module in get_available_modules()}
            if len(requested) != len(set(requested)) or not set(requested).issubset(available):
                raise _enabled_modules_error(ApiError.MODULE_UNAVAILABLE)
            instance_settings.enabled_modules = requested
            instance_settings.save(update_fields=("enabled_modules",))
        serializer = InstanceSettingsSerializer(instance_settings, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response({
                **serializer.data,
                "allow_signup": settings.ENABLE_SIGNUP and not settings.DISABLE_LOCAL_LOGIN,
                "enabled_modules": instance_settings.enabled_modules,
                "available_modules": [
                    _module_details(module)
                    for module in get_available_modules()
                ],
            })
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def protected_media_view(request, path):
    """ Serve protected media files only to authenticated users who have access to the related inventory or article."""
    media_root = Path(settings.MEDIA_ROOT).resolve()
    file_path = (media_root / path).resolve()
    if media_root not in file_path.parents or not file_path.is_file():
        raise Http404("File not found")

    accessible_inventories = InventoryEntry.objects.filter(inventory__users=request.user)
    # Check if the file belongs to an accessible inventory entry, article attachment, or entry comment.
    if not accessible_inventories.filter(image=path).exists() and not ArticleAttachment.objects.filter(
        file=path, entry__in=accessible_inventories
    ).exists() and not EntryComment.objects.filter(
        photo=path, entry__in=accessible_inventories
    ).exists():
        raise Http404("File not found")

    attachment = ArticleAttachment.objects.filter(file=path, entry__in=accessible_inventories).first()
    filename = attachment.original_name if attachment else file_path.name
    response = FileResponse(file_path.open("rb"), as_attachment=attachment is not None, filename=filename)
    response["Content-Disposition"] = f'attachment; filename="{filename}"' if attachment else f'inline; filename="{filename}"'
    if settings.DEBUG:
        response["Cache-Control"] = "no-store"
    return response
