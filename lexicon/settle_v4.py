#!/usr/bin/env python3
"""A second look at the facts the sources contradict, one small call an entry, kept only where the sources agree.

    lexicon/settle_v4.py --langs pt,es --take pt:10,es:6 --dry     what would be asked, nothing paid
    lexicon/settle_v4.py --langs pt,es --take pt:10,es:6           (run from the studio repository root)

witness.py lists the entries whose gender, plural, stressed syllable or sounds no source has. Nobody reads that
list, and half of what is on it is the entry's fault and half a source's gap. This asks a model once for each
such entry, showing it the lexeme, what the entry has and what every source has, and for each fact it answers

    change   the entry is wrong: here is the value, in the dictionary's own notation
    add      for a plural: the entry's is right and the sources' is a second accepted one, to stand beside it
    keep     the entry is right as it stands: the word is also said so, or the sources describe another word

Code then decides, not the model. A change is applied to a copy of the entry as published and held against the
sources again: it stands only if they now agree with it (verified). One that still differs is kept on file as
disputed and applied nowhere. Decisions live under out/review-settle/<lang>/ as the account of what was asked,
and ingest writes a verified one into the word's own written file (in_place.current), only while the entry still
has the value the decision was made about. A "keep" is on file too, so the same question is not bought twice; the witness
stops listing a kept fact that one source alone contradicted, and goes on listing one that two or more do:
the model is of the writer's family and has defended a mistake of the writer's (Russian "тема" with a hard т).

What is paid for is one question about one fact: a fact that has a decision on file (the same word of the entry,
the same value) is not asked about again, however the rest of the entry or the wording of the question has changed
since. It is asked about once more only when a dictionary that did not have the word then has it now and
contradicts it too: that is new evidence, and the question shows it.

    lexicon/settle_v4.py --auto [--calls 20] [--day 1000] [--lookups 300]      what the ten-minute timer runs

--auto is the same second look with nobody starting it (the host's repair job runs it after the mending, see
host/repair-entries): every written language, gender, plural and stressed syllable only (a sound alone is too
often notation) and, in Russian and Ukrainian, the stress of each inflected form against the stressed spellings
the sources print (since 26 December 2026: until then it was only counted), an entry read again only when its own file changed (the whole language only when a script or a
table did, and nothing at all when no file did), at most --calls questions a run and --day a day, none started later than --minutes into the run. Where a language has a source that is asked word by word
(open_sources.BY_WORD: the Taalunie's list for Dutch), that source is asked first, --lookups words a run, and
no question about a word goes to a model before it answered. The calls go through the studio's gateway when
ALMONIUM_GATEWAY_URL is set, as the writers' and the repair's do. What stands is written to
out/settle-state/summary.json for the studio's Entries page; state.json beside it is this machine's memory.
Neither is shared: the decisions are (out/review-settle), and every machine counts them for itself.

One fact has no source to be held against: the transcription of an inflected form that a corrected word left
behind (follow_leads). Where code can work the whole transcription out (carried) the answer is yes or no. Where
it can say the form's sounds only (resounded), the model writes the transcription, code holds it to those sounds
(well_made), and a model of another family writes the same form blind (second_reading): it stands where the two
agree on the syllables and the stress.
"""
import argparse
import hashlib
import inspect
import json
import os
import random
import re
import socket
import subprocess
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

HERE = Path("lexicon")
sys.path.insert(0, str(HERE))
import check_v4  # noqa: E402
from current_models import current, seat  # noqa: E402
import ingest_v4  # noqa: E402
import open_sources  # noqa: E402
import witness  # noqa: E402
from prompting import LANG_NAME, PROMPT_VERSION, VARIETIES, sounds_v4  # noqa: E402

SETTLE_VERSION = "settle-v2"  # v2: a plural can be added beside the entry's, not only put in its place
EMPTY = Path(os.environ.get("LEXICON_WRITER_EMPTY_DIR", "/tmp/claude-1000/lexicon-writer-empty"))
READING = {"ru": "the word's own spelling with the combining acute after the stressed vowel (ме́бель)",
           "uk": "the word's own spelling with the combining acute after the stressed vowel",
           "it": "the word's own spelling with the accent on the stressed vowel (bestiàme)"}
SCHEMA = {"type": "object", "required": ["decisions"], "additionalProperties": False, "properties": {"decisions": {"type": "array", "items": {
    "type": "object", "required": ["n", "verdict", "why"], "additionalProperties": False, "properties": {
        "n": {"type": "integer"}, "verdict": {"enum": ["change", "keep", "add"]}, "value": {"type": "string"}, "reading": {"type": "string"},
        "ipa": {"type": "string"},
        "why": {"type": "string"}}}}}}
PROMPT = """You settle disagreements about facts between one entry of a learner's dictionary of {name} and other dictionaries. Each numbered finding names one fact of one word of the entry: its gender, its plural, or one of its transcriptions (the syllable its stress falls on, or its sounds); what the entry has; and what the sources have. The sources are Wiktionary and other open dictionaries: they are evidence, and they can be wrong, incomplete, or about another word spelled the same way. So can the entry. Decide each finding from what you know of {name}:

- "change" when the entry is wrong. Give the right value in "value": a gender as Masc, Fem, Neut or Com; a plural as the plural form itself; a transcription whole, in this dictionary's notation.
- "keep" when the entry is right as it stands: the word is also said or used that way and a dictionary of {name} prints it, or the sources describe another word or another variety, or they are wrong. Say which in "why", in a few words.

A transcription is changed only for a different sound or a different stressed syllable, never to copy the sources' notation: they write the same sounds with other symbols, mark length and syllables otherwise, and are often narrower. This dictionary's notation: between slashes, a primary stress mark ˈ before the stressed syllable of every word, also a word of one syllable, and a dot at every syllable boundary. {sounds}
{reading}
Return JSON only: {{"decisions": [{{"n": 1, "verdict": "change", "value": "...", "why": "..."}}, {{"n": 2, "verdict": "keep", "why": "..."}}]}}"""
STOP_FILE = ""
FACTS = None  # --facts: the kinds of fact asked about, where a run is not to ask about all of them
# A form still transcribed as the word was before its own transcription was corrected (carried, follow_leads)
FORM_FOLLOWS = "transcription of a form"
AUTO_FACTS = frozenset(("gender", "plural", "stressed syllable", witness.FORM_STRESS, FORM_FOLLOWS, witness.ACCENT))  # what --auto asks about
# This machine's memory of its looks and what it tells the studio's page. Not in out/review-settle: that folder is
# shared by the sync, and a file two machines both write every ten minutes cannot be (lexicon_data_sync.OWN).
STATE_FOLDER = ingest_v4.OUT / "settle-state"
STATE, SUMMARY = "state.json", "summary.json"
TRIES = 3  # a question that got no answer this many times is left alone, and counted on the page
HELD = []  # why the gateway holds the calls, once it has said so: the run asks nothing more
UNTIL = [0.0]  # --minutes: the time after which a run starts no other question and reads no other language (0: none)


PLURAL = ('For a plural there is a third answer, "add": the entry\'s plural is right and the sources\' is a second accepted one (French "cameramen" and '
          '"caméramans", English "mangoes" and "mangos"). Give that second plural in "value"; it is listed beside the entry\'s, which stays.\n')


FORMS = ('For the stress of an inflected form, a change gives that form in "value" with the combining acute after its stressed vowel and no letter '
         'changed. Where the finding shows the form\'s transcription, give the transcription with the new stress in "ipa". Keep the entry\'s stress where '
         'a dictionary of the language prints it too, for this form of this word: the sources may show only another form that is spelt the same.\n')


FOLLOWS = ('For the transcription of an inflected form that was written before the word\'s own transcription was corrected: "change" when the form '
           'is said with the word\'s stress, so that the transcription the finding works out for it is the right one; "keep" when the form is '
           'stressed by a rule of its own and the entry\'s transcription of it is right (German Direktor, Direktoren; a Polish form of one more '
           'syllable; a Russian or Ukrainian form whose stress moves to the ending), or when neither is right. Give no value: nothing but the '
           'transcription the finding shows can be put in.\n')


