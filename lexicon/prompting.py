"""The writer prompt, shared by every runner: a fixed system block per language (rules, inventory,
schema example) so provider caches can serve it, and a one-line user message with the headword.

Prompts v4 and v4.1 (schema 4) write the core of an entry only: lexemes, spellings, pronunciation, grammar and
the forms a learner must be told, senses with definition, example, frames, level, labels, regions and
antonyms, and typed relations. Glosses and review cues are left to later passes that run per sense,
and the regular forms come from Wiktionary's tables. A v4 entry is written beside the older ones, in
writer directories named with WRITER_SUFFIX, so a v3 entry never blocks or mixes with it.

The directory is named after the shape (schema 4 is "-v4"), not after the prompt: v4.1 and every later
prompt of the same shape write into the same directories, so a word written under v4 is never bought
again because the prompt's wording moved. What an entry was written with is in its meta: the prompt
version and prompt_sha, the hash of the exact system prompt. A prompt change is applied to written
entries by selecting the ones it concerns, never by starting a new directory."""
import hashlib
import json
import os
import time
from pathlib import Path

HERE = Path("lexicon")
# Which shape each prompt writes. Three shapes exist, and their numbers are the schema versions:
#   2  the first dictionary (prompts v1 to v3): glosses and review cues inside every sense, one register label
#   3  October 2026 (v4oct, v5, v6): schema 2 plus regions by country or UN area with an extent, domains,
#      pronunciation notes and, from v5, the Wiktionary senses each sense was written from ("from")
#   4  November 2026 (v4, v4.1, v4.2, v4.3): the core only, without glosses and cues; labels on separate axes,
#      frames, spellings by variety, multiword and contraction lexemes, typed relations. v4.2 adds October's
#      rules for a headword that is also an inflected form, its regions (a country or UN area with an
#      extent) and pronunciation notes, the parts of a compound, and the politeness label. From v4.3 a
#      language its own reviewed example entries (gold/<lang>.json) and states five rules a reviewer of
#      another model family found the entries bending
# Entries written between 11 and 17 November 2026 call shape 4 "schema 3" in their meta, because the two
# lines were numbered apart; schema_of_meta() reads them right. The file prompts/entry_writer/v4.md is
# November's; October's prompt of that name is v4oct.md.
SCHEMA_OF = {"v1": "2", "v2": "2", "v3": "2", "v4oct": "3", "v5": "3", "v6": "3", "v4": "4", "v4.1": "4", "v4.2": "4", "v4.3": "4", "v4.4": "4", "v4.5": "4", "v4.6": "4", "v4.7": "4", "v4.8": "4", "v4.9": "4", "v4.10": "4", "v4.10e": "4", "v4.11": "4", "v4.11e": "4", "v4.12": "4", "v4.13": "4", "v4.14": "4", "v4.15": "4", "v4.16": "4", "v4.17": "4", "v4.18": "4", "v4.19": "4", "v4.20": "4", "v4.21": "4", "v4.22": "4", "v4.23": "4", "v4.24": "4", "v4.25": "4", "v4.26": "4", "v4.27": "4", "v4.28": "4", "v4.29": "4", "v4.30": "4", "v4.31": "4", "v4.32": "4", "v4.33": "4", "v4.34": "4", "v4.35": "4", "v4.36": "4"}
# LEXICON_PROMPT_VERSION=v3 writes the old shape (with glosses and cues) into the old directories
PROMPT_VERSION = os.environ.get("LEXICON_PROMPT_VERSION", "v4.36")
SCHEMA_VERSION = SCHEMA_OF[PROMPT_VERSION]
# what the writers write; LEXICON_OUT puts an experiment in a folder the data sync does not share
OUT = Path(os.environ.get("LEXICON_OUT") or HERE / "out")
SCHEMA_PATH = HERE / ("entry.schema.v4.json" if SCHEMA_VERSION == "4" else "entry.schema.json")
WRITER_SUFFIX = "-v4" if SCHEMA_VERSION == "4" else ""
# What ingest writes into an entry's file and no writer returns (ingest_v4.identified): the identifier of a lexeme
# and of a sense, the number that tells homographs apart, and the identifiers an earlier version of the entry had.
# A sense's translations stand with them: a pass of its own writes them into the file (translation_pass.py), no
# writer is asked for them, and an entry given them is not an entry written again.
SET_BY_INGEST = {"entry": ("retired_lexemes",), "lexeme": ("id", "homograph", "retired"), "sense": ("id", "translations")}


def writer_schema(schema=None):
    """The schema a writer answers to: the entry's (SCHEMA_PATH) without the keys ingest sets, so that no model is
    asked for an identifier or offered one to make up."""
    schema = json.loads(json.dumps(schema)) if schema is not None else json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    for key in SET_BY_INGEST["entry"]:
        schema.get("properties", {}).pop(key, None)
    for name in ("lexeme", "sense"):
        for key in SET_BY_INGEST[name]:
            schema.get("$defs", {}).get(name, {}).get("properties", {}).pop(key, None)
    return schema


# The normal writers, checks, ingest and automatic publication all use this list.
TARGET_LANGUAGES = ("en", "de", "fr", "es", "it", "pt", "uk", "ru", "pl", "nl", "sv", "tr")
# Trial writers must use an unmarked review folder.
PILOT_LANGUAGES = ("ja", "ko", "zh")


# A folder out/review-*/ that holds this file is written for the dictionary by a writer on another plan
# (seat_writer.py --for-dictionary): ingest, the status page, the lists and the checks read it after the
# v4 writers' own folders (dictionary_folders), and every writer leaves its words alone, so that two plans
# do not pay for the same word.
SPOKEN_FOR = "written-for-the-dictionary"
_spoken_for = {}


def require_pilot_folder(languages, folder, for_dictionary=False):
    if not set(languages) & set(PILOT_LANGUAGES):
        return
    if (for_dictionary or not folder.startswith("review-") or Path(folder).name != folder
            or (OUT / folder / SPOKEN_FOR).exists()):
        raise SystemExit("pilot languages require an unmarked review- trial folder")



def spoken_for(lang, headword, but=None):
    """Whether a folder written for the dictionary on another plan has this word; `but` is the asker's own."""
    now = time.time()
    if now - _spoken_for.get("at", 0) > 300:  # a folder marked while a writer runs is seen within five minutes
        _spoken_for.update(at=now, folders=[m.parent for m in OUT.glob(f"review-*/{SPOKEN_FOR}")])
    return any(d.name != but and (d / lang / f"{headword}.json").exists() for d in _spoken_for["folders"])

# Which writer's entry the dictionary shows when two wrote the same word (owner, 3 December 2026: keep both,
# have a preference). Both files are always kept; ingest takes the first in this order that has senses. A folder
# whose name holds the first matching key ranks there; one matching none comes after all of them.
WRITER_PREFERENCE = (
    "cc-claude-opus",  # Opus 5.5 at high effort, and its rewrites of older entries: 79 of 80 hard words
    "codex-",  # GPT Sol and Astra, under older prompts: second by the owner's choice of 3 December 2026
    "-neon-",  # Gemini 4 Neon at medium: ahead of Opus with the blind reader, on a small set
    "cc-claude-fable",  # Fable 5.2: 78 of 80
    "-carbon-",  # Gemini 4 Carbon at medium: 77 of 80
    "mend-",  # an older entry patched, not written afresh
)


def writer_rank(folder_name):
    return next((i for i, key in enumerate(WRITER_PREFERENCE) if key in folder_name), len(WRITER_PREFERENCE))


def dictionary_folders(lang, out=None):
    """Every folder whose entries are the dictionary's in this language, the preferred writer first
    (WRITER_PREFERENCE): the v4 writers' own and those a writer on another plan wrote for it
    (seat_writer.py --for-dictionary)."""
    out = out or OUT
    marked = [m.parent / lang for m in out.glob(f"review-*/{SPOKEN_FOR}") if (m.parent / lang).is_dir()]
    return sorted([*out.glob(f"*-v4/{lang}"), *marked], key=lambda d: (writer_rank(d.parent.name), d.parent.name))


def already_written(lang, headword):
    """Whether any writer has this word for the dictionary: an entry in a folder of the current shape, or a
    word a writer on another plan has marked. Asked again just before each call, since a run lasts hours."""
    return (any((d / f"{headword}.json").exists() for d in OUT.glob(f"*{WRITER_SUFFIX}/{lang}"))
            or spoken_for(lang, headword))


def schema_of_meta(meta):
    """The shape an entry's meta names, with November's first week read as schema 4."""
    version = str(meta.get("schema_version") or "")
    return "4" if version == "3" and str(meta.get("prompt_version") or "").startswith("v4") else version


LANG_NAME = {"en": "English", "de": "German", "uk": "Ukrainian", "fr": "French", "es": "Spanish", "it": "Italian", "pt": "Portuguese", "ru": "Russian", "ja": "Japanese", "nl": "Dutch", "pl": "Polish", "sv": "Swedish", "tr": "Turkish", "ko": "Korean", "zh": "Chinese (Standard Mandarin)"}
VARIETIES = {"en": ["en-US", "en-GB"], "de": ["de-DE"], "uk": ["uk-UA"], "ru": ["ru-RU"], "nl": ["nl-NL", "nl-BE"], "pl": ["pl-PL"], "sv": ["sv-SE"], "tr": ["tr-TR"], "ko": ["ko-KR"], "zh": ["zh-CN", "zh-TW"], "ja": ["ja-JP"], "fr": ["fr-FR"], "es": ["es-ES", "es-MX"],
             "it": ["it-IT"], "pt": ["pt-BR", "pt-PT"]}
# What tells a learner how a word of the language is said, for a learner who knows its letters and reading rules:
#   transcription  the spelling does not say it (though, tough, through), so the transcription is what is shown
#   stress         the spelling says all but where the stress falls, so the word is shown with its stress marked (рука́,
#                  àncora): the "reading" STRESS_V4 asks for
#   spelling       the spelling says it for nearly every word (Spanish, Polish)
#   reading        the word is written in a script that does not say its sound, and is read in another (kana, pinyin)
# It says what is shown, not what is kept. The dictionary service: published_schema.py writes the table beside the
# schema, and every answer names its language's value. The apps: they lead with what the value names and keep the
# transcription one tap away. A transcription is kept whatever the value: the voices are driven by it (a Ukrainian
# word with "и" is sent to the engine as IPA, the fallback voices of Ukrainian and Italian take IPA: the backend's
# docs/TTS_IPA_FINDINGS.md), and a form's clip hangs on its transcription in the dictionary. For half a day (v4.34)
# the writers of a "stress" language were told to give a form no ipa and ingest took it off the written forms; v4.35
# undid both, and the transcriptions were put back from the data repository's history. The values are mine, read blind by two models on 27 December 2026 (GPT-6.2 and Opus 5.6): the three
# of us agreed on nine languages; Korean is theirs against mine; French, German, Dutch and Turkish were two to one;
# German and Dutch could only be "transcription" in any case, since their entries carry no stressed spelling.
PRONUNCIATION_GUIDE = {"en": "transcription", "de": "transcription", "fr": "transcription", "pt": "transcription", "nl": "transcription",
                       "sv": "transcription", "uk": "stress", "ru": "stress", "it": "stress", "es": "spelling", "pl": "spelling",
                       "tr": "spelling", "ko": "spelling", "ja": "reading", "zh": "reading"}
