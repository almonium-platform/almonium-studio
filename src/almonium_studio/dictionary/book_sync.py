"""Give a published edition priority on existing dictionary writers."""

from django.db import transaction
from django.utils import timezone

from almonium_studio.catalog.models import BookDictionaryRun, LexiconWriter, PlanAccountPause
from almonium_studio.dictionary import lexicon_writers
from almonium_studio.dictionary.book_examples import open_editions
from almonium_studio.spending.estimates import unavailable
from almonium_studio.spending.plan_pause import archived_accounts


def pending(writer):
    return writer.book_runs.filter(finished_at=None).order_by("id").first()


def assignments(language, *, lock=False):
    writers = LexiconWriter.objects.filter(
        language=language, word_list__in=("books", "names", "booknames")
    ).order_by("id")
    if lock:
        writers = writers.select_for_update(no_key=True)
    by_list = {w.word_list: w for w in writers}
    # The same ordinary vocabulary rules as the nightly scan. A names writer can handle
    # both name lists with the same prompt. Never route around an owner's pause.
    words = by_list.get("books") if language in lexicon_writers.BOOK_WORD_LANGUAGES else None
    names = by_list.get("booknames") or by_list.get("names") or words
    archived = archived_accounts()
    paused = set(PlanAccountPause.objects.values_list("provider", "account"))
    rows = []
    for writer in dict.fromkeys([words, names]):
        if writer is None:
            continue
        hold = lexicon_writers.account_hold(writer.account, paused, archived)
        label = "Words and names" if words == names else "Words" if writer == words else "Names"
        blocked = ""
        if hold in ("account archived", "gateway unavailable"):
            blocked = hold.capitalize()
        elif not writer.running and writer.last_line != "done":
            blocked = "Writer off"
        rows.append(
            dict(
                writer=writer,
                label=label,
                words=writer == words,
                names=writer == names,
                blocked=blocked,
                held=hold == "account paused",
            )
        )
    return rows


def panel(edition):
    if (
        edition.language not in lexicon_writers.LANGUAGES
        or not open_editions().filter(pk=edition.pk).exists()
    ):
        return None
    rows = assignments(edition.language)
    for row in rows:
        row["run"] = row["writer"].book_runs.filter(edition=edition).order_by("-id").first()
    return {
        "rows": rows,
        "supported_words": edition.language in lexicon_writers.BOOK_WORD_LANGUAGES,
        "has_words": any(r["words"] for r in rows),
        "pending": any(r["run"] and not r["run"].finished_at for r in rows),
        "available": any(not r["blocked"] for r in rows),
        "price": unavailable("the host checks which headwords are missing before making any calls"),
    }


@transaction.atomic
def request_sync(edition, by):
    rows = assignments(edition.language, lock=True)
    if (
        edition.language not in lexicon_writers.LANGUAGES
        or not open_editions().filter(pk=edition.pk, language=edition.language).exists()
    ):
        return 0
    if BookDictionaryRun.objects.filter(edition=edition, finished_at=None).exists():
        return 0
    count = 0
    for row in rows:
        if row["blocked"]:
            continue
        writer = row["writer"]
        previous = pending(writer)
        BookDictionaryRun.objects.create(
            writer=writer,
            edition=edition,
            requested_by=by[:150],
            words=row["words"],
            names=row["names"],
            resume_list=previous.resume_list if previous else writer.running,
        )
        if not writer.running:
            lexicon_writers.set_running(writer, True, by=by)
        count += 1
    return count


@transaction.atomic
def finish(run, summary):
    """A finished writer stops again. An interrupted regular list continues from its files."""
    writer = LexiconWriter.objects.select_for_update(no_key=True).get(pk=run.writer_id)
    if pending(writer) != run:
        return
    run.finished_at = timezone.now()
    run.summary = summary
    run.save(update_fields=["finished_at", "summary", "updated_at"])
    if not run.resume_list and not pending(writer):
        writer.running = False
        writer.last_line = "done"
        writer.save(update_fields=["running", "last_line", "updated_at"])
