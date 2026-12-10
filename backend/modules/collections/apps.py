from django.apps import AppConfig


class CollectionsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "modules.collections"
    label = "collections"
    verbose_name = "Collections"
    url_prefix = "collections/"
