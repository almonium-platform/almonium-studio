from __future__ import annotations

import json
import re
import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    QAWarning,
    Work,
)
from almonium_studio.translations.ai_translation import (
    complete_translation_batch,
    create_parallel_translation,
    submit_translation_batch,
)

pytestmark = pytest.mark.django_db


def canonical_edition() -> Edition:
    work = Work.objects.create(
        slug="translation-work",
        title="Translation Work",
        author="Ada Author",
        original_language="en",
        publication_year=1818,
    )
    edition = Edition.objects.create(
        slug="translation-work-en",
        work=work,
        title=work.title,
        author=work.author,
        language="en",
        source_sha256="a" * 64,
        parallel_role=Edition.ParallelRole.CANONICAL,
    )
    chapter = Chapter.objects.create(edition=edition, sequence=1, title="Chapter I")
    ContentBlock.objects.create(
        edition=edition,
        chapter=chapter,
        block_id="c1.h1",
        sequence=1,
        block_type=ContentBlock.BlockType.HEADING,
        text="Chapter I",
        align_group=uuid.uuid4(),
    )
    ContentBlock.objects.create(
        edition=edition,
        chapter=chapter,
        block_id="c1.p2",
        sequence=2,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="It was on a dreary night of November that I beheld the accomplishment of my toils.",
        align_group=uuid.uuid4(),
    )
    return edition


def fake_provider(monkeypatch, sink: dict) -> None:
    def fake_submit(self, requests, *, metadata):
        sink["requests"] = list(requests)
        sink["metadata"] = metadata
        return SimpleNamespace(id="batch_tr", status="validating", input_file_id="file_tr")

    monkeypatch.setattr(
        "almonium_studio.ai.openai_provider.OpenAIBatchProvider.submit",
        fake_submit,
    )
    monkeypatch.setattr(
        "almonium_studio.ai.openai_provider.OpenAIBatchProvider.__init__",
        lambda self: None,
    )


def output_line(custom_id: str, blocks: list[dict]) -> dict:
    return {
        "custom_id": custom_id,
        "response": {
            "status_code": 200,
            "body": {
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps({"blocks": blocks}, ensure_ascii=False),
                            }
                        ],
                    }
                ],
                "usage": {
                    "input_tokens": 900,
                    "output_tokens": 1100,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens_details": {"reasoning_tokens": 40},
                },
            },
        },
    }


def translated(block_id: str, text: str, **overrides) -> dict:
    return {
        "block_id": block_id,
        "text": text,
        "sentence_count_changed": False,
        "confidence": 0.95,
        "note": "",
        **overrides,
    }


def test_a_translation_is_begun_from_a_reading_copy() -> None:
    source = canonical_edition()
    shown = {"chapters": [], "provisional_level": False}
    Edition.objects.filter(pk=source.pk).update(reader_supplements=shown, working_copy=False)
    source.refresh_from_db()

    edition = create_parallel_translation(
        source_edition=source,
        target_language="fr",
        register="period-faithful",
        tier="quality",
    )

    assert edition.source_edition_id == source.id and edition.reader_supplements is None
    source.refresh_from_db()
    assert source.reader_supplements == shown


def test_parallel_translation_inherits_canonical_block_groups(
    monkeypatch, django_capture_on_commit_callbacks
) -> None:
    source = canonical_edition()
    edition = create_parallel_translation(
        source_edition=source,
        target_language="fr",
        register="period-faithful",
        tier="quality",
    )
    assert edition.parallel_role == Edition.ParallelRole.PARALLEL
    assert edition.supports_parallel_reading is True
    assert edition.literary_register == Edition.LiteraryRegister.PERIOD_FAITHFUL

    sink: dict = {}
    fake_provider(monkeypatch, sink)
    named: list[str] = []
    monkeypatch.setattr(
        "almonium_studio.translations.metadata_translation.queue_metadata_translation",
        named.append,
    )
    ai_run = submit_translation_batch(str(edition.id), tier="quality")

    assert ai_run.status == AIRun.Status.SUBMITTED
    assert len(sink["requests"]) == 1
    body = sink["requests"][0]["body"]
    assert "dreary night of November" in body["input"]
    # The register and work metadata must reach the model, not just the blocks.
    assert "period-faithful" in body["instructions"]
    assert "published 1818" in body["instructions"]

    custom_id = sink["requests"][0]["custom_id"]
    with django_capture_on_commit_callbacks(execute=True):
        complete_translation_batch(
            ai_run,
            [
                output_line(
                    custom_id,
                    [
                        translated("c1.h1", "Chapitre premier"),
                        translated(
                            "c1.p2",
                            "Ce fut par une lugubre nuit de novembre que je contemplai "
                            "l'accomplissement de mes travaux.",
                        ),
                    ],
                )
            ],
        )

    edition.refresh_from_db()
    # Written is not checked: the editors' reading makes it ready.
    assert edition.status == Edition.Status.REVIEW
    # The text is in French; its name, blurb and contents follow from the same event.
    assert named == [str(edition.id)]
    # A generated edition is keyed by its own text: publication refuses a blank hash.
    assert len(edition.source_sha256) == 64
    assert edition.source_sha256 != source.source_sha256
    blocks = {block.block_id: block for block in edition.blocks.all()}
    assert set(blocks) == {"c1.h1", "c1.p2"}
    # This is the whole architecture: alignment by construction.
    for block_id, block in blocks.items():
        assert block.align_group == source.blocks.get(block_id=block_id).align_group
    assert edition.chapters.get(sequence=1).title == "Chapitre premier"
    assert blocks["c1.p2"].attributes["translation"]["confidence"] == 0.95
    assert blocks["c1.p2"].attributes["translation"]["ai_run_id"] == str(ai_run.id)
    assert (
        blocks["c1.p2"].attributes["translation"]["prompt_version"]
        == ai_run.prompt_template.version
    )
    from almonium_studio.dictionary.passage_provenance import passage_provenance

    provenance = passage_provenance(list(blocks.values()))[(edition.id, "c1.p2")]
    assert provenance["generation_record_scope"] == "Passage-linked"
    assert provenance["generation_run"] == str(ai_run.id)
    assert (
        provenance["prompt"] == f"{ai_run.prompt_template.name} v{ai_run.prompt_template.version}"
    )


def test_machine_translation_stores_the_register_without_a_translator_credit() -> None:
    edition = create_parallel_translation(
        source_edition=canonical_edition(),
        target_language="fr",
        register="period-faithful",
        tier="quality",
    )
    edition.refresh_from_db()
    assert edition.translator == ""
    assert edition.literary_register == "period-faithful"


def test_translation_retry_uses_register_even_after_credit_is_edited(monkeypatch) -> None:
    edition = create_parallel_translation(
        source_edition=canonical_edition(),
        target_language="fr",
        register="period-faithful",
        tier="quality",
    )
    sink: dict = {}
    fake_provider(monkeypatch, sink)
    first = submit_translation_batch(str(edition.id))
    first.status = AIRun.Status.FAILED
    first.save(update_fields=["status"])
    edition.translator = "AI translation, edited by staff"
    edition.save(update_fields=["translator"])

    retried = submit_translation_batch(str(edition.id))
    assert retried.id == first.id
    assert retried.request_payload["register"] == "period-faithful"
    assert "Target register: period-faithful" in sink["requests"][0]["body"]["instructions"]


