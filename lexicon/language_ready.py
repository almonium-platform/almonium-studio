#!/usr/bin/env python3
"""What a language has of everything a dictionary language can have, and what it lacks.

    lexicon/language_ready.py cs            one language: every part, in the order the work is done
    lexicon/language_ready.py               the written languages, one line each: what is still owed
    lexicon/language_ready.py --tables      every per-language table the code has, and where
                                            (run from the studio repository root)

The lexicon names languages one by one in some sixty tables of twenty files, in files beside them, and in four
other repositories. A language missing from the wrong one stops a writer, is refused at publication, or, worse,
is written for weeks without a rule every other language has (Polish and Dutch without frame marks, five
languages without the check against sources). This reads them all and says, for one language:

  MUST     a writer or a publication stops without it
  FIRST    owed before the first long run: what makes the entries right from the start
  AFTER    owed once a few hundred entries are written, because it is read off them
  DECIDE   filled only where the language needs it: read what it is for and decide; none is no fault

PARTS below is the list. A test (tests/test_language_ready.py) holds it to the code: every table of the lexicon
that names languages is in it, and every written language has every MUST. So a table added tomorrow cannot be
forgotten here, and this file is the checklist: docs/LEXICON.md, "Adding a language", says how to do each part.
"""
import argparse
import ast
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MUST, FIRST, AFTER, DECIDE, CLOSED = "MUST", "FIRST", "AFTER", "DECIDE", "CLOSED"
STAGES = (MUST, FIRST, AFTER, DECIDE)
# The files whose tables are read: every script of the lexicon, the host's, and the Studio page's list of languages.
FILES = (*sorted(HERE.glob("*.py")), *sorted(p for p in (HERE / "host").glob("*") if p.is_file() and not p.suffix),
         ROOT / "src" / "almonium_studio" / "dictionary" / "lexicon_writers.py",
         ROOT / "src" / "almonium_studio" / "dictionary" / "translation_targets.py")

