from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("third_party_providers", "0005_ollama_provider_configuration")]

    operations = [
        migrations.AlterField(
            model_name="thirdpartyprovider",
            name="provider",
            field=models.CharField(
                choices=[
                    ("gemini", "Google Gemini"),
                    ("openfoodfacts", "Open Food Facts"),
                    ("openlibrary", "Open Library"),
                    ("ollama", "Ollama"),
                ],
                max_length=40,
            ),
        ),
    ]
