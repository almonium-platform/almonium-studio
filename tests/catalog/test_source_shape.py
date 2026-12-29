import pytest

from almonium_studio.sources.source_shape import judge, paragraph_shape, unreadable, verse_shape


def metrics(**overrides):
    base = {
        "chapters": 20,
        "body_chapters": 18,
        "chars": 300_000,
        "body_chars": 290_000,
        "largest_body_share": 0.09,
        "median_body_chars": 15_000,
        "tiny_body_chapters": 0,
        "first_sequence": 1,
        "first_role": "body",
        "matter_titles_in_body": [],
        "titles": [],
        "warnings": [],
        "language": "en",
    }
    return {**base, **overrides}


def test_a_book_cut_at_its_chapters_is_sound():
    assert judge(metrics()) == ("ok", [])


def test_a_long_book_in_two_pieces_was_not_cut_at_its_chapters():
    # A Christmas Carol on 15 October 2026: 157,000 characters in two chapters, one of them 91%
    verdict, reasons = judge(
        metrics(chapters=2, body_chapters=2, chars=157_000, largest_body_share=0.91)
    )
    assert verdict == "suspect"
    assert reasons == ["157,000 characters in 2 body chapter(s)"]


def test_a_short_story_in_one_piece_is_sound():
    assert judge(metrics(chapters=1, body_chapters=1, chars=30_000, largest_body_share=1.0)) == (
        "ok",
        [],
    )


def test_a_book_in_three_parts_is_sound_however_long():
    # Die Verwandlung and Heart of Darkness are three parts each
    assert judge(metrics(chapters=3, body_chapters=3, chars=121_000, largest_body_share=0.4)) == (
        "ok",
        [],
    )


def test_one_chapter_holding_half_the_book_among_many_is_a_missed_heading():
    verdict, reasons = judge(metrics(body_chapters=11, largest_body_share=0.49))
    assert verdict == "suspect" and reasons == ["one body chapter is 49% of the body"]


def test_the_gutenberg_preamble_and_the_contents_page_are_not_the_story():
    verdict, reasons = judge(
        metrics(
            matter_titles_in_body=["There are several editions of this ebook", "CONTENTS"],
            tiny_body_chapters=1,
        )
    )
    assert verdict == "suspect"
    # one short chapter among eighteen is a book's own short section, not a finding
    assert reasons == [
        "matter pages counted as body: There are several editions of this ebook, CONTENTS",
    ]


def test_many_tiny_chapters_are_a_cut_gone_wrong():
    # the Cambridge Shakespeare: 29 of 51 body chapters are a heading and a line
    verdict, reasons = judge(metrics(body_chapters=51, tiny_body_chapters=29))
    assert verdict == "suspect"
    assert reasons == ["29 of 51 body chapters under 400 characters"]


def test_a_title_page_is_not_a_book():
    # Perrault's tales came in as 284 characters: the 1842 edition's pages are engravings
    page = metrics(chapters=1, body_chapters=1, chars=284, body_chars=284, largest_body_share=1.0)
    assert unreadable(page).startswith("The file holds hardly any text: 284 characters")
    assert judge(page)[1][-1] == "hardly any text: 284 characters"
    # The Tale of Peter Rabbit is the shortest book on the shelf
    assert unreadable(metrics(chapters=1, body_chapters=1, chars=4_981)) is None


def test_a_chapter_that_is_one_paragraph_is_not_a_book():
    # Герой нашего времени from Wikisource, 26 December 2026: whole chapters as one paragraph
    shape = paragraph_shape(["Я ехал на перекладных из Тифлиса. " * 4_000, "Вот и всё."])
    assert shape["longest_paragraph_chars"] == 136_000
    reason = unreadable(metrics(**shape))
    assert reason.startswith("The file lost its paragraph breaks: one paragraph has 13")
    assert judge(metrics(**shape))[1][-1].startswith("a paragraph of 13")
    # Der Prozess has the longest real paragraph on the shelf
    assert unreadable(metrics(**{**shape, "longest_paragraph_chars": 29_823})) is None


