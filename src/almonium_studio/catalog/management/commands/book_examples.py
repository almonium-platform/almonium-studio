"""Book sentences as dictionary examples: choose candidates, ask which meaning, list gaps."""

import csv
import sys
from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count

from almonium_studio.ai.seats import parse_seat
from almonium_studio.catalog.models import (
    BookExample,
    ExampleAsk,
    ExampleBuild,
    ExampleCandidate,
    ExampleWord,
)
from almonium_studio.dictionary import book_examples
from almonium_studio.languages import normalize_language_code
from almonium_studio.processing.example_sentences import RULES


class Command(BaseCommand):
    help = (
        "With no option, says where the examples stand. --build chooses the candidate "
        "sentences of published public editions (free rules, no model call; an edition whose "
        "text did not change is skipped). --tag asks a model which meaning of the entry each "
        "shortlisted sentence shows, through the plan workers' queue: this is the step that "
        "costs. --missing prints the meanings the books use and the entries lack, as a list "
        "to read. See docs/BOOK_EXAMPLES.md."
    )

    def add_arguments(self, parser):
        parser.add_argument("--build", action="store_true")
        parser.add_argument("--tag", action="store_true")
        parser.add_argument("--missing", action="store_true")
        parser.add_argument("--language", default="", help="en, de, ...")
        parser.add_argument("--only", default="", help="--build: comma-separated edition slugs")
        parser.add_argument("--force", action="store_true", help="--build: choose again")
        parser.add_argument(
            "--words", type=int, default=200, help="--tag: how many word rounds to ask at most"
        )
        parser.add_argument(
            "--wait", type=int, default=1800, help="--tag: seconds to wait for a group's answer"
        )
        parser.add_argument(
            "--seat",
            default=book_examples.SEAT,
            help="--tag: who is asked, as provider:model:effort (default %(default)s)",
        )

    def handle(
        self, *args, build, tag, missing, language, only, force, words, wait, seat, **options
    ):
        if language:
            try:
                language = normalize_language_code(language)
            except ValueError as error:
                raise CommandError(str(error)) from error
            if language not in RULES:
                raise CommandError(f"No example rules for {language}: {', '.join(RULES)}.")
        if sum((build, tag, missing)) > 1:
            raise CommandError("One of --build, --tag and --missing at a time.")
        if build:
            return self._build(language, only, force)
        if tag or missing:
            if not language:
                raise CommandError("Name the language: --language en.")
            return self._tag(language, words, wait, seat) if tag else self._missing(language)
        return self._status()

    def _build(self, language, only, force):
        if slugs := [slug.strip() for slug in only.split(",") if slug.strip()]:
            editions = list(book_examples.open_editions().filter(slug__in=slugs))
            if absent := sorted(set(slugs) - {edition.slug for edition in editions}):
                raise CommandError(f"Not a published public edition: {', '.join(absent)}.")
        elif force:
            editions = [
                edition
                for edition in book_examples.open_editions().order_by("slug")
                if book_examples.language_of(edition) in ([language] if language else RULES)
            ]
        else:
            editions = book_examples.unbuilt(language or None)
        # one language at a time, so the process holds one language model
        editions.sort(key=lambda edition: (book_examples.language_of(edition) or "", edition.slug))
        known = {}
        for number, edition in enumerate(editions, 1):
            kept = book_examples.build(edition, force=force, known=known)
            self.stdout.write(f"{number}/{len(editions)} {edition.slug}: {kept} sentences")

    def _tag(self, language, words, wait, seat):
        try:
            parse_seat(seat)
        except ValueError as error:
            raise CommandError(str(error)) from error
        total = {"words": 0, "asked": 0, "placed": 0, "closed": 0, "unanswered": 0}
        while total["words"] < words:
            try:
                told = book_examples.tag(
                    language,
                    limit=min(200, words - total["words"]),
                    wait=wait,
                    report=self.stdout.write,
                    seat=seat,
                )
            except book_examples.Held as held:
                self.stdout.write(self.style.WARNING(f"Stopped, nothing lost: {held}"))
                break
            for name, count in told.items():
                total[name] += count
            # nothing answered and nothing closed: asking again would only repeat it
            if not told["words"] and not told["closed"]:
                break
        self.stdout.write(
            f"{total['words']} word rounds, {total['asked']} sentences asked about, "
            f"{total['placed']} placed under a meaning; {total['closed']} words closed "
            f"without a question, {total['unanswered']} left unanswered."
        )

    def _missing(self, language):
        rows = book_examples.missing_meanings(language)
        writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
        writer.writerow(["word", "meaning", "books", "sentences", "example"])
        for row in rows:
            writer.writerow(
                [row["word"], row["meaning"], row["books"], row["sentences"], row["example"]]
            )

    def _status(self):
        built = dict(ExampleBuild.objects.values_list("edition__language").annotate(n=Count("pk")))
        waiting = Counter(book_examples.language_of(edition) for edition in book_examples.unbuilt())
        under_way = dict(
            ExampleAsk.objects.filter(status=ExampleAsk.Status.PENDING)
            .values_list("language")
            .annotate(n=Count("pk"))
        )
        for language in RULES:
            names = [code for code in built if _same(code, language)]
            words = ExampleWord.objects.filter(language=language)
            placed = BookExample.objects.filter(
                language=language, verdict=BookExample.Verdict.PLACED
            )
            self.stdout.write(
                f"{language}: {sum(built[code] for code in names)} editions chosen from, "
                f"{waiting[language]} waiting; "
                f"{ExampleCandidate.objects.filter(language=language).count()} candidate "
                f"sentences; {words.count()} words, {words.filter(done=False).count()} still "
                f"open; {placed.count()} sentences placed under "
                f"{placed.values('sense_key').distinct().count()} meanings; "
                f"{under_way.get(language, 0)} calls under way."
            )


def _same(code, language):
    try:
        return normalize_language_code(code) == language
    except ValueError:
        return False
