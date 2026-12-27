"""Which form of a language we write (the line every writer is given), which Portuguese a
text says it is, and a text of ours put into the other Portuguese where it stands."""

import json
import re
from io import StringIO

import pytest
from django.core.management import call_command

from almonium_studio.ai.adaptation import pilot_prompt
from almonium_studio.catalog.models import (
    AIRun,
    Edition,
    EditionArtifact,
    PromptTemplate,
    TextQualityFinding,
)
from almonium_studio.catalog.review_items import review_items
from almonium_studio.levels.adaptation import digest, queue_pilot, run_pilot
from almonium_studio.levels.book_adaptation import generation_spec
from almonium_studio.processing import spelling
from almonium_studio.processing.text_edits import applied
from almonium_studio.publishing.publication import publication_payload
from almonium_studio.spellings import variety_rewrite
from almonium_studio.spellings.spelling import (
    WRITTEN_CODE,
    learn_variety,
    measure,
    published_spelling,
    writer_note,
    written_in,
)
from almonium_studio.spellings.variety_rewrite import edits, refused, rewrite, stretches
from tests.catalog.test_original_variety import answers, original
from tests.catalog.test_panel_analysis import edition  # noqa: F401
from tests.catalog.test_spelling import AMERICAN, BRITISH, Writer, _edition
from tests.catalog.test_spelling_mend import _book, _read, _texts

pytestmark = pytest.mark.django_db

BRAZILIAN = "Ela estava lendo o jornal, e ele estava esperando o trem na estação."
EUROPEAN = "Ela estava a ler o jornal, e ele estava a esperar o comboio na estação."


def _ours(slug, texts, source, kind=Edition.EditionType.MACHINE_TRANSLATION, language="pt"):
    return _edition(
        slug,
        texts,
        language=language,
        work=source.work,
        source_edition=source,
        edition_type=kind,
    )


# -- the line a writer is given ------------------------------------------------------------


def test_a_writer_is_told_which_form_of_the_language_to_write():
    british = _edition("gb", [BRITISH] * 3)
    french = _edition("fr", ["La couleur grise."], language="fr")
    machado = _edition("casmurro", [BRAZILIAN], language="pt")

    assert writer_note(british, "en") == (
        "FORM OF THE LANGUAGE\n"
        "Write British English, in spelling and in words: colour, centre, towards."
    )
    assert "Write American English" in writer_note(french, "en")
    assert "today's spelling" in writer_note(french, "de")
    # what we write in Portuguese is Brazilian
    assert "Write Brazilian Portuguese" in writer_note(french, "pt")
    # a level follows its author, and says nothing where nobody knows what the author wrote
    assert writer_note(machado, "pt") == ""
    machado.work.original_variety = "pt-PT"
    assert "Write European Portuguese" in writer_note(machado, "pt")
    machado.work.original_variety = "pt-BR"
    assert "Write Brazilian Portuguese" in writer_note(machado, "pt")
    # he wrote no English: a translation of him is American like any other
    assert written_in(machado, "en") == spelling.AMERICAN
    # nothing is decided for Spanish
    assert writer_note(french, "es") == ""


def test_the_line_rides_on_the_request_and_not_on_the_saved_prompt(settings, monkeypatch):
    settings.OPENAI_API_KEY = "fake"
    settings.OPENAI_TRANSLATION_QUALITY_MODEL = "test-model"
    monkeypatch.setattr("almonium_studio.levels.tasks.adapt_chapter_pilot.delay", lambda _: None)
    source = _edition("gatsby", [BRITISH] * 3, cefr_level="C1", status=Edition.Status.READY)
    version, text = pilot_prompt("B2", "en")

    run = queue_pilot(source.id, source.chapters.get().id, dispatch=False)

    sent = run.ai_runs.get().request_payload["body"]["instructions"]
    assert sent.endswith(
        "\nFORM OF THE LANGUAGE\n"
        "Write British English, in spelling and in words: colour, centre, towards."
    )
    # the prompt that is saved, versioned and hashed is the one it was
    saved = PromptTemplate.objects.get(purpose="level_adaptation")
    assert (saved.version, saved.system_prompt) == (version, text)
    assert "FORM OF THE LANGUAGE" not in text
    spec = generation_spec("B2", "en")
    assert (spec["prompt_version"], spec["prompt_hash"]) == (version, digest(text))


