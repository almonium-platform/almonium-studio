"""What prompts v4.24 and v4.25 ask a writer for, written into the entries written before them: one pass of two models.

Four facts that the dictionaries of the languages print and an older entry says in a note or not at all
(docs/LEXICON.md, "Prompt v4.24" and "Prompt v4.25"):

  forms      a form that is chosen by how the next word begins (French bel, cet; Italian quel, quell', quegli) says so
             in its features, Before, and a form a word takes only directly before its noun (Spanish gran, buen) says
             Placement=Pre. French, Italian, Spanish and Portuguese
  double     an Italian word after which the next word's first consonant is said double (a casa, è vero, tre cani)
             says next_start: Double in its grammar
  reformed   a French spelling the rectifications of 1990 introduced beside the traditional one says reformed: true
  el         a Spanish feminine noun that begins with a stressed a says which article stands directly before it in the
             singular: initial Vowel where it is el and un (el agua, un hacha), Cons where it is la and una all the
             same (la a, la hache); the note that said so goes or is shortened

The steps are the ones of form_note_pass.py, and so is the rule: a value is written only where two models that do
not see each other's answers give the same one, the entry can take it, and the dictionary's own check still takes
the entry afterwards. Both models are on the Claude plan (the first Opus, the second Sonnet), so a third one of
another maker (GPT, on the Codex plan) reads the same batches afterwards, and what it does not say as the entries do
is listed to be looked up in the sources.

  collect   the words of one kind, in batches
  ask       each batch to the first model
  check     the same batches to the second model
  apply     what both gave is written into the entries' files
  third     the same batches to a model of another maker, which sees no answer
  compare   what the third one says beside what the entries say today; what differs is written to third-differs.json
  settle    what a look into the sources settled of those differences (settled.json) is written into the entries

Usage (from the studio repository root; ask and check are paid, on a plan):
  next_word_pass.py forms|double|reformed|el collect
  next_word_pass.py forms|double|reformed|el ask [--model opus] [--effort medium] [--workers 6]
  next_word_pass.py forms|double|reformed|el check [--model sonnet] [--workers 6]
  next_word_pass.py forms|double|reformed|el apply [--dry-run]     (LEXICON_NEXT_WORD_PASS_DIR names the work folder)
  next_word_pass.py forms|double|reformed|el third [--model astra] [--workers 6]
  next_word_pass.py forms|double|reformed|el compare [--also FOLDER]   (a work folder whose two answers count as well)
  next_word_pass.py double|reformed settle [--dry-run]
"""
import argparse, json, os, re, subprocess, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import in_place  # noqa: E402
import ingest_v4  # noqa: E402
import note_pass  # noqa: E402
from current_models import current  # noqa: E402
from prompting import LANG_NAME  # noqa: E402

OUT = ingest_v4.OUT
WORK = Path(os.environ.get("LEXICON_NEXT_WORD_PASS_DIR", Path.home() / ".cache/almonium-next-word-pass"))
LANGS = {"forms": ("fr", "it", "es", "pt"), "double": ("it",), "reformed": ("fr",), "el": ("es",)}
BATCH = {"forms": 15, "double": 40, "reformed": 40, "el": 30}
ARTICLE = {"el": "Vowel", "la": "Cons"}  # the article a Spanish feminine noun in stressed a takes, as its initial
# the parts of speech whose forms the next word chooses
CHOSEN = ("ADJ", "DET", "PRON", "NUM", "ADP")
BEFORE = ("Vowel", "Cons", "Impure")  # the order they are written in
# the Italian words of two syllables stressed on the first that double the next consonant; every other candidate is
# a word of one syllable that ends in a vowel
LONGER = ("come", "dove", "ove", "qualche", "sopra", "sovra")
JOINING = ("and", "or", "but", "which", "that", "who", "though", "although", "e", "o", "ma", "et", "ou", "mais", "y", "pero", "aunque",
           "sino", "que", "che")