@pytest.mark.parametrize("register", ["", "unknown"])
def test_translation_refuses_unknown_register_before_provider_call(monkeypatch, register) -> None:
    edition = create_parallel_translation(
        source_edition=canonical_edition(),
        target_language="fr",
        register="period-faithful",
        tier="quality",
    )
    edition.literary_register = register
    edition.save(update_fields=["literary_register"])
    sink: dict = {}
    fake_provider(monkeypatch, sink)
    with pytest.raises(ValueError, match="Choose a literary register"):
        submit_translation_batch(str(edition.id))
    assert sink == {}
    assert not AIRun.objects.filter(edition=edition).exists()


def test_register_migration_backfills_only_recognized_machine_credits() -> None:
    from importlib import import_module

    from django.apps import apps
    from django.db import connection

    source = canonical_edition()
    for index, register in enumerate(Edition.LiteraryRegister.values):
        Edition.objects.create(
            work=source.work,
            slug=f"legacy-{index}",
            edition_type=Edition.EditionType.MACHINE_TRANSLATION,
            translator=f"AI ({register})",
        )
    source.translator = "AI (period-faithful)"
    source.save(update_fields=["translator"])
    unknown = Edition.objects.create(
        work=source.work,
        slug="legacy-unknown",
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        translator="AI (unknown)",
    )
    migration = import_module("almonium_studio.catalog.migrations.0021_edition_literary_register")
    migration.backfill_register(apps, SimpleNamespace(connection=connection))
    for index, register in enumerate(Edition.LiteraryRegister.values):
        assert Edition.objects.get(slug=f"legacy-{index}").literary_register == register
    source.refresh_from_db()
    unknown.refresh_from_db()
    assert source.literary_register == unknown.literary_register == ""


def test_missing_block_fails_the_run_without_materializing(monkeypatch) -> None:
    source = canonical_edition()
    edition = create_parallel_translation(
        source_edition=source,
        target_language="fr",
        register="period-faithful",
        tier="quality",
    )
    sink: dict = {}
    fake_provider(monkeypatch, sink)
    ai_run = submit_translation_batch(str(edition.id), tier="quality")
    custom_id = sink["requests"][0]["custom_id"]

    with pytest.raises(ValueError):
        complete_translation_batch(
            ai_run,
            [output_line(custom_id, [translated("c1.h1", "Chapitre premier")])],
        )

    edition.refresh_from_db()
    assert edition.status == Edition.Status.FAILED
    assert edition.blocks.count() == 0


def test_a_retried_run_keeps_what_the_failed_attempt_cost(monkeypatch) -> None:
    source = canonical_edition()
    edition = create_parallel_translation(
        source_edition=source,
        target_language="fr",
        register="period-faithful",
        tier="quality",
    )
    sink: dict = {}
    fake_provider(monkeypatch, sink)
    ai_run = submit_translation_batch(str(edition.id), tier="quality")
    custom_id = sink["requests"][0]["custom_id"]
    with pytest.raises(ValueError):
        complete_translation_batch(
            ai_run, [output_line(custom_id, [translated("c1.h1", "Chapitre premier")])]
        )
    ai_run.refresh_from_db()
    first_attempt_cost = ai_run.estimated_cost_usd
    assert ai_run.status == AIRun.Status.FAILED
    assert first_attempt_cost > 0

    Edition.objects.filter(id=edition.id).update(status=Edition.Status.PROCESSING)
    retried = submit_translation_batch(str(edition.id), tier="quality")
    assert retried.id == ai_run.id
    complete_translation_batch(
        retried,
        [
            output_line(
                custom_id,
                [
                    translated("c1.h1", "Chapitre premier"),
                    translated(
                        "c1.p2",
                        "Ce fut par une morne nuit de novembre que je vis l'accomplissement "
                        "de mes travaux.",
                    ),
                ],
            )
        ],
    )
    retried.refresh_from_db()
    assert retried.status == AIRun.Status.SUCCEEDED
    assert retried.input_tokens == 1800
    assert retried.output_tokens == 2200
    assert retried.reasoning_tokens == 80
    assert retried.estimated_cost_usd == first_attempt_cost * 2


def test_length_and_confidence_gates_send_edition_to_review(monkeypatch) -> None:
    source = canonical_edition()
    edition = create_parallel_translation(
        source_edition=source,
        target_language="fr",
        register="period-faithful",
        tier="quality",
    )
    sink: dict = {}
    fake_provider(monkeypatch, sink)
    ai_run = submit_translation_batch(str(edition.id), tier="quality")
    custom_id = sink["requests"][0]["custom_id"]

    complete_translation_batch(
        ai_run,
        [
            output_line(
                custom_id,
                [
                    translated("c1.h1", "I"),
                    translated("c1.p2", "Nuit.", confidence=0.4),
                ],
            )
        ],
    )
    edition.refresh_from_db()
    assert edition.status == Edition.Status.REVIEW
    codes = set(edition.warnings.values_list("code", flat=True))
    assert "translation_length_ratio" in codes
    assert "translation_low_confidence" in codes
    assert edition.warnings.filter(
        code="translation_low_confidence", severity=QAWarning.Severity.WARNING
    ).exists()


@pytest.mark.parametrize(
    "wrong_text",
    [
        "It was on a dreary night of November that I beheld the accomplishment of my toils.",
        "I watched the work on a cold November night and then went back to my room.",
    ],
)
def test_translation_rejects_source_language_prose(monkeypatch, wrong_text) -> None:
    source = canonical_edition()
    edition = create_parallel_translation(
        source_edition=source,
        target_language="fr",
        register="period-faithful",
        tier="quality",
    )
    sink: dict = {}
    fake_provider(monkeypatch, sink)
    ai_run = submit_translation_batch(str(edition.id), tier="quality")
    with pytest.raises(ValueError, match="unusable"):
        complete_translation_batch(
            ai_run,
            [
                output_line(
                    sink["requests"][0]["custom_id"],
                    [translated("c1.h1", "Chapitre premier"), translated("c1.p2", wrong_text)],
                )
            ],
        )
    edition.refresh_from_db()
    assert edition.status == Edition.Status.FAILED
    assert not edition.blocks.exists()


def test_a_quotation_in_a_third_language_is_carried_over_unchanged(monkeypatch) -> None:
    # Quincas Borba's Italian aria, Byron's epigraphs in Le Rouge et le Noir: the same in every
    # translation, and refused as "copied" until 3 December 2026
    source = canonical_edition()
    aria = "Ecco ridente in cielo già spunta la bella aurora, e tu non sorgi ancora."
    ContentBlock.objects.create(
        edition=source,
        chapter=source.chapters.get(),
        block_id="c1.p3",
        sequence=3,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text=aria,
        align_group=uuid.uuid4(),
    )
    edition = create_parallel_translation(
        source_edition=source, target_language="fr", register="period-faithful", tier="quality"
    )
    sink: dict = {}
    fake_provider(monkeypatch, sink)
    ai_run = submit_translation_batch(str(edition.id), tier="quality")
    french = (
        "Ce fut par une lugubre nuit de novembre que je vis enfin l'accomplissement de mes "
        "travaux, et mon cœur battait avec une anxiété qui touchait presque à l'agonie."
    )
    complete_translation_batch(
        ai_run,
        [
            output_line(
                sink["requests"][0]["custom_id"],
                [
                    translated("c1.h1", "Chapitre premier"),
                    translated("c1.p2", french),
                    translated("c1.p3", aria),
                ],
            )
        ],
    )
    edition.refresh_from_db()
    assert edition.status != Edition.Status.FAILED
    assert edition.blocks.get(block_id="c1.p3").text == aria