def test_a_chapter_paid_for_before_the_line_is_not_bought_again(settings, monkeypatch):
    settings.OPENAI_API_KEY = "fake"
    settings.OPENAI_TRANSLATION_QUALITY_MODEL = "test-model"
    monkeypatch.setattr("almonium_studio.levels.tasks.adapt_chapter_pilot.delay", lambda _: None)
    source = _edition("gatsby", [BRITISH] * 3, cefr_level="C1", status=Edition.Status.READY)
    chapter = source.chapters.get()
    # as it was asked for before any writer was told
    with monkeypatch.context() as before:
        before.setattr("almonium_studio.levels.adaptation.writer_note", lambda *_: "")
        first = queue_pilot(source.id, chapter.id, dispatch=False)
    run_pilot(first.id, provider=Writer({"b1": "The grey room was a favourite."}))
    paid = first.ai_runs.get()
    assert "FORM OF THE LANGUAGE" not in paid.request_payload["body"]["instructions"]

    again = queue_pilot(source.id, chapter.id, dispatch=False)

    assert again.pk != first.pk
    taken = again.ai_runs.get()
    assert taken.request_payload["reused_from"] == str(paid.id)
    assert taken.response_payload["raw"] == paid.response_payload["raw"]


def test_a_translator_is_told_and_its_run_is_the_one_it_was(monkeypatch):
    from almonium_studio.translations.ai_translation import (
        create_parallel_translation,
        submit_translation_batch,
    )
    from tests.catalog.test_ai_translation import fake_provider

    source = _edition(
        "rouge",
        ["Ce fut par une lugubre nuit de novembre que je vis enfin mes travaux accomplis."],
        language="fr",
        parallel_role=Edition.ParallelRole.CANONICAL,
    )
    translation = create_parallel_translation(
        source_edition=source, target_language="pt", register="period-faithful", tier="quality"
    )
    sink: dict = {}
    fake_provider(monkeypatch, sink)
    with monkeypatch.context() as before:
        before.setattr("almonium_studio.translations.ai_translation.writer_note", lambda *_: "")
        untold = submit_translation_batch(str(translation.id), tier="quality")
    assert "FORM OF THE LANGUAGE" not in sink["requests"][0]["body"]["instructions"]
    AIRun.objects.filter(pk=untold.pk).update(status=AIRun.Status.FAILED)

    told = submit_translation_batch(str(translation.id), tier="quality")

    assert sink["requests"][0]["body"]["instructions"].endswith(
        "\n\nFORM OF THE LANGUAGE\n"
        "Write Brazilian Portuguese, in grammar, words and spelling: está fazendo and not "
        "está a fazer; você, trem, ônibus, fato."
    )
    # the same run under the same key: a translation that waits is not another one now
    assert told.pk == untold.pk
    assert "FORM OF THE LANGUAGE" not in told.prompt_template.system_prompt


# -- which Portuguese a text says it is ----------------------------------------------------


def test_a_portuguese_text_of_ours_is_counted_and_an_original_says_what_its_author_wrote():
    machado = _edition("casmurro", [EUROPEAN] * 9, language="pt", edition_type="original")
    level = _ours("casmurro-b1", [BRAZILIAN] * 9, machado, Edition.EditionType.ADAPTATION)

    # a novel of the nineteenth century says "está a fazer" in Brazil too: it is not counted
    assert measure(machado) is None
    assert not machado.artifacts.filter(kind=EditionArtifact.Kind.SPELLING).exists()
    assert published_spelling(machado) is None
    machado.work.original_variety = "pt-BR"
    machado.work.save(update_fields=["original_variety"])
    assert published_spelling(machado) == publication_payload(machado)["spelling"] == "pt-BR"
    assert not machado.warnings.exists()

    assert measure(level)["counts"] == {"pt-BR": 18, "pt-PT": 0}
    assert published_spelling(level) == "pt-BR"
    assert not level.warnings.exists()
    # a text of ours that goes both ways says nothing
    undset = _edition("jenny", ["Musikken kom opover gaten."], language="no")
    both = _ours("jenny-pt", [BRAZILIAN] * 5 + [EUROPEAN] * 4, undset)
    assert measure(both)["spelling"] == spelling.MIXED
    assert published_spelling(both) is None and not both.warnings.exists()


