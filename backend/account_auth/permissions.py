"""Permissions for instance-wide functions (platform-conformance, Requirement 1)."""

from rest_framework import exceptions, permissions

INSTANCE_ADMIN_REQUIRED_CODE = "instance_admin_required"
INSTANCE_ADMIN_REQUIRED_DETAIL = "Administrator access is required."


def is_instance_admin(user):
    """Return True for an instance administrator.

    Only ``is_superuser`` counts. ``is_staff`` opens the Django admin portal and is kept in step with
    ``is_superuser`` when administrators are created or changed, but it never grants API access.
    """
    return bool(user is not None and getattr(user, "is_authenticated", False) and user.is_superuser)


def instance_admin_required_error():
    """The error for a signed-in user who is no instance administrator."""
    return exceptions.PermissionDenied(
        {"detail": INSTANCE_ADMIN_REQUIRED_DETAIL, "code": INSTANCE_ADMIN_REQUIRED_CODE},
    )


class IsInstanceAdmin(permissions.BasePermission):
    """Allow instance administrators only. Anonymous users get the normal authentication response."""

    def has_permission(self, request, view):
        user = request.user
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        if not is_instance_admin(user):
            raise instance_admin_required_error()
        return True