# A region is the language with a country (es-EC) or one of these UN M.49 areas, so that a word can be Canarian
# or Andean without the product offering that accent. The backend's EntrySchema holds the same list.
UN_REGIONS = {"419": "Latin America", "029": "the Caribbean", "005": "South America", "013": "Central America",
              "021": "Northern America", "150": "Europe", "002": "Africa", "142": "Asia", "009": "Oceania"}
DOMAINS = json.loads((Path(__file__).parent / "entry.schema.json").read_text())["$defs"]["sense"]["properties"]["domain"]["enum"]
GLOSS = {"en": "uk, de, pl", "de": "en, uk, pl", "uk": "en, de, pl", "fr": "en, uk, de", "es": "en, uk, de",
         "it": "en, uk, de", "pt": "en, uk, de"}
# What the writer lists under "forms". English, German and Ukrainian give the whole paradigm, as the
# v1 prompt did. The Romance languages give the principal parts only: a full verb paradigm is fifty
# forms that follow from the conjugation class by rule, so listing them would cost tokens and invite
# slips where a table does the job.
ROMANCE_FORMS = ("The principal parts, not the whole paradigm: nouns give singular and plural with gender in grammar; "
                 "adjectives give masculine and feminine, singular and plural; verbs give the infinitive, the present "
                 "indicative 1sg 2sg 3sg 1pl 2pl 3pl, the past participle and the {past} 1sg, with the conjugation "
                 "class and whether it is irregular in grammar. Clitic and compound forms are not listed.")
FORMS_RULE = {
    "en": "The complete paradigm for the language: verbs give base, 3sg present, past, past participle, present participle; nouns give singular and plural.",
    "de": "The complete paradigm for the language: nouns give nominative singular and plural with gender in grammar; verbs give infinitive, 3sg present, 3sg preterite, past participle.",
    "uk": "The complete paradigm for the language: nouns give all seven cases singular and plural; verbs give infinitive, present or future 1sg 2sg 3sg 1pl 2pl 3pl, past masculine feminine neuter plural, and the aspect pair in grammar.",
    "fr": ROMANCE_FORMS.format(past="passé composé (auxiliary and participle) and the imparfait"),
    "es": ROMANCE_FORMS.format(past="pretérito indefinido"),
    "it": ROMANCE_FORMS.format(past="passato prossimo (auxiliary and participle)"),
    "pt": ROMANCE_FORMS.format(past="pretérito perfeito"),
}

SCHEMA_EXAMPLE = json.dumps({
    "language": "en", "headword": "lead",
    "lexemes": [{
        "lemma": "lead", "pos": "VERB", "kind": "word", "grammar": {"irregular": True},
        "forms": [{"form": "lead", "features": {"VerbForm": "Inf"}},
                  {"form": "leads", "features": {"Tense": "Pres", "Person": 3, "Number": "Sing"}},
                  {"form": "led", "features": {"Tense": "Past"}, "ipa": {"en-US": "/ˈlɛd/", "en-GB": "/ˈlɛd/"}}],
        "pronunciations": [{"variety": "en-US", "ipa": "/ˈliːd/"}, {"variety": "en-GB", "ipa": "/ˈliːd/"}],
        "senses": [{
            "definition": "to show someone the way by going in front of them",
            "grammar": {"valency": "Tr"}, "register": "neutral", "cefr": "A2",
            "glosses": {"uk": "вести", "de": "führen", "pl": "prowadzić"},
            "example": "She led us through the dark corridor to the exit.",
            "cues": [{"kind": "wording", "text": "to go first so that others can follow you"},
                     {"kind": "cloze", "text": "She ___ us through the dark corridor to the exit."}]}],
        "relations": [{"type": "family", "lemma": "leader", "pos": "NOUN"},
                      {"type": "confusable", "lemma": "lead", "pos": "NOUN", "why": "same spelling, different vowel"}]
    }]}, ensure_ascii=False, indent=1)


NAME_LISTS = ("names", "booknames")


def list_path(root, word_list, lang):
    """Keep names outside the glob the ordinary vocabulary queues and ingest use for frequencies."""
    folder = root / "headwords"
    if word_list in NAME_LISTS:
        folder = folder / "names"
    return folder / (f"{word_list}-{lang}.json" if word_list else f"{lang}.json")


def list_rows(root, word_list, lang, for_dictionary):
    rows = json.loads(list_path(root, word_list, lang).read_text(encoding="utf-8"))
    if word_list in NAME_LISTS and for_dictionary:
        # A writer may already have written Matusalém under the lowercase input matusalém.
        written = {p.stem.lower() for d in dictionary_folders(lang) for p in d.glob("*.json")
                   if not p.name.endswith(".meta.json")}
        rows = [row for row in rows if row["headword"].lower() not in written]
    return rows


def list_prompt(lang, word_list):
    """Only the two lists of names ask for proper-noun uses and allow the name in examples."""
    system = system_prompt(lang)
    if word_list not in NAME_LISTS:
        return system
    rules = (HERE / "prompts/proper_names.md").read_text(encoding="utf-8").strip()
    return system.replace("no proper names,", "no unrelated proper names,") + "\n\n" + rules.format(language_name=LANG_NAME[lang])


def prompt_sha(lang, version=None):
    """Twelve hex digits of the exact system prompt a language is written with; kept in each entry's meta."""
    return hashlib.sha256(system_prompt(lang, version).encode("utf-8")).hexdigest()[:12]


def system_prompt(lang, version=None):
    version = version or PROMPT_VERSION
    if SCHEMA_OF[version] == "4":
        return system_prompt_v4(lang, version)
    inv = []
    for v in VARIETIES[lang]:
        d = json.loads((HERE / "inventories" / f"{v}.json").read_text())
        inv.append(f"{v}: consonants {' '.join(d['consonants'])}; vowels {' '.join(d['vowels'])}; marks {' '.join(d['diacritics'])}. {d['conventions']}")
    tpl = (HERE / "prompts" / "entry_writer" / f"{version}.md").read_text()
    return (tpl.replace("{language_name}", LANG_NAME[lang]).replace("{gloss_languages}", GLOSS[lang]).replace("{forms_rule}", FORMS_RULE[lang])
            .replace("{inventory}", "\n".join(inv)).replace("{schema_example}", SCHEMA_EXAMPLE)
            .replace("{varieties}", ", ".join(VARIETIES[lang])).replace("{un_regions}", ", ".join(f"{lang}-{code} {name}" for code, name in UN_REGIONS.items()))
            .replace("{domains}", ", ".join(DOMAINS)))


REMINDER = ('Every sense you write carries "from": the ids of the evidence senses it covers. '
            "Write IPA in the house symbols only, whatever notation the evidence uses.")


def user_prompt(lang, row, evidence=None, remind=False, covered=()):
    """The request for one headword. evidence is Wiktionary's record rendered by wiktionary.render (the
    evidence prompts v5 and v6); covered lists (lemma, pos) of written lexemes that already have this
    spelling (lemma_gate.covered), so that a schema-4 writer does not write them a second time."""
    text = f"Language: {lang}\nHeadword: {row['headword']}\nZipf frequency: {row['zipf']}"
    if covered and SCHEMA_VERSION == "4":
        text += "\nCovered: " + "; ".join(f"{lemma} ({pos})" for lemma, pos in covered)
    if evidence is None:
        return text
    return f"{text}\n\nEvidence (Wiktionary):\n{evidence}" + (f"\n\n{REMINDER}" if remind else "")




# ---------------------------------------------------------------------------------------------- prompt v4

# The varieties a spelling, form or sense may be tagged with: the backend's LanguageVariety for the language.
REGIONS = {"en": ["en-US", "en-GB", "en-AU", "en-IN"], "de": ["de-DE", "de-AT", "de-CH"], "fr": ["fr-FR", "fr-CA", "fr-BE", "fr-CH"],
           "es": ["es-ES", "es-MX", "es-AR", "es-CO"], "it": ["it-IT"], "pt": ["pt-BR", "pt-PT"], "uk": ["uk-UA"], "ru": ["ru-RU"], "nl": ["nl-NL", "nl-BE"], "pl": ["pl-PL"], "sv": ["sv-SE"], "tr": ["tr-TR"], "ko": ["ko-KR"], "zh": ["zh-CN", "zh-TW"], "ja": ["ja-JP"]}

ORTHOGRAPHY_V4 = {
    "en": "",
    "de": "German spelling was reformed in 1996: daß, muß and Schiffahrt are pre-reform spellings of dass, muss and Schifffahrt. "
          "Swiss German writes ss for ß (Strasse, de-CH). ",
    "fr": "Since the 1990 rectifications some words have two accepted spellings (événement and évènement, nénuphar and nénufar): "
          "give both, the traditional one first. ",
    "es": "The 2010 orthography dropped some accents (solo, este, guion): sólo as an adverb, guión and fué are pre-reform spellings. ",
    # from v4.4: sólo and éste are still allowed, and fué went in 1959, not 2010
    ("es", "v4.4"): "The 2010 orthography writes guion, truhan and fie without an accent: guión is a pre-reform spelling, and so are fué, "
                    "dió and vió, which lost theirs in 1959. Solo as an adverb and the demonstratives este, ese and aquel are written "
                    "without an accent, but sólo and éste are still allowed where the writer sees an ambiguity: list them as spellings, "
                    "not as pre-reform. ",
    "it": "",
    "pt": "The 1990 Orthographic Agreement removed silent consonants and some accents: acção, óptimo, idéia, vôo and freqüente are "
          "pre-reform spellings. Where Brazil and Portugal still write a word differently (econômico pt-BR and económico pt-PT; "
          "fato pt-BR and facto pt-PT for \"fact\"), give both spellings with their varieties. ",
    "uk": "Ukrainian spelling was revised in 2019 (проєкт, not проект) and in 1990, when ґ came back after Soviet spelling had replaced "
          "it with г: проект and ганок (for ґанок) are pre-reform spellings. ",
    "ru": "Most Russian print writes ё as е. Write the lemma with ё where the word has it (ёлка, ребёнок, ещё) and list the spelling "
          "with е beside it, without varieties; the headword may arrive in either. The spelling of before 1918 (міръ, хлѣбъ) is turned "
          "into today's by a rule and is not listed. ",
    "sv": "Swedish spelling was reformed in 1906: hvad, af, godt and rödt are pre-reform spellings of vad, av, gott and rött. A loanword "
          "that is written in two ways today (mejl and mail, tejp and tape, sajt and site) gives both spellings, the one Svenska "
          "Akademiens ordlista heads the word under first. ",
    "tr": "Turkish dictionaries write a circumflex where it tells two words apart or shows a long vowel or a soft consonant (kâr beside "
          "kar, hâlâ beside hala, âdet beside adet, kâğıt, rüzgâr), and much print leaves it out. Write the lemma as the dictionary of "
          "the Türk Dil Kurumu writes it and list the spelling without the circumflex beside it, without varieties, unless that "
          "spelling is another word (kar, hala, adet); the headword may arrive in either. A word written in the Arabic script before "
          "1928 is not given in it. ",
    "ja": "Write the lemma as Japanese dictionaries head it: in kanji with its okurigana where the word is normally written so (食べる, "
          "高い), in kana where it normally is (する, これ, テレビ). The headword may arrive in kana or in kanji. List another way of "
          "writing the word as a spelling only when print uses it too, each with its \"script\": Jpan for kanji with or without kana, "
          "Hira, Kana (綺麗 Jpan and きれい Hira; コンピューター and コンピュータ, both Kana). A character of before the 1946 reform "
          "(國 for 国) is a spelling with \"pre_reform\": true. ",
}

