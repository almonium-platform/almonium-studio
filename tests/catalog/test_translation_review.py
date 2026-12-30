from __future__ import annotations

import json

import pytest

from almonium_studio.catalog.models import PipelineRun, TextQualityFinding
from almonium_studio.levels.fidelity_audit import audit_context
from almonium_studio.translations.ai_translation import (
    SUBSCRIPTION_TIER,
    create_parallel_translation,
    run_translation_inline,
)
from almonium_studio.translations.translation_review import merge, review_translation
from tests.catalog.test_ai_translation import canonical_edition, output_line, translated

pytestmark = pytest.mark.django_db

TRANSLATION = "Похмурої листопадової ночі я побачив завершення своїх трудів і зрадів."


def issue(quote, correction, *, kind="meaning", severity="material", reviewer="codex"):
    return {
        "block_id": "c1.p2",
        "source_quote": "accomplishment of my toils",
        "adapted_quote": quote,
        "kind": kind,
        "severity": severity,
        "explanation": "why",
        "suggested_correction": correction,
        "quote_verified": True,
        "reviewer": reviewer,
    }


class FakeReviewer:
    """Answers the three steps by the schema name of the request: review, opinion, wording."""

    def __init__(self, issues, *, agrees=True, better="", wording="", verdict="keep", fix=""):
        self.issues = issues
        self.verdict = verdict
        self.fix = fix
        self.agrees = agrees
        self.better = better
        self.wording = wording
        self.bodies = []

    def respond(self, body):
        self.bodies.append(body)
        step = body["text"]["format"]["name"]
        asked = json.loads(body["input"]).get("findings", [])
        if step == "second_opinion":
            payload = {
                "verdicts": [
                    {
                        "id": f["id"],
                        "real_error": self.agrees,
                        "reason": "second look",
                        "better_correction": self.better,
                    }
                    for f in asked
                ]
            }
        elif step == "adjudication":
            payload = {
                "rulings": [
                    {"id": f["id"], "verdict": self.verdict, "reason": "ruled", "new_fix": self.fix}
                    for f in asked
                ]
            }
        elif step == "final_wording":
            payload = {
                "replacements": [{"id": f["id"], "replacement": self.wording} for f in asked]
            }
        else:
            payload = {
                "issues": [
                    {k: v for k, v in i.items() if k not in ("quote_verified", "reviewer")}
                    for i in self.issues
                ],
                "assessment": "ok",
            }
        return {
            "output": [
                {
                    "type": "message",
                    "content": [
                        {"type": "output_text", "text": json.dumps(payload, ensure_ascii=False)}
                    ],
                }
            ],
            "usage": {"input_tokens": 100, "output_tokens": 50},
        }


def translated_edition(tier=SUBSCRIPTION_TIER):
    source = canonical_edition()
    edition = create_parallel_translation(
        source_edition=source,
        target_language="uk",
        register="period-faithful",
        tier=tier,
    )

    class Translator:
        name = "claude-code"

        def respond(self, body):
            line = output_line(
                "chapter-1",
                [translated("c1.h1", "Розділ I"), translated("c1.p2", TRANSLATION)],
            )
            return line["response"]["body"]

    run_translation_inline(str(edition.id), tier=tier, provider=Translator())
    edition.refresh_from_db()
    return edition


def test_merge_ranks_by_agreement_and_never_rejects():
    texts = {"c1.p2": TRANSLATION}
    merged = merge(
        {
            "claude-code": [
                issue("завершення своїх трудів", "здійснення своїх трудів", reviewer="claude-code"),
                issue("зрадів", "утішився", kind="style", severity="minor", reviewer="claude-code"),
            ],
            "codex": [
                issue("побачив завершення", "узрів завершення"),
                issue("Похмурої", "Понурої", kind="style", severity="minor"),
            ],
        },
        texts,
        author="claude-code",
    )

    by_quote = {m["adapted_quote"]: m for m in merged}
    assert len(merged) == 3
    both = by_quote["побачив завершення"]
    assert both["evidence"]["agreement"] == "both"
    assert both["evidence"]["reviewers"] == ["codex", "claude-code"]
    # the outside reviewer's wording is proposed; the translator's own is kept beside it
    assert both["suggested_correction"] == "узрів завершення"
    assert both["evidence"]["alternative_correction"] == "здійснення своїх трудів"
    assert by_quote["Похмурої"]["evidence"]["agreement"] == "outside"
    assert by_quote["зрадів"]["evidence"]["agreement"] == "author"
    # ranked: both, then the outside reviewer alone, then the translator's model alone
    assert [m["evidence"]["agreement"] for m in merged] == ["both", "outside", "author"]


