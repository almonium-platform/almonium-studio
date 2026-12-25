from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from almonium_studio.catalog.models import (
    Edition,
    EditionFingerprint,
    EditionTombstone,
    RemovalReason,
    SyncPeerEdition,
    SyncRun,
)
from almonium_studio.publishing import reader_copy, sync
from almonium_studio.publishing.promotion import (
    PromotionError,
    edition_content_fingerprint,
    export_bundle,
    export_listing,
    import_bundle,
    work_fingerprint,
)
from almonium_studio.publishing.sync import (
    CONFLICT,
    HOLD_REMOVAL,
    PULL,
    PUSH,
    PUSH_REMOVAL,
    REMOVE_HERE,
    SYNCED,
    UNPUBLISHED_THERE,
    WAIT,
    Side,
    decide,
)
from almonium_studio.storage.purge import purge_edition
from tests.catalog.test_promotion import ACCEPTED, AUTH, build_edition, manifest_of, wipe

pytestmark = pytest.mark.django_db

HOLD = timedelta(hours=24)
NOW = timezone.now()


@pytest.fixture(autouse=True)
def environment(settings, tmp_path, monkeypatch):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.SYNC_PEERS = ["prod"]
    settings.SYNC_PUSH = False
    settings.SYNC_MAX_TRANSFERS = 10
    settings.SYNC_REMOVAL_HOLD_HOURS = 24
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TOKEN", ACCEPTED)
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TARGETS", "prod=https://prod.example.test")
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TOKEN_PROD", "secret")
    # landing a published edition here tells this environment's Almonium; not in a test
    monkeypatch.setattr(sync, "queue_publications", lambda slugs, **options: list(slugs))
    # the sweep that publishes what is ready has tests of its own below
    from almonium_studio.publishing.release_state import set_auto_publish

    set_auto_publish(False)


def side(fingerprint, hours_ago=0):
    return Side(fingerprint, NOW - timedelta(hours=hours_ago))


def choose(**given):
    values = {
        "ours": None,
        "theirs": None,
        "base": "",
        "removed_here": None,
        "removed_there": None,
        "unpublished_there": False,
        "can_push": False,
        "now": NOW,
        "hold": HOLD,
    }
    return decide(**{**values, **given})


# --- deciding ----------------------------------------------------------------


def test_an_edition_only_the_peer_has_is_pulled_and_one_only_here_waits_or_is_pushed():
    assert choose(theirs=side("a")) == PULL
    assert choose(ours=side("a")) == WAIT  # a deployed peer pulls it from here
    assert choose(ours=side("a"), can_push=True) == PUSH  # a laptop nobody can reach pushes


def test_against_the_last_agreement_the_side_that_changed_wins_and_both_is_a_conflict():
    assert choose(ours=side("a"), theirs=side("a"), base="a") == SYNCED
    assert choose(ours=side("a"), theirs=side("b"), base="a") == PULL
    assert choose(ours=side("b"), theirs=side("a"), base="a", can_push=True) == PUSH
    assert choose(ours=side("b"), theirs=side("c"), base="a") == CONFLICT


def test_at_a_first_meeting_the_newer_content_wins_and_a_tie_is_for_a_person():
    assert choose(ours=side("a", 5), theirs=side("b", 1)) == PULL
    assert choose(ours=side("a", 1), theirs=side("b", 5), can_push=True) == PUSH
    assert choose(ours=side("a", 1), theirs=side("b", 1)) == CONFLICT


def test_on_the_source_a_peers_copy_never_replaces_or_removes_a_book_here_and_its_own_goes():
    """2 December 2026: older copies from staging and prod came back over 52 laptop books.
    5 December 2026: books production held an older copy of waited for ever instead."""
    old = {"removed_at": (NOW - timedelta(hours=25)).isoformat()}
    source = {"source": True, "can_push": True}

    # where the two differ, the source's copy goes: changed there, newer there, or both
    assert choose(ours=side("a"), theirs=side("b"), base="a", **source) == PUSH
    assert choose(ours=side("a", 5), theirs=side("b", 1), **source) == PUSH
    assert choose(ours=side("b"), theirs=side("c"), base="a", **source) == PUSH
    # a source that may not push waits, and a removal there still waits for a person
    assert choose(ours=side("a"), theirs=side("b"), base="a", source=True) == WAIT
    assert choose(ours=side("a"), theirs=None, removed_there=old, **source) == WAIT
    # what only this side changed still goes, and a book only the peer has still comes
    assert choose(ours=side("b"), theirs=side("a"), base="a", **source) == PUSH
    assert choose(theirs=side("a"), **source) == PULL
    # elsewhere the rules are as they were
    assert choose(ours=side("a"), theirs=side("b"), base="a") == PULL


def test_a_removal_waits_out_the_hold_counted_from_the_first_removal():
    young = {"removed_at": (NOW - timedelta(hours=3)).isoformat()}
    old = {"removed_at": (NOW - timedelta(hours=25)).isoformat()}

    assert choose(ours=side("a"), theirs=None, removed_there=young) == HOLD_REMOVAL
    assert choose(ours=side("a"), theirs=None, removed_there=old) == REMOVE_HERE


