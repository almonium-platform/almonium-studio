"""One pass of a model over the clauses of grammar notes that no rule reads, written into the entries.

note_forms.py, note_fields.py and note_links.py read a clause only when it is one of their shapes and says nothing
else. What is left says the same things in other words, or says them beside something else ("usually plural, even
for one bar"; "gu > g before a and o"; "town name, used without an article"). A model is shown each such clause
with its word and answers with the keys that say it and with what is left of the clause, and that is written into
the written entry itself: the keys into the grammar the note stands in, the rest back into the note. No table is
kept beside the entries (docs/LEXICON.md, "The fill tables were written into the entries": a new fact needs "a
pass that writes it into the entries that lack it").

  collect   every clause the rules leave that a key could say (a word of TRIGGERS in it), with its word, into
            batches under the work folder
  ask       each batch to a model on the Claude plan (claude -p, no tools), the answers kept beside the batches
  check     a sample of the same batches to a second model that does not see the first one's answers (codex), and
            how often the two agree
  apply     the answers into the written files: a field is put only where the guards allow it (the key fits
            the part of speech and the language, the grammar does not say otherwise, the schema allows the
            result), the rest must be the clause's own words, and an item with one refused field changes nothing.
            Where what is left would not be understood alone, the clause stays whole beside its field

Nothing here is read by ingest: after apply the work folder can be deleted.

Usage (from the studio repository root; ask and check are paid, on a plan):
  note_pass.py collect [--langs en,de,fr,es,it,pt] [--without-trigger]   (LEXICON_NOTE_PASS_DIR names the work folder)
  note_pass.py ask [--model opus] [--effort medium] [--workers 6] [--limit N]
  note_pass.py check [--batches 12]      (0: every batch)
  note_pass.py apply [--dry-run] [--agreed-only]
"""
import argparse, copy, json, os, re, subprocess, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jsonschema  # noqa: E402
import ingest_v4  # noqa: E402
import note_fields  # noqa: E402
import note_forms  # noqa: E402
import note_links  # noqa: E402
import repair_v4  # noqa: E402
import told_twice  # noqa: E402
from prompting import HERE, LANG_NAME  # noqa: E402

OUT = ingest_v4.OUT
WORK = Path(os.environ.get("LEXICON_NOTE_PASS_DIR", Path.home() / ".cache/almonium-note-pass"))
EMPTY = Path(os.environ.get("LEXICON_WRITER_EMPTY_DIR", "/tmp/claude-1000/lexicon-writer-empty"))
CODEX = os.environ.get("CODEX_BINARY", str(Path.home() / ".nvm/versions/node/v24.22.3/bin/codex"))
VALID = jsonschema.Draft202012Validator(json.loads((HERE / "entry.schema.v4.json").read_text(encoding="utf-8")))
BATCH = 40
NOUNS, VERBS, MODIFIERS = ("NOUN", "PROPN"), ("VERB", "AUX"), ("ADJ", "ADV", "NUM", "DET")
# which parts of speech a key is said of, and in which languages; None is any
FITS = {"number": (NOUNS, None), "countability": (("NOUN",), None), "article": (NOUNS, None), "agreement": (NOUNS + ("PRON",), None),
        "position": (("ADJ", "NOUN", "PROPN", "ADV"), None), "placement": (MODIFIERS + NOUNS, note_fields.SIDES), "used_in": (None, None),
        "comparable": (("ADJ", "ADV"), None), "reflexive": (VERBS, None), "gender_also": (NOUNS, None), "loan": (None, None),
        "trademark": (None, None), "italics": (None, None), "sentence_place": (None, None), "parenthetical": (None, None),
        "copula": (("ADJ", "ADV"), ("es", "pt")), "respelling": (note_fields.INFLECTS, None)}
