"""Run on the host every minute: make the entry writers match the Operations page.

./plan-manage lexicon_writers --reconcile

A deployed processor's host has no Django. Its own program asks this command, in the web
container, what the page wants (``--desired``: JSON on standard output) and tells it what it
found (``--report``: JSON on standard input). The same for the publish passes to the backends:
``--publishes-wanted`` prints the ones asked for on the page, ``--publish-report`` reads how one
went and prints the id of its row. ``--list-grew de books`` switches a writer that had finished
that list on again.
"""

import json
import sys

from django.core.management.base import BaseCommand

from almonium_studio.dictionary.lexicon_writers import (
    desired,
    list_grew,
    publishes_wanted,
    reconcile,
    record,
    record_publish,
)


class Command(BaseCommand):
    help = "Start the entry writers switched on on the Operations page and stop the others."
    # the system checks load every view and with them spaCy: 20 seconds and 1.2 GB on each
    # pass, for a command that reads one table
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--reconcile", action="store_true", help="Act on the host.")
        parser.add_argument("--desired", action="store_true", help="Print what the page wants.")
        parser.add_argument("--report", action="store_true", help="Read what the host found.")
        parser.add_argument("--publishes-wanted", action="store_true", help="Print queued passes.")
        parser.add_argument("--publish-report", action="store_true", help="Read how a pass went.")
        parser.add_argument("--list-grew", nargs=2, metavar=("LANGUAGE", "LIST"))

    def handle(self, *args, **options):
        if options["desired"]:
            self.stdout.write(json.dumps(desired()))
            return
        if options["list_grew"]:
            self.stdout.write(f"{list_grew(*options['list_grew'])} writers switched on again")
            return
        if options["report"]:
            self.stdout.write(f"{record(json.loads(sys.stdin.read()))} writers recorded")
            return
        if options["publishes_wanted"]:
            self.stdout.write(json.dumps(publishes_wanted()))
            return
        if options["publish_report"]:
            self.stdout.write(str(record_publish(json.loads(sys.stdin.read()))))
            return
        if not options["reconcile"]:
            self.stdout.write("Nothing done; pass --reconcile on the host that writes the entries.")
            return
        for line in reconcile():
            self.stdout.write(line)