def test_a_story_that_is_under_half_the_text_was_marked_wrong():
    # Just So Stories: nine of its twelve stories guessed to be front matter
    assert judge(metrics(story_share=0.46))[1] == ["the story is 46% of the text"]
    # Le Dernier Jour d'un condamné has Hugo's long preface, and is a book
    assert judge(metrics(story_share=0.69)) == ("ok", [])


def test_a_book_with_no_body_chapter_is_suspect():
    assert judge(metrics(body_chapters=0, largest_body_share=None))[0] == "suspect"


def test_a_shape_report_is_signed_to_almonium_and_never_fails_without_it(monkeypatch):
    from almonium_studio.sources import source_shape

    monkeypatch.delenv("ALMONIUM_API_URL", raising=False)
    assert (
        source_shape.report_shape("https://www.gutenberg.org/ebooks/84.epub3.images", "ok") is False
    )

    monkeypatch.setenv("ALMONIUM_API_URL", "https://api.example")
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "secret")
    posted = []
    monkeypatch.setattr(
        "almonium_studio.publishing.publication._signed_post",
        lambda path, payload, failure: posted.append((path, payload)),
    )
    assert (
        source_shape.report_shape("https://www.gutenberg.org/ebooks/84.epub3.images", "suspect")
        is True
    )
    assert posted == [
        (
            "/internal/books/sources/shape",
            {
                "downloadUrl": "https://www.gutenberg.org/ebooks/84.epub3.images",
                "verdict": "suspect",
            },
        )
    ]


LINE = "pałuby, która nie wie, czemu nią jest, czemu musi trwać w tej gwałtem"


def test_a_book_whose_paragraphs_are_lines_of_print_cannot_be_read():
    # Sklepy cynamonowe from Gutenberg 8119: 2,460 paragraphs, 69 characters, 5% end a sentence
    shape = paragraph_shape([LINE] * 950 + ["narzuconej formie, będącej parodią?"] * 50)
    assert shape == {
        "paragraphs": 1000,
        "long_paragraph_chars": 69,
        "longest_paragraph_chars": 69,
        "sentence_end_share": 0.05,
    }

    reason = unreadable(metrics(**shape))

    assert reason == (
        "The file has no paragraphs: each of its 1,000 is a line of the print, hardly one over "
        "69 characters and 5% of them ending a sentence."
    )
    assert judge(metrics(**shape)) == ("suspect", ["1,000 paragraphs that are lines of print"])


def test_dialogue_in_short_paragraphs_is_a_book():
    # every line is short, and every line ends where its sentence does
    shape = paragraph_shape(
        ["— Nie wiem — powiedziała Adela.", "— A ja wiem!", "«Bien sûr.»"] * 200
    )
    assert shape["long_paragraph_chars"] < 100 and shape["sentence_end_share"] == 1.0
    assert unreadable(metrics(**shape)) is None


def test_verse_set_a_line_to_a_paragraph_is_not_refused():
    # half its lines end on a full stop or a question; wrapped prose manages one in twenty
    shape = paragraph_shape(
        [
            "Litwo! Ojczyzno moja! ty jesteś jak zdrowie.",
            "Ile cię trzeba cenić, ten tylko się dowie,",
        ]
        * 300
    )
    assert unreadable(metrics(**shape)) is None


def test_real_paragraphs_and_a_short_text_are_left_alone():
    long = paragraph_shape([LINE * 6] * 300 + [LINE] * 300)
    assert long["long_paragraph_chars"] > 100 and unreadable(metrics(**long)) is None
    # too few paragraphs to tell a wrapped page from a list or a letter
    assert unreadable(metrics(**paragraph_shape([LINE] * 150))) is None
    # an ingest measured before paragraphs were counted has nothing to say
    assert unreadable(metrics()) is None


PRINT = [
    "A casa que os Maias vieram habitar em Lisboa, no",
    "outono de 1875, era conhecida na visinhança da",
    "rua de S. Francisco de Paula, e em todo o bairro",
    "das Janellas Verdes, pela casa do Ramalhete.",
]


