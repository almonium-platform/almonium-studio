from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0102_chapter_continues"),
    ]

    operations = [
        migrations.AddField(
            model_name="work",
            name="shelf_tags",
            field=models.JSONField(blank=True, db_default=[], default=list),
        ),
        migrations.AddField(
            model_name="work",
            name="shelf_score",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="work",
            name="shelf_second_score",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="work",
            name="shelf_note",
            field=models.CharField(blank=True, db_default="", default="", max_length=300),
        ),
        migrations.AddField(
            model_name="work",
            name="no_spending",
            field=models.BooleanField(db_default=False, default=False),
        ),
    ]
