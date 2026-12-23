from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ("account_auth", "0013_instance_qr_codes_include_url"),
        ("inventory", "0022_category_prefix"),
        ("third_party_providers", "0006_alter_thirdpartyprovider_provider"),
    ]
    operations = [
        migrations.CreateModel(
            name="AIAssistantSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("enabled", models.BooleanField(default=False)),
                ("inventory", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="ai_assistant_settings", to="inventory.inventory")),
                ("provider", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="selected_for_ai_assistant", to="third_party_providers.thirdpartyprovider")),
            ],
        ),
    ]