def test_a_novel_whose_printed_lines_came_in_as_verse_cannot_be_read():
    # Os Maias from Gutenberg 40409: 86% of its words in 25,853 "verse" lines, a third of them
    # ending on punctuation and three in four starting in lower case
    shape = verse_shape(["\n".join(PRINT)] * 100, words=len(" ".join(PRINT).split()) * 110)
    assert shape == {
        "verse_word_share": 0.909,
        "verse_lines": 400,
        "verse_line_end_share": 0.25,
        "verse_lower_start_share": 0.75,
    }

    reason = unreadable(metrics(**shape))

    assert reason == (
        "The file sets its prose as verse: 91% of the words stand in 400 short lines, 25% of "
        "them ending on punctuation and 75% starting in lower case."
    )
    assert judge(metrics(**shape)) == ("suspect", ["400 lines of prose set as verse"])


def test_a_poem_is_not_prose_set_as_verse():
    def of(lines):
        return verse_shape(["\n".join(lines)] * 100, words=len(" ".join(lines).split()) * 100)

    # an epic in stanzas: a capital at the head of every line, punctuation at the end of most
    lusiads = of(
        [
            "Já se viam chegados junto à terra,",
            "Que desejada já de tantos fora,",
            "Que entre as correntes Indicas se encerra,",
            "E o Ganges, que no céu terreno mora.",
        ]
    )
    assert lusiads["verse_word_share"] == 1.0 and unreadable(metrics(**lusiads)) is None
    # run-on lines keep their capitals
    milton = of(
        [
            "Of Mans First Disobedience, and the Fruit",
            "Of that Forbidden Tree, whose mortal tast",
            "Brought Death into the World, and all our woe,",
            "With loss of Eden, till one greater Man",
        ]
    )
    assert milton["verse_line_end_share"] < 0.5 and unreadable(metrics(**milton)) is None
    # lines in lower case keep their line ends
    dante = of(
        [
            "Nel mezzo del cammin di nostra vita",
            "mi ritrovai per una selva oscura,",
            "ché la diritta via era smarrita.",
        ]
    )
    assert dante["verse_lower_start_share"] > 0.5 and unreadable(metrics(**dante)) is None


def test_songs_in_a_novel_and_a_handful_of_lines_say_nothing():
    # too small a share of the book, however the lines run
    songs = verse_shape(["\n".join(PRINT)] * 100, words=len(" ".join(PRINT).split()) * 400)
    assert songs["verse_word_share"] == 0.25 and unreadable(metrics(**songs)) is None
    # too few lines to tell
    few = verse_shape(["\n".join(PRINT)] * 40, words=len(" ".join(PRINT).split()) * 40)
    assert few["verse_lines"] == 160 and unreadable(metrics(**few)) is None
    assert verse_shape([], words=1000)["verse_word_share"] == 0.0


@pytest.mark.django_db
def test_a_file_handed_in_that_cannot_be_read_waits_for_someone(tmp_path):
    # a download refuses such a file and takes the next library's; one handed in is stored,
    # and nothing is made from it until someone has looked
    from almonium_studio.catalog.models import Edition, QAWarning, Work
    from almonium_studio.ingest.epub import ingest_epub
    from almonium_studio.sources.source_shape import UNREADABLE_WARNING, record_shape
    from tests.test_epub import _book

    printed = "<br/>".join(PRINT)
    source = _book(tmp_path, ["<div><h2>I</h2>" + "<br/><br/>".join([printed] * 80) + "</div>"])
    artifact = ingest_epub(source, edition_slug="maias-pt", work_slug="maias")
    work = Work.objects.create(slug="maias", title="Os Maias", author="Eça de Queirós")
    edition = Edition.objects.create(work=work, slug="maias-pt", title="Os Maias", language="pt")

    verdict, reasons = record_shape(edition, artifact, "a" * 64)

    assert (verdict, reasons[-1]) == ("suspect", "320 lines of prose set as verse")
    held = edition.warnings.get(code=UNREADABLE_WARNING)
    assert held.severity == QAWarning.Severity.WARNING and held.resolved_at is None
    assert held.message.startswith("The file sets its prose as verse: 100% of the words")
    assert "another source" in held.message
    # and it is not published, even where a text goes to the shelf as it arrived
    from almonium_studio.publishing.gate import publication_blocker

    Work.objects.filter(pk=work.pk).update(visibility=Work.Visibility.PUBLIC)
    Edition.objects.filter(pk=edition.pk).update(status=Edition.Status.READY)
    edition = Edition.objects.select_related("work").get(pk=edition.pk)
    assert publication_blocker(edition) == held.message
    # a book of real paragraphs gets its note and nothing to wait for
    (tmp_path / "plain").mkdir()
    plain = _book(tmp_path / "plain", ["<h2>I</h2>" + "<p>Words enough. More words.</p>" * 100])
    other = Edition.objects.create(work=work, slug="plain-pt", title="Plain", language="pt")
    record_shape(other, ingest_epub(plain, edition_slug="plain-pt", work_slug="maias"), "b" * 64)
    assert list(other.warnings.values_list("code", flat=True)) == ["source_shape"]