# (file, table): (stage, what it is and what a language without a line gets). CLOSED: history, or not a list of
# dictionary languages at all; a new language never gets a line there.
PARTS = {
    # ---- the prompt ----
    ("prompting.py", "TARGET_LANGUAGES"): (MUST, "the written languages: writers, checks, ingest and publication go by this list. Added last"),
    ("prompting.py", "LANG_NAME"): (MUST, "the language's English name, as the prompt says it"),
    ("prompting.py", "VARIETIES"): (MUST, "the varieties a writer transcribes (sv-SE; nl-NL and nl-BE), the standard one first"),
    ("prompting.py", "REGIONS"): (MUST, "the varieties a spelling, form or sense may be tagged with: the backend's LanguageVariety for the language"),
    ("prompting.py", "REGION_EXAMPLES_V4"): (MUST, "one example of a word that differs between the varieties, or the sentence that says there is one standard"),
    ("prompting.py", "FORMS_V4"): (MUST, "which forms an entry lists: the ones a learner cannot build by rule"),
    ("prompting.py", "PRONUNCIATION_GUIDE"): (MUST, "what tells a learner how a word is said: transcription, stress (the stressed spelling), spelling or reading. The dictionary service and the apps go by it (it says what is shown, not what an entry keeps); have a second model answer it blind"),
    ("prompting.py", "FORM_SOUND_V4"): (MUST, "which forms get a transcription of their own: where the sound cannot be read off the spelling"),
    ("prompting.py", "FRAME_PLACES_V4"): (MUST, "how an open place of a frame is written (sb, sth; jmdn., etw.): the marks ingest_v4.SLOTS reads"),
    ("prompting.py", "COLLOCATIONS_V4"): (MUST, "what counts as a collocation in the language, with examples"),
    ("prompting.py", "ORTHOGRAPHY_V4"): (FIRST, "which spelling rule the entries follow (a reform, an official word list). None: the writer picks, and entries mix two spellings"),
    ("prompting.py", "LANGUAGE_NOTES_V4"): (FIRST, "what a writer must know of the grammar: classes, cases, aspect, articles, verbs with a particle. None: one line of rules, as Polish and Dutch had for weeks"),
    ("prompting.py", "STRESS_V4"): (DECIDE, "a language whose stress moves and is not written: how the stressed spelling beside the transcription is given"),
    ("prompting.py", "EXTRA_GRAMMAR_V4"): (DECIDE, "a grammar key only this language has (French and Italian: the auxiliary)"),
    ("prompting.py", "POSITIONAL_V4"): (DECIDE, "a word with a second shape chosen by the neighbouring sounds (a/an, у/в): one lexeme with two spellings"),
    ("prompting.py", "LIMITS_V4"): (DECIDE, "limits counted otherwise than in words: an agglutinating language, a script without spaces"),
    ("prompting.py", "PRONUNCIATION_V4"): (DECIDE, "the whole pronunciation section, for a language not transcribed from a symbol list (Japanese, Korean)"),
    ("prompting.py", "UN_AREAS_V4"): (DECIDE, "the areas a sense can be limited to, for a language spoken on several continents"),
    ("prompting.py", "SOUNDS_V4"): (DECIDE, "how a variety's sounds are written where a later prompt version says it otherwise than its symbol list"),
    ("prompting.py", "LISTED_SINCE"): (DECIDE, "from which version a language that began with a pronunciation text is shown its symbol list instead"),
    ("prompting.py", "GOLD_SINCE"): (AFTER, "from which prompt version the writers are shown the language's five reviewed example entries (gold/<lang>.json)"),
    ("prompting.py", "PILOT_LANGUAGES"): (CLOSED, "languages on trial, written into a review folder: a language is here or in TARGET_LANGUAGES"),
    ("prompting.py", "GLOSS"): (CLOSED, "the schema 3 prompt"),
    ("prompting.py", "FORMS_RULE"): (CLOSED, "the schema 3 prompt"),
    # ---- frames ----
    ("ingest_v4.py", "OPEN_PLACES"): (MUST, "what shows that a frame has an open place: without it every frame of the language fails the check"),
    ("ingest_v4.py", "SLOTS"): (MUST, "what each open-place mark is (a person, a thing, a case): without it frames are published with no open places"),
    ("ingest_v4.py", "FRAME_PLACES"): (DECIDE, "the abbreviations of an open place, where the language writes them abbreviated"),
    ("ingest_v4.py", "UNMISTAKABLE"): (DECIDE, "an open-place mark that is never a word of a phrase; a language whose marks are words too is not judged"),
    ("ingest_v4.py", "FULL_WORD_PLACES"): (DECIDE, "the full words an abbreviated open place stands for"),
    ("ingest_v4.py", "DO_VERB_PLACES"): (DECIDE, "how the open place for a verb is written, where it is a phrase (coś zrobić, iets doen)"),
    ("ingest_v4.py", "OPEN_CLAUSE"): (DECIDE, "the words a clause opens with: a frame that ends in one is open (ask if, wissen, dass)"),
    ("ingest_v4.py", "CLAUSE_OPENERS"): (DECIDE, "the same for the languages added later"),
    ("ingest_v4.py", "BE_WHEN_PRONOMINAL"): (DECIDE, "a language whose pronominal verbs always take be"),
    # ---- sounds ----
    ("ingest_v4.py", "LISTED_SOUNDS"): (DECIDE, "symbols the writers use that the symbol list does not have, and what the list writes for each: check_v4 names them once entries are written"),
    ("ingest_v4.py", "READING_VOWELS"): (DECIDE, "the vowels a stress mark can stand on, for a language with a stressed spelling"),
    ("check_v4.py", "NEEDS_READING"): (DECIDE, "a language whose entries must give the stressed spelling beside the transcription"),
    ("lemma_index.py", "STRESS_WITNESS"): (DECIDE, "a language whose stress Wiktionary's forms tables state, kept as <lang>.stress.tsv"),
    ("measure.py", "READING_VOWELS"): (DECIDE, "the same vowels, for the measured sample"),
    ("measure.py", "STRESS_MARK"): (DECIDE, "the mark the stressed spelling uses"),
    ("settle_v4.py", "READING"): (DECIDE, "how a second look gives the stressed spelling when it moves the stress"),
    # ---- checks ----
    ("check_v4.py", "ARTICLES"): (MUST, "the language's articles, or none: a definition or example that opens with one is read rightly"),
    ("check_v4.py", "CHARACTERS"): (DECIDE, "limits counted in characters, for a script without spaces"),
    ("check_v4.py", "DEFINITION_WORDS"): (DECIDE, "how long a definition may be, for a language that says the same in fewer words (no articles, agglutinating)"),
    ("repair_v4.py", "BACKEND_VARIETIES"): (MUST, "the variety tags the backend's LanguageVariety has: an entry tagged otherwise is refused"),
    ("own_language.py", "STANDARD"): (DECIDE, "whose spelling the definitions follow, for a language with two written standards"),
    ("ingest_v4.py", "V4_SHA"): (CLOSED, "the first v4 prompt's hashes, for entries written before a hash was recorded"),
    # ---- the check against sources ----
    ("lemma_index.py", "KAIKKI"): (MUST, "the language's name in the Wiktionary extract: the index of real words a writer's gate needs, and the facts table"),
    ("witness.py", "FINER"): (AFTER, "the language's line in the check against sources (it may be empty): the marks the sources write and our list does not. "
                                     "No line: nobody has read the disagreements, and the sounds are compared as written"),
    ("witness.py", "SAME_SOUND"): (DECIDE, "one sound the two sides write with two symbols, read off the disagreements"),
    ("witness.py", "EITHER"): (DECIDE, "two sounds either of which a dictionary prints in the same place of a word"),
    ("witness.py", "BY_PLACE"): (DECIDE, "a sound written two ways by its place in the word"),
    ("witness.py", "REGIONS"): (DECIDE, "what Wiktionary calls the place of each variety, for a language with more than one"),
    ("witness.py", "ACCEPTED_VARIANTS"): (DECIDE, "a language where a differing sound is mostly another accepted way of saying the word, by a hand count"),
    ("open_sources.py", "OWN"): (DECIDE, "the language's own Wiktionary as a second source, where kaikki.org has its extract: add it before the last one, "
                                         "which the infra playbook goes by, and build the tables (open_sources.py --fetch)"),
    ("open_sources.py", "ABROAD"): (DECIDE, "where kaikki.org has no edition of the language: the other editions that describe it, each a table of its own, "
                                            "read out of the files already downloaded (count what each has first)"),
    ("open_sources.py", "STRESS_UNWRITTEN"): (DECIDE, "a language whose spelling leaves the stress out: the accented forms an edition prints are kept as a stress table"),
    ("open_sources.py", "NO_MARK"): (DECIDE, "the tags of the own edition that say nothing of where a transcription is from"),
    ("open_sources.py", "PLACES"): (DECIDE, "what the own edition calls the place of a transcription"),
    ("wiktionary.py", "VARIETY_TAGS"): (DECIDE, "which of Wiktionary's tags name each variety, for the evidence block"),
    # ---- word lists ----
    ("core_list.py", "ONE_LETTER"): (FIRST, "the language's one-letter words: without a line the names of letters and one-letter abbreviations are listed as words"),
    ("lemma_index.py", "OWN_WORDS"): (DECIDE, "spellings Wiktionary has only as forms that a dictionary gives an entry of their own, read one by one"),
    # ---- passes over written entries ----
    ("note_fields.py", "SIDES"): (DECIDE, "a language whose adjectives stand on either side of the noun"),
    ("note_forms.py", "FEMININE_IS_A_FORM"): (DECIDE, "a language whose nouns and adjectives are listed with a feminine form"),
    ("note_pass.py", "SLAVIC"): (DECIDE, "a language with aspect pairs and animacy, for the pass that reads notes into fields"),
    ("translation_targets.py", "READERS"): (DECIDE, "the languages a sense is translated into: a language a reader may know, whether or not the dictionary has entries in it"),
    ("translation_pass.py", "HARD"): (DECIDE, "a few words of a language whose translation turns on the sense, for a trial of the translation pass in it"),
    ("translation_pass.py", "NOT_OF"): (DECIDE, "letters a language lacks that a neighbour written in the same script has, so that a translation in the neighbour's spelling is refused"),
    ("translation_pass.py", "FULL_PLACE"): (DECIDE, "the full words a writer may give for an open place in a translation where the language's entries write an abbreviation: asked about once more"),
    ("translation_pass.py", "SHORTENED"): (DECIDE, "another dictionary's abbreviation of an open place in a translation, rewritten to the language's own (кого-л. is кого)"),
    ("translation_pass.py", "HANGING"): (DECIDE, "for a language senses are translated into (READERS): the prepositions a word governs, so that one left at the end of a translation is sent back for its open place"),
    ("gold_candidates.py", "QUESTIONS"): (DECIDE, "what a reviewer of a language on trial is asked beyond the entries"),
    # ---- audio, the tour, books, the Studio page ----
    ("tts_recipe.py", "VOICES"): (DECIDE, "the voices the owner has listened to: a language without one has no clips"),
    ("tts_recipe.py", "IPA_LANGUAGES"): (DECIDE, "the languages whose voices are sent the transcription and not the spelling"),
    ("lexicon_writers.py", "BOOK_WORD_LANGUAGES"): (DECIDE, "the ordinary vocabulary of one published edition can be queued for a writer"),
    ("lexicon_writers.py", "VOICED_LANGUAGES"): (DECIDE, "the languages the Studio page offers clips for"),
    ("lexicon_writers.py", "LANGUAGES"): (MUST, "the languages the Studio's Entries page offers a writer for"),
    ("lexicon_writers.py", "PILOT_LANGUAGES"): (CLOSED, "trial writers in Studio’s public language guide, matching prompting.PILOT_LANGUAGES"),
    ("tour.py", "ORDER"): (DECIDE, "the languages of the cross-app tour of real entries"),
    ("book_list.py", "LANGUAGES"): (DECIDE, "the languages whose books are read for words the dictionary lacks"),
    ("book_list.py", "JOINTS"): (DECIDE, "how a book's word is cut at an apostrophe or hyphen"),
    ("book_list.py", "INFINITIVE"): (DECIDE, "how a verb's own headword ends, to tell it from a form with a pronoun on it"),
    ("list-book-words", "LANGUAGES"): (DECIDE, "the same list for the server's nightly run"),
}
# Other repositories: (checkout beside this one, path in it, stage, what must be there, what is looked for).
ELSEWHERE = (
    ("almonium-lexicon", "src/main/java/com/almonium/lexicon/model/enums/LanguageVariety.java", MUST,
     "the dictionary service's LanguageVariety: released first, or publication is refused", "{variety}"),
    ("almonium-lexicon", "src/main/resources/lexicon/pronunciation-guide.json", MUST,
     "the dictionary service's copy of PRONUNCIATION_GUIDE (published_schema.py writes it)", '"{lang}"'),
    ("almonium-be", "src/main/java/com/almonium/analyzer/translator/model/enums/LanguageVariety.java", MUST,
     "the backend's LanguageVariety", "{variety}"),
    ("almonium-be", "src/main/resources/tts-voices.json", MUST, "the backend's voice for the variety", "{variety}"),
    ("almonium-infra", "ansible/playbook-setup-lexicon-workspace.yaml", MUST,
     "lexicon_languages: the server builds the Wiktionary index a writer's gate needs (pushing it runs the full workspace setup)", r"lexicon_languages:.*\b{lang}\b"),
)
LANGUAGE = re.compile(r"[a-z]{2}(?:-[A-Z]{2})?$")


