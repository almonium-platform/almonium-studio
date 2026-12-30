import logging

from django.core.management.base import BaseCommand
from django.utils import timezone

from almonium_studio.alignment.sentence_alignment_queue import restart_failed
from almonium_studio.dictionary import book_examples, book_gap_rechecks, book_senses
from almonium_studio.dictionary.tasks import recheck_book_gaps
from almonium_studio.extras import author_profiles, book_pitches, book_subjects, book_summaries
from almonium_studio.jobs import waiting
from almonium_studio.productions import book_queues, clock
from almonium_studio.productions.factory import tick
from almonium_studio.productions.production import check_translations
from almonium_studio.sources import doubts
from almonium_studio.spending.outside_calls import recover_due
from almonium_studio.spending.spend_guard import record_if_due
from almonium_studio.translations import metadata_translation, translation_cefr

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "One pass of the factory: report every book under way to Almonium, then start the "
        "next wanted book if the plans have room (the host's timer runs this every 15 minutes)."
    )

    def handle(self, *args, **options):
        from almonium_studio.extras.recovery import resume_publications
        from almonium_studio.jobs import outbox

        try:
            outbox.relay(waiting.ROUND)
        except Exception:
            logger.exception("Could not dispatch committed work")
        self._productions_standing_still()
        try:
            resume_publications()
        except Exception:
            logger.exception("Could not recover catalogue publications")
        recover_due()
        try:
            from almonium_studio.dictionary import formations

            formations.advance()
        except Exception:
            logger.exception("Could not advance word formation reviews")
        book_senses.recover_due()
        translation_cefr.dispatch_due()
        check_translations()
        if book_gap_rechecks.due(timezone.now()).exists():
            recheck_book_gaps.delay()
        result = tick()
        try:
            author_profiles.queue_if_enabled()
        except Exception:
            logger.exception("Could not queue the next author introduction")
        self.stdout.write(
            f"reported {result.get('reported', 0)}, under way {result.get('under_way', 0)}, "
            f"started {result['started'] or 'nothing'}: {result['reason']}"
        )
        # an import list whose day has come: a book that became free today goes to the shelf
        try:
            for name, books in book_queues.bring_in_due().items():
                self.stdout.write(f"brought in from the list {name}: {len(books)} book(s)")
        except Exception:
            logger.exception("An import list that was due could not be brought in")
        # chapter descriptions a translation's metadata run left out are asked for again; a
        # failure here must not cost the pass its books either
        try:
            if again := metadata_translation.retry_unanswered():
                self.stdout.write(
                    f"titles or chapter descriptions asked again for {len(again)} edition(s)"
                )
        except Exception:
            logger.exception("The retry of missing chapter descriptions failed")
        try:
            if slugs := book_summaries.dispatch_all_due():
                self.stdout.write(f"Book summary queued for {', '.join(slugs)}")
        except Exception:
            logger.exception("Could not queue a book summary")
        try:
            if slugs := book_pitches.dispatch_all_due():
                self.stdout.write(f"Book pitch queued for {', '.join(slugs)}")
        except Exception:
            logger.exception("Could not queue a book pitch")
        try:
            if slugs := book_subjects.dispatch_all_due():
                self.stdout.write(f"Book subjects queued for {', '.join(slugs)}")
        except Exception:
            logger.exception("Could not queue a book's subjects")
        # which meaning the new book sentences show (docs/BOOK_EXAMPLES.md); it only queues
        # and collects, and a failure here must not cost the pass its books
        try:
            if told := book_examples.tick():
                self.stdout.write(
                    "book examples: " + ", ".join(f"{name} {n}" for name, n in told.items())
                )
        except Exception:
            logger.exception("The book examples pass failed")
        # a check of a level or a translation that said the original itself is at fault
        try:
            if slugs := doubts.queue_due():
                self.stdout.write(f"doubted words looked at in {', '.join(slugs)}")
        except Exception:
            logger.exception("Could not look for words a check doubts")
        # an alignment whose job failed for a passing reason, or whose text changed under it
        try:
            if restarted := restart_failed():
                self.stdout.write(f"sentence alignment queued again for {len(restarted)} pair(s)")
        except Exception:
            logger.exception("Could not look for failed sentence alignments")
        # once a day, the ledger read for money paid twice; the books come first, so a
        # guard that cannot read the ledger costs the pass nothing
        try:
            if report := record_if_due():
                self.stdout.write(f"spend guard recorded as {report.id}")
        except Exception:
            logger.exception("The spend guard could not read the ledger")

    def _productions_standing_still(self):
        """Say so when the clock is not doing its work, and do it from here.

        The clock sends the productions' ticks and the waiting jobs that are due
        (``manage.py production_clock``). When it is down, this pass keeps both moving at
        its own pace and logs the error every time.
        """

        try:
            still = clock.standing_still()
            late = waiting.overdue()
            if not still and not late:
                return
            minutes = int(clock.STANDING_STILL.total_seconds() // 60)
            logger.error(
                "%d production(s) were not looked at for over %d minutes (%s) and %d waiting "
                "job(s) are overdue: the clock that sends them is down (manage.py "
                "production_clock), or no plans worker takes them. Sent both from the "
                "factory pass.",
                len(still),
                minutes,
                ", ".join(run.edition.slug for run in still) or "none",
                len(late),
            )
            waiting.send_due()
            clock.send_ticks()
        except Exception:
            logger.exception("Could not check whether the productions are being ticked")
