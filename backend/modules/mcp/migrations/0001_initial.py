from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ("account_auth", "0013_instance_qr_codes_include_url"),
        ("inventory", "0022_category_prefix"),
    ]
    operations = [
        migrations.CreateModel(
            name="MCPSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("enabled", models.BooleanField(default=False)),
                ("inventory", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="mcp_settings", to="inventory.inventory")),
            ],
        ),
    ]