VALUES = {"number": ("Sing", "Plur"), "countability": ("Count", "Mass", "Both"), "article": ("Def", "Ind", "No"),
          "agreement": ("Sing", "Plur", "Both"), "position": ("Attr", "Pred"), "placement": ("Pre", "Post"),
          "trademark": ("Yes", "Orig"), "copula": ("ser", "estar"), "loan": tuple(sorted(set(note_fields.LANGUAGES.values())))}
FLAGS = {"comparable": False, "reflexive": True, "italics": True, "parenthetical": True}
LISTS = {"gender_also": ("Masc", "Fem", "Neut"), "sentence_place": ("Start", "End")}
FEATURES = {"Voice": ("Pass",), "Polarity": ("Neg",), "Mood": ("Int", "Imp"), "Person": ("3",), "VerbForm": ("Part", "Inf"), "Aspect": ("Prog",)}
UNLEVELLED = ("gender_also", "loan", "trademark", "respelling")
LEVELS = {"plain": None, "mainly": "mainly", "often": "often", "sometimes": "sometimes"}
# a clause without one of these says nothing a key here could hold, and is not asked about
TRIGGERS = re.compile(
    r"plural|singular|countable|uncountable|mass noun|article|\bwith(?:out)? (?:the|an?)\b|singular verb|plural verb|"
    r"(?:before|after) (?:a|the|its|another) noun|attributive|predicative|after (?:the verb )?(?:to )?(?:be|ser|estar|être|sein|essere)\b|"
    r"passive|negative|negat|question|interrogat|imperative|third person|participle|infinitive|progressive|continuous|"
    r"compar|gradable|reflexiv|pronominal|masculine|feminine|neuter|loan|borrow|anglicism|gallicism|"
    r"\b(?:" + "|".join(note_fields.LANGUAGES) + r") (?:word|term|phrase|expression)|trademark|brand|proprietary|italic|"
    r"(?:start|beginning|end) of|at the (?:start|beginning|end)|sentence-initial|clause-initial|opens (?:a|the)|comma|parenthe|"
    r"\b(?:ser|estar)\b|becomes|changes to|doubles|doubled| > |→|stem change|spelling change|kept before", re.IGNORECASE)

