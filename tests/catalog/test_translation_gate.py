"""A translation is read by both editors before a reader may have it, whoever ordered it."""

from datetime import timedelta

import pytest
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from almonium_studio.alignment.sentence_adjudication import PURPOSE
from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    Edition,
    ModelConfiguration,
    PipelineRun,
    PromptTemplate,
    TextQualityFinding,
    Work,
)
from almonium_studio.catalog.review_decisions import complete_review
from almonium_studio.productions import production
from almonium_studio.productions.production import (
    VERSION,
    check_translation,
    check_translations,
    queue_production,
)
from almonium_studio.publishing.gate import publication_blocker
from almonium_studio.translations.ai_translation import PROMPT_NAME
from almonium_studio.translations.tasks import publish_assessed_translation
from almonium_studio.translations.translation_gate import translation_blocker
from almonium_studio.translations.translation_jobs import continue_after_translation

pytestmark = pytest.mark.django_db
STUDIO = "almonium_studio"


@pytest.fixture(autouse=True)
def where_the_library_is(settings):
    settings.FACTORY_ENABLED = True
    settings.FACTORY_LIVE_FROM = []


@pytest.fixture(autouse=True)
def queued(monkeypatch):
    """The productions and the sentence splits that were asked for, in order."""

    log = []
    for module, name in (
        ("productions.tasks", "produce_edition"),
        ("catalog.tasks", "split_edition_sentences"),
    ):
        monkeypatch.setattr(f"{STUDIO}.{module}.{name}.delay", lambda *a, _n=name: log.append(_n))
    return log


@pytest.fixture
def source():
    work = Work.objects.create(slug="book", title="A book", author="Author", publication_year=1900)
    return Edition.objects.create(
        work=work,
        slug="book-en",
        title="A book",
        author="Author",
        language="en",
        status=Edition.Status.PUBLISHED,
        cefr_level="C1",
    )


def translation(source, *, status=Edition.Status.REVIEW, slug="book-uk", **fields):
    edition = Edition.objects.create(
        work=source.work,
        source_edition=source,
        slug=slug,
        title="Книга",
        author="Автор",
        language="uk",
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        parallel_role=Edition.ParallelRole.PARALLEL,
        literary_register=Edition.LiteraryRegister.values[0],
        status=status,
        cefr_level="C1",
        **fields,
    )
    chapter = Chapter.objects.create(edition=edition, sequence=1, title="1")
    edition.blocks.create(
        chapter=chapter, sequence=1, block_id="c1.p1", block_type="paragraph", text="Текст."
    )
    return edition


def reading(edition, *, at=None, **summary):
    run = PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.TRANSLATE,
        processor_version="translation-review-v3",
        input_hash="h",
        idempotency_key=f"review-{edition.slug}-{edition.pipeline_runs.count()}",
        status=PipelineRun.Status.SUCCEEDED,
        finished_at=at or timezone.now(),
        summary=summary,
    )
    if at:
        PipelineRun.objects.filter(pk=run.pk).update(created_at=at)
    return run


def finding(edition, *, both=True, code="fidelity_material", at=None):
    block = edition.blocks.first()
    made = TextQualityFinding.objects.create(
        edition=edition,
        block=block,
        code=code,
        message="Не те слово.",
        evidence={"agreement": "both" if both else "disputed"},
        input_hash="h",
        fingerprint=f"f{edition.text_quality_findings.count()}",
        confidence=0.9,
    )
    if at:
        TextQualityFinding.objects.filter(pk=made.pk).update(created_at=at)
    return made


def held_production(
    edition, *, finished, reason="1 serious finding(s) could not be corrected", causes=()
):
    return PipelineRun.objects.create(
        edition=edition.source_edition,
        stage=PipelineRun.Stage.ADAPT,
        processor_version=VERSION,
        input_hash="",
        idempotency_key=f"held-{edition.slug}",
        status=PipelineRun.Status.FAILED,
        finished_at=finished,
        summary={
            "editions": {edition.language: str(edition.pk)},
            "outcomes": {
                edition.language: {"outcome": "held", "reasons": [reason], "causes": list(causes)}
            },
        },
    )