def test_a_removal_made_here_reaches_a_peer_only_after_the_hold_and_a_kept_one_comes_back():
    young = EditionTombstone(removed_at=NOW - timedelta(hours=3), spread=True)
    old = EditionTombstone(removed_at=NOW - timedelta(hours=25), spread=True)
    kept = EditionTombstone(removed_at=NOW - timedelta(hours=25), spread=False)

    assert choose(theirs=side("a"), removed_here=young) == HOLD_REMOVAL
    assert choose(theirs=side("a"), removed_here=old) == WAIT  # the peer pulls the removal
    assert choose(theirs=side("a"), removed_here=old, can_push=True) == PUSH_REMOVAL
    # a person kept the copies: the book comes back here
    assert choose(theirs=side("a"), removed_here=kept) == PULL


def test_an_edition_the_peer_keeps_unpublished_is_left_alone():
    assert choose(ours=side("a"), unpublished_there=True, can_push=True) == UNPUBLISHED_THERE


# --- fingerprints ---------------------------------------------------------------


def test_a_copy_that_landed_unchanged_fingerprints_as_its_origin_whatever_its_publication():
    edition = build_edition(slug="travelling-en", status=Edition.Status.PUBLISHED)
    origin = sync.compute_fingerprint(edition)
    bundle = export_bundle(edition)
    wipe(edition)

    import_bundle(bundle, origin="laptop")
    copy = Edition.objects.get(slug="travelling-en")

    # it lands ready here: the publication is each environment's own
    assert copy.status == Edition.Status.READY
    assert sync.compute_fingerprint(copy) == origin
    copy.status = Edition.Status.PUBLISHED
    copy.save()
    assert sync.compute_fingerprint(copy) == origin
    # a change of the text is a change
    block = copy.blocks.first()
    block.text = "Another paragraph."
    block.save()
    assert sync.compute_fingerprint(copy) != origin


def test_a_fingerprint_is_kept_until_the_edition_changes(django_assert_max_num_queries):
    edition = build_edition(slug="kept-en", status=Edition.Status.PUBLISHED)

    first = sync.fingerprints([edition], budget_seconds=60)[edition.id]
    again = sync.fingerprints([edition], budget_seconds=0)[edition.id]

    assert again == first  # known, though no time was given to compute anything
    Edition.objects.filter(id=edition.id).update(updated_at=timezone.now() + timedelta(minutes=1))
    edition.refresh_from_db()
    assert sync.fingerprints([edition], budget_seconds=0)[edition.id] is None


@pytest.mark.parametrize(
    "change",
    [
        # a delete leaves no newer updated_at behind: the change the prune of 3 December made
        lambda book: book.blocks.last().delete(),
        # a bulk update leaves updated_at alone
        lambda book: book.blocks.update(text="Rewritten in bulk."),
        # a bulk delete of artifacts, as the prune does it
        lambda book: book.blocks.filter(sequence__gt=0).delete(),
    ],
    ids=["delete", "bulk-update", "bulk-delete"],
)
def test_a_change_no_timestamp_shows_is_noted_and_the_fingerprint_computed_again(change):
    """4 December 2026: a quarter of the laptop's stored fingerprints were stale, because a
    change was read from the newest updated_at, and the sync pushed the same ten books on every
    pass. The database now notes every change to what the fingerprint covers."""

    book = build_edition(slug="noted-en", status=Edition.Status.PUBLISHED)
    before = sync.fingerprints([book], budget_seconds=60)[book.id]["fingerprint"]
    assert sync.fingerprints([book], budget_seconds=0)[book.id]["fingerprint"] == before

    change(book)

    assert sync.fingerprints([book], budget_seconds=0)[book.id] is None  # noted, not yet known
    after = sync.fingerprints([book], budget_seconds=60)[book.id]["fingerprint"]
    assert after != before
    assert after == sync.compute_fingerprint(Edition.objects.get(id=book.id))
    assert sync.fingerprints([book], budget_seconds=0)[book.id]["fingerprint"] == after


def test_a_computed_fingerprint_clears_its_own_notes_and_no_other_editions():
    from almonium_studio.catalog.models import EditionChange

    first = build_edition(slug="first-en", status=Edition.Status.PUBLISHED)
    second = build_edition(slug="second-en", status=Edition.Status.PUBLISHED)
    sync.fingerprints([first], budget_seconds=60)

    assert not EditionChange.objects.filter(edition_id=first.id).exists()
    assert EditionChange.objects.filter(edition_id=second.id).count() == 1  # settled to one


def test_the_listing_offers_fingerprints_and_the_removals_that_spread():
    edition = build_edition(slug="listed-en", status=Edition.Status.PUBLISHED)
    sync.fingerprints([edition], budget_seconds=60)
    gone = build_edition(slug="gone-en")
    purge_edition(gone, reason=RemovalReason.MISTAKE, force=True)
    kept = build_edition(slug="kept-gone-en")
    purge_edition(kept, reason=RemovalReason.MISTAKE, force=True)
    EditionTombstone.objects.filter(edition_slug="kept-gone-en").update(spread=False)

    listing = export_listing(reader=True)

    assert listing["fingerprints"][str(edition.id)]["fingerprint"]
    assert [row["slug"] for row in listing["removed"]] == ["gone-en"]
    assert listing["removed"][0]["removed_on"] == "local"


