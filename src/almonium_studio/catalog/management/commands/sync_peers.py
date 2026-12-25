"""Keep the published library in step with the peers in SYNC_PEERS (publishing/sync.py).

./plan-manage sync_peers --dry-run       what one pass would do, moving nothing
./plan-manage sync_peers                 one pass over every peer
manage.py sync_peers --every 900         a deployed environment's loop
"""

import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand

from almonium_studio.publishing.sync import fingerprints, library, sync_all, sync_with

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Keep the published library in step with this environment's peers (SYNC_PEERS)."

    def add_arguments(self, parser):
        parser.add_argument("--peer", default="", help="One peer instead of every SYNC_PEERS.")
        parser.add_argument(
            "--dry-run", action="store_true", help="Say what a pass would do; move nothing."
        )
        parser.add_argument(
            "--every", type=int, default=0, help="Run a pass every this many seconds, forever."
        )
        parser.add_argument(
            "--budget",
            type=float,
            default=240,
            help="Seconds a pass may spend fingerprinting changed editions before comparing.",
        )

    def handle(self, *args, **options):
        if not settings.SYNC_PEERS and not options["peer"]:
            self.stdout.write("No peers (SYNC_PEERS is empty); only ready editions are published.")
        while True:
            self._pass(options)
            if not options["peer"] and not options["dry_run"]:
                from almonium_studio.alignment.reader_alignment import refresh_published

                try:
                    # Most of the wait until the next pass: at twenty seconds a pass, the 316
                    # records one day of edits left behind would have taken four hours.
                    refreshed = refresh_published(budget_seconds=600)
                except Exception:
                    logger.exception("Reader alignment refresh failed.")
                else:
                    if refreshed:
                        self.stdout.write(f"Refreshed reader alignments for {refreshed} pairs.")
            if not options["every"]:
                return
            time.sleep(options["every"])

    def _pass(self, options):
        if not options["peer"] and not settings.SYNC_PEERS:
            if not options["dry_run"]:
                from almonium_studio.publishing.release_state import (
                    publish_ready_automatically,
                    resplit_unsplit,
                )

                published = publish_ready_automatically()
                self.stdout.write(f"Published {len(published)} ready edition(s) here.")
                if resplit := resplit_unsplit():
                    self.stdout.write(f"Queued the lost re-split of {', '.join(resplit)}.")
            # an environment without peers is still one: the laptop reads its fingerprints
            # from the listing, which offers only those already computed. Without this the
            # books pushed here were never fingerprinted and the laptop waited on them for ever.
            fingerprints(library(), budget_seconds=options["budget"])
            return
        if options["peer"]:
            runs = [sync_with(options["peer"], dry_run=options["dry_run"])]
        else:
            runs = sync_all(budget_seconds=options["budget"], dry_run=options["dry_run"])
        for run in runs:
            counts = ", ".join(
                f"{key} {len(value)}"
                for key, value in sorted(run.summary.items())
                if isinstance(value, list)
            )
            self.stdout.write(
                f"{run.peer}: {run.status}{' (dry run)' if options['dry_run'] else ''}"
                f" · {counts or 'nothing to do'}" + (f" · {run.note}" if run.note else "")
            )