def test_a_level_counts_only_what_it_wrote_itself():
    # a Brazilian of 1890 writes "estava a ler", and so do the Portuguese in his book
    azevedo = _edition(
        "cortico",
        [EUROPEAN] * 5 + ["O trem partiu cedo."] * 4,
        language="pt",
        edition_type="original",
    )
    azevedo.work.original_variety = "pt-BR"
    azevedo.work.save(update_fields=["original_variety"])
    # two of his paragraphs kept, three put into other words with his turns in another
    # tense, and four the level wrote itself
    retold = EUROPEAN.replace("estava a ler o jornal", "estivesse a ler o livro")
    level = _ours(
        "cortico-b2", [EUROPEAN] * 2 + [retold] * 3 + [BRAZILIAN] * 4, azevedo, "adaptation"
    )

    payload = measure(level)

    # his ten turns are not the level's, and eight of its own are too few for a label
    assert payload["counts"] == {"pt-BR": 8, "pt-PT": 0}
    assert payload["authors"] == {"pt-BR": 0, "pt-PT": 10}
    assert payload["spelling"] == ""
    # so it says what its original says, the Portuguese of its author
    assert published_spelling(level) == publication_payload(level)["spelling"] == "pt-BR"
    assert not level.warnings.filter(code=WRITTEN_CODE).exists()
    out = StringIO()
    call_command("measure_spelling", "--only", level.slug, "--dry-run", stdout=out)
    assert out.getvalue().startswith(
        "cortico-b2: too little of its own to say, so its author's pt-BR (8 times the "
        "Brazilian way (está fazendo), 0 the European way (está a fazer); the author's own, "
        "not counted: 0 and 10)"
    )

    # one paragraph of its own the other way among so few, and it says nothing
    level.blocks.filter(block_id="b9").update(text=EUROPEAN)
    assert measure(level)["counts"] == {"pt-BR": 6, "pt-PT": 2}
    assert published_spelling(level) is None
    assert not level.warnings.filter(code=WRITTEN_CODE).exists()

    # a level whose own writing is clearly the other Portuguese says that, and is held to his
    level.blocks.filter(block_id__in=["b6", "b7", "b8", "b9"]).update(text=EUROPEAN * 4)
    assert measure(level)["spelling"] == published_spelling(level) == "pt-PT"
    assert level.warnings.filter(code=WRITTEN_CODE, resolved_at=None).exists()

    # where nobody knows which Portuguese the author wrote there is nothing to follow
    level.blocks.filter(block_id__in=["b6", "b7", "b8", "b9"]).update(text=BRAZILIAN)
    azevedo.work.original_variety = ""
    azevedo.work.save(update_fields=["original_variety"])
    level.refresh_from_db()
    assert measure(level)["counts"] == {"pt-BR": 8, "pt-PT": 0}
    assert published_spelling(level) is None


def test_a_translation_somebody_else_made_says_nothing():
    twain = _edition("huck", [AMERICAN] * 3)
    twain.work.original_variety = "en-US"
    twain.work.save(update_fields=["original_variety"])
    theirs = _ours("huck-pt", [EUROPEAN] * 9, twain, Edition.EditionType.HUMAN_TRANSLATION)

    assert measure(theirs) is None
    assert published_spelling(theirs) is None