def test_a_book_removed_twice_keeps_one_record_and_its_ledger():
    edition = build_edition(slug="twice-en")
    bundle = export_bundle(edition)
    purge_edition(edition, reason=RemovalReason.MISTAKE, force=True)
    import_bundle(bundle, origin="prod")  # brought back from a peer

    purge_edition(Edition.objects.get(slug="twice-en"), reason=RemovalReason.MISTAKE, force=True)

    assert EditionTombstone.objects.filter(edition_slug="twice-en").count() == 1


# --- a pass -------------------------------------------------------------------


class Peer:
    """Another environment, as the client sees it: a listing, bundles, and what it was sent."""

    def __init__(self):
        self.editions: dict[str, dict] = {}
        self.bundles: dict[str, bytes] = {}
        self.removed: list[dict] = []
        self.pushed: list[str] = []
        self.told_removed: list[str] = []

    def hold(self, edition: Edition, *, status="published", fingerprint=None, changed_at=None):
        self.editions[str(edition.id)] = {
            "slug": edition.slug,
            "id": str(edition.id),
            "status": status,
            "keep_unpublished": edition.keep_unpublished,
            "language": edition.language,
            "source_edition": edition.source_edition.slug if edition.source_edition else None,
            "fingerprint": fingerprint or sync.compute_fingerprint(edition),
            "changed_at": (changed_at or timezone.now()).isoformat(),
        }
        self.bundles[edition.slug] = export_bundle(edition, reader=True)

    def exports(self, *, reader=True):
        listing = export_listing(reader=reader)
        return {
            **{key: listing[key] for key in ("bundle_schema_version", "catalog_migration")},
            "processor_version": listing["processor_version"],
            "reader_sync": reader,
            "origin": "prod.example.test",
            "held_editions": [
                entry["id"] for entry in self.editions.values() if entry["keep_unpublished"]
            ],
            "editions": [
                {key: value for key, value in entry.items() if key not in ("fingerprint",)}
                | {"changed_at": None, "awaiting_levels": False}
                for entry in self.editions.values()
            ],
            "fingerprints": {
                edition_id: {"fingerprint": entry["fingerprint"], "changed_at": entry["changed_at"]}
                for edition_id, entry in self.editions.items()
            },
            "removed": self.removed,
        }

    def pull(self, slug, *, reader=True):
        return self.bundles[slug]

    def capabilities(self, slugs):
        listing = export_listing()
        return {key: listing[key] for key in ("bundle_schema_version", "catalog_migration")}

    def push(self, bundle, *, file_name, publish):
        self.pushed.append(file_name.removesuffix(".zip"))
        return {"imported": [file_name], "skipped": []}

    def remove(self, removal):
        self.told_removed.append(removal["slug"])
        return {"removed": True}

    def cover_decision(self, row):
        if row["decision"]["workSlug"] in getattr(self, "refuses", ()):
            raise PromotionError("the API is restarting")
        self.__dict__.setdefault("covers", []).append(row)
        return {"taken": True, "status": "APPROVED"}


@pytest.fixture
def peer(monkeypatch):
    the_peer = Peer()
    monkeypatch.setattr(
        "almonium_studio.publishing.promotion_client.PromotionClient",
        lambda target: the_peer,
    )
    return the_peer


def test_a_book_a_reader_opened_on_prod_drips_down_and_is_published_here(peer):
    opened = build_edition(slug="opened-en", status=Edition.Status.PUBLISHED)
    peer.hold(opened)
    wipe(opened)

    run = sync.sync_all(budget_seconds=60)[0]

    assert run.status == SyncRun.Status.DONE, run.note
    assert run.summary["pulled"] == ["opened-en"]
    assert run.summary["published"] == ["opened-en"]
    agreed = SyncPeerEdition.objects.get(peer="prod", slug="opened-en")
    assert (
        agreed.base
        == peer.editions[agreed.edition_id.hex and str(agreed.edition_id)]["fingerprint"]
    )

    # the next pass finds the two in step and moves nothing
    Edition.objects.filter(slug="opened-en").update(status=Edition.Status.PUBLISHED)
    again = sync.sync_all(budget_seconds=60)[0]
    assert "pulled" not in again.summary


def test_only_a_laptop_pushes_and_a_dry_run_moves_nothing(peer, settings):
    build_edition(slug="made-here-en", status=Edition.Status.PUBLISHED)

    deployed = sync.sync_all(budget_seconds=60)[0]
    assert deployed.summary["waiting"] == ["made-here-en"] and peer.pushed == []

    settings.SYNC_PUSH = True
    dry = sync.sync_all(budget_seconds=60, dry_run=True)[0]
    assert dry.summary["would_push"] == ["made-here-en"] and peer.pushed == []

    sync.sync_all(budget_seconds=60)
    assert peer.pushed == ["made-here-en"]


def test_a_peer_on_a_different_catalog_migration_can_sync(peer, settings, monkeypatch):
    settings.SYNC_PUSH = True
    exports = peer.exports
    capabilities = peer.capabilities
    monkeypatch.setattr(
        peer, "exports", lambda **options: {**exports(), "catalog_migration": "0099_unrelated"}
    )
    monkeypatch.setattr(
        peer,
        "capabilities",
        lambda slugs: {**capabilities(slugs), "catalog_migration": "0099_unrelated"},
    )
    edition = build_edition(slug="other-migration-en", status=Edition.Status.PUBLISHED)

    run = sync.sync_all(budget_seconds=60)[0]

    assert run.status == SyncRun.Status.DONE, run.note
    assert peer.pushed == [edition.slug]


