# Book subjects

What every public work is about, said once, in the codes of a published subject
list: the kind of book, the themes its story turns on, how it is written, where
and when it is set. The library is filtered by them.

## Why a published list

A list of our own would grow, and each word added to it would mean asking about
every book again. The codes are Thema's instead: the subject list EDItEUR
publishes for the book trade, version 1.7 (20 October 2026), 9,448 codes. A work
is asked about once against the whole of the list a work of literature can be
described by, and a filter the shelf gets later reads codes the books already
have.

The list is EDItEUR's. Their licence (revised 25 February 2026) lets it be
copied and used, commercially too, with credit; it may not be altered, abridged
or translated, and a copy handed on to others must be kept current. So it is
not in this repository: `python manage.py load_subject_list` loads their own
file, whole and unchanged, into the table `SubjectHeading` (scheme `thema-1.7`),
from their address or from a path. The names a client puts on a filter are our
own shelf names for groups of codes, never their headings reworded.

A code is read by its beginning: `FF` is crime and mystery, `FFC` the classic
ones under it, so a filter on `FF` takes both. Qualifiers begin with a digit:
`1` a place, `3` a time, `5` an interest, `6` a style.

## What a work is given

The answer has seven lists (`ai/book_subjects.py`, `FIELDS`), kept and sent in
this order:

| List | From | At most |
| --- | --- | --- |
| `kind` | fiction `F*` (not `FX*`, `FY*`), poetry `DC*`, plays `DD*`, old texts `DB*`, memoirs and essays `DN*`, children's `YF*` `YD*`, any other subject at its two broadest levels | 3 |
| `themes` | `FX*`, what the story turns on | 4 |
| `features` | `FY*`: short stories, novella, in letters, gothic, based on real events | 4 |
| `places` | `1*`, where the story is set | 3 |
| `periods` | `3*`, when the story is set | 2 |
| `interests` | `5*`: the age a children's book is for, a holiday, a stage of life, a group of people, the literature it belongs to | 5 |
| `styles` | `6*`, a literary movement | 2 |

Never offered: `FYT` and `5YM` (a translation: the app knows which edition is
one), `5YS*`, `5YQ`, language `2*` and educational purpose `4*`.

## How a work is asked about

The code is `extras/book_subjects.py`, the job `describe_book_subjects` on the
plans queue.

1. **Asked** of the writer (`BOOK_SUBJECTS_WRITER`, Claude Code's model at
   medium effort when empty). It is given the catalogue's facts of the work
   (title, author, original language, year, description) and, where the book
   has a guide, our own summary of it and the themes found in it. Its
   instructions hold the rules and the parts of the list above: fiction and the
   rest of literature with the list's own notes on when a code is used, the
   qualifiers by heading. That is a quarter of a megabyte, the same for every
   book, so it goes to the CLI in a file (`claude_code_provider`,
   `LONGEST_INSTRUCTIONS`) and is read from the prompt cache after the first
   book.
2. **Sorted** without a model (`book_subjects.kept`): a code the list lacks, or
   that may not stand in its list, is thrown away; a broader code gives way to
   a narrower one under it; each list keeps its first few.
3. **Checked** by another model on another plan, which may search the web (the
   pitches' checkers, `BOOK_PITCH_CHECKERS`). It is shown each code with its
   heading, the list's note and what it is given as, and judges each by itself.
   A code it strikes, or says nothing of, is dropped; the rest stand.
4. **Asked once more** (`MAX_REPAIRS` = 1) when the check leaves the work
   without a `kind`, strikes every place or every time it was given, or names
   something no code covers: the writer is given what was struck and what is
   missing, answers in full, and that answer is sorted and checked again.

**Places are on today's map.** A reader looks for a book by the country its
story happens in, so the present-day place comes first, and a state that no
longer exists (the Russian Empire, Austria-Hungary) is given second, beside it.
The checker does not strike a present-day country for a story set before that
state existed. In the correction the writer is given, for each place or time
that was struck, the codes above it in the list (`broader`), so a city struck
as too narrow is answered with its country and not dropped. (Rules of 27
December, after the first hundred works: some were given the empire alone, and
one lost both its cities and with them its country.)

A work ends with codes, or refused (`PipelineRun` of stage `book_subjects`,
status `failed`, error `Subjects refused: ...`) when the writer does not know
the book or no `kind` passes. The run's summary keeps what was struck and why,
what was thrown away, and what the checker still found missing.

The key is which book it is (title, author, language, year), the list and the
prompt version (`book-subjects-v1`). A description or a summary written later
changes nothing. The ledger finds saved calls by their content.

The run saves the checked codes in `summary.pending_publication` before
the first PUT. A worker returning after an outage checks the edition and
the input key again, then sends the same codes without asking either
model. Only a successful publication makes the artifact current. The
quarter-hour pass recovers an interrupted publication whose wait was
lost, even if the writing plans are closed. The normal catalogue pass
also checks for missing current artifacts and resumes interrupted work.
An editorial refusal, a permanent HTTP rejection or repeated worker
crashes still needs attention.

A change of the rules does not change the version: the codes works have stand,
and the works the change is meant for are named (`describe_books --again`).
A new version asks about every work again and is for a change that makes the
codes given before wrong.

## Where the codes go

`PUT /internal/books/subjects` on Almonium, signed like a publication, with
`workSlug`, `scheme` and `codes`; then the mirrors. Almonium keeps one row a
work and puts the codes on every shelf row (`subjects`). `announce_library`
sends them all again.

## Running it

- The quarter-hour pass asks about every public work that has no codes, six at
  a time, where `BOOK_SUBJECTS_AUTO` is on. It follows `BOOK_SUMMARIES_AUTO`
  unless set, so it runs where the one library lives and not on the laptop.
- `python manage.py describe_books <work-slug> ...` asks about the named works
  now, wherever the list is loaded: for a trial of a few books, and for a
  refused work.
- `python manage.py describe_books --again <work-slug> ...` asks about named
  works that have their codes, after a change of the rules. Their codes stay
  on the shelf until the new ones replace them; where the rules did not change,
  the answers they have are read again and nothing is paid.
- `python manage.py describe_books --show [<work-slug> ...]` prints what works
  were given, with the list's headings, what was struck and what is missing.
- The dashboard's "Queues" has the row "Book subjects".

## Catalogue coverage

In Studio, open **Public catalogue → Catalogue coverage** (`/coverage/`).
The staff page starts with genres in English when available. Choose a reading
language or all languages, or group by language to compare all of them.
The edition type filter applies before counting. A cell counts distinct works
published at that level. A work with B1 and B2 editions counts at both levels
and once in the total. Genres and themes can overlap.

Select a count to inspect its editions. For a CEFR level the same row also
lists works without that level in the current selection. These are gaps in
the published shelf, not a verdict on which works can be adapted. Opening
the list never starts a job. A work closed to spending carries that label.

The report uses public, ownerless works with published editions and excludes
pending withdrawals. It does not apply reader country restrictions. Missing
and provisional levels go under Unrated. Only current, successfully published
subject codes count. A work without codes is separate from one with codes
outside the reader's filters. Keep the prefixes in `catalog/coverage.py` in
step with the web and mobile clients' `shelf-subjects.ts`.