def test_review_cross_checks_and_queues_every_finding():
    edition = translated_edition()
    # the Claude reviewer disputes what the outside reviewer raised; the outside reviewer
    # confirms what the Claude reviewer raised
    opus = FakeReviewer([issue("зрадів", "утішився")], agrees=False)
    outside = FakeReviewer([issue("завершення своїх трудів", "здійснення своїх трудів")])

    run = review_translation(str(edition.id), providers={"claude-code": opus, "codex": outside})

    assert run.status == PipelineRun.Status.SUCCEEDED
    assert run.summary["review"]["agreement"] == {"both": 0, "confirmed": 1, "disputed": 1}
    findings = {f.evidence["agreement"]: f for f in edition.text_quality_findings.all()}
    confirmed, disputed = findings["confirmed"], findings["disputed"]
    # findings are labelled with the models that raised and judged them
    assert confirmed.evidence["reviewers"] == ["claude-opus-5-6"]
    assert confirmed.evidence["second_opinion"]["by"] == "gpt-6.2-sol"
    assert confirmed.suggested_text == "утішився" and confirmed.code == "fidelity_material"
    # A "no" from the other reviewer keeps the finding and the reason, and takes the
    # replacement away: what one model alone believes cannot be applied with a click.
    assert disputed.status == TextQualityFinding.Status.OPEN
    assert disputed.original_text == "завершення своїх трудів"
    assert disputed.suggested_text == "" and disputed.code == "fidelity_uncertain"
    assert disputed.evidence["proposed_first"] == "здійснення своїх трудів"
    assert disputed.evidence["second_opinion"] == {"by": "claude-opus-5-6", "reason": "second look"}
    # nobody rules on it and nobody rewrites it: two readings and two second opinions
    assert len(opus.bodies) == 2 and len(outside.bodies) == 2
    # both reviewers saw the source and the translation, in the edition's languages
    assert "Ukrainian" in outside.bodies[0]["instructions"]
    assert json.loads(opus.bodies[0]["input"])["blocks"][1]["adapted"] == TRANSLATION


def test_a_better_correction_from_the_confirming_editor_is_the_one_queued():
    edition = translated_edition()
    opus = FakeReviewer([], better="досягнення своїх трудів")
    outside = FakeReviewer([issue("завершення своїх трудів", "здійснення своїх трудів")])

    review_translation(str(edition.id), providers={"claude-code": opus, "codex": outside})

    finding = edition.text_quality_findings.get()
    assert finding.suggested_text == "досягнення своїх трудів"
    assert finding.evidence["proposed_first"] == "здійснення своїх трудів"
    assert finding.evidence["agreement"] == "confirmed"


def test_the_editors_are_asked_only_for_what_misleads_or_stops_a_reader():
    edition = translated_edition()
    opus, outside = FakeReviewer([]), FakeReviewer([])

    review_translation(str(edition.id), providers={"claude-code": opus, "codex": outside})

    asked = outside.bodies[0]["instructions"]
    assert "Report only what would mislead or stop a reader" in asked
    assert "Do not report minor points" in asked


@pytest.mark.django_db(transaction=True)
def test_windows_read_in_parallel_record_the_same_findings():
    edition = translated_edition()
    outside = FakeReviewer([issue("побачив завершення", "узрів завершення")])
    opus = FakeReviewer([issue("побачив завершення", "уздрів завершення", reviewer="claude-code")])

    run = review_translation(
        str(edition.id),
        providers={"claude-code": opus, "codex": outside, "adjudicator": FakeReviewer([])},
    )

    assert run.status == PipelineRun.Status.SUCCEEDED
    finding = TextQualityFinding.objects.get(edition=edition)
    assert finding.evidence["agreement"] == "both"


def test_the_outside_reviewer_reads_at_the_effort_its_seat_names(settings):
    settings.TRANSLATION_REVIEWERS = "claude-code:claude-opus-5-5,codex:gpt-6.1-sol:medium"
    edition = translated_edition()
    outside, opus = FakeReviewer([]), FakeReviewer([])

    review_translation(
        str(edition.id),
        providers={"claude-code": opus, "codex": outside, "adjudicator": FakeReviewer([])},
    )

    assert outside.bodies[0]["reasoning"] == {"effort": "medium"}
    assert opus.bodies[0]["reasoning"] == {"effort": "high"}