def _language(key):
    """The language a key of a table names: "sv", "sv-SE", ("sv", "v4.29"); None for any other key."""
    if isinstance(key, ast.Tuple) and key.elts:
        key = key.elts[0]
    if isinstance(key, ast.Constant) and isinstance(key.value, str) and LANGUAGE.match(key.value):
        return key.value[:2]
    return None


def tables(known):
    """{(file, table): the languages it names} for every list, set or dict a file of the lexicon defines that names
    two or more of the known languages, with the lines a file adds to it further down (TABLE[key] = ...,
    TABLE.update({...}), TABLE |= {...}). Read from the source, so nothing is imported or run."""
    found = {}
    for path in FILES:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        own = {}
        for node in tree.body:
            name, keys = None, []
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                if isinstance(target, ast.Name) and isinstance(node.value, (ast.Dict, ast.Set, ast.Tuple, ast.List)):
                    name, keys = target.id, node.value.keys if isinstance(node.value, ast.Dict) else node.value.elts
                    own[name] = set()  # defined here: what follows may add to it
                elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
                    name, keys = target.value.id, [target.slice]
            elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name) and isinstance(node.value, (ast.Dict, ast.Set)):
                name, keys = node.target.id, node.value.keys if isinstance(node.value, ast.Dict) else node.value.elts
            elif (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Attribute)
                  and node.value.func.attr == "update" and isinstance(node.value.func.value, ast.Name) and node.value.args
                  and isinstance(node.value.args[0], ast.Dict)):
                name, keys = node.value.func.value.id, node.value.args[0].keys
            if name in own:
                own[name] |= {lang for lang in map(_language, keys) if lang in known}
        found.update({(path.name, name): named for name, named in own.items() if len(named) >= 2})
    return found