def test_a_text_of_ours_in_the_other_portuguese_is_a_review_item_until_it_is_put_right():
    undset = _edition("jenny", ["Musikken kom opover gaten."], language="no")
    translation = _ours("jenny-pt", [EUROPEAN] * 9, undset)

    assert measure(translation)["spelling"] == "pt-PT"
    # what it is, is what a reader is told
    assert published_spelling(translation) == "pt-PT"
    item = translation.warnings.get(code=WRITTEN_CODE)
    assert item.message == (
        "This text reads as European Portuguese (0 times the Brazilian way (está fazendo), "
        "18 the European way (está a fazer)), and it was to be written in Brazilian "
        "Portuguese. Put it into Brazilian Portuguese where it stands (manage.py "
        "rewrite_variety --only jenny-pt --apply), or resolve this item to keep the text."
    )
    [card] = review_items(translation)
    assert card["warning"] == item and "paragraph by paragraph" in card["guidance"]
    # counted again as it stands, it is asked about once
    measure(translation)
    assert translation.warnings.filter(code=WRITTEN_CODE).count() == 1

    translation.blocks.exclude(block_id="b0").update(text=BRAZILIAN)

    assert measure(translation)["spelling"] == "pt-BR"
    assert not translation.warnings.filter(code=WRITTEN_CODE).exists()


def test_a_level_of_a_portuguese_author_is_held_to_his_portuguese():
    eca = _edition("maias", [EUROPEAN] * 9, language="pt", edition_type="original")
    eca.work.original_variety = "pt-PT"
    eca.work.save(update_fields=["original_variety"])
    level = _ours("maias-b2", [EUROPEAN.replace("jornal", "livro")] * 9, eca, "adaptation")

    assert written_in(eca, "pt") == "pt-PT"
    # every turn in it is his, so it has none of its own to count, and it says his Portuguese
    assert measure(level)["counts"] == {"pt-BR": 0, "pt-PT": 0}
    assert published_spelling(level) == "pt-PT"
    assert not level.warnings.filter(code=WRITTEN_CODE).exists()

    # written in Brazil's Portuguese where he did not, it is held against his
    level.blocks.exclude(block_id="b0").update(text=BRAZILIAN)
    assert measure(level)["spelling"] == published_spelling(level) == "pt-BR"
    assert level.warnings.filter(code=WRITTEN_CODE, resolved_at=None).exists()


def test_the_commands_ask_a_portuguese_authors_variety_and_tell_almonium(monkeypatch, settings):
    calls = answers(monkeypatch, settings, "pt-BR")
    machado = original(BRAZILIAN * 9, language="pt", slug="casmurro")
    level = _ours("casmurro-b1", [BRAZILIAN] * 9, machado, Edition.EditionType.ADAPTATION)

    run = learn_variety(machado)

    assert run.status == AIRun.Status.SUCCEEDED and calls["count"] == 1
    machado.work.refresh_from_db()
    assert machado.work.original_variety == "pt-BR"
    # an original in Portuguese is not held against its author's: nothing counts it
    assert not machado.warnings.exists()

    out = StringIO()
    call_command("measure_spelling", "--language", "pt", stdout=out)

    said = out.getvalue()
    assert "casmurro-pt-original: not counted -> Almonium: pt-BR" in said
    # the two turns of the level's first paragraph are in the author's first paragraph too
    assert (
        f"{level.slug}: pt-BR (16 times the Brazilian way (está fazendo), "
        "0 the European way (está a fazer); the author's own, not counted: 2 and 0) "
        "-> Almonium: pt-BR"
    ) in said


# -- a text put into the other Portuguese --------------------------------------------------

