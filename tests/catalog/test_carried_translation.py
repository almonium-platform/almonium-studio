from __future__ import annotations

import json
import re
import uuid

import pytest
from django.core.management import call_command

from almonium_studio.catalog.models import AIRun, Chapter, ContentBlock, Edition
from almonium_studio.translations.ai_translation import (
    CODEX_TIER,
    create_parallel_translation,
    run_translation_inline,
)
from almonium_studio.translations.carried_translation import _respelled, carry, stored
from tests.catalog.test_ai_translation import canonical_edition, output_line, translated

pytestmark = pytest.mark.django_db

UKRAINIAN = {
    "c1.h1": "Розділ I",
    "c1.p2": "Похмурої листопадової ночі я побачив завершення своїх трудів.",
    "c2.p1": "Дощ усю ніч сумно\nстукав у шибки",
    "c2.p2": ", і свічка вже догорала на столі.",
    "c2.vs3": "Спи, моя радість, засни,",
    "c2.vs4": "в домі погасли вогні.",
    "c3.p1": "Наступного ранку я вийшов з дому і довго блукав вулицями міста.",
}


class Translator:
    """Answers with the Ukrainian of every block it is shown and remembers what it was shown."""

    name = "codex"

    def __init__(self):
        self.asked = []

    def respond(self, body):
        ids = re.findall(r'"block_id": "([^"]+)"', body["input"])
        self.asked.append(ids)
        return output_line("", [translated(one, UKRAINIAN[one]) for one in ids])["response"]["body"]


def _block(source: Edition, chapter: Chapter, block_id: str, text: str, kind="paragraph"):
    return ContentBlock.objects.create(
        edition=source,
        chapter=chapter,
        block_id=block_id,
        sequence=chapter.blocks.count() + 1,
        block_type=kind,
        text=text,
        align_group=uuid.uuid4(),
    )


def _written_elsewhere(monkeypatch) -> tuple[Edition, Edition, dict]:
    """A book as the other Studio has it, its Ukrainian translation, and the answers of a
    run there that got every chapter back and never finished."""

    from almonium_studio.translations import ai_translation

    source = canonical_edition()
    second = Chapter.objects.create(edition=source, sequence=2, title="Chapter II")
    # a paragraph the old import cut in two, its first half in the lines of the print
    _block(source, second, "c2.p1", "The rain pattered dismally\nagainst the panes all night")
    _block(source, second, "c2.p2", ", and my candle was nearly burnt out.")
    # and a song it read as two paragraphs of one line
    _block(source, second, "c2.vs3", "Sleep, my little one, sleep,")
    _block(source, second, "c2.vs4", "the lights in the house are low.")
    edition = create_parallel_translation(
        source_edition=source, target_language="uk", register="period-faithful", tier=CODEX_TIER
    )

    def worker_dies(*args, **kwargs):
        raise RuntimeError("the worker was restarted")

    with monkeypatch.context() as patched:
        patched.setattr(ai_translation, "complete_translation_batch", worker_dies)
        with pytest.raises(RuntimeError):
            run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=Translator())
    answers = json.loads(json.dumps(stored(edition)))
    # this Studio's ledger never held that run
    AIRun.objects.filter(edition=edition).delete()
    return source, edition, answers


def _recut(source: Edition) -> None:
    """What was done to the book where the library is kept: a page before the story went,
    the paragraph is one paragraph on one line, and the song is one stanza."""

    Chapter.objects.filter(edition=source, title="Chapter I").update(sequence=0)
    Chapter.objects.filter(edition=source, sequence=2).update(sequence=1)
    ContentBlock.objects.filter(edition=source, block_id__in=["c2.p2", "c2.vs4"]).delete()
    paragraph = ContentBlock.objects.get(edition=source, block_id="c2.p1")
    paragraph.text = (
        "The rain pattered dismally against the panes all night, "
        "and my candle was nearly burnt out."
    )
    paragraph.save()
    song = ContentBlock.objects.get(edition=source, block_id="c2.vs3")
    song.text = "Sleep, my little one, sleep,\nthe lights in the house are low."
    song.block_type = ContentBlock.BlockType.VERSE_STANZA
    song.save()


def test_the_answers_are_read_by_paragraph_with_the_text_they_were_written_from(
    monkeypatch,
) -> None:
    source, edition, answers = _written_elsewhere(monkeypatch)

    assert [one[0] for one in answers["paragraphs"]] == [
        "c1.h1",
        "c1.p2",
        "c2.p1",
        "c2.p2",
        "c2.vs3",
        "c2.vs4",
    ]
    assert answers["paragraphs"][2][1].startswith("The rain pattered dismally\nagainst")
    assert answers["paragraphs"][2][2]["text"] == UKRAINIAN["c2.p1"]
    assert answers["runs"][0]["paragraphs"] == 6


