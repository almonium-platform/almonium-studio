"""From the entries the writers wrote to the lexicon that is published: rules only, no model call.

A written entry (out/<writer>-v4/<lang>/<headword>.json) is the entry, kept in today's shape in its own file
by in_place.py (settle_lexeme below holds the rules that do it; ingest has in_place.py run them on a new or
changed entry and write the result into the file before it reads it, and runs none itself). This step derives
the clean entry from it, into out/lexicon-s4/<lang>/<headword>.json, and can be rerun at no cost:

  ids         every lexeme gets an id and a homograph number, every sense an id; a form tied to senses
              names them by id ("sense_ids") instead of by position
  rewrites    when a clean entry already exists, a lexeme written again keeps its id, and so does a
              sense whose definition is the same or mostly the same words; a sense that is gone is
              listed under "retired", so what hangs on it (glosses, cues, a learner's card) can follow
  leaks       a lexeme whose lemma is not the headword ("hash out" under "hash") is dropped
  duplicates  a lexeme another entry already has under one of its spellings ("colour" when "color"
              lists it) is dropped from the less frequent of the two, which becomes an alias
  syllables   a transcription gets the dot it lacks before a stress mark inside the word (/əˈlaʊ/ becomes
              /ə.ˈlaʊ/): the prompt asks for a dot at every syllable boundary, and a quarter of the
              transcriptions left that one out
  initial     a French word whose first sound does not say how the word before treats it (one in h, le ouistiti
              beside l'oiseau, le onze) and does not state its "initial" is given it from what the entry already
              says: the "h_aspire" of an entry written before prompt v4.12, which is never published, its own
              examples, its spelling (an Italian word in h, with the sound of w, with that of y written u, or in
              sw-: from its examples, its spelling)
  readings    a way of saying the word that is the one said before a vowel sound, before a consonant sound, at the
              end of a phrase or as a weak form says so in code ("before", "weak"), from its clause
  form sounds the forms of a regular Italian verb that are stressed on the stem (àbiti, àbita, àbitano) are listed
              with their stress, built from the first person the entry lists (àbito; form_sounds.py)
  notes       a clause of a grammar note that a field now says ("no elision or liaison before it", with "initial")
              is taken out of the note (told_twice.py), and one that names a form or says what the forms are
              ("feminine mexicana", "plural turolenses", "same form for masculine and feminine", "usually plural")
              is read into the field that says it: a form with its features, "gender": "Com", "number" with
              "mainly" (note_forms.py); so is one that says how the word is used ("usually with the", "often
              passive", "takes a singular verb", "placed after the noun", "usually written with a capital
              letter": "article", "used_in", "agreement", "placement" with "mainly" or "often", a spelling with
              its "frequency"; note_fields.py), and one that names the phrase the word lives in or the verb it
              is conjugated like, which is a relation to that entry once the phrase has one ("only in the
              phrase den Garaus machen": only_in; "conjugated like prendre": inflects_like; note_links.py)
  forms       a headword the writer rejected as an inflected form ("signed": inflected form of sign)
              becomes an alias of its lemma's entry, so the reader who taps it is shown that entry
  source      which writer, model, effort and prompt wrote it (prompt_sha: the exact system prompt)

What was dropped, and why, stays in the clean entry under "dropped". _aliases.json maps every covered
spelling to the headword that holds its lexemes; _report.json counts what happened.

Usage: ingest_v4.py [--langs en,de] [--dry-run]   (run from the studio repository root)
"""
import argparse, ast, hashlib, json, os, re, sys, unicodedata, uuid
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path("lexicon")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import book_additions  # noqa: E402
import initial  # noqa: E402
import note_fields  # noqa: E402
import note_forms  # noqa: E402
import ownership
import note_links  # noqa: E402
import form_sounds  # noqa: E402
import said_when  # noqa: E402
import told_twice  # noqa: E402
from prompting import SET_BY_INGEST, TARGET_LANGUAGES, dictionary_folders  # noqa: E402
OUT = Path(os.environ.get("LEXICON_OUT") or HERE / "out")
CLEAN = OUT / "lexicon-s4"  # schema 4; the name must not match a writer directory (*-v4)
LANGS = TARGET_LANGUAGES
NAMESPACE = uuid.UUID("6f1d5f0e-3a57-5d0b-9d5e-0b6a4c1e7a11")
# the system prompt of v4 as committed in 2ae77a9, for entries written before prompt_sha was recorded
V4_SHA = {"en": "586629ecdbd5", "de": "56e4236a695f", "fr": "91661a73562b", "es": "0da13a97b02b", "it": "e97499d7cad2",
          "pt": "172b21ef5e93", "uk": "5f1699c7798e"}
SAME_SENSE, SAME_LEXEME = 0.5, 0.4
# A reject that opens by saying what the headword inflects: "inflected form (plural) of the noun vocal",
# "past participle of convoiter". Only the opening counts: "a surname; otherwise the plural of ..." names no lemma.
FORM_OF = re.compile(r"^\s*(?:not an? [^:]{0,40}:\s*)?(?:an?\s+)?(?:inflected|conjugated|declined|plural|feminine|masculine|past|present|"
                     r"comparative|superlative|gerund|participle|third[- ]person)\b[^;.]{0,70}?\bof\s+"
                     r"(?:the\s+(?:verb|noun|adjective|adverb|lemma|word)\s+)?[\"“«„'‘]?([^\s\"”»“,;:()'’.]+)", re.I)


def words(text):
    return set(re.findall(r"[^\W\d_]+", (text or "").lower()))


def overlap(a, b):
    a, b = words(a), words(b)
    return len(a & b) / len(a | b) if a and b else 0.0


def norm(text):
    return " ".join((text or "").lower().split())


def signature(lexeme):
    """What tells two homographs of one part of speech apart: gender and the first pronunciation."""
    ipa = ((lexeme.get("pronunciations") or [{}])[0].get("ipa") or "").replace(".", "").replace(" ", "")
    return ((lexeme.get("grammar") or {}).get("gender"), ipa)


def group(lexeme):
    return (lexeme.get("pos"), (lexeme.get("lemma") or "").lower())


def lexeme_id(lang, headword, lexeme, homograph):
    pos, lemma = group(lexeme)
    return str(uuid.uuid5(NAMESPACE, f"lexeme|{lang}|{headword.lower()}|{pos}|{lemma}|{homograph}"))


def sense_id(lexeme_uuid, definition):
    return str(uuid.uuid5(NAMESPACE, f"sense|{lexeme_uuid}|{norm(definition)}"))


def dotted(ipa):
    """The transcription with a dot before every stress mark that stands inside a word, and none where no syllable
    can end: right after a stress mark (/bras.ˈ.lɛt/), or after the tie that joins two words into one syllable
    (/f‿.ˈta.kʲim/, which this rule itself wrote until 27 December 2026)."""
    if not isinstance(ipa, str):
        return ipa
    ipa = re.sub(r"(?<=[ˈˌ‿])\.", "", ipa)
    return re.sub(r"(?<=[^/.\s\-‿])(?=[ˈˌ])", ".", ipa)


ITALIAN_CONSONANTS = "pbtdkɡfvszʃmnɲlʎr"


def italian_doubles(ipa):
    """An Italian double consonant written twice with the syllable boundary between, however it was written:
    /ˈfatːo/, /ˈfatː.o/ and /ˈfatto/ are /ˈfat.to/; /ˈpitsːa/ and /ˈpittsa/ are /ˈpit.tsa/; /proɡraˈmːare/ has
    the stress mark after the boundary, /proɡram.ˈmare/."""
    if not isinstance(ipa, str):
        return ipa
    ipa = re.sub(r"\.?([ˈˌ]?)(ts|dz|tʃ|dʒ)ː\.?", lambda m: f"{m[2][0]}.{m[1]}{m[2]}", ipa)
    ipa = re.sub(rf"\.?([ˈˌ]?)([{ITALIAN_CONSONANTS}])ː\.?", lambda m: f"{m[2]}.{m[1]}{m[2]}", ipa)
    return re.sub(rf"([{ITALIAN_CONSONANTS}])(?=\1)", r"\1.", ipa)


SOUND_FIXES = ("double consonants rewritten", "ll of Spain rewritten", "symbols outside the list rewritten", "syllable dots added")
# A sound written with a symbol the language's list does not have, where the list has one for the same sound: a
# letter of another alphabet that looks the same, a narrower symbol than the dictionary writes, a mark it leaves out.
# In order; a pattern is a regular expression. Nothing here chooses between two sounds.
_PL_CONS = "pbtdkɡfvszʂʐɕʑxmnɲŋlrjw"
# (what is written, what the list writes) and, for a rewrite that is right only for some words, what the spelling of
# the word must show for it (a blind second reading, GPT Astra on 25 December 2026, named the ones that need it)
LISTED_SOUNDS = {
    "pl": ((r"ɘ", "ɨ"), (r"ʈ͡ʂ", "t͡ʂ"), (r"ɖ͡ʐ", "d͡ʐ"), (r"\u032a", ""), (r"р", "r"), (r"c", "kʲ"), (r"ɟ", "ɡʲ"),
           (r"e", "ɛ"), (r"o", "ɔ"), (r"g", "ɡ"), (r"u\u032f", "w"), (r"i\u032f", "j"), (r"\u032f", ""),
           (rf"([{_PL_CONS}])ː", r"\1\1", r"(\w)\1")),
    "nl": ((r"g", "ɡ"), (r"е", "e"), (r"χ", "x"), (r"ɵ", "ʏ"), (r"ʊ", "u", r"oe"), (r"ᵊ", ""), (r"ɕ", "ʃ", r"ti[eo]"), (r"\u0361", ""), (r"β\u031e?", "ʋ"),
           (r"h", "ɦ"), (r"ʌu", "ɑu"), (r"ɔu", "ɑu", r"ou|au"), (r"\u032f", ""), (r"c", "tj", r"[td]j"),
           (r"(?<=[^/.ˈˌ\s])ʔ", "."), (r"ʔ", ""), (r"\u0329", ""),
           # the short vowels have symbols of their own (ɑ ɛ ɔ ʏ): a, e, o, ø standing alone are the long ones
           (r"([aeoø])(?![ːiuy\u0303])", r"\1ː")),
    "uk": ((r"\u2060", ""), (r"ɑ", "a"), (r"g", "ɡ"), (r"\u0361", ""), (r"u\u032f", "ʋ", r"в"), (r"i\u032f", "j", r"й"), (r"o", "ɔ"), (r"ɐ", "a"),
           (r"ɫ", "l"), (r"ʊ", "u"), (r"w", "ʋ", r"в"), (r"ɸ", "f", r"ф")),
}


def listed_sounds(lang, text, word=""):
    for pattern, to, *shown in LISTED_SOUNDS.get(lang, ()):
        if not shown or re.search(shown[0], word.lower()):
            text = re.sub(pattern, to, text)
    return text


def settle_sounds(lang, lexeme):
    """Put a lexeme's transcriptions in the form the dictionary prints, by rules that need no judgement: an
    Italian double consonant written twice, the ll of Spain as most of Spain says it, and a syllable dot before
    every stress mark inside a word. Says how many transcriptions each rule changed."""
    changed = Counter()

    def settle(variety, ipa):
        if not isinstance(ipa, str):
            return ipa
        steps = ((lang == "it", italian_doubles), (variety == "es-ES", lambda text: text.replace("ʎ", "ʝ")),
                 (lang in LISTED_SOUNDS, lambda text: listed_sounds(lang, text, lexeme.get("lemma") or "")), (True, dotted))
        for (applies, rule), name in zip(steps, SOUND_FIXES):
            if applies and rule(ipa) != ipa:
                ipa, changed[name] = rule(ipa), changed[name] + 1
        return ipa

    for spoken in lexeme.get("pronunciations") or []:
        if "ipa" in spoken:
            spoken["ipa"] = settle(spoken.get("variety"), spoken["ipa"])
    if lang == "nl":  # Belgium's w is the same sound of the language as the Netherlands' ʋ: one symbol where that is all that differs
        said = {p.get("variety"): p for p in lexeme.get("pronunciations") or [] if isinstance(p.get("ipa"), str)}
        if set(said) == {"nl-NL", "nl-BE"} and "w" in said["nl-BE"]["ipa"] and said["nl-BE"]["ipa"].replace("w", "ʋ") == said["nl-NL"]["ipa"]:
            said["nl-BE"]["ipa"] = said["nl-NL"]["ipa"]
            changed[SOUND_FIXES[2]] += 1
    for form in lexeme.get("forms") or []:
        for variety, ipa in list((form.get("ipa") or {}).items()):
            form["ipa"][variety] = settle(variety, ipa)
    return changed


STRESS_MARK = "\u0301"  # the acute a reading of Russian or Ukrainian carries, never the spelling itself


def plain_forms(lexeme):
    """A form written with its stress mark (го́да) is the form without it, and the mark belongs to its reading.
    Says how many forms it put right."""
    changed = 0
    for form in lexeme.get("forms") or []:
        text = form.get("form") or ""
        if STRESS_MARK in text:
            form.setdefault("reading", text)
            form["form"] = text.replace(STRESS_MARK, "")
            changed += 1
    return changed


READING_VOWELS = {"ru": "аеёиоуыэюя", "uk": "аеєиіїоуюя"}