WRITTEN = ('For the transcription of an inflected form whose finding lists the form\'s sounds: "change" gives the form\'s whole transcription in '
           '"value", in this dictionary\'s notation: those sounds in that order and no other, a dot at every syllable boundary, and the stress mark '
           'before the syllable this form is stressed on, which a rule of its own may put elsewhere than the word\'s (a Polish form of one more '
           'syllable; German Direktor, Direktoren). "keep" when the entry\'s transcription of the form is right as it stands, or when the listed '
           'sounds are not what the form is said with: a vowel that is long or full only under the stress is not so in a form stressed elsewhere.\n')


# A transcription a model wrote for a form, with no source to hold it against, is read a second time by a model of
# another family that sees neither the first answer nor what the entry had (second_reading).
SECOND = seat("codex:astra:medium")
SECOND_SCHEMA = {"type": "object", "required": ["forms"], "additionalProperties": False, "properties": {"forms": {"type": "array", "items": {
    "type": "object", "required": ["n", "ipa"], "additionalProperties": False, "properties": {"n": {"type": "integer"}, "ipa": {"type": "string"}}}}}}
SECOND_PROMPT = """You transcribe inflected forms of words of {name} for a learner's dictionary. For each numbered form you are given the word it is a form of, the word's transcription, the form and its sounds in order. Write the form's transcription: exactly those sounds in that order and no other, between slashes, with a dot at every syllable boundary and the primary stress mark ˈ before the syllable this form is stressed on. A form may be stressed on another syllable than the word: decide it from what you know of {name}, for this form of this word. Put a secondary stress mark ˌ only where the form has one. Where the sounds given are not the sounds this form is said with (a vowel that is long or full only under the stress, in a form stressed elsewhere), give "" for it.
Return JSON only: {{"forms": [{{"n": 1, "ipa": "/.../"}}]}}"""
SECOND_HELD = []  # why the gateway holds the second model's calls, once it has said so: the run asks about no other written form


ACCENT = ('For a word accent, a change gives 1 (the acute accent) or 2 (the grave accent) in "value", as Svensk ordbok marks the word; where the entry '
          'has none, that is the accent to put in. Keep what the entry has where it is right, and keep "none" where the word is said with either.\n')


def system_prompt(lang, plural=False, forms=False, follows=False, accent=False, written=False):
    """The instructions. The sentence on a second plural is there only when a plural is asked about, and the ones
    on a form's stress and on a form's transcription (worked out, or to be written) only when a form is, so that
    the other questions are the questions they were and their answers are not bought again."""
    reading = (f'Where the stress changes and the entry gives a stressed spelling beside the transcription, give the new one in "reading": '
               f"{READING[lang]}.\n") if lang in READING else ""
    return PROMPT.format(name=LANG_NAME[lang], sounds=" ".join(sounds_v4(v, PROMPT_VERSION) for v in VARIETIES[lang]),
                         reading=reading + (PLURAL if plural else "") + (FORMS if forms else "") + (FOLLOWS if follows else "") + (WRITTEN if written else "") + (ACCENT if accent else ""))


# English stresses many words differently in its two standards (ballet, garage, the halves of a compound:
# nearsighted is /ˈnɪɹˌsaɪtɪd/ in the United States and /ˌnɪəˈsaɪtɪd/ in Britain), so a transcription named for
# the other standard alone says nothing against ours. CMUdict is American throughout: held against the British
# transcriptions too, it made a question of 67 entries that were right (26 December 2026).
PLACE_DECIDES_STRESS = {"en"}


def speaks_for_the_place(lang, entry, finding, table):
    """Whether a source that contradicts the stress of a transcription says it of that variety: its transcription
    is named for the variety's place or for none, not for another of our varieties only."""
    lemma = entry["lexemes"][finding["lexeme"]].get("lemma") or ""
    known = table.get(lemma) or table.get(witness.plain(lemma))
    if not known:
        return True
    variety = finding.get("variety") or ""
    elsewhere = set().union(*(places for other, places in witness.REGIONS.items() if other.startswith(lang + "-") and other != variety)) \
        - witness.REGIONS.get(variety, set())
    return any(witness.stress_place(ipa) and not (regions and regions <= elsewhere) for regions, ipa, _ in known[1])


def stress_of(lang, entries):
    """What the sources print of the stress of these entries' forms (witness.stressed_forms), where the spelling
    leaves the stress out; None for another language, and for a run that does not ask about the forms."""
    if lang not in open_sources.STRESS_UNWRITTEN or (FACTS is not None and witness.FORM_STRESS not in FACTS):
        return None
    wanted = set()
    for entry in entries:
        wanted |= witness.form_spellings(entry)
    return witness.stressed_forms(lang, wanted) or None


MARKS = "ˈˌ"


def laid_out(ipa):
    """(the sounds, where a syllable begins, where a stress mark stands) of a transcription between slashes: the
    places are counted in sounds, so that two transcriptions are compared whatever their dots."""
    sounds, starts, marks = "", set(), {}
    for sign in ipa.strip("/"):
        if sign == ".":
            starts.add(len(sounds))
        elif sign in MARKS:
            marks[len(sounds)] = sign
            starts.add(len(sounds))
        else:
            sounds += sign
    return sounds, starts - {0}, marks


def carried(was, now, form):
    """The transcription of a form once the word's own went from was to now, where the form was transcribed as
    the word with another ending (German /ˈal.ɡə.maɪn.haɪt/, /ˈal.ɡə.maɪn.haɪ.tən/; the word corrected to
    /al.ɡə.ˈmaɪn.haɪt/ gives /al.ɡə.ˈmaɪn.haɪ.tən/): the word's new sounds, syllables and stress as far as the
    form is the word, the form's own from there. None where that is not what the form was: its marks stood
    elsewhere than the word's, it parts from the word before the word's last syllable, or the change reaches
    into the part where it is not the word. Whether the form is said so is not known by this: a form may be
    stressed by a rule of its own (Direktor, Direktoren), and that is asked."""
    if any(not (text or "").startswith("/") or not text.endswith("/") or any(sign in text for sign in " ~[") for text in (was, now, form)):
        return None  # two words, two ways of saying it, or a narrower transcription beside: not one word laid out
    (w, w_starts, w_marks), (n, n_starts, n_marks), (f, f_starts, f_marks) = laid_out(was), laid_out(now), laid_out(form)
    if not w_marks or f_marks != w_marks or (n_marks == w_marks and n == w):
        return None
    shared = next((at for at, (one, other) in enumerate(zip(w, f)) if one != other), min(len(w), len(f)))
    same_end = next((at for at, (one, other) in enumerate(zip(reversed(w), reversed(n))) if one != other), min(len(w), len(n)))
    shift = len(n) - len(w)
    if shared < max(w_starts | {0}) or shared + shift < max(n_starts | {0}) or len(w) - same_end > shared:
        return None
    own = {at for at in f_starts if at >= shared or at > max(w_starts | {0})}  # the syllables of the form's own ending
    if any(at < len(w) - same_end for at in own):
        return None
    starts = {at for at in n_starts if at < shared + shift} | {at + shift for at in own}
    if any(at and at not in starts for at in n_marks):
        return None
    sounds = n[:shared + shift] + f[shared:]
    # A syllable of the word that has no vowel in the form (the ending the form lacks: випереджен·ня, випереджень)
    # is no syllable there and goes with the one before; a stressed one leaves the stress nowhere to be (пахва́, пахв).
    for at in sorted(starts | {0}):
        if not witness.nuclei(sounds[at:min((later for later in starts if later > at), default=len(sounds))]):
            if at in n_marks or not at:
                return None
            starts.discard(at)
    return "/" + "".join(("." if at in starts else "") + n_marks.get(at, "") + sign for at, sign in enumerate(sounds)) + "/"