def _acknowledge(bundle):
    manifest = manifest_of(bundle)
    return {
        "fingerprints": {
            section["edition"]["id"]: edition_content_fingerprint(section)
            for section in manifest["editions"]
        },
        "work_fingerprints": {row["id"]: work_fingerprint(row) for row in manifest["works"]},
    }


def test_a_work_edit_alone_is_synced_once_for_its_sibling_editions(peer, settings, monkeypatch):
    from almonium_studio.catalog.models import Work

    settings.SYNC_PUSH = settings.SYNC_SOURCE = True
    source = build_edition(slug="work-edit-en", status=Edition.Status.PUBLISHED)
    translation = build_edition(
        slug="work-edit-uk",
        work=source.work,
        source_edition=source,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        status=Edition.Status.PUBLISHED,
    )
    editions = [source, translation]
    for edition in editions:
        peer.hold(edition)
    peer_works = sync._work_fingerprints(editions)
    exports = peer.exports
    monkeypatch.setattr(
        peer, "exports", lambda **options: {**exports(), "work_fingerprints": peer_works}
    )
    push = peer.push

    def acknowledge(bundle, **options):
        push(bundle, **options)
        return _acknowledge(bundle)

    monkeypatch.setattr(peer, "push", acknowledge)
    sync.sync_all(budget_seconds=60, dry_run=True)
    assert not SyncPeerEdition.objects.exists()
    sync.sync_all(budget_seconds=60)
    assert peer.pushed == []

    Work.objects.filter(id=source.work_id).update(description="A work-only correction.")
    sync.sync_all(budget_seconds=60)

    assert peer.pushed == [source.slug]
    assert (
        SyncPeerEdition.objects.filter(peer="prod", state=SyncPeerEdition.State.SYNCED).count() == 2
    )


def test_a_push_agrees_on_what_was_sent_even_if_the_source_changes(peer, settings, monkeypatch):
    settings.SYNC_PUSH = True
    edition = build_edition(slug="edited-in-flight-en", status=Edition.Status.PUBLISHED)
    sent = sync.compute_fingerprint(edition)

    def edit_during_transfer(bundle, **options):
        edition.blocks.update(text="Edited during transfer.")
        return _acknowledge(bundle)

    monkeypatch.setattr(peer, "push", edit_during_transfer)
    sync.sync_all(budget_seconds=60)

    assert SyncPeerEdition.objects.get(peer="prod", edition_id=edition.id).base == sent
    assert sync.compute_fingerprint(edition) != sent


def test_a_rejected_receipt_leaves_the_next_transfer_slot_free(peer, settings, monkeypatch):
    settings.SYNC_PUSH = True
    settings.SYNC_MAX_TRANSFERS = 1
    books = sorted(
        (
            build_edition(slug=slug, status=Edition.Status.PUBLISHED)
            for slug in ("retry-a-en", "retry-b-en")
        ),
        key=lambda book: book.id,
    )
    first, second = books

    def acknowledge(bundle, *, file_name, publish):
        if file_name == f"{first.slug}.zip":
            return {"fingerprints": {str(first.id): "incorrect"}}
        return _acknowledge(bundle)

    monkeypatch.setattr(peer, "push", acknowledge)
    failed = sync.sync_all(budget_seconds=60)[0]
    assert failed.summary["failed"] == [first.slug]
    assert failed.summary["later"] == [second.slug]
    assert not SyncPeerEdition.objects.get(peer="prod", edition_id=first.id).base

    next_pass = sync.sync_all(budget_seconds=60)[0]
    assert next_pass.summary["retry_later"] == [first.slug]
    assert next_pass.summary["pushed"] == [second.slug]

    SyncPeerEdition.objects.filter(peer="prod", edition_id=first.id).update(
        updated_at=timezone.now() - sync.TRANSFER_RETRY_DELAY
    )
    retried = sync.sync_all(budget_seconds=60)[0]
    assert retried.summary["failed"] == [first.slug]


def test_a_blocked_source_can_be_preserved_to_push_its_translation(peer, settings, monkeypatch):
    settings.SYNC_PUSH = True
    source = build_edition(slug="waiting-source-en", status=Edition.Status.PUBLISHED)
    translation = build_edition(
        slug="waiting-source-uk",
        work=source.work,
        source_edition=source,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        status=Edition.Status.PUBLISHED,
    )
    peer.hold(source)
    exports = peer.exports
    capabilities = peer.capabilities
    monkeypatch.setattr(
        peer,
        "exports",
        lambda **options: {**exports(), "fingerprints": {}, "preserve_sources": True},
    )
    monkeypatch.setattr(
        peer,
        "capabilities",
        lambda slugs: {**capabilities(slugs), "preserve_sources": True},
    )
    push = peer.push

    def preserve(bundle, **options):
        assert manifest_of(bundle)["preserve_sources"] == [str(source.id)]
        return push(bundle, **options)

    monkeypatch.setattr(peer, "push", preserve)

    run = sync.sync_all(budget_seconds=60)[0]

    assert run.summary["not_fingerprinted"] == [source.slug]
    assert peer.pushed == [translation.slug]