@pytest.mark.parametrize("status", [Edition.Status.READY, Edition.Status.PUBLISHED])
def test_a_translation_nobody_has_read_is_not_published(source, status):
    edition = translation(source, status=status)
    assert "have to read" in publication_blocker(edition)

    reading(edition, partial=True)  # some chapters only
    assert "have to read" in publication_blocker(edition)

    reading(edition)
    assert translation_blocker(edition) == ""


def test_a_serious_finding_both_editors_stand_behind_holds_it(source):
    edition = translation(source, status=Edition.Status.READY)
    reading(edition)
    finding(edition, both=False)
    finding(edition, code="fidelity_minor")
    assert translation_blocker(edition) == ""

    serious = finding(edition)
    assert publication_blocker(edition).startswith("1 serious finding")
    serious.status = TextQualityFinding.Status.APPLIED
    serious.save()
    assert translation_blocker(edition) == ""


def test_a_light_copy_with_a_serious_finding_is_held_and_one_without_the_record_is_not(source):
    edition = translation(
        source, status=Edition.Status.PUBLISHED, reader_supplements={"provisional_level": None}
    )
    assert translation_blocker(edition) == ""
    finding(edition)
    assert publication_blocker(edition).startswith("1 serious finding")


def test_a_translation_written_again_after_its_reading_is_read_again(source):
    edition = translation(source, status=Edition.Status.READY)
    reading(edition, at=timezone.now() - timedelta(hours=2))
    assert translation_blocker(edition) == ""

    AIRun.objects.create(
        edition=edition,
        model_configuration=ModelConfiguration.objects.create(
            name="t", provider="codex", model="m", purpose="literary_translation"
        ),
        prompt_template=PromptTemplate.objects.get_or_create(
            name=PROMPT_NAME,
            version=1,
            defaults={"purpose": "p", "system_prompt": "s", "user_template": "u"},
        )[0],
        status=AIRun.Status.SUCCEEDED,
        finished_at=timezone.now(),
    )
    assert "have to read" in translation_blocker(edition)


def test_a_review_cannot_be_completed_by_hand_past_the_editors(source):
    edition = translation(source)
    with pytest.raises(ValueError, match="have to read"):
        complete_review(edition=edition, reviewer=None)
    reading(edition)
    complete_review(edition=edition, reviewer=None)
    edition.refresh_from_db()
    assert edition.status == Edition.Status.READY


def test_every_kind_of_edition_a_model_writes_has_a_gate_of_its_own():
    """A new kind has to be named here, and naming it asks which check holds it back.

    Translations had none for four months: they marked themselves ready, and publishing asked
    for nothing else (docs/POSTMORTEM_TRANSLATIONS.md).
    """

    gates = {
        "adaptation": "adaptation_quality.adaptation_blocker",
        "machine_translation": "translation_gate.translation_blocker",
    }
    written_by_people = {"original", "human_translation", "abridgement"}
    assert set(Edition.EditionType.values) == set(gates) | written_by_people


@pytest.mark.django_db(transaction=True)
def test_a_translation_written_outside_a_production_goes_to_one(source, queued):
    edition = translation(source, auto_publish=True)

    continue_after_translation(str(edition.pk))

    run = PipelineRun.objects.get(processor_version=VERSION)
    assert run.edition == source
    assert run.summary["editions"] == {"uk": str(edition.pk)}
    assert (run.summary["languages"], run.summary["levels"]) == (["uk"], [])
    assert queued == ["split_edition_sentences", "produce_edition"]
    # the production has it now: nothing is started beside it
    assert check_translation(edition.pk) is None


def test_the_sweep_finds_what_was_left_and_leaves_what_has_passed_or_is_held(source):
    waiting = translation(source, slug="waiting", status=Edition.Status.PUBLISHED)
    passed = translation(source, slug="passed", status=Edition.Status.PUBLISHED)
    reading(passed)
    down = translation(source, slug="down", status=Edition.Status.READY, keep_unpublished=True)
    assert down.keep_unpublished

    assert [run.summary["editions"]["uk"] for run in check_translations()] == [str(waiting.pk)]
    # one production of a source at a time; the next pass takes the rest
    assert check_translations() == []