def resounded(was, now, form):
    """The sounds of a form once the word's own transcription went from was to now: each sound the correction
    changed is changed in the form too, as far as the form is the word (Polish alkaloid, /al.ˈkalɔjt/ corrected
    to /al.ka.ˈlɔ.it/: alkaloidu, /alka.ˈlɔjdu/, has the sounds alkalɔidu). The sounds only: where the form's
    syllables part and where its stress falls is not known by this, and is asked (follow_leads). A change where
    the form is no longer the word is not the form's (the word's last sound is often another in the form), nor
    is a sound added or dropped just where the form parts from the word: the form was right there already
    (lazania gained a j, lazanii had it; terrorysta gained an r, terroryście had both). None where a change
    lies half in the form's own part, or one of the three is not one word laid out."""
    if any(not (text or "").startswith("/") or not text.endswith("/") or any(sign in text for sign in " ~[") for text in (was, now, form)):
        return None
    w, n, f = laid_out(was)[0], laid_out(now)[0], laid_out(form)[0]
    shared = next((at for at, (one, other) in enumerate(zip(w, f)) if one != other), min(len(w), len(f)))
    changes = [(kind, from_, to, n[new_from:new_to]) for kind, from_, to, new_from, new_to in SequenceMatcher(None, w, n, autojunk=False).get_opcodes() if kind != "equal"]
    sounds = f
    for at, (kind, from_, to, new) in reversed(list(enumerate(changes))):
        # one of a run of the same sound added or dropped is any of them: it is taken as the last, the nearest to where the form parts
        until = changes[at + 1][1] if at + 1 < len(changes) else len(w)
        while kind == "insert" and from_ < until and w[from_] == new[0]:
            new, from_, to = new[1:] + w[from_], from_ + 1, to + 1
        while kind == "delete" and to < until and w[from_] == w[to]:
            from_, to = from_ + 1, to + 1
        if from_ >= shared:
            continue
        if to > shared:
            return None
        sounds = sounds[:from_] + new + sounds[to:]
    return sounds


def follow_leads(lang, entry):
    """The forms still transcribed as the word was before a second look corrected the word's own transcription:
    one finding to each. The correction is a decision on file that is in the entry by now. Where the form was
    the word with another ending, the finding has what the form is if it is said with the word's stress
    (carried), and the answer is yes or no; a form whose own stressed spelling puts the stress elsewhere than
    that is left out. Where the form has a stress of its own, or the correction changes its syllables, code can
    say its sounds only (resounded): the finding has those ("must"), and a model writes the transcription. Such
    a finding is made of a form that still has a sound the word no longer has, and of a form of more than one
    syllable that is stressed as the word was and states no stress in a spelling of its own. Whether the
    sounds are the form's is asked with the rest: a vowel may be long or full only under the stress, and the
    form may have its stress elsewhere (Inhibitor, Inhibitoren)."""
    leads = []
    lexemes = entry.get("lexemes") or []
    for decision in ingest_v4.settled(lang).get(entry.get("headword"), ()):
        if decision.get("fact") not in ("sounds", "stressed syllable") or decision.get("verdict") != "change" or not 0 <= decision.get("lexeme", -1) < len(lexemes):
            continue
        lexeme, variety = lexemes[decision["lexeme"]], decision.get("variety")
        said = next((p["ipa"] for p in lexeme.get("pronunciations") or []
                     if p.get("variety") == variety and p.get("ipa") and laid_out(p["ipa"])[::2] == laid_out(decision["now"])[::2]), None)
        for form in (lexeme.get("forms") or []) if said else ():
            has = form["ipa"].get(variety) if isinstance(form.get("ipa"), dict) else None
            if not has or form.get("form") == lexeme.get("lemma"):
                continue
            would, must = carried(decision["was"], said, has), None
            if not would:
                must = resounded(decision["was"], said, has)
                as_the_word_was = not form.get("reading") and witness.nuclei(has) > 1 and laid_out(has)[2] == laid_out(decision["was"])[2] != laid_out(said)[2]
                if not must or (must == laid_out(has)[0] and not as_the_word_was):
                    continue
            if would and laid_out(would)[::2] == laid_out(has)[::2]:
                continue  # the form has those sounds and that stress: where its dots stand is not the word's correction
            if any(lead["lexeme"] == decision["lexeme"] and lead["variety"] == variety and lead["was"] == has for lead in leads):
                continue
            if would and form.get("reading") and check_v4.stress_apart({"reading": form["reading"], "ipa": would}):
                continue
            leads.append({"fact": FORM_FOLLOWS, "lexeme": decision["lexeme"], "variety": variety, "was": has, "sources": 1, "form": form.get("form"),
                          "word_was": decision["was"], "word_now": said, "proposal": would, **({"must": must} if must else {}),
                          "detail": f"{form.get('form')} {variety}: {has}, the word went from {decision['was']} to {said}: {would or 'its sounds ' + must}"})
    return leads


def leads_of(lang, entry, table, stress=None):
    """What is asked about one entry: the facts no source has, one finding to a transcription (its stress and its
    sounds are one question). An English or German sound alone is not asked: it is mostly another accepted way.
    And the forms a corrected word left behind (follow_leads)."""
    asked, seen = [], {}
    for finding in witness.findings(lang, entry, table, stress):
        if finding["verdict"] != "differs" or (finding["fact"] == "sounds" and lang in witness.ACCEPTED_VARIANTS):
            continue
        if finding["fact"] == "stressed syllable" and lang in PLACE_DECIDES_STRESS and not speaks_for_the_place(lang, entry, finding, table):
            continue
        key = (finding["lexeme"], finding.get("variety"), finding["was"]) if finding["fact"] in ("sounds", "stressed syllable") else None
        if key and key in seen:
            if "  [" in finding["detail"] and "  [" not in seen[key]["detail"]:  # the one that names the sounds says more
                seen[key]["detail"] = finding["detail"]
            seen[key]["fact"] = "transcription"
            continue
        lead = {k: finding.get(k) for k in ("fact", "lexeme", "variety", "was", "detail", "sources")}
        for more in ("known", "of"):
            if more in finding:
                lead[more] = finding[more]
        asked.append(lead)
        if key:
            seen[key] = lead
    asked += follow_leads(lang, entry)
    if FACTS is None:
        return asked
    # a run that leaves the sounds out asks about the stress alone, also of a transcription whose sounds differ too
    for lead in asked:
        if lead["fact"] == "transcription" and "sounds" not in FACTS:
            lead["fact"], lead["detail"] = "stressed syllable", lead["detail"].partition("  [")[0]
    return [lead for lead in asked if lead["fact"] in FACTS or (lead["fact"] == "transcription" and "stressed syllable" in FACTS)]


def on_file(lang):
    """headword -> every decision a second look has made about it, each with what became of it: kept (the entry
    is right), corrected (changed, and the sources agree), disputed (a change the sources do not confirm)."""
    found = defaultdict(list)
    folder = ingest_v4.SETTLED / lang
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        for d in record.get("decisions") or []:
            became = "kept" if d.get("verdict") == "keep" else "corrected" if d.get("verified") else "disputed"
            found[record.get("headword")].append({**d, "became": became, "cost": record.get("total_cost_usd"), "question": record.get("question")})
        if not record.get("decisions"):  # asked all the same: the question is not to be put again
            found[record.get("headword")].append({"became": "passed over", "cost": record.get("total_cost_usd"), "question": record.get("question")})
    return found


def answers(decision, lead):
    """Whether a decision on file is the answer to this lead: the same fact of the same word with the same value,
    made when every dictionary that has the word now had it. A question about a whole transcription answered for
    its stress too; one about the stress alone said nothing of the sounds."""
    asked = "sounds" if lead["fact"] == "transcription" else lead["fact"]
    same_fact = decision.get("fact") == asked or (asked == "stressed syllable" and decision.get("fact") == "sounds")
    # A transcription is the same value whatever its syllable dots: syllable_pass.py put dots into every Polish and
    # Dutch transcription written without them, and what was decided about one of them is decided still.
    same_value = decision.get("was") == lead["was"] or (asked in ("sounds", "stressed syllable", FORM_FOLLOWS) and isinstance(decision.get("was"), str)
                                                       and decision["was"].replace(".", "") == lead["was"].replace(".", ""))
    return (same_fact and decision.get("lexeme") == lead["lexeme"] and decision.get("variety") == lead.get("variety")
            and same_value and (decision.get("sources") or 1) >= (lead.get("sources") or 1))


