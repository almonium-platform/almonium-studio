"""Send every production under way its tick, and every waiting job that is due.

manage.py production_clock            every thirty seconds, for ever: the `clock` container
./plan-manage production_clock --once  one round now

The ticks are productions/clock.py; the waiting jobs are jobs/waiting.py.
"""

import logging
import time

from django.core.management.base import BaseCommand
from django.db import connections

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
        while True:
            # one failing does not cost the other its round
            waited = self._sent("the waiting jobs", send_due)
            if waited:
                self.stdout.write(f"Sent {waited} waiting job(s).")
            ticked = self._sent("its ticks", send_ticks)
            if ticked is not None and ticked != told:
                self.stdout.write(f"Ticking {ticked} production(s) every {TICK_SECONDS}s.")
                told = ticked
            time.sleep(TICK_SECONDS)

    def _sent(self, what, send):
        try:
            return send()
        except Exception:
            # the database or the queue was away; the next round asks again, on a
            # connection of its own
            logger.exception("The production clock could not send %s", what)
            connections.close_all()
            return None