def letters(text):
    """A spelling as its letters, each with whether it carries the stress mark: [(letter, stressed)]. A letter keeps
    the marks that make it the letter it is (й, ї, ё), and the acute is the stress whatever it was typed on,
    also when it came inside one character (the Latin í)."""
    found = []
    for ch in unicodedata.normalize("NFD", text):
        if ch == STRESS_MARK and found:
            found[-1][1] = True
        elif unicodedata.combining(ch) and found:
            found[-1][0] += ch
        else:
            found.append([ch, False])
    return [(unicodedata.normalize("NFC", letter), stressed) for letter, stressed in found]


def own_reading(lang, spelling, reading):
    """A stressed spelling as it should stand, or None when it cannot be told. It is the word's own spelling with
    the stress marked (ме́бель beside мебель). Where its letters are others and as many (a Latin í or "ov" typed
    into a Ukrainian word, е for є, диви́тись beside дивитися), it is rebuilt from the spelling with the mark on the
    same letter, if that letter is a vowel and no more than two letters differ. A reading of another length or
    with more letters changed (bordò beside bordeaux, ходи́в beside ходити) is another word or a respelling, and is
    left for an eye. Italian marks its stress with an accent
    that is part of the letter, so there only the letters are compared."""
    if lang not in READING_VOWELS:
        bare = lambda t: "".join(ch for ch in unicodedata.normalize("NFD", t) if not unicodedata.combining(ch)).lower()  # noqa: E731
        return unicodedata.normalize("NFC", reading) if bare(reading) == bare(spelling) else None
    read, spelt = letters(reading), letters(spelling)
    same = lambda a, b: a.lower().replace("ё", "е") == b.lower().replace("ё", "е")  # noqa: E731
    if len(read) == len(spelt) and all(same(a, b) for (a, _), (b, _) in zip(read, spelt)):
        return unicodedata.normalize("NFC", reading)
    stressed = [i for i, (_, mark) in enumerate(read) if mark]
    if len(read) != len(spelt) or not stressed or any(spelt[i][0].lower() not in READING_VOWELS[lang] for i in stressed) \
            or sum(not same(a, b) for (a, _), (b, _) in zip(read, spelt)) > 2:  # more than two other letters: another word
        return None
    return "".join(letter + (STRESS_MARK if i in stressed else "") for i, (letter, _) in enumerate(spelt))


def stressed_spellings(lexeme):
    """(the thing that holds a stressed spelling, the spelling it is of) for the lexeme's readings and its forms'."""
    for said in lexeme.get("pronunciations") or []:
        if said.get("reading") and said.get("notation") in (None, "stress"):
            yield said, said.get("spelling") or lexeme.get("lemma") or ""
    for form in lexeme.get("forms") or []:
        if form.get("reading") and form.get("form"):
            yield form, form["form"]


def settle_readings(lang, lexeme):
    """Puts right the stressed spellings own_reading can rebuild. Says how many."""
    changed = 0
    for holder, spelling in stressed_spellings(lexeme) if lang in READING_VOWELS else ():
        own = own_reading(lang, spelling, holder["reading"])
        if own and own != holder["reading"]:
            holder["reading"] = own
            changed += 1
    return changed


SETTLED = OUT / "review-settle"  # the decisions of settle_v4.py: a second look at a fact the sources contradict
_settled = {}


def settled(lang):
    """headword -> the changes a second look decided on and the sources then confirmed. Nothing else is applied."""
    if lang not in _settled:
        # A fact asked about twice has the answer to the later question: the instructions changed, or another
        # dictionary came to contradict it too (settle_v4.answers asks again then), or simply the later hour.
        # The file names say nothing of the order: they end in the question's hash.
        latest = {}
        for path in sorted((SETTLED / lang).glob("*.json")):
            try:
                answer = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            for d in answer.get("decisions") or []:
                key = (answer.get("headword"), d.get("fact"), d.get("lexeme"), d.get("variety"), d.get("was"))
                order = (answer.get("settle_version") or "", d.get("sources") or 1, answer.get("at") or "")
                if key not in latest or order >= latest[key][0]:
                    latest[key] = (order, d)
        found = defaultdict(list)
        for (headword, *_), (_, d) in latest.items():
            if d.get("verdict") in ("change", "add") and d.get("verified"):
                found[headword].append(d)
        _settled[lang] = found
    return _settled[lang]


REVIEWED = OUT / "review-loop"  # the outcomes of review_v4.py: what a second model found and the writer or a third model upheld
_reviewed = {}


def reviewed(lang):
    """headword -> the outcomes of the review loop, each for the written entry it names: one without operations
    still says the entry was read."""
    if lang not in _reviewed:
        found = defaultdict(list)
        for path in sorted((REVIEWED / lang).glob("*.outcome.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if record.get("raw_sha"):
                found[record.get("headword")].append(record)
        _reviewed[lang] = found
    return _reviewed[lang]


def read_frames(lang, lexeme):
    """Each frame a program can rely on, as its parts: what the reader's text is matched against."""
    for sense in lexeme.get("senses") or []:
        read = [{"frame": frame, "parts": frame_parts(lang, lexeme.get("lemma") or "", frame, names(lexeme))}
                for frame in sense.get("frames") or [] if not unread(lang, lexeme.get("lemma") or "", frame, names(lexeme))]
        sense.pop("patterns", None)
        if read:
            sense["patterns"] = read


def reviewed_into(lang, raw, meta, records, previous=None, duplicates=None, phrases=None):
    """(the written entry with the review loop's patches in it, its meta with what the review came to, how many
    findings were mended). records are the outcomes of the word (reviewed); only the ones made for this written
    text count, and without one the entry and the meta come back as they are.

    The patches go into the entry's own file, as every other change to an entry does (the owner, 25 December
    2026; until then ingest applied them to the clean entry at every run, so the file never held what was served,
    and a rule that changed the file dropped them without a word). They are applied to the entry as the review
    loop was shown it (the clean entry of this text, lexemes written under another headword included), finding by
    finding: one whose places no longer hold what it saw is left out whole, and counted open. What they wrote
    then passes the rules like anything a writer wrote (in_place.shaped), and a sense or lexeme they added gets
    its identifier (identified). Once a patch is in the file the text is another one, so the outcome is not
    applied again; what became of the review is kept in the entry's meta ("review"), with the text it holds for
    ("of"): clean_entry publishes it, and calls it outdated once the file has been changed since."""
    import in_place
    from entry_patch import PatchError, apply_ops, sha_of

    raw_sha = raw_sha_of(raw)
    mine = [record for record in records or [] if record.get("raw_sha") == raw_sha]
    if not mine:
        return raw, meta, 0
    shown = clean_entry(lang, raw, {key: value for key, value in meta.items() if key != "review"}, previous, review=False)
    read_as = sha_of(shown)
    own = [index for index, lexeme in enumerate(raw.get("lexemes") or []) if is_own(raw["headword"], lexeme)]
    place = {lexeme["id"]: index for lexeme, index in zip(shown["lexemes"], own)}
    doc, done = {"language": lang, "headword": raw["headword"], "lexemes": shown["lexemes"]}, []
    for record in mine:
        taken = []
        for n in sorted({op["n"] for op in record.get("ops") or []}):
            try:
                apply_ops(doc, taken + [op for op in record["ops"] if op["n"] == n])
            except PatchError:
                continue
            taken += [op for op in record["ops"] if op["n"] == n]
            done.append((record.get("entry_sha"), n))
        if taken:
            doc["lexemes"] = apply_ops(doc, taken)["lexemes"]
    new = raw
    if done:
        new = json.loads(json.dumps(raw))
        old, lexemes, added = new.get("lexemes") or [], {}, []
        for lexeme in doc["lexemes"]:
            written = as_written(lexeme)
            index = place.get(lexeme.get("id"))
            if index is None:
                added.append(written)  # a lexeme a patch added: it has no identifier yet
                continue
            if not old[index].get("id"):  # written under another headword: the identifier was the review's view of it
                written = unidentified({"lexemes": [written]})["lexemes"][0]
            lexemes[index] = old[index] if written == old[index] else written
        new["lexemes"] = [lexemes.get(index, lexeme) for index, lexeme in enumerate(old) if index not in own or index in lexemes] + added
        new = identified(lang, in_place.shaped(lang, new, phrases)[0], previous, duplicates)
    stamp = review_stamp(mine, read_as, done)
    return new, {**meta, "review": {**stamp, "of": raw_sha_of(new)}}, len(done)


def as_written(lexeme):
    """A lexeme of a clean entry as a written file holds it: a form names its senses by their number, and the
    frames are not read into parts."""
    new = json.loads(json.dumps(lexeme))
    senses = new.get("senses") or []
    number = {sense.get("id"): n for n, sense in enumerate(senses, 1) if sense.get("id")}
    for sense in senses:
        sense.pop("patterns", None)
    for at, form in enumerate(new.get("forms") or []):
        if isinstance(form, dict) and "sense_ids" in form:
            numbers = sorted({number[uid] for uid in form["sense_ids"] if uid in number})
            new["forms"][at] = {("senses" if key == "sense_ids" else key): (numbers if key == "sense_ids" else value)
                                for key, value in form.items() if key != "sense_ids" or numbers}
    return new


def review_stamp(mine, entry_sha, mended):
    """What an entry says of its review, from the outcomes made for its written text (mine): who read, answered and
    ruled, how many findings there were and what became of them. The outcome is "clean" when nothing is left to do
    and nothing was changed, "mended" when what held was put right, "open" when a finding waits for an answer, a
    ruling or a patch that could be applied, and "outdated" when the review was of this written text before a rule
    of ingest changed the entry it read. It is the pipeline's own, like source: readers of entries are not shown it."""
    record = next((r for r in mine if r.get("entry_sha") == entry_sha), mine[-1])
    outcomes, seats = record.get("outcomes") or [], record.get("seats") or {}
    done = {n for sha, n in mended if sha == record.get("entry_sha")}
    dismissed = sum(o.get("end") == "dismissed" for o in outcomes)
    left = len(outcomes) - len(done) - dismissed
    stamp = {"loop": record.get("loop_version"), "at": record.get("at"), "entry_sha": record.get("entry_sha"),
             "reader": seats.get("reader"), "writer": seats.get("writer"), "judge": seats.get("judge"),
             "findings": len(outcomes), "mended": len(done), "dismissed": dismissed, "open": left,
             "outcome": "outdated" if record.get("entry_sha") != entry_sha else "open" if left else "mended" if done else "clean"}
    changes = [{"fault": o.get("fault"), "where": o.get("where")} for o in outcomes if o.get("n") in done]
    return {**stamp, **({"changes": changes} if changes else {})}


def kept(lang):
    """headword -> the facts a second look left as written: (fact, lexeme, variety, value, how many sources differ)."""
    found = defaultdict(set)
    for path in sorted((SETTLED / lang).glob("*.json")):
        try:
            answer = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        for d in answer.get("decisions") or []:
            if d.get("verdict") == "keep":
                found[answer.get("headword")].add((d.get("fact"), d.get("lexeme"), d.get("variety"), d.get("was"), d.get("sources") or 1))
    return found


def apply_decisions(lang, entry, decisions):
    """Sets each decided fact where the entry still has the value the decision was made about, so that a decision
    never lands on an entry written again since.
    Says how many facts it set. Only in_place.current calls this, on the written entry: the decided fact is in
    the word's own file, and the clean copy is derived from that."""
    done = 0
    lexemes = entry.get("lexemes") or []
    for decision in decisions:
        if not 0 <= decision.get("lexeme", -1) < len(lexemes) or not decision.get("now"):
            continue
        lexeme = lexemes[decision["lexeme"]]
        if decision["fact"] == "gender":
            if (lexeme.get("grammar") or {}).get("gender") == decision["was"]:
                lexeme["grammar"]["gender"] = decision["now"]
                done += 1
        elif decision["fact"] == "plural":
            forms = lexeme.get("forms") or []
            for place, form in enumerate(forms):
                if form.get("form") == decision["was"] and (form.get("features") or {}).get("Number") == "Plur":
                    if decision.get("verdict") == "add":  # a second accepted plural, beside the one written
                        if not any(f.get("form") == decision["now"] for f in forms):
                            forms.insert(place + 1, {"form": decision["now"], "features": dict(form["features"])})
                            done += 1
                        break
                    form["form"] = decision["now"]
                    for key in ("reading", "ipa"):  # they were the old form's
                        form.pop(key, None)
                    done += 1
        elif decision["fact"] == "stress of a form":  # witness.FORM_STRESS: the mark moves, the letters stay
            bare = lambda text: unicodedata.normalize("NFC", text or "").replace("\u0301", "")  # noqa: E731
            for form in (lexeme.get("forms") or []) if bare(decision["now"]) == bare(decision["was"]) else ():
                if form.get("reading") == decision["was"]:
                    form["reading"] = decision["now"]
                    # its transcription was said with the old stress: the new one where the decision gives it and the
                    # form is transcribed for one variety, none otherwise
                    if re.fullmatch("/.+/", decision.get("ipa") or "") and len(form.get("ipa") or {}) == 1:
                        form["ipa"] = {variety: decision["ipa"] for variety in form["ipa"]}
                    else:
                        form.pop("ipa", None)
                    done += 1
        elif decision["fact"] == "word accent":  # witness.ACCENT: 1 or 2, on the pronunciation it was asked of
            for said in (lexeme.get("pronunciations") or []) if decision["now"] in ("1", "2") else ():
                if said.get("variety") == decision.get("variety") and said.get("ipa") == decision.get("of") and str(said.get("accent") or "none") == decision["was"]:
                    said["accent"] = int(decision["now"])
                    done += 1
        elif decision["fact"] == "transcription of a form":  # settle_v4.FORM_FOLLOWS: a form the corrected word left behind
            for form in lexeme.get("forms") or []:
                said = form.get("ipa")
                if isinstance(said, dict) and said.get(decision.get("variety")) == decision["was"]:
                    said[decision["variety"]] = decision["now"]
                    done += 1
        else:  # a transcription: its sounds or its stressed syllable
            for said in lexeme.get("pronunciations") or []:
                if said.get("variety") == decision.get("variety") and said.get("ipa") == decision["was"]:
                    said["ipa"] = decision["now"]
                    if decision.get("reading"):
                        said["reading"] = decision["reading"]
                    done += 1
            # A form spelt as the word itself (the nominative, the row of every case of a noun that does not
            # change) is the same word said the same way: where it was transcribed as the word was, it is
            # transcribed as the word is now. Whether the word's own line still has the old value is no matter:
            # an entry corrected before this was written has the form left behind.
            for form in lexeme.get("forms") or []:
                said = form.get("ipa")
                if form.get("form") == lexeme.get("lemma") and isinstance(said, dict) and said.get(decision.get("variety")) == decision["was"]:
                    said[decision["variety"]] = decision["now"]
                    done += 1
            settle_sounds(lang, lexeme)
    return done


def settle_defaults(lexeme):
    """A grammar value the lexeme states for the whole word although one of its senses states another (Count for
    the word, Mass for its fourth sense) is the value of the other senses only: it is moved to each sense that
    states none, and the word no longer claims it. Nothing the writer said is lost. A word-level value that
    already allows both (Both, both, true), which the senses only narrow, stays. Says how many values moved."""
    whole, senses = lexeme.get("grammar") or {}, lexeme.get("senses") or []
    moved = 0
    for key in [k for k in whole if k not in ("note", "by_variety", "mainly", "often", "sometimes") and whole[k] not in ("Both", "both", True)]:
        stated = [(s.get("grammar") or {}).get(key) for s in senses]
        if any(v is not None and v != whole[key] for v in stated):
            # "mainly", "often" or "sometimes" goes with the value it qualifies
            hedged = next((level for level in ("mainly", "often", "sometimes") if key in (whole.get(level) or [])), None)
            for sense, own in zip(senses, stated):
                if own is None:
                    sense["grammar"] = {key: whole[key], **(sense.get("grammar") or {})}
                    if hedged:
                        sense["grammar"][hedged] = sorted(set(sense["grammar"].get(hedged) or []) | {key})
            del whole[key]
            if hedged:
                whole[hedged] = [k for k in whole[hedged] if k != key]
                if not whole[hedged]:
                    del whole[hedged]
            moved += 1
    if "grammar" in lexeme and not whole:
        del lexeme["grammar"]
    return moved


# In a frame the open places for a person and a thing are written one way per language: sb and sth; jmd. jmdn. jmdm.
# jmds. and etw., as Duden and the reviewed German examples write them; qqn and qqch; alguien and algo; qcn and qcs;
# alguém and algo. The writers also used the abbreviations of other dictionaries (German jdn and jdm, Italian qc, qn,
# qlco and qlcu, French qch), so that Italian wrote "something" four ways. An abbreviation is never a word of the
# phrase, so it is rewritten; the full word (etwas, qualcosa, quelqu'un) is left alone, because it can be one
# ("etwas dagegen haben"). An open clause is three full stops, as the examples have it.
FRAME_PLACES = {
    "en": {"sb.": "sb", "smb": "sb", "smb.": "sb", "sth.": "sth", "smth": "sth", "smth.": "sth"},
    "de": {"jdn": "jmdn.", "jdn.": "jmdn.", "jmdn": "jmdn.", "j-n": "jmdn.", "jdm": "jmdm.", "jdm.": "jmdm.", "jmdm": "jmdm.", "j-m": "jmdm.",
           "jds": "jmds.", "jds.": "jmds.", "jmds": "jmds.", "j-s": "jmds.", "jd": "jmd.", "jd.": "jmd.", "jmd": "jmd.", "etw": "etw."},
    "fr": {"qn": "qqn", "qn.": "qqn", "qqn.": "qqn", "qch": "qqch", "qch.": "qqch", "qqch.": "qqch"},
    "es": {"algn": "alguien", "algn.": "alguien"},
    "it": {"qn": "qcn", "qn.": "qcn", "qlcu": "qcn", "qlcu.": "qcn", "qcn.": "qcn",
           "qc": "qcs", "qc.": "qcs", "qlco": "qcs", "qlco.": "qcs", "qcs.": "qcs"},
    "sv": {"ngn.": "ngn", "ngt.": "ngt", "ngns.": "ngns", "nån": "ngn", "nåt": "ngt", "någon": "ngn", "något": "ngt", "någons": "ngns"},
}
FRAME_PLACE = {lang: re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(v) for v in sorted(table, key=len, reverse=True)) + r")(?![\w.])")
               for lang, table in FRAME_PLACES.items()}