def test_an_environment_without_peers_still_fingerprints_its_library(settings):
    """The deployed environments have no peers since 1 December 2026; the laptop reads their
    fingerprints from the listing, so their loop must keep computing them."""

    from django.core.management import call_command

    settings.SYNC_PEERS = []
    edition = build_edition(slug="pushed-here-en", status=Edition.Status.PUBLISHED)
    EditionFingerprint.objects.all().delete()

    call_command("sync_peers", "--budget", "60")

    assert EditionFingerprint.objects.filter(edition=edition).exists()
    assert sync.listing_extras([edition])["fingerprints"][str(edition.id)] is not None


def test_production_holds_only_its_unfinished_outputs(peer, settings):
    from almonium_studio.catalog.models import PipelineRun
    from almonium_studio.productions.production import VERSION

    settings.SYNC_PUSH = True
    source = build_edition(slug="source-en", status=Edition.Status.PUBLISHED)
    finished = build_edition(
        slug="source-fr",
        work=source.work,
        source_edition=source,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        status=Edition.Status.PUBLISHED,
    )
    under_revision = build_edition(
        slug="source-uk",
        work=source.work,
        source_edition=source,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        status=Edition.Status.PUBLISHED,
    )
    run = PipelineRun.objects.create(
        edition=source,
        stage=PipelineRun.Stage.ADAPT,
        processor_version=VERSION,
        status=PipelineRun.Status.QUEUED,
        input_hash="",
        idempotency_key="being-made:production",
        summary={
            "editions": {"fr": str(finished.id), "uk": str(under_revision.id)},
            "tracks": {"languages": {"targets": ["fr", "uk", "es"], "index": 1}},
        },
    )

    held = sync.sync_all(budget_seconds=60)[0]
    assert held.summary["in_production"] == ["source-uk"]
    assert peer.pushed == ["source-en", "source-fr"]

    peer.hold(source)
    peer.hold(finished)
    run.summary["tracks"]["languages"]["index"] = 2
    run.save(update_fields=["summary"])
    resumed = sync.sync_all(budget_seconds=60)[0]
    assert resumed.summary["pushed"] == ["source-uk"]


@pytest.mark.parametrize("keep_unpublished", [False, True])
def test_sync_retries_publication_only_for_a_ready_copy_without_a_hold(
    peer, settings, keep_unpublished
):
    settings.SYNC_PUSH = True
    book = build_edition(slug="ready-on-peer-en", status=Edition.Status.PUBLISHED)
    book.keep_unpublished = keep_unpublished
    peer.hold(book, status=Edition.Status.READY)

    run = sync.sync_all(budget_seconds=60)[0]

    if keep_unpublished:
        assert peer.pushed == []
        assert run.summary["unpublished_there"] == [book.slug]
    else:
        assert peer.pushed == [book.slug]


def test_a_staff_sign_off_does_not_change_the_reader_fingerprint(settings):
    """An editorial event with no change in what readers see needs no transfer."""

    from almonium_studio.catalog.models import ReviewDecision

    book = build_edition(slug="signed-en", status=Edition.Status.PUBLISHED)
    before = sync.fingerprints([book], budget_seconds=60)[book.id]["fingerprint"]
    ReviewDecision.objects.create(edition=book, notes="Signed off.")

    after = sync.fingerprints([book], budget_seconds=60)[book.id]["fingerprint"]

    assert after == before
    assert after == sync.compute_fingerprint(book)


def test_a_change_on_both_sides_is_flagged_and_nothing_is_overwritten(peer):
    edition = build_edition(slug="both-en", status=Edition.Status.PUBLISHED)
    ours = sync.compute_fingerprint(edition)
    SyncPeerEdition.objects.create(
        peer="prod", edition_id=edition.id, slug=edition.slug, base="0" * 64
    )
    peer.hold(edition, fingerprint="f" * 64)

    run = sync.sync_all(budget_seconds=60)[0]

    assert run.summary["conflicts"] == ["both-en"]
    assert SyncPeerEdition.objects.get(slug="both-en").state == SyncPeerEdition.State.CONFLICT
    assert sync.compute_fingerprint(Edition.objects.get(slug="both-en")) == ours


def test_a_removal_on_prod_reaches_this_copy_a_day_later(peer, monkeypatch):
    edition = build_edition(slug="removed-there-en", status=Edition.Status.PUBLISHED)
    told = []
    monkeypatch.setattr(
        "almonium_studio.publishing.publication.withdraw_from_almonium",
        lambda item: told.append(item.slug) or True,
    )
    removal = {
        "edition_id": str(edition.id),
        "slug": edition.slug,
        "title": edition.title,
        "reason": RemovalReason.OWNER_REQUEST,
        "notes": "Broken text.",
        "removed_at": (timezone.now() - timedelta(hours=2)).isoformat(),
        "removed_on": "studio.almonium.com",
    }
    peer.removed = [removal]

    held = sync.sync_all(budget_seconds=60)[0]
    assert held.summary["removals_held"] == ["removed-there-en"]
    assert Edition.objects.filter(slug="removed-there-en").exists()

    removal["removed_at"] = (timezone.now() - timedelta(hours=25)).isoformat()
    sync.sync_all(budget_seconds=60)

    assert not Edition.objects.filter(slug="removed-there-en").exists()
    assert told == ["removed-there-en"]  # Almonium here stopped serving it first
    tombstone = EditionTombstone.objects.get(edition_slug="removed-there-en")
    assert tombstone.removed_on == "studio.almonium.com"
    assert tombstone.removed_at < timezone.now() - timedelta(hours=24)  # the first removal's time