def still_open(leads, decisions):
    """The leads nothing on file answers."""
    return [lead for lead in leads if not any(answers(d, lead) for d in decisions)]


def question(lang, headword, entry, leads):
    lines = [f"Headword: {headword}"]
    for at in sorted({lead["lexeme"] for lead in leads}):
        lexeme = entry["lexemes"][at]
        said = ", ".join(f"{p.get('ipa')}{' ' + p['reading'] if p.get('reading') else ''} ({p.get('variety')})" for p in lexeme.get("pronunciations") or [])
        grammar = "; ".join(f"{k} {v}" for k, v in (lexeme.get("grammar") or {}).items() if k in ("gender", "number", "countability", "plural_class", "declension"))
        plurals = ", ".join(sorted(witness.plurals_of(lang, lexeme)))
        lines.append(f"Word {at + 1}: {lexeme.get('lemma')}, {lexeme.get('pos')}" + (f"; {grammar}" if grammar else "") + (f"; plural {plurals}" if plurals else "")
                     + f"; said {said}; first meaning: {(lexeme.get('senses') or [{}])[0].get('definition', '')}")
    lines.append("Findings:")
    for n, lead in enumerate(leads, 1):
        if lead["fact"] == witness.FORM_STRESS:
            form = next(f for f in entry["lexemes"][lead["lexeme"]].get("forms") or [] if f.get("reading") == lead["was"])
            which = ", ".join(f"{k} {v}" for k, v in (form.get("features") or {}).items())
            lines.append(f"{n}. Word {lead['lexeme'] + 1}, the stress of the form {form.get('form')}" + (f" ({which})" if which else "")
                         + f". The entry has {lead['was']}" + (f", transcribed {', '.join(form['ipa'].values())}" if form.get("ipa") else "")
                         + f". For a form spelt so the sources ({lead['detail'].partition(', ')[2].partition(': ')[0]}) print {', '.join(lead['known'])}.")
            continue
        if lead["fact"] == FORM_FOLLOWS:
            form = next(f for f in entry["lexemes"][lead["lexeme"]].get("forms") or [] if isinstance(f.get("ipa"), dict) and f["ipa"].get(lead["variety"]) == lead["was"])
            which = ", ".join(f"{k} {v}" for k, v in (form.get("features") or {}).items())
            if lead.get("must"):
                lines.append(f"{n}. Word {lead['lexeme'] + 1}, the {lead['variety']} transcription of the form {form.get('form')}" + (f" ({which})" if which else "")
                             + f". The entry has {lead['was']}" + (f", and spells the form with its stress {form['reading']}" if form.get("reading") else "")
                             + f". It was written when the word's own transcription was {lead['word_was']}, which has since been corrected to "
                             f"{lead['word_now']}. With that correction the form's sounds are, in order: {lead['must']}.")
                continue
            lines.append(f"{n}. Word {lead['lexeme'] + 1}, the {lead['variety']} transcription of the form {form.get('form')}" + (f" ({which})" if which else "")
                         + f". The entry has {lead['was']}: the word's own transcription as it was, {lead['word_was']}, with the form's ending. The word's has "
                         f"since been corrected to {lead['word_now']}. Said with the word's stress the form is {lead['proposal']}.")
            continue
        what = {"gender": "the gender", "plural": "the plural", witness.ACCENT: f"the word accent of the {lead.get('variety')} pronunciation {lead.get('of')}", "stressed syllable": f"the stressed syllable of the {lead['variety']} transcription",
                "sounds": f"the sounds of the {lead['variety']} transcription", "transcription": f"the {lead['variety']} transcription, its stress and its sounds"}[lead["fact"]]
        whose, _, theirs = lead["detail"].partition(", ")[2].partition(": ")
        theirs, _, pairs = theirs.partition("  [")
        lines.append(f"{n}. Word {lead['lexeme'] + 1}, {what}. The entry has {lead['was']}. The sources ({whose}) have {theirs.strip()}."
                     + (f" Sounds that differ once both are in one notation, the entry's then theirs: {pairs.rstrip(']').strip()}." if pairs.strip("] ") else ""))
    return "\n".join(lines)


def quarrels(lang, entry, lead, table):
    """How many sounds of the lead's transcription the sources contradict: none where they agree or state none."""
    most = 0
    for finding in witness.findings(lang, entry, table):
        if finding["fact"] == "sounds" and finding["verdict"] == "differs" and finding["lexeme"] == lead["lexeme"] and finding.get("variety") == lead.get("variety"):
            most = max(most, len(finding["detail"].rpartition("  [")[2].rstrip("]").split()))
    return most


# How a change is verified: reverify() holds the older disputed changes to the rule of today once. 2: a change of
# the stress alone may move a sound with it. 3: a word accent is held to its own pronunciation (wc is said two ways).
RULE = 3


def well_made(ipa, sounds):
    """Whether a transcription a model wrote for a form is those sounds and no other, laid out as the dictionary
    lays a word out: between slashes, one primary stress, and one vowel to every syllable, so that no syllable
    boundary is left out and none stands where there is no syllable."""
    if not re.fullmatch(r"/[^/\s~\[\]]+/", ipa or "") or ipa.count("ˈ") != 1:
        return False
    said, starts, _ = laid_out(ipa)
    edges = [0, *sorted(starts), len(said)]
    return said == sounds and all(witness.nuclei(said[at:to]) == 1 for at, to in zip(edges, edges[1:]))


def verified(lang, entry, lead, table, before=None):
    """Whether the sources have no quarrel left with the fact a decision changed. Where the stress alone was
    asked about, the sounds were not, and may differ from the sources' in notation only: the change stands
    when the stress agrees and the sources contradict no more of the transcription's sounds than they did in
    the entry as it was (before). Until 26 December 2026 it had to move nothing but the stress mark, which a
    right change seldom does: a vowel is long, full or reduced by where the stress is (German /ˈʊn.tɐ…ˌtsiːɐ/,
    English imino with /iː/ under the stress), and 430 such changes were set aside as disputed in one morning."""
    if lead["fact"] == FORM_FOLLOWS:
        # the carried transcription is in the form, and the form's own stressed spelling, where it has one, does not put the stress elsewhere;
        # a written one is the sounds code worked out, laid out whole (well_made), and what a second model says of it comes after (settle_one)
        forms = [f for f in entry["lexemes"][lead["lexeme"]].get("forms") or [] if isinstance(f.get("ipa"), dict) and f["ipa"].get(lead["variety"]) == lead["proposal"]]
        return bool(forms) and not any(f.get("reading") and check_v4.stress_apart({"reading": f["reading"], "ipa": lead["proposal"]}) for f in forms) \
            and ("must" not in lead or well_made(lead["proposal"], lead["must"]))
    if lead["fact"] == witness.FORM_STRESS:
        # the form is stressed as a source prints the spelling, and its transcription, where it has one, on the same syllable
        forms = [f for f in entry["lexemes"][lead["lexeme"]].get("forms") or [] if witness.unmarked(f.get("reading")) == witness.unmarked(lead["was"])]
        return bool(forms) and all(unicodedata.normalize("NFC", f["reading"]) in lead["known"]
                                   and not any(check_v4.stress_apart({"reading": f["reading"], "ipa": ipa}) for ipa in (f.get("ipa") or {}).values()) for f in forms)
    kinds = {lead["fact"]} if lead["fact"] in ("gender", "plural", witness.ACCENT) else {"sounds", "stressed syllable"}
    if lead["fact"] == "stressed syllable" and before is not None:
        kinds = {"stressed syllable"}
        if quarrels(lang, entry, lead, table) > quarrels(lang, before, lead, table):
            return False
    for finding in witness.findings(lang, entry, table):
        if finding["lexeme"] == lead["lexeme"] and finding["fact"] in kinds and finding["verdict"] == "differs" \
                and (finding.get("variety") in (None, lead.get("variety"))) and not (finding["fact"] == "sounds" and lang in witness.ACCEPTED_VARIANTS) \
                and ("of" not in lead or finding.get("of") == lead["of"]):  # an accent: of the pronunciation asked about, not of another way of saying the word
            return False
    return True