def test_translation_requires_a_canonical_source() -> None:
    source = canonical_edition()
    standalone = Edition.objects.create(
        slug="translation-work-fr-human",
        work=source.work,
        title=source.work.title,
        author=source.author,
        language="fr",
        edition_type=Edition.EditionType.HUMAN_TRANSLATION,
        parallel_role=Edition.ParallelRole.STANDALONE,
    )
    with pytest.raises(ValueError):
        create_parallel_translation(
            source_edition=standalone,
            target_language="de",
            register="period-faithful",
            tier="quality",
        )
    with pytest.raises(ValueError):
        create_parallel_translation(
            source_edition=source,
            target_language="en",
            register="period-faithful",
            tier="quality",
        )


def test_failed_parallel_edition_is_retried_by_resubmitting_translation(
    client, monkeypatch
) -> None:
    from django.contrib.auth import get_user_model
    from django.urls import reverse

    source = canonical_edition()
    edition = create_parallel_translation(
        source_edition=source,
        target_language="uk",
        register="period-faithful",
        tier="draft",
    )
    sink: dict = {}
    fake_provider(monkeypatch, sink)
    submit_translation_batch(str(edition.id), tier="draft")
    # The Batch service rejected the input file, as it did in production.
    Edition.objects.filter(id=edition.id).update(status=Edition.Status.FAILED)

    user = get_user_model().objects.create_superuser(
        username="translation-retry-editor",
        email="translation-retry@example.test",
        password="password",
    )
    client.force_login(user)
    queued = []
    monkeypatch.setattr(
        "almonium_studio.translations.tasks.prepare_translation.delay",
        lambda edition_id, tier="quality": queued.append((edition_id, tier)),
    )

    response = client.post(reverse("catalog:retry-edition", args=[edition.id]))

    assert response.status_code == 302
    # It must reuse the tier of the failed attempt, not silently upgrade to quality.
    assert queued == [(str(edition.id), "draft")]
    edition.refresh_from_db()
    assert edition.status == Edition.Status.PROCESSING


def test_interrupted_direct_run_can_restart(monkeypatch) -> None:
    from almonium_studio.translations.ai_translation import _prepare_translation_run

    source = canonical_edition()
    edition = create_parallel_translation(
        source_edition=source,
        target_language="uk",
        register="period-faithful",
        tier="quality",
    )
    sink: dict = {}
    fake_provider(monkeypatch, sink)
    ai_run = submit_translation_batch(str(edition.id), tier="quality")

    # A batch genuinely in flight must not be resubmitted.
    assert isinstance(_prepare_translation_run(str(edition.id), tier="quality"), AIRun)

    # A direct run another worker is making right now is left to it.
    ai_run.request_payload = {**ai_run.request_payload, "execution": "direct"}
    ai_run.save(update_fields=["request_payload"])
    assert isinstance(_prepare_translation_run(str(edition.id), tier="quality"), AIRun)

    # The same run left "submitted" by a crashed direct worker, silent for longer than a
    # chapter takes, must restart.
    from datetime import timedelta

    from django.utils import timezone

    AIRun.objects.filter(pk=ai_run.pk).update(updated_at=timezone.now() - timedelta(minutes=50))
    prepared = _prepare_translation_run(str(edition.id), tier="quality")
    assert isinstance(prepared, tuple)
    assert len(prepared[1]) == 1


def test_subscription_tier_translates_through_the_given_provider_for_a_share_of_the_plan() -> None:
    from almonium_studio.ai.pricing import PLAN_SHARE_OF_LIST, list_cost
    from almonium_studio.translations.ai_translation import (
        SUBSCRIPTION_TIER,
        run_translation_inline,
    )

    source = canonical_edition()
    edition = create_parallel_translation(
        source_edition=source,
        target_language="uk",
        register="period-faithful",
        tier=SUBSCRIPTION_TIER,
    )
    bodies: list[dict] = []

    class FakeClaudeCode:
        name = "claude-code"

        def respond(self, body):
            bodies.append(body)
            line = output_line(
                "chapter-1",
                [
                    translated("c1.h1", "Розділ I"),
                    translated(
                        "c1.p2",
                        "Похмурої листопадової ночі я побачив завершення своїх трудів.",
                    ),
                ],
            )
            return line["response"]["body"]

    ai_run = run_translation_inline(
        str(edition.id), tier=SUBSCRIPTION_TIER, provider=FakeClaudeCode()
    )

    ai_run.refresh_from_db()
    assert ai_run.status == AIRun.Status.SUCCEEDED
    # the ledger names what really wrote the text, and charges the part of the plan it used
    assert ai_run.model_configuration.provider == "claude-code"
    assert ai_run.model_configuration.name == "claude-code-translation-v1"
    at_list = list_cost(
        ai_run.model_configuration.model,
        input_tokens=900,
        cached_input_tokens=0,
        output_tokens=1100,
    )
    assert 0 < ai_run.estimated_cost_usd < at_list
    assert float(ai_run.estimated_cost_usd) == pytest.approx(
        float(at_list * PLAN_SHARE_OF_LIST["claude-code"]), abs=1e-6
    )
    assert ai_run.output_tokens == 1100
    assert bodies[0]["model"] == ai_run.model_configuration.model
    assert edition.blocks.get(block_id="c1.h1").text == "Розділ I"


def test_apostrophes_inside_words_are_stored_straight() -> None:
    from almonium_studio.ai.translation import straight_apostrophes
    from almonium_studio.translations.ai_translation import CODEX_TIER, run_translation_inline

    # a closing or an opening single quotation mark is not between two letters, and stays
    assert straight_apostrophes("м\u2019язів і п\u02bcять") == "м'язів і п'ять"
    assert straight_apostrophes("\u2018so,\u2019 he said") == "\u2018so,\u2019 he said"

    edition = create_parallel_translation(
        source_edition=canonical_edition(),
        target_language="uk",
        register="period-faithful",
        tier=CODEX_TIER,
    )

    class FakeCodex:
        name = "codex"

        def respond(self, body):
            line = output_line(
                "chapter-1",
                [
                    translated("c1.h1", "Розділ I"),
                    translated("c1.p2", "Його шкіра ледве прикривала сплетіння м\u2019язів."),
                ],
            )
            return line["response"]["body"]

    run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=FakeCodex())

    assert edition.blocks.get(block_id="c1.p2").text.endswith("сплетіння м'язів.")