def settle_frames(lang, lexeme):
    """Write the open places of every frame the one way the language has, and an open clause as three full stops.
    A frame that becomes the same as another of its sense is dropped. Says how many frames changed."""
    changed = 0
    for sense in lexeme.get("senses") or []:
        frames = []
        for frame in sense.get("frames") or []:
            new = frame.replace("…", "...")
            if lang in FRAME_PLACE:
                new = FRAME_PLACE[lang].sub(lambda m: FRAME_PLACES[lang][m.group(0)], new)
            changed += new != frame
            if new not in frames:
                frames.append(new)
        if frames:
            sense["frames"] = frames
    return changed


# What shows that a frame has an open place: the abbreviations above and the full words they stand for, the names of
# kinds of word and of cases, a reflexive pronoun, and what every language uses (a plus sign, three full stops, 〜, a
# letter standing for a thing). It is generous on purpose: what it takes for a pattern stays where the writer put it.
OPEN_PLACES = {
    "nl": "iemand|iets|iemands|ergens", "pl": "ktoś|kogoś|komuś|kimś|coś|czegoś|czemuś|czymś|gdzieś|dokądś|skądś",
    "sv": "ngn|ngt|ngns|sig|inf|adj|adv|subst",
    "tr": "biri|birini|birine|birinde|birinden|biriyle|birinin|bir şey|bir şeyi|bir şeye|bir şeyde|bir şeyden|bir şeyle|bir şeyin|"
          "bir yer|bir yere|bir yerde|bir yerden|yapmak|yapmayı|yapmaya|yapmaktan|kendini|kendine",
    "ko": "…", "zh": "…",
    "en": "sb|sb's|sth|one's|your|yourself|oneself|somebody|someone|something|do|doing|adj|adv|noun|number|clause",
    "de": r"jmd\.|jmdn\.|jmdm\.|jmds\.|etw\.|etwas|jemand|jemanden|jemandem|jemandes|sich|Akk|Dat|Gen|Nom|Inf|Adj|Adv|irgendwo|irgendwohin",
    "fr": "qqn|qqch|quelqu'un|quelqu’un|quelque chose|se|s'|s’|inf|infinitif|subj|subjonctif|ind|indicatif|nom|adj|adjectif|adverbe|nombre",
    "es": "alguien|algo|se|inf|infinitivo|subj|subjuntivo|ind|indicativo|sust|sustantivo|adj|adjetivo|adverbio|cantidad|número",
    "it": "qcn|qcs|qualcuno|qualcosa|inf|infinito|cong|congiuntivo|ind|indicativo|nome|sost|sostantivo|agg|aggettivo|avverbio",
    "pt": "alguém|algo|alguma coisa|se|inf|infinitivo|subj|subjuntivo|conj|conjuntivo|ind|indicativo|subst|substantivo|nome|adj|adjetivo|oração",
    "ru": "кто|кого|кому|кем|ком|что|чего|чему|чем|чём|куда|где|откуда|когда|как|какой|какого|какому|каким|каком|сколько|чей|"
          "инф|сущ|прил|глагол|Gen|Acc|Dat|Ins|Prep|Nom|кого-л|что-л|кого-либо|что-либо|чего-либо|кому-либо|чем-либо",
    "uk": "хто|кого|кому|ким|кім|що|чого|чому|чим|чім|куди|де|звідки|коли|як|який|якого|якому|яким|скільки|чий|"
          "інф|ім|прикм|дієслово|Gen|Acc|Dat|Ins|Loc|Nom|кого-н|що-н|кого-небудь|що-небудь",
    "ja": "名詞|動詞|形容詞|数詞",
}
# A frame that ends in the word a clause opens with is open too: "ask if", "wissen, dass", "savoir si".
OPEN_CLAUSE = {
    "en": "that|if|whether|what|how|why|who|where|when|which", "de": "dass|ob|was|wie|wer|wo|warum|wann",
    "fr": "que|si|comment|pourquoi|où|quand|qui", "es": "que|si|cómo|qué|dónde|cuándo|quién|por qué",
    "it": "che|se|come|perché|dove|quando|chi", "pt": "que|se|como|onde|quando|quem|porque",
}


CLAUSE_OPENERS = {**OPEN_CLAUSE, "ru": "что|чтобы|как|ли|будто", "uk": "що|щоб|як|чи|ніби", "sv": "att|om|hur|vad|varför", "tr": "ki|diye",
                  "pl": "że|żeby|aby|czy|jak", "nl": "dat|of|hoe|wat|waarom"}


def _open_place(lang):
    words = "|".join(sorted([re.escape(v) for v in FRAME_PLACES.get(lang, {})] + OPEN_PLACES[lang].split("|"), key=len, reverse=True))
    clause = rf"|(?<!\w)(?:{OPEN_CLAUSE[lang]})(?:/\w+)*\W*$" if lang in OPEN_CLAUSE else ""
    letters = "|[ABXYＡＢ]" if lang == "ja" else ""  # Japanese has no spaces to set a letter off: AはBだ
    return re.compile(r"\+|＋|\.\.\.|…|〜|～|~|（" + letters + r"|(?<![\w'’-])(?:[ABXYN]|" + words + r")(?![\w'’-])" + clause)


OPEN_PLACE = {lang: _open_place(lang) for lang in OPEN_PLACES}


MOST_COLLOCATIONS = 10  # what the shape lets a sense hold, from v4.9
MOST_FRAMES = 5
# A mark of an open place that is nothing else: an abbreviation no phrase contains as a word. Spanish and Portuguese
# "algo" and the Russian question words are words too ("por algo", "как раз"), so those languages are not judged here.
UNMISTAKABLE = {"en": {"sb", "sth", "sb's"}, "de": {"jmd.", "jmdn.", "jmdm.", "jmds.", "etw."}, "fr": {"qqn", "qqch"}, "it": {"qcn", "qcs"}, "sv": {"ngn", "ngt", "ngns"}}


def is_pattern(lang, text):
    """Whether a string a writer filed as a collocation has an open place, which makes it a frame."""
    if lang == "ja":
        return "〜" in text or "～" in text
    marks = UNMISTAKABLE.get(lang, set())
    return any(part in marks for token in text.split() for part in token.rstrip(",;:").split("/"))


def sort_frames(lang, lexeme):
    """A frame is a pattern with an open place (depend on sth). What the writers before v4.8 also put there, the
    word's usual company and its set phrases (heavy rain, in the lead), is moved to the sense's collocations, up
    to the ten a sense holds; the rest stays. One word alone (suicidarse, 勉強する) is the form of a pattern and
    stays too. A collocation with an unmistakable open place goes the other way. Says how many moved."""
    if lang not in OPEN_PLACE:
        return 0
    lemma, moved = lexeme.get("lemma") or "", 0
    for k, sense in enumerate(lexeme.get("senses") or []):
        frames, company, before = [], list(sense.get("collocations") or []), moved
        for frame in sense.get("frames") or []:
            one_word = " " not in frame.strip()
            if lang in {"ja", "zh"}:
                one_word = frame == (lemma + "する" if lang == "ja" else lemma)
            if OPEN_PLACE[lang].search(frame) or one_word or len(company) >= MOST_COLLOCATIONS:
                frames.append(frame)
            else:
                moved += 1
                if frame not in company:
                    company.append(frame)
        for pair in list(company):  # and the other way: "copy sb's style" filed as a collocation is a frame
            if is_pattern(lang, pair) and (pair in frames or len(frames) < MOST_FRAMES):
                company.remove(pair)
                moved += 1
                if pair not in frames:
                    frames.append(pair)
        if moved > before and not sense.get("frames"):
            sense = {**{k: v for k, v in sense.items() if k != "collocations"}, "frames": [], "collocations": company} if "cefr" not in sense else {
                k2: v2 for k, v in sense.items() for k2, v2 in ((k, v), *((("frames", []),) if k == "cefr" else ()))}
        if moved > before:
            placed = {}
            for key, value in sense.items():  # the collocations stand where the frames stood, after what is left of them
                if key == "frames":
                    placed.update({"frames": frames} if frames else {})
                    placed.update({"collocations": company} if company else {})
                elif key != "collocations":
                    placed[key] = value
            lexeme["senses"][k] = placed
    return moved


