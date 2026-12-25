"""Delete stored results nothing shows or reuses (storage/artifact_pruning.py)."""

from django.core.management.base import BaseCommand
from django.db import connection

from almonium_studio.alignment.alignment_evidence import prune_packs
from almonium_studio.storage import artifact_pruning


class Command(BaseCommand):
    help = (
        "Delete edition artifacts that no reader, staff page, pipeline step or paid-answer "
        "cache reads again: old alignment versions, alignments of changed paragraphs, "
        "replaced projections. Prints what goes by reason; --dry-run deletes nothing, "
        "--vacuum gives the space back to the disk afterwards (locks the table meanwhile)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--vacuum", action="store_true")

    def handle(self, *args, dry_run=False, vacuum=False, **options):
        result = artifact_pruning.plan()
        total_rows = total_bytes = 0
        for reason, (rows, size) in artifact_pruning.sizes(result).items():
            total_rows += rows
            total_bytes += size
            self.stdout.write(f"{rows:>9} rows {size / 10**6:>8.1f} MB  {reason}")
        self.stdout.write(f"{total_rows:>9} rows {total_bytes / 10**6:>8.1f} MB  in all")
        if dry_run:
            return
        deleted = artifact_pruning.prune(result)
        self.stdout.write(f"Deleted {deleted} rows.")
        if compacted := prune_packs():
            self.stdout.write(f"Removed retired evidence from {compacted} alignment packs.")
        if vacuum and connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("VACUUM FULL ANALYZE catalog_editionartifact")
            self.stdout.write("Vacuumed catalog_editionartifact.")