def test_a_block_is_sent_once_however_many_findings_it_has():
    edition = translated_edition()
    outside = FakeReviewer(
        [
            issue("побачив завершення", "узрів завершення"),
            issue("Похмурої", "Понурої", kind="style", severity="minor"),
        ]
    )
    opus = FakeReviewer([])

    review_translation(
        str(edition.id),
        providers={"claude-code": opus, "codex": outside, "adjudicator": FakeReviewer([])},
    )

    # the second opinion on two findings in one paragraph carries that paragraph once
    asked = json.loads(opus.bodies[-1]["input"])
    assert list(asked["blocks"]) == ["c1.p2"]
    assert asked["blocks"]["c1.p2"]["translated"] == TRANSLATION
    assert [f["block_id"] for f in asked["findings"]] == ["c1.p2", "c1.p2"]
    assert all("translated" not in f and "source" not in f for f in asked["findings"])
    assert "given once under blocks" in opus.bodies[-1]["instructions"]


def test_a_reviewed_translation_shows_its_findings_in_the_audit_panel():
    edition = translated_edition()
    review_translation(
        str(edition.id),
        providers={
            "claude-code": FakeReviewer([]),
            "codex": FakeReviewer([issue("завершення своїх трудів", "здійснення своїх трудів")]),
            "adjudicator": FakeReviewer([]),
        },
    )

    context = audit_context(edition)

    assert context["fidelity_audit_state"] == "current"
    assert [f.suggested_text for f in context["fidelity_findings"]] == ["здійснення своїх трудів"]
    assert context["fidelity_counts"]["material"] == 1
    assert context["fidelity_applicable"] == 1
    # the review needs the CLI's login, so the panel offers no button to queue it
    assert context["fidelity_audit_enabled"] is False


def test_review_refuses_an_edition_that_is_not_a_machine_translation():
    with pytest.raises(ValueError, match="machine translation"):
        review_translation(str(canonical_edition().id))


def test_a_review_started_again_does_not_pay_twice_for_a_second_opinion():
    edition = translated_edition()
    opus = FakeReviewer([])
    outside = FakeReviewer([issue("завершення своїх трудів", "здійснення своїх трудів")])
    run = review_translation(str(edition.id), providers={"claude-code": opus, "codex": outside})
    assert len(opus.bodies) == 2  # its reading, and its second opinion on the other's finding

    # the review failed after the readings were paid for, and is started again
    PipelineRun.objects.filter(pk=run.pk).update(status=PipelineRun.Status.FAILED)
    edition.text_quality_findings.all().delete()
    again = review_translation(str(edition.id), providers={"claude-code": opus, "codex": outside})

    assert again.status == PipelineRun.Status.SUCCEEDED
    assert len(opus.bodies) == 2 and len(outside.bodies) == 1
    assert edition.text_quality_findings.count() == 1


def test_a_review_whose_worker_is_told_to_finish_is_ended_by_another_and_pays_once(monkeypatch):
    from almonium_studio.jobs import handover
    from tests.catalog.test_ai_translation import _two_chapters

    _, edition, translator = _two_chapters()
    run_translation_inline(str(edition.id), tier="codex", provider=translator(second_fails=False))

    class InTheFirstChapter(FakeReviewer):
        """Finds what it finds in the chapter that has the paragraph."""

        def respond(self, body):
            found, reading = self.issues, body["text"]["format"]["name"]
            if reading not in ("second_opinion", "adjudication", "final_wording"):
                self.issues = found if "c1.p2" in body["input"] else []
            try:
                return super().respond(body)
            finally:
                self.issues = found

    opus = FakeReviewer([])
    outside = InTheFirstChapter([issue("побачив завершення", "узрів завершення")])
    providers = {"claude-code": opus, "codex": outside}
    # the worker is told to finish while the first chapter is being read
    monkeypatch.setattr(handover, "asked", lambda: bool(opus.bodies))

    with pytest.raises(handover.HandedOver):
        review_translation(str(edition.id), providers=providers)

    # the chapter in hand was read by both and the finding got its second opinion; the other
    # chapter was not begun, and the review is anybody's again and did not fail
    assert (len(opus.bodies), len(outside.bodies)) == (2, 1)
    run = PipelineRun.objects.get(idempotency_key__contains="translation-review")
    assert run.status == PipelineRun.Status.QUEUED and not run.error
    assert not edition.text_quality_findings.exists()

    monkeypatch.setattr(handover, "asked", lambda: False)
    again = review_translation(str(edition.id), providers=providers)

    # the worker it went to reads the second chapter only, and files what both found
    assert again.pk == run.pk and again.status == PipelineRun.Status.SUCCEEDED
    assert (len(opus.bodies), len(outside.bodies)) == (3, 2)
    assert edition.text_quality_findings.count() == 1