def test_a_laptop_tells_a_peer_of_its_removal_after_the_hold(peer, settings):
    settings.SYNC_PUSH = True
    edition = build_edition(slug="removed-here-en", status=Edition.Status.PUBLISHED)
    peer.hold(edition)
    purge_edition(edition, reason=RemovalReason.MISTAKE, force=True, withdrawn=True)

    sync.sync_all(budget_seconds=60)
    assert peer.told_removed == []

    EditionTombstone.objects.update(removed_at=timezone.now() - timedelta(hours=25))
    sync.sync_all(budget_seconds=60)
    assert peer.told_removed == ["removed-here-en"]


def test_a_removal_received_before_the_hold_is_refused_and_after_it_is_taken(monkeypatch):
    edition = build_edition(slug="told-en")
    url = "/api/v1/internal/promotions/removals/"
    body = {
        "edition_id": str(edition.id),
        "slug": edition.slug,
        "reason": RemovalReason.MISTAKE,
        "removed_at": (timezone.now() - timedelta(hours=1)).isoformat(),
        "removed_on": "local",
    }

    early = APIClient().post(url, body, format="json", **AUTH)
    assert early.status_code == 200 and early.json()["removed"] is False

    body["removed_at"] = (timezone.now() - timedelta(hours=25)).isoformat()
    taken = APIClient().post(url, body, format="json", **AUTH)
    assert taken.json()["removed"] is True
    assert not Edition.objects.filter(slug="told-en").exists()
    assert APIClient().post(url, body, format="json").status_code in (401, 403)


def test_a_peer_on_another_build_blocks_the_pass_with_the_reason(peer, monkeypatch):
    real = peer.exports
    monkeypatch.setattr(peer, "exports", lambda **options: {**real(), "bundle_schema_version": 999})

    run = sync.sync_all(budget_seconds=60)[0]

    assert run.status == SyncRun.Status.BLOCKED and "schema" in run.note.lower()


# --- what a person sees ---------------------------------------------------------


@pytest.fixture
def staff_client():
    from django.contrib.auth import get_user_model
    from django.test import Client

    user = get_user_model().objects.create_user("editor", "editor@example.test", "pw")
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    client = Client()
    client.force_login(user)
    return client


def test_the_top_bar_says_how_the_sync_stands(staff_client, settings):
    page = staff_client.get("/removed/").content.decode()
    assert "sync-chip sync-attention" in page and "prod: never" in page  # never ran yet

    SyncRun.objects.create(peer="prod", status=SyncRun.Status.DONE, finished_at=timezone.now())
    assert "sync-chip sync-ok" in staff_client.get("/removed/").content.decode()

    settings.SYNC_PEERS = []
    assert "sync-chip" not in staff_client.get("/removed/").content.decode()


def test_a_person_settles_a_conflict_from_the_dashboard(staff_client):
    edition = build_edition(slug="settled-en", status=Edition.Status.PUBLISHED)
    SyncPeerEdition.objects.create(
        peer="prod",
        edition_id=edition.id,
        slug=edition.slug,
        base="0" * 64,
        ours="a" * 64,
        theirs="b" * 64,
        state=SyncPeerEdition.State.CONFLICT,
    )
    SyncRun.objects.create(
        peer="prod",
        status=SyncRun.Status.DONE,
        finished_at=timezone.now(),
        summary={"conflicts": ["settled-en"], "pulled": ["x", "y"]},
    )

    page = staff_client.get("/").content.decode()
    assert 'id="peer-sync"' in page and "Take prod's" in page and "2 pulled" in page

    staff_client.post(
        "/sync/", {"action": "keep-theirs", "peer": "prod", "edition_id": str(edition.id)}
    )

    row = SyncPeerEdition.objects.get(slug="settled-en")
    # ours is now the agreement, so only theirs differs from it: the next pass pulls theirs
    assert row.state == SyncPeerEdition.State.SYNCED and row.base == "a" * 64


def test_a_held_removal_can_keep_the_other_copies(staff_client):
    edition = build_edition(slug="regretted-en")
    tombstone = purge_edition(edition, reason=RemovalReason.MISTAKE, force=True)

    page = staff_client.get("/removed/").content.decode()
    assert "Reaches the other copies" in page and "Keep the other copies" in page
    # a person thinks it over before keeping the copies
    EditionTombstone.objects.filter(id=tombstone.id).update(
        purged_at=timezone.now() - timedelta(minutes=10)
    )

    staff_client.post(
        "/sync/", {"action": "keep-copies", "tombstone_id": str(tombstone.id), "back": "removed"}
    )

    tombstone.refresh_from_db()
    assert tombstone.spread is False
    assert (
        "The other environments keep their copies."
        in staff_client.get("/removed/").content.decode()
    )


