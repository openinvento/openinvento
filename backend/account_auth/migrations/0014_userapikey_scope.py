from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("account_auth", "0013_instance_qr_codes_include_url"),
    ]

    operations = [
        # Existing keys get "write": that is what they can do today.
        migrations.AddField(
            model_name="userapikey",
            name="scope",
            field=models.CharField(
                choices=[("read", "Read"), ("write", "Write"), ("admin", "Admin")],
                default="write",
                max_length=10,
            ),
        ),
    ]
