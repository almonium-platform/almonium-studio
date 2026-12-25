"""Print every spelling the published books of a language use: read-only, no model call.

The host's nightly program (lexicon/host/list-book-words) hands this to lexicon/book_list.py, which
finds the words the dictionary has no entry for. The spellings are given as printed: a lemmatizer
makes words up outside English, and the Wiktionary tables beside that script do not.
"""

import json
import re

from django.core.management.base import BaseCommand

from almonium_studio.dictionary.book_examples import open_editions, story_blocks

WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
# what may stand between the end of a sentence and the first word of the next
OPENING = " \t\n\"“”„«»‹›'‘’([—–-¿¡_*"
ENDS = ".!?:;…"


def spellings(texts):
    """{spelling: [uses, uses with a capital that open a sentence]} of one book's paragraphs."""

    found: dict[str, list[int]] = {}
    for text in texts:
        for match in WORD.finditer(text):
            word = match.group()
            row = found.setdefault(word, [0, 0])
            row[0] += 1
            if word[0].isupper():
                before = text[max(0, match.start() - 6) : match.start()].rstrip(OPENING)
                row[1] += not before or before[-1] in ENDS
    return found


def of_language(language: str) -> dict:
    """The spellings of all the language's books, each with how many different books have it."""

    words: dict[str, list] = {}
    texts = 0
    for edition in open_editions().filter(language=language).order_by("slug").iterator():
        texts += 1
        for word, (uses, openings) in spellings(b.text for b in story_blocks(edition)).items():
            row = words.setdefault(word, [0, 0, set()])
            row[0] += uses
            row[1] += openings
            row[2].add(edition.work_id)
    return {
        "language": language,
        "texts": texts,
        "words": {word: [uses, opens, len(books)] for word, (uses, opens, books) in words.items()},
    }


class Command(BaseCommand):
    help = "Print the spellings of a language's published books as JSON; nothing is changed."
    # the checks load every view and with them spaCy
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--language", required=True)

    def handle(self, *args, language, **options):
        self.stdout.write(json.dumps(of_language(language), ensure_ascii=False))
