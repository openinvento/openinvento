from django.urls import path

from .views import (
    PublicContactView,
    PublicPageSettingsView,
    PublicPageView,
    PublicPhotoView,
)

urlpatterns = [
    path("entries/<uuid:entry_uuid>/", PublicPageSettingsView.as_view(), name="publicpage-settings"),
    # Public: the inventory and entry identifiers of the scan URL /i/<inventory>/<identifier>.
    path("scan/<str:inventory>/<str:identifier>/", PublicPageView.as_view(), name="publicpage-view"),
    path("scan/<str:inventory>/<str:identifier>/photo/", PublicPhotoView.as_view(), name="publicpage-photo"),
    path("scan/<str:inventory>/<str:identifier>/contact/", PublicContactView.as_view(), name="publicpage-contact"),
    # Public: the label code of the scan URL /i/<code>. Its own prefix, since scan/<code>/photo/ would also
    # match scan/<inventory>/<identifier>/ for an entry with the identifier "photo".
    path("label/<str:code>/", PublicPageView.as_view(), name="publicpage-label-view"),
    path("label/<str:code>/photo/", PublicPhotoView.as_view(), name="publicpage-label-photo"),
    path("label/<str:code>/contact/", PublicContactView.as_view(), name="publicpage-label-contact"),
]
