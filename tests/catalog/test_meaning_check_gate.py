"""A level is published once its meaning check has read it as it stands (publishing/gate.py)."""

from __future__ import annotations

import logging
from datetime import timedelta

import pytest
from django.utils import timezone

from almonium_studio.catalog.models import Edition, PipelineRun, Work
from almonium_studio.levels import adaptation_quality, fidelity_audit
from almonium_studio.publishing import gate, release_state

pytestmark = pytest.mark.django_db


@pytest.fixture
def level(monkeypatch):
    """A ready B2 level that passed everything else, and its audit in the test's hands."""

    work = Work.objects.create(slug="island", title="Island", author="A", visibility="public")
    source = Edition.objects.create(work=work, slug="island-en", language="en", status="published")
    edition = Edition.objects.create(
        work=work,
        slug="island-en-b2",
        language="en",
        status="ready",
        edition_type=Edition.EditionType.ADAPTATION,
        source_edition=source,
    )
    edition.audit = {
        "fidelity_audit_state": "current",
        "fidelity_open_findings": 0,
        "fidelity_audit_run": None,
    }
    monkeypatch.setattr(fidelity_audit, "audit_context", lambda _: edition.audit)
    monkeypatch.setattr(adaptation_quality, "adaptation_target", lambda _: "B2")
    return edition


def test_a_level_read_as_it_stands_with_nothing_serious_open_may_go(level):
    assert gate.meaning_check_blocker(level) == ""


@pytest.mark.parametrize("state", ["none", "stale", "queued", "running", "failed"])
def test_a_level_waits_for_a_check_that_has_not_read_it_as_it_stands(level, state):
    level.audit["fidelity_audit_state"] = state
    assert gate.meaning_check_blocker(level) == gate.MEANING_NOT_CHECKED


def test_a_serious_finding_holds_a_level(level):
    level.audit["fidelity_open_findings"] = 2
    assert gate.meaning_check_blocker(level).startswith("2 serious finding(s)")


def test_what_is_published_or_was_judged_elsewhere_is_not_held(level, monkeypatch):
    level.audit["fidelity_audit_state"] = "stale"
    level.status = Edition.Status.PUBLISHED
    assert gate.meaning_check_blocker(level) == ""
    level.status = Edition.Status.READY
    level.reader_supplements = {"provisional_level": False}
    assert gate.meaning_check_blocker(level) == ""
    level.reader_supplements = None
    monkeypatch.setattr(adaptation_quality, "adaptation_target", lambda _: None)
    assert gate.meaning_check_blocker(level) == ""


def test_a_level_brought_over_from_another_studio_waits_like_any_other(level):
    """Hemsöborna's B1 was published eight minutes into its check, by this mark alone."""

    level.audit["fidelity_audit_state"] = "running"
    level.promoted_from = "staging.books.almonium.com"
    assert gate.meaning_check_blocker(level) == gate.MEANING_NOT_CHECKED


@pytest.fixture
def asked(monkeypatch):
    """The editions a meaning check was queued for."""

    queued = []
    monkeypatch.setattr(fidelity_audit, "queue_edition_audit", queued.append)
    monkeypatch.setattr(
        gate, "publication_blocker", lambda edition, **_: gate.meaning_check_blocker(edition)
    )
    return queued


def test_the_sweep_asks_for_the_check_nobody_asked_for(level, asked):
    level.audit["fidelity_audit_state"] = "stale"
    release_state.ask_for_missing_meaning_checks()
    assert asked == [level.id]


@pytest.mark.parametrize("state", ["queued", "running", "current"])
def test_the_sweep_leaves_a_check_under_way_alone(level, asked, state):
    level.audit["fidelity_audit_state"] = state
    release_state.ask_for_missing_meaning_checks()
    assert asked == []


def test_a_level_that_lacks_something_else_gets_no_check(level, asked, monkeypatch):
    level.audit["fidelity_audit_state"] = "stale"
    monkeypatch.setattr(gate, "publication_blocker", lambda edition, **_: "Too hard.")
    release_state.ask_for_missing_meaning_checks()
    assert asked == []


