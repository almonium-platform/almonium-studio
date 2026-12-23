import pytest

from almonium_studio.processing.example_sentences import (
    KEEP,
    RULES,
    Block,
    candidates,
    length_score,
    sentence_score,
)

NOUN = {"bank": ("NOUN", "bank", "NN"), "banks": ("NOUN", "bank", "NNS")}


def common(word):
    return 5.0


def one(text, chapter=1, position=0.0, block_id="p1"):
    return [Block(chapter, position, block_id, text)]


@pytest.mark.parametrize(
    ("words", "expected"),
    [(4, 0.0), (5, 0.55), (7, 0.85), (8, 1.0), (18, 1.0), (20, 0.9), (30, 0.4), (31, 0.0)],
)
def test_a_sentence_of_eight_to_eighteen_words_is_the_best_length(words, expected):
    assert length_score(words) == pytest.approx(expected)


def score(text, language="en", names=0, position=0.0):
    words = [word.strip('.,!?;:“”„‘’"').lower() for word in text.split()]
    return sentence_score(text, [word for word in words if word], names, position, RULES[language])


def test_a_whole_plain_sentence_scores_highest():
    whole = score("The old man walked slowly along the bank of the river.")
    assert whole == pytest.approx(1.0)
    # no capital at its start: a piece of a sentence
    assert score("walked slowly along the bank of the wide river.") == pytest.approx(0.3)
    # a quotation left open
    assert score("“The old man walked slowly along the bank of the river.") == pytest.approx(0.5)
    # each of ; : — ( makes it two thoughts
    assert score("The old man walked slowly; the bank of the river was near.") == pytest.approx(0.9)
    # opens with a joining word, with a word that points back
    assert score("And the old man walked slowly along the bank again.") == pytest.approx(0.8)
    assert score("He walked very slowly along the bank of the river.") == pytest.approx(0.92)
    # two names, and a place late in the book
    assert score("The old man walked slowly along the bank again.", names=2) == pytest.approx(0.7)
    assert score("The old man walked slowly along the bank again.", position=1.0) == pytest.approx(
        0.85
    )


def test_speech_written_as_it_sounds_is_all_but_dropped():
    assert score("I was goin’ along the bank of the river that day.") == pytest.approx(0.2)
    assert score("Ick hab’ det nich gesehen, sagte der alte Mann leise.", "de") == pytest.approx(
        0.2
    )


def test_the_word_is_found_in_its_sentence_and_the_sentence_in_its_block(sentence_pipeline):
    text = "It rained all day. The old man walked slowly along the bank of the river."
    (row,) = candidates(one(text), "en", pipeline=sentence_pipeline(NOUN), frequency=common)
    assert (row.lemma, row.pos, row.chapter, row.block_id) == ("bank", "NOUN", 1, "p1")
    assert text[row.start : row.end] == row.text == text[19:]
    assert row.text[row.word_start : row.word_end] == "bank"
    assert (row.before, row.after) == ("the", "of")
    assert row.score == pytest.approx(1.0)


def test_only_the_best_sentences_of_a_headword_are_kept(sentence_pipeline):
    good = [f"The {word} man walked slowly along the bank of the river." for word in "abcdefg"]
    poor = "And the bank was shut."
    rows = candidates(
        one(" ".join([poor, *good])), "en", pipeline=sentence_pipeline(NOUN), frequency=common
    )
    assert len(rows) == KEEP
    assert poor not in {row.text for row in rows}


def test_a_part_of_another_word_and_a_word_said_twice_are_left_out(sentence_pipeline):
    tags = {**NOUN, "side": ("NOUN", "side", "NN")}
    text = (
        "The old man walked slowly along the bank-side path today. "
        "From bank to bank the old river was wide and slow."
    )
    assert not candidates(one(text), "en", pipeline=sentence_pipeline(tags), frequency=common)


def test_rare_words_beside_the_word_lower_its_sentence(sentence_pipeline):
    def frequency(word):
        return {"osier": 2.0, "sedge": 3.0}.get(word, 5.0)

    plain = "The old man walked slowly along the bank of the river."
    hard = "The osier and sedge grew thick along the bank of the river."
    rows = candidates(
        one(f"{plain} {hard}"), "en", pipeline=sentence_pipeline(NOUN), frequency=frequency
    )
    scores = {row.text: row.score for row in rows}
    assert scores[plain] == pytest.approx(1.0)
    # two rare words among twelve, one of them very rare
    assert scores[hard] == pytest.approx((1 - 3 * 2 / 12) * 0.8, abs=1e-4)


def test_a_german_verb_and_its_particle_are_one_headword(sentence_pipeline):
    tags = {
        "zog": ("VERB", "ziehen", "VVFIN"),
        "aus": ("ADP", "aus", "PTKVZ"),
        "mantel": ("NOUN", "Mantel", "NN"),
    }
    text = "Der alte Mann zog langsam seinen nassen Mantel aus."
    rows = candidates(one(text), "de", pipeline=sentence_pipeline(tags), frequency=lambda word: 4.0)
    assert {(row.lemma, row.pos) for row in rows} == {("ausziehen", "VERB"), ("Mantel", "NOUN")}
    verb = next(row for row in rows if row.pos == "VERB")
    assert verb.text[verb.word_start : verb.word_end] == "zog"


def test_a_joined_verb_the_frequency_list_never_saw_is_not_a_headword(sentence_pipeline):
    tags = {"zog": ("VERB", "ziehen", "VVFIN"), "aus": ("ADP", "aus", "PTKVZ")}
    text = "Der alte Mann zog langsam seinen nassen Mantel aus."

    def frequency(word):
        return 0.0 if word == "ausziehen" else 4.0

    assert not candidates(one(text), "de", pipeline=sentence_pipeline(tags), frequency=frequency)