def test_a_chapter_that_comes_back_unusable_is_asked_for_once_more_by_itself() -> None:
    from almonium_studio.translations.ai_translation import CODEX_TIER, run_translation_inline

    edition = create_parallel_translation(
        source_edition=canonical_edition(),
        target_language="uk",
        register="period-faithful",
        tier=CODEX_TIER,
    )

    class Stumbles:
        name = "codex"
        calls = 0

        def respond(self, body):
            self.calls += 1
            # the first answer leaves a block out; the second is whole
            blocks = [translated("c1.h1", "Розділ I")]
            if self.calls > 1:
                blocks.append(translated("c1.p2", "Його шкіра ледве прикривала м'язи."))
            return output_line("chapter-1", blocks)["response"]["body"]

    provider = Stumbles()
    run = run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=provider)

    run.refresh_from_db()
    assert provider.calls == 2 and run.status == "succeeded"
    assert edition.blocks.get(block_id="c1.p2").text == "Його шкіра ледве прикривала м'язи."


def test_a_translation_started_again_asks_only_for_the_chapters_it_does_not_have() -> None:
    from almonium_studio.translations.ai_translation import CODEX_TIER, run_translation_inline

    source = canonical_edition()
    second = Chapter.objects.create(edition=source, sequence=2, title="Chapter II")
    ContentBlock.objects.create(
        edition=source,
        chapter=second,
        block_id="c2.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="The rain pattered dismally against the panes.",
        align_group=uuid.uuid4(),
    )
    edition = create_parallel_translation(
        source_edition=source, target_language="uk", register="period-faithful", tier=CODEX_TIER
    )

    class SecondChapterFails:
        name = "codex"

        def __init__(self, broken: bool):
            self.broken, self.asked = broken, []

        def respond(self, body):
            chapter = 2 if "c2.p1" in body["input"] else 1
            self.asked.append(chapter)
            if chapter == 1:
                blocks = [
                    translated("c1.h1", "Розділ I"),
                    translated("c1.p2", "Похмурої листопадової ночі я побачив завершення трудів."),
                ]
            else:
                blocks = [] if self.broken else [translated("c2.p1", "Дощ сумно стукав у шибки.")]
            return output_line(f"chapter-{chapter}", blocks)["response"]["body"]

    failing = SecondChapterFails(broken=True)
    with pytest.raises(ValueError, match="1 chapter translation"):
        run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=failing)
    # the bad chapter was asked for twice, the good one once
    assert sorted(failing.asked) == [1, 2, 2]
    run = AIRun.objects.get(edition=edition)
    assert run.status == "failed" and run.output_tokens == 3 * 1100

    # started again while the chapter still fails: only that chapter is asked, and the tokens
    # of the chapter that was kept are not added to the run a second time
    still_failing = SecondChapterFails(broken=True)
    with pytest.raises(ValueError, match="1 chapter translation"):
        run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=still_failing)
    assert still_failing.asked == [2, 2]
    run.refresh_from_db()
    assert run.output_tokens == 5 * 1100 and run.input_tokens == 5 * 900

    working = SecondChapterFails(broken=False)
    run = run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=working)

    # started again, the chapter it already had is not paid for a second time
    assert working.asked == [2]
    run.refresh_from_db()
    # six calls were made in all, and six are in the ledger
    assert run.output_tokens == 6 * 1100
    assert run.status == "succeeded" and "direct_lines" not in run.response_payload
    assert edition.blocks.get(block_id="c1.h1").text == "Розділ I"
    assert edition.blocks.get(block_id="c2.p1").text == "Дощ сумно стукав у шибки."


def test_a_plan_that_refuses_part_way_makes_the_translation_wait_and_fails_no_chapter() -> None:
    """An allowance used up is no answer about a chapter: nothing is refused, what was
    written is kept and counted once, and the next start asks only for the rest."""

    from almonium_studio.ai.cli_calls import AllowanceUsedUp
    from almonium_studio.jobs.causes import Cause, causes_of
    from almonium_studio.translations.ai_translation import CODEX_TIER, run_translation_inline

    source = canonical_edition()
    for number in (2, 3):
        chapter = Chapter.objects.create(edition=source, sequence=number, title=f"Chapter {number}")
        ContentBlock.objects.create(
            edition=source,
            chapter=chapter,
            block_id=f"c{number}.p1",
            sequence=1,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text="The rain pattered dismally against the panes.",
            align_group=uuid.uuid4(),
        )
    edition = create_parallel_translation(
        source_edition=source, target_language="uk", register="period-faithful", tier=CODEX_TIER
    )
    status = edition.status

    class Plan:
        name = "codex"

        def __init__(self, full: bool):
            self.full, self.asked = full, []

        def respond(self, body):
            chapter = next((n for n in (2, 3) if f"c{n}.p1" in body["input"]), 1)
            self.asked.append(chapter)
            if chapter == 1:
                blocks = [
                    translated("c1.h1", "Розділ I"),
                    translated("c1.p2", "Похмурої листопадової ночі я побачив завершення трудів."),
                ]
            elif self.full:
                raise AllowanceUsedUp("You've hit your usage limit · resets 9pm")
            else:
                blocks = [translated(f"c{chapter}.p1", "Дощ сумно стукав у шибки.")]
            return output_line(f"chapter-{chapter}", blocks)["response"]["body"]

    full = Plan(full=True)
    with pytest.raises(AllowanceUsedUp):
        run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=full)

    # the plan was not asked again after it refused, and the refused chapter not a second time
    assert full.asked == [1, 2]
    run = AIRun.objects.get(edition=edition)
    # the run says so in its first words, and a production reads the plan's refusal there
    assert run.status == "failed" and run.error.startswith("Allowance used up")
    assert causes_of(run.error) == {Cause.ALLOWANCE}
    assert "invalid_outputs" not in run.response_payload
    assert list(run.response_payload["direct_lines"]) == ["chapter-1"]
    assert run.output_tokens == 1100
    edition.refresh_from_db()
    assert edition.status == status

    answering = Plan(full=False)
    run = run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=answering)

    assert sorted(answering.asked) == [2, 3]
    run.refresh_from_db()
    assert run.status == "succeeded" and run.output_tokens == 3 * 1100
    assert edition.blocks.get(block_id="c3.p1").text == "Дощ сумно стукав у шибки."


def test_a_worker_told_to_finish_leaves_the_chapters_it_has_not_asked_for_to_the_next(
    monkeypatch, settings
) -> None:
    """A release is no answer about a chapter either: the one in flight is kept, the run is
    anybody's again, and the worker the job goes to asks only for the rest."""

    from almonium_studio.jobs import handover
    from almonium_studio.translations.ai_translation import CODEX_TIER, run_translation_inline

    _, edition, translator = _two_chapters()
    status = edition.status
    writer = translator(second_fails=False)
    # the worker is told to finish while the first chapter is being written
    monkeypatch.setattr(handover, "asked", lambda: bool(writer.asked))

    with pytest.raises(handover.HandedOver):
        run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=writer)

    assert writer.asked == [1]
    run = AIRun.objects.get(edition=edition)
    # not failed and not refused: queued, which the next worker takes without waiting
    assert run.status == "queued" and not run.error
    assert "invalid_outputs" not in run.response_payload
    assert list(run.response_payload["direct_lines"]) == ["chapter-1"]
    edition.refresh_from_db()
    assert edition.status == status and not edition.blocks.exists()

    monkeypatch.setattr(handover, "asked", lambda: False)
    run = run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=writer)

    # the first chapter is not paid for a second time, and is counted once
    assert writer.asked == [1, 2]
    run.refresh_from_db()
    assert run.status == "succeeded" and run.output_tokens == 2 * 1100
    assert edition.blocks.get(block_id="c1.h1").text == "Розділ I"
    assert edition.blocks.get(block_id="c2.p1").text.startswith("Дощ сумно стукав")