def test_a_translation_a_production_held_is_asked_again_only_after_a_new_reading(source):
    edition = translation(source)
    now = timezone.now()
    reading(edition, at=now - timedelta(hours=3))
    finding(edition, at=now - timedelta(hours=3))
    held_production(edition, finished=now - timedelta(hours=2))
    assert check_translation(edition.pk) is None

    reading(edition, at=now - timedelta(hours=1))
    assert check_translation(edition.pk) is not None


def test_a_mistake_found_after_the_last_check_is_put_right_without_a_new_reading(source):
    """A changed paragraph is read by itself, and the check before it did not know of it."""

    edition = translation(source, status=Edition.Status.PUBLISHED)
    now = timezone.now()
    reading(edition, at=now - timedelta(days=3))
    done = held_production(edition, finished=now - timedelta(days=2), reason="")
    PipelineRun.objects.filter(pk=done.pk).update(status=PipelineRun.Status.SUCCEEDED)
    assert check_translations() == []

    finding(edition, at=now - timedelta(days=1))
    (run,) = check_translations()
    assert run.summary["editions"] == {"uk": str(edition.pk)}

    # what that check could not put right holds the book: it is not asked again every pass
    PipelineRun.objects.filter(pk=run.pk).update(
        status=PipelineRun.Status.FAILED,
        finished_at=now,
        summary=run.summary | {"outcomes": {"uk": {"outcome": "held", "causes": []}}},
    )
    assert check_translation(edition.pk) is None


def test_a_check_a_used_up_plan_stopped_is_made_again_a_day_later(source):
    edition = translation(source)
    stopped = "'review uk' was started 2 times and did not finish."
    run = held_production(
        edition, finished=timezone.now() - timedelta(hours=2), reason=stopped, causes=["restarted"]
    )
    assert check_translation(edition.pk) is None

    PipelineRun.objects.filter(pk=run.pk).update(finished_at=timezone.now() - timedelta(days=2))
    assert check_translation(edition.pk) is not None


def test_a_translation_of_a_light_original_is_checked_and_the_original_stays_as_it_is(source):
    light = {"chapters": [], "provisional_level": False}
    Edition.objects.filter(pk=source.pk).update(reader_supplements=light)
    source.refresh_from_db()
    edition = translation(source, status=Edition.Status.PUBLISHED)

    (run,) = check_translations()
    assert run.summary["editions"] == {"uk": str(edition.pk)}
    # the corrected text gets its sentence links again, and they are read by a model
    PipelineRun.objects.create(edition=source, stage="align", idempotency_key="links")
    AIRun.objects.create(
        edition=source,
        model_configuration=ModelConfiguration.objects.create(
            name="a", provider="codex", model="m", purpose=PURPOSE
        ),
        prompt_template=PromptTemplate.objects.create(
            name="a", version=1, purpose=PURPOSE, system_prompt="s", user_template="u"
        ),
    )
    source.refresh_from_db()
    assert source.reader_supplements == light

    # a level and a new translation are written from it as well, and it stays as it is
    run.delete()
    for levels, languages in ((["B2"], ["uk"]), ([], ["uk", "de"])):
        made = queue_production(
            source.pk, levels, languages=languages, editions={"uk": str(edition.pk)}
        )
        assert made.summary["levels"] == levels
        made.delete()
    source.refresh_from_db()
    assert source.reader_supplements == light


@pytest.mark.parametrize(("enabled", "live_from"), [(False, []), (True, ["prod"])])
def test_only_the_studio_that_keeps_the_library_checks_it(source, settings, enabled, live_from):
    translation(source, status=Edition.Status.PUBLISHED)
    settings.FACTORY_ENABLED = enabled
    settings.FACTORY_LIVE_FROM = live_from
    assert check_translations() == []
    assert not PipelineRun.objects.exists()


