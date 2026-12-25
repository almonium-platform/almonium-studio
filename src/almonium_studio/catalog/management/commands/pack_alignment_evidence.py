"""Compact sentence alignment evidence after all app slots support packs."""

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.alignment.alignment_evidence import pack_pending, unpack


class Command(BaseCommand):
    help = "Compact sentence alignment evidence, or restore inline payloads with --unpack."

    def add_arguments(self, parser):
        parser.add_argument("--work", help="Limit the operation to one work slug.")
        parser.add_argument(
            "--budget", type=float, default=0, help="Stop packing after this many seconds."
        )
        parser.add_argument(
            "--unpack", action="store_true", help="Restore full payloads to artifact rows."
        )

    def handle(self, *args, **options):
        work = options["work"]
        budget = options["budget"]
        if budget < 0 or (budget and options["unpack"]):
            raise CommandError("--budget must be nonnegative and can only be used when packing.")
        if options["unpack"]:
            self.stdout.write(f"Restored {unpack(work_slug=work)} alignment artifacts.")
            return
        counts = pack_pending(work_slug=work, budget_seconds=budget)
        self.stdout.write(
            f"Packed {counts.artifacts} alignment artifacts into {counts.packs} packs "
            f"using {counts.compressed_bytes:,} compressed bytes."
        )
