from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("ai_assistant", "0002_enable_by_default"),
        ("third_party_providers", "0006_alter_thirdpartyprovider_provider"),
    ]

    operations = [
        migrations.AddField(
            model_name="aiassistantsettings",
            name="quick_creation_enabled",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="aiassistantsettings",
            name="quick_creation_provider",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="selected_for_ai_quick_creation",
                to="third_party_providers.thirdpartyprovider",
            ),
        ),
    ]
