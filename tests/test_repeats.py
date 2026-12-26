"""Second copies of a book's text are found without a model (sources/repeats.py)."""

from almonium_studio.sources import repeats


def words(place: int, count: int = 200) -> str:
    return " ".join(f"слово{place}н{number}" for number in range(count))


def copies(*texts: str) -> set[int]:
    return repeats.find(list(enumerate(texts))).copies


def test_a_book_without_copies_loses_nothing():
    found = repeats.find([(n, words(n)) for n in range(5)])
    assert (found.copies, found.left_over) == (set(), 0)
    assert repeats.find([]).copies == set()


def test_the_later_copy_goes_however_its_chapters_were_cut():
    book = [words(n) for n in range(6)]
    # the whole once more, chapter by chapter
    assert copies(*book, *book) == set(range(6, 12))
    # a part, then its chapters; the next part, then its chapters
    first, second = " ".join(book[:3]), " ".join(book[3:])
    assert copies(first, *book[:3], second, *book[3:]) == {1, 2, 3, 5, 6, 7}


def test_a_shared_refrain_or_quotation_is_no_copy():
    refrain = words(9, 60)
    assert copies(f"{words(1)} {refrain}", f"{words(2)} {refrain}") == set()


def test_the_copy_that_has_every_chapter_is_the_one_that_stays():
    one, two, three = (words(n) for n in range(3))
    # the first printing lacks its second chapter: kept, the missing one would stand at the end
    assert copies(one, three, one, two, three) == {0, 1}


def test_old_spelling_and_stress_marks_go_and_a_printing_with_yo_is_preferred():
    new = "Он ещё раз шёл мимо их старого дома и видел белые стены. " + words(1)
    plain = new.replace("ё", "е")
    old = plain.replace("белые", "бѣлыя").replace("Он", "Онъ").replace("их", "ихъ")
    old = "Весь день онъ видѣлъ, какъ бѣлѣетъ снѣгъ за рѣкой. " * 9 + old
    modern = plain.replace("Он", "Весь день он видел, как белеет снег за рекой. " * 9 + "Он")
    assert copies(old, modern) == {0}
    assert copies(plain, new) == {0}
    stressed = " ".join(word[:3] + "\u0301" + word[3:] for word in plain.split())
    assert copies(stressed, plain) == {0}
    # a book that is only in the old spelling is a book
    assert copies(old, words(2)) == set()


def test_a_title_between_two_copies_goes_with_them():
    book = [words(n) for n in range(2)]
    assert copies("Часть первая", *book, "Примечания", *book, "Часть первая", *book) >= {4, 5, 6}


def test_a_passage_printed_twice_is_counted():
    found = repeats.find([(0, f"{words(0)} {words(1, 100)}"), (1, words(1, 300))])
    assert not found.copies and found.left_over > repeats.LEFT_OVER