STRESS_V4 = {
    "sv": "Swedish has two word accents, which neither the spelling nor the transcription shows, so the pronunciation of a word of two "
          "or more syllables also carries \"accent\", as Svensk ordbok marks it: 2 for the grave accent (flicka, gata, tala, komma, "
          "tomten the gnome, anden the spirit, and nearly every compound: sjukhus) and 1 for the acute accent (boken, vatten, fönster, "
          "cykel, tomten the plot, anden the duck, and a word stressed after its first syllable: betala, banan, student). A word of "
          "one syllable has none. Leave it out when you are not sure.\n",
    "uk": "Ukrainian does not write stress, so each pronunciation also carries a reading: the word with an acute accent after its "
          "stressed vowel (рука́, за́мок, замо́к). A word of one syllable has no mark.\n",
    "ru": "Russian does not write stress, so each pronunciation also carries a reading: the word with an acute accent after its "
          "stressed vowel (рука́, за́мок, замо́к). The letter ё is always stressed and takes no accent (ёлка, ребёнок). A word of one "
          "syllable has no mark.\n",
    "it": "Italian does not write stress inside a word, so each pronunciation also carries a reading: the word with an accent on its "
          "stressed vowel as Italian dictionaries print it, grave or acute on e and o for an open or a close vowel (àncora, ancóra, "
          "pèsca, pésca, telèfono). A word of one syllable has no mark.\n",
}

EXTRA_GRAMMAR_V4 = {
    "fr": " h_aspire (true for a word whose initial h blocks elision and liaison: le héros, les héros),",
    # from v4.12: the same fact for every word whose first sound does not decide it, not for h alone. Until then "le
    # ouistiti", "le yaourt" and "le onze" could be said only in the note, which no program reads.
    ("fr", "v4.12"): " initial (how the word before treats the start of this word. Give it for every word that begins with h, "
                     "for every word whose first sound is /j/, /w/ or /ɥ/, and for a word that begins with a vowel and is treated "
                     "as a consonant: Vowel when the word before elides and links (l'homme, l'habitude, l'oiseau, l'huile, l'iode), "
                     "Cons when it does neither (le héros, la hache, le ouistiti, le yaourt, le whisky, le onze, le oui), Both when "
                     "speakers do either (l'hyène or la hyène, l'ouate or la ouate). Do not say it in the note),",
    # from v4.13: Italian, where the article shows it. Until then "la hall takes la and una without elision" and "the h
    # is silent: l'hot dog" were said in the note or nowhere.
    ("it", "v4.13"): " initial (how the word before treats the start of this word. Give it for every word that begins with h, "
                     "for every word whose first sound is /w/, for a word whose first sound is /j/ and that is not written with "
                     "i, j or y, and for a word in sw-: Vowel when the article elides (l'uomo, l'uovo, l'hotel, l'hobby, "
                     "l'Unicode), Cons when it is il, un, i (il whisky, il web, il weekend, la webcam), Impure when it is lo, uno, "
                     "gli, or la, una without elision (lo swing, lo swahili, la hostess, la hall, la holding), Both when "
                     "speakers elide or do not (l'haiku or lo haiku, l'username or lo username). Do not say it in the note),",
}

FORMS_V4 = {
    "nl": "Give the noun plural, and the singular past tense and past participle of a strong or irregular verb. Keep a separable verb under its joined infinitive and show how its particle separates.",
    "pl": "Give noun gender and informative case forms. For verbs give aspect and an attested aspect partner as a relation. Include irregular finite forms with their person and number.",
    "sv": "Nouns: the definite singular, the indefinite plural and the definite plural, each with its Number and with Definite=Def or "
          "Definite=Ind (bil: bilen, bilar, bilarna; hus: huset, hus, husen; äpple: äpplet, äpplen, äpplena; lärare: läraren, lärare, "
          "lärarna), with gender in grammar; a noun with no plural gives the definite singular alone, and no declension number is "
          "given. Verbs: the present with Tense=Pres, the preterite with Tense=Past, the supine with VerbForm=Sup and the imperative with "
          "Mood=Imp, each with that one feature and no other (tala: talar, talade, talat, tala; köpa: köper, köpte, köpt, köp; bo: "
          "bor, bodde, bott, bo; skriva: skriver, skrev, skrivit, skriv), and the past participle in its en form where the verb has "
          "one, with VerbForm=Part and Tense=Past (skriven, köpt; its ett form and its form in -a follow by rule), with conjugation "
          "in grammar: 1 (-ar, -ade, -at), 2 (-er, "
          "-de or -te, -t), 3 (-r, -dde, -tt) or strong, and irregular true for a verb that follows none of them (vara, ha, veta, "
          "kunna). A verb in -s gives the same forms (hoppas: hoppas, hoppades, hoppats). Adjectives: the ett form with Gender=Neut alone, and the form in -a twice, once with Number=Plur and once with "
          "Definite=Def, since it is both (stor: stort, stora, stora; ny: nytt, nya, nya; liten: litet, små with Number=Plur, lilla "
          "with Definite=Def), and the comparative and superlative where they are not made with -are and -ast (stor: större, störst; "
          "gammal: äldre, äldst; bra: bättre, bäst). The form in -e said of a man (store, gamle) and the definite superlative "
          "(största) follow by rule and are not listed. An adjective that never changes (bra, extra, gratis) has invariable true and "
          "lists no ett form or plural. Pronouns and determiners: every form (den: det, de, dem, dess; min: mitt, mina).",
    "tr": "Nouns: the accusative, with Case=Acc, wherever the stem changes before an ending that begins with a vowel, or the ending "
          "does not take the vowel harmony would give it: a final p, ç, t or k that softens (kitap: kitabı; ağaç: ağacı; kâğıt: "
          "kâğıdı; çocuk: çocuğu; renk: rengi), a vowel that drops (burun: burnu; oğul: oğlu; şehir: şehri), a consonant that doubles "
          "(hak: hakkı; his: hissi), a front vowel after a back one (saat: saati; harf: harfi; rol: rolü; kalp: kalbi), a vowel said "
          "long before the ending (zaman: zamanı; hayat: hayatı; cevap: cevabı), and su: suyu. Give it too for a noun of one syllable "
          "in p, ç, t or k that keeps its consonant (top: topu; at: atı; saç: saçı; ok: oku), so that a learner sees that it does. A "
          "noun whose accusative follows from its spelling by rule lists none. Verbs: always the aorist third person singular, with "
          "Tense=Pres, Aspect=Hab, Person=3 and Number=Sing, since the infinitive does not give its vowel (gelmek: gelir; yapmak: "
          "yapar; almak: alır; görmek: görür; istemek: ister), and the present in -iyor third person singular, with Tense=Pres and "
          "Aspect=Prog, where the stem changes in it (gitmek: gider, gidiyor; etmek: eder, ediyor; demek: der, diyor; yemek: yer, "
          "yiyor). Pronouns: every case form that is not built by rule, each with its Case (ben: beni, bana, benim, bende, benden; o: "
          "onu, ona, onun, onda, ondan; bu: bunu, buna, bunun; ne: neyi, neye, neyin). Adjectives, adverbs and postpositions list no "
          "forms. The plural, the possessive forms, the other cases and the other tenses follow by rule and are never listed.",
    "ko": "Head verbs and adjectives under the dictionary form ending in 다. Give the polite informal form when a stem changes irregularly. Keep speech levels distinct from tense.",
    "zh": "Mandarin words do not conjugate or decline. Record a common classifier for a noun when known. Write simplified and traditional variants as spellings with Hans and Hant script tags.",
    "en": "Verbs: the past tense and the past participle when irregular. Nouns: the plural when irregular (mouse, mice; sheep, sheep). "
          "Adjectives and adverbs: the comparative and superlative when irregular (good, better, best). A form spelled differently in "
          "different varieties is listed in each spelling with its varieties (travelled en-GB, traveled en-US).",
    "de": "Nouns: the genitive singular and the nominative plural, with gender and plural_class in grammar. Verbs: the third person "
          "singular present when its vowel changes (fährt), the third person singular preterite and the past participle, with "
          "auxiliary in grammar; a separable verb's forms are written as a sentence shows them (fängt an, fing an, angefangen). "
          "Adjectives: the comparative and superlative when they take an umlaut or are irregular (alt, älter, am ältesten).",
    "fr": "Nouns: the plural when irregular (œil, yeux; travail, travaux). Adjectives: the feminine singular and the plurals when "
          "irregular (beau, belle, beaux, and bel before a vowel). Verbs: nothing beyond grammar for a regular verb of the first or "
          "second group; for any other verb the present indicative 1sg, 3sg, 1pl and 3pl, the past participle, the passé simple 3sg, "
          "the future 1sg and the present subjunctive 1sg, with auxiliary in grammar.",
    "es": "Nouns: the plural when irregular (régimen, regímenes; carácter, caracteres). Adjectives: the feminine and plural when "
          "irregular. Verbs: nothing beyond grammar for a regular verb; for an irregular or stem-changing verb the present indicative "
          "1sg, 2sg, 3sg, 1pl and 3pl, the pretérito indefinido 1sg and 3sg, the future 1sg, the present subjunctive 1sg, the past "
          "participle and the gerund.",
    "it": "Nouns: the plural when irregular, including a plural that changes gender (il braccio, le braccia; l'uovo, le uova). "
          "Adjectives: the forms when irregular. Verbs: nothing beyond grammar for a regular verb; for an irregular verb the present "
          "indicative 1sg, 2sg, 3sg, 1pl and 3pl, the passato remoto 1sg and 3sg, the future 1sg, the present subjunctive 1sg and "
          "the past participle, with auxiliary in grammar.",
    "pt": "Nouns: the plural when irregular (pão, pães; cidadão, cidadãos). Adjectives: the feminine and plural when irregular. "
          "Verbs: nothing beyond grammar for a regular verb; for an irregular or stem-changing verb the present indicative 1sg, 2sg, "
          "3sg, 1pl and 3pl, the pretérito perfeito 1sg and 3sg, the present subjunctive 1sg and every past participle (aceitado, aceito).",
    "uk": "Nouns: the genitive singular, the nominative plural and the genitive plural, and any other form whose stress or stem a "
          "learner would not expect from these (руці́, ру́ку). Verbs: the present or future 1sg, 2sg and 3pl, the past masculine and "
          "feminine, and the imperative 2sg. Adjectives: the comparative when irregular (добрий, кращий).",
    "ru": "Nouns: the genitive singular, the nominative plural and the genitive plural, and any other form whose stress or stem a "
          "learner would not expect from these (ру́ку, во́ду). A form that only some words have is listed with a note saying when it is "
          "used: the second locative with Case=Loc (лесу́: after в and на, в лесу́ but о ле́се), the partitive with Case=Par beside the "
          "ordinary genitive (ча́ю), a form of its own after два, три, четыре with Number=Count (часа́: два часа́ but о́коло ча́са), a "
          "genitive plural used after numbers beside the ordinary one (челове́к: пять челове́к; лет: пять лет), the short form of address "
          "with Case=Voc (пап). Verbs: the present of an imperfective or the future of a perfective (Tense=Fut) in the 1sg, 2sg and 3pl, "
          "the past masculine and feminine, the past neuter or plural when its stress could not be guessed, and the imperative 2sg. Adjectives: the short forms when the stress moves in them (мо́лод, "
          "молода́, мо́лодо) and the comparative when irregular (хороший, лучше).",
    "ja": "Verbs: nothing for a regular godan or ichidan verb, whose class gives every form; for an irregular verb or form the polite "
          "non-past (Polite=Form), the て form (VerbForm=Conv) and the plain negative (Polarity=Neg): する, 来る, 行く (行って), ある "
          "(ない), いらっしゃる (いらっしゃいます). Adjectives: nothing, except where the class does not give the form (いい: よく, "
          "よかった).",
}