SYSTEM = {
    "forms": """You read entries of a learner's dictionary of French, Italian, Spanish or Portuguese. Each item is one word with the forms its entry lists, the features each form has now, the note on the word and the note on each form (a note is in English or in the language of the entry). Some of these forms are used only because of the word that follows, and the entry says so in a note or not at all. For each form that is so, say it in two features. A program writes your answer into the entry, so a value you give wrongly becomes a wrong fact about the word: when in doubt, give nothing for the form.

"before": how the next word begins when this form is the one used. A list of one or more of:
- Vowel: a vowel sound. French bel, nouvel, vieil, fol, mol, cet stand before a masculine singular noun that begins with a vowel sound; mon, ton, son as feminine forms stand before a feminine noun that begins with a vowel sound. Italian bell', quell', l', un', buon', sant', grand' stand before a vowel.
- Cons: an ordinary consonant. Italian bel, quel, il, un, i, bei, quei, san stand before a consonant that is not one of the starts below.
- Impure: Italian only, the start that takes lo and uno: s followed by a consonant, z, gn, ps, pn, x, and the sound of y. Italian lo, uno stand before it.
A form used before two of them gets both: Italian begli, quegli and gli stand before a vowel and before the impure start (["Vowel", "Impure"]); buon, nessun, alcun, ciascun stand where un does, before a vowel and before an ordinary consonant (["Vowel", "Cons"]).
Give "before" only to a form that the next word chooses. An ordinary feminine or plural (belle, beaux, grandi, buena) is not chosen by the next word and gets nothing. A form that follows a rule of another kind (Spanish el or un before a feminine noun that begins with a stressed a) gets nothing: the note stays.

"placement": "Pre" for a form the word takes only when it stands directly before its noun, whatever the noun begins with: Spanish gran, buen, mal, primer, tercer, algún, ningún, cualquier, san; Portuguese grão, são; a title cut short before a name. null for every other form, and null where you give "before" (a form that stands before a certain start stands before the noun anyway).

"rest": what is left of the form's own note once the features say their part: the note's own words, as they stand, with nothing reworded and nothing added; an empty string when nothing is left or the form had no note; the whole note when you give the form nothing. Words that say more than the features do stay ("optional in the feminine", "before a proper name", "in formal writing").

"note_rest": the same for the note on the word, when it says only what the forms' features now say ("before a noun takes article-like forms: bel, bell', bei, begli" is said by the features of those forms and leaves an empty string). Return the whole note unchanged when any part of it would be lost or when you are not sure, and null when the word has no note.

List only the forms you give something to or whose note you change. Return JSON only: {"items": [{"n": 1, "forms": [{"i": 0, "before": ["Cons"], "placement": null, "rest": ""}], "note_rest": null}]}""",
    "double": """You are asked about the raddoppiamento sintattico (rafforzamento fonosintattico) of standard Italian: after certain words the first consonant of the next word is said double, and spelling does not show it (a casa is said /ak.ˈka.sa/, è vero /ɛv.ˈve.ro/, tre cani /trek.ˈka.ni/). The pronunciation dictionaries record word by word which words do it: the DOP (Dizionario d'ortografia e di pronunzia) and Canepari's DiPI. Each item is one word of a learner's dictionary of Italian as one part of speech, with its transcription and its first definition. Say for each whether, in the standard pronunciation those dictionaries record, the word makes the next word's first consonant double.

Answer for the word in the meaning and part of speech given: the preposition a does and so does the verb form è; the article la does not, the note la does; the preposition di does not, the noun dì does. The unstressed pronouns before a verb (mi, ti, si, ci, vi, lo, la, li, le, ne) and the articles do not. Answer from what those dictionaries record for the standard language, not from the speech of one region. A program writes true into the dictionary, so say true only where you are sure, and false otherwise.

Return JSON only: {"items": [{"n": 1, "double": true}]}""",
    "reformed": """You read entries of a learner's dictionary of French. Each item is one word that its entry writes in two or more ways. The spelling rectifications of 1990 (les rectifications orthographiques de 1990, Journal officiel of 6 December 1990) introduced a new spelling for some two thousand words, which stands beside the traditional one, both being correct today: évènement beside événement, ognon beside oignon, cout beside coût, nénufar beside nénuphar, weekend beside week-end, portemonnaie beside porte-monnaie, aigüe beside aiguë, il cèdera beside il cédera, chariotter and charriot beside charioter and chariot, the plural des après-midis beside des après-midi.

For each item, name the spellings in its list that are the ones the 1990 rectifications introduced. Most pairs of spellings are not of this kind and get an empty list: clé and clef, cuiller and cuillère, bistro and bistrot, yaourt and yogourt, a spelling used in Quebec or Belgium, an elided form (que and qu'), a word written with or without a capital, an old spelling no longer in use. A program marks what you name as the reformed spelling in the dictionary, so name a spelling only when you are sure it is the rectified one and the other is the traditional one; when in doubt, give an empty list.

Return JSON only: {"items": [{"n": 1, "reformed": ["évènement"]}]}""",
    "el": """You read entries of a learner's dictionary of Spanish. Each item is one feminine noun whose first syllable is a stressed a (written a or ha), with its transcription, its first definition and the note its entry has (a note is in English or in Spanish). A feminine noun of this kind takes el and un directly before it in the singular (el agua, un hacha, el águila, el área, el alma), and a few take la and una all the same: the names of letters (la a, la hache, la alfa), a shortening or initialism that keeps the article of its full word (la app), a noun that names a woman beside a masculine of the same form (la árabe), a name of a woman or a company, and an expression of several words whose first word is an adjective (la alta costura, la alta mar: alta is an adjective there, while the noun alta, a discharge, takes el).

For each item give "article": the article that stands directly before the noun in the singular, as the Diccionario panhispánico de dudas and the Nueva gramática have it: "el", "la", or "none" when neither can be said of this word: it has no singular (las arras, las aguas termales), it is a name that takes no article, usage is divided, or you are not sure. A program writes your answer into the dictionary as a fact, so give "el" or "la" only where you are sure.

"note_rest": what is left of the note once the dictionary itself says, beside the word, "takes el and un in the singular" (for "el") or "takes la, not el" (for "la"): the note's own words, as they stand, with nothing reworded and nothing added; an empty string when the note says only that, its reason (the stressed a) and examples of it (el agua fría, las aguas); the whole note unchanged when you give "none", when any other fact would be lost, or when you are not sure; null when the word has no note. Words that say something else stay ("la haz is also found", "usually un, sometimes una").

Return JSON only: {"items": [{"n": 1, "article": "el", "note_rest": ""}]}""",
}