# What stands in an open place, by the word that marks it: the kinds of thing, and for a language with cases the
# cases it can be in. The studio finds a frame in a sentence by these, so they are part of the clean entry.
_P, _T = ("person",), ("thing",)
SLOTS = {
    "en": {"sb": (_P,), "sth": (_T,), "sb's": (("possessive",),), "one's": (("possessive",),), "your": (("possessive",),),
           "yourself": (("reflexive",),), "oneself": (("reflexive",),), "adj": (("adj",),), "adv": (("adv",),), "noun": (("noun",),),
           "number": (("number",),)},
    "de": {"jmd.": (_P, ("Nom",)), "jmdn.": (_P, ("Acc",)), "jmdm.": (_P, ("Dat",)), "jmds.": (_P, ("Gen",)), "etw.": (_T,),
           "sich": (("reflexive",),), "irgendwo": (("place",),), "irgendwohin": (("direction",),), "irgendwoher": (("source",),)},
    "fr": {"qqn": (_P,), "qqch": (_T,), "se": (("reflexive",),), "s'": (("reflexive",),), "s’": (("reflexive",),)},
    "es": {"alguien": (_P,), "algo": (_T,), "se": (("reflexive",),)},
    "it": {"qcn": (_P,), "qcs": (_T,)},
    "pt": {"alguém": (_P,), "algo": (_T,), "se": (("reflexive",),)},
    "ru": {"кто": (_P, ("Nom",)), "кого": (_P, ("Gen", "Acc")), "кому": (_P, ("Dat",)), "кем": (_P, ("Ins",)), "ком": (_P, ("Loc",)),
           "что": (_T, ("Nom", "Acc")), "чего": (_T, ("Gen",)), "чему": (_T, ("Dat",)), "чем": (_T, ("Ins",)), "чём": (_T, ("Loc",)),
           "куда": (("direction",),), "где": (("place",),), "откуда": (("source",),), "когда": (("time",),), "как": (("manner",),),
           "сколько": (("amount",),), "какой": (("attribute",),), "какого": (("attribute",),), "какому": (("attribute",),),
           "каким": (("attribute",),), "каком": (("attribute",),), "какая": (("attribute",),), "какую": (("attribute",),),
           "чей": (("possessive",),), "чьего": (("possessive",),)},
    "uk": {"хто": (_P, ("Nom",)), "кого": (_P, ("Gen", "Acc")), "кому": (_P, ("Dat", "Loc")), "ким": (_P, ("Ins",)), "кім": (_P, ("Loc",)),
           "що": (_T, ("Nom", "Acc")), "чого": (_T, ("Gen",)), "чому": (_T, ("Dat", "Loc")), "чим": (_T, ("Ins",)), "чім": (_T, ("Loc",)),
           "куди": (("direction",),), "де": (("place",),), "звідки": (("source",),), "коли": (("time",),), "як": (("manner",),),
           "скільки": (("amount",),)},
    "pl": {"ktoś": (_P, ("Nom",)), "kogoś": (_P, ("Gen", "Acc")), "komuś": (_P, ("Dat",)), "kimś": (_P, ("Ins", "Loc")),
           "coś": (_T, ("Nom", "Acc")), "czegoś": (_T, ("Gen",)), "czemuś": (_T, ("Dat",)), "czymś": (_T, ("Ins", "Loc")),
           "gdzieś": (("place",),), "dokądś": (("direction",),), "skądś": (("source",),), "jakoś": (("manner",),),
           "się": (("reflexive",),), "siebie": (("reflexive",), ("Gen", "Acc")), "sobie": (("reflexive",), ("Dat", "Loc")),
           "sobą": (("reflexive",), ("Ins",))},
    "nl": {"iemand": (_P,), "iets": (_T,), "iemands": (("possessive",),), "zich": (("reflexive",),), "ergens": (("place",),)},
    "sv": {"ngn": (_P,), "ngt": (_T,), "ngns": (("possessive",),), "sig": (("reflexive",),)},
    # "bir şey" and "bir yer" are one open place in two words: frame_parts joins them with BOUND before it reads
    "tr": {"biri": (_P,), "birini": (_P, ("Acc",)), "birine": (_P, ("Dat",)), "birinde": (_P, ("Loc",)), "birinden": (_P, ("Abl",)),
           "biriyle": (_P, ("Ins",)), "birinin": (_P, ("Gen",)),
           "bir\u2060şey": (_T,), "bir\u2060şeyi": (_T, ("Acc",)), "bir\u2060şeye": (_T, ("Dat",)), "bir\u2060şeyde": (_T, ("Loc",)),
           "bir\u2060şeyden": (_T, ("Abl",)), "bir\u2060şeyle": (_T, ("Ins",)), "bir\u2060şeyin": (_T, ("Gen",)),
           "bir\u2060yer": (("place",),), "bir\u2060yere": (("direction",),), "bir\u2060yerde": (("place",),), "bir\u2060yerden": (("source",),),
           "kendini": (("reflexive",),), "kendine": (("reflexive",),)},
}
BOUND = "\u2060"
# Turkish: the verb of an open place is "bir şey yapmak" in the form the word governs
TR_VERB_PLACES = {"yapmak": None, "yapmayı": "Acc", "yapmaya": "Dat", "yapmaktan": "Abl", "yapmakla": "Ins", "yapmakta": "Loc"}
# Polish and Dutch: the verb of an open place is "coś zrobić", "coś robić" and "iets doen", "iets te doen"
DO_VERB_PLACES = {"pl": {"zrobić": "inf", "robić": "inf"}, "nl": {"doen": "inf"}}
_THING = ({"slot": ["thing"]}, {"slot": ["thing"], "case": ["Acc", "Nom"]})
# What stands after a plus sign: a case, a kind of word, the mood of a clause
CASES = {"Akk": "Acc", "Dat": "Dat", "Gen": "Gen", "Nom": "Nom", "Acc": "Acc", "Ins": "Ins", "Loc": "Loc", "Prep": "Loc"}
AFTER_PLUS = {"inf": ("verb", "form", "inf"), "инф.": ("verb", "form", "inf"), "інф.": ("verb", "form", "inf"), "Inf": ("verb", "form", "inf"),
              "subj": ("clause", "mood", "subj"), "cong": ("clause", "mood", "subj"), "conj": ("clause", "mood", "subj"),
              "ind": ("clause", "mood", "ind"),
              "adj": ("adj",), "agg": ("adj",), "Adj": ("adj",), "adv": ("adv",), "Adv": ("adv",), "nom": ("noun",), "nome": ("noun",),
              "sust": ("noun",), "subst": ("noun",), "noun": ("noun",), "lieu": ("place",), "lugar": ("place",), "luogo": ("place",)}
VERB_PLACES = {"en": {"do": "inf", "doing": "ing"}}
FULL_WORD_PLACES = {"en": "somebody|someone|something", "de": "etwas|jemand|jemanden|jemandem|jemandes", "fr": "quelqu'un|quelqu’un|quelque chose",
                    "it": "qualcuno|qualcosa", "pt": "alguma coisa"}


def _slot(lang, token):
    """The open place a token is, or None: "sb/sth" is one place for a person or a thing; "кого/что" one in the accusative."""
    table = SLOTS.get(lang, {})
    marks = token.split("/")
    if not all(m in table for m in marks):
        return None
    kinds = [k for m in marks for k in table[m][0]]
    cases = [set(table[m][1]) for m in marks if len(table[m]) > 1]
    slot = {"slot": list(dict.fromkeys(kinds))}
    if cases:
        shared = set.intersection(*cases) if len(cases) == len(marks) else set()
        slot["case"] = sorted(shared or set.union(*cases))
    return slot


def split_frames(lang, lexeme):
    """One frame, one pattern, and one collocation, one phrase. A string that offers a choice of words with a slash
    ("decision on/about sth", "politically/socially aware") becomes one string for each word; a slash between two
    open places (sb/sth, кого/что) is one place and stays, and so does the word itself where it is written with a
    slash (N/A, c/o, б/у: "write N/A" is one phrase). A string with two such choices, or with one of phrases
    (" / "), is left: which words go together there is not said. Says how many strings were split."""
    split = 0
    own = {(lexeme.get("lemma") or "").lower(), *((s.get("text") or "").lower() for s in lexeme.get("spellings") or [])}
    for sense in lexeme.get("senses") or []:
        for key in ("frames", "collocations"):
            out = []
            for text in sense.get(key) or []:
                tokens = text.split(" ")
                choices = []
                for i, token in enumerate(tokens):
                    core = token.rstrip(",;:")
                    words = core.split("/")
                    if (len(words) > 1 and all(words) and core.lower() not in own
                            and not any(w in SLOTS.get(lang, {}) or not w[0].isalpha() for w in words)):
                        choices.append((i, [w + token[len(core):] for w in words]))
                if len(choices) == 1 and "(" not in text and lang != "ja":
                    i, words = choices[0]
                    split += 1
                    for word in words:
                        one = " ".join(tokens[:i] + [word] + tokens[i + 1:])
                        if one not in out:
                            out.append(one)
                elif text not in out:
                    out.append(text)
            if out:
                sense[key] = out[:5] if key == "frames" else out
    return split


# Sub-region UN M.49 codes writers occasionally emit that map to one of the 9 areas the
# backend and clients list in EntrySchema.UN_REGIONS / UN_AREAS.
UN_SUBREGION_FALLBACK = {"034": "142", "030": "142", "035": "142", "143": "142", "145": "142"}


def normalize_regions(lang, lexeme):
    """Map unsupported UN M.49 sub-regions (e.g. en-034 Southern Asia) to their parent area (en-142)."""
    for sense in lexeme.get("senses") or []:
        regions = sense.get("regions") or []
        if not regions:
            continue
        out = []
        seen = set()
        for item in regions:
            tag = item.get("variety") if isinstance(item, dict) else item
            if isinstance(tag, str) and "-" in tag:
                prefix, area = tag.split("-", 1)
                if prefix == lang and area in UN_SUBREGION_FALLBACK:
                    mapped = f"{prefix}-{UN_SUBREGION_FALLBACK[area]}"
                    item = {**item, "variety": mapped} if isinstance(item, dict) else mapped
            key = (item.get("variety"), item.get("extent")) if isinstance(item, dict) else item
            if key not in seen:
                seen.add(key)
                out.append(item)
        sense["regions"] = out


def normalize_components(lexeme):
    parts = lexeme.get("components")
    if not isinstance(parts, list):
        return
    for part in parts:
        if not isinstance(part, dict):
            continue
        for key in ("inflection", "role"):
            value = part.get(key)
            if value in ("head", "agrees", "fixed") and part.get("inflects", value) == value:
                part["inflects"] = part.pop(key)


def _is_head(lemma, token):
    lemma, token = lemma.lower(), token.lower().strip(",;:()")
    if "'" in token or "’" in token:  # l'hôpital, d'accord, dell'arte: the word after the elided one
        token = re.split(r"['’]", token)[-1] or token
    stem = lemma[: max(3, len(lemma) - 3)]
    return bool(token) and (token == lemma or (len(stem) >= 3 and token.startswith(stem)) or (len(lemma) < 3 and token.startswith(lemma)))


def names(lexeme):
    """Every way the lexeme's word is written: its lemma, its other spellings and, for Japanese, its readings
    (つらい for 辛い), any of which may stand for it in a frame."""
    found = [lexeme.get("lemma") or ""]
    found += [sp.get("text") for sp in lexeme.get("spellings") or [] if isinstance(sp, dict) and sp.get("text")]
    found += [p["reading"] for p in lexeme.get("pronunciations") or [] if p.get("notation") == "kana" and p.get("reading")]
    return list(dict.fromkeys(n for n in found if n))