def decide(lang, entry, leads, answer, table):
    """The model's answer turned into decisions a program stands behind: each with the fact, where it is, the value
    it was made about, and whether the sources agree with the change."""
    decisions = []
    by_number = {d.get("n"): d for d in answer.get("decisions") or []}
    for n, lead in enumerate(leads, 1):
        said = by_number.get(n) or {"verdict": "keep", "why": "no answer"}
        fact = "sounds" if lead["fact"] == "transcription" else lead["fact"]
        decision = {"fact": fact, "lexeme": lead["lexeme"], "variety": lead.get("variety"), "was": lead["was"], "verdict": said.get("verdict"),
                    "why": (said.get("why") or "")[:300], "sources": lead.get("sources")}
        if said.get("verdict") == "add" and fact != "plural":
            decision["verdict"] = "change"  # only a plural can be added to
        if fact == FORM_FOLLOWS and said.get("verdict") in ("change", "add") and lead.get("must"):
            value = (said.get("value") or "").strip()
            if not value or laid_out(value)[::2] == laid_out(lead["was"])[::2]:
                # the entry's own sounds and stress given back, at most with other dots: nothing this question is about changes
                said = {"verdict": "keep", "why": said.get("why") or "no other transcription given"}
                decision["verdict"] = "keep"
            else:
                lead = {**lead, "proposal": value}  # what the model wrote: held to the sounds code worked out, then read by a second model
                decision.update(verdict="change", form=lead.get("form"), written=True)
        elif fact == FORM_FOLLOWS and said.get("verdict") in ("change", "add"):
            said = {**said, "verdict": "change", "value": lead["proposal"]}  # the one value there is: what the word's change makes of the form
            decision.update(verdict="change", form=lead.get("form"))
        if said.get("verdict") in ("change", "add") and said.get("value"):
            decision["now"] = unicodedata.normalize("NFC", said["value"].strip()) if fact == witness.FORM_STRESS else said["value"].strip()
            if said.get("reading"):
                decision["reading"] = said["reading"].strip()
            if "of" in lead:
                decision["of"] = lead["of"]
            if said.get("ipa") and fact == witness.FORM_STRESS:
                decision["ipa"] = said["ipa"].strip()
            trial = json.loads(json.dumps(entry))
            decision["verified"] = bool(ingest_v4.apply_decisions(lang, trial, [decision])) and verified(lang, trial, lead, table, entry)
        decisions.append(decision)
    return decisions


def reverify(lang, table):
    """Holds the changes of a stress that are on file as disputed to the rule of today (RULE), each record once:
    the answer was paid for and stands, only what a program makes of it is decided again. One that the sources
    now confirm is marked verified in its record, and ingest writes it into the entry's file like any other.
    Says how many."""
    stood, folder = 0, ingest_v4.SETTLED / lang
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        again = [d for d in record.get("decisions") or []
                 if d.get("fact") in ("stressed syllable", witness.ACCENT) and d.get("verdict") == "change" and d.get("now") and not d.get("verified")]
        if not again or record.get("rule", 1) >= RULE:
            continue
        raw = raw_of(lang, record.get("headword") or "")
        if raw and raw[0].get("lexemes"):
            entry = ingest_v4.clean_entry(lang, json.loads(json.dumps(raw[0])), raw[1], duplicates=copies_of(lang, record.get("headword") or ""))
            for decision in again:
                trial = json.loads(json.dumps(entry))
                lead = {key: decision[key] for key in ("fact", "lexeme", "variety", "was", "of") if key in decision}
                if ingest_v4.apply_decisions(lang, trial, [decision]) and verified(lang, trial, lead, table, entry):
                    decision["verified"], decision["verified_by_rule"] = True, RULE
                    stood += 1
        record["rule"] = RULE
        part = path.with_name(path.name + ".part")
        part.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        part.replace(path)
    return stood


def same_question(one, other):
    """Two questions are one when they name the same facts, values and sources: the sentence that lists the sounds
    that differ is worked out from those and is no part of what is asked."""
    bare = lambda text: re.sub(r" Sounds that differ once both[^\n]*", "", text)  # noqa: E731
    return bare(one) == bare(other)


def rest(seconds):
    until = time.time() + seconds
    while time.time() < until:
        if STOP_FILE and Path(STOP_FILE).exists():
            return False
        time.sleep(min(10, max(0.0, until - time.time())))
    return True


def by_command(a, asked, system, headword):
    """The answer of the command line on this machine and what it used, or why there is none ("error", "stopped")."""
    EMPTY.mkdir(parents=True, exist_ok=True)
    cmd = ["claude", "-p", asked, "--model", a.model, "--effort", a.effort, "--tools", "", "--system-prompt", system, "--json-schema", json.dumps(SCHEMA),
           "--output-format", "json", "--no-session-persistence", "--strict-mcp-config", "--mcp-config", "{\"mcpServers\": {}}"]
    retries = 0
    while True:
        if STOP_FILE and Path(STOP_FILE).exists():
            return "stopped"
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=600, cwd=EMPTY)
        except subprocess.TimeoutExpired:
            r = subprocess.CompletedProcess(cmd, 1, stdout="", stderr="the call took longer than ten minutes")
        try:
            res = json.loads(r.stdout)
        except json.JSONDecodeError:
            res = {"is_error": True, "result": (r.stderr or r.stdout or "no output")[-300:]}
        if not res.get("is_error"):
            break
        limited = re.search(r"limit|usage|quota", str(res.get("result")), re.I)
        retries += not limited
        if retries > 6:
            print(f"giving up for this run at {headword}: {str(res.get('result'))[:120]!r}", flush=True)
            return "error"
        print(f"{'limit' if limited else 'error'} at {headword} ({str(res.get('result'))[:80]!r}); waiting ten minutes", flush=True)
        if not rest(600):
            return "stopped"
    answer = res.get("structured_output")
    if answer is None:
        try:
            answer = json.loads((res.get("result") or "").strip().strip("`").removeprefix("json"))
        except json.JSONDecodeError:
            answer = {"decisions": []}
    usage = res.get("usage") or {}
    return answer, {"total_cost_usd": res.get("total_cost_usd"), "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens")}


def by_gateway(a, asked, system, headword):
    """The same question through the studio's gateway, where the plans' workers answer and the dashboard's switches
    hold (review_v4.ask_gateway). "held" once it says the calls are held: the run then asks nothing more."""
    import review_v4  # here: only a run that asks needs it
    if HELD:
        return "held"
    if UNTIL[0] and time.time() > UNTIL[0]:
        return "later"  # the run's time is up: the next run asks
    try:
        answer, usage = review_v4.ask_gateway(f"claude:{a.model}:{a.effort}", asked, system, SCHEMA, purpose="lexicon_settle", prompt_cache=True)
    except review_v4.Wall as held:
        HELD.append(str(held))
        print(f"the gateway holds the calls: {str(held)[:160]}", flush=True)
        return "held"
    except RuntimeError as broken:
        print(f"no answer at {headword}: {str(broken)[:160]}", flush=True)
        return "error"
    return answer, {"total_cost_usd": usage.get("cost_usd"), "input_tokens": usage.get("input"), "output_tokens": usage.get("output"),
                    "account": usage.get("account"), "through": "gateway"}