# --- publishing what is ready ---------------------------------------------------------


@pytest.fixture
def ready_sweep(monkeypatch):
    """What the sweep would hand to publication, without a product API."""

    from almonium_studio.publishing import release_state

    sent: list[str] = []
    monkeypatch.setattr(
        release_state,
        "queue_bulk_publications",
        lambda editions: sent.extend(edition.slug for edition in editions) or editions,
    )
    return sent


def test_a_ready_edition_is_published_by_itself_unless_switched_off(ready_sweep, monkeypatch):
    from almonium_studio.publishing import release_state

    ready = build_edition(slug="ready-en")
    monkeypatch.setattr(release_state, "editions_to_publish", lambda: [ready])

    release_state.set_auto_publish(True)
    release_state.publish_ready_automatically()
    assert ready_sweep == ["ready-en"]

    release_state.set_auto_publish(False, by="editor")
    release_state.publish_ready_automatically()
    assert ready_sweep == ["ready-en"]  # nothing more
    assert release_state.publish_switch().changed_by == "editor"


def test_an_edition_unpublished_by_hand_stays_down_and_so_do_its_derived(ready_sweep, monkeypatch):
    from almonium_studio.publishing import release_state

    source = build_edition(slug="taken-down-en")
    derived = build_edition(
        slug="taken-down-uk",
        source_edition=source,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
    )
    other = build_edition(slug="other-en")
    Edition.objects.filter(id=source.id).update(keep_unpublished=True)
    monkeypatch.setattr(release_state, "editions_to_publish", lambda: [source, derived, other])
    release_state.set_auto_publish(True)

    release_state.publish_ready_automatically()

    assert ready_sweep == ["other-en"]


def test_unpublishing_by_hand_marks_the_edition_to_stay_down(monkeypatch):
    from almonium_studio.publishing import tasks as publishing_tasks

    edition = build_edition(slug="unpublished-en", status=Edition.Status.PUBLISHED)
    monkeypatch.setattr(publishing_tasks, "withdraw_from_almonium", lambda item: True)

    publishing_tasks.unpublish_edition.run(str(edition.id))

    edition.refresh_from_db()
    assert edition.status == Edition.Status.READY and edition.keep_unpublished is True


def test_the_dashboard_switches_auto_publish(staff_client):
    from almonium_studio.publishing.release_state import publish_switch, set_auto_publish

    set_auto_publish(True)
    assert "Turn auto-publish off" in staff_client.get("/").content.decode()

    staff_client.post("/sync/", {"action": "auto-publish-off"})

    assert publish_switch().auto_publish is False
    assert "Turn auto-publish on" in staff_client.get("/").content.decode()


DECISION = {
    "workSlug": "frankenstein",
    "chosen": {"pageUrl": "https://commons.wikimedia.org/wiki/File:F.jpg", "mime": "image/jpeg"},
    "focusX": 50,
    "focusY": 40,
    "reason": "The frontispiece.",
    "model": "claude-sonnet-5-5",
}


@pytest.mark.django_db
def test_a_cover_decision_is_pushed_once_and_again_only_when_it_is_decided_anew(peer, settings):
    from almonium_studio.extras import covers

    settings.SYNC_PUSH = True
    covers.keep(DECISION)
    covers.keep({**DECISION, "workSlug": "dracula"})
    peer.refuses = {"dracula"}

    run = sync.sync_with("prod")

    assert [row["decision"]["workSlug"] for row in peer.covers] == ["frankenstein"]
    assert run.summary["covers_sent"] == ["frankenstein"]
    assert run.summary["covers_failed"] == ["dracula"]

    peer.refuses = set()
    sync.sync_with("prod")
    sync.sync_with("prod")
    assert [row["decision"]["workSlug"] for row in peer.covers] == ["frankenstein", "dracula"]

    covers.keep({**DECISION, "reason": "A better one."})
    sync.sync_with("prod")
    assert peer.covers[-1]["decision"]["reason"] == "A better one."


@pytest.mark.django_db
def test_a_side_that_only_pulls_pushes_no_cover_decision(peer):
    from almonium_studio.extras import covers

    covers.keep(DECISION)
    sync.sync_with("prod")
    assert not hasattr(peer, "covers")


@pytest.mark.django_db
def test_a_received_cover_decision_is_kept_and_told_without_asking_a_model(monkeypatch):
    from django.urls import reverse

    from almonium_studio.catalog.models import CoverDecision
    from almonium_studio.extras import covers

    told = []
    monkeypatch.setattr(covers, "tell", lambda decision: told.append(decision) or "APPROVED")
    client = APIClient()
    url = reverse("promotion-cover-decisions")
    row = {"decision": DECISION, "decided_at": "2026-11-28T10:00:00+00:00"}

    assert client.post(url, row, format="json").status_code in (401, 403)
    first = client.post(url, row, format="json", **AUTH)
    again = client.post(url, row, format="json", **AUTH)
    bad = client.post(url, {"decision": {}}, format="json", **AUTH)

    assert first.json() == {"taken": True, "status": "APPROVED"}
    assert again.json()["taken"] is False and bad.status_code == 400
    assert told == [DECISION]
    assert CoverDecision.objects.get().work_slug == "frankenstein"