AUTHORS = (
    (
        "I",
        [
            "Ere estava lendo o jornal quando a chuva chegou. A rua ficou vazia.",
            "O trem partiu cedo.",
        ],
    ),
    (
        "II",
        [
            "Ere estava esperando a carta. O vizinho estava falando com o carteiro.",
            "Fim.",
        ],
    ),
)
# The level as a model wrote it, in the Portuguese of Portugal: eight turns of phrase a
# paragraph, a train and a girl. Its second paragraphs are the author's, kept.
WRITTEN = (
    (
        "I",
        [
            "Ere estava a ler o jornal e estava a pensar no comboio. A chuva estava a cair, "
            "e os vizinhos estavam a correr. — Estás a ver? — disse ele. A rapariga estava a "
            "rir, o cão estava a ladrar, e todos estavam a ouvir.",
            AUTHORS[0][1][1],
        ],
    ),
    (
        "II",
        [
            "Ere estava a esperar a carta e estava a olhar para a rua. O vizinho estava a "
            "falar com o carteiro, que estava a contar o facto. — Estou a dizer a verdade. A "
            "rapariga estava a cantar, e os rapazes estavam a jogar e estavam a gritar.",
            AUTHORS[1][1][1],
        ],
    ),
)
REWRITTEN = [
    "Ere estava lendo o jornal e estava pensando no trem. A chuva estava caindo, e os "
    "vizinhos estavam correndo. — Estás vendo? — disse ele. A moça estava rindo, o cão "
    "estava ladrando, e todos estavam ouvindo.",
    AUTHORS[0][1][1],
    "Ere estava esperando a carta e estava olhando para a rua. O vizinho estava falando com "
    "o carteiro, que estava contando o fato. — Estou dizendo a verdade. A moça estava "
    "cantando, e os rapazes estavam jogando e estavam gritando.",
    AUTHORS[1][1][1],
]
_ENDING = {"ar": "ando", "er": "endo", "ir": "indo"}
_WORDS = {"comboio": "trem", "rapariga": "moça", "facto": "fato"}


def brazilian(text: str) -> str:
    """What an editor in Brazil makes of a paragraph of these tests."""

    text = re.sub(
        r"\b([Ee]st\w+) a (\w+?)(ar|er|ir)\b",
        lambda found: f"{found[1]} {found[2]}{_ENDING[found[3]]}",
        text,
    )
    return re.sub("|".join(_WORDS), lambda found: _WORDS[found[0]], text)


class Editor:
    """The writer the paragraphs are sent to; ``answer`` may spoil what comes back."""

    def __init__(self, answer=lambda block_id, text: brazilian(text)):
        self.answer = answer
        self.asked: list[list[str]] = []

    def respond(self, body):
        sent = json.loads(body["input"])["paragraphs"]
        self.asked.append([row["id"] for row in sent])
        paragraphs = []
        for row in sent:
            text = self.answer(row["id"], row["text"])
            if isinstance(text, Exception):
                raise text
            if text is not None:
                paragraphs.append({"id": row["id"], "text": text})
        return {
            "output": [
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": json.dumps({"paragraphs": paragraphs}, ensure_ascii=False),
                        }
                    ],
                }
            ],
            "usage": {"input_tokens": 900, "output_tokens": 300},
        }


def editor(monkeypatch, settings, answer=None) -> Editor:
    settings.OPENAI_API_KEY = "fake"
    settings.PRODUCTION_TRANSLATION_TIER = "quality"
    settings.OPENAI_TRANSLATION_QUALITY_MODEL = "gpt-5.6-terra"
    settings.AI_PLANS = ""
    one = Editor(answer) if answer else Editor()
    monkeypatch.setattr("almonium_studio.ai.gateway.provider", lambda seat, **_: one)
    return one


@pytest.fixture
def portuguese(edition, settings, monkeypatch):  # noqa: F811
    """A Brazilian author's book and a published level of it that a model wrote in the
    Portuguese of Portugal. Ere is somebody's name there: the judges of these tests quote it."""

    book, level = _book(edition, settings, monkeypatch, AUTHORS, WRITTEN, "pt")
    book.work.original_variety = "pt-BR"
    book.work.save(update_fields=["original_variety"])
    assert measure(level)["counts"] == {"pt-BR": 0, "pt-PT": 16}
    assert level.warnings.filter(code=WRITTEN_CODE, resolved_at=None).exists()
    return book, level