def _two_chapters():
    """A source of two chapters, its Ukrainian translation, and a provider that says which
    chapter it was asked for and can be told to leave the second one empty."""

    from almonium_studio.translations.ai_translation import CODEX_TIER

    source = canonical_edition()
    second = Chapter.objects.create(edition=source, sequence=2, title="Chapter II")
    ContentBlock.objects.create(
        edition=source,
        chapter=second,
        block_id="c2.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="The rain pattered dismally against the panes.",
        align_group=uuid.uuid4(),
    )
    edition = create_parallel_translation(
        source_edition=source, target_language="uk", register="period-faithful", tier=CODEX_TIER
    )

    class Translator:
        name = "codex"

        def __init__(self, second_fails: bool):
            self.second_fails, self.asked = second_fails, []

        def respond(self, body):
            first = "c1.p2" in body["input"]
            self.asked.append(1 if first else 2)
            if first:
                blocks = [
                    translated("c1.h1", "Розділ I"),
                    translated("c1.p2", "Похмурої листопадової ночі я побачив завершення трудів."),
                ]
            elif self.second_fails:
                blocks = []
            else:
                blocks = [translated("c2.p1", "Дощ сумно стукав у шибки, і свічка догорала.")]
            return output_line("", blocks)["response"]["body"]

    return source, edition, Translator


def test_a_chapter_paid_for_is_found_again_after_the_source_was_touched_elsewhere() -> None:
    """A run is named by the whole source. One paragraph put right in chapter 2, and chapter 1
    moved to another number, make a new run; chapter 1 is the same request and is not asked."""

    from almonium_studio.translations.ai_translation import CODEX_TIER, run_translation_inline

    source, edition, Translator = _two_chapters()
    with pytest.raises(ValueError, match="1 chapter translation"):
        run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=Translator(True))
    first = AIRun.objects.get(edition=edition)
    assert first.status == "failed" and first.output_tokens == 3 * 1100

    # the source is cleaned: a page before the story goes, and a paragraph of chapter 2 is mended
    Chapter.objects.filter(edition=source, sequence=2).update(sequence=7)
    Chapter.objects.filter(edition=source, sequence=1).update(sequence=4)
    mended = ContentBlock.objects.get(edition=source, block_id="c2.p1")
    mended.text = "The rain pattered dismally against the window panes."
    mended.save()

    working = Translator(False)
    second = run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=working)

    second.refresh_from_db()
    assert second.pk != first.pk and second.status == "succeeded"
    # only the chapter whose text changed was asked for, and only it is in the new run's ledger
    assert working.asked == [2]
    assert second.output_tokens == 1100
    first.refresh_from_db()
    assert first.output_tokens == 3 * 1100
    assert [chapter.sequence for chapter in edition.chapters.order_by("sequence")] == [4, 7]
    assert edition.blocks.get(block_id="c1.h1").text == "Розділ I"
    assert edition.blocks.get(block_id="c2.p1").text.startswith("Дощ сумно стукав")


def test_a_translation_carried_on_by_another_model_keeps_the_chapters_it_has(settings) -> None:
    """A chapter stands whichever model wrote it. Until 25 December 2026 a chapter was found
    by the model's name too, and another model began the book again."""

    from almonium_studio.translations.ai_translation import CODEX_TIER, run_translation_inline

    settings.CODEX_TRANSLATION_MODEL = "gpt-6.1-sol"
    _, edition, Translator = _two_chapters()
    with pytest.raises(ValueError, match="1 chapter translation"):
        run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=Translator(True))

    settings.CODEX_TRANSLATION_MODEL = "gpt-6.2-astra"
    working = Translator(False)
    second = run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=working)

    second.refresh_from_db()
    assert second.status == "succeeded" and working.asked == [2]
    assert edition.blocks.get(block_id="c1.h1").text == "Розділ I"
    # each paragraph names the model that wrote it
    written_by = {
        block.block_id: block.attributes["translation"]["model"] for block in edition.blocks.all()
    }
    assert written_by == {"c1.h1": "gpt-6.1-sol", "c1.p2": "gpt-6.1-sol", "c2.p1": "gpt-6.2-astra"}


def test_a_translator_named_as_discarded_has_its_chapters_written_again(
    settings, monkeypatch
) -> None:
    from almonium_studio.translations import ai_translation
    from almonium_studio.translations.ai_translation import CODEX_TIER, run_translation_inline

    settings.CODEX_TRANSLATION_MODEL = "gpt-6.1-sol"
    _, edition, Translator = _two_chapters()
    with pytest.raises(ValueError, match="1 chapter translation"):
        run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=Translator(True))

    # dropping a model's chapters is said by name; it never follows from a new model
    monkeypatch.setattr(ai_translation, "DISCARDED_TRANSLATORS", frozenset({"gpt-6.1-sol"}))
    settings.CODEX_TRANSLATION_MODEL = "gpt-6.2-astra"
    working = Translator(False)
    run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=working)

    assert working.asked == [1, 2]


def test_a_chapter_of_a_run_that_stopped_part_way_brings_its_tokens_along(monkeypatch) -> None:
    """A run whose worker died never counted what it had been paid for. Found again by a later
    run, its chapters are counted there, once."""

    from almonium_studio.translations import ai_translation
    from almonium_studio.translations.ai_translation import CODEX_TIER, run_translation_inline

    source, edition, Translator = _two_chapters()

    def worker_dies(*args, **kwargs):
        raise RuntimeError("the worker was restarted")

    with monkeypatch.context() as patched:
        patched.setattr(ai_translation, "complete_translation_batch", worker_dies)
        with pytest.raises(RuntimeError, match="restarted"):
            run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=Translator(False))
    stopped = AIRun.objects.get(edition=edition)
    assert stopped.status == "submitted" and stopped.output_tokens == 0

    mended = ContentBlock.objects.get(edition=source, block_id="c2.p1")
    mended.text = "The rain pattered dismally against the window panes."
    mended.save()
    # nothing has touched the stopped run for longer than a chapter takes
    AIRun.objects.filter(pk=stopped.pk).update(updated_at=timezone.now() - timedelta(hours=2))

    working = Translator(False)
    run = run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=working)

    run.refresh_from_db()
    assert working.asked == [2] and run.status == "succeeded"
    # chapter 1's call and chapter 2's new one; chapter 2's first call stays unpaid in the
    # ledger, as it was before: a stopped run counts nothing
    assert run.output_tokens == 2 * 1100
    stopped.refresh_from_db()
    kept = stopped.response_payload["direct_lines"]["chapter-1"]["response"]["body"]["usage"]
    assert kept == {}


