
from django.urls import include, path, re_path

from account_auth import urls as auth_urls
from inventory import urls as inventory_api_urls
from modules.registry import get_available_modules
from third_party_providers import urls as third_party_provider_urls

from .views import (
    InstanceBackupView,
    InstanceSettingsView,
    VersionCheckView,
    health_view,
    modules_view,
    protected_media_view,
)

urlpatterns = [
    path("api/health", health_view, name="health"),
    path("api/modules/", modules_view, name="modules"),
    path("api/instance-settings/backup/", InstanceBackupView.as_view(), name="instance-backup"),
    path("api/instance-settings/version-check/", VersionCheckView.as_view(), name="version-check"),
    path("api/instance-settings/", InstanceSettingsView.as_view(), name="instance-settings"),
    # Deactivate the admin panel for security reasons, maybe activate it later (optionally!)
    #path('admin/', admin.site.urls),
    
    path("api/", include(inventory_api_urls)),
    path("api/", include(third_party_provider_urls)),
    path("api/", include(auth_urls)),
]

for module in get_available_modules():
    if module.urlpatterns is not None:
        urlpatterns.append(
            path(
                f"api/{module.url_prefix}",
                include(module.urlconf),
            )
        )

urlpatterns += [
    re_path(r'^media/(?P<path>.*)$', protected_media_view, name='media'),
]

# Errors outside DRF answer in the API error format below /api/ (see api_errors.py).
handler404 = 'openinvento.api_errors.handler404'
handler500 = 'openinvento.api_errors.handler500'
