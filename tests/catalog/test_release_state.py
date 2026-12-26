import uuid
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    ContentBlockRevision,
    Edition,
    EditionArtifact,
    PipelineRun,
    Work,
)
from almonium_studio.publishing.gate import publication_input_hash
from almonium_studio.publishing.release_state import listing_release_state, release_rows

pytestmark = pytest.mark.django_db

LONG_AGO = timezone.now() - timedelta(days=2)


@pytest.fixture
def published():
    work = Work.objects.create(slug="release", title="Book", author="Ada", original_language="en")
    original = Edition.objects.create(
        work=work,
        slug="release-en",
        title="Book",
        author="Ada",
        language="en",
        parallel_role="canonical",
        status="published",
        published_at=LONG_AGO,
        source_sha256="a" * 64,
    )
    adapted = Edition.objects.create(
        work=work,
        slug="release-en-b2",
        title="Book",
        author="Ada",
        language="en",
        cefr_level="B2",
        edition_type="adaptation",
        source_edition=original,
        parallel_role="parallel",
        status="published",
        published_at=LONG_AGO,
        source_sha256="b" * 64,
    )
    for edition in (original, adapted):
        chapter = Chapter.objects.create(edition=edition, sequence=1, title="I")
        ContentBlock.objects.create(
            edition=edition, chapter=chapter, block_id="c1.p1", sequence=1, text="Hello."
        )
        PipelineRun.objects.create(
            edition=edition,
            stage="publish",
            status="succeeded",
            idempotency_key=f"{edition.id}:publish",
            processor_version="t",
            input_hash=publication_input_hash(edition),
        )
    return original, adapted


@pytest.fixture
def staging(monkeypatch):
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TARGETS", "staging=https://staging.example")
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TOKEN_STAGING", "t")


def promote(edition, target, status="succeeded", when=LONG_AGO):
    run = PipelineRun.objects.create(
        edition=edition,
        stage="promote",
        status=status,
        idempotency_key=f"{edition.id}:promote:{target}:{uuid.uuid4().hex}",
        processor_version="t",
        input_hash="",
        summary={"target": target, "publish": True},
        finished_at=when if status == "succeeded" else None,
    )
    PipelineRun.objects.filter(pk=run.pk).update(created_at=when)
    return run


def tokens(edition):
    return [
        (token.target, token.state) for token in listing_release_state([edition])[edition.id].tokens
    ]


def correct(edition):
    block = edition.blocks.get()
    ContentBlockRevision.objects.create(
        edition=edition,
        block=block,
        stable_block_id=block.block_id,
        previous_text=block.text,
        revised_text="Hullo.",
    )


def test_local_row_is_current_until_published_metadata_changes(published):
    original, adapted = published
    (row,) = release_rows(adapted)
    assert (row["target"], row["state"], row["metadata_behind"]) == ("here", "current", False)

    correct(adapted)
    (row,) = release_rows(adapted)
    # The text is read live, so a correction alone leaves this environment current.
    assert (row["state"], row["corrections"]) == ("current", 1)

    adapted.title = "Book, adapted"
    adapted.save()
    (row,) = release_rows(adapted)
    assert (row["state"], row["metadata_behind"]) == ("behind", True)
    assert listing_release_state([adapted])[adapted.id].metadata_behind is True


def test_promotion_target_falls_behind_when_the_chain_changes(published, staging):
    original, adapted = published
    promote(adapted, "staging")
    rows = {row["target"]: row for row in release_rows(adapted)}
    assert rows["staging"]["state"] == "current"
    assert rows["staging"]["published_there"] is True
    assert tokens(adapted) == [("staging", "current")]

    # A correction to the source travels in the adaptation's bundle too.
    correct(original)
    EditionArtifact.objects.create(
        edition=adapted, kind="lexical_profile", input_hash="x", processor_version="v"
    )
    rows = {row["target"]: row for row in release_rows(adapted)}
    assert (
        rows["staging"]["state"],
        rows["staging"]["corrections"],
        rows["staging"]["artifacts"],
    ) == (
        "behind",
        1,
        1,
    )
    assert tokens(adapted) == [("staging", "behind")]

    promote(adapted, "staging", when=timezone.now())
    rows = {row["target"]: row for row in release_rows(adapted)}
    assert rows["staging"]["state"] == "current"
    assert tokens(adapted) == [("staging", "current")]