# from v4.15: a regular verb's forms were nowhere, so "abitano" was shown as abitare, /a.bi.ˈta.re/, and "couvent" opened the
# convent alone. The Italian writer gives the one form the others are built from (form_sounds.italian_present), the French
# one the form that is written like another word.
FORMS_V4[("fr", "v4.15")] = FORMS_V4["fr"] + (
    " A form of a regular verb that is written like another word and said differently is listed too, with its ipa: the third "
    "person plural in -ent beside a noun or an adjective (ils couvent /ˈkuv/, le couvent /ku.ˈvɑ̃/) and the first person plural "
    "in -tions beside a noun's plural (nous portions /pɔʁ.ˈtjɔ̃/, les portions /pɔʁ.ˈsjɔ̃/).")
FORMS_V4[("it", "v4.15")] = FORMS_V4["it"].replace(
    "Verbs: nothing beyond grammar for a regular verb; for an irregular verb",
    "Verbs: for a regular verb only the present indicative 1sg, with its reading (àbito, telèfono, invìto, capìsco): where the "
    "stress falls on the stem is not given by the infinitive, and the other forms of the present are built from this one; for an "
    "irregular verb")
assert FORMS_V4[("it", "v4.15")] != FORMS_V4["it"]

FORM_SOUND_V4 = {
    "nl": "Add a form's IPA where its pronunciation is unpredictable.",
    "pl": "Show a listed form's pronunciation when the stress or stem changes unexpectedly.",
    "sv": "A listed form carries its own ipa, since vowel length and quality change between the forms of a word (god /ˈɡuːd/, gott "
          "/ˈɡɔt/; skriva /ˈskriː.va/, skrev /ˈskreːv/); it carries no accent.",
    "tr": "A listed form carries its own ipa, with its stress, which the endings move (kitabı /ci.ta.ˈbɯ/, zamanı /za.maː.ˈnɯ/, gelir "
          "/ɟe.ˈliɾ/, gidiyor /ɟi.ˈdi.joɾ/).",
    "ko": "Show the pronunciation of a listed form where sound changes obscure the stem.",
    "zh": "Use tone-marked pinyin for a reading, with notation pinyin.",
    "en": "A listed form carries its own ipa for the same varieties.",
    "de": "A listed form carries its own ipa.",
    "fr": "A listed form carries its own ipa.",
    "pt": "A listed form carries its own ipa for the same varieties.",
    "es": "Listed forms carry no ipa: it follows from the spelling.",
    "it": "A listed form of two or more syllables carries its own reading (pàrlano).",
    "uk": "Each listed form of two or more syllables carries its own reading (руки́, ру́ку).",
    "ru": "Each listed form of two or more syllables carries its own reading (руки́, ру́ку), and no ipa.",
    "ja": "Each listed form carries its own reading in hiragana with \"notation\": \"kana\", and no ipa.",
}
# v4.34: a language led by its stressed spelling (PRONUNCIATION_GUIDE) gives a form its reading and no ipa. Russian
# always said so; Ukrainian and Italian did not, and 28,881 of 63,898 Ukrainian forms and 2,564 of 21,273 Italian
# ones came with a transcription beside their reading.
FORM_SOUND_V4[("uk", "v4.34")] = FORM_SOUND_V4["uk"][:-1] + ", and no ipa."
FORM_SOUND_V4[("it", "v4.34")] = FORM_SOUND_V4["it"][:-1] + ", and no ipa."
# v4.35: that was a mistake, undone. What a learner is shown and what an entry keeps are two questions: the voices are
# driven by the transcription (see PRONUNCIATION_GUIDE). Both languages have the rule they had before v4.34.
FORM_SOUND_V4[("uk", "v4.35")] = FORM_SOUND_V4["uk"]
FORM_SOUND_V4[("it", "v4.35")] = FORM_SOUND_V4["it"]

# v4.1: a variant chosen by the neighbouring sounds is a spelling of the same lexeme, so that "у" is not bought after "в".
POSITIONAL_V4 = {
    "en": "A variant chosen by the next sound is a spelling of the same lexeme too (a and an). ",
    "fr": "A variant chosen by the next sound is a spelling of the same lexeme too (je and j', le and l', de and d', que and qu'). ",
    "es": "A variant chosen by the next sound is a spelling of the same lexeme too (y and e, o and u). ",
    "it": "A variant chosen by the next sound is a spelling of the same lexeme too (e and ed, a and ad, lo and l'). ",
    "tr": "A variant chosen by vowel harmony is a spelling of the same lexeme too (de and da; mi, mı, mu and mü): list them "
          "without varieties, the one with e or i as the lemma. ",
    "uk": "A variant chosen by the neighbouring sounds is a spelling of the same lexeme too (у and в, і and й, з, із and зі, же and ж, "
          "учитель and вчитель): list them without varieties. ",
    "ru": "A variant chosen by the neighbouring sounds is a spelling of the same lexeme too (в and во, с and со, к and ко, о, об and "
          "обо, же and ж): list them without varieties. ",
}

LANGUAGE_NOTES_V4 = {
    "de": "\nThe headword may come in lower case (fallschirm): write each lemma as German writes it (Fallschirm).\n",
    # from v4.4: with capitals not separating entries, "sterben" would otherwise bring "das Sterben" along
    ("de", "v4.4"): "\nThe headword may come in lower case (fallschirm): write each lemma as German writes it (Fallschirm). An infinitive "
                    "used as a noun (das Sterben, das Laufen) is not a lexeme unless it has a meaning the verb lacks (das Essen, food; "
                    "das Leben, life; das Schreiben, a letter).\n",
    # from v4.5: three in five pronominal senses were written with the auxiliary of the plain verb
    ("fr", "v4.5"): "\nA pronominal sense (s'expliquer, se permettre) is conjugated with être: give \"auxiliary\": \"be\" in that "
                    "sense's grammar, whatever the verb takes elsewhere.\n",
    ("it", "v4.5"): "\nA pronominal sense (lavarsi, accorgersi) is conjugated with essere: give \"auxiliary\": \"be\" in that "
                    "sense's grammar, whatever the verb takes elsewhere.\n",
    "sv": "\nA noun's gender is Com for an en word (utrum: en bil, en flicka) and Neut for an ett word (neutrum: ett hus); Masc and "
          "Fem are not used. A verb with a stressed particle (tycka om, hälsa på, komma ihåg, känna igen) is an entry of its own, "
          "kind multiword with separable true, and not a sense of the plain verb. A verb always said with sig (bete sig, skynda "
          "sig, gifta sig) has reflexive true and shows sig in its frames. A verb in -s that has no plain verb beside it, or a "
          "meaning of its own, is a lemma (hoppas, andas, finnas, trivas, lyckas, minnas, träffas, ses), with a relation "
          "reciprocal_of or passive_of to the plain verb where it has that meaning (träffas reciprocal_of träffa; finnas passive_of "
          "finna) and none where there is no such verb (hoppas); the passive in -s that every transitive verb makes (skrivas, "
          "byggas) is not a lemma. A compound lists its components, the first with its linking letter (arbetsdag: arbets and dag; "
          "kvinnoläkare: kvinno and läkare). A word or sense of the Swedish of Finland (kiva, rådda) has the region sv-FI.\n",
    "tr": "\nTurkish has no gender and no articles: give neither. A verb is headed under its infinitive in -mek or -mak. object_case "
          "says the case of a verb's object where it is not the accusative, and the case a postposition or an adjective governs: Dat "
          "(bakmak, başlamak, yardım etmek; göre, kadar, doğru, rağmen), Abl (korkmak, hoşlanmak, nefret etmek; sonra, önce, beri, "
          "dolayı), Ins for a word said with ile or -le (evlenmek, konuşmak, tanışmak), Loc (ısrar etmek); the frame shows the same "
          "with biri or bir şey in that case. A verb made from another by a voice suffix is a lemma when the dictionary of the Türk "
          "Dil Kurumu heads it and it is common or has a meaning of its own, with a relation to the verb it is made from: "
          "causative_of (yaptırmak of yapmak, öldürmek of ölmek, pişirmek of pişmek), passive_of (yapılmak, görülmek), reciprocal_of "
          "(görüşmek, anlaşmak), reflexive_of (giyinmek, yıkanmak); its valency is its own. object_case is not given for the place a verb of motion goes to or comes from "
          "(gitmek, gelmek), which a frame shows, and respelling is not used: the accusative among the forms shows what the stem "
          "does. A verb made of a noun or an adjective and "
          "etmek, olmak, yapmak or another light verb (teşekkür etmek, yardım etmek, kabul etmek, fark etmek, hasta olmak) is an "
          "entry of its own, kind multiword, and stands among the collocations of the noun; one written as one word (affetmek, "
          "kaybolmak, hissetmek) is kind word. A noun compound whose second word carries the possessive ending (yatak odası, otobüs "
          "durağı) is kind multiword, its first component fixed and its second the head. Turkish says in one word what many "
          "languages say in three, so a definition may have as few as three words and an example as few as four.\n",
    "uk": "\nWrite definitions and examples in standard Ukrainian, free of Russianisms and calques. A word or sense that Ukrainian "
          "normative dictionaries reject as a Russianism or a calque is proscribed, with the standard word in standard_alternative "
          "(являтися in the sense \"to be\": бути). A verb lists its aspect partner as a relation.\n",
    "ru": "\nA verb lists its aspect partner as a relation (делать and сделать). A verb in -ся is a lemma of its own, written under "
          "its own spelling, not a sense of the verb without it (учиться is not under учить). A word used only as a predicate "
          "(нельзя, надо, рад) has position Pred. A noun gives its declension and a verb its conjugation as Russian school grammar "
          "numbers them (declension 1 for папа and вода, 2 for стол and окно, 3 for ночь; conjugation 1 or 2). A frame shows what the word "
          "governs with the question words (искать кого/что, платить кому за что, чемпионат по чему), not one collocation filled in. "
          "Russian has no articles, so a definition may have as few as four words.\n",
    "ja": "\nDefinitions and examples are in standard Japanese: the definition in the plain style of a dictionary, the example a "
          "natural sentence in the plain or the polite style, both with kanji as a newspaper uses them. A definition is one thing "
          "said once: one predicate for a verb or an adjective, one noun phrase for a noun, a short statement of its use for a "
          "particle, never two sentences. Characters are counted with their punctuation. A verb gives its class in "
          "\"conjugation\": godan, ichidan, or irregular (する, 来る), and its valency; a transitive verb and its intransitive partner "
          "(開ける, 開く) name each other as a relation of type confusable, with why. A use after the て form with a meaning of its own "
          "(〜ていく, 〜てくる, 〜ていらっしゃる) is a sense, with its frame. An adjective gives \"conjugation\": i or na (高い: i; 静か: na); "
          "its に form (静かに) is not an adverb of its own, but a use in which it takes particles as a noun does (好きを仕事にする) is a "
          "noun lexeme. A word that only stands before a noun and never changes (大きな, 来る read きたる) is ADJ with position Attr and "
          "invariable true. A prefix or suffix that is not a word on its own (本〜 for \"this\", 〜的) is not a lexeme. Japanese nouns "
          "take no countability. A noun gives its usual counter in \"classifier\" (鉛筆: 本; 犬: 匹; 本: 冊), and a counter for another "
          "unit in the note; a counter (本, 匹, 人) is a lexeme itself, whose forms give the readings that change with the number (一本 "
          "いっぽん, 三本 さんぼん). A noun that makes a verb with する (勉強) has \"suru\": true, in the grammar of the word or of the "
          "senses it holds for, and shows the verb in a frame (勉強する). A frame is a pattern with its particles and an open place "
          "(〜が好き, 〜に行く, 〜を食べる), not a usual pairing of words (鉛筆で書く). "
          "A particle (は, が, を, に, ね) is an entry: its part of speech is ADP for a case particle and PART otherwise, and its "
          "definition says what it is used for. An honorific or a humble word (いらっしゃる, 参る) has the politeness label honorific "
          "or humble, a word of the polite style (です, ございます) polite, a word used only with friends and family (俺) familiar. A "
          "word or sense of one region of Japan (おおきに) names the region in the sense's grammar note, Japan being one variety.\n",
}

