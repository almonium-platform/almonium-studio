---
name: add-lexicon-language
description: Add a new language to the dictionary (the lexicon's entry writers), or check what a written language still lacks. Use when asked to add, prepare, or "make ready" a language for entry generation, or to audit a language's rules, sources and checks.
---

# Adding a dictionary language

The checklist is a program. Do not work from memory or from an older language's commits: the lexicon names
languages one by one in about sixty tables, and a language missing from one is written wrongly for weeks before
anyone sees it.

```bash
# from the studio repository root
.venv/bin/python lexicon/language_ready.py <lang>      # every part: MUST, FIRST, AFTER, DECIDE, each with what it is for
.venv/bin/python lexicon/language_ready.py             # what each written language still owes
```

Read `docs/LEXICON.md`, "Adding a language: what has to exist", for the order of the work and how each part is
made. The rules that matter most:

1. **Answer the owner's questions first**, then build. Say which varieties you propose and why before writing them.
2. **Sources before the run.** Find what the language has beside the English Wiktionary: an academy's word
   list, a pronouncing dictionary, its own Wiktionary on kaikki.org. Say what you found and what each states
   (gender, plural, stress, forms). A model's reading is not a source for "this form is wrong": the Dutch
   official list had 19 of 62 forms that two or three models called wrong.
3. **A trial before the long run**: thirty to fifty words in a scratch `LEXICON_OUT`, read blind by a model of
   another maker. Write the language's rules, forms and schema keys from what the trial shows. A fact a program
   reads gets a schema key and a pass over the entries already written, never a note and never a side table.
4. **Release order**: the dictionary service's `LanguageVariety` first, then the backend, then the studio. A
   lexicon-only studio commit carries `[skip ci]`. After every `lexicon/` push, dispatch the infra workflow
   "Set Up Lexicon Workspace" with `publisher_only=true`.
5. **A change to a script ingest reads costs one full derive on the server** (`ingest_v4.py --code-mark` changes).
   Put such changes into one push. A new prompt version costs none.
6. **Do not add the language to `TARGET_LANGUAGES` until the command shows no MUST and no FIRST.**
7. **After the first few hundred entries** run `lexicon/witness.py --langs <lang>`, read the disagreements, and
   give the language its lines in the tables of `witness.py`. Then the paid second look (`settle_v4.py`) at what
   the sources still contradict. Report numbers from the run, not estimates.
8. **When you add a per-language table to the lexicon**, give it a line in `language_ready.PARTS` saying what it
   is for and its stage. `lexicon/tests/test_language_ready.py` fails until you do.

Finish by pasting the command's output for the language into your report, and say plainly what is still owed.