def test_every_reason_the_judgement_gives_has_a_kind_to_be_counted_by():
    # the page of imports to look at counts books by these; a reason nobody named is "other"
    from almonium_studio.sources.source_shape import read_note, reason_kind, unreadable_kind

    lines = paragraph_shape([LINE] * 950 + ["narzuconej formie, będącej parodią?"] * 50)
    verse = verse_shape(["\n".join(PRINT)] * 100, words=len(" ".join(PRINT).split()) * 110)
    giant = paragraph_shape(["Я ехал на перекладных из Тифлиса. " * 4_000, "Вот и всё."])
    cases = {
        "no_story_chapter": metrics(body_chapters=0, largest_body_share=None),
        "few_chapters": metrics(chapters=2, body_chapters=2, chars=157_000),
        "one_big_chapter": metrics(body_chapters=11, largest_body_share=0.49),
        "matter_in_story": metrics(matter_titles_in_body=["CONTENTS", "Preface"]),
        "small_story": metrics(story_share=0.46),
        "tiny_chapters": metrics(body_chapters=51, tiny_body_chapters=29),
        "hardly_any_text": metrics(chapters=1, body_chapters=1, chars=284, body_chars=284),
        "no_paragraph_breaks": metrics(**giant),
        "lines_as_paragraphs": metrics(**lines),
        "prose_as_verse": metrics(**verse),
    }
    for kind, measured in cases.items():
        reasons = judge(measured)[1]
        assert [reason_kind(reason) for reason in reasons] == [kind], reasons
        if said := unreadable(measured):
            assert unreadable_kind(said) == kind
    assert reason_kind("something new") == "other" and unreadable_kind("HTTP 404") is None
    # a note on an edition is read back into its parts, the numbers left in the reasons
    assert read_note("Shape suspect: 2 body chapter(s) of 5; the story is 46% of the text; x") == (
        "suspect",
        "2 body chapter(s) of 5",
        ["the story is 46% of the text", "x"],
    )
    assert read_note("Shape ok: 12 body chapter(s) of 14") == ("ok", "12 body chapter(s) of 14", [])


def test_nameless_chapters_of_one_length_are_cuts_that_do_not_say_so():
    from almonium_studio.sources.source_shape import reason_kind, unmarked_pieces

    # Der Schimmelreiter: twelve "chapters" of one story, the last what was left of it
    rider = [19_400, 19_800, 18_700, 19_600, 19_700, 19_500, 19_800, 19_300, 19_400, 19_900, 14_000]
    assert unmarked_pieces(rider) == 11
    # a book in letters, and three nameless parts of an author's
    assert unmarked_pieces([3_900, 6_300, 1_400, 6_800, 1_900, 2_500, 1_600]) == 0
    assert unmarked_pieces([12_000, 31_000, 22_000]) == 0
    assert unmarked_pieces([19_000, 19_100]) == 0
    # aphorisms and diary entries are of one length and short
    assert unmarked_pieces([700, 710, 690, 705]) == 0

    verdict, reasons = judge(metrics(unmarked_pieces=11))
    assert verdict == "suspect" and [reason_kind(r) for r in reasons] == ["unmarked_pieces"]
