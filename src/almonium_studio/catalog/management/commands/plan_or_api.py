from django.core.management.base import BaseCommand, CommandError

from almonium_studio.ai import switch


class Command(BaseCommand):
    help = (
        "Show or set the switch between a plan and the API (ai/switch.py). With no argument, "
        "every level and how its calls are paid. `plan_or_api everything api`, "
        "`plan_or_api group:dictionary plan`, `plan_or_api book_summary api`; `unset` "
        "instead of a position leaves the choice to the level above."
    )

    def add_arguments(self, parser):
        parser.add_argument("level", nargs="?", help="everything, group:<name> or a job's name")
        parser.add_argument("position", nargs="?", choices=[*switch.POSITIONS, "unset"])

    def handle(self, *args, **options):
        level, position = options["level"], options["position"]
        if level:
            if not position:
                raise CommandError("Say the position: plan, api or unset.")
            try:
                switch.set_position(level, None if position == "unset" else position)
            except ValueError as error:
                raise CommandError(str(error)) from error
        levels = switch.levels()
        own = levels["everything"]["own"]
        self.stdout.write(f"everything: {own or 'not set (each job on its plan)'}")
        for group in levels["groups"]:
            self.stdout.write(f"{group['scope']}: {group['own'] or 'not set'}")
            for job in group["jobs"]:
                said = f" (set here: {job['own']})" if job["own"] else ""
                self.stdout.write(f"  {job['scope']}: {job['goes']}{said}")
        for other in levels["others"]:
            self.stdout.write(f"{other['scope']}: {other['goes']} (a name the table does not hold)")
        for sentence in levels["missing"]:
            self.stdout.write(self.style.ERROR(sentence))