def test_configured_targets_and_pending_or_failed_promotions_are_listed(published, monkeypatch):
    original, adapted = published
    monkeypatch.setattr(
        "almonium_studio.publishing.promotion.promotion_targets",
        lambda: [type("T", (), {"name": name})() for name in ("production", "staging")],
    )
    promote(adapted, "staging", status="failed", when=timezone.now())
    promote(adapted, "production", status="queued", when=timezone.now())
    rows = {row["target"]: row for row in release_rows(adapted)}
    assert rows["production"]["state"] == "running"
    assert rows["staging"]["state"] == "never"
    assert rows["staging"]["run"].status == "failed"
    # The listing says the same in token form: configured targets first.
    assert tokens(adapted) == [("production", "queued"), ("staging", "failed")]
    (state,) = listing_release_state([adapted]).values()
    assert state.tokens[1].title.startswith("The last promotion to staging failed")


def test_a_target_that_is_no_longer_configured_is_history_only(client, published, monkeypatch):
    """Staging stopped being a target; its old promotions asked for a button that did nothing."""

    monkeypatch.delenv("ALMONIUM_STUDIO_PROMOTION_TARGETS", raising=False)
    original, adapted = published
    promote(adapted, "staging")
    correct(adapted)
    assert [row["target"] for row in release_rows(adapted)] == ["here"]
    assert tokens(adapted) == []

    client.force_login(get_user_model().objects.create_user(username="staff", is_staff=True))
    page = client.get(reverse("catalog:edition-detail", args=[adapted.id]))
    assert page.context["release_behind"] == 0
    html = page.content.decode()
    assert "Promote to staging" not in html
    assert "to staging" in html  # the promotion stays in the panel's list


def test_a_list_reads_the_counts_of_its_editions_once(
    published, django_assert_max_num_queries, monkeypatch
):
    """The key of a listed edition is the key it has alone, and more books ask no more queries."""

    original, adapted = published
    for edition in published:
        for kind, payload in (
            ("word_counts", {"profile": {"wordsFor95": 3000}}),
            ("spelling", {"spelling": "en-US", "counts": {"en-US": 9}}),
        ):
            EditionArtifact.objects.create(
                edition=edition, kind=kind, input_hash=kind, processor_version="v", payload=payload
            )
    alone = {e.id: publication_input_hash(e) for e in Edition.objects.all()}
    listed = list(Edition.objects.select_related("work", "source_edition"))
    states = listing_release_state(listed)
    with django_assert_max_num_queries(0):
        assert {e.id: publication_input_hash(e) for e in listed} == alone
    # Published before their words were counted, so both are behind.
    assert all(state.metadata_behind for state in states.values())


def test_tokens_wait_for_approval_unless_something_already_went_out(published, monkeypatch):
    original, adapted = published
    monkeypatch.setattr(
        "almonium_studio.publishing.promotion.promotion_targets",
        lambda: [type("T", (), {"name": "staging"})()],
    )
    Edition.objects.filter(pk=adapted.pk).update(status="review")
    adapted.refresh_from_db()
    assert tokens(adapted) == []
    Edition.objects.filter(pk=adapted.pk).update(status="ready")
    adapted.refresh_from_db()
    assert tokens(adapted) == [("staging", "never")]
    # Sent back to review after a promotion: staging still holds a copy.
    promote(adapted, "staging")
    Edition.objects.filter(pk=adapted.pk).update(status="review")
    adapted.refresh_from_db()
    assert tokens(adapted) == [("staging", "current")]


