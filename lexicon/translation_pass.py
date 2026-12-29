"""Translations of senses into the other languages of the dictionary: the trial that measured writers, and the fill.

A sense has a definition and an example in the word's own language, and no translation (schema 4 left them to a
pass of their own). A reader who cannot read the definition yet needs the line a bilingual dictionary prints: one to
three words of their own language for this sense, not for the word. A machine translation of the bare word cannot
give it (every sense of *bank* comes back as *Bank*); a model shown the definition and the example can.

The trial draws senses, has several models translate them, has models judge every translation without knowing who
wrote it, and counts. The fill asks one writer for every sense that has no translations yet and writes the answers
into the entries' own files (a sense's `translations`: docs/LEXICON.md, "Translations of senses").

  collect   the trial: draw lexemes of each language (half with a sense of A1 to B1, half without, and a few known
            hard words) into batches under the work folder
  fill      the fill: draw every sense the written entries hold with an identifier and without translations (of the
            levels named, the lowest level first) into batches. A sense a batch of the folder holds already, under
            the same definition, is not drawn again, so a second run draws only what is new or was reworded.
            --more draws the senses that have translations and lack a language of the list (one added since they
            were asked about): such a batch names the languages it asks for ("to"), and its name has a plus after
            the level, so that it is asked before the batches of that level that have no translations yet
  ask       each batch to one writer; the answers are kept beside the batches, a writer's under its seat. With
            --apply each answer is written into the entries as it comes. A plan that refuses ends the run
  mend      send back, once, what the answers already kept hold out of form (see "Form" below)
  apply     write a writer's answers into the entries' files. A second run changes nothing. --again writes over
            what the pass wrote before, where an answer reads otherwise now (after mend, or a changed rule of form)
  judge     every translation any writer gave, shuffled and unsigned, to a judge that names the ones a dictionary
            would not print (poor) and the ones that are not this sense (wrong). Writers who answer after a
            judging are read in a round of their own (--round 2), which holds only the texts no round before has
  report    by writer: how many translations two judges or more faulted, by language, what a sense cost, and how
            often two writers' first choices are the same word

Form. A translation is held to the form of the reader's language's own entries, so that a program can read every
one (the owner, 26 December 2026: "hold the gloss in the language to the same standards as its own headword in that
language"): a word or fixed phrase as a headword is written; a pattern with an open place as a frame is written
(prompting.FRAME_PLACES_V4: sb and sth, qqn and qqch, кого/что); or no_word, with what the language does instead,
where it has none. Code rewrites what is only another spelling of an open place (jdm., кого-л., an ellipsis
character), refuses outright what no entry may hold (brackets, a semicolon, alternatives joined by a slash), and
sends back once what may or may not be right (an open place as a full word, a preposition left hanging after a verb,
an adjective or a noun, a comma): the second answer stands for those.

A sense is left as it is, and counted under the reason, when the entry no longer has it, it was reworded since it
was asked about (the next fill draws it again), it has translations already in every language the answer gives (a
sense that has some takes only the languages it lacks), the repair step has a record of the
file, or the dictionary's check would keep the new entry out and takes the old one. A translation is left out when
code can see it is no word of the language: a broken character, Cyrillic letters in a language written in Latin
ones or none in Russian and Ukrainian, a letter Ukrainian or Russian does not have, a stress mark. A when is left
off its translation only for a broken character.

Usage (from the studio repository root; ask and judge are paid, on a plan, through the studio's gateway):
  translation_pass.py collect [--langs en,de,pl] [--senses 165]     (LEXICON_TRANSLATION_DIR names the work folder)
  translation_pass.py fill [--langs en,de,...] [--levels A1,A2,B1] [--senses N] [--more]
  translation_pass.py ask --seat claude:opus:medium [--workers 3] [--limit N] [--apply]
  translation_pass.py mend --seat claude:opus:medium [--workers 3] [--writer FOLDER]
  translation_pass.py apply [--writer claude-claude-opus-5-6-medium] [--dry-run] [--again]
  translation_pass.py judge --seat codex:astra:medium [--workers 3] [--round 2]
  translation_pass.py report
"""
import argparse, copy, json, os, random, re, sys, threading, unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import entry_file  # noqa: E402
import in_place  # noqa: E402
import ingest_v4  # noqa: E402
import note_pass  # noqa: E402
import repair_v4  # noqa: E402
import review_v4  # noqa: E402
from current_models import seat as read_seat  # noqa: E402
from prompting import FRAME_PLACES_V4, LANG_NAME, PROMPT_VERSION, TARGET_LANGUAGES, fill_v4  # noqa: E402

OUT = ingest_v4.OUT
WORK = Path(os.environ.get("LEXICON_TRANSLATION_DIR", Path.home() / ".cache/almonium-translations/work"))
# the languages a sense is translated into: those a reader may know. Chosen by who learns, not by what the
# dictionary has entries in. Dutch was one until 29 December 2026 (the owner: its readers learn through English);
# what was written into it stands in the entries, nothing more is asked. Turkish, Arabic, Romanian and Persian
# joined that day, after a trial (docs/LEXICON.md): the learners of German and English the nine did not reach.
READERS = ("en", "de", "fr", "es", "it", "pt", "ru", "uk", "pl", "tr", "ar", "ro", "fa")
# A language on trial before it joins the list: LEXICON_TRANSLATION_READERS=tr,ar,ro,fa names the languages of one
# run (a trial's work folder), and the list above stands for everything else.
if os.environ.get("LEXICON_TRANSLATION_READERS"):
    READERS = tuple(os.environ["LEXICON_TRANSLATION_READERS"].split(","))
# A language senses are translated into that the dictionary writes no entries in has no rules among the writers'
# (prompting): its name, how its dictionaries write an open place, the marks of that place for the checks below, and
# what the writer must be told of its script and its dictionary forms. respell: letters of a neighbour's keyboard
# rewritten to the language's own. joiner: its spelling uses the zero-width non-joiner.
OTHER_READERS = {
    "tr": {"note": "Turkish: a verb in its infinitive in -mek or -mak; a noun without a case or possessive ending."},
    "ro": {"name": "Romanian",
           "places": 'In Romanian a person is cineva and a thing is ceva, in the form the word governs (cuiva for the dative, pe cineva '
                     'for a person as direct object); a verb in an open place is "a face ceva", a clause "că ..." or "să ...": '
                     '"aștepta pe cineva", "da ceva cuiva", "depinde de cineva/ceva", "se gândi la ceva", "începe să ...".',
           "open": "cineva|ceva|cuiva|a face ceva",
           "note": "Romanian with its own letters (ă, â, î, ș and ț with a comma below). A verb is the infinitive as Romanian dictionaries "
                   "head it, without a (merge, se gândi); a noun without the article at its end (casă, not casa)."},
    "ar": {"name": "Arabic",
           "places": 'In Arabic a person is شخص and a thing is شيء: written شخصًا and شيئًا as the direct object of the verb, شخص and شيء '
                     'after a preposition, with a one-letter preposition joined on (لشخص, بشيء); a clause is "أن ...": "ساعد شخصًا", '
                     '"اعتمد على شخص/شيء", "أعطى شخصًا شيئًا", "بحث عن شيء", "سمح لشخص بشيء".',
           "open": "شخص|شخصًا|شخصا|لشخص|بشخص|شيء|شيئًا|شيئا|بشيء|لشيء",
           "note": "Arabic is Modern Standard Arabic, written without vowel marks; one mark is allowed only where two different words "
                   "would otherwise be spelled alike. Rule 1 for Arabic: a verb is given as Arabic dictionaries give it, in the past "
                   "tense, third person masculine singular (كتب, ساعد), not as a verbal noun; a noun in the singular without ال; an "
                   "adjective in the masculine singular."},
    "fa": {"name": "Persian",
           "places": 'In Persian a person is کسی and a thing is چیزی, with the preposition or را the verb takes; a clause is "که ...": '
                     '"به کسی کمک کردن", "از چیزی ترسیدن", "چیزی را به کسی دادن", "منتظر کسی/چیزی بودن".',
           "open": "کسی|چیزی",
           "note": "Persian is the standard written Persian of Iran, in Persian letters (ی and ک, never the Arabic ي and ك), with the "
                   "zero-width non-joiner wherever the spelling has one (می‌شود, کتاب‌ها). A verb in the infinitive (رفتن, کمک کردن).",
           "respell": {"ي": "ی", "ك": "ک"}, "joiner": True},
}
NAME = {**LANG_NAME, **{lang: of["name"] for lang, of in OTHER_READERS.items() if "name" in of}}
READER_OPEN = {lang: re.compile(r"(?<!\w)(?:" + "|".join(sorted(of["open"].split("|"), key=len, reverse=True)) + r")(?!\w)")
               for lang, of in OTHER_READERS.items() if "open" in of}