def written():
    """(the written languages, every language the prompt knows, {language: its varieties}), read from prompting.py."""
    sys.path.insert(0, str(HERE))
    import prompting
    return list(prompting.TARGET_LANGUAGES), set(prompting.LANG_NAME), dict(prompting.VARIETIES), prompting


def files_of(lang, varieties, prompting):
    """The parts that are files: (stage, what, whether it is there)."""
    out = []
    for variety in varieties.get(lang) or [f"{lang}-??"]:
        has_text = any(key == lang or (isinstance(key, tuple) and key[0] == lang) for key in prompting.PRONUNCIATION_V4)
        out.append((MUST, f"inventories/{variety}.json: the closed list of sound symbols of {variety}" + (" (or its text in PRONUNCIATION_V4)" if not has_text else ""),
                    (HERE / "inventories" / f"{variety}.json").is_file() or has_text))
    out.append((MUST, f"headwords/*-{lang}.json: a word list for the writers (core_list.py --langs {lang} --healthy)", any((HERE / "headwords").glob(f"*-{lang}.json"))))
    out.append((AFTER, f"gold/{lang}.json: five reviewed example entries, shown to the writers from the version GOLD_SINCE names", (HERE / "gold" / f"{lang}.json").is_file()))
    index = HERE / "wiktionary"
    out.append((MUST, f"wiktionary/{lang}.tsv on this machine: the index of real words (lemma_index.py --langs {lang}); the server builds its own",
                (index / f"{lang}.tsv").is_file()))
    out.append((FIRST, f"wiktionary/{lang}.facts.tsv on this machine: what Wiktionary states of gender, plural and sounds, for witness.py", (index / f"{lang}.facts.tsv").is_file()))
    out.append((AFTER, f"wiktionary/{lang}.<source>.facts.tsv: a second source beside the English Wiktionary (open_sources.py)", any(index.glob(f"{lang}.*.facts.tsv"))))
    return out