def test_edition_page_and_dashboard_flag_what_is_behind(client, published, staging):
    original, adapted = published
    promote(adapted, "staging")
    correct(adapted)
    adapted.title = "Book, adapted"
    adapted.save()
    client.force_login(get_user_model().objects.create_user(username="staff", is_staff=True))

    page = client.get(reverse("catalog:edition-detail", args=[adapted.id]))
    assert page.status_code == 200
    assert page.context["release_behind"] == 2
    html = page.content.decode()
    assert "Readers are behind in 2 places" in html
    assert "Update in Almonium" in html
    assert "Promote to staging" in html

    dashboard = client.get(reverse("catalog:dashboard")).content.decode()
    assert "Metadata behind" in dashboard
    assert '<span class="promotion-dot"></span>staging behind</a>' in dashboard
    assert "1 behind on staging" in dashboard


def test_failed_publish_is_shown_where_it_was_queued(client, published):
    original, adapted = published
    adapted.title = "Book, adapted"
    adapted.save()
    PipelineRun.objects.create(
        edition=adapted,
        stage="publish",
        status="failed",
        idempotency_key=f"{adapted.id}:publish:again",
        processor_version="t",
        input_hash=publication_input_hash(adapted),
        error="Almonium publication failed: connection refused.",
    )
    (row,) = release_rows(adapted)
    assert (row["state"], row["metadata_behind"]) == ("behind", True)
    assert row["run"].error == "Almonium publication failed: connection refused."

    client.force_login(get_user_model().objects.create_user(username="staff", is_staff=True))
    page = client.get(reverse("catalog:edition-detail", args=[adapted.id]))
    html = page.content.decode()
    assert "The last metadata update failed: Almonium publication failed" in html
    assert "Last attempt failed: Almonium publication failed" in html
    assert "Update again" in html


def test_failed_first_publish_is_shown_on_a_ready_edition(client, published, monkeypatch):
    original, _ = published
    original.status = "ready"
    original.published_at = None
    original.save()
    monkeypatch.setattr("almonium_studio.catalog.views.publication_blocker", lambda e: "")
    monkeypatch.setattr("almonium_studio.publishing.views.publication_blocker", lambda e: "")
    original.pipeline_runs.all().delete()
    PipelineRun.objects.create(
        edition=original,
        stage="publish",
        status="failed",
        idempotency_key=f"{original.id}:publish",
        processor_version="t",
        input_hash=publication_input_hash(original),
        error="Almonium publication failed: connection refused.",
    )
    (row,) = release_rows(original)
    assert (row["state"], row["run"].status) == ("unpublished", "failed")

    client.force_login(get_user_model().objects.create_user(username="staff", is_staff=True))
    html = client.get(reverse("catalog:edition-detail", args=[original.id])).content.decode()
    assert "The last publication failed: Almonium publication failed" in html
    assert "Publish again" in html


def test_pending_publish_holds_the_button(published):
    original, adapted = published
    PipelineRun.objects.create(
        edition=adapted,
        stage="publish",
        status="queued",
        idempotency_key=f"{adapted.id}:publish:queued",
        processor_version="t",
        input_hash="x",
    )
    (row,) = release_rows(adapted)
    assert (row["state"], row["run"]) == ("running", None)


