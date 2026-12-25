from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0104_queue_seen"),
    ]

    operations = [
        migrations.AddField(
            model_name="readeralignmentpair",
            name="complete",
            field=models.BooleanField(db_default=True),
        ),
    ]
