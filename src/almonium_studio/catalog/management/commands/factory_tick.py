from django.core.management.base import BaseCommand
from django.utils import timezone

from almonium_studio.catalog import book_gap_rechecks, book_senses, translation_cefr
from almonium_studio.catalog.factory import tick
from almonium_studio.catalog.outside_calls import recover_due
from almonium_studio.catalog.production import check_translations
from almonium_studio.catalog.tasks import recheck_book_gaps


class Command(BaseCommand):
    help = (
        "One pass of the factory: report every book under way to Almonium, then start the "
        "next wanted book if the plans have room (the host's timer runs this every 15 minutes)."
    )

    def handle(self, *args, **options):
        recover_due()
        book_senses.recover_due()
        translation_cefr.dispatch_due()
        check_translations()
        if book_gap_rechecks.due(timezone.now()).exists():
            recheck_book_gaps.delay()
        result = tick()
        self.stdout.write(
            f"reported {result.get('reported', 0)}, under way {result.get('under_way', 0)}, "
            f"started {result['started'] or 'nothing'}: {result['reason']}"
        )