def frame_parts(lang, lemma, frame, also=()):
    """A frame as a program reads it: the headword, the words fixed around it and the open places, in order.
      "decision on sth"        [{"head": "decision"}, {"word": "on"}, {"slot": ["thing"]}]
      "warten auf + Akk"       [{"head": "warten"}, {"word": "auf"}, {"slot": ["any"], "case": ["Acc"]}]
      "платить кому за что"    [{"head": "платить"}, {"slot": ["person"], "case": ["Dat"]}, {"word": "за"}, {"slot": ["thing"], "case": ["Acc", "Nom"]}]
      "afford to do sth"       [{"head": "afford"}, {"slot": ["verb"], "form": "to-inf"}]
      "take care of sb"        [{"head": "take care"}, {"word": "of"}, {"slot": ["person"]}]
    Japanese is written without spaces, so its frame is cut at the open places only and the piece with the headword
    is the head. Nothing is guessed: a token that is not a known mark of an open place is a word."""
    if lang == "ja":
        stems = [n[:-1] if len(n) > 1 and "\u3041" <= n[-1] <= "\u3096" else n for n in (lemma, *also)]
        parts = []
        for piece in re.split(r"([〜～])", frame):
            if piece in ("〜", "～"):
                parts.append({"slot": ["any"]})
            elif piece:
                parts.append({"head": piece} if any(st in piece for st in stems) and not any("head" in p for p in parts) else {"word": piece})
        return parts
    if lang == "tr":
        frame = re.sub(r"(?<!\w)bir (?=(?:şey|yer)\w*)", "bir" + BOUND, frame)
    tokens = [t for t in re.sub(r"(?<=\w)\.\.\.", " ...", re.sub(r"[()]", " ", frame).replace("…", "...")).split() if t]
    several = [n.lower().split() for n in (lemma, *also) if " " in n.strip()]
    parts, i = [], 0
    while i < len(tokens):
        raw = tokens[i]
        token = raw.rstrip(",;:")
        slot = _slot(lang, token)
        whole = next((w for w in several if [t.rstrip(",;:").lower() for t in tokens[i:i + len(w)]] == w), None)
        if whole and not any("head" in p for p in parts):  # "take care of sb", "birine teşekkür etmek": a headword
            parts.append({"head": " ".join(t.rstrip(",;:") for t in tokens[i:i + len(whole)])})  # of several words
            i += len(whole)
            continue
        if token == "+" and i + 1 < len(tokens):
            label = tokens[i + 1].rstrip(",;:")
            if label in CASES:
                parts.append({"slot": ["any"], "case": [CASES[label]]})
            elif label.rstrip(".") in AFTER_PLUS or label in AFTER_PLUS:
                kind = AFTER_PLUS.get(label) or AFTER_PLUS[label.rstrip(".")]
                parts.append({"slot": [kind[0]], **({kind[1]: kind[2]} if len(kind) > 1 else {})})
            else:
                parts.append({"slot": ["other"], "label": label})
            i += 2
            while i < len(tokens) and tokens[i] != "+" and not _slot(lang, tokens[i].rstrip(",;:")) and not _is_head(lemma, tokens[i]) \
                    and tokens[i][:1].islower() and parts[-1]["slot"][0] in ("noun", "verb", "other"):
                parts[-1]["label"] = f"{parts[-1].get('label', label)} {tokens[i].rstrip(',;:')}"  # "+ nom pluriel", "+ inf passé"
                i += 1
            continue
        if token in CASES and parts and "slot" in parts[-1] and "case" not in parts[-1]:
            parts[-1]["case"] = [CASES[token]]  # "sich (Dat) etw. leisten": the case of the place before it
        elif token == "...":  # a clause after the word that opens one ("that ...", "что ..."); elsewhere anything ("с ... до ...")
            opener = parts and "word" in parts[-1] and re.fullmatch(CLAUSE_OPENERS.get(lang, "$^"), parts[-1]["word"].lower())
            parts.append({"slot": ["clause" if opener else "any"]})
        elif token in VERB_PLACES.get(lang, {}):
            form = VERB_PLACES[lang][token]
            if form == "inf" and parts and parts[-1] == {"word": "to"}:
                parts.pop()
                form = "to-inf"
            parts.append({"slot": ["verb"], "form": form})
            if i + 1 < len(tokens) and tokens[i + 1].rstrip(",;:") in ("sth", "sb", "sb/sth"):
                i += 1  # "do sth": the thing done belongs to the open verb
        elif (lang == "tr" and token in TR_VERB_PLACES and parts and parts[-1] == {"slot": ["thing"]} and tokens[i - 1] == "bir" + BOUND + "şey"
              and (any("head" in p for p in parts) or not any(_is_head(n, token) for n in (lemma, *also)))):
            parts[-1] = {"slot": ["verb"], "form": "inf", **({"case": [TR_VERB_PLACES[token]]} if TR_VERB_PLACES[token] else {})}
        elif (token in DO_VERB_PLACES.get(lang, {}) and any("head" in p for p in parts)
              and (parts[-1] == {"word": "te"} and parts[-2] in _THING or parts[-1] in _THING)):
            te = parts[-1] == {"word": "te"}  # "proberen iets te doen", "pozwolić komuś coś zrobić": after the headword only
            del parts[-2 if te else -1:]
            parts.append({"slot": ["verb"], "form": "te-inf" if te else DO_VERB_PLACES[lang][token]})
        elif lang == "de" and token == "etw." and [t.rstrip(",;:") for t in tokens[i + 1:i + 3]] == ["zu", "tun"]:
            parts.append({"slot": ["verb"], "form": "zu-inf"})
            i += 2
        elif slot and not (i + 1 < len(tokens) and tokens[i + 1].startswith("...") and "thing" in slot["slot"] and len(slot["slot"]) == 1):
            parts.append(slot)  # but "что ..." and "що ..." open a clause: there the word is a conjunction
        elif any(_is_head(n, token) for n in (lemma, *also)) and not any("head" in p for p in parts):
            parts.append({"head": token})
        elif token in ("A", "B", "X", "Y", "N"):
            parts.append({"slot": ["number" if token == "N" else "any"]})
        else:
            parts.append({"word": token})
        i += 1
    last = parts[-1] if parts else {}
    if lang in OPEN_CLAUSE and "word" in last and re.fullmatch(rf"(?:{OPEN_CLAUSE[lang]})(?:/\w+)*", last["word"]):
        parts.append({"slot": ["clause"]})  # "ask if", "savoir si": the clause the last word opens
    return parts


def unread(lang, lemma, frame, also=()):
    """Why a program cannot rely on a frame, or None: it has two patterns, no headword, no open place it knows, or
    an open place written as a word."""
    if "(" in re.sub(r"\((?:Akk|Dat|Gen|Nom)\)", "", frame) or "（" in frame or " / " in frame:
        return "two patterns in one"
    parts = frame_parts(lang, lemma, frame, also)
    if any("/" in p.get("word", "") for p in parts):
        return "two patterns in one"
    if not any("head" in p for p in parts):
        return "no headword"
    if lang in FULL_WORD_PLACES and re.search(rf"(?<![\w'’-])(?:{FULL_WORD_PLACES[lang]})(?![\w'’-])", frame):
        return "open place written as a word"
    if not any("slot" in p for p in parts):
        return "no open place it knows"
    return None


# The conjugation a Ukrainian or a Polish verb belongs to is read off the forms its entry lists, as school grammar
# does: Ukrainian by the ending of the 3pl (-уть, -ють: 1; -ать, -ять: 2), Polish by the 1sg and 2sg (-ę, -esz: 1;
# -ę, -isz or -ysz: 2; -am, -asz: 3; -em, -esz: 4). The handful of old verbs school grammar counts in neither
# Ukrainian conjugation (дати, їсти, -вісти, бути and their compounds) get none.
UK_OUTSIDE = re.compile(r"(?:дати|їсти|вісти|бути)(?:ся)?$")
PL_CONJUGATIONS = ((r"ę", r"esz", "1"), (r"ę", r"[iy]sz", "2"), (r"am", r"asz", "3"), (r"em", r"esz", "4"))


# Dutch verbs no forms can class: the ones the grammars set apart as irregular (zijn, hebben, the old perfects kunnen,
# mogen, moeten, willen, zullen, weten, and zeggen, doen, gaan, staan), alone or as the last part of a verb.
NL_OUTSIDE = re.compile(r"(?:zijn|hebben|kunnen|mogen|moeten|willen|zullen|weten|zeggen|doen|gaan|staan)$")


def _nl_stem(text):
    """A Dutch stem as its sounds, whatever the spelling of the syllable does to it: maak and mak-, leef and lev-,
    reis and reiz-, bak and bakk- are one stem."""
    text = re.sub(r"([aeou])\1", r"\1", text.lower())
    return re.sub(r"([b-df-hj-np-tv-xz])\1", r"\1", text).replace("v", "f").replace("z", "s")


def dutch_conjugation(lexeme):
    """weak, strong or mixed for a Dutch verb, read from the past tense singular and the past participle it lists,
    or None where they do not say: one of the two is missing or listed twice, the verb is one of the irregular ones,
    or the forms fit none of the three. Weak is a past in -de or -te on the stem of the infinitive with a participle
    in -d or -t (werkte, gewerkt); strong a past with another vowel and a participle in -en (liep, gelopen); mixed
    one of each (bakte, gebakken; vroeg, gevraagd). A separable verb is read without its particle."""
    lemma = (lexeme.get("lemma") or "").lower()
    cells = {"past": set(), "participle": set()}
    for form in lexeme.get("forms") or []:
        features = form.get("features") if isinstance(form, dict) else None
        if not isinstance(features, dict) or features.get("Tense") != "Past":
            continue
        if features.get("VerbForm") == "Part":
            cells["participle"].add((form.get("form") or "").lower())
        elif features.get("VerbForm", "Fin") == "Fin" and features.get("Mood", "Ind") == "Ind" and "Sing" in str(features.get("Number") or "").split(","):
            cells["past"].add((form.get("form") or "").lower())
    if len(cells["past"]) != 1 or len(cells["participle"]) != 1 or NL_OUTSIDE.search(lemma):
        return None
    past, participle = cells["past"].pop(), cells["participle"].pop()
    if " " in past:  # belde op, opgebeld
        past, _, particle = past.partition(" ")
        if " " in particle or not lemma.startswith(particle) or not participle.startswith(particle):
            return None
        lemma, participle = lemma[len(particle):], participle[len(particle):]
    if " " in lemma or " " in participle or not lemma.endswith("en"):
        return None
    stem = _nl_stem(lemma[:-2])
    weak_past = past.endswith(("de", "te")) and _nl_stem(past[:-2]) == stem
    told = _nl_stem(participle)
    weak_participle = told.endswith((stem + "d", stem + "t")) or (stem.endswith(("d", "t")) and told.endswith(stem))
    strong_participle = participle.endswith("en")
    strong_past = not past.endswith(("de", "te"))
    if weak_past and weak_participle:
        return "weak"
    if (weak_past and strong_participle) or (strong_past and weak_participle):
        return "mixed"
    if strong_past and strong_participle:
        return "strong"
    return None


def conjugation_by_forms(lang, lexeme):
    """Give a Ukrainian, Polish or Dutch verb the conjugation its listed forms show, where it has none. Says whether
    it did."""
    grammar = lexeme.get("grammar") if isinstance(lexeme.get("grammar"), dict) else {}
    if lang not in ("uk", "pl", "nl") or lexeme.get("pos") != "VERB" or grammar.get("conjugation"):
        return 0
    if lang == "nl":
        found = dutch_conjugation(lexeme) if lexeme.get("kind") in (None, "word") else None
        if not found:
            return 0
        lexeme["grammar"] = {**grammar, "conjugation": found}
        return 1

    def cell(person, number):
        found = {(f.get("form") or "").lower() for f in lexeme.get("forms") or [] if isinstance(f.get("features"), dict)
                 and f["features"].get("Person") == person and f["features"].get("Number") == number
                 and f["features"].get("Tense") in ("Pres", "Fut") and f["features"].get("Mood", "Ind") == "Ind"}
        return found.pop() if len(found) == 1 else ""  # two forms for one place: which one counts is not a rule's to say

    if lang == "uk":
        they = cell("3", "Plur")
        if UK_OUTSIDE.search((lexeme.get("lemma") or "").lower()) or " " in they:
            return 0
        found = "1" if re.search(r"[ую]ть(?:ся)?$", they) else "2" if re.search(r"[ая]ть(?:ся)?$", they) else None
    else:
        me, you = (re.sub(r"\s+się$", "", cell(person, "Sing")) for person in ("1", "2"))
        found = next((n for first, second, n in PL_CONJUGATIONS if re.search(first + "$", me) and re.search(second + "$", you)), None)
        if " " in me or " " in you:
            found = None
    if not found:
        return 0
    lexeme["grammar"] = {**grammar, "conjugation": found}
    return 1


def animacy_by_forms(lang, lexeme):
    """A Polish masculine noun whose accusative plural is its genitive plural is a noun for men (widzę studentów,
    lekarzy): no other noun of the language has that, so the forms the entry lists say it. Makes such a noun Hum
    where it was Anim or said nothing, and leaves a noun whose senses give their own animacy. Says whether it did."""
    grammar = lexeme.get("grammar") if isinstance(lexeme.get("grammar"), dict) else {}
    if (lang != "pl" or lexeme.get("pos") != "NOUN" or grammar.get("gender") != "Masc" or grammar.get("animacy") not in (None, "Anim")
            or any((sense.get("grammar") or {}).get("animacy") for sense in lexeme.get("senses") or [] if isinstance(sense, dict))):
        return 0

    def cell(case):
        return {(f.get("form") or "").lower() for f in lexeme.get("forms") or [] if isinstance(f.get("features"), dict)
                and case in (f["features"].get("Case") or "").split(",") and f["features"].get("Number") == "Plur"}

    if not cell("Acc") or cell("Acc") != cell("Gen"):
        return 0
    lexeme["grammar"] = {**grammar, "animacy": "Hum"}
    return 1


UK_VOWELS = "аеєиіїоуюя"