def test_a_european_text_of_ours_is_put_into_brazilian_where_it_stands(
    portuguese, settings, monkeypatch
):
    book, level = portuguese
    asked = editor(monkeypatch, settings)
    paid = AIRun.objects.count()

    said = rewrite(level, apply=True)

    level.refresh_from_db()
    assert _texts(level) == REWRITTEN
    # the author's own paragraphs were not sent, and his book is as it was
    assert asked.asked == [["c1.p1", "c2.p1"]]
    assert _texts(book) == [text for _, texts in AUTHORS for text in texts]
    assert (said.target, len(said.edits), said.left) == ("pt-BR", 2, {})
    assert said.calls == {"asked": 1, "not asked": 0}
    # one call, kept by itself: a call that is an edition's would unsettle a reading copy
    [call] = AIRun.objects.order_by("created_at")[paid:]
    assert (call.edition, call.status) == (None, AIRun.Status.SUCCEEDED)
    assert call.request_payload["edition"] == level.slug
    assert call.request_payload["block_ids"] == ["c1.p1", "c2.p1"]
    # it stands as it stood (the rewrite refuses anything else), its sentences moved with it
    assert level.status == Edition.Status.PUBLISHED
    assert _read(level.blocks.get(block_id="c1.p1"))[1].startswith("A chuva estava caindo")
    # it says what it is now, and the review item is answered: three of its sixteen turns
    # are the author's own again, and with thirteen of its own it says his Portuguese
    assert measure(level)["counts"] == {"pt-BR": 13, "pt-PT": 0}
    assert published_spelling(level) == "pt-BR"
    assert not level.warnings.filter(code=WRITTEN_CODE).exists()

    # a second pass would ask about every paragraph again
    with pytest.raises(ValueError, match="reads as Brazilian Portuguese already"):
        rewrite(level, apply=True)
    assert len(asked.asked) == 1


def test_a_preview_changes_nothing_and_its_answers_are_the_real_runs(
    portuguese, settings, monkeypatch, capsys
):
    _, level = portuguese
    asked = editor(monkeypatch, settings)
    before = _texts(level)

    call_command("rewrite_variety", "--only", level.slug)

    out = capsys.readouterr().out
    assert f"{level.slug}: to Brazilian Portuguese, 2 paragraphs, 20 places" in out
    assert "preview: nothing was changed" in out and "+ Ere estava lendo o jornal" in out
    assert _texts(level) == before
    assert level.warnings.filter(code=WRITTEN_CODE, resolved_at=None).exists()

    call_command("rewrite_variety", "--only", level.slug, "--apply")

    out = capsys.readouterr().out
    assert "stretches: 1 kept" in out and "reads as pt-BR (13 pt-BR, 0 pt-PT)" in out
    assert _texts(level) == REWRITTEN
    assert len(asked.asked) == 1


def test_a_paragraph_that_comes_back_otherwise_is_asked_once_more_and_then_left(
    portuguese, settings, monkeypatch
):
    _, level = portuguese

    def joined(block_id, text):
        # two sentences made into one: its links to the original would point nowhere
        return brazilian(text).replace(". A chuva", ", e a chuva") if block_id == "c1.p1" else None

    asked = editor(
        monkeypatch,
        settings,
        lambda block_id, text: joined(block_id, text) or brazilian(text),
    )

    said = rewrite(level, apply=True)

    assert asked.asked == [["c1.p1", "c2.p1"], ["c1.p1"]]
    assert said.left == {"c1.p1": "its punctuation was changed"}
    assert _texts(level) == [WRITTEN[0][1][0], *REWRITTEN[1:]]


def test_a_run_that_was_stopped_goes_on_from_the_answers_it_has(portuguese, settings, monkeypatch):
    _, level = portuguese
    monkeypatch.setattr(variety_rewrite, "BATCH_CHARS", 250)
    down = {"c2.p1": RuntimeError("the writer went away")}
    asked = editor(
        monkeypatch, settings, lambda block_id, text: down.get(block_id, brazilian(text))
    )
    before = _texts(level)

    with pytest.raises(ValueError, match="1 paragraphs of judged-en-b1 have no answer yet"):
        rewrite(level, apply=True)

    assert _texts(level) == before
    # each stretch by itself, and the one that failed a second time
    assert asked.asked == [["c1.p1"], ["c2.p1"], ["c2.p1"]]
    down.clear()

    said = rewrite(level, apply=True)

    assert asked.asked[3:] == [["c2.p1"]]
    assert said.calls == {"kept": 1, "asked": 1, "not asked": 0}
    assert _texts(level) == REWRITTEN


