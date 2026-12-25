"""The database notes every change to what an edition's fingerprint covers (EditionChange).

Every existing edition gets one note, so each stored fingerprint is computed once more: a
quarter of them were stale when this landed (4 December 2026).
"""

from django.db import migrations, models

from almonium_studio.publishing import change_notes


def install(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        change_notes.install(cursor, schema_editor.connection.vendor, change_notes.covered(apps))
    Edition = apps.get_model("catalog", "Edition")
    EditionChange = apps.get_model("catalog", "EditionChange")
    EditionChange.objects.bulk_create(
        [EditionChange(edition_id=edition_id) for edition_id in Edition.objects.values_list("id", flat=True)]
    )


def remove(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        change_notes.remove(cursor, schema_editor.connection.vendor, change_notes.covered(apps))


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0065_cover_decisions"),
    ]

    operations = [
        migrations.CreateModel(
            name="EditionChange",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("edition_id", models.UUIDField(db_index=True)),
            ],
        ),
        migrations.RunPython(install, remove),
    ]
