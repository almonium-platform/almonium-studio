"""Which title a translated edition bears: the one its published translations have.

The model that translates a title page is told to use the title the work is established
under, and translates it all the same: *O Cortiço* came back in Spanish as "El cortijo", a
farmhouse, and *The Innocence of Father Brown* as "La inocencia del padre Brown", which Spain
has read as "El candor del padre Brown" for a century. So the title is a question of its own,
put to another model that is shown no title of ours (``metadata_translation._accepted_title``),
and what it remembers is counted here. A national library keeps a copy of every book its
country publishes, so the number of records under a title says whether anybody printed it.

Only Spanish, French and German have such a library here. In another language the model's
answer stands by itself when it is sure of it. Where it is not, or the library has no book under
the title, the title is looked up on the web (``unclear``).
"""

from __future__ import annotations

import logging
import re

import requests

logger = logging.getLogger(__name__)

USER_AGENT = "Almonium/1.0 (https://almonium.com)"
TIMEOUT_SECONDS = 10

# Another title takes the place of one that has records only with twice as many of its own
# and this many more, so that a tie or a single stray record changes nothing. A title the
# model names with fewer records than this is one its other titles are counted against.
CLEAR_LEAD = 3
# How many other titles are looked up at the most.
MAX_OTHER_TITLES = 6

LIBRARIES = {
    "es": (
        "the national library of Spain",
        "https://catalogo.bne.es/view/sru/34BNE_INST",
        {"version": "1.2", "recordSchema": "marcxml", "maximumRecords": "0"},
        'alma.title="{title}" and alma.creator="{author}"',
    ),
    "fr": (
        "the national library of France",
        "https://catalogue.bnf.fr/api/SRU",
        {"version": "1.2", "maximumRecords": "0"},
        'bib.author all "{author}" and bib.title adj "{title}" and bib.language any "fre"',
    ),
    "de": (
        "the national library of Germany",
        "https://services.dnb.de/sru/dnb",
        {"version": "1.1", "recordSchema": "oai_dc", "maximumRecords": "1"},
        'tit="{title}" and per="{author}" and spr=ger',
    ),
}

_RECORDS = re.compile(r"numberOfRecords>(\d+)<")
_NAME_ENDINGS = re.compile(
    r"\([^)]*\)|,? (?:fils|père|hijo|padre|der Jüngere|der Ältere)$", re.IGNORECASE
)


def surname(author: str) -> str:
    """The word a catalogue files the author under."""

    return (_NAME_ENDINGS.sub("", author).split() or [""])[-1]


def _words(text: str) -> str:
    """A title as a search takes it: one kind of apostrophe, and no signs."""

    text = re.sub(r"[’‘ʼ]", "'", text)
    return " ".join(re.sub(r"[^\w' -]+", " ", text).split())


def records(language: str, author: str, title: str) -> int | None:
    """How many records the library has under this title and author, None when it cannot say."""

    if language not in LIBRARIES or not _words(title) or not surname(author):
        return None
    _, address, parameters, query = LIBRARIES[language]
    asked = query.format(title=_words(title), author=_words(surname(author)))
    try:
        answer = requests.get(
            address,
            params={"operation": "searchRetrieve", **parameters, "query": asked},
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT_SECONDS,
        )
        answer.raise_for_status()
    except requests.RequestException:
        logger.warning("The %s title catalogue did not answer", language, exc_info=True)
        return None
    found = _RECORDS.search(answer.text)
    return int(found[1]) if found else None


def better_title(language: str, author: str, title: str, held: int, others: list[str]):
    """The title most books were published under, as (title, records), or None to keep ours."""

    counted = []
    for other in others[:MAX_OTHER_TITLES]:
        if not _words(other) or same(other, title):
            continue
        # A shorter form of the same title is found wherever the longer one is, so its count
        # says nothing against a title that has books of its own.
        if held and _words(other).casefold() in _words(title).casefold():
            continue
        if number := records(language, author, other):
            counted.append((number, other))
    if not counted:
        return None
    number, other = max(counted, key=lambda pair: pair[0])
    if held and (number < 2 * held or number < held + CLEAR_LEAD):
        return None
    return other, number


def accepted(language: str, author: str, ours: str, named: str, others: list[str]):
    """The title to give the edition, and the records it has where a library was asked.

    ``named`` is the title the model remembers, "" when it knows of no published one, and
    ``ours`` the one on the translated title page. In a language without a library the
    model's answer stands by itself. In one with a library:

    - ours stays unless ``named`` has a clear lead over it (``better_title``);
    - the model's other titles are asked about only when the library hardly knows ``named``.
      Counted always, a famous side title wins: *L'Ange bleu*, the film's, has more records
      than *Professeur Unrat*;
    - when the library knows none of them, what the model remembers goes before a translation.

    ``None`` when the library there is did not answer: nothing is settled, and it is asked again.
    """

    title = named or ours
    if language not in LIBRARIES or not _words(ours) or not surname(author):
        return title, None
    held = records(language, author, ours)
    if held is None:
        return None
    if held and same(ours, named):
        return ours, held
    known = records(language, author, named) if named else 0
    if known is None:
        return None
    if known and (not held or better_title(language, author, ours, held, [named])):
        title, held = named, known
    elif held:
        title = ours
    if known >= CLEAR_LEAD:
        return title, held
    return better_title(language, author, title, held, others) or (title, held)


def unclear(language: str, held: int | None, certainty: str) -> bool:
    """Whether nothing yet says that somebody published the work under its title.

    A library that has books under the title settles it. One that has none speaks against
    even a model that is sure; where there is no library, only the model's own doubt does.
    """

    return not held and (language in LIBRARIES or certainty != "sure")


def same(one: str, other: str) -> bool:
    """Whether two titles are the same words, however their signs and capitals are written."""

    return _words(one).casefold() == _words(other).casefold()
