"""URL patterns for the tests of the anonymous-view check (modules/checks.py)."""
from django.http import HttpResponse
from django.urls import include, path
from rest_framework.permissions import (
    AllowAny,
    BasePermission,
    IsAuthenticated,
    IsAuthenticatedOrReadOnly,
)
from rest_framework.views import APIView


class SignedInView(APIView):
    permission_classes = (IsAuthenticated,)


class OpenView(APIView):
    authentication_classes = ()
    permission_classes = (AllowAny,)


class ReadOnlyOpenView(APIView):
    permission_classes = (IsAuthenticatedOrReadOnly,)


class OwnPermission(BasePermission):
    pass


class LoginSubclass(IsAuthenticated):
    def has_permission(self, request, view):
        return True


class ChoosingView(SignedInView):
    def get_permissions(self):
        return [AllowAny()]


def plain_view(request):
    return HttpResponse("")


signed_in = [path("signed-in/", SignedInView.as_view())]
open_view = [path("nested/", include([path("open/", OpenView.as_view())]))]
read_only = [path("read-only/", ReadOnlyOpenView.as_view())]
plain = [path("plain/", plain_view)]
or_any = [path("or/", SignedInView.as_view(permission_classes=(IsAuthenticated | AllowAny,)))]
and_signed_in = [path("and/", SignedInView.as_view(permission_classes=(IsAuthenticated & AllowAny,)))]
negated = [path("not/", SignedInView.as_view(permission_classes=(~IsAuthenticated,)))]
own_permission = [path("own/", SignedInView.as_view(permission_classes=(OwnPermission,)))]
own_with_login = [path("own-login/", SignedInView.as_view(permission_classes=(IsAuthenticated, OwnPermission)))]
listed_with_allow_any = [path("both/", SignedInView.as_view(permission_classes=(IsAuthenticated, AllowAny)))]
no_authentication = [path("no-auth/", SignedInView.as_view(authentication_classes=()))]
login_subclass = [path("subclass/", SignedInView.as_view(permission_classes=(LoginSubclass,)))]
choosing = [path("choosing/", ChoosingView.as_view())]
choosing_in_as_view = [path("choosing-2/", SignedInView.as_view(get_permissions=lambda: [AllowAny()]))]
as_view_override = [path("override/", SignedInView.as_view(permission_classes=(AllowAny,)))]
