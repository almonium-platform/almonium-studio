"""Send every production under way its tick, and every waiting job that is due.

manage.py production_clock            every thirty seconds, for ever: the `clock` container
./plan-manage production_clock --once  one round now

The ticks are productions/clock.py; the waiting jobs are jobs/waiting.py. Each round first
closes the small jobs of a text whose worker stopped (jobs/janitor.py). Between two
rounds it asks every worker what it is doing, and each queue how many jobs wait in it, and
writes that down for the dashboard (jobs/servers.py, jobs/queues.py).
"""

import logging
import time

from django.core.management.base import BaseCommand
from django.db import connections

from almonium_studio.dictionary import classification
from almonium_studio.dictionary.tasks import advance_classifications
from almonium_studio.extras.tasks import queue_cover_maintenance
from almonium_studio.jobs.janitor import close_text_jobs_left_behind, restart_readings_left_behind
from almonium_studio.jobs.queues import look_at_queues
from almonium_studio.jobs.servers import LOOK_EVERY_SECONDS, look
from almonium_studio.jobs.waiting import send_due
from almonium_studio.productions.clock import send_ticks
from almonium_studio.productions.production import TICK_SECONDS

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Every thirty seconds, send every production under way a tick and every waiting "
        "job that is due (the clock)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Send one round and stop.")

    def handle(self, *args, **options):
        if options["once"]:
            self.stdout.write(
                f"Sent {send_due()} waiting job(s) and a tick to {send_ticks()} production(s)."
            )
            return
        told = None
        next_covers = 0
        next_classification = 0
        while True:
            # one failing does not cost the others their round
            self._sent("its look for jobs left behind", close_text_jobs_left_behind)
            self._sent("its look for readings left behind", restart_readings_left_behind)
            if time.monotonic() >= next_covers:
                self._sent("the cover searches and museum updates", queue_cover_maintenance)
                next_covers = time.monotonic() + 6 * 3600
            if classification.enabled() and time.monotonic() >= next_classification:
                self._sent(
                    "the dictionary classifications",
                    lambda: advance_classifications.apply_async(expires=120),
                )
                next_classification = time.monotonic() + 120
            waited = self._sent("the waiting jobs", send_due)
            if waited:
                self.stdout.write(f"Sent {waited} waiting job(s).")
            ticked = self._sent("its ticks", send_ticks)
            if ticked is not None and ticked != told:
                self.stdout.write(f"Ticking {ticked} production(s) every {TICK_SECONDS}s.")
                told = ticked
            self._look_until(time.monotonic() + TICK_SECONDS)

    def _look_until(self, end: float) -> None:
        """Spend the time to the next round asking the workers what they are doing."""

        while True:
            # asking takes the seconds the workers are given to answer
            self._sent("its question to the workers", look)
            self._sent("its look at the queues", look_at_queues)
            rest = end - time.monotonic()
            if rest <= LOOK_EVERY_SECONDS:
                time.sleep(max(0.0, rest))
                return
            time.sleep(LOOK_EVERY_SECONDS)

    def _sent(self, what, send):
        try:
            return send()
        except Exception:
            # the database or the queue was away; the next round asks again, on a
            # connection of its own
            logger.exception("The production clock could not send %s", what)
            connections.close_all()
            return None