def test_a_second_look_sends_only_the_paragraphs_that_still_have_the_word(
    portuguese, settings, monkeypatch
):
    _, level = portuguese
    # the first editor took everything but one word
    asked = editor(
        monkeypatch, settings, lambda block_id, text: brazilian(text).replace("fato", "facto")
    )
    rewrite(level, apply=True)
    assert "contando o facto" in _texts(level)[2]
    asked.answer = lambda block_id, text: text.replace("facto", "fato")

    said = rewrite(level, apply=True, matching=r"\bfacto\b")

    assert asked.asked == [["c1.p1", "c2.p1"], ["c2.p1"]]
    assert (len(said.edits), said.words) == (1, 1)
    assert _texts(level) == REWRITTEN


def test_an_open_finding_keeps_its_place_in_the_rewritten_words(portuguese, settings, monkeypatch):
    _, level = portuguese
    editor(monkeypatch, settings)
    block = level.blocks.get(block_id="c1.p1")
    quote = "A rapariga estava a rir"
    start = block.text.index(quote)
    finding = TextQualityFinding.objects.create(
        edition=level,
        block=block,
        stable_block_id=block.block_id,
        code="fidelity_minor",
        input_hash="a" * 64,
        fingerprint="f" * 64,
        message="She was crying in the original.",
        start_offset=start,
        end_offset=start + len(quote),
        original_text=quote,
        suggested_text="A rapariga estava a chorar",
        confidence=0.9,
        evidence={"adapted_quote": quote, "suggested_correction": "A rapariga estava a chorar"},
    )

    said = rewrite(level, apply=True)

    finding.refresh_from_db()
    block.refresh_from_db()
    assert said.counts["open findings kept"] == 1
    assert finding.status == TextQualityFinding.Status.OPEN
    assert finding.original_text == "A moça estava rindo"
    assert block.text[finding.start_offset : finding.end_offset] == "A moça estava rindo"
    assert finding.evidence["adapted_quote"] == "A moça estava rindo"


def test_only_a_text_of_ours_that_is_to_be_in_one_portuguese_is_rewritten(
    portuguese, settings, monkeypatch, capsys
):
    book, level = portuguese
    asked = editor(monkeypatch, settings)

    call_command("rewrite_variety", "--only", book.slug, "--apply")
    assert "left as it is. judged-en is not a text we wrote." in capsys.readouterr().out
    with pytest.raises(ValueError, match="preview it"):
        rewrite(level, apply=True, limit=1)
    # nobody knows which Portuguese the author wrote: nothing says what the level is to be
    book.work.original_variety = ""
    book.work.save(update_fields=["original_variety"])
    call_command("rewrite_variety", "--only", level.slug, "--apply")
    assert "Nobody has said which Portuguese" in capsys.readouterr().out
    assert asked.asked == []


def test_a_rewrite_is_held_against_the_paragraph_it_stands_for():
    old = "Ela estava a ler. — Estás a ver o comboio? — disse ele."
    new = "Ela estava lendo. — Estás vendo o trem? — disse ele."

    assert refused(old, new) == ""
    found = edits(old, new)
    assert applied(old, found) == new
    assert [(old[start:end], put) for start, end, put in found] == [
        ("a ler", "lendo"),
        ("a ver", "vendo"),
        ("comboio", "trem"),
    ]
    assert refused(old, "  ") == "came back empty"
    assert refused(old, new.replace(". —", ", —")) == "its punctuation was changed"
    assert refused(old, new + " E depois foi-se embora para casa") == "its length was changed"
    # paragraphs are sent whole, in the book's order
    rows = [("a", "x" * 6000), ("b", "y" * 6000), ("c", "z" * 100), ("d", "w" * 12000)]
    assert [[block_id for block_id, _ in one] for one in stretches(rows)] == [
        ["a"],
        ["b", "c"],
        ["d"],
    ]
