"""Send every production under way its tick (productions/clock.py).

manage.py production_clock            every thirty seconds, for ever: the `clock` container
./plan-manage production_clock --once  one round now
"""

import logging
import time

from django.core.management.base import BaseCommand
from django.db import connections

from almonium_studio.productions.clock import send_ticks
from almonium_studio.productions.production import TICK_SECONDS

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Send every production under way a tick, every thirty seconds (the clock)."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Send one round and stop.")

    def handle(self, *args, **options):
        if options["once"]:
            self.stdout.write(f"Sent a tick to {send_ticks()} production(s).")
            return
        told = None
        while True:
            try:
                sent = send_ticks()
            except Exception:
                # the database or the queue was away; the next round asks again, on a
                # connection of its own
                logger.exception("The production clock could not send its ticks")
                connections.close_all()
            else:
                if sent != told:
                    self.stdout.write(f"Ticking {sent} production(s) every {TICK_SECONDS}s.")
                    told = sent
            time.sleep(TICK_SECONDS)
