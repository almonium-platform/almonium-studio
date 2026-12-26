import json

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog import book_worth
from almonium_studio.catalog.models import Work


class Command(BaseCommand):
    help = (
        "Why each public book is on the shelf: list the books with their figures as JSON, or "
        "load reasons, scores and the no-more-spending mark from a JSON file."
    )

    def add_arguments(self, parser):
        commands = parser.add_subparsers(dest="action", required=True)
        commands.add_parser("list")
        load = commands.add_parser("load")
        load.add_argument("file", help="A JSON list of {slug, score, second, tags, note, hold}")

    def handle(self, *args, **options):
        if options["action"] == "list":
            self.stdout.write(
                json.dumps(
                    [
                        {
                            "slug": row["work"].slug,
                            "title": row["work"].title,
                            "author": row["work"].author,
                            "language": row["original"].language,
                            "year": row["work"].publication_year,
                            "words": row["words"],
                            "levels": row["levels"],
                            "unconfirmed": row["unconfirmed"],
                            "translations": row["translations"],
                            "spent": str(row["spent"]),
                            "published": row["published"],
                            "score": row["work"].shelf_score,
                            "second": row["work"].shelf_second_score,
                            "tags": row["work"].shelf_tags,
                            "note": row["work"].shelf_note,
                            "hold": row["work"].no_spending,
                        }
                        for row in book_worth.rows()
                    ],
                    ensure_ascii=False,
                    indent=1,
                )
            )
            return
        with open(options["file"], encoding="utf-8") as handle:
            marks = json.load(handle)
        works = {
            work.slug: work
            for work in Work.objects.filter(
                visibility=Work.Visibility.PUBLIC, slug__in=[row["slug"] for row in marks]
            )
        }
        missing = [row["slug"] for row in marks if row["slug"] not in works]
        if missing:
            raise CommandError(f"No public book is called {', '.join(missing)}. Nothing written.")
        for row in marks:
            try:
                book_worth.mark(
                    works[row["slug"]],
                    tags=row.get("tags"),
                    score=row.get("score"),
                    second_score=row.get("second"),
                    note=row.get("note"),
                    no_spending=row.get("hold"),
                )
            except ValueError as error:
                raise CommandError(f"{row['slug']}: {error}") from error
        self.stdout.write(f"{len(marks)} books marked.")
