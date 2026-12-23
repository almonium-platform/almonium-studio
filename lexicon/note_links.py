"""A clause of a grammar note that names another entry is read into a relation to that entry, and a phrase a note
names that has no entry yet is listed for the writers: headwords/notephrases-<lang>.json. Rules only, no model call.

Some words live in one phrase: German "Garaus" in "den Garaus machen", English "pale", as a limit, in "beyond the
pale". The writers said so in the note ("used almost only in the phrase den Garaus machen"), where a reader can
read it and cannot tap it. The phrase is a headword of its own, so the fact is a relation:

  "only in the phrase X", "used almost only in X"   {"type": "only_in", "lemma": X, "pos": the phrase's}
  "mostly in the phrase X", "usually in X"          {"type": "mainly_in", ...}
  "conjugated like X"                               {"type": "inflects_like", "lemma": X, "pos": "VERB"}

A relation needs the part of speech of what it points to, and only the phrase's own entry says it. So settle() is
given the phrases that have an entry, with the parts of speech of their lexemes, and reads a clause only when
every phrase it names is one of them and has one part of speech. Until then the note stays as it is, and wanted()
lists the phrase for the writers; when its entry is written, ingest derives the word's entry again (the phrases a
word names are among the things its clean entry is made from) and the note becomes the relation.

A clause is read only when it says that and nothing else:

  the phrase holds the word        every word of the lemma, or of one of its forms, is in the phrase, and the
                                   phrase has more words: "mostly in the plural" names no phrase of the word.
                                   What the clause calls it is not part of it: "in the Latin phrase caveat
                                   emptor", "in the bird name mistle thrush"
  nothing follows but a gloss      "mostly in the phrase im Endeffekt, meaning in the end" loses the gloss, which
                                   the phrase's entry gives; "usually in go bonzo, often as an order" says more
  the model is another verb        "conjugated like fare" under "fare la gavetta" is no link

A relation read from a sense's note names that sense. One the lexeme already has is not added twice.

Usage: note_links.py [--langs en,de,fr,es,it,pt] [--dry]   (from the studio repository root: writes the lists)
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from note_forms import MOSTLY, _plain  # noqa: E402

LIST = "notephrases"
WORD = r"[^\W\d_]+(?:[-'’·][^\W\d_]+)*"
KIND = (r"(?:[^\W\d_]+ )?(?:phrases?|expressions?|idioms?|locutions?|compounds?|names?|terms?|combinations?|"
        r"collocations?|sayings?)")
ONLY = r"(?:(?:almost |nearly |practically )?(?:only|exclusively|solely)|always)"
USED = r"(?:now |today )?(?:used |found |met |survives |occurs |heard )?"
GLOSS = r"(?P<gloss>,? (?:meaning|which means|that is|i\.e\.|literally) [^;]+|,? \((?:meaning )?[^()]+\)|, ['‘“\"][^;]+['’”\"])?"
PHRASE = re.compile(rf"^{USED}(?:(?P<how>{ONLY}|{MOSTLY}) )?{USED}(?:in|as part of|within) (?:the )?(?P<kind>{KIND} )?"
                    rf"(?P<names>[^;:()]+?){GLOSS}$", re.IGNORECASE)
LIKE = re.compile(rf"^(?:conjugated|conjugates|inflected|inflects) (?:exactly |just )?like (?P<model>{WORD})(?: and its compounds)?$",
                  re.IGNORECASE)
QUOTES = "\"'«»“”‘’"
OPEN = set("sb sth sb's one's somebody something jmd. jmdn. jmdm. jmds. etw. etwas qqn qqch alguien algo qcn qcs alguém".split())
# words of a description, not of a phrase: "in fixed phrases such as petit jury", "une kyrielle de + plural noun"
TELLS = set("noun nouns verb verbs adjective adjectives adverb adverbs plural singular participle subjunctive infinitive indicative "
            "clause clauses sentences phrases expressions idioms compounds construction constructions contexts title titles senses "
            "form forms comparison names such etc especially usually often mostly sometimes".split())
# and English words that join a description, where the phrase is not English: "nicht umhin können with a zu-infinitive"
JOINS = set("with without after before like the of and when order adverbial".split())
MOST_WORDS = 7


def _clauses(holder):
    note = (holder.get("grammar") or {}).get("note")
    return [c for c in re.split(r"\s*;\s*", note) if c.strip()] if note else []


def _holds(phrase, lexeme):
    """Whether a phrase holds the word: every word of the lemma, or of one of its forms, among more words."""
    words = [_plain(w) for w in re.findall(WORD, phrase)]
    for spelling in [lexeme.get("lemma") or "", *[f.get("form") or "" for f in lexeme.get("forms") or []]]:
        own = [_plain(w) for w in re.findall(WORD, spelling)]
        if own and len(words) > len(own) and all(w in words for w in own):
            return True
    return False


def _is_phrase(name, lexeme, lang):
    """Whether what a clause names is a phrase the word lives in: words and nothing else, with the word among them,
    no open place (sb, etw.), and no word that describes ("such", "plural") unless the word itself is that word."""
    words = name.split()
    own = {_plain(w) for w in re.findall(WORD, lexeme.get("lemma") or "")}
    tells = TELLS if lang == "en" else TELLS | JOINS
    return (re.fullmatch(rf"{WORD}['’]?(?: {WORD}['’]?)*", name) is not None and len(words) <= MOST_WORDS and not OPEN & set(words)
            and not {w.lower() for w in words} & tells - own and _holds(name, lexeme))


def phrases(clause, lexeme, lang):
    """What a clause says of the phrases the word lives in: (the relation's type, the phrases, whether the clause
    calls them a phrase in so many words). None when it is not such a clause."""
    found = PHRASE.match(clause.strip().rstrip(".").strip())
    if not found:
        return None
    # "zum Vorschein kommen and zum Vorschein bringen" names two phrases, "kith and kin" one. What stands between
    # commas is cut at "and" and "or" when every piece is a phrase of the word, and left whole when none is; "a
    # shedload of or shedloads of", where one is and one is not, says something this does not read
    names = []
    for part in re.split(r"\s*,\s*(?:or |and )?", found["names"]):
        pieces = [p.strip().strip(QUOTES).strip() for p in re.split(r"\s+(?:and|or)\s+", part.strip().strip(QUOTES).strip())]
        fit = [_is_phrase(piece, lexeme, lang) for piece in pieces]
        if not part.strip() or (any(fit) and not all(fit)) or pieces[0].lower() in ("or", "and") or re.match(r"(?:or|and) ", part.strip(), re.I):
            return None
        names += pieces if all(fit) else [" ".join(part.split()).strip(QUOTES)]
    if not all(_is_phrase(name, lexeme, lang) for name in names) or (found["kind"] and names[0].lower().startswith("of ")):
        return None  # "in the name of God" names no phrase called "of God"
    how = (found["how"] or "").lower()
    return ("mainly_in" if how and re.fullmatch(MOSTLY, how) else "only_in"), names, bool(found["kind"]) or bool(found["how"])


def named(entry, lang):
    """The phrases the notes of an entry's lexemes name, casefolded: what its clean entry depends on."""
    found = set()
    for lexeme in entry.get("lexemes") or []:
        for holder in [lexeme, *(lexeme.get("senses") or [])]:
            for clause in _clauses(holder):
                said = phrases(clause, lexeme, lang) if lexeme.get("lemma") else None
                if said:
                    found.update(name.casefold() for name in said[1])
    return found


