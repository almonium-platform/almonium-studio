from django.db import migrations, models


class Migration(migrations.Migration):
    """Nullable, so SQLite adds the column without rebuilding the table (migration 0066)."""

    dependencies = [("catalog", "0126_waiting_job_delivery")]

    operations = [
        migrations.AddField(
            model_name="edition",
            name="sample",
            field=models.BooleanField(editable=False, null=True),
        ),
    ]