def test_codex_tier_translates_with_the_codex_model_for_a_share_of_the_plan(settings) -> None:
    from almonium_studio.translations.ai_translation import CODEX_TIER, run_translation_inline

    settings.CODEX_TRANSLATION_MODEL = "gpt-6-sol"
    edition = create_parallel_translation(
        source_edition=canonical_edition(),
        target_language="uk",
        register="period-faithful",
        tier=CODEX_TIER,
    )
    bodies: list[dict] = []

    class FakeCodex:
        name = "codex"

        def respond(self, body):
            bodies.append(body)
            line = output_line(
                "chapter-1",
                [
                    translated("c1.h1", "Розділ I"),
                    translated(
                        "c1.p2",
                        "Похмурої листопадової ночі я побачив завершення своїх трудів.",
                    ),
                ],
            )
            return line["response"]["body"]

    ai_run = run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=FakeCodex())

    ai_run.refresh_from_db()
    assert ai_run.status == AIRun.Status.SUCCEEDED
    assert ai_run.model_configuration.provider == "codex"
    assert ai_run.model_configuration.name == "codex-translation-v1"
    # 900 input and 1100 output tokens of gpt-6-sol are USD 0.0128 at list price
    assert 0 < float(ai_run.estimated_cost_usd) < 0.0128
    assert bodies[0]["model"] == "gpt-6-sol"


def test_a_tier_given_another_model_leaves_the_earlier_runs_their_own(settings) -> None:
    """The plan's row was given the tier's new model, and every translation written before
    read as written by it."""

    from almonium_studio.translations.ai_translation import CODEX_TIER, _configuration

    settings.CODEX_TRANSLATION_MODEL = "gpt-6.1-sol"
    november, _ = _configuration(CODEX_TIER)
    settings.CODEX_TRANSLATION_MODEL = "gpt-6.2-astra"
    december, _ = _configuration(CODEX_TIER)

    november.refresh_from_db()
    assert (november.name, november.model) == ("codex-translation-v1", "gpt-6.1-sol")
    assert (december.name, december.model) == (
        "codex-translation-gpt-6.2-astra-v1",
        "gpt-6.2-astra",
    )
    assert december.parameters == november.parameters
    assert _configuration(CODEX_TIER)[0].pk == december.pk


def test_plan_tiers_are_not_offered_by_the_admin() -> None:
    from almonium_studio.translations.ai_translation import PLAN_TIERS
    from almonium_studio.translations.translation_jobs import TRANSLATION_TIERS

    assert not set(PLAN_TIERS) & set(TRANSLATION_TIERS)


def test_a_plan_translation_calls_the_open_accounts_in_the_dashboards_order(monkeypatch) -> None:
    """A paused account is skipped and the priority holds for translations too: on
    16 November 2026 they went to a paused Codex account while the one expiring that day idled."""

    from almonium_studio.ai import codex_provider
    from almonium_studio.spending.plan_pause import open_codex_accounts
    from almonium_studio.translations.ai_translation import CODEX_TIER, run_translation_inline

    built: list[dict] = []

    class RecordingCodex:
        name = "codex"

        def __init__(self, **kwargs):
            built.append(kwargs)

        def respond(self, body):
            line = output_line(
                "chapter-1",
                [
                    translated("c1.h1", "Розділ I"),
                    translated("c1.p2", "Похмурої листопадової ночі я побачив кінець трудів."),
                ],
            )
            return line["response"]["body"]

    # the gateway builds every caller
    monkeypatch.setattr(codex_provider, "CodexProvider", RecordingCodex)
    edition = create_parallel_translation(
        source_edition=canonical_edition(),
        target_language="uk",
        register="period-faithful",
        tier=CODEX_TIER,
    )

    run_translation_inline(str(edition.id), tier=CODEX_TIER)

    # asked afresh at every call, and by the switch between a plan and the API (ai/switch.py)
    assert len(built) == 1 and built[0]["accounts"]() == open_codex_accounts()


def test_the_quality_tier_runs_its_model_on_a_plan_where_one_serves_it(settings) -> None:
    from almonium_studio.ai.pricing import PLAN_SHARE_OF_LIST, list_cost
    from almonium_studio.translations.ai_translation import (
        run_translation_inline,
        submit_translation_batch,
    )

    settings.AI_PLANS = "codex"
    source = canonical_edition()
    edition = create_parallel_translation(
        source_edition=source, target_language="uk", register="period-faithful", tier="quality"
    )

    # a plan has no Batch service: a Batch request is refused before anything is prepared
    with pytest.raises(ValueError, match="Batch"):
        submit_translation_batch(str(edition.id), tier="quality")
    assert not AIRun.objects.exists()

    class FakeCodex:
        def respond(self, body):
            return output_line(
                "chapter-1",
                [
                    translated("c1.h1", "Розділ I"),
                    translated(
                        "c1.p2",
                        "Похмурої листопадової ночі я побачив завершення своїх трудів.",
                    ),
                ],
            )["response"]["body"]

    ai_run = run_translation_inline(str(edition.id), tier="quality", provider=FakeCodex())

    ai_run.refresh_from_db()
    assert ai_run.status == AIRun.Status.SUCCEEDED
    assert ai_run.model_configuration.provider == "codex"
    assert ai_run.model_configuration.model == settings.OPENAI_TRANSLATION_QUALITY_MODEL
    assert ai_run.model_configuration.name == "codex-translation-quality-v1"
    at_list = list_cost(
        ai_run.model_configuration.model,
        input_tokens=900,
        cached_input_tokens=0,
        output_tokens=1100,
    )
    assert float(ai_run.estimated_cost_usd) == pytest.approx(
        float(at_list * PLAN_SHARE_OF_LIST["codex"]), abs=1e-6
    )


def test_create_parallel_translation_waits_for_its_own_cefr_level() -> None:
    source = canonical_edition()
    source.cefr_level = "C1"
    source.cefr_level_source = Edition.LevelSource.ANALYSIS
    source.save(update_fields=["cefr_level", "cefr_level_source"])

    edition = create_parallel_translation(
        source_edition=source,
        target_language="de",
        register="period-faithful",
        tier="quality",
    )

    assert edition.cefr_level is None
    assert not edition.cefr_level_source


def test_the_antigravity_tier_translates_with_the_gemini_model_the_setting_names(settings) -> None:
    from almonium_studio.ai.seats import Seat
    from almonium_studio.translations.ai_translation import (
        ANTIGRAVITY_TIER,
        run_translation_inline,
        tier_seat,
    )

    settings.ANTIGRAVITY_TRANSLATION_MODEL = "gemini-4-neon"
    assert tier_seat(ANTIGRAVITY_TIER) == Seat("antigravity", "gemini-4-neon")
    edition = create_parallel_translation(
        source_edition=canonical_edition(),
        target_language="uk",
        register="period-faithful",
        tier=ANTIGRAVITY_TIER,
    )
    bodies = []

    class FakeAntigravity:
        name = "antigravity"

        def respond(self, body):
            bodies.append(body)
            line = output_line(
                "chapter-1",
                [translated("c1.h1", "Розділ I"), translated("c1.p2", "Його шкіра.")],
            )
            return line["response"]["body"]

    run = run_translation_inline(str(edition.id), tier=ANTIGRAVITY_TIER, provider=FakeAntigravity())

    assert run.model_configuration.provider == "antigravity"
    assert run.model_configuration.name == "antigravity-translation-gemini-4-neon-v1"
    assert bodies[0]["model"] == "gemini-4-neon"
    assert bodies[0]["reasoning"] == {"effort": "medium"}
    assert edition.blocks.get(block_id="c1.h1").text == "Розділ I"