def places(reader):
    """How the language's dictionaries write an open place: the writers' rule, or the one kept here."""
    return fill_v4(FRAME_PLACES_V4, reader, PROMPT_VERSION) or OTHER_READERS[reader]["places"]


def open_place_in(reader, text):
    """Whether the text holds a mark of an open place of the language."""
    pattern = ingest_v4.OPEN_PLACE.get(reader) or READER_OPEN.get(reader)
    return bool(pattern and pattern.search(text))
EASY = ("A1", "A2", "B1")
LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")
# the letters each of the two has and the other lacks: a Ukrainian word with one of Russian's is a Russian word respelled
NOT_OF = {"uk": "ыэъё", "ru": "іїєґ"}
# An open place written as a full word, where the language's entries write an abbreviation or a question word
# (prompting.FRAME_PLACES_V4): in a phrase it is asked about once more, since it may be a word of the phrase.
FULL_PLACE = {"en": r"something|someone|somebody|someone's|somebody's", "de": r"jemand|jemanden|jemandem|jemandes|etwas",
              "fr": r"quelqu'un|quelqu’un|quelque chose", "it": r"qualcuno|qualcosa", "pt": r"alguma coisa",
              "ru": r"\w+-(?:либо|нибудь|то)", "uk": r"\w+-небудь|хтось|когось|комусь|кимось|щось|чогось|чомусь|чимось"}
# Another dictionary's abbreviation of an open place, never a word of a phrase: rewritten to the question word
# the language's entries use (кого-л. is кого). The Latin-script ones are ingest_v4.FRAME_PLACES.
SHORTENED = {"ru": r"(?<!\w)(кто|кого|кому|кем|ком|что|чего|чему|чем|чём)-(?:л|н)\.", "uk": r"(?<!\w)(хто|кого|кому|ким|кім|що|чого|чому|чим|чім)-(?:н|л)\."}
# The prepositions a verb, an adjective or a noun governs: one left at the end of its translation has lost its place
# ("pochodzić z" is "pochodzić z czegoś"). Not the words that also close a phrasal verb (up, out, on, in).
HANGING = {"en": "of to from with at for into onto upon towards against about", "de": "an auf aus bei für gegen mit nach über um unter von vor zu",
           "fr": "à de sur avec pour contre dans par", "es": "a de en con por para sobre contra", "it": "a di da in con su per",
           "pt": "a de em com por para sobre contra", "nl": "aan op van voor met naar over om uit bij tot tegen",
           "pl": "z ze w we na do od o za u po przy nad pod przed", "ru": "в во на с со к ко о об от до за у по из над под при для без",
           "uk": "в у на з із зі до від за по про при над під для без",
           "ro": "la de cu în pe pentru din spre despre către prin sub peste lângă", "ar": "في على إلى من عن مع حول ضد نحو",
           "fa": "به از با در بر برای تا"}
GOVERNS = ("VERB", "ADJ", "NOUN")
BATCH = 25  # senses a call, about; a lexeme is never cut
BATCH_MORE = 50  # where only the languages a sense lacks are asked for: a third of the answer a sense
# words whose translation is known to depend on the sense, the construction, the aspect or the person
HARD = {"en": ("know", "miss", "get up", "you", "room", "fare", "bank"),
        "de": ("kennen", "wissen", "Bank", "aufstehen", "gern", "Schloss"),
        "pl": ("znać", "wiedzieć", "ręka", "czytać", "przeczytać", "nauczycielka", "zamek")}
GRAMMAR_SHOWN = ("gender", "aspect", "reflexive", "number", "valency", "countability")

FORM = """How each translation is written. A translation is held to the form of that language's own dictionary entries, so that a program can read every one. It is one of three things and nothing else:

1. A word or a fixed phrase, written as the headword of an entry: a noun in the nominative singular without an article (plural only where the word has no singular), a verb in the infinitive, an adjective in its base form; lower case unless the language capitalises the word (German nouns, names). The text holds the word or phrase alone: no brackets, no explanation or example inside it, no label (formal, of people: that is "w"), and never two alternatives in one text (not "el/la", not "big, large": two words are two translations). A formula that is said as a sentence (a greeting, an answer, a question) is written as it is said, with its punctuation: "how are you?", "no, thank you".

2. A pattern with an open place, where the equivalent is a construction or governs a complement: French "manquer à qqn" for English "miss sb". Write every open place the one way that language's entries write it (the list below). Write the place whenever a preposition would otherwise be left hanging after a verb, an adjective or a noun: "pochodzić z czegoś" and not "pochodzić z", "close to sth" for an adjective; a preposition translated by a preposition stays as it is ("next to"). A gap inside a phrase is three full stops: "от ... до ...". Never write an open place as a full word (something, someone, jemandem, quelqu'un) or as another dictionary's abbreviation (jdm., кого-л.), unless that word is itself said in the phrase ("or something").

3. No word. Where the language says this sense by its grammar or does not say it at all (an article, a case ending, an auxiliary, a particle), do not make up a text and do not put a remark in brackets: leave "t" and "w" empty and say in "n", in the reader's language and in a few words, what the language does instead: "wird nicht übersetzt", "celownik, bez przyimka", "передається родовим відмінком". At most one such item a language; it may stand beside real translations (a preposition that is sometimes a word and sometimes a case). In every other item "n" is empty.

How an open place is written, language by language:
""" + "\n".join(f"- {NAME[r]} ({r}): {places(r)}" for r in READERS)