def declension_by_forms(lang, lexeme):
    """Give a Ukrainian noun the відміна its gender, its ending and its listed genitive singular show, where it names
    none: 1 for a feminine, masculine or common noun in -а or -я (мрія: мрії), 2 for a masculine noun in a consonant or
    -о and a neuter in -о, -е or -я that keeps its stem (знання: знання), 3 for a feminine noun in a consonant (ніч: ночі)
    and мати, 4 for a neuter whose stem grows (теля: теляти; ім'я: імені). The genitive must be listed and must fit: it
    is what tells знання from теля and a noun from an adjective used as one (черговий: чергового; набережна: набережної),
    which is none of the four. A noun that does not decline, one with no singular, a phrase and an abbreviation get
    none. On 25 December 2026 the rule gave the entry's own class for 10,548 of the 10,548 nouns it speaks on. Says
    whether it did."""
    grammar = lexeme.get("grammar") if isinstance(lexeme.get("grammar"), dict) else {}
    lemma = (lexeme.get("lemma") or "").replace("\u0301", "")
    gender = grammar.get("gender")
    softened = [key for level in ("mainly", "often", "sometimes") for key in grammar.get(level) or []]
    only_plural = grammar.get("number") == "Plur" and "number" not in softened  # двері, окуляри: no singular to class
    if (lang != "uk" or lexeme.get("pos") != "NOUN" or lexeme.get("kind") not in (None, "word") or grammar.get("declension")
            or grammar.get("invariable") or only_plural or gender not in ("Masc", "Fem", "Neut", "Com")
            or not re.fullmatch(r"[а-щьюяєіїґ'ʼ’-]+", lemma)):
        return 0
    genitives = {(f.get("form") or "").replace("\u0301", "").lower() for f in lexeme.get("forms") or [] if isinstance(f.get("features"), dict)
                 and "Gen" in (f["features"].get("Case") or "").split(",") and f["features"].get("Number") == "Sing"}
    if any(" " in g for g in genitives) or any(g.endswith("ого") or g in (lemma[:-1] + "ої", lemma[:-1] + "ьої") for g in genitives):
        return 0
    ends = lambda letters: bool(genitives) and all(g[-1] in letters for g in genitives)
    last, found = lemma[-1], None
    if gender != "Neut" and last in "ая":
        found = "1" if ends("иії") else None
    elif gender == "Masc" and (last == "о" or last not in UK_VOWELS + "'ʼ’-"):
        found = "2" if ends("аяую") else None
    elif gender == "Fem" and lemma == "мати":
        found = "3"
    elif gender == "Fem" and last not in UK_VOWELS + "'ʼ’-й":
        found = "3" if ends("іи") else None
    elif gender == "Neut" and last in "оеє":
        found = "2" if ends("ая") else None
    elif gender == "Neut" and last in "ая" and genitives:
        found = "4" if any(re.search(r"(?:[ая]ти|ені)$", g) for g in genitives) else "2" if ends("ая") else None
    if not found:
        return 0
    lexeme["grammar"] = {**grammar, "declension": found}
    return 1


BE_WHEN_PRONOMINAL = {"fr", "it"}  # être, essere: every pronominal use of a verb, without exception


def pronominal_auxiliary(lang, lexeme):
    """Give a French or Italian pronominal sense the auxiliary it is conjugated with; says how many lacked it."""
    whole = lexeme.get("grammar") or {}
    if lang not in BE_WHEN_PRONOMINAL or lexeme.get("pos") != "VERB" or whole.get("auxiliary") == "be":
        return 0
    changed = 0
    for sense in lexeme.get("senses") or []:
        own = sense.get("grammar") or {}
        if (own.get("valency") == "Refl" or own.get("reflexive") is True) and own.get("auxiliary") != "be":
            sense["grammar"] = {**own, "auxiliary": "be"}
            changed += 1
    return changed


def is_own(headword, lexeme):
    """Whether the lexeme belongs under the headword: its lemma, or one of its spellings, is the headword."""
    own = headword.lower()
    if (lexeme.get("lemma") or "").lower() == own:
        return True
    return any((s.get("text") or "").lower() == own for s in lexeme.get("spellings") or [])


def match_lexemes(old, new):
    """Pairs (old index, new index) of lexemes that are the same word, within one part of speech and lemma."""
    pairs, free_old, free_new = [], set(range(len(old))), set(range(len(new)))
    for j in sorted(free_new):
        hit = next((i for i in sorted(free_old) if group(old[i]) == group(new[j]) and signature(old[i]) == signature(new[j])), None)
        if hit is not None:
            pairs.append((hit, j)); free_old.discard(hit); free_new.discard(j)
    scored = sorted(((max((overlap(a.get("definition"), b.get("definition")) for a in old[i].get("senses", []) for b in new[j].get("senses", [])), default=0), i, j)
                     for i in free_old for j in free_new if group(old[i]) == group(new[j])), reverse=True)
    for score, i, j in scored:
        if i in free_old and j in free_new and (score > 0 or sum(group(old[k]) == group(new[j]) for k in free_old) == 1):
            pairs.append((i, j)); free_old.discard(i); free_new.discard(j)
    return pairs


def match_senses(old, new):
    """{new index: old sense} for senses that are the same sense: the same definition, or mostly the same words."""
    kept, free = {}, list(range(len(old)))
    for j, s in enumerate(new):
        hit = next((i for i in free if norm(old[i].get("definition")) == norm(s.get("definition"))), None)
        if hit is not None:
            kept[j] = old[hit]; free.remove(hit)
    scored = sorted(((overlap(old[i].get("definition"), s.get("definition")), i, j) for i in free for j, s in enumerate(new) if j not in kept), reverse=True)
    for score, i, j in scored:
        if score >= SAME_SENSE and i in free and j not in kept:
            kept[j] = old[i]; free.remove(i)
    return kept, [old[i] for i in free]


def settle_lexeme(lang, lexeme, phrases=None):
    """Bring one lexeme to today's shape, reading nothing but the lexeme (and, for a link, the phrases that have an
    entry): a key under the name it has now, the sounds as the dictionary writes them, a note's clause in the
    field that says it, the frames respelled and split. Says what it did, by name.

    Only in_place.py calls this (shaped), to write the result into the written file; a second run on that file
    does nothing. The step that derives the clean entry does not: the entry in the file is the entry that is
    served, and no rule stands between them (the owner, 24 December 2026: "no permanently broken entries that
    are only displayed correctly because we have some rule")."""
    done = Counter()
    for _ in range(4):  # until nothing moves: one rule's result can be what another reads ("usually reflexive", then its auxiliary)
        before = json.dumps(lexeme, ensure_ascii=False, sort_keys=True)
        done.update(_settle_once(lang, lexeme, phrases))
        if json.dumps(lexeme, ensure_ascii=False, sort_keys=True) == before:
            break
    return +done


def _settle_once(lang, lexeme, phrases):
    done = Counter()
    if lexeme.get("pos") == "CCONJ":
        lexeme["pos"] = "CONJ"
    for sp in lexeme.get("spellings") or []:
        if isinstance(sp, dict) and "text" not in sp:
            for key in ("spelling", "form"):
                if key in sp:
                    sp["text"] = sp.pop(key)
                    break
    normalize_components(lexeme)
    for sense in lexeme.get("senses") or []:
        labels = sense.get("labels")
        if isinstance(labels, dict) and isinstance(style := labels.get("style"), str):
            labels["style"] = [style]
        # "from" was the evidence pipeline's note of which evidence senses a sense covered (prompts v5 and v6); a
        # writer of v4 that still returns the key returns it empty, and nothing published reads it
        sense.pop("from", None)
    for name, n in settle_sounds(lang, lexeme).items():
        done[name.replace(" ", "_").lower()] += n
    done["pronominal_auxiliaries_set"] += pronominal_auxiliary(lang, lexeme)
    done["conjugations_read_from_forms"] += conjugation_by_forms(lang, lexeme)
    done["nouns_for_men_read_from_forms"] += animacy_by_forms(lang, lexeme)
    done["declensions_read_from_forms"] += declension_by_forms(lang, lexeme)
    done["initials_set"] += bool(initial.settle(lang, lexeme))
    done["readings_coded"] += said_when.settle(lang, lexeme)
    done["forms_given_their_sound"] += form_sounds.settle(lang, lexeme)
    note_fields.split(lexeme)
    done["note_clauses_read_into_fields"] += note_forms.settle(lang, lexeme)
    done["note_clauses_read_into_fields"] += note_fields.settle(lang, lexeme)
    done["note_clauses_read_into_fields"] += note_links.settle(lang, lexeme, phrases)
    done["note_clauses_a_field_says"] += told_twice.strip(lexeme)
    done["word_grammar_moved_to_senses"] += settle_defaults(lexeme)
    done["stress_marks_moved_to_readings"] += plain_forms(lexeme)
    done["stressed_spellings_rebuilt"] += settle_readings(lang, lexeme)
    done["frames_respelled"] += settle_frames(lang, lexeme)
    done["frames_split"] += split_frames(lang, lexeme)
    done["frames_moved_to_collocations"] += sort_frames(lang, lexeme)
    normalize_regions(lang, lexeme)
    done["stand_ins_removed"] += stand_ins(lexeme)
    return done


STAND_IN = re.compile(r"\W*placeholder\W*", re.I)
SAYS_WHY = ("note", "why", "context")


def stand_ins(lexeme):
    """Take out what a writer put where it had nothing to say: the word "placeholder" as the whole of a note, a
    context or a reason. A relation whose reason is one goes whole, because it was made to have something there
    (17 of them on 25 December 2026, each a word "confused" with itself or with a misspelling of itself); a note
    goes alone. How many places."""
    def empty(value):
        return isinstance(value, str) and STAND_IN.fullmatch(value) is not None

    def visit(node):
        n = 0
        if isinstance(node, list):
            return sum(visit(item) for item in node)
        if not isinstance(node, dict):
            return 0
        if isinstance(relations := node.get("relations"), list):
            kept = [r for r in relations if not (isinstance(r, dict) and empty(r.get("why")))]
            n += len(relations) - len(kept)
            if kept:
                node["relations"] = kept
            elif n:
                del node["relations"]
        for key in SAYS_WHY:
            if empty(node.get(key)):
                del node[key]; n += 1
        return n + sum(visit(value) for value in node.values())
    return visit(lexeme)


def unidentified(raw):
    """The written entry as its writer returned it: without what ingest wrote into its file. A review names the
    entry it read by this (raw_sha), so that an entry given its identifiers is not one written again."""
    def bare(lexeme):
        if not isinstance(lexeme, dict):
            return lexeme
        new = {key: value for key, value in lexeme.items() if key not in SET_BY_INGEST["lexeme"]}
        if isinstance(lexeme.get("senses"), list):
            new["senses"] = [{key: value for key, value in sense.items() if key not in SET_BY_INGEST["sense"]} if isinstance(sense, dict) else sense
                             for sense in lexeme["senses"]]
        return new

    entry = {key: value for key, value in raw.items() if key not in SET_BY_INGEST["entry"]}
    if isinstance(raw.get("lexemes"), list):
        entry["lexemes"] = [bare(lexeme) for lexeme in raw["lexemes"]]
    return entry