def _with_a_row_of_marks():
    """The two-chapter source with a typed scene break in its first chapter, as a book
    imported before 25 December 2026 holds one."""

    source, edition, _ = _two_chapters()
    chapter = source.chapters.get(sequence=1)
    for sequence, block_id, text in (
        (3, "c1.p3", "* * * * *"),
        (4, "c1.p4", "The candle was nearly burnt out when I saw the dull yellow eye open."),
    ):
        ContentBlock.objects.create(
            edition=source,
            chapter=chapter,
            block_id=block_id,
            sequence=sequence,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text=text,
            align_group=uuid.uuid4(),
        )
    return source, edition


class _Translator:
    """Answers with the blocks it was shown, and keeps what it was shown."""

    name = "codex"

    def __init__(self, *, also: tuple[str, ...] = ()):
        self.inputs, self.also = [], also

    def respond(self, body):
        self.inputs.append(body["input"])
        shown = [
            json.loads(line)["block_id"]
            for line in body["input"].splitlines()
            if '"block_id"' in line
        ]
        ukrainian = {
            "c1.h1": "Розділ I",
            "c1.p2": "Похмурої листопадової ночі я побачив завершення трудів.",
            "c1.p3": "* * * * *",
            "c1.p4": "Свічка майже догоріла, коли я побачив, як розплющилося тьмяне жовте око.",
            "c2.p1": "Дощ сумно стукав у шибки, і свічка догорала.",
        }
        blocks = [translated(block_id, ukrainian[block_id]) for block_id in shown]
        if "c1.p4" in shown:
            for block_id in self.also:
                blocks.insert(2, translated(block_id, ukrainian[block_id]))
        return output_line("", blocks)["response"]["body"]


def test_a_row_of_marks_is_not_shown_to_the_translator_and_is_copied_as_it_stands() -> None:
    from almonium_studio.translations.ai_translation import (
        CODEX_TIER,
        _chapter_request,
        _system_prompt,
        run_translation_inline,
    )

    source, edition = _with_a_row_of_marks()
    translator = _Translator()

    run = run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=translator)

    run.refresh_from_db()
    assert run.status == "succeeded"
    first = next(text for text in translator.inputs if "c1.p2" in text)
    assert "c1.p3" not in first and "* * *" not in first and "c1.p4" in first
    # the translation holds the row where the source has it, as every translation before did
    written = list(edition.blocks.filter(chapter__sequence=1).order_by("sequence"))
    assert [block.block_id for block in written] == ["c1.h1", "c1.p2", "c1.p3", "c1.p4"]
    assert written[2].text == "* * * * *"
    assert written[2].align_group == source.blocks.get(block_id="c1.p3").align_group
    # and the chapter is still found by all of its blocks: what was paid for when the row was
    # sent is the same chapter
    entry = run.request_payload["manifest"]["chapter-1"]
    rows = list(source.blocks.filter(chapter__sequence=1).order_by("sequence"))
    assert entry["block_ids"] == ["c1.h1", "c1.p2", "c1.p3", "c1.p4"]
    assert entry["request"] == _chapter_request(
        run.prompt_template.version,
        _system_prompt(run.prompt_template, edition, edition.literary_register),
        rows,
    )


def test_an_answer_from_when_the_row_was_sent_still_stands() -> None:
    from almonium_studio.translations.ai_translation import CODEX_TIER, run_translation_inline

    _, edition = _with_a_row_of_marks()

    # a translator that returns the row itself, as every answer stored before the filter does
    run = run_translation_inline(
        str(edition.id), tier=CODEX_TIER, provider=_Translator(also=("c1.p3",))
    )

    run.refresh_from_db()
    assert run.status == "succeeded"
    assert edition.blocks.get(block_id="c1.p3").text == "* * * * *"
    assert edition.blocks.filter(chapter__sequence=1).count() == 4


def test_a_paragraph_the_translator_left_out_is_still_refused() -> None:
    from almonium_studio.translations.ai_translation import (
        ChapterTranslation,
        _validate_chapter,
    )

    source, _ = _with_a_row_of_marks()
    answer = ChapterTranslation.model_validate(
        {"blocks": [translated("c1.h1", "Розділ I"), translated("c1.p4", "Свічка догоріла.")]}
    )

    with pytest.raises(ValueError, match=r"missing=\['c1.p2'\]"):
        _validate_chapter(
            answer,
            {"block_ids": ["c1.h1", "c1.p2", "c1.p3", "c1.p4"], "chapter_sequence": 1},
            source_edition=source,
            target_language="uk",
        )


# -- a chapter its writer will not write ---------------------------------------------------


SECOND = "claude-opus-5-6"


class _Refusing:
    """Sends back the headings of a passage that holds one of these paragraphs, with a note, as
    GPT did all three chapters of Die Verwandlung."""

    name = "codex"

    def __init__(self, refused: dict[str, set[str]]):
        self.refused, self.asked = refused, []

    def respond(self, body):
        ids = re.findall(r"\bc\d+\.[a-z]\d+\b", body["input"])
        self.asked.append((body["model"], ids))
        blocks = [
            translated(b, "Розділ" if ".h" in b else "Дощ похмуро стукав у шибки цілу ніч.")
            for b in ids
        ]
        if self.refused.get(body["model"], set()) & set(ids):
            blocks = [
                {**b, "note": "Un filtre de contenu a bloqué la traduction."}
                for b in blocks
                if ".h" in b["block_id"]
            ] or [translated(ids[0], "", note="Un filtre de contenu a bloqué la traduction.")]
        return output_line("chapter", blocks)["response"]["body"]


def _refusable(settings):
    """A book of two chapters, the second of four paragraphs, and its empty translation."""

    from almonium_studio.translations.ai_translation import CODEX_TIER

    settings.AI_PLANS = "claude-code,codex"
    settings.SECOND_WRITER = f"claude-code:{SECOND}"
    source = canonical_edition()
    second = Chapter.objects.create(edition=source, sequence=2, title="Chapter II")
    for n in range(1, 5):
        ContentBlock.objects.create(
            edition=source,
            chapter=second,
            block_id=f"c2.p{n}",
            sequence=n,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text=f"The rain pattered dismally against the panes, {n}.",
            align_group=uuid.uuid4(),
        )
    return create_parallel_translation(
        source_edition=source, target_language="uk", register="period-faithful", tier=CODEX_TIER
    )


def _translate(edition, provider):
    from almonium_studio.translations.ai_translation import CODEX_TIER, run_translation_inline

    return run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=provider)


CHAPTER_TWO = ["c2.p1", "c2.p2", "c2.p3", "c2.p4"]