def test_a_check_that_failed_is_asked_for_again_later_and_said_aloud(level, asked, caplog):
    run = PipelineRun(
        edition=level,
        stage=PipelineRun.Stage.ADAPT,
        error="TimeoutError",
        updated_at=timezone.now(),
    )
    level.audit |= {"fidelity_audit_state": "failed", "fidelity_audit_run": run}
    release_state.ask_for_missing_meaning_checks()
    assert asked == []
    run.updated_at = timezone.now() - release_state.MEANING_CHECK_REST - timedelta(minutes=1)
    with caplog.at_level(logging.ERROR):
        release_state.ask_for_missing_meaning_checks()
    assert asked == [level.id]
    assert "island-en-b2: its meaning check failed: TimeoutError" in caplog.text


def test_the_publishing_sweep_asks_before_it_publishes(level, asked, monkeypatch):
    level.audit["fidelity_audit_state"] = "stale"
    monkeypatch.setattr(release_state, "editions_to_publish", lambda: [])
    release_state.set_auto_publish(True)
    assert release_state.publish_ready_automatically() == []
    assert asked == [level.id]


# What a reader of a published level keeps while new wording is unchecked (gate.text_held).


@pytest.fixture
def published(level):
    """The level on the shelf, with a chapter of two paragraphs the check read an hour ago."""

    from almonium_studio.catalog.models import Chapter, ContentBlock

    level.status = Edition.Status.PUBLISHED
    level.save()
    chapter = Chapter.objects.create(edition=level, sequence=1, title="One")
    for sequence, text in enumerate(["She came home.", "He was out."], 1):
        ContentBlock.objects.create(
            edition=level,
            chapter=chapter,
            block_id=f"c1.p{sequence}",
            sequence=sequence,
            block_type="paragraph",
            text=text,
        )
    # the check finished after the text was made
    level.read = PipelineRun.objects.create(
        edition=level,
        stage=PipelineRun.Stage.ADAPT,
        processor_version=fidelity_audit.AUDIT_VERSION,
        status=PipelineRun.Status.SUCCEEDED,
        input_hash="read",
        idempotency_key="island-en-b2:read",
        summary={"kind": "edition"},
        finished_at=timezone.now() + timedelta(seconds=1),
    )
    level.audit["fidelity_audit_state"] = "stale"
    return level


def _rewrite(level, block_id="c1.p1", text="She came back home."):
    from almonium_studio.catalog.models import ContentBlockRevision

    block = level.blocks.get(block_id=block_id)
    revision = ContentBlockRevision.objects.create(
        edition=level,
        block=block,
        stable_block_id=block_id,
        previous_text=block.text,
        revised_text=text,
    )
    ContentBlockRevision.objects.filter(pk=revision.pk).update(
        created_at=timezone.now() + timedelta(minutes=1)
    )
    block.text = text
    block.save()


def _finding(level, code="fidelity_material", status="open"):
    from almonium_studio.catalog.models import TextQualityFinding

    return TextQualityFinding.objects.create(
        edition=level,
        block=level.blocks.get(block_id="c1.p1"),
        stable_block_id="c1.p1",
        input_hash="read",
        fingerprint=f"{code}:{status}",
        code=code,
        status=status,
        start_offset=0,
        end_offset=3,
        original_text="She",
        confidence=0.9,
        message="Not what the original says.",
    )


def test_a_published_level_nobody_rewrote_is_given_as_it_stands(published):
    """A chapter given another name leaves the check out of date and the words as they were."""

    assert gate.text_held(published) == ""


def test_a_rewritten_paragraph_keeps_readers_on_their_page_until_the_check_has_read_it(published):
    _rewrite(published)
    assert gate.text_held(published) == gate.NEW_WORDING_NOT_CHECKED
    published.audit["fidelity_audit_state"] = "running"
    assert gate.text_held(published) == gate.NEW_WORDING_NOT_CHECKED
    # read as it stands, or carried over a correction written in verbatim
    published.audit["fidelity_audit_state"] = "current"
    assert gate.text_held(published) == ""