def test_what_readers_have_is_checked_first_and_so_many_at_a_time(source, queued, monkeypatch):
    monkeypatch.setattr(production, "CHECKS_AT_ONCE", 2)

    def book(number, status):
        own = Edition.objects.create(
            work=source.work, slug=f"book-{number}", language="en", status="published"
        )
        return translation(own, slug=f"t{number}", status=status)

    waiting = book(1, Edition.Status.REVIEW)
    unread = book(2, Edition.Status.PUBLISHED)
    wrong = book(3, Edition.Status.PUBLISHED)
    reading(wrong)
    finding(wrong)

    assert [run.edition for run in check_translations()] == [
        wrong.source_edition,
        unread.source_edition,
    ]
    assert check_translations() == []
    PipelineRun.objects.filter(processor_version=VERSION).update(
        status=PipelineRun.Status.SUCCEEDED, finished_at=timezone.now()
    )
    assert [run.edition for run in check_translations()] == [waiting.source_edition]


def test_a_published_mistake_nothing_is_putting_right_is_reported(source, caplog):
    edition = translation(source, status=Edition.Status.PUBLISHED)
    now = timezone.now()
    reading(edition, at=now - timedelta(hours=3))
    finding(edition, at=now - timedelta(hours=3))
    held_production(edition, finished=now - timedelta(hours=2))

    assert check_translations() == []
    assert [(r.levelname, "book-uk" in r.getMessage()) for r in caplog.records] == [("ERROR", True)]


def test_the_factorys_timer_looks_for_unchecked_translations(source, monkeypatch):
    edition = translation(source)
    monkeypatch.setattr(
        f"{STUDIO}.catalog.management.commands.factory_tick.tick",
        lambda: {"started": None, "reason": "off"},
    )
    call_command("factory_tick")
    assert PipelineRun.objects.get(processor_version=VERSION).summary["editions"] == {
        "uk": str(edition.pk)
    }


@pytest.mark.parametrize(
    ("status", "auto_publish", "stale", "goes"),
    [
        (Edition.Status.READY, True, False, True),
        (Edition.Status.READY, False, False, False),
        (Edition.Status.PUBLISHED, False, True, True),
        (Edition.Status.PUBLISHED, True, False, False),
    ],
)
def test_a_checked_translation_goes_out_if_ordered_and_a_corrected_one_is_updated(
    source, monkeypatch, status, auto_publish, stale, goes
):
    edition = translation(source, status=status, auto_publish=auto_publish)
    published = []
    monkeypatch.setattr(f"{STUDIO}.publishing.tasks.publish_edition.delay", published.append)
    monkeypatch.setattr(f"{STUDIO}.translations.tasks.publication_stale", lambda edition: stale)
    monkeypatch.setattr(f"{STUDIO}.translations.tasks.publication_blocker", lambda edition: "")

    publish_assessed_translation.run(str(edition.pk))

    assert published == ([str(edition.pk)] if goes else [])


def test_a_translation_read_before_is_not_read_again_to_put_its_findings_right(source, monkeypatch):
    """Its agreed findings are written in at once; only a rewritten chapter is read again."""

    sent = []
    monkeypatch.setattr(
        f"{STUDIO}.translations.tasks.review_edition_translation.delay", lambda *a: sent.append(a)
    )
    first = Chapter.objects.create(edition=source, sequence=1, title="1")
    source.blocks.create(
        chapter=first, sequence=1, block_id="c1.p1", block_type="paragraph", text="Text."
    )
    edition = translation(source, status=Edition.Status.PUBLISHED)
    other = Chapter.objects.create(edition=edition, sequence=2, title="2")
    edition.blocks.create(
        chapter=other, sequence=2, block_id="c2.p1", block_type="paragraph", text="Далі."
    )
    state = {"editions": {"uk": str(edition.pk)}, "starts": {}, "repaired": {}}
    run = PipelineRun(edition=source)

    # nobody has read it: the whole of it goes to the editors
    assert production._review(run, state, "uk")[0] == "wait"
    # read, and its text put right since: the reading stands
    reading(edition)
    edition.blocks.filter(block_id="c2.p1").update(text="Далі й далі.")
    assert production._review(run, state, "uk")[:2] == ("goto", "corrections")
    # a paragraph this production had rewritten is read again, with its chapter
    state["repaired"]["uk"] = ["c1.p1"]
    with TestCase.captureOnCommitCallbacks(execute=True):
        assert production._review(run, state, "uk")[0] == "wait"
    assert sent == [(str(edition.pk), [1])]