# v4.8 says in one place, for every language, how an open place of a frame is written (FRAME_PLACES_V4), and gives
# the usual pairings of words a list of their own: the two notes that said it for Russian and Japanese give way.
_ru_frames = ("A frame shows what the word governs with the question words (искать кого/что, платить кому за что, чемпионат по чему), "
              "not one collocation filled in. ")
_ja_frames = ("and shows the verb in a frame (勉強する). A frame is a pattern with its particles and an open place "
              "(〜が好き, 〜に行く, 〜を食べる), not a usual pairing of words (鉛筆で書く). ")
assert _ru_frames in LANGUAGE_NOTES_V4["ru"] and _ja_frames in LANGUAGE_NOTES_V4["ja"]
LANGUAGE_NOTES_V4[("ru", "v4.8")] = LANGUAGE_NOTES_V4["ru"].replace(_ru_frames, "")
LANGUAGE_NOTES_V4[("ja", "v4.8")] = LANGUAGE_NOTES_V4["ja"].replace(_ja_frames, "and shows the verb in a frame with what it takes (〜を勉強する). ")
# v4.9, after a hundred of the 250 common words were read: the commonest words of Japanese are also its endings (二回目, 読み方,
# 日本人, 降りそう), and a learner who taps 目 in 二回目 must find that use there.
_ja_affix = 'A prefix or suffix that is not a word on its own (本〜 for "this", 〜的) is not a lexeme. '
assert _ja_affix in LANGUAGE_NOTES_V4[("ja", "v4.8")]
LANGUAGE_NOTES_V4[("ja", "v4.9")] = LANGUAGE_NOTES_V4[("ja", "v4.8")].replace(
    _ja_affix,
    'A prefix or suffix that is not a word on its own (〜的) is not a headword. But where the headword is a word, its use as a suffix, '
    'a prefix or an auxiliary is part of its entry, because a learner meets it there: a sense of the lexeme when the reading is the '
    'same (目 in 二回目, 方 in 読み方), a lexeme of its own when it is read differently (人 read じん in 日本人, 前 read ぜん in 前首相, 上 read '
    'じょう in 法律上) or is another part of speech (そう after a stem, 降りそう, and after a clause, 降るそうだ, is AUX; so is よう in 始めよう). '
    'Its frame shows what it attaches to (数＋回＋目, 動詞の連用形＋方), and its grammar note says that it is a suffix, a prefix or an '
    'auxiliary. ')

SCHEMA_EXAMPLE_V4 = json.dumps({
    "language": "en", "headword": "lead",
    "lexemes": [
        {"lemma": "lead", "pos": "VERB", "kind": "word", "grammar": {"irregular": True, "valency": "Both"},
         "pronunciations": [{"variety": "en-US", "ipa": "/ˈliːd/"}, {"variety": "en-GB", "ipa": "/ˈliːd/"}],
         "forms": [{"form": "led", "features": {"Tense": "Past", "VerbForm": "Fin,Part"}, "ipa": {"en-US": "/ˈlɛd/", "en-GB": "/ˈlɛd/"}}],
         "senses": [
             {"definition": "to show someone the way by going in front of them", "example": "Follow me and I'll lead you to the exit.",
              "cefr": "A2", "frames": ["lead sb to/into sth"], "grammar": {"valency": "Tr"}},
             {"definition": "to be in charge of a group of people or an organization",
              "example": "She has led the research team for ten years.", "cefr": "B1", "grammar": {"valency": "Tr"}},
             {"definition": "to be winning in a race or a competition", "example": "We were leading by two goals at half-time.",
              "cefr": "B2", "frames": ["lead by sth"], "grammar": {"valency": "Intr"}, "antonyms": [{"lemma": "trail", "pos": "VERB"}]}]},
        {"lemma": "lead", "pos": "NOUN", "kind": "word", "grammar": {"countability": "Count"},
         "pronunciations": [{"variety": "en-US", "ipa": "/ˈliːd/"}, {"variety": "en-GB", "ipa": "/ˈliːd/"}],
         "senses": [
             {"definition": "the first position in a race or a competition", "example": "Our runner took the lead in the last lap.",
              "cefr": "B2", "frames": ["in the lead", "take the lead"]},
             {"definition": "a long strap or chain fixed to a dog's collar", "example": "Please keep your dog on a lead near the road.",
              "cefr": "B2", "regions": ["en-GB", "en-AU"]}]},
        {"lemma": "lead", "pos": "NOUN", "kind": "word", "grammar": {"countability": "Mass"},
         "pronunciations": [{"variety": "en-US", "ipa": "/ˈlɛd/"}, {"variety": "en-GB", "ipa": "/ˈlɛd/"}],
         "senses": [
             {"definition": "a soft heavy grey metal, once used for water pipes",
              "example": "Old houses sometimes still have pipes made of lead.", "cefr": "B2"}],
         "relations": [{"type": "confusable", "lemma": "lead", "pos": "VERB", "why": "sounds like led, the past of the verb lead"}]},
    ]}, ensure_ascii=False, indent=1)


# v4.2 says where a sense is used as October's prompts do; its example entry shows that shape. The example of
# v4 and v4.1 is kept as it is, because their prompt hashes are in the metas of the entries they wrote.
# The UN M.49 areas worth offering a writer of each language; a language spoken in one part of the world has none.
UN_AREAS_V4 = {"en": ("021", "029", "002", "142", "009"), "es": ("419", "029", "005", "013"), "fr": ("002", "021"), "pt": ("002",)}
REGION_EXAMPLES_V4 = {"nl": "nl-NL, nl-BE", "pl": "pl-PL", "sv": "sv-SE, sv-FI", "tr": "tr-TR, tr-CY", "ko": "ko-KR", "zh": "zh-CN, zh-TW", "en": "en-GB, en-US, en-AU, en-IE", "de": "de-DE, de-AT, de-CH", "fr": "fr-FR, fr-CA, fr-BE, fr-CH",
                      "es": "es-ES, es-MX, es-AR, es-CU", "it": "it-IT, it-CH", "pt": "pt-BR, pt-PT, pt-AO", "uk": "uk-UA",
                      "ru": "ru-RU, ru-BY, ru-KZ", "ja": "ja-JP"}


def schema_example_v4(version):
    if version in ("v4", "v4.1"):
        return SCHEMA_EXAMPLE_V4
    entry = json.loads(SCHEMA_EXAMPLE_V4)
    if since_v4(version, "v4.7"):  # "to be winning" is nearly always intransitive, but one leads a race too
        entry["lexemes"][0]["senses"][2]["grammar"] = {"valency": "Intr", "mainly": ["valency"]}
    if since_v4(version, "v4.8"):  # "in the lead" and "take the lead" have no open place: they are the word's company
        first = entry["lexemes"][1]["senses"][0]
        entry["lexemes"][1]["senses"][0] = {("collocations" if k == "frames" else k): v for k, v in first.items()}
    if since_v4(version, "v4.9"):  # one pattern to a frame, and the word's common company, the less guessable first
        verb, noun, metal = entry["lexemes"]
        for sense, frames, company in ((verb["senses"][0], ["lead sb to sth", "lead sb into sth"], ["lead the way"]),
                                       (verb["senses"][1], None, ["lead a team", "lead a discussion"]),
                                       (verb["senses"][2], ["lead by sth"], ["lead the race", "lead the field"]),
                                       (noun["senses"][0], None, ["take the lead", "in the lead", "hold the lead", "lose the lead", "a narrow lead",
                                                                  "a comfortable lead"]),
                                       (noun["senses"][1], None, ["on a lead", "off the lead"]),
                                       (metal["senses"][0], None, ["lead pipe", "lead poisoning", "lead paint"])):
            placed = {}
            for key, value in sense.items():
                if key not in ("frames", "collocations"):
                    placed[key] = value
                if key == "cefr":
                    placed.update({k: v for k, v in (("frames", frames), ("collocations", company)) if v})
            sense.clear()
            sense.update(placed)
    for lexeme in entry["lexemes"]:
        for sense in lexeme["senses"]:
            if "regions" in sense:
                sense["regions"] = [{"variety": variety, "extent": "only"} for variety in sense["regions"]]
    return json.dumps(entry, ensure_ascii=False, indent=1)


# The prompt version from which a language's writers are shown its reviewed example entries (gold/<lang>.json).
# A version's prompt for a language never changes once entries are written with it, so a language whose
# examples arrive later gets them in the next version, and a gold file in use is not edited: a better set
# of examples is a new version too.
GOLD_SINCE = {"en": "v4.3", "de": "v4.4", "es": "v4.4", "fr": "v4.5", "it": "v4.6", "pt": "v4.6",
              "ru": "v4.7", "ja": "v4.7"}  # languages on trial: their prompts are not pinned until they are target languages
GOLD_SINCE.update({"pl": "v4.30", "nl": "v4.30", "uk": "v4.30"})  # reviewed on 25 December 2026 and brought to v4.29's rules
GOLD_SINCE.update({"sv": "v4.31", "tr": "v4.31"})  # reviewed the same evening, before the two languages' lists were written


def since_v4(version, first):
    """Whether a schema-4 prompt version is the one named or a later one."""
    order = [v for v, schema in SCHEMA_OF.items() if schema == "4"]
    return order.index(version) >= order.index(first)