def known(entries):
    """headword, casefolded -> [the headword as written, the parts of speech of its lexemes], for every entry with
    lexemes of that lemma."""
    table = {}
    for headword, entry in entries:
        kinds = sorted({lx.get("pos") for lx in entry.get("lexemes") or [] if lx.get("lemma") == headword and lx.get("senses")})
        if kinds:
            table[headword.casefold()] = [headword, kinds]
    return table


def linked(entry, lang, written):
    """The phrases an entry's notes name that have an entry, as settle() takes them. `written` is known()."""
    return {name: written[name] for name in sorted(named(entry, lang)) if name in written}


def _add(lexeme, relation):
    same = [r for r in lexeme.get("relations") or [] if (r["type"], r["lemma"], r["pos"]) == (relation["type"], relation["lemma"], relation["pos"])]
    if same:
        if "senses" in same[0] and "senses" in relation:
            same[0]["senses"] = sorted(set(same[0]["senses"]) | set(relation["senses"]))
        else:
            same[0].pop("senses", None)  # said of the whole word too
        return
    lexeme["relations"] = [*(lexeme.get("relations") or []), relation]


def _settle(holder, lexeme, lang, entries, sense_no):
    clauses = _clauses(holder)
    kept, several = [], len(lexeme.get("senses") or []) > 1
    for clause in clauses:
        text, relations = clause.strip().rstrip(".").strip(), None
        like = LIKE.match(text)
        if like and lexeme.get("pos") in ("VERB", "AUX") and _plain(like["model"]) not in [_plain(w) for w in lexeme["lemma"].split()]:
            relations = [{"type": "inflects_like", "lemma": like["model"], "pos": "VERB"}]
        said = phrases(clause, lexeme, lang) if relations is None else None
        if said:
            targets = [entries.get(name.casefold()) for name in said[1]]
            if all(target and len(target[1]) == 1 for target in targets):
                relations = [{"type": said[0], "lemma": target[0], "pos": target[1][0]} for target in targets]
        if relations is None:
            kept.append(clause)
            continue
        for relation in relations:
            _add(lexeme, {**relation, **({"senses": [sense_no]} if sense_no and several else {})})
    if len(kept) == len(clauses):
        return 0
    grammar = holder["grammar"]
    if kept:
        grammar["note"] = "; ".join(kept)
    else:
        del grammar["note"]
        if not grammar:
            del holder["grammar"]
    return len(clauses) - len(kept)