SYSTEM = """You write the translation line of a learner's dictionary.

You are shown words of one language, each with its senses: a definition and an example in the word's own language. For every sense, give what a good bilingual dictionary would print for that sense in each of the other languages listed.

What to give:
- Translate the sense, not the word. The definition and the example say which meaning is meant; two senses of one word usually need different translations.
- One to three translations a language, the most usual first. One is enough when it is the plain equivalent. Do not pad with rare synonyms.
- The same part of speech where the language has such a word.
- Keep the register: a colloquial sense gets a colloquial word, a vulgar one a vulgar one, a formal one a formal one, where the language has one.
- Aspect: into Polish, Russian and Ukrainian from a verb that has an aspect, give the verb of the same aspect; from a language without aspect, give the imperfective first and the perfective second when both are usual.
- Where the language has a word or phrase only for part of the sense, give the shortest natural phrase a dictionary would print, never an explanation.
- A name gets the name it has in each language, in that language's script.
- Portuguese as written in Brazil. Ukrainian words must be Ukrainian, not Russian ones respelled.
@OTHER_READERS@- Never leave a language empty, except the word's own language, which is always an empty list.

""" + FORM + """

"w" says when this translation is the one to use, and is empty in most cases. Fill it only when the translations you give for the sense are not interchangeable, or when the translation is narrower than the sense. Write it in the language of the translation (the reader's language), a few words, at most 40 characters: "von Personen", "про факти", "formal".

Answer for every sense you are shown, by the numbers l (the word) and s (the sense)."""

# what a writer is told of a language the dictionary writes no entries in, when a run translates into it
SYSTEM = SYSTEM.replace("@OTHER_READERS@", "".join(f"- {OTHER_READERS[r]['note']}\n" for r in READERS if r in OTHER_READERS))

MEND = """Some translations you gave are not in the form above. For each sense below, "given" holds, for the languages concerned only, the whole list you gave; a translation that is not in form says why under "fault".

Give the whole list of each such language again, in form: correct what is at fault, keep the rest as it was, in the same order. A remark in brackets that says the language has no word becomes an item with "n". Two alternatives in one text become two translations (three a language at most). A text that is in form after all (the word named is itself said in the phrase; the comma belongs to a formula) is given again unchanged. Leave every language that is not shown an empty list."""

def answer_shape(readers):
    return {"type": "object", "required": ["senses"], "additionalProperties": False, "properties": {"senses": {"type": "array", "items": {
        "type": "object", "required": ["l", "s", "to"], "additionalProperties": False, "properties": {
            "l": {"type": "integer"}, "s": {"type": "integer"},
            "to": {"type": "object", "required": list(readers), "additionalProperties": False, "properties": {lang: {"type": "array", "items": {
                "type": "object", "required": ["t", "w", "n"], "additionalProperties": False,
                "properties": {"t": {"type": "string"}, "w": {"type": "string"}, "n": {"type": "string"}}}} for lang in readers}}}}}}}


ANSWER = answer_shape(READERS)


def asked_of(batch):
    """The languages a batch asks for, and the shape of its answer: the whole list (the word's own language an empty
    list), or the languages the batch names, which its senses lack."""
    return (batch["to"], answer_shape(batch["to"])) if batch.get("to") else ([r for r in READERS if r != batch["lang"]], ANSWER)

JUDGE = """You check the translation line of a learner's dictionary.

You are shown words of one language, each with its senses (a definition and an example in the word's own language), and for every sense a numbered list of candidate translations in each of several other languages. The candidates come from several writers and are in no order.

Judge each candidate by itself: could a good bilingual dictionary print it as a translation of this sense?
- wrong: it means something else, it translates another sense of the word, it is not a word or phrase of that language, or it is a word of another language.
- poor: a reader would understand it, but a dictionary would not print it for this sense: a rare or dated synonym where a plain word exists, the wrong register, an explanation where the language has a word, the wrong form (an inflected form, an article added, the wrong aspect for the verb shown).
- Everything else is fine and is not named. A second or third synonym that a dictionary could print is fine. Most candidates are fine.

Name only the candidates that are wrong or poor, each with its word number l, sense number s, language, candidate number c, and a reason of a few words in English."""

VERDICTS = {"type": "object", "required": ["flags"], "additionalProperties": False, "properties": {"flags": {"type": "array", "items": {
    "type": "object", "required": ["l", "s", "lang", "c", "verdict", "why"], "additionalProperties": False, "properties": {
        "l": {"type": "integer"}, "s": {"type": "integer"}, "lang": {"enum": list(READERS)}, "c": {"type": "integer"},
        "verdict": {"enum": ["poor", "wrong"]}, "why": {"type": "string"}}}}}}


def slug(seat):
    return re.sub(r"[^a-z0-9.]+", "-", seat.lower()).strip("-")


def norm(text):
    return " ".join(unicodedata.normalize("NFC", text or "").casefold().split())


def lexemes_of(lang):
    """Every standing lexeme of a language's clean entries with a sense: (headword, lexeme)."""
    for path in sorted((OUT / "lexicon-s4" / lang).glob("*.json")):
        if path.name.endswith(".meta.json"):
            continue
        entry = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(entry, dict) or entry.get("reject") or not isinstance(entry.get("lexemes"), list):
            continue  # a writer's refusal, or a file of the folder that is no entry
        for lexeme in entry.get("lexemes") or []:
            senses = [s for s in lexeme.get("senses") or [] if not s.get("retired")]
            if senses and not lexeme.get("retired"):
                yield entry["headword"], {**lexeme, "senses": senses}


def shown(lang, headword, lexeme):
    grammar = {k: v for k, v in (lexeme.get("grammar") or {}).items() if k in GRAMMAR_SHOWN}
    return {"lang": lang, "headword": headword, "lexeme": lexeme.get("id"), "lemma": lexeme["lemma"], "pos": lexeme["pos"], "kind": lexeme.get("kind"),
            **({"grammar": grammar} if grammar else {}),
            "senses": [{"id": s.get("id"), "definition": s["definition"], "example": s["example"], "cefr": s.get("cefr"),
                        **({"labels": s["labels"]} if s.get("labels") else {}), **({"regions": s["regions"]} if s.get("regions") else {})}
                       for s in lexeme["senses"]]}