def elsewhere(lang, varieties):
    """The parts in other repositories: (stage, what, True, False, or None when no checkout stands beside this one)."""
    out = []
    for repo, path, stage, what, wanted in ELSEWHERE:
        file = ROOT.parent / repo / path
        if not file.is_file():
            out.append((stage, f"{repo}: {what}", None))
            continue
        text = file.read_text(encoding="utf-8")
        needles = [wanted.format(variety=re.escape(v), lang=lang) for v in (varieties.get(lang) or [f"{lang}-"])] if "{variety}" in wanted else [wanted.format(lang=lang)]
        out.append((stage, f"{repo}: {what}", all(re.search(needle, text) or re.search(needle.replace("\\-", "_").upper(), text) for needle in needles)))
    return out


def report(lang):
    """Every part for one language: [(stage, where, what, state)], state "has", "none" or "not checked"."""
    targets, known, varieties, prompting = written()
    found = tables(known | {lang})
    rows = []
    for (file, table), (stage, what) in PARTS.items():
        if stage != CLOSED:
            rows.append((stage, f"{file} {table}", what, "has" if lang in found.get((file, table), ()) else "none"))
    for stage, what, there in files_of(lang, varieties, prompting):
        rows.append((stage, "file", what, "has" if there else "none"))
    for stage, what, there in elsewhere(lang, varieties):
        rows.append((stage, "other repository", what, "not checked" if there is None else "has" if there else "none"))
    return rows