@pytest.mark.django_db
def test_a_cover_decision_goes_to_the_peers_the_moment_it_is_made(peer, settings, monkeypatch):
    from almonium_studio.extras import covers

    covers.keep(DECISION)
    sync.send_cover_decisions()
    assert not hasattr(peer, "covers")  # a side that only pulls sends nothing

    settings.SYNC_PUSH = True
    sync.send_cover_decisions()
    sync.send_cover_decisions()
    assert [row["decision"]["workSlug"] for row in peer.covers] == ["frankenstein"]

    monkeypatch.setattr(sync, "promotion_target", lambda name: 1 / 0)
    covers.keep({**DECISION, "workSlug": "dracula"})
    sync.send_cover_decisions()  # an unreachable peer never fails the decision


@pytest.mark.django_db
def test_a_lost_resplit_of_a_published_edition_is_queued_again(monkeypatch):
    """2 December 2026: paragraphs of 29 published translations were rewritten and never split
    again; production then refused to publish one of them."""

    from almonium_studio.catalog import tasks
    from almonium_studio.catalog.models import PipelineRun
    from almonium_studio.publishing import release_state

    queued = []
    monkeypatch.setattr(
        tasks.refresh_edition_after_revision, "delay", lambda edition_id: queued.append(edition_id)
    )
    edited = build_edition(slug="edited-en", status=Edition.Status.PUBLISHED)
    split = build_edition(slug="split-en", status=Edition.Status.PUBLISHED)
    draft = build_edition(slug="draft-en", status=Edition.Status.DRAFT)
    for book in (edited, split, draft):
        book.blocks.update(sentences=[{"id": "s1", "start": 0, "end": 3}])
    edited.blocks.filter(id=edited.blocks.first().id).update(sentences=[])
    draft.blocks.update(sentences=[])  # not split yet, and not meant to be

    assert release_state.resplit_unsplit() == ["edited-en"]
    assert queued == [str(edited.id)]

    # a re-split under way is left to finish
    PipelineRun.objects.create(edition=edited, stage=PipelineRun.Stage.SENTENCES)
    assert release_state.resplit_unsplit() == []


@pytest.mark.parametrize("supports_references", [False, True])
def test_push_reuses_a_source_already_in_sync(peer, settings, monkeypatch, supports_references):
    settings.SYNC_PUSH = True
    source = build_edition(slug="reference-en", status=Edition.Status.PUBLISHED)
    translation = build_edition(
        slug="reference-uk",
        work=source.work,
        source_edition=source,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        status=Edition.Status.PUBLISHED,
    )
    peer.hold(source)
    capabilities = peer.capabilities
    monkeypatch.setattr(
        peer,
        "capabilities",
        lambda slugs: {
            **capabilities(slugs),
            "source_references": supports_references,
            "editions": {item["slug"]: item for item in peer.editions.values()},
        },
    )
    push = peer.push

    def inspect(bundle, **options):
        manifest = manifest_of(bundle)
        editions = [item["edition"]["slug"] for item in manifest["editions"]]
        if supports_references:
            assert editions == [translation.slug]
            assert [item["slug"] for item in manifest["source_references"]] == [source.slug]
        else:
            assert editions == [source.slug, translation.slug]
            assert "source_references" not in manifest
        return push(bundle, **options)

    monkeypatch.setattr(peer, "push", inspect)
    run = sync.sync_all(budget_seconds=60)[0]
    assert run.summary["pushed"] == [translation.slug]


def test_sync_retries_once_with_the_full_snapshot_if_inventory_goes_stale(
    peer, settings, monkeypatch
):
    from almonium_studio.publishing import promotion

    settings.SYNC_PUSH = True
    edition = build_edition(slug="stale-piece-en", status=Edition.Status.PUBLISHED)
    first = edition.chapters.get()
    edition.chapters.create(sequence=2, title="Unchanged chapter")
    peer.hold(edition)
    inventory = promotion.piece_inventory(edition.slug, reader=True)
    edition.blocks.filter(chapter=first).update(text="Changed while the server was behind.")
    expected = sync.compute_fingerprint(edition)
    capabilities = peer.capabilities
    monkeypatch.setattr(
        peer,
        "capabilities",
        lambda slugs: {
            **capabilities(slugs),
            "reader_piece_schema_version": reader_copy.READER_PIECE_SCHEMA,
            "editions": {edition.slug: {"id": str(edition.id)}},
        },
    )
    monkeypatch.setattr(peer, "piece_inventory", lambda slug, **options: inventory, raising=False)
    versions = []

    def push(bundle, *, file_name, publish):
        version = manifest_of(bundle)["bundle_schema_version"]
        versions.append(version)
        if version == reader_copy.READER_PIECE_SCHEMA:
            raise promotion.PieceConflict("The destination's pieces changed.")
        return _acknowledge(bundle)

    monkeypatch.setattr(peer, "push", push)
    run = sync.sync_all(budget_seconds=60)[0]

    assert versions == [reader_copy.READER_PIECE_SCHEMA, reader_copy.READER_SCHEMA]
    assert run.summary["pushed"] == [edition.slug]
    assert SyncPeerEdition.objects.get(peer="prod", edition_id=edition.id).base == expected
