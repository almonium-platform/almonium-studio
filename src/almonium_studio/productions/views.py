"""Staff actions that start a production, switch the factory, and pause a book."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from almonium_studio.catalog.models import Edition, Work


@staff_member_required
@require_POST
def queue_production_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    from almonium_studio.productions.production import queue_production

    edition = get_object_or_404(Edition, pk=edition_id, work__visibility=Work.Visibility.PUBLIC)
    if not request.POST.get("confirm"):
        messages.error(
            request, "Tick the confirmation: a production signs editions off without a person."
        )
        return redirect("catalog:edition-detail", edition_id=edition.id)
    try:
        run = queue_production(
            edition.id,
            request.POST.getlist("levels"),
            languages=request.POST.get("languages", "").replace(" ", "").split(","),
            # the owner's yes for a book over LONG_BOOK_WORDS, asked for on the form
            long_book=bool(request.POST.get("long_book")),
            sample=request.POST.get("extent") == "first",
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        made = [*run.summary["levels"], *run.summary.get("languages", [])]
        first = "the first chapter at " if run.summary.get("sample") else ""
        messages.success(
            request,
            f"Production of {first}{', '.join(made)} started. "
            "Each level is probed, written, read by the judges, mended, audited and corrected in "
            "turn, and each language translated, read by two editors and corrected; this panel "
            "shows where it is and, at the end, "
            "whether each is ready or held and why.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def factory_switch_view(request: HttpRequest) -> HttpResponse:
    """Let the factory start new books, or stop it starting them; or every book at once."""

    from almonium_studio.productions import factory
    from almonium_studio.productions.production import pause_book, requeue_held, resume_book

    action = request.POST.get("action", "")
    if action == "start":
        factory.set_running(True, by=str(request.user))
        messages.info(
            request, "The factory is running; its next tick starts a book if the plans have room."
        )
    elif action == "pause":
        factory.set_running(False, by=str(request.user))
        messages.info(request, "The factory is paused; books under way go on until you pause them.")
    elif action == "pause-books":
        rows = factory.queue()
        for row in rows:
            pause_book(row["edition"].id, note=f"Paused by {request.user}")
        messages.info(
            request,
            f"{len(rows)} book{'' if len(rows) == 1 else 's'} paused; "
            "steps already running finish, nothing new starts.",
        )
    elif action == "resume-books":
        for row in factory.queue():
            resume_book(row["edition"].id)
        messages.info(request, "Every book under way goes on from where it stood.")
    elif action in ("only-started", "everything"):
        from almonium_studio.productions.only_started import set_only_started

        on = action == "only-started"
        set_only_started(on, by=str(request.user))
        messages.info(
            request,
            "Probes finish and save their results. Existing work can resume. "
            "No new books, full adaptations or languages will start."
            if on
            else "New work may be started again: the factory and the production buttons begin "
            "new books, and productions begin each level and language they name.",
        )
    elif action == "start-held":
        started = requeue_held()
        messages.info(
            request,
            f"{len(started)} held book{'' if len(started) == 1 else 's'} started again; "
            "each goes on from what it has.",
        )
    else:
        messages.error(request, "Choose start or pause.")
    return redirect("catalog:dashboard")


@staff_member_required
@require_POST
def book_pause_view(request: HttpRequest, edition_id) -> HttpResponse:
    """Stop a book's production starting anything new, or let it go on."""

    from almonium_studio.productions.production import pause_book, resume_book

    edition = get_object_or_404(Edition, id=edition_id)
    action = request.POST.get("action", "")
    if action == "pause":
        pause_book(edition.id, note=f"Paused by {request.user}")
        messages.info(
            request,
            f"{edition.title} is paused; a step already running finishes, nothing new starts.",
        )
    elif action == "resume":
        resume_book(edition.id)
        messages.info(request, f"{edition.title} goes on from where it stood.")
    else:
        messages.error(request, "Choose pause or resume.")
    if request.POST.get("next") == "edition":
        return redirect(reverse("catalog:edition-detail", args=[edition.id]) + "#production")
    return redirect("catalog:dashboard")