# How a variety's sounds are written, where a later version says it differently from inventories/<variety>.json.
# The file keeps every symbol entries were ever written with, so that the audit still reads the old ones;
# ingest_v4.settle_sounds turns what is written into the present form by rule.
SOUNDS_V4 = {
    # most of Spain says ll and y alike; the separate sound is the old norm a few regions keep
    ("es-ES", "v4.6"): {"without": ["ʎ"], "conventions":
        "Castilian Spanish with distinción (c/z before e, i and z are θ) and yeísmo: ll and y are both ʝ, as nearly all of Spain says "
        "them. Voiced stops are written b d ɡ in every position; the approximant allophones are not marked. Stress falls where the "
        "written accent rules put it."},
    # a long mark on the consonant left no place for the syllable dot, and three ways of writing a double were in use
    ("it-IT", "v4.6"): {"without": ["ː"], "conventions":
        "Standard Italian. A double consonant is written twice with the syllable boundary between (fatto is /ˈfat.to/, bello is "
        "/ˈbɛl.lo/); a double affricate doubles its stop (oggi is /ˈɔd.dʒi/, pizza is /ˈpit.tsa/), and ʃ ʎ ɲ between vowels are "
        "double (pesce is /ˈpeʃ.ʃe/, figlio is /ˈfiʎ.ʎo/). Open and close e and o are distinguished (ɛ/e, ɔ/o) in stressed "
        "syllables and are e, o when unstressed. Intervocalic s is z where the standard has it."},
    # the first measurement: seven of a hundred Portuguese entries had the wrong vowel before the stress in pt-PT,
    # where the old text gave reduction as a rule without exception
    ("pt-PT", "v4.7"): {"conventions":
        "European Portuguese, Lisbon standard. Before the stress, written e is usually ɨ, a usually ɐ and o usually u, but not "
        "always: many words keep an open or a close vowel there (normal is /nɔɾ.ˈmal/, esquecer is /ɨʃ.kɛ.ˈseɾ/, padaria is "
        "/pa.dɐ.ˈɾi.ɐ/), and written i stays i. Give each word the vowels European dictionaries give it, never the rule alone. "
        "Written r at word start and rr are ʁ; single r between vowels is ɾ. Syllable-final s is ʃ. Nasal vowels carry the tilde."},
    # the weak vowels the writers used rightly although the lists lacked them (see "also" in the inventory files)
    ("en-US", "v4.7"): {"with": {"vowels": ["i", "u"]}, "add": " The weak vowel at the end of happy and before another vowel is i (/ˈhæp.i/, /ˈɹeɪ.di.oʊ/), and that of situation is u."},
    ("en-GB", "v4.7"): {"with": {"vowels": ["i", "u"]}, "add": " The weak vowel at the end of happy and before another vowel is i (/ˈhæp.i/, /ˈɹeɪ.di.əʊ/), and that of situation is u."},
    ("de-DE", "v4.7"): {"with": {"vowels": ["i", "y", "e", "ø", "o", "u"]}, "add": " A short close vowel in an unstressed syllable, mostly of a loanword, is written without the length mark (Politik is /po.li.ˈtiːk/, marginal is /maʁ.ɡi.ˈnaːl/)."},
    # the old text ("Liaison consonants are not written on the headword") left grand, petit, bon and un without their linking form
    ("fr-FR", "v4.14"): {"conventions":
        "Standard French of France. Stress is not phonemic; put the primary stress mark on the last syllable that is not a schwa. "
        "Final schwa is dropped unless it is pronounced in ordinary speech. A liaison consonant is not written on the first "
        "transcription: a word that is said differently when it links to a following vowel sound (grand, petit, bon, un, mon, deux, "
        "très, dans, quand) gives that form as a further reading, with before Vowel."},
}


def sounds_v4(variety, version):
    """The line of the prompt that lists a variety's symbols and conventions."""
    d = json.loads((HERE / "inventories" / f"{variety}.json").read_text())
    for (v, first), change in SOUNDS_V4.items():
        if v == variety and since_v4(version, first):
            d = {**d, **{k: [x for x in d[k] if x not in change.get("without", ())] + change.get("with", {}).get(k, [])
                         for k in ("consonants", "vowels", "diacritics")},
                 "conventions": change.get("conventions", d["conventions"]) + change.get("add", "")}
    return f"{variety}: consonants {' '.join(d['consonants'])}; vowels {' '.join(d['vowels'])}; marks {' '.join(d['diacritics'])}. {d['conventions']}"


# A language written without an alphabet is not transcribed in IPA: its pronunciation section is this text, whole.
PRONUNCIATION_V4 = {
    "nl": "Give broad IPA between slashes for standard Dutch of the Netherlands (nl-NL) and Belgium (nl-BE). Mark lexical stress and retain vowel length. Attach a regional difference only where it is attested.",
    "pl": "Give standard Polish (pl-PL) in broad IPA between slashes. Mark stress on polysyllables, including exceptional stress. Distinguish the retroflex and alveolo-palatal series.",
    "ko": "Give standard South Korean (ko-KR) pronunciation in broad IPA between slashes. Account for coda neutralization and liaison in context. Do not add lexical stress by analogy with English.",
    "zh": 'Give a Mandarin "reading" in Hanyu Pinyin with tone marks and "notation": "pinyin". Use zh-CN and zh-TW for the mainland and Taiwan standards. Mark neutral tone without a diacritic. Link polyphonic readings to the senses where they occur. A dialectal reading outside Mandarin is not a Mandarin pronunciation.',
    "ja": "Japanese is not given in IPA. Each pronunciation has \"variety\": \"ja-JP\", a \"reading\" in hiragana and \"notation\": "
          "\"kana\" (食べる: たべる; 東京: とうきょう), also for a word written in kana, whose reading repeats it in hiragana (テレビ: "
          "てれび). When a word is read in more than one way with the same meaning, give the most common first (明日: あした, あす); a "
          "reading after the first may carry a \"note\": less_common, older, newer, careful (the formal reading), casual, regional or "
          "disputed. Give a note only when you are sure of it. A reading that changes the meaning is another lexeme, not a second "
          "reading (辛い: からい, hot to the taste, and つらい, hard to bear). The reading is how the word is said, so a particle written "
          "は or を has the reading わ or お. When you are sure of the pitch accent of Tokyo speech, give it as \"accent\", the number "
          "dictionaries print: the mora after which the pitch drops, 0 when it does not drop (箸 はし 1, 橋 はし 2, 端 はし 0), counting "
          "ん, っ and the second half of a long vowel as a mora each. Leave it out when you are not sure.",
}
# ... and its limits count characters, there being no spaces to count words by: what replaces each limit of the prompt.
# From v4.8 a frame is a pattern with at least one open place, and each language writes an open place one way:
# the way its entries wrote it most and its reviewed examples write it. ingest_v4.FRAME_PLACES rewrites the other
# abbreviations to these, and ingest_v4.OPEN_PLACE reads them, so the three must be changed together.
FRAME_PLACES_V4 = {
    "nl": 'Show the complement with iemand or iets: "wachten op iemand", "denken aan iets", "iemand helpen".',
    "pl": 'Use the question word in the case governed by the headword: "szukać kogoś", "pomagać komuś", "czekać na coś".',
    "sv": 'In Swedish a person is ngn and a thing is ngt (ngns for a possessive), as Swedish dictionaries write them; an infinitive '
          'is "att + inf", a clause "att ..."; any other kind of word is named after a plus sign (+ adj, + adv): "tycka om ngn/ngt", '
          '"vänta på ngn/ngt", "be ngn om ngt", "lova att + inf", "vara rädd för ngn/ngt".',
    "tr": 'In Turkish an open place is biri for a person and bir şey for a thing, with the case ending the word governs (birini, '
          'birine, birinden, biriyle; bir şeyi, bir şeye, bir şeyden, bir şeyle), and bir yer for a place (bir yere, bir yerde, bir '
          'yerden); a verb in an open place is "bir şey yapmak" in the form the word takes (bir şey yapmayı, bir şey yapmaya), a '
          'clause "...": "birine yardım etmek", "bir şeyden korkmak", "birini/bir şeyi beklemek", "biriyle evlenmek", '
          '"bir şey yapmaya başlamak".',
    "ko": 'Mark an open place with ... and retain its particle: "...을 보다", "...에 가다", "...에게 주다".',
    "zh": 'Mark each open place with ...: "给...打电话", "对...感兴趣", "把...放在...".',
    "en": 'In English a person is sb and a thing is sth (sb\'s for a possessive); a verb is do sth, to do sth or doing sth, a clause is '
          '"that ..."; any other kind of word is named after a plus sign (+ adj, + adv): "depend on sb/sth", "afford to do sth", '
          '"insist on doing sth", "aware that ...".',
    "de": 'In German a person is jmd., jmdn., jmdm. or jmds., by case, and a thing is etw., as Duden writes them, for a subject or an '
          'object without a preposition; after a preposition write the case it takes, after a plus sign (+ Akk, + Dat, + Gen); an '
          'infinitive is "etw. zu tun", a clause "dass ...": "jmdm. helfen", "jmdn. bitten um + Akk", "warten auf + Akk", '
          '"es ist nötig, etw. zu tun".',
    "fr": 'In French a person is qqn and a thing is qqch; an infinitive is + inf, a clause "que + ind" or "que + subj"; any other kind '
          'of word is named after a plus sign (+ adj, + nom pluriel): "parler de qqch à qqn", "continuer à + inf", '
          '"il est normal que + subj".',
    "es": 'In Spanish a person is alguien and a thing is algo; an infinitive is + inf, a clause "que + ind" or "que + subj"; any other '
          'kind of word is named after a plus sign (+ adj, + lugar): "depender de algo/alguien", "empezar a + inf", '
          '"es normal que + subj".',
    "it": 'In Italian a person is qcn and a thing is qcs; an infinitive is + inf, a clause "che + ind" or "che + cong"; any other kind '
          'of word is named after a plus sign (+ agg, + luogo): "pensare a qcn/qcs", "iniziare a + inf", "è normale che + cong".',
    "pt": 'In Portuguese a person is alguém and a thing is algo; an infinitive is + inf, a clause "que + ind" or "que + subj"; any '
          'other kind of word is named after a plus sign (+ adj, + lugar): "gostar de algo/alguém", "começar a + inf", '
          '"é normal que + subj".',
    "ru": 'In Russian an open place is the question word of the case the word governs (кого/что, кого/чего, кому/чему, кем/чем, '
          'о ком/о чём; куда, где, откуда for a place); an infinitive is + инф., a clause "что ...": "искать кого/что", '
          '"платить кому за что", "мешать кому + инф.", "чемпионат по чему".',
    "uk": 'In Ukrainian an open place is the question word of the case the word governs (кого/що, кого/чого, кому/чому, ким/чим, '
          'на кому/на чому; куди, де, звідки for a place); an infinitive is + інф., a clause "що ...": "шукати кого/що", '
          '"дякувати кому за що", "заважати кому + інф.".',
    "ja": 'In Japanese an open place is 〜, with the particle after it written; a kind of word is named where it matters '
          '(動詞の辞書形＋, 名詞＋): 〜が好き, 〜に行く, 〜を食べる, 〜ことができる.',
}
COLLOCATIONS_V4 = {
    "nl": '("een besluit nemen", "harde wind", "diep slapen")',
    "pl": '("podjąć decyzję", "ulewny deszcz", "mocna kawa")',
    "sv": '("fatta ett beslut", "kraftigt regn", "sova djupt", "ta en dusch", "ha rätt")',
    "tr": '("karar vermek", "şiddetli yağmur", "söz vermek", "rol oynamak", "duş almak")',
    "ko": '("결정을 내리다", "비가 오다", "약을 먹다")',
    "zh": '("作出决定", "下大雨", "喝茶")',
    "en": '("make a decision", "heavy rain", "sleep soundly", "on the lake", "take the lead")',
    "de": '("eine Entscheidung treffen", "starker Regen", "tief schlafen", "einen Baum fällen", "in Führung liegen")',
    "fr": '("prendre une décision", "une pluie battante", "dormir profondément", "à l\'hôpital", "être en couple")',
    "es": '("tomar una decisión", "lluvia torrencial", "dormir profundamente", "el lunes", "café con leche")',
    "it": '("prendere una decisione", "pioggia battente", "dormire profondamente", "di recente", "come minimo")',
    "pt": '("tomar uma decisão", "chuva forte", "dormir profundamente", "de manhã", "ter razão")',
    "ru": '("принять решение", "сильный дождь", "крепко спать", "получить в подарок", "играть роль")',
    "uk": '("прийняти рішення", "сильний дощ", "міцно спати", "брати участь", "мати значення")',
    "ja": '(薬を飲む, 傘をさす, 風邪をひく, 強い雨, 点が辛い)',
}
LIMITS_V4 = {"tr": {"6 to 15 words": "3 to 15 words", "of 6 to 14 words": "of 4 to 14 words"}, "zh": {"6 to 15 words": "8 to 32 characters", "of 6 to 14 words": "of 8 to 36 characters"}, "ja": {"6 to 15 words": "10 to 35 characters", "of 6 to 14 words": "of 12 to 40 characters"}}