_FORM = {"type": "object", "additionalProperties": False, "required": ["i", "before", "placement", "rest"], "properties": {
    "i": {"type": "integer"}, "before": {"type": "array", "items": {"type": "string", "enum": list(BEFORE)}},
    "placement": {"type": ["string", "null"], "enum": ["Pre", None]}, "rest": {"type": "string"}}}
_ITEM = {
    "forms": {"type": "object", "additionalProperties": False, "required": ["n", "forms", "note_rest"], "properties": {
        "n": {"type": "integer"}, "forms": {"type": "array", "items": _FORM}, "note_rest": {"type": ["string", "null"]}}},
    "double": {"type": "object", "additionalProperties": False, "required": ["n", "double"], "properties": {
        "n": {"type": "integer"}, "double": {"type": "boolean"}}},
    "reformed": {"type": "object", "additionalProperties": False, "required": ["n", "reformed"], "properties": {
        "n": {"type": "integer"}, "reformed": {"type": "array", "items": {"type": "string"}}}},
    "el": {"type": "object", "additionalProperties": False, "required": ["n", "article", "note_rest"], "properties": {
        "n": {"type": "integer"}, "article": {"type": "string", "enum": ["el", "la", "none"]}, "note_rest": {"type": ["string", "null"]}}},
}
ANSWER = {kind: {"type": "object", "additionalProperties": False, "required": ["items"], "properties": {"items": {"type": "array", "items": item}}}
          for kind, item in _ITEM.items()}


def _cell(form):
    return tuple(sorted((form.get("features") or {}).items()))


def _one_syllable_in_a_vowel(lexeme):
    body = (_ipa(lexeme) or "").strip("/").replace("ˈ", "").replace("ˌ", "")
    return bool(body) and "." not in body and " " not in body and re.search(r"[aeiouɛɔ]ː?$", body) is not None


def _ipa(lexeme):
    return next((p.get("ipa") for p in lexeme.get("pronunciations") or [] if isinstance(p, dict) and p.get("ipa")), None)


def _stressed_a(lexeme):
    """Whether the word's first syllable is a stressed a, by its transcription: /ˈa.ɡwa/, /ˈa/, and not /a.ˈmi.ɣa/."""
    body = (_ipa(lexeme) or "").strip("/[]")
    return body.startswith("ˈa") or (body.startswith("a") and not re.search(r"[ˈ. ]", body))