def owed(lang):
    """What a language still lacks, by stage: the DECIDE parts are never owed."""
    return {stage: [(where, what) for s, where, what, state in report(lang) if s == stage and state == "none"] for stage in (MUST, FIRST, AFTER)}


def unregistered():
    """The tables that name languages and are not in PARTS, and the lines of PARTS no table stands behind."""
    _, known, _, _ = written()
    found = set(tables(known))
    return sorted(found - set(PARTS)), sorted(set(PARTS) - found)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("lang", nargs="?", help="a language code; without one, every written language in a line")
    ap.add_argument("--tables", action="store_true", help="every per-language table and the languages it names")
    ap.add_argument("--json", action="store_true", help="the report as JSON")
    a = ap.parse_args()
    targets, known, varieties, _ = written()
    if a.tables:
        for (file, table), named in sorted(tables(known).items()):
            stage = PARTS.get((file, table), ("NOT IN PARTS", ""))[0]
            print(f"{stage:8} {file:20} {table:22} {' '.join(lang for lang in [*targets, *sorted(known - set(targets))] if lang in named)}")
        return 0
    if not a.lang:
        for lang in targets:
            lacks = owed(lang)
            print(f"{lang}: " + ("; ".join(f"{len(rows)} {stage}" for stage, rows in lacks.items() if rows) or "has every part") +
                  "".join(f"\n    {stage:5} {what.partition(':')[0] if where in ('file', 'other repository') else where}"
                          for stage, rows in lacks.items() for where, what in rows))
        return 1 if any(owed(lang)[MUST] for lang in targets) else 0
    rows = report(a.lang)
    if a.json:
        print(json.dumps([dict(zip(("stage", "where", "what", "state"), row)) for row in rows], ensure_ascii=False, indent=1))
        return 0
    print(f"{a.lang}: {'a written language' if a.lang in targets else 'not a written language yet (not in prompting.TARGET_LANGUAGES)'}")
    titles = {MUST: "MUST: a writer or a publication stops without it", FIRST: "FIRST: owed before the first long run",
              AFTER: "AFTER: owed once a few hundred entries are written", DECIDE: "DECIDE: only where the language needs it; none is no fault"}
    for stage in STAGES:
        print(f"\n{titles[stage]}")
        for _, where, what, state in sorted((row for row in rows if row[0] == stage), key=lambda row: (row[3] == "has", row[1])):
            print(f"  {state:11} {where:34} {what}")
    lacks = owed(a.lang)
    print("\n" + ("; ".join(f"{len(found)} {stage} missing" for stage, found in lacks.items() if found) or "nothing owed"))
    return 1 if lacks[MUST] else 0


if __name__ == "__main__":
    sys.exit(main())
