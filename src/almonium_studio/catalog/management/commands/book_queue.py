from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.book_references import external_references
from almonium_studio.catalog.models import PreparedBookQueue
from almonium_studio.productions.book_queues import (
    BRING_IN_AT_ONCE,
    Goal,
    bring_in,
    members,
    prepare,
    set_day,
    shelf_progress,
)


class Command(BaseCommand):
    help = (
        "Prepare and inspect named book queues. Only bring-in starts anything: it fetches an "
        "import list's books for the shelf alone, with no levels or summaries. A list given a "
        "day with bring-in-from is brought in by itself on that day."
    )

    def add_arguments(self, parser):
        commands = parser.add_subparsers(dest="action", required=True)
        commands.add_parser("list")
        commands.add_parser("show").add_argument("name")
        prepare = commands.add_parser("prepare")
        prepare.add_argument("name")
        prepare.add_argument("--goal", choices=Goal.values, required=True)
        prepare.add_argument(
            "--reference", nargs="+", metavar="ID", help="Wikidata QIDs or gutenberg:NUMBER"
        )
        prepare.add_argument("--pick", nargs="+", metavar="EDITION", help="Ordered UUIDs or slugs")
        day = commands.add_parser(
            "bring-in-from",
            help="The day a list is brought in by itself, and not before; 'never' clears it.",
        )
        day.add_argument("name")
        day.add_argument("day", help="YYYY-MM-DD, or never")
        bring = commands.add_parser("bring-in")
        bring.add_argument("name")
        bring.add_argument(
            "--limit", type=int, default=BRING_IN_AT_ONCE, help="Downloads to start in this call"
        )

    def handle(self, *args, **options):
        if options["action"] == "list":
            for queue in PreparedBookQueue.objects.order_by("name"):
                self.stdout.write(
                    f"{queue.name} · {queue.get_goal_display()} · {queue.member_count}"
                )
            return
        name = options["name"].strip()
        if options["action"] == "prepare":
            try:
                books = external_references(" ".join(options["reference"] or []))
                picks = options["pick"] or ([] if books else None)
                queue = prepare(name, options["goal"], picks, books=books)
            except ValueError as error:
                raise CommandError(str(error)) from error
        else:
            try:
                queue = PreparedBookQueue.objects.get(name=name)
            except PreparedBookQueue.DoesNotExist as error:
                raise CommandError(f"No queue called {name!r}.") from error
        if options["action"] == "bring-in-from":
            try:
                set_day(queue, options["day"])
            except ValueError as error:
                raise CommandError(str(error)) from error
            self.stdout.write(
                f"{queue.name} is brought in by itself on {queue.bring_in_from}"
                if queue.bring_in_from
                else f"{queue.name} is brought in when somebody asks"
            )
            return
        if options["action"] == "bring-in":
            try:
                bring_in(queue, options["limit"])
            except ValueError as error:
                raise CommandError(str(error)) from error
            for ref, _, state in shelf_progress(queue):
                self.stdout.write(f"{state or 'Waiting'}  {ref.get('title') or ref['id']}")
            return
        self.stdout.write(f"{queue.name} · {queue.get_goal_display()} · {queue.member_count} books")
        for pk, e in members(queue):
            label = (
                f"{e.work.title} — {e.work.author} ({e.language}, {e.slug})" if e else "Unavailable"
            )
            self.stdout.write(f"{pk}  {label}")
        for ref in queue.book_references:
            self.stdout.write(f"{ref['kind']}:{ref['id']}  {ref.get('title', '')}")