def raw_sha_of(raw):
    return hashlib.sha256(json.dumps(unidentified(raw), ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def by_id(*lists):
    """The items of the lists in order, each identifier once."""
    seen, kept = set(), []
    for item in (item for items in lists for item in items or []):
        if item["id"] not in seen:
            seen.add(item["id"])
            kept.append(item)
    return kept


def identified(lang, raw, previous=None, duplicates=None):
    """The written entry with the identifiers of its own lexemes and senses in it, as its file holds them.

    The file is where an identifier lives (since 25 December 2026; until then only the clean entry of the last
    ingest had it, and the clean entries were shared between the machines for that alone). One the file has is
    kept, whatever was rewritten around it. A lexeme or a sense without one (a word written again, a sense added)
    takes the identifier of the one it matches in previous, the clean entry this machine last derived, if there is
    one, and a new one otherwise; with the identifier it takes that sense's translations, if its definition is the
    same word for word. A sense previous had and the entry has no more is listed under the lexeme's
    "retired", a lexeme under the entry's "retired_lexemes", so what hangs on it can follow. A lexeme that is not
    the headword's, or is written under another headword (duplicates), has no identifier: one it had is retired.

    Nothing else of the entry is touched; a second run changes nothing."""
    headword = raw["headword"]
    new = json.loads(json.dumps(raw))
    lexemes = new.get("lexemes") or []
    kept, left = [], []
    for index, lexeme in enumerate(lexemes):
        if is_own(headword, lexeme) and not (duplicates and index in duplicates):
            kept.append(index)
        elif lexeme.get("id"):  # it was the headword's own once
            left.append({"id": lexeme["id"], "lemma": lexeme.get("lemma"), "pos": lexeme.get("pos")})
            lexemes[index] = unidentified({"lexemes": [lexeme]})["lexemes"][0]
    old = (previous or {}).get("lexemes") or []
    places = {o["id"]: i for i, o in enumerate(old)}
    pairs = {j: places[lexemes[index]["id"]] for j, index in enumerate(kept) if lexemes[index].get("id") in places}
    free_old = [i for i in range(len(old)) if i not in pairs.values()]
    free_new = [j for j, index in enumerate(kept) if not lexemes[index].get("id")]
    for i, j in match_lexemes([old[i] for i in free_old], [lexemes[kept[j]] for j in free_new]):
        pairs[free_new[j]] = free_old[i]
    used = {(group(o), o.get("homograph")) for o in old} | {(group(lexemes[index]), lexemes[index].get("homograph")) for index in kept}
    retired_lexemes = [{"id": o["id"], "lemma": o.get("lemma"), "pos": o.get("pos")} for i, o in enumerate(old) if i not in pairs.values()]
    for j, index in enumerate(kept):
        lexeme = lexemes[index]
        before = old[pairs[j]] if j in pairs else None
        uid, homograph = lexeme.get("id"), lexeme.get("homograph")
        if not uid and before:
            homograph, uid = before["homograph"], before["id"]
        if not homograph:
            homograph = (before or {}).get("homograph") or next(n for n in range(1, 1000) if (group(lexeme), n) not in used)
        uid = uid or lexeme_id(lang, headword, lexeme, homograph)
        used.add((group(lexeme), homograph))
        senses = lexeme.get("senses") or []
        seen = {sense["id"] for sense in senses if sense.get("id")}
        unnamed = [k for k, sense in enumerate(senses) if not sense.get("id")]
        same, gone = match_senses([s for s in before.get("senses") or [] if s["id"] not in seen], [senses[k] for k in unnamed]) if before else ({}, [])
        for n, k in enumerate(unnamed):
            sense = senses[k]
            sense_uid = same[n]["id"] if n in same else sense_id(uid, sense.get("definition"))
            suffix = 1
            while sense_uid in seen:
                suffix += 1
                sense_uid = sense_id(uid, f"{sense.get('definition')}|#{suffix}")
            seen.add(sense_uid)
            senses[k] = {"id": sense_uid, **{key: value for key, value in sense.items() if key != "id"}}
            # a word written again says nothing of translations: the sense keeps the ones it had while its
            # definition stands word for word, and a sense reworded is translated anew (translation_pass.py)
            if n in same and same[n].get("translations") and "translations" not in sense and norm(same[n].get("definition")) == norm(sense.get("definition")):
                senses[k]["translations"] = same[n]["translations"]
        retired = by_id([{"id": s["id"], "definition": s.get("definition")} for s in gone], lexeme.get("retired"), (before or {}).get("retired"))
        lexemes[index] = {"id": uid, "homograph": homograph, **{key: value for key, value in lexeme.items() if key not in SET_BY_INGEST["lexeme"]},
                          **({"retired": retired} if retired else {})}
    retired_lexemes = by_id(retired_lexemes, left, new.get("retired_lexemes"), (previous or {}).get("retired_lexemes"))
    new.pop("retired_lexemes", None)
    if retired_lexemes:
        new["retired_lexemes"] = retired_lexemes
    return new


def clean_entry(lang, raw, meta, previous=None, duplicates=None, aliases=(), review=True):
    """The clean entry for one written entry. previous is the clean entry of an earlier ingest, if any;
    duplicates maps the index of a lexeme to the headword that already has it.

    Nothing here mends or reshapes the entry: it is read as its file holds it (in_place.py keeps the file in
    today's shape), identifiers and all (identified, which ingest writes into the file; an entry not yet given
    them is given them here the same way). What is added is what only the dictionary as a whole can say: which
    lexemes are another word's, the spellings the entry covers, each frame as its parts, and what a review of the
    entry came to, which its meta holds (review=False leaves that out: the entry as a reviewer is shown it)."""
    headword = raw["headword"]
    stamp = meta.get("review") if review else None  # what a review of the entry came to (reviewed_into)
    if stamp and stamp.get("of") != raw_sha_of(raw):
        stamp = {**stamp, "outcome": "outdated"}  # the file has been changed since it was read
    raw = identified(lang, raw, previous, duplicates)
    entry = {"schema": "4", "language": lang, "headword": headword, "lexemes": []}
    dropped = []
    for index, lexeme in enumerate(raw.get("lexemes") or []):
        if not is_own(headword, lexeme):
            dropped.append({"lemma": lexeme.get("lemma"), "pos": lexeme.get("pos"), "reason": "not the headword's lemma"})
            continue
        if duplicates and index in duplicates:
            dropped.append({"lemma": lexeme.get("lemma"), "pos": lexeme.get("pos"), "reason": f"written under {duplicates[index]}"})
            continue
        retired = lexeme.pop("retired", None)
        senses = lexeme.get("senses") or []
        for form in lexeme.get("forms") or []:
            if "senses" in form:
                form["sense_ids"] = [senses[n - 1]["id"] for n in form.pop("senses") if 0 < n <= len(senses)]
        # A writer hint is evidence for review only, never a published formation.
        for relation in lexeme.get("relations") or []:
            relation.pop("affix", None)
        read_frames(lang, lexeme)
        if retired:
            lexeme["retired"] = retired
        entry["lexemes"].append(lexeme)
    if raw.get("reject") and not raw.get("lexemes"):
        entry["reject"] = raw["reject"]
    if aliases:
        entry["aliases"] = sorted(aliases)
    if dropped:
        entry["dropped"] = dropped
    if raw.get("retired_lexemes"):
        entry["retired_lexemes"] = raw["retired_lexemes"]
    entry["source"] = {"writer": meta.get("writer"), "model": meta.get("model"), "effort": meta.get("effort"),
                       "prompt_version": meta.get("prompt_version"),
                       "prompt_sha": meta.get("prompt_sha") or (V4_SHA.get(lang) if meta.get("prompt_version") == "v4" else None)}
    if stamp:
        entry["review"] = {key: value for key, value in stamp.items() if key != "of"}
    return entry


def load_raw(lang):
    """headword -> (entry, meta) for every entry a v4 writer wrote, errors left out. Where two writers have a word,
    the preferred one's entry is taken (prompting.WRITER_PREFERENCE), unless it is a refusal and the other's has
    senses. The other file stays where it is."""
    found = {}
    for d in dictionary_folders(lang, OUT):
        for f in sorted(d.glob("*.json")):
            if f.name.endswith(".meta.json"):
                continue
            if f.stem in found and found[f.stem][0].get("lexemes"):
                continue
            try:
                entry = json.loads(f.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict) or "error" in entry or "headword" not in entry:
                continue
            if f.stem in found and not entry.get("lexemes"):  # two refusals: the preferred writer's stands
                continue
            meta_f = f.with_name(f.stem + ".meta.json")
            meta = json.loads(meta_f.read_text(encoding="utf-8")) if meta_f.exists() else {}
            found[f.stem] = (entry, {**meta, "writer": d.parent.name})
    return found


def zipf_of(lang):
    best = {}
    for f in (HERE / "headwords").glob(f"*{lang}.json"):
        for row in json.loads(f.read_text(encoding="utf-8")):
            key = row["headword"].lower()
            best[key] = max(best.get(key, 0), row.get("zipf") or 0)
    return best


def alike(a, b):
    """How much two lexemes say the same thing: the share of one's senses the other also has, either way round."""
    def share(x, y):
        xs = x.get("senses") or []
        return sum(max((overlap(s.get("definition"), t.get("definition")) for t in y.get("senses") or []), default=0) for s in xs) / max(1, len(xs))
    return max(share(a, b), share(b, a))


def lists(lexeme, headword):
    return any((s.get("text") or "").lower() == headword.lower() for s in lexeme.get("spellings") or [])


def equivalent_copies(lang, raw, duplicates, target):
    """Fold only identical content into the existing alias mechanism. Distinct keys and
    disagreements are left intact for the final ownership check on the actual clean entries.
    Only simulate assignment of identifiers for a lemma claimed by multiple headwords."""
    first, repeated = {}, set()
    for stem, (entry, _) in raw.items():
        for lx in entry.get("lexemes") or ():
            key = lx.get("lemma"), lx.get("pos")
            if first.setdefault(key, stem) != stem:
                repeated.update((first[key], stem))
    groups = defaultdict(list)
    for stem in sorted(repeated):
        entry = raw[stem][0]
        path = target / f"{stem}.json"
        previous = ownership.read(path)
        prepared = identified(lang, entry, previous, duplicates.get(stem))
        bare = unidentified(prepared)
        for i, lx in enumerate(prepared["lexemes"]):
            if i in duplicates.get(stem, {}) or not is_own(entry["headword"], lx):
                continue
            key = lx["lemma"], lx["pos"], lx["homograph"]
            was_owner = any((old["lemma"], old["pos"], old["homograph"]) == key for old in previous.get("lexemes", ()))
            rank = (not was_owner, entry["headword"] != lx["lemma"], stem)
            translations = [sense.get("translations") for sense in lx.get("senses") or ()]
            groups[key].append((rank, stem, i, (bare["lexemes"][i], translations)))
    for group in groups.values():
        if len(group) < 2 or any(row[3] != group[0][3] for row in group):
            continue
        winner, *copies = sorted(group)
        for _, stem, i, _ in copies:
            duplicates[stem][i] = winner[1]


def find_duplicates(raw, zipf, lang=None, target=None):
    """Lexemes written twice because a word has two spellings and both were headwords.

    When a lexeme of entry A lists the headword of entry B among its spellings, and B has a lexeme of the
    same part of speech that lists A back or says mostly the same, the two are one word: the less frequent
    entry loses its copy. Returns {headword: {lexeme index: the headword that keeps it}} and the aliases,
    {headword: {"to": canonical, "as": kind}}, for an entry left with no lexeme of its own and for a reject
    that names the entry holding its word ("spelling of colour", "pre-reform spelling of dass", "inflected
    form of sign"). kind is spelling, old spelling, misspelling or form."""
    by_lower = defaultdict(list)
    for headword in raw:
        by_lower[headword.lower()].append(headword)
    rank = lambda h: (-zipf.get(h.lower(), 0), h)
    duplicates = defaultdict(dict)
    for a, (entry_a, _) in raw.items():
        for i, mine in enumerate(entry_a.get("lexemes") or []):
            if not is_own(a, mine):
                continue
            for spelling in mine.get("spellings") or []:
                text = (spelling.get("text") or "").lower()
                for b in by_lower.get(text, []) if text != a.lower() else []:
                    candidates = [(alike(mine, theirs), j, theirs) for j, theirs in enumerate(raw[b][0].get("lexemes") or [])
                                  if is_own(b, theirs) and theirs.get("pos") == mine.get("pos")
                                  and theirs.get("lemma") != mine.get("lemma")]
                    if not candidates:
                        continue
                    score, j, theirs = max(candidates, key=lambda c: (lists(c[2], a), c[0]))
                    if not (lists(theirs, a) or score >= SAME_LEXEME):
                        continue
                    if rank(a) < rank(b):
                        duplicates[b][j] = a
                    else:
                        duplicates[a][i] = b
    if target is not None:
        equivalent_copies(lang, raw, duplicates, target)
    aliases = {}
    for headword, (entry, _) in raw.items():
        own = [i for i, lx in enumerate(entry.get("lexemes") or []) if is_own(headword, lx)]
        if own and all(i in duplicates.get(headword, {}) for i in own):
            aliases[headword] = {"to": duplicates[headword][own[0]], "as": "spelling"}
        m = re.search(r"([\w-]*)\s*spelling of\s+[\"“«„]?([^\"”»“,;(]+)", entry.get("reject") or "", re.I)
        if m and not entry.get("lexemes"):
            target = by_lower.get(m.group(2).strip().lower())
            before = (entry.get("reject") or "")[:m.start(2)].lower()
            kind = "misspelling" if "misspelling" in before else "old spelling" if re.search(r"pre-reform|old|obsolete|archaic|former", before) else "spelling"
            if target:
                aliases[headword] = {"to": target[0], "as": kind}
        m = FORM_OF.search(entry.get("reject") or "")
        if m and not entry.get("lexemes") and headword not in aliases:
            target = by_lower.get(m.group(1).lower())
            if target:
                aliases[headword] = {"to": target[0], "as": "form"}
    return duplicates, aliases


def file_mark(path):
    stat = path.stat()
    return [stat.st_mtime_ns, stat.st_size]


def scripts_used():
    """This script and every script of this folder it imports, itself or through another."""
    folder, found, left = Path(__file__).resolve().parent, set(), [Path(__file__).stem]
    while left:
        script = folder / f"{left.pop()}.py"
        if script in found or not script.is_file():
            continue
        found.add(script)
        for node in ast.walk(ast.parse(script.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                left += [name.name.split(".")[0] for name in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                left.append(node.module.split(".")[0])
    return sorted(found)


# What the scripts above read of prompting.py that an entry is made from: which languages and folders are the
# dictionary's, which writer's entry stands, the keys ingest sets, and the schema. The rest of that file is the
# writers' rules, which change with every prompt version and change no entry that is written: until 25 December
# 2026 the whole file counted, and one sentence of the Dutch prompt (v4.32) had the host derive 469,000 entries.
# A name a script here newly reads of it goes into one of these two lists (test_ingest_v4 holds them to it).
READ_OF_PROMPTING = ("TARGET_LANGUAGES", "PILOT_LANGUAGES", "WRITER_PREFERENCE", "SET_BY_INGEST", "LANG_NAME", "VARIETIES",
                     "UN_REGIONS", "SPOKEN_FOR", "WRITER_SUFFIX", "SCHEMA_VERSION", "PRONUNCIATION_GUIDE")
READ_OF_PROMPTING_CODE = ("writer_schema", "writer_rank", "dictionary_folders")
# Read of it too, and no part of an entry: where the files are, and the prompts of the paid steps (the review, the
# repair, the measurement), whose answers reach an entry as files of their own.
NOT_AN_ENTRYS = ("HERE", "OUT", "PROMPT_VERSION", "gold_path", "user_prompt", "system_prompt")


def read_of_prompting():
    import inspect

    import prompting

    told = [f"{name}={getattr(prompting, name)!r}" for name in READ_OF_PROMPTING]
    told += [inspect.getsource(getattr(prompting, name)) for name in READ_OF_PROMPTING_CODE]
    told.append(json.dumps(prompting.writer_schema(), ensure_ascii=False, sort_keys=True))
    return "\n".join(told).encode("utf-8")


def code_mark():
    """Changes whenever a script that makes an entry does: one of its rules may have, so every entry is derived
    again. Until 24 December 2026 any script of the folder counted, the status page's and the publisher's too:
    32 changes in a week each had the host derive 420,000 entries before it published a new one. The schema counts
    as well (it is in what is read of prompting.py), which until 25 December 2026 only the daily whole pass saw."""
    digest = hashlib.sha256()
    for script in scripts_used():
        digest.update(read_of_prompting() if script.name == "prompting.py" else script.read_bytes())
    return digest.hexdigest()[:16]


# Read once, when the process loads its scripts, and not again for each language. On 22 December 2026 the host's
# checkout was replaced while a pass was running: the pass went on deriving with the rules it had loaded, read the
# new files for the mark of every language after that, and so stamped their entries as made by rules that had not
# made them. The next pass found nothing to derive, and French kept its old entries.
CODE_MARK = code_mark()


def ingest(lang, dry_run=False, everything=False, new_only=False):
    """Derive the clean entries of a language. An entry is derived again only when something it is made from
    has changed: the written entry or its meta, a spelling it shares or covers, a decision of the second look or
    the review loop about it, a phrase its notes name that has an entry now (note_links.py), a script this one
    uses, or its clean file (another machine's, come in by the sync). What each was made from is remembered in out/ingest-state/<lang>.json, which is this machine's own;
    everything=True, or a lost file, derives them all. The whole language is still read each time, since which
    words are one word under two spellings is a question about all of them.

    new_only=True leaves an entry whose own inputs are what they were to a later run, though a script changed:
    what was written since the last pass is derived and can be published at once, and does not wait for every
    older entry to be derived again (20 to 98 minutes on the host). The older ones keep the mark of the scripts
    that made them, so the next run without it derives them."""
    import in_place  # here, since they read clean_entry from this module
    import repair_v4

    raw = load_raw(lang)
    # a word still broken is kept out; a mended one is mended in its own file (repair_v4.py)
    raw, withheld = repair_v4.apply_records(lang, raw, OUT)
    duplicates, aliases = find_duplicates(raw, zipf_of(lang), lang, CLEAN / lang)
    covered_by = defaultdict(set)
    for spelling, alias in aliases.items():
        covered_by[alias["to"]].add(spelling)
    counts = Counter(entries=len(raw))
    state_path = OUT / "ingest-state" / f"{lang}.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() and not dry_run else {}
    code, decided, outcomes, made, skipped = CODE_MARK, settled(lang), reviewed(lang), {}, 0
    schema = repair_v4.schema_mark()
    written = note_links.known((headword, entry) for headword, (entry, _) in raw.items())  # the phrases a note can link to
    target = CLEAN / lang
    if not dry_run:
        target.mkdir(parents=True, exist_ok=True)
    for headword, (entry, meta) in raw.items():
        path = target / f"{headword}.json"
        additions = book_additions.read(OUT, lang, headword)
        phrases = note_links.linked(entry, lang, written)
        def marked(entry):  # what the entry is made from, the scripts aside: they are told apart, for new_only
            return hashlib.sha256(json.dumps(
                [additions, entry, meta, duplicates.get(headword), sorted(covered_by.get(headword, ())), decided.get(headword),
                 outcomes.get(headword), phrases],
                ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()

        mark = marked(entry)
        known = state.get(headword)
        if (known and not everything and known.get("mark") == mark and (new_only or known.get("code") == code)
                and path.exists() and file_mark(path) == known["file"]):
            counts.update(known["counts"])  # nothing it is made from has changed since it was made
            skipped += 1
            if "claims" not in known:
                known["claims"] = ownership.claims(ownership.read(path))
            made[headword] = known
            continue
        # The file is the entry: what the rules and a second look change in it is written into the written file,
        # and the clean entry is derived from what the file then holds. Nothing is mended on the clean copy. A
        # file that cannot be written (another user's) is left to the machine that can; the entry is derived in
        # today's shape all the same, and counted, so that it is never served in a shape of yesterday.
        told = Counter()
        try:
            unplaced = []
            last = json.loads(path.read_text(encoding="utf-8")) if additions and path.exists() else None
            fresh = in_place.current(lang, entry, phrases, decided.get(headword), duplicates.get(headword), additions, last, unplaced, told)
            if unplaced:
                counts["senses from our books with no lexeme in the written file"] += len(unplaced)
                print(f"{lang}/{headword}: {len(unplaced)} sense(s) an editor approved from our books found no lexeme in the written file",
                      file=sys.stderr)
            if fresh is not None:
                written_at = in_place.file_of(lang, headword, entry) if not dry_run else None
                try:
                    if written_at is not None:
                        written_at.write_text(in_place.text_of(fresh), encoding="utf-8")
                        mark = marked(fresh)
                        counts["written entries brought to today's shape in their own files"] += 1
                    elif not dry_run:
                        counts["written entries not in today's shape, and no file of them to write"] += 1
                except OSError as refused:
                    counts["written entries not in today's shape whose file could not be written"] += 1
                    print(f"{lang}/{headword}: the written file could not be brought to today's shape: {refused}", file=sys.stderr)
                entry = fresh
        except Exception as unread:  # an entry the rules cannot read, or that they do not settle, is the repair step's
            told.clear()
            counts["written entries the rules could not bring to today's shape"] += 1
            print(f"{lang}/{headword}: {type(unread).__name__}: {str(unread)[:120]}", file=sys.stderr)
        own = Counter()
        before = path.read_text(encoding="utf-8") if path.exists() else None
        previous = json.loads(before) if before is not None else None
        # The identifiers are the file's too: given once, written into it, and read from it ever after, so that
        # no machine needs another's clean entries to keep them.
        named = identified(lang, entry, previous, duplicates.get(headword))
        if named != entry:
            written_at = in_place.file_of(lang, headword, entry) if not dry_run else None
            try:
                if written_at is not None:
                    written_at.write_text(in_place.text_of(named), encoding="utf-8")
                    mark = marked(named)
                    counts["written entries given identifiers in their own files"] += 1
                elif not dry_run:
                    counts["written entries without their identifiers, and no file of them to write"] += 1
            except OSError as refused:
                counts["written entries whose file could not be given its identifiers"] += 1
                print(f"{lang}/{headword}: the written file could not be given its identifiers: {refused}", file=sys.stderr)
            entry = named
        # And what a second model found and the review loop mended: into the file, and what the review came to
        # into the entry's meta. Nothing is patched on the clean entry.
        if outcomes.get(headword):
            mended, noted, faults = reviewed_into(lang, entry, meta, outcomes[headword], previous, duplicates.get(headword), phrases)
            if mended != entry or noted != meta:
                written_at = in_place.file_of(lang, headword, entry) if not dry_run else None
                try:
                    if written_at is not None:
                        if mended != entry:
                            written_at.write_text(in_place.text_of(mended), encoding="utf-8")
                            told["faults_mended"] += faults
                        meta_at = written_at.with_name(written_at.stem + ".meta.json")
                        kept_meta = json.loads(meta_at.read_text(encoding="utf-8")) if meta_at.exists() else {}
                        meta_at.write_text(json.dumps({**kept_meta, "review": noted["review"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
                    elif not dry_run:
                        counts["written entries with a review, and no file of them to write it into"] += 1
                except OSError as refused:
                    counts["written entries whose review could not be written into their file"] += 1
                    print(f"{lang}/{headword}: the review could not be written into the file: {refused}", file=sys.stderr)
                entry, meta = mended, noted
                mark = marked(entry)
        clean = clean_entry(lang, entry, meta, previous, duplicates.get(headword), covered_by.get(headword, ()))
        own["lexemes"] += len(clean["lexemes"])
        own["senses"] += sum(len(lx.get("senses") or []) for lx in clean["lexemes"])
        own["rejects"] += bool(clean.get("reject"))
        for d in clean.get("dropped", []):
            own["leaked lexemes dropped" if d["reason"].startswith("not the") else "duplicate lexemes dropped"] += 1
        own["senses retired"] += sum(len(lx.get("retired") or []) for lx in clean["lexemes"])
        # what this run wrote into the written file on the entry's way in; nothing, for a file in shape
        for name in SOUND_FIXES:
            own[name] += told[name.replace(" ", "_").lower()]
        own["pronominal senses given their auxiliary"] += told["pronominal_auxiliaries_set"]
        own["words told how the word before treats their start"] += told["initials_set"]
        own["readings told in code when they are the one said"] += told["readings_coded"]
        own["forms listed with the sound the headword does not give"] += told["forms_given_their_sound"]
        own["clauses taken out of a note because a field says them"] += told["note_clauses_a_field_says"]
        own["clauses of a note read into a field (a form, a gender, a number, how the word is used, a spelling, a link)"] += told["note_clauses_read_into_fields"]
        own["notes that still speak of how the word is said"] += sum(told_twice.speaks_of_sound(lx) for lx in clean["lexemes"])
        own["word-level grammar moved to the senses"] += told["word_grammar_moved_to_senses"]
        own["stress marks moved from a form to its reading"] += told["stress_marks_moved_to_readings"]
        own["stressed spellings rebuilt from the spelling"] += told["stressed_spellings_rebuilt"]
        own["facts set by a second look the sources confirm"] += told["facts_settled"]
        own["faults a second model found and the review loop mended"] += told["faults_mended"]
        own["frames with an open place respelled"] += told["frames_respelled"]
        own["frames without an open place moved to the collocations"] += told["frames_moved_to_collocations"]
        own["frames and collocations with a choice of words split"] += told["frames_split"]
        text = json.dumps(clean, ensure_ascii=False, indent=1) + "\n"
        # The schema is asked once about a text. A rule that changed leaves most clean entries letter for letter
        # what they were (5,564 of 469,000 differed on 25 December 2026), and reading the schema over each was 45%
        # of a derive. Only for a file this machine made and read against this same schema; --dry-run reads all.
        read_before = (before == text and known is not None and known.get("schema") == schema
                       and file_mark(path) == known["file"])
        broken = repair_v4.clean_faults(lang, clean, schema_read=read_before)
        if broken:  # what a backend would refuse is not made: the repair step finds it at its written file
            withheld[headword] = [f"{repair_v4.pointer(where)}: {what}" for where, what in broken]
            continue
        if not dry_run and before != text:
            path.write_text(text, encoding="utf-8")
            counts["files written"] += 1
        counts.update(own)
        if not dry_run:
            made[headword] = {"mark": mark, "code": code, "schema": schema, "file": file_mark(path), "counts": dict(own),
                              "claims": ownership.claims(clean)}
    counts["aliases"] = len(aliases)
    counts["kept out until mended"] = len(withheld)
    if not dry_run:
        for headword in withheld:  # the clean entry of a word that is broken now is not the word's any more
            (target / f"{headword}.json").unlink(missing_ok=True)
        (OUT / "ingest-state").mkdir(parents=True, exist_ok=True)
        (OUT / "ingest-state" / f"{lang}.withheld.json").write_text(json.dumps(withheld, ensure_ascii=False, indent=1), encoding="utf-8")
        (target / "_aliases.json").write_text(json.dumps(dict(sorted(aliases.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        records = {stem: info["claims"] for stem, info in made.items()}
        # Publication enumerates the entire clean folder, including an old file left after
        # its writer's source disappeared. Such a file must not bypass the check.
        for path in target.glob("*.json"):
            if not path.name.startswith("_") and path.stem not in records:
                records[path.stem] = ownership.claims(ownership.read(path))
        inventory = ownership.report(records)
        counts["overlapping lexemes held"] = len(inventory["overlaps"])
        ownership.save(ownership.path_for(OUT, lang), inventory)
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(made, ensure_ascii=False), encoding="utf-8")
        (target / "_report.json").write_text(json.dumps(dict(counts), indent=1) + "\n", encoding="utf-8")
    counts["unchanged, not derived again"] = skipped  # of this run, so not in the report, which is shared
    return counts, duplicates, aliases


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--langs", default=",".join(LANGS))
    ap.add_argument("--dry-run", action="store_true", help="count what would happen, write nothing")
    ap.add_argument("--all", action="store_true", help="derive every entry again, also the ones nothing changed for")
    ap.add_argument("--new-only", action="store_true",
                    help="derive what was written or changed since the last pass, and leave what only a changed script would derive again")
    ap.add_argument("--code-mark", action="store_true", help="say the mark of the scripts that make an entry, and stop")
    ap.add_argument("--languages", action="store_true", help="say the languages that are derived, and stop")
    a = ap.parse_args()
    if a.code_mark:
        print(CODE_MARK)
        sys.exit(0)
    if a.languages:
        print(" ".join(LANGS))
        sys.exit(0)
    for lang in a.langs.split(","):
        counts, _, aliases = ingest(lang, a.dry_run, a.all, a.new_only)
        if counts["entries"]:
            print(f"{lang}: {dict(counts)}")
            print("    aliases:", ", ".join(f"{k} -> {v['to']} ({v['as']})" for k, v in list(sorted(aliases.items()))[:8]))
    sys.exit(0)