def candidate(kind, lang, lexeme):
    """What a model is shown of one lexeme, or None when the lexeme is not of the kind."""
    if not isinstance(lexeme, dict):
        return None
    grammar = lexeme.get("grammar") or {}
    shown = {"word": lexeme.get("lemma"), "pos": lexeme.get("pos")}
    if kind == "forms":
        forms = [f for f in lexeme.get("forms") or [] if isinstance(f, dict)]
        if lexeme.get("pos") not in CHOSEN or not forms or len(forms) != len(lexeme.get("forms") or []):
            return None
        if any("Before" in (f.get("features") or {}) or "Placement" in (f.get("features") or {}) for f in forms):
            return None
        cells = Counter(_cell(f) for f in forms)
        # a note on a form, two forms for one place, or a masculine singular beside the headword, which is one itself
        if not (any(f.get("note") for f in forms) or any(n > 1 for n in cells.values())
                or any(f.get("features") and set(f["features"].items()) <= {("Gender", "Masc"), ("Number", "Sing")} for f in forms)):
            return None
        return {**shown, "note": grammar.get("note"),
                "forms": [{"i": i, "form": f.get("form"), "features": f.get("features") or {}, "note": f.get("note")} for i, f in enumerate(forms)]}
    if kind == "double":
        if "next_start" in grammar or lexeme.get("kind") == "multiword":
            return None
        if not (_one_syllable_in_a_vowel(lexeme) or lexeme.get("lemma") in LONGER):
            return None
        senses = [s for s in lexeme.get("senses") or [] if isinstance(s, dict)]
        return {**shown, "ipa": _ipa(lexeme), "definition": senses[0].get("definition") if senses else None}
    if kind == "el":
        if lexeme.get("pos") not in ("NOUN", "PROPN") or grammar.get("gender") != "Fem" or "initial" in grammar or not _stressed_a(lexeme):
            return None
        senses = [s for s in lexeme.get("senses") or [] if isinstance(s, dict)]
        return {**shown, "ipa": _ipa(lexeme), "definition": senses[0].get("definition") if senses else None, "note": grammar.get("note")}
    spellings = [s for s in lexeme.get("spellings") or [] if isinstance(s, dict)]
    if len(spellings) < 2 or any(s.get("reformed") for s in spellings):
        return None
    return {**shown, "spellings": [{k: v for k, v in s.items() if k in ("text", "varieties", "pre_reform")} for s in spellings]}


