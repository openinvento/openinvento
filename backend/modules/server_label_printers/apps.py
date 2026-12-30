from django.apps import AppConfig


class ServerLabelPrintersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "modules.server_label_printers"
    label = "server_label_printers"
    verbose_name = "Server-side label printers"
    url_prefix = "server-label-printers/"