SYSTEM = """You read clauses taken from the grammar notes of entries in a learner's dictionary (of English, German, French, Spanish, Italian or Portuguese; the notes are in English). The entry has keys for some of the things such notes say. For each clause, say which keys say what the clause says, and what is left of the clause that no key says. A program writes your answer into the entry, so a key you give wrongly becomes a wrong fact about the word: when in doubt, give no field.

The keys, the values, and what each says:
- number: Sing or Plur. A noun used in that number ("plural only", "usually in the plural", "normally singular").
- countability: Count, Mass or Both.
- article: Def (used with the definite article), Ind (with the indefinite article), No (without an article). Of a noun or a name.
- agreement: Sing, Plur or Both. The number of the verb a noun takes ("takes a plural verb").
- position: Attr (an adjective used joined to a noun and not after a verb like "be"; also a noun used before another noun like an adjective) or Pred (used only after a verb like "be", not joined to a noun).
- placement: Pre or Post. French, Spanish, Italian and Portuguese only: a modifier that stands before, or after, its noun.
- used_in: the form or the kind of sentence the word is met in, as alternatives joined by commas: Voice=Pass (in the passive), Polarity=Neg (in negative sentences), Mood=Int (in questions), Mood=Imp (as an order), Person=3 (in the third person only), VerbForm=Part (as a participle), VerbForm=Inf (in the infinitive), Aspect=Prog (in the progressive).
- comparable: false. An adjective or adverb that is not compared.
- reflexive: true. A verb used with a reflexive pronoun.
- gender_also: Masc, Fem or Neut (several joined by commas). A second gender the noun is also used with, without a condition.
- loan: the ISO 639 code of the foreign language the word is still felt to belong to ("unadapted English loanword" is en; "anglicism" is en). Never an etymology ("from Latin", "from the name of").
- trademark: Yes (it is a trademark or brand name) or Orig (it began as one).
- italics: true. Printed in italics.
- sentence_place: Start, End, or Start,End. Where in its sentence or clause the word stands.
- parenthetical: true. Set off by commas from the rest of its sentence.
- copula: ser or estar. Spanish and Portuguese only: the verb "be" the adjective stands after.

Each field has a level: plain when the clause says it with no hedge or with "always" or "only"; mainly for "usually", "mostly", "normally", "generally", "almost always", "chiefly"; often for "often", "frequently", "commonly"; sometimes for "also", "sometimes", "occasionally", "can be". gender_also, loan and trademark are always plain.

A change of spelling in the word's forms goes in "respelling", not in "fields": "change" (the letters of the headword), "to" (what they become), "before" (the letters an ending begins with that bring it about, [] if not said), "when" ("silent" before an ending that is not sounded, "stressed" where the stress falls on that syllable, "" otherwise), "optional" (true when both spellings are right), "examples" (the forms the clause shows, [] if none). "c becomes qu before e: toqué"; "gu > g before a and o"; "stem change e > ie in stressed syllables"; "doubles the final p: stopped, stopping"; "e kept before a and o: nous mangeons" is change g, to ge, before a, o. A change of a vowel's sound or accent that is not a rule of spelling for the whole verb class, an irregular form, and a plural are not respellings.

Rules:
1. Give a field only when the clause says exactly that, of the word as it is used in general (or of the one sense the clause belongs to, which is given). When the clause ties it to some cases only (one meaning among several, a region or variety, a register or kind of text, one construction, one kind of subject or object, a comparison with another word), give no field for that part: "usually plural when it means the people" has no field; "with the in British English" has no field; "often passive in formal writing" has no field.
2. "rarely", "seldom", "never", "not usually", "less often" give no field (except "less often masculine" beside another gender, which is gender_also).
3. There is no key for: a phrase or pattern the word is used in, a preposition, a case, the mood of a following clause, the other forms of the word (a plural, a feminine, a participle), how it is said, what it means or is said of, where or by whom it is used, a synonym or the usual word, a spelling variant or a capital letter. Such a clause has no fields.
4. Say what the clause says even when the entry's grammar (given) says the same already.
5. "rest" is what is left of the clause when the fields are taken out, in the clause's own words, word for word. Examples that only show the word used that way are dropped ("usually plural, the Blueshirts" leaves ""). What is left must be understood by a reader who sees it alone, after the facts: "often in the Ahaggar Mountains" and "town name" are; "even for one bar", "as the Betawi", "of the drug risedronate", "like a name", "or before Apache" lean on the words you took out, and then "rest" is the whole clause, unchanged. "" when nothing is left. When you give no field and no respelling, "rest" is "".
6. Answer every clause, by its number n, in the order given.

Examples:
- handlebar (NOUN), "usually plural, even for one bar" -> number=Plur mainly; rest "usually plural, even for one bar" (what is left leans on "plural")
- Ahaggar (PROPN), "usually with the, often in the Ahaggar Mountains" -> article=Def mainly; rest "often in the Ahaggar Mountains"
- Blueshirt (NOUN), "usually plural, the Blueshirts" -> number=Plur mainly; rest ""
- Neumarkt (PROPN), "town name, used without an article" -> article=No plain; rest "town name"
- lujazo (NOUN, es), "usually in the singular with un" -> number=Sing mainly, article=Ind mainly; rest ""
- andare giù (VERB), "usually negative, in the third person with an indirect object pronoun" -> used_in=Polarity=Neg mainly; rest "in the third person with an indirect object pronoun"
- traurigerweise (ADV), "often at the start" -> sentence_place=Start often; rest ""
- quadruplicare (VERB), "also used pronominally as quadruplicarsi" -> reflexive=true sometimes; rest ""
- conseguir (VERB), "gu > g before a and o" -> respelling change gu, to g, before a, o; rest ""
- knifepoint (NOUN), "usually in the phrase at knifepoint, with no article" -> no fields (the article belongs to the phrase)
- descansar (VERB), "transitive with a body part: descansar la vista" -> no fields
- capoccione (NOUN), "mostly used in central Italy" -> no fields
- ché (SCONJ), "followed by the subjunctive" -> no fields
- duck (NOUN), "also ducks" -> no fields
- eiskalt (ADJ), "mostly used as an adverb with a verb" -> no fields
- luxuriantly (ADV), "mostly of plants or hair" -> no fields"""