def test_a_chapter_the_translator_refuses_goes_whole_to_the_second_writer(settings) -> None:
    edition = _refusable(settings)
    provider = _Refusing({settings.CODEX_TRANSLATION_MODEL: {"c2.p3"}})

    run = _translate(edition, provider)

    first = settings.CODEX_TRANSLATION_MODEL
    assert sorted(provider.asked) == sorted(
        [(first, ["c1.h1", "c1.p2"]), (first, CHAPTER_TWO), (SECOND, CHAPTER_TWO)]
    )
    run.refresh_from_db()
    assert run.status == "succeeded" and run.output_tokens == 3 * 1100
    assert "passages" not in run.response_payload
    models = {
        b.block_id: b.attributes["translation"]["model"] for b in edition.blocks.order_by("pk")
    }
    assert models["c1.p2"] == first and {models[b] for b in CHAPTER_TWO} == {SECOND}


def test_where_both_translators_refuse_the_paragraph_is_named_and_only_it_is_asked_again(
    settings,
) -> None:
    edition = _refusable(settings)
    first = settings.CODEX_TRANSLATION_MODEL
    provider = _Refusing({first: {"c2.p3"}, SECOND: {"c2.p3"}})

    with pytest.raises(ValueError, match="unusable"):
        _translate(edition, provider)

    run = edition.ai_runs.get()
    said = run.response_payload["invalid_outputs"]
    assert said == {"chapter-2": "No writer could write c2.p3: the writer refused it"}
    assert not edition.blocks.exists()
    assert [ids for model, ids in provider.asked if model == SECOND] == [
        CHAPTER_TWO,
        ["c2.p1", "c2.p2"],
        ["c2.p3", "c2.p4"],
        ["c2.p3"],
        ["c2.p4"],
    ]
    spent = run.output_tokens
    assert spent == 7 * 1100

    again = _Refusing({first: {"c2.p3"}})
    run = _translate(edition, again)
    run.refresh_from_db()
    assert again.asked == [(SECOND, ["c2.p3"])]
    # what the first attempt was paid for is counted once
    assert run.status == "succeeded" and run.output_tokens == spent + 1100
    assert edition.blocks.filter(chapter__sequence=2).count() == 4


class _LeavingNotes(_Refusing):
    """Writes every paragraph it is shown but these, and leaves a line in brackets in their
    place, as GPT did 25 paragraphs of O Cortiço's eleventh chapter in German and Spanish."""

    def respond(self, body):
        ids = re.findall(r"\bc\d+\.[a-z]\d+\b", body["input"])
        self.asked.append((body["model"], ids))
        left = self.refused.get(body["model"], set())
        blocks = [
            translated(
                b,
                "Розділ"
                if ".h" in b
                else "[Цей уривок пропущено через його зміст.]"
                if b in left
                else "Дощ похмуро стукав у шибки цілу ніч.",
            )
            for b in ids
        ]
        return output_line("chapter", blocks)["response"]["body"]


def test_a_note_in_place_of_a_paragraph_is_no_translation_of_it() -> None:
    from almonium_studio.translations.ai_translation import (
        ChapterTranslation,
        LeftOut,
        _validate_chapter,
    )

    source = canonical_edition()
    entry = {"block_ids": ["c1.h1", "c1.p2"], "chapter_sequence": 1}

    def check(text: str) -> None:
        answer = ChapterTranslation.model_validate(
            {"blocks": [translated("c1.h1", "Розділ I"), translated("c1.p2", text)]}
        )
        _validate_chapter(answer, entry, source_edition=source, target_language="uk")

    with pytest.raises(LeftOut, match=r"note in place of their translation: \['c1.p2'\]"):
        check("[Цей уривок пропущено через його зміст.]")
    # words of the book in brackets are still its words
    check("Тієї похмурої листопадової ночі я побачив [як він сам каже] завершення своєї праці.")
    # and a paragraph the book itself prints in brackets is translated as one
    source.blocks.filter(block_id="c1.p2").update(text="[Here the manuscript breaks off.]")
    check("[Тут рукопис уривається.]")


def test_only_the_paragraphs_the_translator_left_a_note_for_go_to_the_second_writer(
    settings,
) -> None:
    edition = _refusable(settings)
    first = settings.CODEX_TRANSLATION_MODEL
    provider = _LeavingNotes({first: {"c2.p2", "c2.p3"}})

    run = _translate(edition, provider)

    # the first writer is not asked again, and the second is asked for nothing it wrote well
    assert sorted(provider.asked) == sorted(
        [(first, ["c1.h1", "c1.p2"]), (first, CHAPTER_TWO), (SECOND, ["c2.p2", "c2.p3"])]
    )
    run.refresh_from_db()
    assert run.status == "succeeded" and run.output_tokens == 3 * 1100
    # the translation is still the first writer's, and each paragraph names who wrote it
    assert run.model_configuration.model == first
    blocks = {b.block_id: b for b in edition.blocks.order_by("pk")}
    models = {block_id: b.attributes["translation"]["model"] for block_id, b in blocks.items()}
    assert {models[b] for b in ("c1.p2", "c2.p1", "c2.p4")} == {first}
    assert {models[b] for b in ("c2.p2", "c2.p3")} == {SECOND}
    assert not any(b.text.startswith("[") for b in blocks.values())


def test_a_paragraph_both_translators_leave_a_note_for_is_named_and_asked_for_alone(
    settings,
) -> None:
    edition = _refusable(settings)
    first = settings.CODEX_TRANSLATION_MODEL
    provider = _LeavingNotes({first: {"c2.p2", "c2.p3"}, SECOND: {"c2.p3"}})

    with pytest.raises(ValueError, match="unusable"):
        _translate(edition, provider)

    run = edition.ai_runs.get()
    said = run.response_payload["invalid_outputs"]
    assert said == {"chapter-2": "No writer could write c2.p3: the writer refused it"}
    assert not edition.blocks.exists()
    assert [ids for model, ids in provider.asked if model == SECOND] == [
        ["c2.p2", "c2.p3"],
        ["c2.p2"],
        ["c2.p3"],
    ]

    again = _LeavingNotes({first: {"c2.p2", "c2.p3"}})
    run = _translate(edition, again)
    run.refresh_from_db()
    assert again.asked == [(SECOND, ["c2.p3"])]
    assert run.status == "succeeded"
    assert not edition.blocks.filter(text__startswith="[").exists()


def test_a_used_up_second_plan_makes_the_translation_wait_and_keeps_what_is_written(
    settings,
) -> None:
    from almonium_studio.ai.cli_calls import AllowanceUsedUp

    edition = _refusable(settings)
    first = settings.CODEX_TRANSLATION_MODEL

    class Full(_Refusing):
        def respond(self, body):
            if body["model"] == SECOND:
                raise AllowanceUsedUp("Allowance used up: every open Claude account refused.")
            return super().respond(body)

    with pytest.raises(AllowanceUsedUp):
        _translate(edition, Full({first: {"c2.p3"}}))
    run = edition.ai_runs.get()
    assert run.error.startswith("Allowance used up") and run.output_tokens == 2 * 1100
    assert "invalid_outputs" not in run.response_payload

    again = _Refusing({first: {"c2.p3"}})
    _translate(edition, again)
    # the writer that refused is not asked again after the wait either
    assert again.asked == [(SECOND, CHAPTER_TWO)]
    run.refresh_from_db()
    assert run.status == "succeeded" and run.output_tokens == 3 * 1100