def test_the_catalogue_catches_a_target_up_on_everything_it_is_behind_on(
    client, published, monkeypatch
):
    original, adapted = published
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TARGETS", "staging=https://staging.example")
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TOKEN_STAGING", "t")
    queued = []
    monkeypatch.setattr(
        "almonium_studio.publishing.tasks.promote_edition.delay",
        lambda run_id, publish=False: queued.append((run_id, publish)),
    )
    # A third, never-promoted edition stays where it is.
    fresh = Edition.objects.create(
        work=original.work,
        slug="release-fr",
        title="Livre",
        language="fr",
        parallel_role="standalone",
        status="ready",
        source_sha256="c" * 64,
    )
    client.force_login(get_user_model().objects.create_user(username="staff", is_staff=True))
    dashboard = client.get(reverse("catalog:dashboard")).content.decode()
    assert "3 to promote, all new" in dashboard
    assert "Promote 3 to staging" in dashboard

    # The original was promoted without publication and corrected since; the
    # adaptation's last attempt, which asked for publication, failed.
    run = promote(original, "staging")
    PipelineRun.objects.filter(pk=run.pk).update(summary={"target": "staging", "publish": False})
    correct(original)
    promote(adapted, "staging")
    promote(adapted, "staging", status="failed", when=timezone.now())
    dashboard = client.get(reverse("catalog:dashboard")).content.decode()
    assert "3 to promote (1 new, 2 behind)" in dashboard
    assert "Update 2 existing" in dashboard

    response = client.post(reverse("catalog:promote-behind"), {"target": "staging"}, follow=True)
    assert "2 promotions to staging queued: release-en, release-en-b2" in response.content.decode()
    runs = {
        str(run.edition_id): run
        for run in PipelineRun.objects.filter(stage="promote", status="queued")
    }
    assert set(runs) == {str(original.id), str(adapted.id)}
    assert [run_id for run_id, _ in queued] == [
        str(runs[str(original.id)].id),
        str(runs[str(adapted.id)].id),
    ]
    assert runs[str(original.id)].summary["publish"] is False
    assert runs[str(adapted.id)].summary["publish"] is True
    assert not PipelineRun.objects.filter(edition=fresh, stage="promote").exists()
    # Both rows now follow their run, and only the never-promoted edition remains.
    dashboard = client.get(reverse("catalog:dashboard")).content.decode()
    assert dashboard.count('<span class="run-stage"><span>Promotion</span>') == 2
    assert "Promote 1 to staging" in dashboard
    assert "Update 2 existing" not in dashboard

    response = client.post(reverse("catalog:promote-behind"), {"target": "nowhere"}, follow=True)
    assert "Choose a configured promotion target." in response.content.decode()


def test_promotion_sync_promotes_all_with_publish_and_checks_or_pulls_remote_changes(
    client, published, monkeypatch
):
    from almonium_studio.publishing.promotion import BUNDLE_SCHEMA_VERSION, catalog_migration

    original, adapted = published
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TARGETS", "staging=https://staging.example")
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TOKEN_STAGING", "t")
    queued_promote = []
    queued_pull = []
    monkeypatch.setattr(
        "almonium_studio.publishing.tasks.promote_edition.delay",
        lambda run_id, publish=False: queued_promote.append((run_id, publish)),
    )
    monkeypatch.setattr(
        "almonium_studio.publishing.tasks.pull_from_target.delay",
        lambda target_name, slugs: queued_pull.append((target_name, slugs)),
    )
    client.force_login(get_user_model().objects.create_user(username="staff", is_staff=True))

    # Promote all sends never-promoted editions with publish=True by default, sources first.
    response = client.post(
        reverse("catalog:promotion-sync"),
        {"target": "staging", "action": "promote-all"},
        follow=True,
    )
    assert "2 promotions to staging queued: release-en, release-en-b2" in response.content.decode()
    assert [publish for _, publish in queued_promote] == [True, True]

    # Check staging reports editions only on staging and editions edited more recently there.
    future = (timezone.now() + timedelta(hours=1)).isoformat()
    listing = {
        "bundle_schema_version": BUNDLE_SCHEMA_VERSION,
        "catalog_migration": catalog_migration(),
        "origin": "staging",
        "editions": [
            {
                "slug": original.slug,
                "id": str(original.id),
                "status": "published",
                "source_edition": None,
                "changed_at": future,
            },
            {
                "slug": "remote-only-de",
                "id": str(uuid.uuid4()),
                "status": "published",
                "source_edition": None,
                "changed_at": future,
            },
        ],
    }
    monkeypatch.setattr(
        "almonium_studio.publishing.promotion_client.PromotionClient.exports",
        lambda self: listing,
    )
    response = client.post(
        reverse("catalog:promotion-sync"),
        {"target": "staging", "action": "check"},
        follow=True,
    )
    html = response.content.decode()
    assert "Pull before pushing" in html
    assert "remote-only-de" in html and "Only on staging" in html
    assert "Newer on staging" in html
    assert "Pull 2 from staging" in html

    # Pulling queues the background task and clears the cached warning.
    response = client.post(
        reverse("catalog:promotion-sync"),
        {"target": "staging", "action": "pull"},
        follow=True,
    )
    assert queued_pull == [("staging", ["release-en", "remote-only-de"])]
    assert "Pulling 2 editions from staging in the background" in response.content.decode()


