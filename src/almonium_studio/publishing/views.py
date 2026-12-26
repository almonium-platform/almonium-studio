"""Staff actions that publish, withdraw, promote and sync editions."""

from __future__ import annotations

import uuid

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from almonium_studio import __version__
from almonium_studio.catalog.forms import EditionPurgeForm, HoldForm
from almonium_studio.catalog.models import Edition, EditionTombstone, PipelineRun, Work
from almonium_studio.publishing.gate import (
    publication_blocker,
    publication_stale,
    unpublish_blocker,
)
from almonium_studio.publishing.promotion import promotion_blocker, promotion_target
from almonium_studio.publishing.tasks import promote_edition, publish_edition, withdraw_edition
from almonium_studio.sources.intake import release_private_import
from almonium_studio.storage.purge import purge_edition, removal_blocker


@staff_member_required
@require_POST
def promote_edition_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(
        Edition.objects.select_related("work", "source_edition"), id=edition_id
    )
    target = promotion_target(request.POST.get("target"))
    if target is None:
        messages.error(request, "Choose a configured promotion target.")
    elif blocked := promotion_blocker(edition):
        messages.error(request, blocked)
    else:
        publish = request.POST.get("publish") == "on"
        run = PipelineRun.objects.create(
            edition=edition,
            stage=PipelineRun.Stage.PROMOTE,
            processor_version=__version__,
            input_hash="",
            idempotency_key=f"{edition.id}:promote:{target.name}:{uuid.uuid4().hex}",
            summary={"target": target.name, "target_url": target.base_url, "publish": publish},
        )
        promote_edition.delay(str(run.id), publish=publish)
        messages.success(
            request,
            f"Promotion to {target.name} queued. The processing history shows when it lands"
            + (" and whether publication was queued there." if publish else "."),
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def sync_action_view(request: HttpRequest) -> HttpResponse:
    """The sync's buttons: a pass now, a person's answer to a conflict, keeping the copies."""

    from almonium_studio.publishing import sync
    from almonium_studio.publishing.tasks import sync_peers_now

    action = request.POST.get("action", "")
    back = request.POST.get("back") or "dashboard"
    if action in ("auto-publish-on", "auto-publish-off"):
        from almonium_studio.publishing.release_state import set_auto_publish

        on = action == "auto-publish-on"
        set_auto_publish(on, by=request.user.get_username())
        messages.success(
            request,
            "Ready editions are published on the next pass, and the sync carries them on."
            if on
            else "Ready editions wait for a person to publish them.",
        )
    elif action == "run":
        sync_peers_now.delay()
        messages.success(request, "A sync pass is queued; this page shows it once it has run.")
    elif action in ("keep-ours", "keep-theirs"):
        row = sync.settle_conflict(
            request.POST.get("peer", ""),
            request.POST.get("edition_id", ""),
            keep=action.removeprefix("keep-"),
        )
        what = (
            "this copy stays and the peer takes it"
            if action == "keep-ours"
            else "the peer's copy replaces this one"
        )
        messages.success(request, f"{row.slug}: {what} on the next pass.")
    elif action in ("keep-ours-all", "keep-theirs-all"):
        peer = request.POST.get("peer", "")
        keep = action.removeprefix("keep-").removesuffix("-all")
        settled = sync.settle_conflicts(peer, keep=keep)
        messages.success(
            request,
            f"{settled} conflict{'s' * (settled != 1)} with {peer} settled: "
            + ("the copies here stay." if keep == "ours" else f"{peer}'s copies replace them.")
            + " The next pass moves them.",
        )
    elif action == "keep-copies":
        tombstone = get_object_or_404(EditionTombstone, id=request.POST.get("tombstone_id"))
        sync.keep_copies(tombstone)
        messages.success(
            request,
            f"The other environments keep {tombstone.title}; the next pass brings it back here.",
        )
    else:
        messages.error(request, "Unknown sync action.")
    if back == "removed":
        return redirect("catalog:removed-books")
    return redirect(f"{reverse('catalog:dashboard')}#peer-sync")


@staff_member_required
@require_POST
def promote_behind_view(request: HttpRequest) -> HttpResponse:
    """Catch one target up on every edition it is behind on, from the catalogue."""

    from almonium_studio.publishing.release_state import (
        editions_behind,
        queue_promotions_behind,
    )

    target = promotion_target(request.POST.get("target"))
    if target is None:
        messages.error(request, "Choose a configured promotion target.")
        return redirect("catalog:dashboard")
    editions = editions_behind(target.name)
    if not editions:
        messages.info(request, f"Nothing is behind on {target.name}.")
        return redirect("catalog:dashboard")
    runs = queue_promotions_behind(target, editions)
    slugs = ", ".join(run.edition.slug for run in runs)
    messages.success(
        request,
        f"{len(runs)} promotion{'s' if len(runs) != 1 else ''} to {target.name} queued: {slugs}. "
        "Each row shows its promotion as it lands.",
    )
    return redirect("catalog:dashboard")


@staff_member_required
@require_POST
def promotion_sync_view(request: HttpRequest) -> HttpResponse:
    """Promote all ready editions to a target, check for remote changes, or pull them."""

    from almonium_studio.publishing.release_state import (
        check_target_sync,
        editions_to_promote,
        queue_promotions,
    )
    from almonium_studio.publishing.tasks import pull_from_target

    action = request.POST.get("action", "")
    target = promotion_target(request.POST.get("target"))
    back = redirect(f"{reverse('catalog:dashboard')}#sync")
    if target is None:
        messages.error(request, "Choose a configured promotion target.")
        return back

    if action == "check":
        result = check_target_sync(target)
        stored = dict(request.session.get("promotion_sync") or {})
        stored[target.name] = result
        request.session["promotion_sync"] = stored
        if result.get("error"):
            messages.error(request, f"Could not check {target.name}: {result['error']}")
        else:
            only_n = len(result["only_on_target"])
            newer_n = len(result["newer_on_target"])
            if only_n or newer_n:
                parts = []
                if only_n:
                    parts.append(f"{only_n} only on {target.name}")
                if newer_n:
                    parts.append(f"{newer_n} newer on {target.name}")
                messages.warning(
                    request,
                    f"{target.name} has changes to pull first: {', '.join(parts)}.",
                )
            else:
                messages.info(
                    request,
                    f"Checked {target.name} ({result['remote_count']} reviewed editions): "
                    "nothing to pull.",
                )
        return back

    if action == "pull":
        stored = dict(request.session.get("promotion_sync") or {})
        remote = stored.get(target.name) or check_target_sync(target)
        if remote.get("error"):
            messages.error(request, f"Could not pull from {target.name}: {remote['error']}")
            return back
        slugs = remote.get("pull_slugs") or []
        if not slugs:
            messages.info(request, f"Nothing to pull from {target.name}.")
            return back
        pull_from_target.delay(target.name, slugs)
        stored.pop(target.name, None)
        request.session["promotion_sync"] = stored
        messages.success(
            request,
            f"Pulling {len(slugs)} edition{'s' if len(slugs) != 1 else ''} from {target.name} "
            f"in the background: {', '.join(slugs)}.",
        )
        return back

    if action in ("promote-all", "promote-behind"):
        include_never = action == "promote-all"
        editions = editions_to_promote(target.name, include_never=include_never)
        if not editions:
            messages.info(request, f"Nothing to promote to {target.name}.")
            return back
        runs = queue_promotions(target, editions, publish_new=True)
        slugs = ", ".join(run.edition.slug for run in runs[:10])
        if len(runs) > 10:
            slugs += f" and {len(runs) - 10} more"
        messages.success(
            request,
            f"{len(runs)} promotion{'s' if len(runs) != 1 else ''} to {target.name} queued: "
            f"{slugs}. Each row shows its promotion as it lands.",
        )
        return back

    messages.error(request, "Choose check, pull, or promote.")
    return back


@staff_member_required
@require_POST
def publish_ready_view(request: HttpRequest) -> HttpResponse:
    """Queue publication to this environment's Almonium for every ready/stale public edition."""

    from almonium_studio.publishing.tasks import publish_ready_editions

    publish_ready_editions.delay()
    messages.success(
        request,
        "Queued publication of all ready editions to Almonium in the background.",
    )
    return redirect(f"{reverse('catalog:dashboard')}#sync")


@staff_member_required
@require_POST
def publish_edition_to_almonium(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(
        Edition.objects.select_related("work", "source_edition"), id=edition_id
    )
    if edition.work.visibility != Work.Visibility.PUBLIC:
        messages.error(request, "Private imports are released to their owner, not published.")
    elif edition.status == Edition.Status.PUBLISHED and not publication_stale(edition):
        messages.info(request, "Almonium already has the current metadata of this edition.")
    elif edition.status not in {Edition.Status.READY, Edition.Status.PUBLISHED}:
        messages.error(request, "Complete review before publishing this edition.")
    elif blocked := publication_blocker(edition):
        messages.error(request, blocked)
    elif edition.status == Edition.Status.PUBLISHED:
        publish_edition.delay(str(edition.id))
        messages.success(request, "Update queued. Almonium takes the current metadata shortly.")
    else:
        publish_edition.delay(str(edition.id))
        messages.success(
            request,
            "Publication queued. It will appear in Almonium after the hand-off succeeds.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def unpublish_edition_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    """Take an edition off Almonium without removing it from Books."""

    from almonium_studio.publishing.tasks import unpublish_edition

    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    form = HoldForm(request.POST)
    if blocked := unpublish_blocker(edition):
        messages.error(request, blocked)
    elif not form.is_valid():
        messages.error(request, next(iter(form.errors.values()))[0])
    else:
        form.store(edition)
        unpublish_edition.delay(str(edition.id))
        messages.success(
            request,
            "Unpublish queued. Almonium stops serving it shortly; the edition stays here as "
            "ready, and readers keep their progress.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def hold_reason_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    """Say, or correct, why an edition that was taken down stays down."""

    edition = get_object_or_404(Edition, id=edition_id)
    form = HoldForm(request.POST)
    if not edition.on_hold:
        messages.error(request, "Only an edition that was taken down has a reason to keep.")
    elif not form.is_valid():
        messages.error(request, next(iter(form.errors.values()))[0])
    else:
        form.store(edition)
        messages.success(request, "The reason is saved.")
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def purge_edition_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    """Remove a book from Almonium at an editor's explicit request.

    A published edition is withdrawn from the product API first and purged by
    the worker once that succeeds. Anything else is purged here and now: no
    reader can be holding it, so there is nothing to coordinate.
    """

    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    form = EditionPurgeForm(request.POST, edition=edition)
    if not form.is_valid():
        for error in form.errors.values():
            messages.error(request, error[0])
        return redirect("catalog:edition-detail", edition_id=edition.id)
    reason = form.cleaned_data["reason"]
    notes = form.cleaned_data["notes"]
    blocked = removal_blocker(edition)
    if blocked:
        messages.error(request, blocked)
        return redirect("catalog:edition-detail", edition_id=edition.id)
    if edition.status == Edition.Status.PUBLISHED:
        # Record the request before queueing it, so the removal is visible from
        # the moment it is asked for rather than only once the worker finishes.
        Edition.objects.filter(id=edition.id).update(
            withdrawal_requested_at=timezone.now(),
            withdrawal_requested_by=request.user,
            withdrawal_reason=reason,
            updated_at=timezone.now(),
        )
        withdraw_edition.delay(
            str(edition.id), reason=reason, notes=notes, actor_id=request.user.pk
        )
        messages.success(
            request,
            "Withdrawal queued. Almonium stops serving the book first; the text "
            "and the source file go once it confirms.",
        )
        return redirect("catalog:removed-books")
    title = edition.title
    try:
        purge_edition(edition, reason=reason, notes=notes, actor=request.user)
    except ValueError as error:
        messages.error(request, str(error))
        return redirect("catalog:edition-detail", edition_id=edition.id)
    messages.success(request, f"Purged {title}. The AI spend ledger kept its rows.")
    return redirect("catalog:removed-books")


@staff_member_required
@require_POST
def release_private_import_to_owner(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    try:
        release_private_import(
            edition=edition,
            reviewer=request.user,
            notes=request.POST.get("notes", "").strip(),
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Availability update queued for the owning user.")
    return redirect("catalog:edition-detail", edition_id=edition.id)