def settle(lang, lexeme, entries=None):
    """Read into relations each clause of the lexeme's grammar note, and its senses', that names the phrase the word
    lives in or the verb it is conjugated like. `entries` is known(): the phrases that have an entry. Returns how
    many clauses went."""
    if not lexeme.get("lemma"):
        return 0
    entries = entries or {}
    return _settle(lexeme, lexeme, lang, entries, 0) + sum(_settle(sense, lexeme, lang, entries, n)
                                                          for n, sense in enumerate(lexeme.get("senses") or [], 1))


def wanted(lang, entries=None, aliases=None):
    """The rows of the list: every phrase a note calls a phrase, or says the word lives in, and every phrase a
    relation of the writer's points to, that no written entry has as its headword and no entry covers as a spelling;
    the phrase named most often first. A phrase a writer refused has a file, and is not asked for twice. `entries`
    are the written entries and `aliases` the spellings they cover, read from out/ when not given."""
    if entries is None:
        import ingest_v4  # here: ingest_v4 reads this module
        raw = ingest_v4.load_raw(lang)
        entries = [entry for entry, _ in raw.values()]
        aliases = ingest_v4.find_duplicates(raw, ingest_v4.zipf_of(lang))[1]
    have = {entry["headword"].casefold() for entry in entries} | {spelling.casefold() for spelling in aliases or ()}
    count, written = {}, {}

    def want(name):
        if name.casefold() not in have:
            count[name.casefold()] = count.get(name.casefold(), 0) + 1
            written.setdefault(name.casefold(), name)

    for entry in entries:
        for lexeme in entry.get("lexemes") or []:
            for holder in [lexeme, *(lexeme.get("senses") or [])]:
                for clause in _clauses(holder):
                    said = phrases(clause, lexeme, lang) if lexeme.get("lemma") else None
                    for name in (said[1] if said and said[2] else []):
                        want(name)
            for relation in lexeme.get("relations") or []:  # a writer of v4.19 names the phrase in the relation itself
                if relation.get("type") in ("only_in", "mainly_in") and relation.get("lemma"):
                    want(relation["lemma"])
    rows = [{"headword": written[key], "zipf": 0.0, "set": f"{LIST}-{lang}", "named": times} for key, times in count.items()]
    return sorted(rows, key=lambda row: (-row["named"], row["headword"]))


def main():
    from prompting import HERE
    ap = argparse.ArgumentParser()
    ap.add_argument("--langs", default="en,de,fr,es,it,pt")
    ap.add_argument("--dry", action="store_true", help="print the lists, write nothing")
    a = ap.parse_args()
    for lang in a.langs.split(","):
        rows = wanted(lang)
        print(f"{lang}: {len(rows)} phrases: {'; '.join(row['headword'] for row in rows[:40])}{' ...' if len(rows) > 40 else ''}")
        if not a.dry:
            (HERE / "headwords" / f"{LIST}-{lang}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
