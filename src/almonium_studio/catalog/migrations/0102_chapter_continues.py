"""Record which stored chapters are only the further pieces of one the import cut by size.

Until now this was worked out while answering, from the mark a cut leaves on the blocks and
from the missing title, which joined two chapters of the author's when both were cut and
neither had a title (*Der Prozess*, chapters 7 and 8). A cut is made inside one file of the
book, so the fill asks that the two pieces share one.
"""

from django.db import migrations, models


def _files(rows) -> set[str]:
    return {(ref or "").split("#")[0] for kind, ref in rows if kind != "image"}


def fill(apps, schema_editor) -> None:
    Chapter = apps.get_model("catalog", "Chapter")
    ContentBlock = apps.get_model("catalog", "ContentBlock")
    marked = ContentBlock.objects.filter(attributes__cut="size").order_by()
    cut = set(marked.values_list("chapter_id", flat=True).distinct())
    editions = list(marked.values_list("edition_id", flat=True).distinct())
    continues = []
    for edition_id in editions:
        before = None  # the files of the cut chapter before this one
        for chapter in Chapter.objects.filter(edition_id=edition_id).order_by("sequence"):
            if chapter.pk not in cut:
                before = None
                continue
            files = _files(
                ContentBlock.objects.filter(chapter_id=chapter.pk)
                .order_by()
                .values_list("block_type", "source_ref")
                .distinct()
            )
            if before is not None and not chapter.title.strip() and files & before:
                continues.append(chapter.pk)
            before = files
    Chapter.objects.filter(pk__in=continues).update(continues=True)


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0101_workers_seen"),
    ]

    operations = [
        migrations.AddField(
            model_name="chapter",
            name="continues",
            field=models.BooleanField(db_default=False, default=False),
        ),
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