def test_a_call_that_failed_after_the_model_answered_is_in_the_ledger():
    from almonium_studio.ai.cli_calls import CallFailed
    from almonium_studio.catalog.models import AIRun

    edition = translated_edition()

    class Garbled:
        def respond(self, body):
            raise CallFailed(
                "The answer does not fit the schema asked for",
                {"usage": {"input_tokens": 9000, "output_tokens": 700}},
            )

    with pytest.raises(CallFailed):
        review_translation(
            str(edition.id), providers={"claude-code": Garbled(), "codex": FakeReviewer([])}
        )

    failed = AIRun.objects.get(status=AIRun.Status.FAILED)
    assert (failed.input_tokens, failed.output_tokens) == (9000, 700)
    assert failed.estimated_cost_usd > 0


def test_the_two_editors_are_named_as_seats_and_must_be_from_different_vendors(settings):
    from almonium_studio.translations.translation_review import reviewers

    settings.TRANSLATION_REVIEWERS = "claude-code:claude-opus-5-5,codex:gpt-6-astra"
    assert [(r["name"], r["model"]) for r in reviewers()] == [
        ("claude-code", "claude-opus-5-5"),
        ("codex", "gpt-6-astra"),
    ]
    settings.TRANSLATION_REVIEWERS = "codex:gpt-6.1-sol,codex:gpt-6-astra"
    with pytest.raises(ValueError, match="different providers"):
        reviewers()


CORRECTED = "Похмурої листопадової ночі я побачив здійснення своїх трудів і зрадів."


def rewrite(edition, block_id, text):
    """A correction written in or a paragraph rewritten: the block's text is another now."""

    edition.blocks.filter(block_id=block_id).update(text=text)


def read_blocks(reviewer, call=-1):
    """The paragraphs one of a reviewer's calls carried."""

    return [pair["block_id"] for pair in json.loads(reviewer.bodies[call]["input"])["blocks"]]


def test_a_chapter_read_before_sends_the_editors_only_the_paragraphs_that_changed():
    from almonium_studio.catalog.models import AIRun
    from almonium_studio.translations.translation_review import CHANGED_ONLY_NOTE

    edition = translated_edition()
    opus, outside = FakeReviewer([]), FakeReviewer([])
    providers = {"claude-code": opus, "codex": outside}
    first = review_translation(str(edition.id), providers=providers)
    # the first reading is of the whole chapter and says nothing of a selection
    assert read_blocks(opus) == read_blocks(outside) == ["c1.h1", "c1.p2"]
    assert "note" not in json.loads(opus.bodies[0]["input"])
    assert first.summary["review"]["paragraphs"] == {"read": 2, "of": 2}

    rewrite(edition, "c1.p2", CORRECTED)
    second = review_translation(str(edition.id), providers=providers)

    assert second.pk != first.pk and second.status == PipelineRun.Status.SUCCEEDED
    # one call each, carrying the changed paragraph alone, with the text as it stands now
    assert len(opus.bodies) == len(outside.bodies) == 2
    assert read_blocks(opus) == read_blocks(outside) == ["c1.p2"]
    sent = json.loads(outside.bodies[-1]["input"])
    assert sent["blocks"][0]["adapted"] == CORRECTED
    assert sent["note"] == CHANGED_ONLY_NOTE
    assert second.summary["review"]["paragraphs"] == {"read": 1, "of": 2}
    # the ledger says the reading left a paragraph out
    reread = AIRun.objects.filter(pipeline_run=second)
    assert [call.request_payload["read_before"] for call in reread] == [1, 1]

    # the same text reviewed once more finds both readings and pays nothing
    PipelineRun.objects.filter(pk=second.pk).update(status=PipelineRun.Status.FAILED)
    again = review_translation(str(edition.id), providers=providers)
    assert again.pk == second.pk and again.status == PipelineRun.Status.SUCCEEDED
    assert len(opus.bodies) == len(outside.bodies) == 2
    assert again.summary["review"]["paragraphs"] == {"read": 1, "of": 2}


