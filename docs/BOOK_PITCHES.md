# Book pitches

A pitch is what a reader is told to make them want a book they have never
heard of. The owner, 26 December 2026: "even I don't know most of the books
... would be nice to sell it to them". Every public work gets one:

- **hook**: one line for the book's card on the shelf, 70 characters at most.
- **why**: one paragraph for the book's page, 150 to 420 characters, that says
  what the book is about and why it is worth reading. It is shown in place of
  the description.

It is written in the interface's language (English, the only one), not the
book's: the description every edition has is neutral on purpose and in the
book's language, so a beginner cannot read it. A reader's own upload gets no
pitch and keeps its description.

The code is `extras/book_pitches.py`, the prompts and the shapes
`ai/book_pitch.py`, the job `write_book_pitch` on the plans queue.

## How one is made

1. **Written** by the writer (`BOOK_PITCH_WRITER`, the summaries' Claude seat
   when empty) from the catalogue's facts of the work: title, author, original
   language, year and the description, and what the model knows of the book.
   Nothing of the text is read, so a pitch is a small call and a text-only
   arrival gets one like any other book. The writer lists every statement it
   made about the world outside the story (`claims`), and may answer that it
   does not know the book well enough (`enough: false`), which refuses the
   pitch.
2. **Measured** without a model (`book_pitch.problems`): the lengths, a
   question or exclamation mark or quotation marks in the hook, markup, a link,
   a line break, empty praise. What fails goes back to the writer with the
   reason and costs no check.
3. **Checked** by another model that searches the web
   (`BOOK_PITCH_CHECKERS`, the first whose plan answers: Codex, else Claude
   Sonnet; never the writer's model). It looks up every claim and reads the
   texts for claims the writer did not list, and rejects what is false,
   stronger than sources support, a judgement given as fact, a spoiler, or
   another book's story. Its findings and where it confirmed each are kept on
   the run (`summary["checked"]`).
4. **Corrected** by the writer when rejected, with the checker's words, and
   checked again: `MAX_REPAIRS` (2) times at most.
5. **Sent** to Almonium (`PUT /internal/books/pitches`, signed like a
   publication) and to its mirrors, and only then kept here as approved. A
   checked pitch stays in `summary.pending_publication` until the main API
   accepts it. The clock retries outages using that payload after checking
   that the book is still current. The quarter-hour pass can recover a lost
   publication wait while the plans are closed.

A work ends with an approved pitch or with a refusal that says why
(`PipelineRun` of stage `book_pitch`, status `failed`, error `Pitch refused:
...`). A refused work shows its description, as before; nothing waits for a
person. It is tried again when the key moves, or by name:
`python manage.py repair_book_pitch <work-slug> [<work-slug> ...]` gives a
refused pitch two more corrections (`book_pitches.MORE_ROUNDS`). The drafts and
verdicts it had are read from the answers kept, so only the further rounds are
paid for.

## What is paid once

- **The key** is which book it is: title, author, original language, year,
  the language written in and the prompt version (`key`). A description
  written or reworded later does not make a pitch stale.
- **Every call** is found again by its content (`outside_calls.ask`): a job
  stopped by a release or held by a plan replays the drafts and verdicts it
  has and pays for the next one only.
- **One pitch a work**, filed under the published original it has
  (`books`). A work the owner closed to paid work (`no_spending`) gets one
  too (since 26 December 2026): it is on the shelf whatever else is made for
  it, and a pitch costs about two cents.
- The pitch kept on Almonium stays until a newer one is approved.

## When it runs

The quarter-hour pass (`factory_tick`) starts pitches until `AT_ONCE` (6) are
being written, and a finished one starts the next at once. Nothing starts
where `BOOK_PITCHES_AUTO` is off (it follows `BOOK_SUMMARIES_AUTO` unless set:
only where the one library lives), where the writer's plan does not answer,
or where no checker's does (`spending/plan_health.py`). A job a plan refuses
is held and taken up by a pass after ten minutes. What waits is on the
dashboard ("Queues", the row "Book pitches").

`manage.py announce_library --main` sends every approved pitch again after
the editions, for an Almonium that was emptied.

## What it cost (trial, 26 December 2026)

Eight books on production, written by Claude Opus 5.6 and checked by Claude
Sonnet 5.6 with a search of the web (both Codex accounts were used up that
day). The numbers are in `docs/CHANGELOG.md` under that date.