def test_chapters_written_elsewhere_are_not_asked_for_when_the_translation_is_started(
    monkeypatch,
) -> None:
    source, edition, answers = _written_elsewhere(monkeypatch)
    _recut(source)
    third = Chapter.objects.create(edition=source, sequence=2, title="Chapter III")
    _block(source, third, "c3.p1", "The next morning I left the house and walked the streets.")

    preview = carry(edition, answers, tier=CODEX_TIER)
    assert preview.run is None and not AIRun.objects.filter(edition=edition).exists()

    found = carry(edition, answers, tier=CODEX_TIER, apply=True)

    assert sorted(found.lines) == ["chapter-0", "chapter-1"]
    assert found.left == {"chapter-2": "c3.p1 has no answer"}
    assert found.how == {"same": 2, "joined": 2}
    assert found.run.status == "failed" and found.run.imported_answer
    assert found.run.output_tokens == 0 and found.run.estimated_cost_usd is None
    # filing them twice files them once
    assert carry(edition, answers, tier=CODEX_TIER, apply=True).run.pk == found.run.pk

    working = Translator()
    run = run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=working)

    run.refresh_from_db()
    assert run.status == "succeeded" and working.asked == [["c3.p1"]]
    # the lines of the paragraph are one line and its halves one sentence; the song keeps its
    # lines
    assert edition.blocks.get(block_id="c2.p1").text == (
        "Дощ усю ніч сумно стукав у шибки, і свічка вже догорала на столі."
    )
    assert edition.blocks.get(block_id="c2.vs3").text == (
        "Спи, моя радість, засни,\nв домі погасли вогні."
    )
    assert edition.blocks.get(block_id="c1.p2").text == UKRAINIAN["c1.p2"]
    assert edition.blocks.get(block_id="c3.p1").text == UKRAINIAN["c3.p1"]


def test_a_translation_written_from_carried_chapters_names_the_model_that_wrote_them(
    monkeypatch,
) -> None:
    source, edition, answers = _written_elsewhere(monkeypatch)
    third = Chapter.objects.create(edition=source, sequence=3, title="Chapter III")
    _block(source, third, "c3.p1", "The next morning I left the house and walked the streets.")
    # the other Studio wrote with the model of that month
    answers["runs"][0].update(provider="codex", model="gpt-6.1-sol")

    found = carry(edition, answers, tier=CODEX_TIER, apply=True)
    assert found.run.model_configuration.model == "gpt-6.1-sol"

    run = run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=Translator())

    run.refresh_from_db()
    # two chapters of three are the other model's, and the run says so; each block names its own
    assert run.status == "succeeded" and run.model_configuration.model == "gpt-6.1-sol"
    assert run.model_configuration.purpose == "literary_translation"
    asked_today = edition.blocks.get(block_id="c3.p1")
    assert edition.blocks.get(block_id="c1.p2").attributes["translation"]["model"] == "gpt-6.1-sol"
    assert asked_today.attributes["translation"]["model"] != "gpt-6.1-sol"


def test_a_paragraph_that_holds_other_words_today_has_its_chapter_asked_again(
    monkeypatch,
) -> None:
    source, edition, answers = _written_elsewhere(monkeypatch)
    ContentBlock.objects.filter(edition=source, block_id="c1.p2").update(
        text="It was on a bright morning of May that I began my toils."
    )

    found = carry(edition, answers, tier=CODEX_TIER, apply=True)

    assert sorted(found.lines) == ["chapter-2"]
    assert found.left == {"chapter-1": "c1.p2 holds other words than its answer was written from"}


def test_marks_and_a_respelled_letter_keep_the_answer_and_the_checks_still_refuse(
    monkeypatch,
) -> None:
    source, edition, answers = _written_elsewhere(monkeypatch)
    # "accomplishment" spelled another way, other quotation marks around nothing
    ContentBlock.objects.filter(edition=source, block_id="c1.p2").update(
        text="It was on a dreary night of November that I beheld the accomplishement of my toils…"
    )
    # the answer for chapter 2 is the English it was asked to translate
    for one in answers["paragraphs"][2:]:
        one[2]["text"] = one[1]

    found = carry(edition, answers, tier=CODEX_TIER)

    assert found.how == {"same": 1, "respelled": 1}
    assert list(found.left) == ["chapter-2"]
    assert "copied in the source language" in found.left["chapter-2"]


def test_only_a_few_letters_of_spelling_may_differ() -> None:
    long = "dassollenachdenwortendesaltenherrnnichtsoleichtzutunseinsagtesie" * 2
    assert _respelled(long.replace("tun", "thun", 1), long)
    assert _respelled("erstandinderthürundsah" + "x" * 30, "erstandindertürundsah" + "x" * 30)
    assert not _respelled("ja", "je")
    assert not _respelled("ergingnichtnachhause" + "x" * 30, "ergingnachhause" + "x" * 30)


def test_the_command_reads_here_and_files_and_starts_there(monkeypatch, tmp_path) -> None:
    from almonium_studio.translations import ai_translation
    from almonium_studio.translations import tasks as translations_tasks

    source = canonical_edition()
    edition = create_parallel_translation(
        source_edition=source, target_language="uk", register="period-faithful", tier=CODEX_TIER
    )

    def worker_dies(*args, **kwargs):
        raise RuntimeError("the worker was restarted")

    with monkeypatch.context() as patched:
        patched.setattr(ai_translation, "complete_translation_batch", worker_dies)
        with pytest.raises(RuntimeError):
            run_translation_inline(str(edition.id), tier=CODEX_TIER, provider=Translator())
    file = tmp_path / "answers.json"
    call_command("carry_translation", str(file), "--read", edition.slug)
    AIRun.objects.filter(edition=edition).delete()

    started = []
    monkeypatch.setattr(
        translations_tasks.translate_edition_on_plan, "delay", lambda *args: started.append(args)
    )
    call_command("carry_translation", str(file), "--tier", CODEX_TIER)
    assert not AIRun.objects.filter(edition=edition).exists() and not started

    call_command("carry_translation", str(file), "--tier", CODEX_TIER, "--start")

    filed = AIRun.objects.get(edition=edition)
    assert list(filed.response_payload["direct_lines"]) == ["chapter-1"]