def test_findings_in_paragraphs_that_did_not_change_are_kept_and_the_others_read_afresh():
    edition = translated_edition()
    # one editor's finding the other refuses: it stays open for a person, with no replacement
    opus = FakeReviewer([], agrees=False)
    outside = FakeReviewer([issue("завершення своїх трудів", "здійснення своїх трудів")])
    providers = {"claude-code": opus, "codex": outside}
    review_translation(str(edition.id), providers=providers)
    finding = edition.text_quality_findings.get()
    assert finding.status == TextQualityFinding.Status.OPEN

    # the heading changes; the paragraph with the finding is not sent again
    rewrite(edition, "c1.h1", "Розділ перший")
    outside.issues = []
    second = review_translation(str(edition.id), providers=providers)

    assert read_blocks(outside) == ["c1.h1"]
    finding.refresh_from_db()
    assert finding.status == TextQualityFinding.Status.OPEN
    assert finding.input_hash == second.input_hash
    assert second.summary["review"]["kept_findings"] == 1
    assert audit_context(edition)["fidelity_open_total"] == 1

    # now its own paragraph changes: the editors read it again, raise nothing, and the old
    # finding, which was about words that are gone, is superseded
    rewrite(edition, "c1.p2", CORRECTED)
    third = review_translation(str(edition.id), providers=providers)

    assert read_blocks(outside) == ["c1.p2"]
    finding.refresh_from_db()
    assert finding.status == TextQualityFinding.Status.SUPERSEDED
    assert third.summary["review"]["kept_findings"] == 0


EARLIER = "claude-code:claude-opus-5-5,codex:gpt-6-astra:medium"
NEXT_VERSIONS = "claude-code:claude-opus-5-6,codex:gpt-6.2-sol:medium"


def test_the_editors_next_versions_read_only_what_the_earlier_ones_did_not(settings):
    """An editor's reading stands when its model moves to the next version.

    Until 25 December 2026 a reading counted for the model's name, and after the editors
    moved on 22 December a corrected translation went to both again in full.
    """

    settings.TRANSLATION_REVIEWERS = EARLIER
    edition = translated_edition()
    opus, outside = FakeReviewer([]), FakeReviewer([])
    providers = {"claude-code": opus, "codex": outside}
    review_translation(str(edition.id), providers=providers)

    settings.TRANSLATION_REVIEWERS = NEXT_VERSIONS
    rewrite(edition, "c1.p2", CORRECTED)
    second = review_translation(str(edition.id), providers=providers)

    # the heading both earlier versions read as it stands is not sent to the new ones
    assert read_blocks(opus) == read_blocks(outside) == ["c1.p2"]
    assert [body["model"] for body in (opus.bodies[-1], outside.bodies[-1])] == [
        "claude-opus-5-6",
        "gpt-6.2-sol",
    ]
    assert second.summary["review"]["paragraphs"] == {"read": 1, "of": 2}


def test_a_review_cut_off_before_the_editors_moved_on_is_finished_from_what_was_read(settings):
    settings.TRANSLATION_REVIEWERS = EARLIER
    edition = translated_edition()
    opus, outside = FakeReviewer([]), FakeReviewer([])
    providers = {"claude-code": opus, "codex": outside}
    first = review_translation(str(edition.id), providers=providers)
    PipelineRun.objects.filter(pk=first.pk).update(status=PipelineRun.Status.FAILED)

    settings.TRANSLATION_REVIEWERS = NEXT_VERSIONS
    again = review_translation(str(edition.id), providers=providers)

    # every window's answer is found; nobody is asked anything
    assert again.pk == first.pk and again.status == PipelineRun.Status.SUCCEEDED
    assert len(opus.bodies) == len(outside.bodies) == 1


def test_an_editor_named_as_discarded_is_read_again(settings, monkeypatch):
    from almonium_studio.translations import translation_review

    settings.TRANSLATION_REVIEWERS = EARLIER
    edition = translated_edition()
    opus, outside = FakeReviewer([]), FakeReviewer([])
    providers = {"claude-code": opus, "codex": outside}
    review_translation(str(edition.id), providers=providers)

    # dropping a model's readings is said by name; it never follows from a new version
    monkeypatch.setattr(translation_review, "DISCARDED_REVIEW_MODELS", frozenset({"gpt-6-astra"}))
    settings.TRANSLATION_REVIEWERS = NEXT_VERSIONS
    rewrite(edition, "c1.p2", CORRECTED)
    review_translation(str(edition.id), providers=providers)

    # a paragraph is left out only when both have read it, so both get the whole chapter
    assert read_blocks(opus) == read_blocks(outside) == ["c1.h1", "c1.p2"]
    assert "note" not in json.loads(outside.bodies[-1]["input"])


