"""The forms of pronouns, determiners and auxiliaries that are to have an entry of their own:
headwords/closedforms-<lang>.json.

A reader taps "them", "is", "ihm", "les" or "sont" far more often than "they", "be", "er", "le" or "être", and such a
form has a sound of its own that an entry can say and a row among another word's forms cannot: the weak /ðəm/ of
"them", the /lez/ of "les" before a vowel. Until prompt v4.16 the writers refused these words as inflected forms.

The list is not typed. It is every form that an entry of ours lists under a pronoun, a determiner or an auxiliary,
that no entry has as its headword or lemma, and that is among the commonest words of the language (Zipf 5 or more:
about one word in ten thousand). A spelling that ends in an apostrophe (l', un') is a piece of the next word's
spelling and is left out.

Usage: closed_forms.py [--langs en,de,fr,es,it,pt] [--floor 5.0] [--dry]   (run from the studio repository root)
"""
import argparse, json, sys
from pathlib import Path

sys.path.insert(0, "lexicon")
from prompting import HERE, OUT

CLOSED = {"PRON", "DET", "AUX"}
LIST = "closedforms"


def wanted(lang, floor=5.0, entries=None):
    """The rows of the list, commonest first. `entries` are the clean entries, read from out/lexicon-s4 when not given."""
    from wordfreq import zipf_frequency
    if entries is None:
        entries = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((OUT / "lexicon-s4" / lang).glob("*.json"))
                   if not p.name.startswith("_")]
    named, forms = set(), {}
    for entry in entries:
        if entry.get("lexemes"):
            named.add(entry["headword"].casefold())
        for lexeme in entry.get("lexemes") or []:
            named.add(lexeme["lemma"].casefold())
            if lexeme["pos"] in CLOSED and lexeme.get("kind", "word") == "word":
                for form in lexeme.get("forms") or []:
                    forms.setdefault(form["form"].casefold(), form["form"])
    rows = []
    for key, form in forms.items():
        if key in named or form.endswith(("'", "’")):
            continue
        zipf = round(zipf_frequency(form, lang), 2)
        if zipf >= floor:
            rows.append({"headword": form, "zipf": zipf, "set": f"{LIST}-{lang}"})
    return sorted(rows, key=lambda row: (-row["zipf"], row["headword"]))


def listed(lang):
    """The headwords of the list as it stands on disk; nothing where it was never made."""
    path = HERE / "headwords" / f"{LIST}-{lang}.json"
    return [row["headword"] for row in json.loads(path.read_text(encoding="utf-8"))] if path.is_file() else []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--langs", default="en,de,fr,es,it,pt")
    ap.add_argument("--floor", type=float, default=5.0)
    ap.add_argument("--dry", action="store_true", help="print the list, write nothing")
    a = ap.parse_args()
    for lang in a.langs.split(","):
        rows = wanted(lang, a.floor)
        print(f"{lang}: {len(rows)} forms: {' '.join(row['headword'] for row in rows)}")
        if not a.dry:
            (HERE / "headwords" / f"{LIST}-{lang}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