# v4.23: what the notes on forms said in a dozen wordings each is a value of a feature, as the dictionaries of the
# three languages have a mark for it (mos and nmos; кратк. ф., местн., разд., счётн. ф.; з прийм.), and a verb of
# both aspects says so. The Russian forms rule asked for "a note saying when it is used" until now.
FORMS_V4[("pl", "v4.23")] = FORMS_V4["pl"] + (
    " A plural form of an adjective, a pronoun, a numeral or a past tense that is used of men and of groups that include a man has "
    "Gender=Vir (dobrzy, byli), and the plural used of everything else has Gender=Nvir (dobre, były); neither carries a note that says "
    "so. A form of a pronoun used after a preposition has PrepCase=Pre (niego), the one used without PrepCase=Npr (jego). A verb whose "
    "one set of forms serves both aspects has aspect Both (aresztować).")
FORMS_V4[("uk", "v4.23")] = FORMS_V4["uk"] + (
    " A form that only some words have says so in its features, not in a note: a form of a pronoun used after a preposition has "
    "PrepCase=Pre (нього) and the one used without PrepCase=Npr (його), the form used after два, три, чотири has Number=Count, a short "
    "form of an adjective has Variant=Short (певен, згоден). A verb whose one set of forms serves both aspects has aspect Both "
    "(атакувати). A noun that is animate in one sense and inanimate in another gives that sense's animacy in the sense's grammar.")
_ru = FORMS_V4["ru"]
_old = ("A form that only some words have is listed with a note saying when it is used: the second locative with Case=Loc (лесу́: after в and "
        "на, в лесу́ but о ле́се), the partitive")
assert _old in _ru, "the Russian forms rule no longer says what v4.23 replaces"
FORMS_V4[("ru", "v4.23")] = _ru.replace(_old, (
    "A form that only some words have says so in its features, not in a note: the second locative with Case=Loc2 (лесу́: в лесу́ but о "
    "ле́се; a note names the preposition, в or на, only where the word takes one of the two), the partitive")).replace(
    "Adjectives: the short forms when the stress moves in them (мо́лод, молода́, мо́лодо)",
    "Adjectives: the short forms when the stress moves in them (мо́лод, молода́, мо́лодо), each with Variant=Short and no note") + (
    " A verb whose one set of forms serves both aspects has aspect Both (использовать). A noun that is animate in one sense and inanimate "
    "in another gives that sense's animacy in the sense's grammar.")
assert "Variant=Short and no note" in FORMS_V4[("ru", "v4.23")]


# v4.24: four things the dictionaries of the languages print and the entries said in a note or not at all. A form
# chosen by the next word says so in its features (Before, Placement) in every language, which the template states;
# the three below belong to one language each.
_it = [text for key, text in EXTRA_GRAMMAR_V4.items() if isinstance(key, tuple) and key[0] == "it"][-1]
EXTRA_GRAMMAR_V4[("it", "v4.24")] = _it + (
    " next_start (Double on a word after which the next word's first consonant is said double, the raddoppiamento "
    "sintattico that DOP and DiPI mark and spelling does not show: a casa /ak.ˈka.sa/, è vero, tre cani. Give it on the short "
    "words that do it (a, da, su, fra, tra, e, o, ma, né, se, che, chi, è, ho, ha, do, dà, fa, fu, sa, so, sta, sto, va, può, più, "
    "già, giù, qui, qua, lì, là, sì, no, me, te, sé, tu, tre, re, blu, tè, ciò, and the names of letters and notes) and on come, "
    "dove, qualche and sopra; not on an article, an unstressed pronoun (mi, ti, si, ci, vi, lo, la, li, le, ne) or di, and not on a "
    "word of two or more syllables stressed on its last (città, perché), which does it by rule),")
_fr = [text for key, text in ORTHOGRAPHY_V4.items() if key == "fr" or (isinstance(key, tuple) and key[0] == "fr")][-1]
ORTHOGRAPHY_V4[("fr", "v4.24")] = _fr + (
    "The spelling the rectifications introduced has \"reformed\": true (évènement, ognon, cout, nénufar), and the traditional one "
    "nothing; a pair that the rectifications did not make (clé and clef, cuiller and cuillère) has neither. ")
EXTRA_GRAMMAR_V4[("es", "v4.24")] = (
    " initial (Cons, only on a feminine noun that begins with a stressed a and takes la and una all the same: la a, la hache, "
    "la árbitra. That an ordinary one takes el and un in the singular, el agua, un hacha, follows from its gender and its "
    "first sound and is not said, in a key or in the note),")
# v4.25: the Spanish article is a key on both kinds of noun. Some 85 entries said "takes el and un in the singular" in a
# note, each in its own words, and a client that worked it out from the gender and the transcription would get la alta
# costura, la app and las arras wrong.
EXTRA_GRAMMAR_V4[("es", "v4.25")] = (
    " initial (on a feminine noun whose first syllable is a stressed a, and on no other word: Vowel when el and un stand "
    "directly before it in the singular, as with nearly all of them (el agua, un hacha, el águila, el área, el alma), Cons when "
    "la and una do all the same (la a, la hache, la app, la alta costura). The key says it, so the note does not),")



# ---- Prompt v4.29: Polish, Dutch and Ukrainian get the rules the six first languages have -------------------------
# Until v4.28 Polish and Dutch were written from one line each. A language whose transcriptions have a closed list
# of symbols from some version on (inventories/<variety>.json) no longer replaces the pronunciation section whole.
LISTED_SINCE = {"nl": "v4.29", "pl": "v4.29"}

ORTHOGRAPHY_V4[("pl", "v4.29")] = (
    "Polish spelling changed on 1 January 2026, when the rules of the Rada Języka Polskiego came into force: the name of an "
    "inhabitant of a town or a district is written with a capital letter (Warszawianin, before that warszawianin) and nie is "
    "joined to every adjectival participle (nieczytający, niezrobiony). The lemma is the spelling in force today; the spelling of before 2026 is a pre-reform spelling, "
    "listed beside it. ")
ORTHOGRAPHY_V4[("nl", "v4.29")] = (
    "Dutch is spelled by the Woordenlijst Nederlandse Taal (the Groene Boekje), the same for the Netherlands and Belgium: "
    "pannenkoek and product are today's spellings, pannekoek (before 1995) and produkt are pre-reform spellings. A spelling "
    "belongs to nl-NL or nl-BE only where the two countries write the word differently. ")

FORMS_V4[("pl", "v4.29")] = (
    "Nouns: the genitive singular (always: no rule tells a masculine stołu from chleba), the nominative plural and the genitive "
    "plural, and any other form a learner would not expect from these: a locative or dative singular whose stem changes "
    "(mieście, lesie, psu), a vocative used in address (panie, Boże). A noun for men gives the nominative plural it has for them "
    "(studenci, Polacy, profesorowie). Verbs: the present of an imperfective or the future of a perfective (Tense=Fut) in the "
    "1sg, 2sg and 3pl (piszę, piszesz, piszą), the past 3sg masculine and feminine, the past 3pl for men (Gender=Vir) where "
    "its vowel differs from the singular's (miał, mieli; szedł, szli), and the imperative 2sg. Adjectives: the comparative, and "
    "the nominative plural for men where a consonant changes (dobry, lepszy, dobrzy; wysoki, wyższy, wysocy). Adverbs: the "
    "comparative when irregular (dobrze, lepiej). A plural form of an adjective, a pronoun, a numeral or a past tense that is "
    "used of men and of groups that include a man has Gender=Vir (dobrzy, byli), and the plural used of everything else has "
    "Gender=Nvir (dobre, były); neither carries a note that says so. A form of a pronoun used after a preposition has "
    "PrepCase=Pre (niego), the one used without PrepCase=Npr (jego). A verb whose one set of forms serves both aspects has "
    "aspect Both (aresztować).")
FORMS_V4[("nl", "v4.29")] = (
    "Nouns: the plural, and both plurals where two are in use, each with its frequency (appels, appelen), and the diminutive "
    "with Degree=Dim (huisje, boompje, mannetje, koninkje, weggetje); a noun without one of the two has number or no such "
    "form. Verbs: the past tense singular (Tense=Past, Number=Sing) and the past participle (VerbForm=Part) of every verb, weak "
    "ones too (werkte, gewerkt; leefde, geleefd), the past tense plural where its vowel differs from the singular's (nam, "
    "namen; was, waren), and a present form that is irregular (heeft, is, kan, wil, mag). A separable verb stays under its "
    "joined infinitive, with separable true and separable_prefix, and gives its forms as they are written (opbellen: belde "
    "op, opgebeld). Adjectives: the comparative and the superlative where they are irregular (goed, beter, best; veel, meer, "
    "meest); the form in -e is built by rule and is not listed, and an adjective that has none is invariable (roze, plastic).")
FORMS_V4[("uk", "v4.29")] = FORMS_V4[("uk", "v4.23")].replace(
    "Verbs: the present or future 1sg",
    "A noun for a person gives the vocative singular (Case=Voc: друже, мамо, пане). Verbs: the present or future 1sg")