def test_another_effort_in_an_editors_seat_reads_the_whole_chapter(settings):
    settings.TRANSLATION_REVIEWERS = EARLIER
    edition = translated_edition()
    opus, outside = FakeReviewer([]), FakeReviewer([])
    providers = {"claude-code": opus, "codex": outside}
    review_translation(str(edition.id), providers=providers)

    # the same model asked to think harder was not asked the same thing
    settings.TRANSLATION_REVIEWERS = "claude-code:claude-opus-5-5,codex:gpt-6-astra:high"
    rewrite(edition, "c1.p2", CORRECTED)
    review_translation(str(edition.id), providers=providers)

    assert read_blocks(opus) == read_blocks(outside) == ["c1.h1", "c1.p2"]


def test_a_review_of_some_chapters_leaves_the_findings_of_the_others_open():
    edition = translated_edition()
    raised = [issue("завершення своїх трудів", "здійснення своїх трудів")]
    providers = {"claude-code": FakeReviewer([]), "codex": FakeReviewer(raised)}
    review_translation(str(edition.id), providers=providers)
    finding = edition.text_quality_findings.get()

    second = edition.chapters.create(sequence=2, title="II")
    edition.blocks.filter(block_id="c1.h1").update(chapter=second, text="Розділ другий")
    quiet = {"claude-code": FakeReviewer([]), "codex": FakeReviewer([])}
    run = review_translation(str(edition.id), chapters=[2], providers=quiet)

    assert run.summary["partial"] and read_blocks(quiet["codex"]) == ["c1.h1"]
    finding.refresh_from_db()
    assert finding.status == TextQualityFinding.Status.OPEN
    # only a reading of its own chapter, once it is corrected, puts it away
    rewrite(edition, "c1.p2", CORRECTED)
    review_translation(str(edition.id), chapters=[1], providers=quiet)
    finding.refresh_from_db()
    assert finding.status == TextQualityFinding.Status.SUPERSEDED


def test_the_translator_is_the_model_of_the_translation_not_of_the_summaries_after_it() -> None:
    from almonium_studio.catalog.models import AIRun, ModelConfiguration, PromptTemplate
    from almonium_studio.translations.ai_translation import PROMPT_NAME, create_parallel_translation
    from almonium_studio.translations.translation_review import _translated_by

    edition = create_parallel_translation(
        source_edition=canonical_edition(),
        target_language="uk",
        register="period-faithful",
        tier="quality",
    )

    def succeeded(prompt: str, provider: str, model: str) -> None:
        AIRun.objects.create(
            edition=edition,
            status=AIRun.Status.SUCCEEDED,
            model_configuration=ModelConfiguration.objects.create(
                name=f"{provider}-{prompt}",
                provider=provider,
                model=model,
                purpose="literary_translation",
            ),
            prompt_template=PromptTemplate.objects.create(
                name=prompt, version=1, purpose="literary_translation"
            ),
        )

    succeeded(PROMPT_NAME, "claude-code", "claude-opus-5-6")
    succeeded("literary-chapter-summary", "codex", "gpt-5.6-terra")

    assert _translated_by(edition) == ("claude-code", "claude-opus-5-6")


def test_unavailable_first_editor_does_not_block_any_window_or_publish_partial_findings():
    from almonium_studio.ai.cli_calls import NetworkDown
    from tests.catalog.test_ai_translation import _two_chapters

    _, edition, translator = _two_chapters()
    run_translation_inline(str(edition.id), tier="codex", provider=translator(second_fails=False))

    class Away:
        def respond(self, body):
            raise NetworkDown("offline")

    other = FakeReviewer([])
    with pytest.raises(NetworkDown):
        review_translation(str(edition.id), providers={"claude-code": Away(), "codex": other})
    assert len(other.bodies) == 2
    assert not edition.text_quality_findings.exists()
    back = FakeReviewer([])
    result = review_translation(str(edition.id), providers={"claude-code": back, "codex": other})
    assert result.status == "succeeded" and len(other.bodies) == len(back.bodies) == 2
