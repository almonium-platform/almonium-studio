"""Exact, unambiguous matches for reader-visible character cards."""

import re
import unicodedata
from collections import defaultdict

from almonium_studio.catalog.character_cast import released_rows, visible_cast

NAME_PARTICLES = {"al", "bin", "da", "de", "del", "di", "du", "la", "le", "van", "von"}
DESCRIPTIVE_PREFIXES = {"a", "an", "the", "my", "his", "her", "their", "your"}
GENERIC_ALIASES = {
    "captain",
    "creature",
    "doctor",
    "father",
    "guardian",
    "maid",
    "monster",
    "mother",
    "narrator",
    "officer",
    "professor",
    "stranger",
    "trooper",
}
WORDS = re.compile(r"[^\W\d_]+")


def _key(label):
    return unicodedata.normalize("NFC", label).casefold()


def linkable_names(update):
    if update.get("descriptive"):
        return
    for label in (update["name"], *update["aliases"]):
        words = WORDS.findall(label)
        if not words or _key(words[0]) in DESCRIPTIVE_PREFIXES or _key(label) in GENERIC_ALIASES:
            continue
        if sum(map(len, words)) >= 2 and all(
            word[0].isupper()
            or word.casefold() in NAME_PARTICLES
            or not any(c.islower() or c.isupper() for c in word)
            for word in words
        ):
            yield label


def _word_character(char):
    return bool(char) and (unicodedata.category(char)[0] in "LMN" or char == "_")


def _joins_word(text, offset, direction):
    if not 0 <= offset < len(text):
        return False
    char = text[offset]
    if _word_character(char):
        return True
    adjacent = offset + direction
    if char in "-‐‑'’" and 0 <= adjacent < len(text) and _word_character(text[adjacent]):
        if direction == 1 and char in "'’" and text[adjacent : adjacent + 1] == "s":
            after_s = text[adjacent + 1 : adjacent + 2]
            return _word_character(after_s)
        return True
    return False


class CharacterMentions:
    def __init__(self, edition):
        self.cards = sorted(released_rows(edition), key=lambda card: card["updates"][0]["chapter"])
        owners = defaultdict(set)
        labels = set()
        for index, card in enumerate(self.cards):
            for update in card["updates"]:
                for label in linkable_names(update):
                    labels.add(label)
                    owners[_key(label)].add(index)
                    # A surname is ambiguous even when only one of the people lists it as an alias.
                    for word in WORDS.findall(label):
                        owners[_key(word)].add(index)
        self.unique = {label for label in labels if len(owners[_key(label)]) == 1}
        # Include unavailable and ambiguous labels here so a longer literal will not
        # accidentally activate its shorter prefix.
        self.pattern = (
            re.compile("|".join(map(re.escape, sorted(labels, key=lambda s: (-len(s), s)))))
            if labels
            else None
        )
        self.chapters = {}

    def contents(self, chapter, mentions):
        """Use the same cutoff as inline reminders, including people without linkable names."""
        present = {(hit["name"], hit["reminder"]) for hit in mentions}
        return [
            {**row, "mentioned": (row["name"], row["reminder"]) in present}
            for row in visible_cast(self.cards, chapter - 1)
        ]

    def in_block(self, text, chapter):
        if self.pattern is None or not text:
            return []
        if chapter not in self.chapters:
            eligible = {}
            for card in self.cards:
                update = next(
                    (row for row in reversed(card["updates"]) if row["chapter"] < chapter), None
                )
                if update:
                    for label in linkable_names(update):
                        if label in self.unique:
                            eligible[label] = {
                                "name": update["name"],
                                "reminder": update["reminder"],
                            }
            self.chapters[chapter] = eligible
        eligible = self.chapters[chapter]
        if not eligible:
            return []

        return [
            {"start": match.start(), "end": match.end(), **eligible[match[0]]}
            for match in self.pattern.finditer(text)
            if match[0] in eligible
            and not _joins_word(text, match.start() - 1, -1)
            and not _joins_word(text, match.end(), 1)
        ]