def second_question(lang, entry, leads):
    """What the second model is asked about the forms a first model wrote a transcription of: the word, its
    transcription as corrected, the form and the form's sounds. Not what the entry had, and not the first answer."""
    lines = []
    for n, lead in enumerate(leads, 1):
        lexeme = entry["lexemes"][lead["lexeme"]]
        form = next(f for f in lexeme.get("forms") or [] if isinstance(f.get("ipa"), dict) and f["ipa"].get(lead["variety"]) == lead["was"])
        which = ", ".join(f"{k} {v}" for k, v in (form.get("features") or {}).items())
        lines.append(f"{n}. The word {lexeme.get('lemma')}, {lexeme.get('pos')}, said {lead['word_now']} ({lead['variety']}). Its form {form.get('form')}"
                     + (f" ({which})" if which else "") + f". The form's sounds, in order: {lead['must']}.")
    return "\n".join(lines)


def second_reading(a, lang, headword, entry, leads, decisions):
    """Has a model of another family write the same forms, blind, and keeps a written transcription only where
    the two agree on what code cannot work out: how many syllables the form has and which one is stressed. The
    sounds are the ones code worked out in both, or the second answer says nothing for the first. Marks each
    decision verified or not and says what the call used; "later" when the gateway holds that model's calls,
    "error" when it gave no answer: nothing is written down then, and the first answer is found again by the
    gateway when the entry is next asked about."""
    import review_v4  # here: only a run that asks needs it
    seat = getattr(a, "second", None) or SECOND
    system = SECOND_PROMPT.format(name=LANG_NAME[lang]) + "\nThis dictionary's notation: " + " ".join(sounds_v4(v, PROMPT_VERSION) for v in VARIETIES[lang])
    try:
        answer, usage = review_v4.ask_gateway(seat, second_question(lang, entry, leads), system, SECOND_SCHEMA, purpose="lexicon_settle")
    except review_v4.Wall as held:
        SECOND_HELD.append(str(held))
        print(f"the gateway holds the second model's calls: {str(held)[:160]}", flush=True)
        return "later"
    except RuntimeError as broken:
        print(f"no second reading at {headword}: {str(broken)[:160]}", flush=True)
        return "error"
    theirs = {one.get("n"): (one.get("ipa") or "").strip() for one in (answer.get("forms") or []) if isinstance(one, dict)}
    for n, (lead, decision) in enumerate(zip(leads, decisions), 1):
        second = theirs.get(n) or ""
        decision["second"] = second
        decision["verified"] = bool(re.fullmatch(r"/[^/\s~\[\]]+/", second) and laid_out(second)[0] == lead["must"] and witness.stress_place(second)
                                    and witness.stress_place(second) == witness.stress_place(decision["now"]))
    return {"seat": seat, "total_cost_usd": usage.get("cost_usd"), "account": usage.get("account")}


def settle_one(a, lang, table, headword, entry, leads):
    through_gateway = bool(os.environ.get("ALMONIUM_GATEWAY_URL") or os.environ.get("ALMONIUM_GATEWAY"))
    if (SECOND_HELD or not through_gateway) and not a.dry:
        # a form's transcription is written only where a second model can read it too: through the gateway, while it lets that model answer
        leads = [lead for lead in leads if not lead.get("must")]
        if not leads:
            return "later"
    asked = question(lang, headword, entry, leads)
    system = system_prompt(lang, any(lead["fact"] == "plural" for lead in leads), any(lead["fact"] == witness.FORM_STRESS for lead in leads),
                           any(lead["fact"] == FORM_FOLLOWS and not lead.get("must") for lead in leads), any(lead["fact"] == witness.ACCENT for lead in leads),
                           any(lead.get("must") for lead in leads))
    sha = hashlib.sha256((system + "\n" + asked).encode("utf-8")).hexdigest()[:12]
    folder = ingest_v4.SETTLED / lang
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{headword}.{sha}.json"
    # asked before, in these words or with the differing sounds listed another way: the answer is on file
    if target.exists() or any(same_question(json.loads(f.read_text(encoding="utf-8")).get("question", ""), asked) for f in folder.glob(f"{headword}.*.json")):
        return "have"
    if a.dry:
        print(f"--- {lang} {headword}\n{asked}\n", flush=True)
        if any(lead.get("must") for lead in leads):
            print(f"--- {lang} {headword}, the second model\n{second_question(lang, entry, [lead for lead in leads if lead.get('must')])}\n", flush=True)
        return "dry"
    t0 = time.time()
    # through the studio's gateway where one is named: the host's (ALMONIUM_GATEWAY_URL) or, on a laptop, a command
    # that picks the plan account (ALMONIUM_GATEWAY, review_v4.GATEWAY); the command line's own login otherwise
    got = (by_gateway if through_gateway else by_command)(a, asked, system, headword)
    if isinstance(got, str):
        return got
    answer, used = got
    decisions = decide(lang, entry, leads, answer, table)
    # a transcription the model wrote and code found well made: a second model writes the form too, and the two have to agree
    written = [(lead, decision) for lead, decision in zip(leads, decisions) if decision.get("written") and decision.get("verified")]
    second = second_reading(a, lang, headword, entry, [lead for lead, _ in written], [decision for _, decision in written]) if written else None
    if isinstance(second, str):
        return second
    if second:
        used = {**used, "total_cost_usd": (used.get("total_cost_usd") or 0) + (second.get("total_cost_usd") or 0), "second": second}
    record = {"headword": headword, "language": lang, "settle_version": SETTLE_VERSION, "question_sha": sha, "model": a.model, "effort": a.effort,
              "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "on": socket.gethostname(), "wall_s": round(time.time() - t0, 1), **used,
              "question": asked, "decisions": decisions}
    target.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    told = "; ".join(f"{d['fact']} {d['was']} {'+' if d['verdict'] == 'add' else '->'} {d.get('now')} ({'verified' if d.get('verified') else 'DISPUTED'})" if d["verdict"] != "keep"
                     else f"{d['fact']} {d['was']} kept{' against ' + str(d['sources']) + ' sources' if (d.get('sources') or 0) > 1 else ''}: {d['why'][:60]}" for d in decisions)
    print(f"settle {lang} {headword:20} ${used.get('total_cost_usd') or 0:.4f}  {told}", flush=True)
    return "asked"


_copies = {}  # language -> {headword: {the place of a lexeme: the headword that has it}}, as the last whole reading found them


def copies_of(lang, headword):
    """The lexemes of a written entry that ingest drops because the word is published under another of its
    spellings (ingest_v4.find_duplicates: урожай is served as врожай), as the last whole reading of the language
    found them. An entry is looked at as it is published, so nothing is asked about such a copy, and a lexeme
    has the place in_place.current gives it when a decision is written. Until 26 December 2026 the copies were
    read too: their answers could be written nowhere and were counted as being written for ever."""
    if lang not in _copies:
        try:
            _copies[lang] = json.loads((STATE_FOLDER / f"{lang}.json").read_text(encoding="utf-8")).get("copies") or {}
        except (OSError, json.JSONDecodeError):
            _copies[lang] = {}
    return {int(place): other for place, other in (_copies[lang].get(headword) or {}).items()}


def look(lang, table):
    """(how many entries the language has, [(headword, the entry as published, its leads)]) for every entry with a
    fact no source has."""
    raw, found, entries = ingest_v4.load_raw(lang), [], 0
    _copies[lang] = {headword: {str(place): other for place, other in places.items()}
                     for headword, places in ingest_v4.find_duplicates(raw, ingest_v4.zipf_of(lang))[0].items() if places}
    stress = stress_of(lang, (written for written, _ in raw.values()))
    for headword in sorted(raw):
        written, meta = raw[headword]
        if not written.get("lexemes"):
            continue
        entries += 1
        entry = ingest_v4.clean_entry(lang, json.loads(json.dumps(written)), meta, duplicates=copies_of(lang, headword))
        leads = leads_of(lang, entry, table, stress)
        if leads:
            found.append((headword, entry, leads))
    return entries, found