LANGUAGE_NOTES_V4[("pl", "v4.29")] = """
A noun gives its gender, and a masculine noun its animacy: Hum for a man (student, lekarz, Polak), Anim for an animal and for a noun whose accusative singular is its genitive like an animal's (pies; papieros, pomidor), Inan for the rest (stół). A verb gives its aspect and lists its aspect partner as a relation (robić and zrobić, kupować and kupić); a prefixed verb with a meaning of its own is no partner of the plain verb (przepisać is not the partner of pisać). A verb gives its conjugation as Polish school grammar numbers it, by the 1sg and 2sg of the present: 1 for -ę, -esz (piszę, piszesz), 2 for -ę, -isz or -ysz (robię, robisz), 3 for -am, -asz (czytam, czytasz), 4 for -em, -esz (umiem, umiesz). A verb the dictionaries enter with się is a lemma of its own under that spelling, with reflexive true (bać się, śmiać się); where się only adds a use to a verb entered without it, that use is a sense of the verb with reflexive true and its reflexive_meaning (myć się Self, spotykać się Each, otwierać się Change). A verb said without a subject, in the third person singular, has valency Impers on the lexeme (świta, grzmi) or on the sense that is so used (chce mi się). A word used only as a predicate (trzeba, można, warto, wolno) has position Pred. A numeral gives num_type. Polish has no articles, so a definition may have as few as four words.
"""
LANGUAGE_NOTES_V4[("nl", "v4.29")] = """
A noun gives its gender as the dictionaries do: Masc or Fem for a de-word (Com where they give only "de", and for a noun for a person of either sex), Neut for a het-word; a noun used with de and with het has the commoner one in gender and the other in gender_also (de/het aanrecht). A diminutive is a form of its noun, not a headword, unless it has a meaning the noun lacks (meisje, koekje, toetje, ijsje): then it is a lemma, neuter, with a diminutive_of relation where the noun exists. A noun of measure, time or money that stays singular after a number has after_number Sing (jaar, uur, kilo, euro, keer, man). A verb gives its conjugation (weak for werken, werkte, gewerkt; strong for lopen, liep, gelopen; mixed for bakken, bakte, gebakken; irregular for zijn, hebben, kunnen) and its auxiliary: have for hebben, be for zijn, both where senses differ, each sense then giving its own, and both with be_with Direction for a verb of movement (lopen, fietsen, rijden, zwemmen, vliegen). A separable verb is one lemma under its joined infinitive (opbellen, aankomen), and its frames show the verb joined; where a separable and an inseparable verb are spelled alike, they are two lexemes told apart by the stress in the transcription (vóórkomen, voorkómen). A verb the dictionaries enter with zich is a lemma under that spelling, with reflexive true (zich vergissen, zich schamen). A word made with er, daar, hier or waar and a preposition (ervan, daarmee, hierop, waarvoor) is a lemma, an adverb. A word or a sense of Belgium only has regions nl-BE (goesting, plezant, kot), one of the Netherlands only nl-NL (pinnen, patat); a difference of accent alone is no region.
"""
LANGUAGE_NOTES_V4[("uk", "v4.29")] = LANGUAGE_NOTES_V4["uk"].rstrip("\n") + (
    " A verb in -ся is a lemma of its own, written under its own spelling, not a sense of the verb without it (вчитися is not "
    "under вчити). A noun gives its declension and a verb its conjugation as Ukrainian school grammar numbers them: declension 1 "
    "for a feminine or masculine noun in -а or -я (рука, земля, Микола), 2 for a masculine noun without an ending or in -о "
    "and a neuter in -о, -е or -я (стіл, батько, село, море, життя), 3 for a feminine noun that ends in a consonant, and мати "
    "(ніч, сіль), 4 for a neuter that adds -ат-, -ят- or -ен- (теля, ім'я); conjugation 1 where the 3pl ends in -уть or -ють "
    "(пишуть, читають), 2 where it ends in -ать or -ять (кричать, роблять). A word used only as a predicate (треба, можна, "
    "шкода) has position Pred. Ukrainian has no articles, so a definition may have as few as four words.\n")

FRAME_PLACES_V4[("pl", "v4.29")] = (
    'In Polish an open place is the indefinite pronoun in the case the word governs: ktoś, kogoś, komuś, kimś for a person and '
    'coś, czegoś, czemuś, czymś for a thing (kogoś/coś where either may stand), gdzieś, dokądś, skądś for where, where to and '
    'where from; an infinitive is "coś zrobić" ("coś robić" where only the imperfective fits), a clause "że ...", "żeby ..." or '
    '"czy ...": "szukać kogoś/czegoś", "pomagać komuś w czymś", "czekać na kogoś/coś", "pozwolić komuś coś zrobić", '
    '"wiedzieć, że ...".')
FRAME_PLACES_V4[("nl", "v4.29")] = (
    'In Dutch an open place is iemand for a person, iets for a thing (iemand/iets where either may stand), iemands for whose, '
    'zich for the reflexive pronoun, ergens for a place; an infinitive is "iets doen" or, with te, "iets te doen", a clause '
    '"dat ..." or "of ...". An object stands before the verb and a preposition with its place after it, as the dictionaries '
    'cite them: "iemand helpen", "iemand iets geven", "wachten op iemand", "zich vergissen in iets", "proberen iets te doen", '
    '"zeggen dat ...".')


# v4.31 (25 December 2026): what the trial entries of Swedish and Turkish got wrong more than once, as the reviewer of
# their example entries found it. The rest of each text is v4.28's.
_ALIKE_V4_31 = (
    " A definition names what makes the thing what it is, and nothing that only most of them have: a car is not defined by "
    "four wheels, a book not by being printed, an apple not by its colours. A function word has the few senses a "
    "monolingual dictionary numbers, not one for each kind of thing it stands with. A frame is headed by the headword, "
    "not by a verb that governs it ({frame_wrong}), and a verb that takes an object lists the plain frame with that object "
    "first. A proverb or an idiom is not a collocation of the literal sense.")
FORMS_V4[("sv", "v4.31")] = FORMS_V4["sv"].replace(
    "A verb in -s gives the same forms (hoppas: hoppas, hoppades, hoppats).",
    "A verb in -s gives the present, the preterite and the supine (hoppas: hoppas, hoppades, hoppats), and an imperative only "
    "where one is commonly said (andas; not hoppas, finnas, trivas).")
assert FORMS_V4[("sv", "v4.31")] != FORMS_V4["sv"]
LANGUAGE_NOTES_V4[("sv", "v4.31")] = LANGUAGE_NOTES_V4["sv"].rstrip("\n") + (
    " A noun that is an en word in one meaning and an ett word in another (en plan, a scheme; ett plan, a level or an "
    "aircraft) is two lexemes, each with its own gender and forms. A particle verb gives no word accent, which belongs to "
    "single words, and its collocations keep the verb and the particle together (\"tycka om att läsa\", not \"tycka mycket "
    "om\")." + _ALIKE_V4_31.format(frame_wrong='hos: "hos ngn", not "bo hos ngn"') + "\n")
LANGUAGE_NOTES_V4[("tr", "v4.31")] = LANGUAGE_NOTES_V4["tr"].rstrip("\n") + (
    " A word mostly used with a possessive ending (kolayı in \"işin kolayı\", the noun kolay) says so in grammar with beside "
    "[{\"side\": \"With\", \"kinds\": [\"Poss\"], \"level\": \"mainly\"}], and not in a note. A collocation of a verb with its "
    "subject is the bare subject and the infinitive (\"yağmur başlamak\", \"film başlamak\"), not a nominalized clause "
    "(\"yağmurun başlaması\")." + _ALIKE_V4_31.format(frame_wrong='kolay: not "birine kolay gelmek", which is a frame of gelmek') + "\n")


# v4.32 (25 December 2026): the Dutch note of v4.29 named "irregular" as a conjugation, where every written Dutch entry
# says irregular true and names no class (zijn, hebben, kunnen, and brengen, denken, kopen, zoeken with them).
_NL_IRREGULAR = "mixed for bakken, bakte, gebakken; irregular for zijn, hebben, kunnen)"
assert LANGUAGE_NOTES_V4[("nl", "v4.29")].count(_NL_IRREGULAR) == 1
LANGUAGE_NOTES_V4[("nl", "v4.32")] = LANGUAGE_NOTES_V4[("nl", "v4.29")].replace(
    _NL_IRREGULAR,
    "mixed for bakken, bakte, gebakken), or, where it follows none of the three, irregular true and no conjugation (zijn, "
    "hebben, kunnen, gaan, doen, and brengen, denken, kopen, zoeken; a verb made from one of them the same: aangaan, bezoeken),")


def fill_v4(table, lang, version):
    """A language's text from one of the tables above. A text that changed in some version stands beside the old one
    under (language, version), so that an older prompt still renders to the letter; the latest that applies is used."""
    dated = [text for key, text in table.items() if isinstance(key, tuple) and key[0] == lang and since_v4(version, key[1])]
    return dated[-1] if dated else table.get(lang, "")


def gold_path(lang, version):
    """The file of a language's examples as a version shows them. A gold file in use is never edited, so a set
    that changed stands in a folder named by the version it changed in (gold/v4.8/de.json), and a version shows
    the latest set that is not younger than itself."""
    order = [v for v, schema in SCHEMA_OF.items() if schema == "4"]
    for v in reversed(order[: order.index(version) + 1]):
        if (HERE / "gold" / v / f"{lang}.json").exists():
            return HERE / "gold" / v / f"{lang}.json"
    return HERE / "gold" / f"{lang}.json"


def examples_v4(lang, version):
    """The language's reviewed example entries: one entry to a line, so that five cost little to read.
    A language without them yet shows none and keeps the one English entry under "Output"."""
    if lang not in GOLD_SINCE or not since_v4(version, GOLD_SINCE[lang]):
        return ""
    entries = json.loads(gold_path(lang, version).read_text(encoding="utf-8"))
    shown = "frames, collocations, labels" if since_v4(version, "v4.8") else "frames, labels"
    return ("# Examples\n\nEntries of this dictionary that an editor has checked. Write every entry the way these are written: the same "
            f"care in which senses are numbered, the same plain definitions, the same use of {shown}, regions and grammar.\n\n"
            + "\n".join(json.dumps(entry, ensure_ascii=False) for entry in entries) + "\n\n")


def system_prompt_v4(lang, version=None):
    """The system prompt of a schema-4 writer: the production prompt unless another schema-4 version is named."""
    version = version or (PROMPT_VERSION if SCHEMA_VERSION == "4" else "v4.36")
    schema_path = HERE / "entry.schema.v4.json"
    whole = lang in PRONUNCIATION_V4 and not (lang in LISTED_SINCE and since_v4(version, LISTED_SINCE[lang]))
    inv = [] if whole else [sounds_v4(v, version) for v in VARIETIES[lang]]
    domains = json.loads(schema_path.read_text())["$defs"]["labels"]["properties"]["domain"]["enum"]
    tpl = (HERE / "prompts" / "entry_writer" / f"{version}.md").read_text()
    fills = {"{language_name}": LANG_NAME[lang], "{orthography_rule}": fill_v4(ORTHOGRAPHY_V4, lang, version), "{regions}": ", ".join(REGIONS[lang]), "{ipa_varieties}": ", ".join(VARIETIES[lang]),
             "{inventory}": "\n".join(inv), "{stress_rule}": STRESS_V4.get(lang, ""), "{extra_grammar}": fill_v4(EXTRA_GRAMMAR_V4, lang, version),
             "{forms_rule}": fill_v4(FORMS_V4, lang, version), "{form_sound_rule}": fill_v4(FORM_SOUND_V4, lang, version), "{domains}": ", ".join(domains),
             "{language_notes}": fill_v4(LANGUAGE_NOTES_V4, lang, version), "{schema_example}": schema_example_v4(version),
             "{positional_rule}": POSITIONAL_V4.get(lang, ""), "{region_examples}": REGION_EXAMPLES_V4[lang],
             "{examples}": examples_v4(lang, version),
             "{frame_places}": fill_v4(FRAME_PLACES_V4, lang, version), "{collocation_examples}": COLLOCATIONS_V4[lang],
             "{un_regions}": "".join(" or with a UN area (" + ", ".join(f"{lang}-{code} {UN_REGIONS[code]}" for code in UN_AREAS_V4[lang]) + ")"
                                     for _ in [0] if lang in UN_AREAS_V4)}
    for k, v in fills.items():
        tpl = tpl.replace(k, v)
    if whole:
        before, _, rest = tpl.partition("# Pronunciation\n\n")
        tpl = f"{before}# Pronunciation\n\n{PRONUNCIATION_V4[lang]}\n\n# Grammar and forms{rest.partition('# Grammar and forms')[2]}"
    for old, new in LIMITS_V4.get(lang, {}).items():
        assert tpl.count(old) == 1, f"the prompt no longer states the limit {old!r} once"
        tpl = tpl.replace(old, new)
    return tpl