KEYS = sorted(FITS.keys() - {"respelling"})
ANSWER = {"type": "object", "additionalProperties": False, "required": ["items"], "properties": {"items": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["n", "fields", "respelling", "rest"], "properties": {
        "n": {"type": "integer"},
        "fields": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["key", "value", "level"], "properties": {
            "key": {"type": "string", "enum": KEYS}, "value": {"type": "string"}, "level": {"type": "string", "enum": sorted(LEVELS)}}}},
        "respelling": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                  "required": ["change", "to", "before", "when", "optional", "examples"], "properties": {
            "change": {"type": "string"}, "to": {"type": "string"}, "before": {"type": "array", "items": {"type": "string"}},
            "when": {"type": "string", "enum": ["", "silent", "stressed"]}, "optional": {"type": "boolean"},
            "examples": {"type": "array", "items": {"type": "string"}}}}},
        "rest": {"type": "string"}}}}}}


def clauses(note):
    return [c.strip() for c in re.split(r"\s*;\s*", note or "") if c.strip()]


def holders(lexeme):
    return [lexeme, *(lexeme.get("senses") or [])]


def left(lang, lexeme, phrases):
    """The clauses the rules leave of each note of a lexeme: one list for the lexeme, then one for each sense."""
    trial = copy.deepcopy(lexeme)
    note_fields.split(trial)
    note_forms.settle(lang, trial)
    note_fields.settle(lang, trial)
    note_links.settle(lang, trial, phrases)
    told_twice.strip(trial)
    return [clauses((holder.get("grammar") or {}).get("note")) for holder in holders(trial)]