def standing(lang, found, failed=()):
    """What stands of a language's leads against the decisions on file: the counts for the page, the entries
    that still have a question to ask [(headword, entry, the open leads)], and the disputed facts by name."""
    decided, jobs, disputed = on_file(lang), [], []
    counts = Counter(differ=len(found))
    for headword, entry, leads in found:
        mine = decided.get(headword, ())
        left, passed_over = still_open(leads, mine), False
        if left:
            # The very question that would be asked is on file: a record of before the number of sources was
            # written down, or an answer that passed a finding over. Asking returns that record and nothing
            # else, so its answer stands for the sources of today, and the entry is not waiting for one.
            asked = question(lang, headword, entry, left)
            again = [{**d, "sources": max(lead.get("sources") or 1 for lead in left)} for d in mine if d.get("question") and same_question(d["question"], asked)]
            if again:
                mine, left, passed_over = list(mine) + again, [], bool(still_open(left, again))
        for lead in leads:
            answer = next((d for d in reversed(mine) if answers(d, lead)), None)
            if answer is None:
                continue
            # a correction still listed has not been written into the entry's file yet (the next publish pass does it)
            counts["being written" if answer["became"] == "corrected" else answer["became"]] += 1
            if answer["became"] == "disputed":
                disputed.append({"language": lang, "headword": headword, "fact": lead["fact"], "was": lead["was"], "now": answer.get("now") or "",
                                 "why": (answer.get("why") or "")[:200]})
        if passed_over or (left and f"{lang}/{headword}" in failed):
            counts["no answer"] += 1
        elif left:
            jobs.append((headword, entry, left))
    made = [d for decisions in decided.values() for d in decisions]
    counts["corrected"] = sum(d["became"] == "corrected" for d in made)
    counts["waiting"] = len(jobs)
    cost = sum(c for c in {id(d): d.get("cost") or 0 for d in made}.values())
    return dict(counts), jobs, disputed, cost


def listing(lang):
    """{writer/file: [size, time]} of every written file of a language: what tells a changed entry from an untouched one."""
    files = {}
    for folder in ingest_v4.dictionary_folders(lang, ingest_v4.OUT):
        with os.scandir(folder) as listed:
            for one in listed:
                if one.name.endswith(".json") and one.is_file():
                    stat = one.stat()
                    files[f"{folder.parent.name}/{one.name}"] = [stat.st_size, stat.st_mtime_ns]
    return files


def made_with(lang):
    """The scripts and the tables every lead of a language is made with. When one changes, every entry is read
    again. Of this script only what makes a lead counts (LEADS_MADE_BY): a change to how an answer is asked for,
    verified or counted leaves the leads as they are, and reading every language whole is half an hour on the host."""
    mark = hashlib.sha256((ingest_v4.CODE_MARK + LEADS_MADE_BY).encode("utf-8"))
    tables = (witness.HERE / "wiktionary").glob
    for table in sorted([*tables(f"{lang}.*facts.tsv"), *tables(f"{lang}.*stress.tsv"), *tables(f"{lang}.*.accent.tsv")]):
        mark.update(f"{table.name}\t{table.stat().st_size}\t{table.stat().st_mtime_ns}\n".encode("utf-8"))
    return mark.hexdigest()[:16]


def raw_of(lang, headword):
    """(entry, meta) of one headword as ingest_v4.load_raw takes it out of the writers' folders, or None: the
    preferred writer's file, unless it is a refusal and another's has senses. Read for the one word, so that a
    changed file does not have the whole language read (tests hold the two to the same answer)."""
    found = None
    for folder in ingest_v4.dictionary_folders(lang, ingest_v4.OUT):
        path = folder / f"{headword}.json"
        if not path.is_file() or (found and found[0].get("lexemes")):
            continue
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict) or "error" in entry or "headword" not in entry or (found and not entry.get("lexemes")):
            continue
        meta_path = path.with_name(path.stem + ".meta.json")
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        found = (entry, {**meta, "writer": folder.parent.name})
    return found


LEADS_MADE_BY = hashlib.sha256("".join([inspect.getsource(part) for part in (leads_of, stress_of, speaks_for_the_place, follow_leads, carried, resounded, laid_out, look)]
                                       + [repr(sorted(PLACE_DECIDES_STRESS))]).encode("utf-8")).hexdigest()
MANY = 3000  # more changed entries than this, and reading the language whole is as quick
_tables = {}


def table_of(lang):
    """The language's tables, read when a run first needs them: a language nothing changed in needs none."""
    if lang not in _tables:
        _tables[lang] = witness.facts(lang)
    return _tables[lang]


def signature(files):
    """How many written files a language has, the latest time among them and their sizes together: the same
    three numbers, and no file was written, changed or taken away."""
    return [len(files), max((changed for _, changed in files.values()), default=0), sum(size for size, _ in files.values())]