def collect(langs, senses):
    (WORK / "batches").mkdir(parents=True, exist_ok=True)
    rng = random.Random(20261226)
    for lang in langs:
        every = list(lexemes_of(lang))
        hard = [(h, lx) for h, lx in every if h in HARD.get(lang, ())]
        easy = [(h, lx) for h, lx in every if h not in HARD.get(lang, ()) and any(s["cefr"] in EASY for s in lx["senses"])]
        rest = [(h, lx) for h, lx in every if h not in HARD.get(lang, ()) and not any(s["cefr"] in EASY for s in lx["senses"])]
        rng.shuffle(easy), rng.shuffle(rest)
        drawn, count = list(hard), sum(len(lx["senses"]) for _, lx in hard)
        for pool, share in ((easy, 0.55), (rest, 1.0)):
            want = count + (senses - count) * share if pool is easy else senses
            for pair in pool:
                if count >= want:
                    break
                drawn.append(pair), (count := count + len(pair[1]["senses"]))
        rng.shuffle(drawn)
        batches, batch, size = [], [], 0
        for headword, lexeme in drawn:
            batch.append(shown(lang, headword, lexeme)), (size := size + len(lexeme["senses"]))
            if size >= BATCH:
                batches.append(batch), (batch := []), (size := 0)
        if batch:
            batches.append(batch)
        for n, items in enumerate(batches, 1):
            (WORK / "batches" / f"{lang}-{n:03d}.json").write_text(json.dumps({"lang": lang, "items": items}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        levels = Counter(s["cefr"] for _, lx in drawn for s in lx["senses"])
        print(f"{lang}: {len(every)} lexemes; drawn {len(drawn)} with {count} senses in {len(batches)} batches; {dict(sorted(levels.items()))}")


def lacks(lang, sense):
    """The languages of the list a sense that has translations lacks."""
    return tuple(r for r in READERS if r != lang and r not in sense["translations"])


def wanted(lang, levels=(), more=False):
    """Every lexeme of the language's written entries with a sense to translate: (the file, by its place in the
    out folder; the headword; the lexeme with those senses alone; the languages they lack, when more). Such a sense
    has an identifier (ingest has taken the entry in), no translations, and one of the levels named, if any are.
    more: the senses that have translations and lack a language of the list, those that lack the same together."""
    for stem, (entry, meta) in sorted(ingest_v4.load_raw(lang).items()):
        for lexeme in entry.get("lexemes") or []:
            if not isinstance(lexeme, dict) or not lexeme.get("id") or not lexeme.get("lemma") or not lexeme.get("pos"):
                continue
            senses = [s for s in lexeme.get("senses") or [] if isinstance(s, dict) and s.get("id") and bool(s.get("translations")) == more
                      and s.get("definition") and s.get("example") and (not levels or s.get("cefr") in levels)]
            if not more and senses:
                yield f"{meta['writer']}/{lang}/{stem}.json", entry["headword"], {**lexeme, "senses": senses}, ()
            for missing in sorted({lacks(lang, s) for s in senses} - {()}) if more else ():
                yield f"{meta['writer']}/{lang}/{stem}.json", entry["headword"], {**lexeme, "senses": [s for s in senses if lacks(lang, s) == missing]}, missing


def rank(sense):
    return LEVELS.index(sense["cefr"]) if sense.get("cefr") in LEVELS else len(LEVELS)


def fill(langs, levels=(), senses=None, more=False):
    """Draw the senses that still lack translations into batches of the work folder, the lowest level first (a
    batch is named by the level of its first word, so the batches of A1 are asked before those of A2). A sense
    some batch holds already under the same definition is not drawn: asked once, it is not paid for again, and a
    sense reworded since is. senses: no more than about this many a language. more: the senses that have
    translations and lack a language of the list; a batch holds senses that lack the same languages and names them
    ("to"), and a sense a batch asked those languages for already is not drawn."""
    (WORK / "batches").mkdir(parents=True, exist_ok=True)
    asked, last = set(), Counter()
    for path in (WORK / "batches").glob("*.json"):
        last[path.stem.rpartition("-")[0]] = max(last[path.stem.rpartition("-")[0]], int(path.stem.rpartition("-")[2]))
        batch = json.loads(path.read_text(encoding="utf-8"))
        for item in batch["items"]:
            asked.update((s.get("id"), norm(s["definition"]), *([tuple(batch["to"])] if batch.get("to") else [])) for s in item["senses"])
    for lang in langs:
        drawn, count = [], 0
        for file, headword, lexeme, missing in wanted(lang, levels, more):
            new = [s for s in lexeme["senses"] if (s["id"], norm(s["definition"]), *([missing] if more else [])) not in asked]
            if new:
                drawn.append((min(map(rank, new)), file, headword, {**lexeme, "senses": new}, missing))
        rng = random.Random(f"{lang}#{sum(last.values())}")
        rng.shuffle(drawn)  # every batch a mix of words, as in the trial
        drawn.sort(key=lambda row: (row[4], row[0]))
        batches, batch, size = [], [], 0
        for level, file, headword, lexeme, missing in drawn:
            if senses and count >= senses:
                break
            if batch and batch[0][2] != missing:
                batches.append(batch), (batch := []), (size := 0)
            batch.append((level, {"file": file, **shown(lang, headword, lexeme)}, missing)), (size := size + len(lexeme["senses"])), (count := count + len(lexeme["senses"]))
            if size >= (BATCH_MORE if more else BATCH):
                batches.append(batch), (batch := []), (size := 0)
        if batch:
            batches.append(batch)
        for items in batches:
            prefix = f"{LEVELS[items[0][0]].lower() if items[0][0] < len(LEVELS) else 'zz'}{'+' if more else ''}-{lang}"
            last[prefix] += 1
            (WORK / "batches" / f"{prefix}-{last[prefix]:05d}.json").write_text(
                json.dumps({"lang": lang, **({"to": list(items[0][2])} if more else {}), "items": [item for _, item, _ in items]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        by_level = Counter(str(s["cefr"]) for items in batches for _, item, _ in items for s in item["senses"])
        print(f"{lang}: {count} senses of {sum(map(len, batches))} lexemes drawn into {len(batches)} batches; {dict(sorted(by_level.items()))}", flush=True)


def question(batch):
    lang = batch["lang"]
    others = ", ".join(f"{NAME[r]} ({r})" for r in asked_of(batch)[0])
    lines = [f"The words are {NAME[lang]} ({lang}). Translate every sense into: {others}." + (" Give these languages alone." if batch.get("to") else ""), ""]
    for l, item in enumerate(batch["items"], 1):
        lines.append(json.dumps({"l": l, "word": item["lemma"], "pos": item["pos"], **({"grammar": item["grammar"]} if item.get("grammar") else {}),
                                 "senses": [{"s": s, "definition": sense["definition"], "example": sense["example"],
                                             **({"labels": sense["labels"]} if sense.get("labels") else {}),
                                             **({"regions": sense["regions"]} if sense.get("regions") else {})}
                                            for s, sense in enumerate(item["senses"], 1)]}, ensure_ascii=False))
    return "\n".join(lines)


def names(limit=None):
    found = sorted(p.name for p in (WORK / "batches").glob("*.json"))
    return found[:limit] if limit else found


def run(folder, seat, ask_one, workers, limit=None, then=None):
    """Ask every batch that has no answer in the folder yet. The answers are files, so a run can be stopped. A plan
    that refuses a call ends the run: the batches not yet asked would be refused one by one. ask_one gives the
    answer, what it used and, if it likes, more to keep in the file; then(name, answer, more) is called with each
    new answer."""
    target = WORK / folder / slug(seat)
    target.mkdir(parents=True, exist_ok=True)
    held = threading.Event()

    def one(name):
        if (target / name).exists() or held.is_set():
            return
        try:
            answer, usage, *more = ask_one(name)
            more = more[0] if more else {}
        except review_v4.Wall as wall:
            if not held.is_set():
                print(f"  {name}: held, and the run ends here: {wall}", flush=True)
            held.set()
            return
        except Exception as e:  # one batch that fails does not end the run
            print(f"  {name}: {type(e).__name__}: {str(e)[:200]}", flush=True)
            return
        (target / name).write_text(json.dumps({"seat": seat, "answer": answer, "usage": usage, **more}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"  {folder} {slug(seat)} {name}: ${usage.get('cost_usd') or 0:.3f}, {usage.get('output')} tokens out"
              + (", found again" if usage.get("found_again") else ""), flush=True)
        if then:
            try:
                then(name, answer, more)
            except Exception as e:  # the answer is kept: apply writes it later
                print(f"  {name}: not written into the entries: {type(e).__name__}: {str(e)[:200]}", flush=True)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, names(limit)))
    return held.is_set()


def ask(seat, workers, limit, apply_too=False):
    """Ask the batches that have no answer. What an answer holds out of form is sent back at once, once (mended),
    and both answers are kept in the batch's file."""
    def one(name):
        batch = json.loads((WORK / "batches" / name).read_text(encoding="utf-8"))
        answer, usage = review_v4.ask_gateway(seat, question(batch), SYSTEM, asked_of(batch)[1], purpose="lexicon_translation", prompt_cache=True)
        return answer, usage, {"mend": mended(seat, batch, answer)}

    def write(name, answer, more):
        with WRITING:
            counts = put(json.loads((WORK / "batches" / name).read_text(encoding="utf-8")), answer, mend=(more.get("mend") or {}).get("answer"))
        left = sum(n for key, n in counts.items() if key.startswith("senses left"))
        print(f"  {name}: {counts['senses given translations']} senses given {counts['translations']} translations in {counts['files changed']} files"
              + (f", {(more.get('mend') or {}).get('faults')} lists sent back" if more.get("mend") else "") + (f", {left} left" if left else ""), flush=True)

    return run("written", seat, one, workers, limit, then=write if apply_too else None)


def mend(seat, workers, limit=None, writer=None):
    """Send back, once, what the answers already kept hold out of form (answers given before the rules of form, or
    by a run that did not send back). The second answer is kept in the batch's file beside the first; a file that
    has one, or that says it needs none, is not asked about again. True when a plan refused."""
    target = WORK / "written" / (writer or slug(seat))
    held = threading.Event()

    def one(name):
        path = target / name
        if held.is_set() or not path.exists():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        if "mend" in data:
            return
        try:
            data["mend"] = mended(seat, json.loads((WORK / "batches" / name).read_text(encoding="utf-8")), data["answer"])
        except review_v4.Wall as wall:
            if not held.is_set():
                print(f"  {name}: held, and the run ends here: {wall}", flush=True)
            held.set()
            return
        except Exception as e:
            print(f"  {name}: {type(e).__name__}: {str(e)[:200]}", flush=True)
            return
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        if data["mend"]:
            print(f"  mend {name}: {data['mend']['faults']} lists sent back, ${data['mend']['usage'].get('cost_usd') or 0:.3f}, {data['mend']['usage'].get('output')} tokens out", flush=True)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, names(limit)))
    return held.is_set()


WRITING = threading.Lock()  # one answer at a time is written into the files: two batches may hold senses of one entry
TAKES = None


def takes(translations):
    """Whether the schema takes this as a sense's translations."""
    global TAKES
    if TAKES is None:
        import jsonschema
        schema = json.loads((Path(__file__).resolve().parent / "entry.schema.v4.json").read_text(encoding="utf-8"))
        TAKES = jsonschema.Draft202012Validator(schema["$defs"]["sense"]["properties"]["translations"])
    return not list(TAKES.iter_errors(translations))


def tidy(text):
    return unicodedata.normalize("NFC", " ".join((text or "").split()))


def cyrillic(ch):
    return "\u0400" <= ch <= "\u04ff"


def arabic(ch):
    return "\u0600" <= ch <= "\u06ff" or "\u0750" <= ch <= "\u077f" or "\ufb50" <= ch <= "\ufdff" or "\ufe70" <= ch <= "\ufefc"


def refused(text, reader=None, lemma="", read_by=None):
    """Why code will not write this text for a reader of the language, or None. Only what is certain without
    knowing the language: a judge found such faults once in thousands, and they are not a matter of taste. lemma
    is given for an abbreviation or a name, which may stand as it is in any script (DVD stays DVD in Russian); any
    other word left in Latin letters for a Russian, Ukrainian, Arabic or Persian reader was not translated. With no
    reader named the script is not looked at: a when may cite the word it is about, and mark a stress that tells two
    verbs apart. read_by names the reader of a when or a no_word, whose spelling may need the zero-width non-joiner
    (Persian می‌شود): no other invisible character is ever taken."""
    if not text:
        return "empty"
    if len(text) > 80:
        return "longer than a translation is"
    joined = "\u200c" if OTHER_READERS.get(reader or read_by, {}).get("joiner") else ""
    if "\ufffd" in text or any(unicodedata.category(ch) in ("Cc", "Cf", "Co", "Cs", "Cn") and ch != joined for ch in text):
        return "a broken character"
    has = any(cyrillic(ch) for ch in text)
    if reader is None:
        return None
    if reader in NOT_OF:
        if not has:  # a letter of another alphabet is itself (t, ñ)
            return None if norm(text) == norm(lemma) or len(text) == 1 else "no Cyrillic letter"
        words = " ".join(token for token in text.split() if len(token) > 1)
        if "\u0301" in unicodedata.normalize("NFD", words) or any(ch.isalpha() and ch > "\u007f" and not cyrillic(ch) for ch in words):
            return "a stress mark or an accented Latin letter in a Cyrillic word"
        if any(ch in NOT_OF[reader] for ch in text.lower()):
            return "a letter the language does not have"
    elif has:
        return "Cyrillic letters"
    elif reader in ("ar", "fa") and not any(arabic(ch) for ch in text):
        return None if norm(text) == norm(lemma) or len(text) == 1 else "no Arabic letter"
    return None


def written_as(reader, text):
    """The text with its open places written the one way the language's entries write them, where code can: another
    dictionary's abbreviation rewritten (jdm. is jmdm., кого-л. is кого), a gap as three full stops."""
    text = tidy(text).replace("…", "...")
    if reader in ingest_v4.FRAME_PLACE:
        text = ingest_v4.FRAME_PLACE[reader].sub(lambda m: ingest_v4.FRAME_PLACES[reader][m.group(0)], text)
    if reader in SHORTENED:
        text = re.sub(SHORTENED[reader], r"\1", text)
    for other, own in OTHER_READERS.get(reader, {}).get("respell", {}).items():
        text = text.replace(other, own)
    if reader in ("ar", "fa"):
        text = text.replace("\u0640", "")  # the stroke that only stretches a word (أجـاد)
    return text


def said_whole(text):
    """Whether the text is a formula said as a sentence: its punctuation is its own."""
    return text[-1:] in "?!؟"


# "о ком/о чём", as the Russian frame rule itself writes the prepositional: one place, its preposition said twice
REPEATED = re.compile(r"(?<!\w)(\w+) (\w+)/\1 (\w+)")


def one_place(reader, token):
    """Whether a token with a slash is one open place and not two translations: "sb/sth", "кого/что", and after a
    plus sign the kinds of word a place takes ("+ nom/adj")."""
    token = token.rstrip(",:?!")
    named = (ingest_v4.OPEN_PLACES.get(reader) or OTHER_READERS.get(reader, {}).get("open", "")).split("|")
    return bool(ingest_v4._slot(reader, token)) or all(mark in named or mark.rstrip(".") in named for mark in token.split("/"))


def out_of_form(reader, item, text):
    """Why a text is not written as that language's entries write a headword or a frame: ("hard", why) for what no
    entry may hold, ("soft", why) for what is asked about once more and then stands, or None. item is the lexeme
    the sense belongs to."""
    if re.search(r"[()\[\]]", text):
        return "hard", "brackets: the text holds the word, phrase or pattern alone"
    if ";" in text or "؛" in text:
        return "hard", "two alternatives in one text"
    tokens = text.split()
    if "/" in text and item.get("kind") != "abbreviation" and not all(one_place(reader, token) for token in REPEATED.sub(r"\1 \2/\3", text).split() if "/" in token):
        return "hard", "alternatives joined by a slash: each is a translation of its own"
    if len(tokens) < 2 or said_whole(text):
        return None
    if reader in FULL_PLACE and not re.fullmatch(FULL_PLACE[reader], text, re.I) and re.search(rf"(?<![\w'’-])(?:{FULL_PLACE[reader]})(?![\w'’-])", text, re.I):
        return "soft", "an open place written as a full word"
    if item.get("pos") in GOVERNS and tokens[-1].lower() in HANGING.get(reader, "").split():
        return "soft", "a preposition left hanging: its open place is not written"
    if ("," in text or "،" in text) and item.get("pos") != "INTJ" and not open_place_in(reader, text):
        return "soft", "a comma: two alternatives in one text, or an explanation"
    return None


def read(lang, item, reader, given, told=None):
    """One language's answer for one sense as an entry holds it, and what is at fault in it:
    ([{"text", "when"?} or {"no_word"}], [(place in the answer, "hard" or "soft", why)]). One to three translations,
    each once, and one no_word at most. What code refuses outright (refused, a hard fault) is left out; a soft
    fault stays in the list. A when code refuses is left off its translation."""
    kept, faults, seen = [], [], set()
    lemma = item["lemma"] if item.get("kind") == "abbreviation" or item.get("pos") == "PROPN" else ""
    for place, raw in enumerate(given or [] if reader != lang else []):
        text, when, none = written_as(reader, raw.get("t")), tidy(raw.get("w")), tidy(raw.get("n"))
        if none and not text:
            if refused(none, read_by=reader) or len(none) > 120:
                faults.append((place, "hard", "no_word: " + (refused(none, read_by=reader) or "longer than a few words")))
            elif not any("no_word" in one for one in kept):
                kept.append({"no_word": none})
            continue
        why = refused(text, reader, lemma)
        fault = ("hard", why) if why else out_of_form(reader, item, text)
        if fault:
            faults.append((place, *fault))
            if told is not None and fault[0] == "hard":
                told[f"translations left out: {fault[1]}"] += 1
        if (fault and fault[0] == "hard") or norm(text) in seen or sum("text" in one for one in kept) == 3:
            continue
        seen.add(norm(text))
        if when and refused(when, read_by=reader):
            when = ""
            if told is not None:
                told["a when left off its translation"] += 1
        kept.append({"text": text, **({"when": when} if when else {})})
    return kept, faults


def accepted(lang, item, to, told=None, again=None):
    """What one sense's answer gives, as an entry holds it: {reader: the list read of the answer}. again is what
    the writer gave when a language's list was sent back (mend): it takes the list's place, and what is still out
    of form in it stands unless no entry may hold it; a list it leaves empty keeps what the first answer had. A
    language left with nothing is not named. item is the batch's lexeme."""
    found = {}
    for reader in READERS:
        kept, faults = read(lang, item, reader, to.get(reader), told if not (again or {}).get(reader) else None)
        if faults and (again or {}).get(reader):
            second, _ = read(lang, item, reader, again[reader], told)
            kept = second or kept
            if told is not None:
                told["lists given again in form" if second else "lists the second answer left empty: the first stands"] += 1
        if kept:
            found[reader] = kept
    return found


def at_fault(batch, answer):
    """{(l, s): {reader: [(place, kind, why)]}} for every list of an answer that holds something out of form."""
    found = {}
    for sense in answer.get("senses") or []:
        try:
            item = batch["items"][sense["l"] - 1]
            item["senses"][sense["s"] - 1]
        except (LookupError, TypeError):
            continue
        per = {reader: faults for reader in READERS for _, faults in [read(batch["lang"], item, reader, (sense.get("to") or {}).get(reader))] if faults}
        if per:
            found[(sense["l"], sense["s"])] = per
    return found


def mend_question(batch, answer, faults):
    lang = batch["lang"]
    lines = [f"The words are {NAME[lang]} ({lang}).", ""]
    said = {(s["l"], s["s"]): s.get("to") or {} for s in answer.get("senses") or []}
    for l, item in enumerate(batch["items"], 1):
        senses = []
        for s, sense in enumerate(item["senses"], 1):
            per = faults.get((l, s))
            if per:
                why = {reader: {place: reason for place, _, reason in lists} for reader, lists in per.items()}
                given = {reader: [{"t": raw.get("t", ""), **({"w": raw["w"]} if raw.get("w") else {}), **({"n": raw["n"]} if raw.get("n") else {}),
                                   **({"fault": why[reader][place]} if place in why[reader] else {})}
                                  for place, raw in enumerate(said[(l, s)].get(reader) or [])] for reader in per}
                senses.append({"s": s, "definition": sense["definition"], "example": sense["example"], "given": given})
        if senses:
            lines.append(json.dumps({"l": l, "word": item["lemma"], "pos": item["pos"], "senses": senses}, ensure_ascii=False))
    return "\n".join(lines)


def mended(seat, batch, answer):
    """Send back what an answer holds out of form, once: {"answer", "usage", "faults"} of that second call, or None
    when the answer is in form. Only the senses and languages concerned are shown."""
    faults = at_fault(batch, answer)
    if not faults:
        return None
    again, usage = review_v4.ask_gateway(seat, MEND + "\n\n" + mend_question(batch, answer, faults), SYSTEM, asked_of(batch)[1], purpose="lexicon_translation", prompt_cache=True)
    return {"answer": again, "usage": usage, "faults": sum(len(lists) for per in faults.values() for lists in per.values())}


def with_translations(lang, entry, asked, said, told=None, second=None, again=False):
    """(the entry with the translations an answer gives its senses, how many senses took some, how many
    translations), or None when the answer gives the entry none. asked: the
    batch's items of this entry with their number in the batch, [(l, item)]; said: {(l, s): the answer's "to"}.
    A sense is found by its identifier, and takes the translations only while it still says what the writer was
    shown: all of them while it has none, and where it has some only the languages it lacks (a language added to the
    list since). second: {(l, s): the "to" of the answer given when lists were sent back}. again: a sense that has
    translations takes these in their place where they differ (the pass is the only one that writes them: after a
    rule of form changed, or after lists were sent back); a language no longer on the list keeps what it has."""
    told = told if told is not None else Counter()
    new, given, texts = copy.deepcopy(entry), 0, 0
    held = {sense.get("id"): sense for lexeme in new.get("lexemes") or [] if isinstance(lexeme, dict)
            for sense in lexeme.get("senses") or [] if isinstance(sense, dict) and sense.get("id")}
    for l, item in asked:
        for s, shown_sense in enumerate(item["senses"], 1):
            sense, to = held.get(shown_sense.get("id")), said.get((l, s))
            have = (sense or {}).get("translations") or {}
            if to is None:
                told["senses left: the answer has nothing for it"] += 1
            elif sense is None:
                told["senses left: the entry no longer has the sense"] += 1
            elif have and not again and not any(given_to for reader, given_to in to.items() if reader not in have):
                told["senses left: translated already"] += 1
            elif norm(sense.get("definition")) != norm(shown_sense["definition"]):
                told["senses left: reworded since it was asked about"] += 1
            else:
                found = accepted(lang, item, to, told, (second or {}).get((l, s)))
                if again:  # in the place of what the pass wrote; a language that left the list stands
                    whole = {**{reader: lists for reader, lists in have.items() if reader not in READERS}, **found}
                else:
                    whole = {**have, **{reader: lists for reader, lists in found.items() if reader not in have}}
                if not found or not takes(whole):
                    told["senses left: the answer gives nothing an entry can hold"] += 1
                elif whole != have:
                    texts += sum(len(lists) for reader, lists in whole.items() if have.get(reader) != lists)
                    sense["translations"], given = whole, given + 1
    return (new, given, texts) if given else None


def file_of(item):
    """The written file of a batch's item: the one the fill named, or the one ingest chooses for the headword."""
    if item.get("file"):
        return ingest_v4.OUT / item["file"]
    found = in_place.chosen(item["lang"], entry_file.stem(item["headword"]))
    return found[1] if found else None


def by_sense(answer):
    return {(s.get("l"), s.get("s")): s.get("to") or {} for s in (answer or {}).get("senses") or [] if isinstance(s, dict)}


def put(batch, answer, dry_run=False, mend=None, again=False):
    """Write one batch's answer into the entries' files; the counts. Each file is read just before it is written.
    mend: the answer given when lists out of form were sent back. again: over what the pass wrote before."""
    counts, lang = Counter(), batch["lang"]
    said, second = by_sense(answer), by_sense(mend)
    files = defaultdict(list)
    for l, item in enumerate(batch["items"], 1):
        files[file_of(item)].append((l, item))
    for path, asked in files.items():
        total = sum(len(item["senses"]) for _, item in asked)
        try:
            before = path.read_text(encoding="utf-8")
            entry = json.loads(before)
        except (AttributeError, OSError, json.JSONDecodeError):
            counts["senses left: the file is gone"] += total
            continue
        made = with_translations(lang, entry, asked, said, counts, second, again)
        if not made:
            continue
        new, given, texts = made
        if repair_v4.record_path(ingest_v4.OUT, path.parent.parent.name, lang, path.stem).is_file():
            why = "the repair step has a record of the file"
        elif not note_pass.healthy(lang, path, new) and note_pass.healthy(lang, path, entry):
            why = "the dictionary's check would keep the entry out"
        elif path.read_text(encoding="utf-8") != before:
            why = "the file was written meanwhile"  # the sync took in another machine's change, or a pass ran: apply does it later
        else:
            why = None
        if why:
            counts[f"senses left: {why}"] += given
            continue
        counts["senses given translations"] += given
        counts["translations"] += texts
        counts["files changed"] += 1
        if not dry_run:
            path.write_text(in_place.text_of(new), encoding="utf-8")
    return counts


def apply(writer=None, dry_run=False, again=False):
    """Write every answer of one writer into the entries' files; the counts. again: over what the pass wrote
    before, where an answer now reads otherwise."""
    writers = sorted(p.name for p in (WORK / "written").glob("*") if p.is_dir() and any(p.iterdir()))
    if writer is None and len(writers) != 1:
        raise SystemExit(f"name the writer whose answers are written (--writer): {', '.join(writers) or 'nobody has answered'}")
    writer = writer or writers[0]
    counts = Counter()
    for name in names():
        path = WORK / "written" / writer / name
        if path.exists():
            counts["batches"] += 1
            with WRITING:
                data = json.loads(path.read_text(encoding="utf-8"))
                counts.update(put(json.loads((WORK / "batches" / name).read_text(encoding="utf-8")), data["answer"], dry_run, (data.get("mend") or {}).get("answer"), again))
    if dry_run and "files changed" in counts:
        counts["files that would change"] = counts.pop("files changed")
    return counts


def written(name):
    """{(l, s, reader): [(writer, place, text, when)]} for one batch, from every writer that answered it."""
    batch = json.loads((WORK / "batches" / name).read_text(encoding="utf-8"))
    said = defaultdict(list)
    for folder in sorted((WORK / "written").glob("*")):
        path = folder / name
        if not path.exists():
            continue
        for sense in json.loads(path.read_text(encoding="utf-8"))["answer"].get("senses", []):
            for reader, items in sense["to"].items():
                if reader == batch["lang"]:
                    continue
                for place, item in enumerate(items):
                    if norm(item["t"]):
                        said[(sense["l"], sense["s"], reader)].append((folder.name, place, item["t"].strip(), (item.get("w") or "").strip()))
    return batch, said


def rounds():
    """The rounds of judging there are: 1, and one more for every later group of writers."""
    return [1] + sorted(int(p.name.split("-")[1]) for p in WORK.glob("candidates-*"))


def folder_of(kind, round_):
    return kind if round_ == 1 else f"{kind}-{round_}"


def candidates(name, round_=1):
    """The texts any writer gave for each sense and language, each once, in an order that names no writer.

    Round 1 is what the writers of the first judging gave. A later round holds only the texts the writers since
    then gave that no earlier round has, so a judge reads a text once however many writers gave it."""
    path = WORK / folder_of("candidates", round_) / name
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    batch, said = written(name)
    earlier = [candidates(name, r) for r in range(1, round_)]
    rng = random.Random(name if round_ == 1 else f"{name}#{round_}")
    listed = {}
    for (l, s, reader), items in sorted(said.items()):
        key = f"{l}.{s}.{reader}"
        seen = {norm(t) for before in earlier for t in before.get(key, [])}
        texts = sorted({norm(t): t for _, _, t, _ in items if norm(t) not in seen}.values())
        rng.shuffle(texts)
        if texts:
            listed[key] = texts
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(listed, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return listed


def judge_question(name, round_=1):
    batch = json.loads((WORK / "batches" / name).read_text(encoding="utf-8"))
    listed = candidates(name, round_)
    lines = [f"The words are {NAME[batch['lang']]} ({batch['lang']}).", ""]
    for l, item in enumerate(batch["items"], 1):
        senses = []
        for s, sense in enumerate(item["senses"], 1):
            per = {reader: {str(c): text for c, text in enumerate(listed.get(f"{l}.{s}.{reader}", []), 1)} for reader in READERS if reader != batch["lang"]}
            found = {reader: texts for reader, texts in per.items() if texts}
            if found:
                senses.append({"s": s, "definition": sense["definition"], "example": sense["example"], **({"labels": sense["labels"]} if sense.get("labels") else {}),
                               "candidates": found})
        if senses:
            lines.append(json.dumps({"l": l, "word": item["lemma"], "pos": item["pos"], **({"grammar": item["grammar"]} if item.get("grammar") else {}), "senses": senses}, ensure_ascii=False))
    return "\n".join(lines)


def judge(seat, workers, limit, round_=1):
    def one(name):
        return review_v4.ask_gateway(seat, judge_question(name, round_), JUDGE, VERDICTS, purpose="lexicon_translation_judge", prompt_cache=True)
    run(folder_of("judged", round_), seat, one, workers, limit)


def report():
    writers = sorted(p.name for p in (WORK / "written").glob("*") if any(p.iterdir()))
    judges = sorted({p.name for r in rounds() for p in (WORK / folder_of("judged", r)).glob("*")})
    given, firsts, hints, read_by = Counter(), Counter(), Counter(), Counter()
    faulted = {j: Counter() for j in judges}
    two, wrong_two, by_all, read_two, first_two, by_pair, by_pair_bad = Counter(), Counter(), Counter(), Counter(), Counter(), Counter(), Counter()
    same_first, pairs_seen, senses, cost, tokens, missing = Counter(), Counter(), 0, Counter(), Counter(), Counter()
    into, into_bad, into_first, into_first_bad = Counter(), Counter(), Counter(), Counter()
    examples = []
    for name in names():
        batch, said = written(name)
        listed = {r: candidates(name, r) for r in rounds()} if judges else {}
        senses += sum(len(item["senses"]) for item in batch["items"])
        verdicts, read = {j: {} for j in judges}, {j: set() for j in judges}
        for j in judges:
            for r in rounds():
                path = WORK / folder_of("judged", r) / j / name
                if path.exists():
                    read[j].add(r)
                    for f in json.loads(path.read_text(encoding="utf-8"))["answer"].get("flags", []):
                        verdicts[j][(r, f["l"], f["s"], f["lang"], f["c"])] = f
        for w in writers:
            path = WORK / "written" / w / name
            if path.exists():
                usage = json.loads(path.read_text(encoding="utf-8"))["usage"]
                cost[w] += usage.get("cost_usd") or 0
                tokens[w] += usage.get("output") or 0
                cost[w + " senses"] += sum(len(item["senses"]) for item in batch["items"])
        expected = {(l, s, r) for l, item in enumerate(batch["items"], 1) for s in range(1, len(item["senses"]) + 1) for r in READERS if r != batch["lang"]}
        for key in expected:
            there = {w for w, _, _, _ in said.get(key, [])}
            for w in writers:
                if (WORK / "written" / w / name).exists() and w not in there:
                    missing[w] += 1
        for (l, s, reader), items in said.items():
            first = {w: norm(t) for w, place, t, _ in items if place == 0}
            for a in writers:
                for b in writers:
                    if a < b and a in first and b in first:
                        pairs_seen[(a, b)] += 1
                        same_first[(a, b)] += first[a] == first[b]
            for w, place, text, when in items:
                given[w] += 1
                firsts[w] += place == 0
                hints[w] += bool(when)
                by_pair[(w, batch["lang"], reader)] += 1
                where = next(((r, order.index(norm(text)) + 1) for r in listed for order in [[norm(t) for t in listed[r].get(f"{l}.{s}.{reader}", [])]]
                              if norm(text) in order), None)
                if not where:
                    continue
                found = {j: verdicts[j].get((where[0], l, s, reader, where[1])) for j in judges if where[0] in read[j]}
                flags = [f for f in found.values() if f]
                for j, f in found.items():
                    read_by[(j, w)] += 1
                    if f:
                        faulted[j][(w, f["verdict"])] += 1
                if len(found) >= 2:
                    read_two[w] += 1
                    into[(w, reader)] += 1
                    into_first[(w, reader)] += place == 0
                    by_all[w] += len(flags) == len(found)
                    if len(flags) >= 2:
                        worst = "wrong" if sum(f["verdict"] == "wrong" for f in flags) >= 2 else "faulted"
                        two[w] += 1
                        wrong_two[w] += worst == "wrong"
                        by_pair_bad[(w, batch["lang"], reader)] += 1
                        into_bad[(w, reader)] += 1
                        into_first_bad[(w, reader)] += place == 0
                        first_two[w] += place == 0
                        item = batch["items"][l - 1]
                        examples.append((worst, w, batch["lang"], item["lemma"], item["senses"][s - 1]["definition"][:70], reader, text, "; ".join(f["why"] for f in flags)[:200]))
    print(f"{senses} senses in {len(names())} batches; judges: {', '.join(judges) or 'none'}\n")
    for w in writers:
        n, asked, read = given[w] or 1, cost[w + " senses"] or 1, read_two[w] or 1
        print(f"{w}: {given[w]} translations ({given[w] / asked:.1f} a sense, {missing[w]} sense-languages left empty), {hints[w]} with a 'when' ({100 * hints[w] / n:.1f}%)")
        print(f"   the plan's share as the gateway counts it ${cost[w]:.2f} for {asked} senses (${1000 * cost[w] / asked:.2f} a thousand), {tokens[w] / asked:.0f} tokens out a sense")
        for j in judges:
            if read_by[(j, w)]:
                print(f"   {j}: wrong {faulted[j][(w, 'wrong')]} ({100 * faulted[j][(w, 'wrong')] / read_by[(j, w)]:.2f}%), "
                      f"poor {faulted[j][(w, 'poor')]} ({100 * faulted[j][(w, 'poor')] / read_by[(j, w)]:.2f}%) of {read_by[(j, w)]} read")
        if read_two[w]:
            print(f"   faulted by two judges or more: {two[w]} of {read_two[w]} ({100 * two[w] / read:.2f}%), called wrong by two or more {wrong_two[w]} ({100 * wrong_two[w] / read:.2f}%), "
                  f"faulted by every judge {by_all[w]} ({100 * by_all[w] / read:.2f}%); first choices faulted by two or more {first_two[w]} of {firsts[w]} ({100 * first_two[w] / (firsts[w] or 1):.2f}%)")
    print("\nthe same first choice, of the sense-languages both answered:")
    for (a, b), n in sorted(pairs_seen.items()):
        print(f"   {a} and {b}: {100 * same_first[(a, b)] / n:.1f}% of {n}")
    if into:
        print("\nfaulted by two judges or more, by writer and the language translated into: first choices, then all")
        for w in writers:
            print(f"   {w}: " + "; ".join(
                f"{r} {100 * into_first_bad[(w, r)] / (into_first[(w, r)] or 1):.1f}% of {into_first[(w, r)]}, {100 * into_bad[(w, r)] / into[(w, r)]:.1f}% of {into[(w, r)]}"
                for r in READERS if into[(w, r)]))
    if examples:
        print("\nfaulted by two judges or more, by language pair (every writer together):")
        table = defaultdict(lambda: [0, 0])
        for (w, source, reader), n in by_pair.items():
            table[(source, reader)][0] += n
            table[(source, reader)][1] += by_pair_bad[(w, source, reader)]
        for (source, reader), (n, bad) in sorted(table.items()):
            print(f"   {source} to {reader}: {bad} of {n} ({100 * bad / n:.1f}%)")
        (WORK / "faulted.tsv").write_text("\n".join("\t".join(row) for row in sorted(examples)) + "\n", encoding="utf-8")
        print(f"\n{len(examples)} faulted translations listed in {WORK / 'faulted.tsv'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--langs", default="en,de,pl")
    c.add_argument("--senses", type=int, default=165)
    for name in ("ask", "judge", "mend"):
        p = sub.add_parser(name)
        p.add_argument("--seat", required=True, type=read_seat)
        p.add_argument("--workers", type=int, default=3)
        p.add_argument("--limit", type=int)
        if name == "judge":
            p.add_argument("--round", type=int, default=1, help="2 and up: only the texts of writers who answered after the judging before")
        elif name == "ask":
            p.add_argument("--apply", action="store_true", help="write each answer into the entries' files as it comes")
        else:
            p.add_argument("--writer", help="the folder under written/ whose answers are sent back, when it is not the seat's own")
    f = sub.add_parser("fill")
    f.add_argument("--langs", default=",".join(TARGET_LANGUAGES), help="the languages whose entries are drawn from")
    f.add_argument("--levels", default="", help="A1,A2,B1: only senses of these levels; every level when not given")
    f.add_argument("--senses", type=int, help="no more than about this many senses a language")
    f.add_argument("--more", action="store_true", help="the senses that have translations and lack a language of the list")
    a = sub.add_parser("apply")
    a.add_argument("--writer", help="the folder under written/ whose answers are written; not needed when there is one")
    a.add_argument("--dry-run", action="store_true")
    a.add_argument("--again", action="store_true", help="over what the pass wrote before, where an answer now reads otherwise")
    sub.add_parser("report")
    args = parser.parse_args()
    if args.command == "collect":
        collect(args.langs.split(","), args.senses)
    elif args.command == "fill":
        fill(args.langs.split(","), tuple(filter(None, args.levels.split(","))), args.senses, args.more)
    elif args.command == "apply":
        for name, n in sorted(apply(args.writer, args.dry_run, args.again).items()):
            print(f"{name}: {n:,}")
    elif args.command == "ask":
        if ask(args.seat, args.workers, args.limit, args.apply):
            sys.exit(3)  # a plan refused: the caller may wait and start again
    elif args.command == "mend":
        if mend(args.seat, args.workers, args.limit, args.writer):
            sys.exit(3)
    elif args.command == "judge":
        judge(args.seat, args.workers, args.limit, args.round)
    else:
        report()


if __name__ == "__main__":
    main()
