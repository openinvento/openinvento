from django.apps import AppConfig


class OpenInventoConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "openinvento"
    verbose_name = "OpenInvento"

    def ready(self):
        # Registers the system check for anonymous views in modules.
        from modules import checks  # noqa: F401
