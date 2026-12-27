"""Staff actions on the dictionary's entry writers and its publishing."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from almonium_studio.ai.models import current


@staff_member_required
@require_POST
def lexicon_writer_view(request: HttpRequest) -> HttpResponse:
    """Add an entry writer, start or pause one, or remove it; the host acts within a minute."""

    from almonium_studio.catalog.models import LexiconWriter
    from almonium_studio.dictionary import lexicon_writers

    action = request.POST.get("action", "")
    by = str(request.user)
    back = (
        f"{reverse('catalog:dashboard')}#entries"
        if request.POST.get("back") == "dashboard"
        else f"{reverse('catalog:operations')}?show=entries"
    )
    try:
        if action == "add":
            writer = lexicon_writers.add_writer(
                account=request.POST.get("account", ""),
                language=request.POST.get("language", ""),
                word_list=request.POST.get("word_list", ""),
                workers=int(request.POST.get("workers") or 2),
                pause_at_percent=int(request.POST.get("pause_at_percent") or 100),
                model=request.POST.get("model", current("opus")),
                effort=request.POST.get("effort", "high"),
                by=by,
            )
            if request.POST.get("start"):
                lexicon_writers.set_running(writer, True, by=by)
            messages.info(request, f"Writer added: {writer}. The host picks it up within a minute.")
            return redirect(back)
        writer = get_object_or_404(LexiconWriter, pk=request.POST.get("writer"))
        if action in ("start", "pause"):
            lexicon_writers.set_running(writer, action == "start", by=by)
            messages.info(
                request,
                f"{writer}: {'starts' if action == 'start' else 'stops'} within a minute.",
            )
        elif action == "remove":
            writer.delete()
            messages.info(request, f"{writer} removed; the host stops it within a minute.")
        else:
            messages.error(request, "Choose add, start, pause or remove.")
    except ValueError as error:
        messages.error(request, str(error))
    return redirect(back)


@staff_member_required
@require_POST
def lexicon_publish_view(request: HttpRequest) -> HttpResponse:
    """Queue an ingest + publish pass of dictionary entries to local, staging, or prod."""

    from almonium_studio.dictionary import lexicon_writers

    back = (
        f"{reverse('catalog:dashboard')}#entries"
        if request.POST.get("back") == "dashboard"
        else f"{reverse('catalog:operations')}?show=entries"
    )
    target = request.POST.get("target", "")
    languages = request.POST.get("languages", "")
    try:
        run = lexicon_writers.request_publish(
            target=target, languages=languages, by=str(request.user)
        )
        scope = run.languages or "all languages"
        messages.info(
            request,
            f"Queued ingest + publish of dictionary entries ({scope}) to {run.target}; "
            "the host picks it up within a minute.",
        )
    except ValueError as error:
        messages.error(request, str(error))
    return redirect(back)


@staff_member_required
@require_POST
def sync_book_dictionary(request: HttpRequest, edition_id) -> HttpResponse:
    from almonium_studio.dictionary.book_examples import open_editions
    from almonium_studio.dictionary.book_sync import request_sync

    edition = get_object_or_404(open_editions(), pk=edition_id)
    if request_sync(edition, str(request.user)):
        messages.success(
            request, "Dictionary sync queued for this edition. Writers respect plan limits."
        )
    else:
        messages.info(request, "No new request. Check the writer status for this edition.")
    return redirect(reverse("catalog:edition-detail", args=[edition.pk]) + "#dictionary-sync")
