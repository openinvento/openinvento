from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("server_label_printers", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="labelprinter",
            name="verify_ssl",
            field=models.BooleanField(default=True),
        ),
    ]
