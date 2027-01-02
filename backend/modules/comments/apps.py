from django.apps import AppConfig


class CommentsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "modules.comments"
    label = "comments"
    verbose_name = "Comments"
    url_prefix = "comments/"