def test_a_paragraph_put_in_after_the_check_is_new_wording_too(published):
    from almonium_studio.catalog.models import ContentBlock

    block = ContentBlock.objects.create(
        edition=published,
        chapter=published.chapters.get(),
        block_id="c1.p3",
        sequence=3,
        block_type="paragraph",
        text="Nobody had read this.",
    )
    ContentBlock.objects.filter(pk=block.pk).update(
        created_at=timezone.now() + timedelta(minutes=1)
    )
    assert gate.text_held(published) == gate.NEW_WORDING_NOT_CHECKED


def test_a_revision_that_changed_no_word_holds_nothing(published):
    _rewrite(published, text="She came home.")
    assert gate.text_held(published) == ""


def test_an_open_serious_finding_keeps_readers_on_their_page(published):
    published.audit["fidelity_audit_state"] = "current"
    _finding(published, code="fidelity_minor")
    _finding(published, status="applied")
    assert gate.text_held(published) == ""
    _finding(published)
    assert gate.text_held(published).startswith("1 serious finding(s)")


def test_only_a_published_level_checked_here_is_held(published, monkeypatch):
    _rewrite(published)
    _finding(published)
    published.reader_supplements = {"provisional_level": False}
    assert gate.text_held(published) == ""
    published.reader_supplements = None
    published.status = Edition.Status.READY
    assert gate.text_held(published) == ""
    published.status = Edition.Status.PUBLISHED
    monkeypatch.setattr(adaptation_quality, "adaptation_target", lambda _: None)
    assert gate.text_held(published) == ""
    assert gate.text_held(published.source_edition) == ""


def test_a_level_never_checked_here_is_not_held_for_its_edits(published):
    published.read.delete()
    _rewrite(published)
    assert gate.text_held(published) == ""


def test_the_sweep_asks_for_the_check_of_a_published_level_that_was_rewritten(published, asked):
    release_state.ask_for_missing_meaning_checks()
    assert asked == []
    _rewrite(published)
    release_state.ask_for_missing_meaning_checks()
    assert asked == [published.id]


def test_the_sweep_does_not_ask_twice_or_for_a_finding(published, asked):
    _rewrite(published)
    published.audit["fidelity_audit_state"] = "queued"
    release_state.ask_for_missing_meaning_checks()
    published.audit["fidelity_audit_state"] = "current"
    _finding(published)
    release_state.ask_for_missing_meaning_checks()
    assert asked == []


def test_a_serious_finding_put_right_by_hand_is_read_again_by_itself(published, asked):
    """The four levels of 26 December: the finding stayed open on the rewritten paragraph,
    the level read as held for the finding, and nothing asked the check to read the fix."""

    _finding(published)
    _rewrite(published)
    assert gate.text_held(published).startswith("1 serious finding(s)")
    release_state.ask_for_missing_meaning_checks()
    assert asked == [published.id]


def test_whoever_holds_a_page_keeps_it_and_whoever_holds_none_is_given_the_text(published, client):
    address = f"/api/v1/public/editions/{published.slug}/blocks/"
    assert client.get(address + "?kept=1").status_code == 200
    _rewrite(published)
    kept = client.get(address + "?kept=1")
    assert kept.status_code == 304
    assert kept.content == b""
    fresh = client.get(address)
    assert fresh.status_code == 200
    assert [row["text"] for row in fresh.json()] == ["She came back home.", "He was out."]


def test_a_pair_is_kept_when_either_side_is_held(published, client):
    source = published.source_edition
    address = f"/api/v1/public/editions/{source.slug}/parallel/{published.slug}/"
    _rewrite(published)
    assert client.get(address + "?kept=1").status_code == 304


def test_the_sweep_buys_no_check_for_a_book_marked_no_more_spending(published, asked):
    _rewrite(published)
    Work.objects.filter(pk=published.work_id).update(no_spending=True)
    release_state.ask_for_missing_meaning_checks()
    assert asked == []
    assert gate.text_held(published) == gate.NEW_WORDING_NOT_CHECKED
