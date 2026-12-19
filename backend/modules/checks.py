"""System check: only modules that list "public-page" in their module.json may have anonymous views.

An administrator decides whether to enable a module from what the instance settings show, and
"public-page" is shown as a warning there. So a module that serves pages or data to people who
aren't signed in has to say so, and this check makes sure it does.
"""

from django.core import checks
from django.urls import URLPattern, URLResolver, include
from rest_framework.permissions import (
    AND,
    OR,
    DjangoModelPermissions,
    DjangoModelPermissionsOrAnonReadOnly,
    DjangoObjectPermissions,
    IsAdminUser,
    IsAuthenticated,
    OperandHolder,
)
from rest_framework.views import APIView

# Permission classes that refuse anonymous requests. Anything else, also a module's own permission
# class or a subclass of these, may let them through as far as the check can tell, so a view lists
# one of these next to it.
_LOGIN_REQUIRED = (IsAuthenticated, IsAdminUser, DjangoModelPermissions, DjangoObjectPermissions)


def _walk(patterns, prefix=""):
    """Yield (route, view callback) for every URL pattern, also inside include()."""
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            yield from _walk(pattern.url_patterns, prefix + str(pattern.pattern))
        elif isinstance(pattern, URLPattern):
            yield prefix + str(pattern.pattern), pattern.callback


def _anonymous_permission(permission):
    """Return why a permission may let anonymous requests through, or None if it refuses them.

    Combinations (A | B, A & B) are followed. A negation (~A), or anything else the check doesn't
    know, may let them through.
    """
    if isinstance(permission, OperandHolder):
        first, second = _anonymous_permission(permission.op1_class), _anonymous_permission(permission.op2_class)
        if permission.operator_class is OR:
            return first or second
        if permission.operator_class is AND:
            return first and second and f"{first} & {second}"
    if isinstance(permission, type):
        # Checked first: it inherits from DjangoModelPermissions but lets anonymous requests read.
        if issubclass(permission, DjangoModelPermissionsOrAnonReadOnly):
            return permission.__name__
        # Only the built-in classes themselves: a subclass may override has_permission().
        if permission in _LOGIN_REQUIRED:
            return None
        return permission.__name__
    return f"{type(permission).__name__}, which the check can't follow"


def anonymous_reason(callback):
    """Return why a view can be opened without signing in, or None if it can't.

    DRF views are judged by their permission classes, as given to as_view() or set on the class;
    all of them must allow a request, so one that refuses anonymous requests is enough. Views that
    override get_permissions() and plain Django views can't be judged, so they count as anonymous.
    """
    view_class = getattr(callback, "cls", None)
    if view_class is None:
        return "is not a Django REST framework view, so the check can't tell whether it needs a login"
    initkwargs = getattr(callback, "initkwargs", None) or {}
    if view_class.get_permissions is not APIView.get_permissions or "get_permissions" in initkwargs:
        return "chooses its permissions in get_permissions(), which the check can't follow"
    if "permission_classes" in initkwargs:
        permissions = tuple(initkwargs["permission_classes"])
    else:
        permissions = tuple(getattr(view_class, "permission_classes", ()))
    if not permissions:
        return "has no permission classes"
    reasons = [_anonymous_permission(permission) for permission in permissions]
    if all(reasons):
        return f"has no permission that refuses anonymous requests ({', '.join(reasons)})"
    return None


def check_module(module):
    """Return the check errors for one module."""
    if module.urlpatterns is None or "public-page" in module.manifest.uses:
        return []
    patterns, _app_name, _namespace = include(module.urlconf)
    if not isinstance(patterns, (list, tuple)):
        patterns = getattr(patterns, "urlpatterns", [])
    errors = []
    for route, callback in _walk(patterns):
        reason = anonymous_reason(callback)
        if reason:
            errors.append(checks.Error(
                f"Module {module.name!r}: the view for /api/{module.url_prefix}{route} {reason}.",
                hint=(
                    f"Add one of {', '.join(cls.__name__ for cls in _LOGIN_REQUIRED)} to its permission_classes, "
                    'or add "public-page" to "uses" in the module\'s module.json.'
                ),
                obj=module.app_config,
                id="modules.E001",
            ))
    return errors


@checks.register(checks.Tags.security, checks.Tags.urls)
def check_anonymous_module_views(app_configs=None, **kwargs):
    from modules.registry import get_available_modules

    return [error for module in get_available_modules() for error in check_module(module)]