def collect(kind):
    """Write the batches of one kind: every lexeme of the kind, with where it stands."""
    folder = WORK / kind / "batches"
    folder.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    for lang in LANGS[kind]:
        items = []
        for headword, (entry, meta) in sorted(ingest_v4.load_raw(lang).items()):
            for li, lexeme in enumerate(entry.get("lexemes") or []):
                shown = candidate(kind, lang, lexeme)
                if shown:
                    items.append({"place": [meta["writer"], headword, li], "shown": shown})
        for start in range(0, len(items), BATCH[kind]):
            (folder / f"{lang}-{start // BATCH[kind]:04d}.json").write_text(
                json.dumps({"lang": lang, "items": items[start:start + BATCH[kind]]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        counts[lang] = len(items)
    return counts


def question(batch):
    lines = [f"The words are {LANG_NAME.get(batch['lang'], batch['lang'])}:", ""]
    for n, item in enumerate(batch["items"], 1):
        lines.append(json.dumps({"n": n, **item["shown"]}, ensure_ascii=False))
    return "\n".join(lines)


def ask_claude(kind, batch, model, effort):
    """(answer, usage) from the Claude plan, waiting out a plan's limit."""
    cmd = ["claude", "-p", question(batch), "--model", model, "--effort", effort, "--tools", "", "--system-prompt", SYSTEM[kind],
           "--json-schema", json.dumps(ANSWER[kind]), "--output-format", "json", "--no-session-persistence", "--strict-mcp-config",
           "--mcp-config", "{\"mcpServers\": {}}"]
    note_pass.EMPTY.mkdir(parents=True, exist_ok=True)
    for attempt in range(40):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=900, cwd=note_pass.EMPTY)
            res = json.loads(r.stdout)
        except (subprocess.TimeoutExpired, json.JSONDecodeError) as e:
            res = {"is_error": True, "result": f"{type(e).__name__}"}
        if not res.get("is_error"):
            answer = res.get("structured_output")
            if answer is None:
                try:
                    answer = json.loads((res.get("result") or "").strip().strip("`").removeprefix("json"))
                except json.JSONDecodeError:
                    answer = None
            if answer is not None:
                return answer, {"cost_usd": res.get("total_cost_usd")}
        limited = re.search(r"limit|usage|quota", str(res.get("result") or ""), re.I)
        print(f"  {'limit' if limited else 'error'}: {str(res.get('result'))[:100]!r}; waiting", flush=True)
        time.sleep(600 if limited else 30)
    raise RuntimeError("no answer")


def ask_codex(kind, batch, model, effort):
    """(answer, usage) from the Codex plan: the same question, to a model that sees no answer."""
    cmd = [note_pass.CODEX, "exec", "-m", model, "--skip-git-repo-check", "--ephemeral", "--json", "--sandbox", "read-only", "-c", "mcp_servers={}",
           "-c", f"model_reasoning_effort={effort}", "--output-schema", str(WORK / kind / "answer.schema.json"), "-"]
    note_pass.EMPTY.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(cmd, input=SYSTEM[kind] + "\n\nDo not search the web: answer from what you know.\n\n" + question(batch), capture_output=True,
                       text=True, timeout=1500, cwd=note_pass.EMPTY)
    last = None
    for line in r.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = event.get("item") or {}
        if item.get("type") == "agent_message":
            last = item.get("text")
    if last is None:
        raise RuntimeError("no answer: " + " ".join((r.stdout or r.stderr or "")[-300:].split()))
    return json.loads(last), {}


def run(kind, which, model, effort, workers, ask=ask_claude):
    """Ask every batch of the kind that has no answer of this model yet. The answers are files, so a run can be stopped."""
    (WORK / kind / which).mkdir(parents=True, exist_ok=True)

    def one(name):
        target = WORK / kind / which / name
        if target.exists():
            return 0
        batch = json.loads((WORK / kind / "batches" / name).read_text(encoding="utf-8"))
        try:
            answer, usage = ask(kind, batch, model, effort)
        except Exception as e:  # one batch that fails does not end the run
            print(f"  {name}: {type(e).__name__}: {str(e)[:120]}", flush=True)
            return 0
        target.write_text(json.dumps({"answer": answer, "usage": usage, "model": model}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"  {which} {name}: ${usage.get('cost_usd') or 0:.3f}", flush=True)
        return usage.get("cost_usd") or 0

    names = sorted(p.name for p in (WORK / kind / "batches").glob("*.json"))
    with ThreadPoolExecutor(workers) as pool:
        return len(names), sum(pool.map(one, names))


def read(kind, lang, shown, said):
    """One answer as the values it gives, or None when it says what cannot be.

    forms: ({form index: (Before as written, Placement or None, what is left of the form's note)}, what is left of
    the word's note); double: True or False; reformed: the set of spellings named; el: (the value of initial or None,
    what is left of the word's note)."""
    if kind == "double":
        return said.get("double") is True
    if kind == "reformed":
        texts, named = [s.get("text") for s in shown["spellings"]], said.get("reformed") or []
        if any(text not in texts for text in named) or len(set(named)) >= len(texts):
            return None
        if any(s.get("pre_reform") for s in shown["spellings"] if s.get("text") in named):
            return None
        return frozenset(named)
    if kind == "el":
        note, rest = shown.get("note"), _rest_of(shown.get("note"), said.get("note_rest"))
        if rest and rest != note:
            # "but stays feminine" and "stays feminine" leave the same words: the word that joined them to the rule goes
            start, _, tail = rest.partition(" ")
            rest = tail.strip() if start.lower().strip(",;") in JOINING and tail.strip() else rest
        return ARTICLE.get(said.get("article")), rest
    forms = {}
    for given in said.get("forms") or []:
        i, before, placement = given.get("i"), given.get("before") or [], given.get("placement")
        if not isinstance(i, int) or not 0 <= i < len(shown["forms"]) or i in forms:
            return None
        if any(value not in BEFORE for value in before) or ("Impure" in before and lang != "it") or placement not in ("Pre", None):
            return None
        if before and placement:
            return None
        note, rest = shown["forms"][i].get("note") or "", (given.get("rest") or "").strip()
        if rest and not note_pass.own_words(rest, note):
            return None
        if not before and not placement:
            continue  # nothing given: the form stays as it is, note and all
        forms[i] = (",".join(value for value in BEFORE if value in before) or None, placement, rest.rstrip(".").strip() if rest != note else note)
    note_rest = _rest_of(shown.get("note"), said.get("note_rest"))
    return None if note_rest is False else (forms, note_rest)


def _rest_of(note, rest):
    """What an answer leaves of the word's note: the note itself when it leaves all of it or there is none, and False
    when it puts in words the writer did not write."""
    if rest is None or not note:
        return note
    if rest.strip() and not note_pass.own_words(rest, note):
        return False
    return rest.strip() if rest.strip() == note.strip() else rest.strip().rstrip(".").strip()


def answers(kind, which, work=None):
    """{(batch name, n): (language, item, the reading or None)} for every answered item."""
    got, work = {}, work or WORK
    for path in sorted((work / kind / which).glob("*.json")):
        batch = json.loads((work / kind / "batches" / path.name).read_text(encoding="utf-8"))
        said = {i.get("n"): i for i in json.loads(path.read_text(encoding="utf-8"))["answer"].get("items", [])}
        for n, item in enumerate(batch["items"], 1):
            if n not in said and kind == "forms":
                said[n] = {"forms": [], "note_rest": None}  # asked to list only what it gives something to
            if n in said:
                got[path.name, n] = (batch["lang"], item, read(kind, batch["lang"], item["shown"], said[n]))
    return got


def _stands_alone(rest, note=""):
    """Whether what is left of a note is a note: not half a sentence, and not the example that followed a colon."""
    if not rest:
        return True
    return rest.split(" ", 1)[0].lower() not in JOINING and not (":" in note and note.split(":", 1)[1].strip().rstrip(".") == rest)


def mend(kind, lang, lexeme, shown, first, second, counts):
    """Write into one lexeme what both models gave. The number of values written."""
    grammar = lexeme.get("grammar") or {}
    if kind == "double":
        if not (first and second):
            counts["said by one model only" if first or second else "does not double"] += 1
            return 0
        if lang != "it" or "next_start" in grammar:
            return 0
        lexeme["grammar"] = {**grammar, "next_start": "Double"}
        counts["  next_start Double"] += 1
        return 1
    if kind == "reformed":
        if first is None or second is None:
            counts["an answer the spellings do not allow"] += 1
            return 0
        if first != second:
            counts["the two name different spellings"] += 1
            return 0
        if not first:
            counts["no reformed spelling"] += 1
            return 0
        for spelling in lexeme.get("spellings") or []:
            if isinstance(spelling, dict) and spelling.get("text") in first:
                spelling["reformed"] = True
                counts["  reformed"] += 1
        return len(first)
    if kind == "el":
        (initial, rest), (initial2, rest2) = first, second
        if initial != initial2:
            counts["the two name different articles"] += 1
            return 0
        if not initial:
            counts["neither article can be said"] += 1
            return 0
        if lang != "es" or "initial" in grammar or grammar.get("gender") != "Fem":
            return 0
        note = grammar.get("note")
        lexeme["grammar"] = grammar = {**grammar, "initial": initial}
        counts[f"  initial {initial}"] += 1
        if note and rest is not False and rest == rest2 and rest != note and _stands_alone(rest or "", note):
            if rest:
                grammar["note"] = rest
            else:
                grammar.pop("note")
            counts["  notes the key now says" if not rest else "  notes shortened"] += 1
        elif note:
            counts["  notes kept whole"] += 1
        return 1
    if first is None or second is None:
        counts["an answer the forms do not allow"] += 1
        return 0
    (forms1, note1), (forms2, note2) = first, second
    written, every = 0, True
    for i in sorted(set(forms1) | set(forms2)):
        a, b = forms1.get(i), forms2.get(i)
        if a is None or b is None or a[:2] != b[:2]:
            counts["forms the two read differently"] += 1
            every = False
            continue
        form = lexeme["forms"][i]
        if lexeme.get("pos") not in CHOSEN or "Before" in (form.get("features") or {}) or "Placement" in (form.get("features") or {}):
            counts["refused: the form cannot take it"] += 1
            every = False
            continue
        before, placement, rest = a
        form["features"] = {**(form.get("features") or {}), **({"Before": before} if before else {}), **({"Placement": placement} if placement else {})}
        counts[f"  Before={before}" if before else f"  Placement={placement}"] += 1
        if form.get("note"):
            if a[2] == b[2] and _stands_alone(rest, form["note"]):
                if rest:
                    form["note"] = rest
                else:
                    form.pop("note")
                    counts["  form notes the features now say"] += 1
            else:
                counts["  form notes kept whole: the two leave different words"] += 1
        written += 1
    note = grammar.get("note")
    if written and every and note and note1 == note2 and note1 != note and _stands_alone(note1 or "", note):
        if note1:
            lexeme["grammar"] = {**grammar, "note": note1}
        else:
            lexeme["grammar"] = {k: v for k, v in grammar.items() if k != "note"}
            if not lexeme["grammar"]:
                lexeme.pop("grammar")
        counts["  word notes shortened or gone"] += 1
    return written


def apply(kind, dry_run=False):
    """Write what both models gave into the written files. Says what was done."""
    first, second = answers(kind, "first"), answers(kind, "second")
    counts, files, wrote = Counter(), {}, Counter()
    for at, (lang, item, got) in first.items():
        if at not in second:
            counts["not read by the second model"] += 1
            continue
        writer, headword, li = item["place"]
        path = OUT / writer / lang / f"{headword}.json"
        if path not in files:
            files[path] = (lang, json.loads(path.read_text(encoding="utf-8")))
        entry = files[path][1]
        try:
            lexeme = entry["lexemes"][li]
        except (KeyError, IndexError, TypeError):
            lexeme = None
        if candidate(kind, lang, lexeme) != item["shown"]:
            counts["not as it was when asked"] += 1
            continue
        wrote[path] += mend(kind, lang, lexeme, item["shown"], got, second[at][2], counts)
    changed = 0
    for path, (lang, entry) in files.items():
        text = in_place.text_of(entry)
        before = path.read_text(encoding="utf-8")
        if text == before:
            continue
        old = json.loads(before)
        try:
            stands = in_place.shaped(lang, entry)[0] == entry or in_place.shaped(lang, old)[0] != old
        except Exception:
            stands = False
        if not stands or (not note_pass.healthy(lang, path, entry) and note_pass.healthy(lang, path, old)):
            counts["left as it was: a rule or the dictionary's check would not take the entry"] += wrote[path]
            continue
        changed += 1
        counts["values written"] += wrote[path]
        if not dry_run:
            path.write_text(text, encoding="utf-8")
    counts["files changed" if not dry_run else "files that would change"] = changed
    return counts


def said(kind, got):
    """A reading as {what it is said of: the value}: of the word (""), of one spelling, of one form by its place."""
    if got is None:
        return None
    if kind == "double":
        return {"": "Double"} if got else {}
    if kind == "el":
        return {"": got[0]} if got[0] else {}
    if kind == "reformed":
        return {text: True for text in got}
    return {i: (before, placement) for i, (before, placement, _) in got[0].items()}


def stands(kind, lexeme, shown):
    """What the entry says today, as said() gives a reading; None when the lexeme is not the one that was shown."""
    if not isinstance(lexeme, dict) or lexeme.get("lemma") != shown["word"] or lexeme.get("pos") != shown["pos"]:
        return None
    grammar = lexeme.get("grammar") or {}
    if kind == "double":
        return {"": "Double"} if grammar.get("next_start") == "Double" else {}
    if kind == "el":
        return {"": grammar["initial"]} if grammar.get("initial") else {}
    if kind == "reformed":
        return {s.get("text"): True for s in lexeme.get("spellings") or [] if isinstance(s, dict) and s.get("reformed")}
    forms = lexeme.get("forms") or []
    if [f.get("form") if isinstance(f, dict) else None for f in forms] != [f["form"] for f in shown["forms"]]:
        return None
    return {i: (f["features"].get("Before"), f["features"].get("Placement")) for i, f in enumerate(forms)
            if "Before" in (f.get("features") or {}) or "Placement" in (f.get("features") or {})}


def compare(kind, also=()):
    """What the third model says beside what the entries say today. The counts, and every difference."""
    third, counts, differs, entries = answers(kind, "third"), Counter(), [], {}
    two = {}  # the place of a lexeme: what each of the first two said of it, in any of the work folders
    for work in (WORK, *also):
        for which in ("first", "second"):
            for _, item, got in answers(kind, which, work).values():
                if got is not None:
                    two.setdefault(tuple(item["place"]), {}).setdefault(which, {}).update(said(kind, got))
    for lang, item, got in third.values():
        writer, headword, li = item["place"]
        path = OUT / writer / lang / f"{headword}.json"
        if path not in entries:
            entries[path] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        lexemes = entries[path].get("lexemes") or []
        now, gives = stands(kind, lexemes[li] if li < len(lexemes) else None, item["shown"]), said(kind, got)
        if now is None or gives is None:
            counts["not the lexeme that was shown" if now is None else "an answer of the third that cannot be"] += 1
            continue
        for unit in sorted(set(now) | set(gives), key=str):
            before = two.get(tuple(item["place"]), {})
            others = [before.get(which, {}).get(unit) for which in ("first", "second")]
            if now.get(unit) == gives.get(unit):
                counts["in the entry, and the third says the same"] += 1
                continue
            if unit in now:
                what = "in the entry, and the third says another value" if unit in gives else "in the entry, and the third does not say it"
            else:
                what = "not in the entry: the third says it, and so did one of the two" if gives[unit] in others else "not in the entry: only the third says it"
            counts[what] += 1
            differs.append({"what": what, "lang": lang, "place": item["place"], "word": item["shown"]["word"], "pos": item["shown"]["pos"],
                            "of": item["shown"]["forms"][unit]["form"] if kind == "forms" else unit, "entry": now.get(unit), "third": gives.get(unit),
                            "first": others[0], "second": others[1]})
        if not set(now) | set(gives):
            counts["nothing in the entry, and the third says nothing"] += 1
    (WORK / kind / "third-differs.json").write_text(json.dumps(differs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return counts


def settle(kind, dry_run=False):
    """Write what the sources settled where the third model and the entries differ: settled.json in the work folder, a
    list of {"place": [writer, headword, lexeme], "word", "of": "" or one spelling, "value": the value or null to take
    it out, "why": the source}. With "add": true a spelling the entry does not write yet is added to it (the 1990
    spelling of a word whose entry has the traditional one only). The same care as apply: the dictionary's own check
    must still take the entry."""
    counts, files = Counter(), {}
    for one in json.loads((WORK / kind / "settled.json").read_text(encoding="utf-8")):
        writer, headword, li = one["place"]
        lang = LANGS[kind][0]
        path = OUT / writer / lang / f"{headword}.json"
        if path not in files:
            files[path] = (lang, json.loads(path.read_text(encoding="utf-8")), [])
        lexemes = files[path][1].get("lexemes") or []
        lexeme = lexemes[li] if li < len(lexemes) else None
        if not isinstance(lexeme, dict) or lexeme.get("lemma") != one["word"]:
            counts["not the lexeme that was shown"] += 1
            continue
        if kind == "double":
            grammar = {k: v for k, v in (lexeme.get("grammar") or {}).items() if k != "next_start"}
            lexeme["grammar"] = {**grammar, **({"next_start": one["value"]} if one["value"] else {})}
        elif kind == "reformed":
            spelling = next((x for x in lexeme.get("spellings") or [] if isinstance(x, dict) and x.get("text") == one["of"]), None)
            if spelling is None and one.get("add") and one["value"]:
                # the entry writes the word one way only: the traditional spelling stands first, as where an entry has two
                spelling = {"text": one["of"]}
                spellings = [*(lexeme.get("spellings") or [{"text": lexeme["lemma"]}]), spelling]
                if "spellings" in lexeme:
                    lexeme["spellings"] = spellings
                else:
                    rest = list(lexeme.items())
                    at = next((i + 1 for i, (k, _) in enumerate(rest) if k == "kind"), len(rest))
                    lexemes[li] = lexeme = dict(rest[:at] + [("spellings", spellings)] + rest[at:])
            if spelling is None or (one["value"] and spelling.get("pre_reform")):
                counts["no such spelling, or one from before a reform"] += 1
                continue
            spelling.pop("reformed", None)
            if one["value"]:
                spelling["reformed"] = True
        else:
            raise SystemExit("settle is for double and reformed")
        files[path][2].append("written" if one["value"] else "taken out")
    for path, (lang, entry, done) in files.items():
        text, before = in_place.text_of(entry), path.read_text(encoding="utf-8")
        if text == before:
            counts["as the entry already had it"] += len(done)
            continue
        if not note_pass.healthy(lang, path, entry) and note_pass.healthy(lang, path, json.loads(before)):
            counts["left as it was: the dictionary's check would not take the entry"] += len(done)
            continue
        counts.update(done)
        counts["files changed" if not dry_run else "files that would change"] += 1
        if not dry_run:
            path.write_text(text, encoding="utf-8")
    return counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=sorted(LANGS))
    ap.add_argument("step", choices=["collect", "ask", "check", "apply", "third", "compare", "settle"])
    ap.add_argument("--model")
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--also", action="append", default=[], help="another work folder whose first and second answers count")
    a = ap.parse_args()
    if a.step == "collect":
        for lang, n in sorted(collect(a.kind).items()):
            print(f"{lang}: {n}")
    elif a.step in ("ask", "check"):
        which, model = ("first", a.model or "opus") if a.step == "ask" else ("second", a.model or "sonnet")
        n, cost = run(a.kind, which, model, a.effort, a.workers)
        print(f"{which}: {n} batches, ${cost:.2f} of plan usage as the CLI counts it")
        if a.step == "check":
            first, second = answers(a.kind, "first"), answers(a.kind, "second")
            for what, n in Counter("not read" if at not in second else "the same" if second[at][2] == got else "different"
                                   for at, (_, _, got) in first.items()).most_common():
                print(f"{what}: {n}")
    elif a.step == "third":
        (WORK / a.kind / "answer.schema.json").write_text(json.dumps(ANSWER[a.kind]), encoding="utf-8")
        n, _ = run(a.kind, "third", a.model or current("astra"), a.effort, a.workers, ask=ask_codex)
        print(f"third: {len(list((WORK / a.kind / 'third').glob('*.json')))} of {n} batches answered")
    elif a.step == "settle":
        for what, n in sorted(settle(a.kind, dry_run=a.dry_run).items()):
            print(f"{what}: {n}")
    elif a.step == "compare":
        for what, n in sorted(compare(a.kind, [Path(p) for p in a.also]).items()):
            print(f"{what}: {n}")
    else:
        for what, n in apply(a.kind, dry_run=a.dry_run).items():
            print(f"{what}: {n}")
