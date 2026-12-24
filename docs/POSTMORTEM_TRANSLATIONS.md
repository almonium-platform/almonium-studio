# How translations were published with known mistakes in them

24 December 2026. Found while putting right what the checks had found in the finished levels.

## What happened

117 serious mistakes that both editors agreed on stood in 12 published translations. One Ukrainian
*Call of the Wild* had a word that does not exist ("кимака" for "кийок"), and a moose in it weighed
about 800 kg instead of 590. The editors had found every
one of them. Nothing showed it, and nothing stopped the books: 222 of the 338 published
translations had never been signed off, and 7 had never been read by the editors at all.

## How

| Date | What was built | What it left open |
|---|---|---|
| 30 Aug | Translating. The edition marks itself `ready` when its text is written. | There was no check yet, so this was right that day. |
| 15 Sep | Publishing refuses a level that has not passed its checks. | Only levels. Translations are not mentioned. |
| 4-5 Oct | Two editors read a translation, and a production writes in what they agree on. | Added beside the translate button and the product's order, which went on without it. The `ready` line from August stayed. |
| 28 Nov | Everything `ready` is published by itself. | For a translation `ready` still meant "written". 198 went out on 28 and 29 November. |

Each step was correct for what it was asked to do and had tests that passed. The hole was between
them. Where a production did hold a translation the book went out anyway: *Der Prozess* in English
was held on 3 December, because its editors had not finished, and published on 4 December. The hold
was written on the production, and publishing looked at the edition.

It stayed hidden because the findings were shown on the edition's page with a button, "Apply all
suggestions". That is a list for a person to work through, and no person goes through 600 books.

## What is different now

- **One way in.** Whoever orders a translation and however it is written, it goes to the production,
  which has both editors read it, writes in what they agree on, rewrites what does not fit, and signs
  it off (`production.check_translation`).
- **Publishing asks.** A translation both editors have not read, or with a serious finding they agree
  on still open, cannot be published or signed off, by a person either
  (`translation_gate.translation_blocker`).
- **Nothing waits for a button.** The factory's timer looks every 15 minutes for translations that are
  written and not checked, and starts them (`production.check_translations`).
- **It is loud.** A published translation with such a finding that nothing is putting right is logged
  as an error, which the monitoring sends out.

## The rules that would have caught it

They are in [`AGENTS.md`](../AGENTS.md), "A check that does not block is not a check":

1. A new check names the place where it stops a book. If it stops nothing, it is not finished.
2. It holds for every way in. List them, and test the point they all pass through, not one of them.
3. The same change runs it over what is already published and says how much fails.
4. No step ends in "a person decides". It ends in done, refused, or tried again.
5. A status says what was proven. `ready` may only be set by what proved it.