def collect(langs, triggered=True):
    """Write the batches: every clause the rules leave, that stands word for word in the written note and has a
    word of TRIGGERS in it; or, for the second round, has none (one in fourteen of those states a key all the same)."""
    (WORK / "batches").mkdir(parents=True, exist_ok=True)
    counts = Counter()
    for lang in langs:
        raw = ingest_v4.load_raw(lang)
        written = note_links.known((headword, entry) for headword, (entry, _) in raw.items())
        items = []
        for headword, (entry, meta) in sorted(raw.items()):
            if not VALID.is_valid(entry):
                continue  # a broken entry is the repair step's
            phrases = note_links.linked(entry, lang, written)
            for li, lexeme in enumerate(entry.get("lexemes") or []):
                for hi, (holder, kept) in enumerate(zip(holders(lexeme), left(lang, lexeme, phrases))):
                    own = clauses((holder.get("grammar") or {}).get("note"))
                    for clause in kept:
                        counts[lang, "left"] += 1
                        if clause not in own:
                            counts[lang, "not the writer's words any more"] += 1
                        elif bool(TRIGGERS.search(clause)) != triggered:
                            counts[lang, "no word a key could say" if triggered else "asked about in the first round"] += 1
                        else:
                            grammar = {k: v for k, v in {**(lexeme.get("grammar") or {}), **((holder.get("grammar") or {}) if hi else {})}.items()
                                       if k not in ("note", "by_variety")}
                            items.append({"writer": meta["writer"], "headword": headword, "lexeme": li, "holder": hi, "lemma": lexeme.get("lemma"),
                                          "pos": lexeme.get("pos"), "grammar": grammar,
                                          "sense": (holder.get("definition") or "")[:160] if hi else None, "clause": clause})
        for start in range(0, len(items), BATCH):
            (WORK / "batches" / f"{lang}-{start // BATCH:04d}.json").write_text(
                json.dumps({"lang": lang, "items": items[start:start + BATCH]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        counts[lang, "asked about"] = len(items)
    return counts


def question(batch):
    lines = [f"The words are {LANG_NAME.get(batch['lang'], batch['lang'])}. The clauses:", ""]
    for n, item in enumerate(batch["items"], 1):
        where = f"of the sense \"{item['sense']}\"" if item["sense"] else "of the word"
        lines.append(json.dumps({"n": n, "word": item["lemma"], "pos": item["pos"], "grammar": item["grammar"], "note": where,
                                 "clause": item["clause"]}, ensure_ascii=False))
    return "\n".join(lines)


def ask_claude(batch, model, effort):
    """(answer, usage) from the Claude plan, waiting out a plan's limit."""
    cmd = ["claude", "-p", question(batch), "--model", model, "--effort", effort, "--tools", "", "--system-prompt", SYSTEM,
           "--json-schema", json.dumps(ANSWER), "--output-format", "json", "--no-session-persistence", "--strict-mcp-config",
           "--mcp-config", "{\"mcpServers\": {}}"]
    EMPTY.mkdir(parents=True, exist_ok=True)
    for attempt in range(40):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=900, cwd=EMPTY)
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
                return answer, {"cost_usd": res.get("total_cost_usd"), "output_tokens": (res.get("usage") or {}).get("output_tokens")}
        limited = re.search(r"limit|usage|quota", str(res.get("result") or ""), re.I)
        print(f"  {'limit' if limited else 'error'}: {str(res.get('result'))[:100]!r}; waiting", flush=True)
        time.sleep(600 if limited else 30)
    raise RuntimeError("no answer")


def ask_codex(batch, model="gpt-6.3-astra", effort="medium"):
    """The same question to the second model, which sees none of the first one's answers."""
    schema = WORK / "answer.schema.json"
    if not schema.exists() or schema.read_text(encoding="utf-8") != json.dumps(ANSWER):
        schema.write_text(json.dumps(ANSWER), encoding="utf-8")  # once: a call must not read it half written by another
    EMPTY.mkdir(parents=True, exist_ok=True)
    cmd = [CODEX, "exec", "-m", model, "--skip-git-repo-check", "--ephemeral", "--json", "--sandbox", "read-only", "-c", "mcp_servers={}",
           "-c", f"model_reasoning_effort={effort}", "--output-schema", str(schema), "-"]
    r = subprocess.run(cmd, input=SYSTEM + "\n\nDo not search the web: answer from the clauses.\n\n" + question(batch), capture_output=True, text=True,
                       timeout=1500, cwd=EMPTY)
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


def run(kind, ask, names, workers):
    """Ask every named batch that has no answer of this kind yet. The answers are files, so a run can be stopped."""
    (WORK / kind).mkdir(parents=True, exist_ok=True)

    def one(name):
        target = WORK / kind / name
        if target.exists():
            return 0
        batch = json.loads((WORK / "batches" / name).read_text(encoding="utf-8"))
        try:
            answer, usage = ask(batch)
        except Exception as e:  # one batch that fails does not end the run
            print(f"  {name}: {type(e).__name__}: {str(e)[:120]}", flush=True)
            return 0
        target.write_text(json.dumps({"answer": answer, "usage": usage}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"  {kind} {name}: {sum(bool(i.get('fields') or i.get('respelling')) for i in answer.get('items', []))} of "
              f"{len(batch['items'])} with a field, ${usage.get('cost_usd') or 0:.3f}", flush=True)
        return usage.get("cost_usd") or 0

    with ThreadPoolExecutor(workers) as pool:
        return sum(pool.map(one, names))


def read(item, said):
    """What an answer says of one clause, as ([(key, value, level)], rest), the values in the entry's own shape.
    None when the answer is not one the keys allow."""
    fields = []
    for field in said.get("fields") or []:
        key, value, level = field.get("key"), (field.get("value") or "").strip(), LEVELS.get(field.get("level"), "?")
        if level == "?" or (level and key in UNLEVELLED):
            return None
        if key in VALUES:
            if value not in VALUES[key]:
                return None
        elif key in FLAGS:
            if value.lower() != str(FLAGS[key]).lower():
                return None
            value = FLAGS[key]
        elif key in LISTS:
            value = [v.strip() for v in value.split(",") if v.strip()]
            if not value or any(v not in LISTS[key] for v in value) or len(set(value)) != len(value):
                return None
            value = sorted(value, key=LISTS[key].index)
        elif key == "used_in":
            pairs = [tuple(p.strip() for p in v.split("=", 1)) for v in value.split(",") if v.strip()]
            if not pairs or any(len(p) != 2 or p[1] not in FEATURES.get(p[0], ()) for p in pairs):
                return None
            value = [{name: v} for name, v in pairs]
        else:
            return None
        fields.append((key, value, level))
    for change in said.get("respelling") or []:
        one = {"change": change.get("change") or "", "to": change.get("to") or ""}
        if change.get("before"):
            one["before"] = [b.strip("-").lower() for b in change["before"] if b.strip("-")]
        if change.get("when"):
            one["when"] = change["when"]
        if change.get("optional"):
            one["optional"] = True
        if change.get("examples"):
            one["examples"] = [e.strip() for e in change["examples"] if e.strip()]
        fields.append(("respelling", one, None))
    return fields, (said.get("rest") or "").strip()


def own_words(rest, clause):
    """Whether what is left is the clause's own words, in their order: nothing is put into a note that the writer did
    not write."""
    words = iter(re.findall(r"[^\W_]+", clause.casefold()))
    return all(word in words for word in re.findall(r"[^\W_]+", rest.casefold()))


def put(lang, lexeme, holder, key, value, level):
    """Put one field where the clause stood. False, and nothing changed, when the key does not fit the word, the grammar
    says otherwise, or the value cannot be so."""
    kinds, languages = FITS[key]
    if (kinds and lexeme.get("pos") not in kinds) or (languages and lang not in languages):
        return False
    if key == "italics" and holder is not lexeme:
        return False  # how a word is printed is said of the word, not of one meaning
    target = lexeme if key == "respelling" else holder
    own = {**(lexeme.get("grammar") or {}), **(holder.get("grammar") or {})}
    if key == "gender_also":
        if own.get("gender") not in LISTS[key] or own["gender"] in value or "gender_also" in own:
            return False
    elif key == "loan" and value == lang:
        return False
    elif key == "reflexive" and (note_fields._is_reflexive(own) or "reflexive" in own):
        told = "reflexive" if "reflexive" in own else "valency"
        stands = next((name for name in note_fields.LEVEL_KEYS if told in (own.get(name) or [])), None)
        return own.get("reflexive") is not False and stands == level  # said already, and as far: the clause goes, nothing is added
    elif key == "respelling":
        lemma = note_forms._plain(lexeme.get("lemma") or "")
        starts = {note_forms._plain(word)[:1] for word in re.findall(note_fields.WORD, lexeme.get("lemma") or "")}
        if "examples" in value and not value.get("optional"):  # a form shown for contrast (ruedo, rodamos) is not an example of the change
            value = {**value, "examples": [e for e in value["examples"] if value["to"].casefold() in e.casefold()]}
        if (not (1 <= len(value["change"]) <= 3 and 1 <= len(value["to"]) <= 3) or value["change"] == value["to"]
                or note_forms._plain(value["change"]) not in lemma or any(not 1 <= len(b) <= 2 for b in value.get("before") or [])
                or value.get("examples") == []
                or any(len(e.split()) > 3 or not any(note_forms._plain(w)[:1] in starts for w in re.findall(note_fields.WORD, re.sub("['’]", " ", e)))
                       for e in value.get("examples") or [])):
            return False
        listed = target.setdefault("grammar", {}).setdefault("respelling", [])
        if not any((each["change"], each["to"]) == (value["change"], value["to"]) for each in listed):
            listed.append(value)
        return True
    return note_fields._set(target.setdefault("grammar", {}), key, value, level)


def mend(lang, entry, item, fields, rest):
    """The entry with one clause read into its fields, or None when it cannot be: the clause is not there any more,
    a field is refused, the rest is not the clause's words, or the schema does not allow the result."""
    if not fields or not own_words(rest, item["clause"]):
        return None
    trial = copy.deepcopy(entry)
    try:
        lexeme = trial["lexemes"][item["lexeme"]]
        holder = holders(lexeme)[item["holder"]]
    except (IndexError, KeyError):
        return None
    grammar = holder.get("grammar") or {}
    kept = clauses(grammar.get("note"))
    if item["clause"] not in kept or lexeme.get("lemma") != item["lemma"]:
        return None
    if not all(put(lang, lexeme, holder, key, value, level) for key, value, level in fields):
        return None
    grammar = holder["grammar"]
    at = kept.index(item["clause"])
    kept[at:at + 1] = [rest] if rest else []
    if kept:
        grammar["note"] = "; ".join(kept)
    else:
        grammar.pop("note", None)
    for each in (holder, lexeme):
        if "grammar" in each and not each["grammar"]:
            del each["grammar"]
    return trial if VALID.is_valid(trial) else None


def same(a, b):
    """Whether two answers say the same of a clause: the same fields, whatever they leave as the rest."""
    norm = lambda fields: sorted(json.dumps(f, ensure_ascii=False, sort_keys=True) for f in fields)
    return a is not None and b is not None and norm(a[0]) == norm(b[0])


def shared(a, b):
    """The fields two answers both give, where they do not say the same of a clause."""
    return [f for f in a[0] if f in b[0]] if a is not None and b is not None else []


def there(entry, item):
    """Whether the clause still stands in the note it was read from."""
    try:
        holder = holders(entry["lexemes"][item["lexeme"]])[item["holder"]]
    except (IndexError, KeyError):
        return False
    return item["clause"] in clauses((holder.get("grammar") or {}).get("note"))


def answers(kind):
    """(batch name, item, what the answer says of it) for every answered clause."""
    for path in sorted((WORK / kind).glob("*.json")):
        batch = json.loads((WORK / "batches" / path.name).read_text(encoding="utf-8"))
        said = {i.get("n"): i for i in json.loads(path.read_text(encoding="utf-8"))["answer"].get("items", [])}
        for n, item in enumerate(batch["items"], 1):
            if n in said:
                yield path.name, n, batch["lang"], item, read(item, said[n])


def healthy(lang, path, entry):
    """Whether the dictionary would still take the entry: what ingest makes of it has no fault the check names."""
    meta_path = path.with_name(path.stem + ".meta.json")
    meta = {**(json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}), "writer": path.parent.parent.name}
    try:
        return not repair_v4.clean_faults(lang, ingest_v4.clean_entry(lang, copy.deepcopy(entry), meta, additions=[]))
    except Exception:
        return False


def apply(dry_run=False, agreed_only=False):
    """Write the first model's answers into the written files. Says what was done, by key. Where the second model
    gives other fields, only those both give are written, and the clause stays whole."""
    second = {(name, n): got for name, n, _, _, got in answers("second")} if (WORK / "second").exists() else {}
    counts, files = Counter(), {}
    for name, n, lang, item, got in answers("first"):
        if got is None:
            counts["an answer the keys do not allow"] += 1
            continue
        fields, rest = got
        if not fields:
            counts["no field"] += 1
            continue
        part = False
        if (name, n) in second and not same(got, second[name, n]):
            fields, rest, part = shared(got, second[name, n]), item["clause"], True  # what both give, beside the clause as it stands
            if not fields:
                counts["the second model reads it otherwise"] += 1
                continue
        if agreed_only and (name, n) not in second:
            counts["not read by the second model"] += 1
            continue
        path = OUT / item["writer"] / lang / f"{item['headword']}.json"
        if path not in files:
            files[path] = (lang, json.loads(path.read_text(encoding="utf-8")), [])
        if not there(files[path][1], item):
            counts["not in the note any more"] += 1
            continue
        if part:
            counts["the two differ: the fields both give, beside the clause as it stands"] += 1
        mended = mend(lang, files[path][1], item, fields, rest)
        if mended is None:
            counts["refused by a guard"] += 1
            continue
        files[path] = (lang, mended, files[path][2] + [fields])
    changed = 0
    for path, (lang, entry, read_in) in files.items():
        text = json.dumps(entry, ensure_ascii=False, indent=1) + "\n"
        before = path.read_text(encoding="utf-8")
        if text == before:
            continue
        if not healthy(lang, path, entry) and healthy(lang, path, json.loads(before)):
            counts["left as it was: the dictionary's check would keep the entry out"] += len(read_in)
            continue
        changed += 1
        counts["clauses read into fields"] += len(read_in)
        for fields in read_in:
            for key, _, _ in fields:
                counts[f"  {key}"] += 1
        if not dry_run:
            path.write_text(text, encoding="utf-8")
    counts["files changed" if not dry_run else "files that would change"] = changed
    return counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["collect", "ask", "check", "apply"])
    ap.add_argument("--langs", default="en,de,fr,es,it,pt")
    ap.add_argument("--model", default="opus")
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0, help="ask: the most batches of this run")
    ap.add_argument("--batches", type=int, default=12, help="check: how many batches the second model reads, spread over the languages; 0 is all")
    ap.add_argument("--without-trigger", action="store_true", help="collect: the clauses with no trigger word (into a folder of their own)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--agreed-only", action="store_true", help="apply: only the clauses the second model read too, and read the same")
    a = ap.parse_args()
    if a.step == "collect":
        for (lang, what), n in sorted(collect(a.langs.split(","), not a.without_trigger).items()):
            print(f"{lang} {what}: {n}")
    elif a.step == "ask":
        names = sorted(p.name for p in (WORK / "batches").glob("*.json"))
        names = [n for n in names if not (WORK / "first" / n).exists()]
        cost = run("first", lambda batch: ask_claude(batch, a.model, a.effort), names[:a.limit] if a.limit else names, a.workers)
        print(f"asked {len(names[:a.limit] if a.limit else names)} batches, ${cost:.2f} of plan usage as the CLI counts it")
    elif a.step == "check":
        names = sorted(p.name for p in (WORK / "first").glob("*.json"))
        step = max(1, len(names) // a.batches) if a.batches else 1
        run("second", ask_codex, names[::step][:a.batches or None], min(a.workers, 4))
        second = {(name, n): got for name, n, _, _, got in answers("second")}
        agree = Counter()
        for name, n, _, item, got in answers("first"):
            if (name, n) in second:
                other = second[name, n]
                has = lambda g: bool(g and g[0])
                agree["both give no field" if not has(got) and not has(other) else "the same fields" if same(got, other)
                      else "only the first gives a field" if has(got) and not has(other)
                      else "only the second gives a field" if has(other) and not has(got) else "different fields"] += 1
        for what, n in agree.most_common():
            print(f"{what}: {n}")
    else:
        for what, n in apply(dry_run=a.dry_run, agreed_only=a.agreed_only).items():
            print(f"{what}: {n}")
