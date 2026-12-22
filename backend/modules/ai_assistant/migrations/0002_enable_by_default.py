from django.db import migrations


def enable_module(apps, schema_editor):
    InstanceSettings = apps.get_model("account_auth", "InstanceSettings")
    instance_settings = InstanceSettings.objects.filter(pk=1).first()
    if instance_settings:
        modules = list(instance_settings.enabled_modules or [])
        if "ai_assistant" not in modules:
            modules.append("ai_assistant")
            instance_settings.enabled_modules = modules
            instance_settings.save(update_fields=("enabled_modules",))


class Migration(migrations.Migration):
    dependencies = [
        ("account_auth", "0013_instance_qr_codes_include_url"),
        ("ai_assistant", "0001_initial"),
    ]
    operations = [migrations.RunPython(enable_module, migrations.RunPython.noop)]