def test_check_target_sync_does_not_flag_a_source_just_pushed_via_its_adaptation(
    published, monkeypatch
):
    from almonium_studio.publishing.promotion import (
        BUNDLE_SCHEMA_VERSION,
        catalog_migration,
        export_listing,
        promotion_target,
    )
    from almonium_studio.publishing.release_state import check_target_sync

    original, adapted = published
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TARGETS", "staging=https://staging.example")
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TOKEN_STAGING", "t")

    # An unmodified imported edition reports changed_at=None in export_listing.
    now = timezone.now()
    Edition.objects.filter(pk=original.pk).update(promoted_at=now, updated_at=now)
    listing_here = {item["slug"]: item for item in export_listing()["editions"]}
    assert listing_here[original.slug]["changed_at"] is None

    # Even if an older staging reports updated_at from the import, a succeeded promotion
    # of its derived edition credits the source edition so it is not flagged as newer.
    promote(adapted, "staging", status="succeeded", when=now)
    remote = {
        "bundle_schema_version": BUNDLE_SCHEMA_VERSION,
        "catalog_migration": catalog_migration(),
        "origin": "staging",
        "editions": [
            {
                "slug": original.slug,
                "id": str(original.id),
                "status": "published",
                "source_edition": None,
                "changed_at": now.isoformat(),
            }
        ],
    }
    monkeypatch.setattr(
        "almonium_studio.publishing.promotion_client.PromotionClient.exports",
        lambda self: remote,
    )
    result = check_target_sync(promotion_target("staging"))
    assert result["newer_on_target"] == []
    assert result["only_on_target"] == []


def test_publish_ready_queues_ready_editions_sources_first_and_skips_blocked(
    client, published, monkeypatch
):
    from almonium_studio.publishing.release_state import editions_to_publish

    original, adapted = published
    Edition.objects.filter(pk__in=[original.pk, adapted.pk]).update(
        status="ready", published_at=None
    )
    monkeypatch.setattr(
        "almonium_studio.publishing.gate.publication_blocker",
        lambda edition, allow_unpublished_source=False: "",
    )
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.publication_blocker",
        lambda edition, allow_unpublished_source=False: "",
    )
    monkeypatch.setattr(
        "almonium_studio.publishing.tasks.publication_blocker",
        lambda edition, allow_unpublished_source=False: "",
    )
    monkeypatch.setattr(
        "almonium_studio.translations.tasks.publication_blocker",
        lambda edition, allow_unpublished_source=False: "",
    )
    assert [ed.slug for ed in editions_to_publish()] == [original.slug, adapted.slug]

    triggered = []
    monkeypatch.setattr(
        "almonium_studio.publishing.tasks.publish_ready_editions.delay",
        lambda: triggered.append(True),
    )
    client.force_login(get_user_model().objects.create_user(username="staff", is_staff=True))

    dashboard = client.get(reverse("catalog:dashboard")).content.decode()
    assert "Publish 2 to Almonium" in dashboard

    response = client.post(reverse("catalog:publish-ready"), follow=True)
    assert triggered == [True]
    assert (
        "Queued publication of all ready editions to Almonium in the background."
        in response.content.decode()
    )