def current(lang, keep=True):
    """[(headword, the entry as published, its leads)] of a language today. What the last run found is kept in
    out/settle-state/<lang>.json, and the size and time of every written file beside it (<lang>.files.json):
    only an entry whose own file changed since is read again, and when no file changed nothing is read, not
    even the tables. On the host a whole language takes minutes to read (English: 190,000 files), and while a
    language had questions waiting it was read whole every ten minutes (26 December 2026)."""
    def kept(name):
        try:
            return json.loads((STATE_FOLDER / name).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
    known, files, made = kept(f"{lang}.json"), listing(lang), made_with(lang)
    found = known.get("found") or {}
    _copies[lang] = known.get("copies") or {}
    if known.get("made_with") == made and known.get("signature") == signature(files):
        return [(headword, entry, leads) for headword, (entry, leads) in sorted(found.items())]
    before = kept(f"{lang}.files.json")
    changed = {name.removesuffix(".json").removesuffix(".meta") for name in {key.partition("/")[2] for key in set(files) | set(before) if files.get(key) != before.get(key)}}
    if known.get("made_with") != made or not before or len(changed) > MANY:
        found = {headword: [entry, leads] for headword, entry, leads in look(lang, table_of(lang))[1]}
    else:
        fresh = {}
        for headword in sorted(changed):
            found.pop(headword, None)
            raw = raw_of(lang, headword)
            if raw and raw[0].get("lexemes"):
                fresh[headword] = raw
        stress = stress_of(lang, (written for written, _ in fresh.values()))
        for headword, (written, meta) in fresh.items():
            entry = ingest_v4.clean_entry(lang, json.loads(json.dumps(written)), meta, duplicates=copies_of(lang, headword))
            if leads := leads_of(lang, entry, table_of(lang), stress):
                found[headword] = [entry, leads]
    if keep:
        remember(lang, files, made, found)
    return [(headword, entry, leads) for headword, (entry, leads) in sorted(found.items())]


def remember(lang, files, made, found):
    STATE_FOLDER.mkdir(parents=True, exist_ok=True)
    for name, said in ((f"{lang}.files.json", files),
                       (f"{lang}.json", {"made_with": made, "signature": signature(files), "found": found, "copies": _copies.get(lang) or {}})):
        part = STATE_FOLDER / (name + ".part")
        part.write_text(json.dumps(said, ensure_ascii=False), encoding="utf-8")
        part.replace(STATE_FOLDER / name)


def words_of(jobs):
    """The words the open leads are about, as a source asked by the word is asked for them."""
    return list(dict.fromkeys(entry["lexemes"][lead["lexeme"]].get("lemma") or "" for _, entry, leads in jobs for lead in leads))


def auto(a, today=None, lookup=None):
    """One run of the second look with nobody starting it. Returns the summary it wrote."""
    global FACTS
    FACTS = set(AUTO_FACTS)
    del HELD[:], SECOND_HELD[:]
    UNTIL[0] = time.time() + 60 * a.minutes if getattr(a, "minutes", 0) else 0.0
    folder = STATE_FOLDER
    try:
        state = json.loads((folder / STATE).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        state = {}
    today = today or time.strftime("%Y-%m-%d", time.gmtime())
    asked_today = (state.get("calls") or {}).get(today, 0)
    left, lookups = max(0, min(a.calls, a.day - asked_today)), a.lookups
    languages, failed = state.setdefault("languages", {}), state.setdefault("failed", {})
    _tables.clear()

    def save(summary=None):
        """What the run knows so far, kept after every language: a run that is cut short loses one language's count."""
        if a.dry:
            return
        state["calls"] = {today: asked_today}
        folder.mkdir(parents=True, exist_ok=True)
        for name, said in ((STATE, state),) + (((SUMMARY, summary),) if summary else ()):
            part = folder / (name + ".part")
            part.write_text(json.dumps(said, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            part.replace(folder / name)  # a page never reads half a file

    for lang in a.langs.split(","):
        if not any((witness.HERE / "wiktionary").glob(f"{lang}.*facts.tsv")) and table_of(lang) is None:
            print(f"{lang}: no facts table; run lemma_index.py and open_sources.py", flush=True)
            languages.pop(lang, None)
            continue
        # Once the run's time is up nothing can be asked, and reading a language (minutes, on the host, when a
        # script or a table changed) only takes the run past the hour its unit allows: the run of 05:44 on
        # 26 December read on after its 35 minutes and was killed before it wrote what it had found. The
        # language keeps the numbers of the last run that looked at it, and the next run reads it.
        if UNTIL[0] and time.time() > UNTIL[0] and lang in languages:
            print(f"{lang}: not looked at, the run's time is up", flush=True)
            continue
        found = current(lang, keep=not a.dry)
        if state.setdefault("rule", {}).get(lang, 1) < RULE and not a.dry:
            stood = reverify(lang, table_of(lang))
            state["rule"][lang] = RULE
            print(f"{lang}: {stood} disputed changes stand by the rule of today", flush=True)
        given_up = {key for key, tries in failed.items() if tries >= TRIES}
        counts, jobs, disputed, cost = standing(lang, found, given_up)
        unasked = 0
        if lang in open_sources.BY_WORD and jobs and not a.dry:
            done, unasked = open_sources.ask_by_word(lang, words_of(jobs), lookups, fetch=lookup)
            lookups -= done
            if done:  # the source may have what the entry has: the leads are read again with its table
                _tables.pop(lang, None)
                stress = stress_of(lang, (entry for _, entry, _ in found))
                found = [(headword, entry, leads) for headword, entry, _ in found if (leads := leads_of(lang, entry, table_of(lang), stress))]
                # it was asked only about words that had a lead, so no other entry's leads changed with its table
                remember(lang, listing(lang), made_with(lang), {headword: [entry, leads] for headword, entry, leads in found})
                counts, jobs, disputed, cost = standing(lang, found, given_up)
        # a word the source has not answered for yet is not put to a model: its answer may settle it for nothing
        ready = [job for job in jobs if all(open_sources.asked_by_word(lang, word) for word in words_of([job]))]
        take = ready[:left]
        if take and not a.dry:
            table = table_of(lang)  # read once, before the calls go out side by side
            with ThreadPoolExecutor(a.workers) as pool:
                done = list(pool.map(lambda job: settle_one(a, lang, table, *job), take))
            for (headword, _, _), outcome in zip(take, done):
                if outcome == "error":
                    failed[f"{lang}/{headword}"] = failed.get(f"{lang}/{headword}", 0) + 1
            asked = done.count("asked")
            left, asked_today = left - asked, asked_today + asked
            if asked or "error" in done:
                counts, jobs, disputed, cost = standing(lang, found, {key for key, tries in failed.items() if tries >= TRIES})
            print(f"{lang}: " + ", ".join(f"{done.count(k)} {k}" for k in sorted(set(done))), flush=True)
        counts.update(unasked=unasked)
        _tables.pop(lang, None)  # one language's tables in memory at a time
        languages[lang] = {"counts": counts, "disputed": disputed, "cost_usd": round(cost, 2)}
        save()
        print(f"{lang}: {counts.get('differ', 0)} entries with a fact no source has, {counts.get('waiting', 0)} waiting for a second look"
              + (f", {unasked} words not asked of {witness.SOURCE_NAMES.get(open_sources.BY_WORD[lang], 'its source')} yet" if unasked else ""), flush=True)
    total = Counter()
    for one in languages.values():
        total.update({name: count for name, count in one["counts"].items() if isinstance(count, int)})
    summary = {"updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "on": socket.gethostname(), "facts": sorted(AUTO_FACTS),
               "per_run": a.calls, "per_day": a.day, "asked_today": asked_today, "held": (HELD[0][:300] if HELD else None),
               "cost_usd": round(sum(one.get("cost_usd") or 0 for one in languages.values()), 2), "total": dict(total),
               "languages": {lang: one["counts"] for lang, one in sorted(languages.items())},
               "disputed": [word for _, one in sorted(languages.items()) for word in one.get("disputed") or []][:300]}
    save(summary)
    print(f"second look: {total.get('waiting', 0)} entries waiting, {asked_today} asked today of {a.day} at most, "
          f"{total.get('corrected', 0)} facts corrected so far, {total.get('disputed', 0)} disputed" + ("; the gateway holds the calls" if HELD else ""), flush=True)
    return summary


def main():
    global STOP_FILE, FACTS
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--langs", default="es,it,pt,ru,fr,de,en")
    ap.add_argument("--take", default="", help="how many entries of each language, drawn at random: pt:10,es:6 (a language not named: all)")
    ap.add_argument("--seed", default="2026-11-19")
    ap.add_argument("--model", default=current("opus"), type=current)
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--second", default=SECOND, type=seat, help="the seat of the model that reads a written form's transcription a second time, blind")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--dry", action="store_true", help="print the questions, pay nothing")
    ap.add_argument("--stop-file", default="", help="once this file exists, finish the calls in flight and make no other")
    ap.add_argument("--facts", default="", help="ask only about these: gender, plural, stress, sounds, forms (the stress of a form), carried (a form's transcription after the word's was corrected), accent (the Swedish word accent); comma-separated; all when not given")
    ap.add_argument("--auto", action="store_true", help="the run of the timer: every written language; gender, plural, stress and the stress of each form; only what changed, within the limits")
    ap.add_argument("--calls", type=int, default=20, help="--auto: at most this many questions in this run")
    ap.add_argument("--day", type=int, default=1000, help="--auto: at most this many questions in a day, over every run")
    ap.add_argument("--lookups", type=int, default=300, help="--auto: at most this many words asked of a source that is asked by the word, one a second")
    ap.add_argument("--minutes", type=int, default=0, help="--auto: start no question later than this many minutes into the run (0: no such limit)")
    ap.add_argument("--reverify", action="store_true", help="hold the disputed changes of a stress or a word accent on file to the rule of today, pay nothing (--auto does it once by itself)")
    a = ap.parse_args()
    STOP_FILE = a.stop_file
    if a.reverify:
        for lang in a.langs.split(","):
            print(f"{lang}: {reverify(lang, witness.facts(lang))} disputed changes stand by the rule of today", flush=True)
        return
    if a.auto:
        if "--langs" not in sys.argv:
            a.langs = ",".join(ingest_v4.LANGS)
        auto(a)
        return
    FACTS = {{"stress": "stressed syllable", "forms": witness.FORM_STRESS, "carried": FORM_FOLLOWS, "accent": witness.ACCENT}.get(name, name) for name in a.facts.split(",") if name} or None
    take = dict((part.split(":")[0], int(part.split(":")[1])) for part in a.take.split(",") if part)
    for lang in a.langs.split(","):
        table = witness.facts(lang)
        if table is None:
            print(f"{lang}: no facts table; run lemma_index.py and open_sources.py")
            continue
        _, found = look(lang, table)
        asked = standing(lang, found)[1]  # a fact with a decision on file is not asked about again
        if lang in take:
            asked = random.Random(f"{a.seed}-{lang}").sample(asked, min(len(asked), take[lang]))
        print(f"{lang}: {len(asked)} entries, {sum(len(leads) for _, _, leads in asked)} facts to settle", flush=True)
        with ThreadPoolExecutor(a.workers) as pool:
            done = list(pool.map(lambda job: settle_one(a, lang, table, *job), asked))
        print(f"{lang}: " + ", ".join(f"{done.count(k)} {k}" for k in sorted(set(done))), flush=True)
    print("done")


if __name__ == "__main__":
    main()
