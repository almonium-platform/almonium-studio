# What shipped

Newest first, one entry per day the service changed, with the commits that
carry the work. Measurements recorded on the day live here too; the backlog
keeps only what is open. Cross-repository work names its repository.

## 2026-12-31

- A Claude subscription that lapsed holds the work as a used-up week does. The CLI's
  "can't use your Claude subscription, usually because a payment is past due" was taken
  for a broken call: forty comparisons with other copies failed on it between 30 December
  23:38 and 31 December 12:12 UTC while the payment was due. The words now close the
  account for every worker, one call in five minutes looks whether it answers again, and
  the jobs wait for it (`ai/cli_calls.py`). The forty were queued again by hand.

- A place two copies read two ways no longer fails a book's corrections. In *Robinson
  Crusoe* one copy lacked "of that" where another read "that" as "them"; both findings
  were agreed, the two edits met, and the comparison ended "Edits overlap or lie outside
  the text" with none of its 31 corrections made. Such a place is now left to a reader
  (neither reading is made, in the original or in a level), the same correction found in
  two copies is made once, and the rest of the book is corrected (`cross_check._apart`).

## 2026-12-30

- The web language guide reads import, model, language resource, writer and recording
  support directly from Studio at `/api/v1/public/languages/` on each visit.

- Hungarian books use HuSpaCy for sentences and vocabulary. `count_words` retries editions
  skipped for lack of a model once their language has one. The web and mobile clients show
  vocabulary figures for every language with a profile.

- The comparison with other copies judges every difference of a book: the limit of 420 places
  is gone (fourteen published books had more). A stretch of more than six words the others
  have and ours lacks is asked about on its own, as lost words, apparatus or another edition's
  wording, and one both models call lost goes in as the copy prints it where it is plain
  prose inside a paragraph (`cross_check.LOST_RULES`, `text_compare.Copy.stretches`). On the
  565 stretches of 260 books the old question found none of the 16 put back by hand; the new
  one found all 16 and 17 more. `cross_check --apply` now corrects the levels too where the
  same words stand (`cross_check.correct`). Decisions, "Every difference is judged".
- A copy once found to be of our own edition stays so when the book is compared again
  (`cross_check._own_edition`). Every corrected word is one more difference from the file
  the book came from: after its seventy corrections *Wuthering Heights*' own first edition
  counted as another edition, its agreeing with us silenced the third copy's readings, and
  the comparison of 30 December showed 1 place of 525 (*Dom Casmurro* 0 of 1,036).
- A second copy of a book that somebody found is kept on the work and compared with ours
  before what the catalogue lists (`OtherCopy`, migration `0134`, `manage.py other_copy`;
  `cross_check --queue --again` compares a text once more). 87 of 260 published originals had
  no copy of another edition. Decisions, "A second copy somebody found".
- A lost stretch is no longer put into a level, and a level is corrected only where the
  original is (`cross_check._level_edit`, `standing`): two levels of *Little Women* read two
  restored stretches twice for twenty minutes on 30 December, mended by hand the same hour.
- A doubled word that stands before a punctuation mark is no longer taken out by the
  comparison (`cross_check._without`): one of 256 corrections of 30 December left a stray
  semicolon in *O Alienista*.
- A copy that exists only on a site the Studio does not download from is kept as its words
  (`other_copy --text`, migration `0135`), and a doubt that was only noted is looked at again
  once the book has a copy (`doubts --queue --again`).
- A word of the original that a check of meaning doubts is settled by itself
  (`sources/doubts.py`, stage `doubts`, migration `0133`, `manage.py doubts`): the remark is
  found by its words, two models look at the paragraph, and the word is corrected when another
  copy has the correction; otherwise it is a note on the original. The checks themselves are
  asked nothing new, so no paid reading is asked for again. Decisions, "A word a check doubts".

## 2026-12-29

- The comparison with other copies no longer offers a copy's heading as part of a correction:
  a reading that crosses a line break of the copy is listed and never put in
  (`text_compare._across_lines`, `cross_check._finding`). One of the 1,024 agreed corrections of
  29 December was such a reading.
  The first version of this failed the whole comparison of a book in which our copy has a word
  the other lacks (*Wuthering Heights*, two hours after the release); mended the same evening.
- A misprint is corrected in a book that has a first chapter at a level: a clean-up that only
  corrects words no longer refuses the family because the sample lacks the other chapters
  (`text_cleanup._check`; decisions, "A corrected word passes a book with a first chapter at a
  level"). Found when the corrections from the comparison with other copies were put into 91
  books and *Colomba* was refused.
- A level can be written and published as the first chapter of its story alone
  (`Edition.sample`, migration 0127; `produce --levels B1 --first-chapter`, or "the first
  chapter only" on the edition page). Readers ask the product for the rest; the factory, or a
  button on Book queues, writes the whole level, which takes the checked chapter in and the
  sample's address over (decisions, "A level published as its first chapter"). `almonium-be`
  keeps the requests, `almonium-fe` asks readers at the end of the chapter.
- The one chapter of a collection is a story chosen for it, not its preface: the source check
  asks which chapter to give a reader who gets only one (`sources/only_chapter.py`; `manage.py
  only_chapter` for the books checked before). A story its author divided into chapters is
  given whole.
- Pieces of a chapter that stood as nameless chapters are marked as pieces in the books
  imported before pieces were marked (`manage.py mark_pieces`; decisions, "Pieces stored before
  pieces were marked"), and an import that leaves some unmarked is listed for a person.
- A paragraph a writer answers with a line in brackets ("[… ausgelassen.]") is a refusal of
  that paragraph: a translation keeps the rest of the chapter and sends only those paragraphs
  to the second writer, a level treats its window as refused, and no correction writes such a
  line in (decisions, "A note in place of a paragraph"). *O Cortiço* had 25 in German and
  Spanish; they were written by the second writer.
- The comparison with other copies shows words the others have and ours lacks up to forty of
  them, not six: a line lost in mid-sentence is judged like a misprint, and one the models let
  stand is listed (`~`). Words lost from the files of 13 books were put back in every edition
  from a second copy.
- A word corrected in an original no longer has the book's guide and its translations written
  again: a clean-up that only corrects words where they stand carries the guide
  (`text_cleanup._carry_guide`). The 13 books above had bought theirs a second time.

## 2026-12-28

- A book job no longer makes a fixed number of model calls at a time. Its chapters start while
  the server has free memory and processor, shared by all books there, and the next starts as
  soon as one ends (`jobs/side_by_side.py`; decisions, "A book job has no number of calls").
  Seven settings are gone. `almonium-infra`: altair lends twice as much.
- An API key's budget is counted from a day of the month of its own (`reset_day`, migration
  0125), set beside the budget on the dashboard: an organization's credit is given anew on
  its billing day, and every key was counted from the 1st. A new day keeps the count.

## 2026-12-27

- Decision, no code: paid writing starts with the first chapter of a level, not a whole
  book; a level comes before a translation; English is set beside every non-English original
  and no other pair is made ahead of a reader's asking; a human translation that is free to
  use is taken before a machine one is written. Decisions, "What is made first: a first
  chapter at a level, and English beside the original"; runbook, "Before queueing paid
  writing for a book". Not built: the one-chapter production and the reader's request for
  the rest.
- Book subjects: a story's place is given as it is on today's map first, and a state that no
  longer exists beside it; a work whose every place or time was struck is asked about once
  more, and is given the codes above each struck place or time, so a city too narrow for
  the story is answered with its country; `describe_books --again` asks about named works
  that have their codes
  (`docs/BOOK_SUBJECTS.md`, "Places are on today's map"). Some Russian classics carried the
  Russian Empire alone and no country.
  Measured over the whole library that evening: 260 works described and none refused, 1,004
  calls, USD 3.36 in the ledger (1.3 cents a work). The writer's instructions are the list
  itself (about 132,000 tokens, read from the prompt cache after the first call): its 526
  calls were 88 million input tokens, and `claude-almo`'s week went from 76% to 90% and its
  session from 1% to 77% over that hour, with other jobs running. The ledger's dollars
  understate what a whole-library run takes from that plan. Anna Karenina and The Garnet
  Bracelet wait, held, for a Claude account to be switched on, to be given their country.
- Every Studio page was opened with real data, folded and unfolded, on a desktop and a phone,
  and what had gone wrong over the last months was put right; the look is the same. Six newer
  pages (why each book is here, the book queues, imports to look at, Who's Who) had no layout
  of their own and now use the common one. Controls take the page's font, small grey text is
  dark enough to read, long numbers have separators, dates are written one way
  (`config/formats`), and tables scroll inside their panel on a phone.
- Wrong statements on those pages: Operations called every dictionary call "Outside call" on a
  "Removed book"; a failed level was called a failed translation; an audit whose text had not
  changed said chapters had been edited; "Paired review workspace" on a level led to a 404;
  a release target that is no longer configured kept its "Promote" button.
- The slow pages ask the database less. The ledger is indexed by date and the runs by stage
  and date (migration `0120`); a list reads its editions' word counts and spelling in two
  queries instead of two a book (`catalog/counts_ahead.py`); the month's spending is one sum.
  On the laptop: Operations from 8.8 s to 1, Spending from 8.2 to 2.5, the dashboard from 6.6
  to 3, a book page with 283 findings from 13.6 to 6.
- The plan meters are read every 5 minutes, not every 15 (almonium-infra `a9bd4ab`, the
  `planner` loop; the factory pass stays at 15). "Balanced" routing follows the last reading,
  and after the reset of 26 December a quarter of an hour of Codex calls went to one account.
  Runbook, "Calls go to one account though the plan is balanced".
- Every public work can be said to be about something in the codes of a published subject
  list, Thema 1.7 (`extras/book_subjects.py`, `docs/BOOK_SUBJECTS.md`, migration `0119`): the
  kind of book, its themes, how it is written, where and when it is set. Claude answers once
  a work from the whole of the list literature is described by; a second model on another
  plan judges each code and a struck one is dropped. The list is EDItEUR's and is loaded
  from their file (`load_subject_list`), not kept here. `describe_books <work-slug> ...`
  asks by name. The codes go to Almonium (`PUT /internal/books/subjects`, almonium-be
  `3e0f737a`).
- The trial: twelve works asked by name on production, all given codes, USD 0.25 in the
  ledger (2.1 cents a work: the writer's long instructions are read from the cache after the
  first book, 130 thousand of 132 thousand tokens). Every work took the one correction, and
  it added a true code in seven of the nine compared (*Anaconda* went from "novella" to
  "short stories"). The pass was then switched on where the summaries are written
  (`BOOK_SUBJECTS_AUTO` follows `BOOK_SUMMARIES_AUTO`).
- Instructions too long for one command-line argument go to the Claude CLI in a file
  (`claude_code_provider`, `LONGEST_INSTRUCTIONS` = 100,000 bytes).

## 2026-12-26

- A production no longer takes another call of a translation for its writing
  (`production._translate` looks for the run of `ai_translation.PROMPT_NAME`). The question of
  which title a work is known under, added the same day, is asked while a long book is still
  being written; the production saw that finished call as a writing that had ended with no
  text, started the writing twice and held the book. Ten of twenty-one English translations
  of Ukrainian books were held this way ten minutes after they started, each still being
  written. Test: `test_another_call_of_the_translation_is_not_taken_for_its_writing`.
- A published level's readers keep the page they have while paragraphs rewritten in it are
  unread by the meaning check, or a serious finding is open (`gate.text_held`). Until now a
  rewritten paragraph of a published level reached readers as it was written: five rewrites
  of the night before stood in four published levels with a serious finding. Studio answers
  the backend's `kept=1` with 304 and the backend keeps its copy (almonium-be); the sweep
  queues the check of a level held for unread wording. Held on the day: 11 of 197 published
  levels. The check answers of 19 levels, made on the laptop in autumn, were brought over
  (1,610 rows): 180,183 of their 1,735,096 words are left to read. Decisions, "A published
  level's readers keep their page until new wording is checked".
- A book on the shelf can take a better text from a named library though nothing is wrong
  with its file: `fetch_another_text <original> --from ilibrary` (`take_text_from`). Same
  address, the old text stays until the new one passes its source check, books with levels
  or translations are refused. A level a reading gave the book is cleared with the chapters
  it was read from, in both ways of replacing a text; before, such a book would not have been
  published again. Decisions, "A better text for a book that is on the shelf".
- Russian classics can come from ilibrary.ru, a library that takes its texts from academic
  editions and has every chapter on a page of its own: a new kind of download that fetches a
  work's pages one by one, half a second apart, and packs them into the file the import reads,
  with the chapters' names, the footnotes and the verse. A page with text the packer would
  leave out stops the book. Братья Карамазовы reads as 101 chapters where Wikisource's copy
  gave 259, 105 of them a few lines. A work that is there only inside a collection (Тарас
  Бульба in Миргород) is fetched as that part alone, under its own name. A stanza is read as
  lines of verse, a play's stage direction as a paragraph, and a paragraph the site left open
  no longer takes the rest of its page. A page of the site is a chapter whatever headings
  stand inside it (Евгений Онегин came as 387 chapters, one for each stanza, when measured on
  production), and pages are asked for gzipped, without which the site stalls them when asked
  from the servers. Decisions, "Russian classics from ilibrary.ru".
- An import list can be given the day it is brought in by itself. Nothing of it is fetched
  before; from that day the factory's timer brings it in within a quarter of an hour, and a
  book refused on its day is an error in the log. Made for Місто, free in Ukraine on
  1 January 2027. The list's page no longer says that nothing is checked: the source check
  reads every text-only book once before it is published.
- Ukrainian school classics can come from UkrLib (ukrlib.com.ua), which has them in today's
  spelling: a new kind of download, the EPUB the site makes of a text, fetched from that one
  address and nothing else. A chapter number typed in Cyrillic letters ("І", "IХ") is read as
  one, and a page number left among Roman chapter numbers ("290" in Кайдашева сім'я) is no
  longer a chapter. Decisions, "UkrLib texts, and chapter numbers typed in Cyrillic".
- A page for the imports somebody should look at (`/imports-to-look-at/`, the button beside
  "Book queues"). The import measures every book, refuses a file that is no book and has the
  source check say what it doubts, and each of those notes stood on its own book's page. The
  page counts them by reason and by the library the text came from, so that a fault many books of
  one library share shows as one line with a count, not as a note on each book that nobody
  opened. Decisions, "Import faults are counted together".
- Three books of one library with the same import fault within a day are logged as one error
  ("Import pattern: 3 books from ELTeC in a day with one fault, ..."), once a day for a library
  and a reason, and an alert of its own sends it (`almonium-infra`): the alert on Studio errors
  needs more than five lines in a quarter of an hour.
- The source check also says whether a new book's chapters are the book's own division (a
  novel in one chapter, dozens of "chapters" of a few lines). A no is a note that holds the
  book's paid work and never its place on the shelf. It rides in the call the check already
  makes; the 290 checks that had answered are not asked again.
- One writer of a book's text at a time, by one lock for the book. The writers were kept
  apart by an agreed order of row locks that nothing held; reading every place that locks
  found seven more out of it. A transaction that changes or locks a book's paragraphs or
  chapters, or locks two editions, now takes the book's lock first (`catalog/book_lock.py`,
  43 places), and the tests fail on text written without it. A job PostgreSQL aborts to end
  a deadlock is run again five seconds later instead of failing: 31 runs had failed that way
  in three days, one of them a level that was held. Replayed on a scratch PostgreSQL: two
  writers in opposite order, one aborted without the lock, both committed with it. Runbook,
  "One lock for a book, and a job run again".
- Ukrainian novels can come from ELTeC, the European Literary Text Collection: 49 novels and
  long stories of 1841 to 1920, each one TEI file with its chapters marked, where the Wikisource
  pages came in copied over and cut short. The Studio fetches the file as it lies in the
  collection's repository and nothing else from that host. Decisions, "ELTeC novels are fetched
  as the TEI files they are"; Almonium lists them as sources (`almonium-be`).
- Two jobs no longer abort each other in the database over a book's row. Three deadlocks in
  the eight hours after the fix of the day before: twice a job committing a result waited
  for a book or a run that another job had locked, once a sentence pair being saved took a
  book before its second paragraph. Every row lock is now the light one
  (`select_for_update(no_key=True)`, held by `tests/test_row_locks.py`), and the pair locks
  its paragraphs alone. Both were replayed on a scratch PostgreSQL: one of two transactions
  aborted with the old call, both committed with the new. Runbook, "A deadlock in the
  database".
- A file that holds a book two or three times keeps one copy, by itself and before anything is
  read or published. Nine Russian originals had been taken from Wikisource pages that hold every
  printing. Decisions, "Second copies of a book's text go by themselves".
- The reading of a Russian book is no longer thrown away because one short sentence in a judge's
  answer was guessed to be Ukrainian, or because the answer names a letter of the spelling
  before 1918. It had happened to seventeen answers. Decisions, "A Russian answer is not
  refused for one short sentence".
- A book is no longer held because a release stopped a worker in the middle of one of its
  chapters. The chapter stood "running" for two hours, the book failed on it at each start and
  waited for a person: fourteen books that morning. The chapter is now free after five
  minutes and the book waits for it, uncounted. The same for a moment's refusal of the
  database, a translation's review nobody works on, a dictionary publish whose program
  stopped, and a book taken down while Almonium is being released. Decisions, "A piece that
  another worker has is waited for".
- A book job no longer keeps a worker for hours after a release. A worker told to finish
  used to stay for the whole of each job it had, and a job is a whole step of a book: that
  morning three such workers held the three places allowed to finish on one server for over
  two hours, and three releases each removed the worker before them with its jobs. Now the
  chapter analysis, the fidelity audit and a level's writing finish the piece in hand (a
  chapter, a window) and give the rest to a worker that takes new jobs
  (`jobs/handover.py`); what is paid is found again by its content, as after any stop. So
  do a translation written call by call (the chapters in flight are kept, the next worker
  asks only for the rest, and no start is counted against the book), its review and the
  floor probe. The translation's two jobs are now sent again by themselves when their
  worker stops, as the others are. The summaries and the alignment, which take minutes,
  still finish whole. Decisions, "A job leaves a worker that is told to finish".
- The Spending page says what a plan's dollars are. Its charts, tiles and caps called them
  "valued at API prices", and they never were: a plan call is counted at the plan's share of
  its API price (Claude 3%, Codex 6%, Gemini 3%, `PLAN_SHARE_OF_LIST`), so the same day read
  $193 in a chart and several thousand dollars in the week table under it. The chart is
  "Plans, at their share of API prices", the tiles say "at 3–6% of API prices", each cap and
  each line of "What it went on" names its plan's share, and the figures come from the
  table of shares, so a share changed there changes the words. No number moved.
- The Spending charts count what was drawn on the plans outside this ledger. The laptop's own
  jobs and the owner's chats were shown only under "Where each account's week went"; the
  plan bars, the totals, the table of days and "What it went on" still read this ledger
  alone, so a day the laptop wrote 81,000 entries stood at two fifths of its height. They are
  added in the ledger's own dollars (the plan's share of the list price), a second chart
  cuts the plans by where the calls ran (server jobs, laptop jobs, chats), and "What it went
  on" has a Where column. The monthly caps are unchanged: they count this server's calls.
  Runbook, "Where a plan's week went".
- A Standard Ebooks book is fetched from its makers' GitHub (`sources/standard_ebooks.py`). It is
  the first library for English, and their site had begun to answer a page with a token: 15
  imports of December asked it first and took Gutenberg's text without a word. Their own pages
  and invisible joiners stay out, and a chapter's number and name are one heading. A first
  library that gives no book is now an ERROR in the log. The cross-check uses their copy too.
- A file that is not the book no longer becomes one, and one already on the shelf is replaced
  where it stands (`fb07f53`, `73ce055`, `23421aa`; migration `0111`). *Les Contes de ma mère
  l'Oye* had arrived as a title page and was stopped by hand with a note. Now a file with
  under `MIN_BOOK_CHARS = 2_000` characters of text is refused at download and the next text
  is tried; the source check reads shelf-only books too and stops one whose story is under
  half of its text (`story_not_found`); and it says whether the file holds the work more than
  once or lacks most of it (`source-check-v2`, `source_not_whole`), on which another text is
  fetched onto the same edition, so the address stays (`replace_source_text`). Checked on
  every published original that day: eleven were not the book (nine Russian Wikisource pages
  holding two to four editions, two with the stories missing); three of them had another text.
  Runbook, the source check; pipeline decisions, "A file that is not the book is replaced
  where it stands".
- What follows a change of an edition's text (its sentences, word counts and text checks)
  can run on the servers that lend processors. These jobs call no model and open no file, and
  ran on andromeda alone: 202 word counts of 142 levels took 1.3 of its four processors for
  three hours, with 169 jobs waiting behind its one worker, while the lending servers stood
  at a load of 2 to 3. They now have a queue of their own where one is named (`TEXT_QUEUE`,
  `TEXT_TASKS`; production: `text`), taken by `almonium_studio_text_reserve_prod` on both
  lending servers first (infra, `reserve.text_places`: 3) and by andromeda's worker beside
  its ordinary queue. Runbook, the lending servers; pipeline decisions, "What follows a
  change of text runs on the lending servers too".
- A new book is laid beside other copies of it before anything is made from it
  (`sources/cross_check.py`, `text_compare.py`; migration `0110`). *Der Prozess* had come with
  25 misprints of the 1925 first edition, and all of them were levelled and translated. The
  catalogue names the other copies; two models judge the places where they read another word;
  a word is corrected when another edition has the right one. The check is optional: a book
  with no other copy goes on, and its run says it was not cross-checked. Finished books are
  only reported on (`manage.py cross_check`). Pipeline decisions, "Beside other copies".
- Looking for an earlier paid answer to a passage no longer reads every stored call of every
  book. `adaptation._paid_answer` asked for calls "of this edition, or of an edition made from
  it", which the database could answer from no index: it opened the stored request of all
  230,000 calls, 9.4 seconds on three processors for each passage about to be written. The database
  held about two of andromeda's four processors that night, part of it this. It now names the
  source's editions and the prompt's versions as lists of ids: 54 ms for the same search on
  *Quincas Borba* (7,030 calls, 263 of them adaptations). The same answers are found: on
  production each of the two processor versions is written by one prompt only.
- A passage the level writer refuses no longer stops a book. GPT's content filter declined the
  start of the third chapter of *Der Prozess* four times, and its B2 was held with 7 chapters
  unasked. The passage now goes to Claude (`SECOND_WRITER`), whole first and then
  down to single paragraphs; the rest of the book is written either way; and a paragraph both
  refuse holds the book by name. Translations do the same since later that day: GPT had
  refused all of the French *Die Verwandlung*. Pipeline decisions, "A passage a writer refuses".
- A paragraph with a serious finding both auditors stand behind is rewritten again when its
  rewrite brought a new one, for as long as the level has rounds (`SETTLE_ROUNDS` = 5); a
  translated paragraph the same. It was once only, and held *The Great Gatsby*'s B1 on one
  sentence with three rounds unused. Pipeline decisions, "as often as there are rounds".
- A word count, sentence split or source check whose worker a release stopped is closed after
  five minutes (`janitor.close_text_jobs_left_behind`, run by the clock); its book waited half
  an hour for it.
- A short chapter is no longer left inside the one before it by the import. Two faults did it: a
  link to the contents above the heading was read as prose (*Der Prozess*, chapters 4 and 10),
  and a heading that closed one file of a sawn book stayed there while its chapter opened the
  next (*Buddenbrooks*, *Taugenichts*, *Dom Casmurro*, *Quincas Borba*, one chapter each).
  Books already stored are put right by `restore_chapters`, which also gives a chapter its lost
  heading back. Runbook and pipeline decisions, "A chapter left inside another".
- Spending shows where each plan account's week went (`spending/week_use.py`): under each
  of an account's own meter weeks, the Studio's jobs from the ledger and the owner's chats,
  both at API prices, with each job's share. The chats are counted on the laptop from the
  Claude Code and Codex session logs (`./chat-use-for-production`, hourly) and kept as
  `ChatUse` (migration `0108`, `manage.py record_machine_use`); the Claude log names the account
  of every reply, so two sign-ins sharing a log folder are told apart. Runbook, "Where a
  plan's week went". First look, 17 to 24 December: `claude-family`'s week was 48% jobs
  (entry writing 32%) and 52% chats; `claude-almo`'s week was entry writing alone.
- An earlier week can be picked there: a day, or a step back, shows the weeks up to it
  (`week_use.page`, `?until=`).
- The laptop's own Studio ledger is counted there too, and every line says where it ran
  (`server`, `yoga`, `laptop worker`): the laptop sends its ledger's hourly sums with the
  chats (`JobUse`, migration `0109`, `spending/job_use.py`). Weeks the laptop had filled
  showed as empty before. With it, a Claude week on the $200 plan comes to about $27 to $36
  at API prices a meter point on both accounts, where the server's ledger alone had said $14.
- Every public work gets a pitch: a line for its card and a paragraph for its page that
  say why the book is worth opening, in English (`extras/book_pitches.py`,
  `docs/BOOK_PITCHES.md`, migration `0107`). Claude writes it from the catalogue's facts, a
  second model looks every claim up on the web, a rejected one is corrected twice at most,
  and only an approved one is sent to Almonium (`PUT /internal/books/pitches`). Six are
  written side by side (`book_pitches.AT_ONCE`); the dashboard's "Queues" shows what waits.
- A work closed to paid work (`no_spending`) gets a pitch too (`book_pitches.books`): the
  owner's word, the book is on the shelf already and the pitch is what sells it.
- A refused pitch is given two more corrections by name: `repair_book_pitch <work-slug> ...`
  (`book_pitches.again`, `MORE_ROUNDS = 2`). What it had is read from the answers kept.
- A claude-code seat may search the web (`:search`, until now Codex only): the CLI is given
  the WebSearch tool and leave to use it (`ai/claude_code_provider.py`). The pitch checker
  uses it when the Codex plan does not answer.
- A production under way can finish without one of its levels or languages:
  `produce <slug> --leave-out B1` (`production.leave_out`, the state's `left_out`). The part
  named is passed over as "not needed", stays left out when a held production is started
  again, and is refused once it has begun. Made for Der Untertan (130,752 words), whose B2
  is finished and whose B1 the owner left out.

## 2026-12-25

- One record says which plan accounts answer (`spending/plan_health.py`, migration `0106`):
  a refusal closes an account for every worker, one call in five minutes or a meter with room
  opens it, and held work goes on when its plan answers instead of at a guessed time. The
  dashboard says "Used up since".
- A sentence alignment whose text changes is cancelled and replaced by one for the new text, and
  one that failed for a passing reason is started again by the quarter-hour pass
  (`sentence_alignment_queue.restart_failed`). Six pairs had stood failed, one since November.
- The dashboard shows everything that waits ("Queues", under "Servers"): the jobs sent to
  each queue and not yet taken, the runs queued and running by step of a book (and those
  marked running that nothing has touched for an hour), and the book summaries waiting for
  their turn (`jobs/queues.py`, `QueueSeen`, migration `0104`).
- Up to twelve book summaries are written side by side (`book_summaries.AT_ONCE`, three
  before): the Claude plan is the limit, not the number. One pass starts every free place
  in a single reading of the books.
- The dashboard shows every server's workers, live ("Servers"): each server's processor and
  free memory, and for each kind of job the jobs in hand and the places open, asked for
  again every ten seconds. Every worker answers a question over the queue (`places`,
  `jobs/servers.py`), the clock container asks them between its rounds and keeps the answers
  in one row (`WorkersSeen`, migration `0101`). The deployment names each container's server
  (`STUDIO_SERVER`; `almonium-infra` `7752321`). Tried on the laptop with a real worker: the
  workers of an older image answer that they do not know the question and are left out.
  A third server, altair, has lent its processors since 17:49 UTC (`almonium-infra`
  `c64fc8e`, `f515abe`; its host keys in the deploy workflow, `f98f2af`).
- Which stored pieces make up a chapter of the author's is recorded when the file is cut
  (`Chapter.continues`, migration 0102) and no longer guessed from a missing title while
  answering. The guess had joined chapters 7 and 8 of *Der Prozess*, both cut and both without
  a title; the fill asks that two pieces come from one file of the book. A publication and an
  import event send `chapterCount` as the author's count and the pieces of each chapter as
  `outline`. `manage.py announce_library --main` tells the main API as well as the mirrors.
  Pipeline decisions, "A piece says whose chapter it is".
- One of the two level judges reading a text at its target is enough for it to hold the
  target (`pilot_difficulty.holds`); until now the stricter judge decided. A chapter of a
  level counts as above only when every judge reads it above, and the tenth of a book the
  judges could disagree about (`SPLIT_CHAPTER_SHARE`) is removed. The level trial, the
  production's rewriting, a chapter written again whole and the readings carried over a
  small edit all ask the same. The level shown on a chapter of a level moves toward the
  level the book was written for: the target where the judges' readings reach it, else
  the reading nearest it (`chapter_projections.shown_level`, worked out when the chapters
  are served; the stored analysis is not rewritten). In the 148 published levels 143
  chapters were shown above their book's level and 13 still are; the 52 shown below it are
  the ones that were. For two hours the lowest reading was shown as it was, which put 306
  chapters below their book's level. An original's chapters are shown as before.
  Counted on production first: *Sense and Sensibility* B1 was given up with 39 of 50
  chapters B1 for both judges and 11 for one; 17 of 39 closed level trials were closed on
  chapters one judge read at the target. Nothing reopens by itself.
  Pipeline decisions, "One judge at the target is enough"; runbook, "A level one judge holds".
- Every chapter has a name. The import names the chapters of a Wikisource book (from its own
  opening lines or the book's list of contents), no longer reads an Italian page as one
  letter, drops the wiki's page furniture and list of chapters, and cuts a plain-text book at
  chapters numbered in words ("Erstes Kapitel"). `manage.py reread_source` reads stored books
  again: one nothing was made from is imported afresh, one with paid work gets the names
  beside its titles (`Chapter.found_title`, migration 0099). A chapter that still has none is
  served "Kapitel 7" in the book's language, the book's title or "Notes"
  (`publishing/chapter_names.py`), and an import that leaves chapters bare logs an error.
  Pipeline decisions, "Every chapter has a name"; runbook, "Chapters without a name".
- No job keeps a share of a plan's week back any more. The summaries used only accounts with
  more than 15% of their week left, and the factory started no book below that
  (`FACTORY_RESERVE_PERCENT`); the summaries no longer read it and its default is 0. An
  account to be left alone is paused. Pipeline decisions, "No share of a plan's week is kept
  back".
- Book summaries are written three at a time, and a finished one starts the next at once
  (`book_summaries.AT_ONCE`, `dispatch_all_due`). Before, one ran at a time and an original
  was started only on the quarter hour, though a job takes three minutes: 149 of 194
  published originals were waiting. Pipeline decisions, "Order of work".
- A book stored in pieces can be cut at its chapters for good: `manage.py
  recut_at_chapter_lines` moves every paragraph of the original, its levels and its
  translations into real chapter rows and carries what is filed by paragraph (text, sentence
  links, the meaning check, the reviews, a level's passed verdict). Only what is a chapter's
  own is made again: levels and descriptions, the translations' levels, the guide. Rehearsed
  on production for *Effi Briest* ($1.22 at list price) and *Der Tod in Venedig* ($0.26),
  then applied to both. The layer that had cut them while serving since the morning
  (`publishing/served_chapters.py`, studio `6d9f8e4`) is removed.
  Pipeline decisions, "A book stored in pieces is cut at its chapters for good".
- A book taken down and published again is sent again even when nothing Almonium is told
  about it changed (`publish_edition`). Two books read again for their chapter names had the
  same words as before, so the publish step found its earlier run and left them off the shelf.
- A reader's own upload is served by the code that serves a published book (`api/reading.py`):
  its text gets the dotted lines it lacked, and `internal/imports/<id>/chapters/` and
  `.../chapters/<n>/vocabulary/` give its chapters, with `part`, and its useful words. The
  import event carries the word counts (`vocabulary`) and is sent again once they are made.
- The public chapters say which of them are only parts of one chapter the import cut by size
  (`part`: `first`, `number`, `count`; `public_chapters.chapter_parts`), in the original, its
  levels and its translations. The website had been calling the parts of "Der Amokläufer"
  "Chapter 3" to "Chapter 7". Backend, web and mobile carry the field; none shows it yet.
- A chapter too long to be written again whole has its cited paragraphs rewritten in up to
  three more rounds (`production.MORE_ROUNDS`), and a level is no
  longer given up on for a whole-chapter rewrite that was never made; pipeline decisions, "A
  chapter too long to rewrite whole gets more rounds by paragraph". The production's tests no
  longer start the plans' programs to read their meters: the file runs in seconds.
- One round of corrections writes in what names its replacement and rewrites the paragraphs of
  the other agreed findings; the rewriting had waited for a round with no correction in it, and
  *The Great Gatsby* B1 was held with 37 findings nobody had tried. Pipeline decisions, "One
  round of corrections does everything it can".
- A chapter that fits one call gets the same three more rounds by paragraph, after its rewrite
  whole; the record of a level not reached names each chapter's rounds. Pipeline decisions, "A
  chapter too long to rewrite whole gets more rounds by paragraph".
- Plan calls cost what the plans' meters say: 0.03 of the list price for Claude, 0.06 for
  Codex, 0.03 for Google (0.05, 0.08 and 0.08 before), and everything stored was recalculated
  once (migration 0100). Pipeline decisions, "What a plan call costs, measured again".
- A job whose worker stops under it (a release, a reboot, a worker out of memory) is
  started again by itself five minutes later, whoever asked for it: `jobs/watch.py`. While
  it works it touches its run every minute and keeps a note for the clock; a job that
  stops leaves the note, the clock sends it again, and it takes its silent run back. Six
  fidelity checks asked for on their own had stood "running" for 78 minutes after a
  release and were started by hand. Sixteen kinds of job are watched; a new job of the
  plans queue fails `tests/test_watched_jobs.py` until it is watched or named there with
  its reason. A run that loses its worker three times is closed. Pipeline decisions, "A
  job whose worker stops is started again by itself".
- A fidelity correction that repeats the words it is about no longer holds a book: it is a
  finding without a replacement (`TextQualityFinding.writes_a_correction`), and a step that
  wrote nothing goes on to the rewriting. One such finding held the B2 of Os Maias as broken
  ("The revised text is unchanged."); pipeline decisions, "A correction that repeats its own
  words is no correction".
- A paragraph that is a row of marks is a scene break (asterisks, dashes) or the author's
  dotted line (dots): `ingest/mark_rows.py`; pipeline decisions, "A row of marks is a scene
  break or a dotted line". A new import writes it as a break with no text. The 340 such
  paragraphs in 18 older originals, and their 1,338 copies in levels and translations, are
  not rewritten: the page is given the mark when it is served, and the translator is no
  longer shown the row but has it copied into its answer, with every chapter's fingerprint
  computed as before. Readers: almonium-be (dotted line, one mark where two stand
  together), almonium-fe 44ce31e2, almonium-mobile 8f88b4e.
- A level is published only after its meaning check has read it as it stands, and the
  publishing sweep asks for a check nobody asked for (`publishing/gate.py`,
  `publishing/release_state.py`; pipeline decisions, "A level waits for its meaning check").
  Since the evening this holds for levels brought over from another Studio too.
- A chapter whose stored verdict was read in other windows than it is cut into today no
  longer fails its book's whole assessment (`adaptation_wording.judge_verdicts`). Three
  published levels could not be assessed after their reading-copy label came off (*Ein
  Hungerkünstler* B2, *The Age of Innocence* B2, *Vingt mille lieues* B2): four chapters
  in all, each read in two windows in October or November and one window today. Such a
  verdict does not stand, and that chapter alone is read again.
- A translation's page, alone or beside another edition, shows the original's scene breaks,
  each after the paragraph it follows (`publishing/scene_breaks.py`; pipeline decisions, "A
  scene break is shown in every edition"). None is written into a translation, so no
  fingerprint moved: 2,912 breaks in 191 translations of 59 books, all placed in a read-only
  run on production before the release. The web and mobile readers draw a break as three
  centred marks (almonium-fe 971ff962, almonium-mobile 8f88b4e, after e0f482b was reverted); the web reader had drawn
  it invisibly.
- A worker's number of places follows the load of its server and is no longer set by hand
  (`jobs/places.py`, `PLACES_BY_LOAD`; pipeline decisions, "A worker's places follow its
  server's load"). Sentence alignment runs on the first server too. Infra: the `*_places`
  numbers are caps now, `aligner_reserve` is new.
- A job on the plans queue that has to wait writes the wait down and the clock sends it
  (`jobs/waiting.py`, `WaitingJob`, migration `0097_waiting_job`; pipeline decisions, "A job
  that waits is a row the clock sends"). Five jobs asked Celery to run them again after a
  delay, a message a worker finishing its jobs at a release held for up to six hours: the
  source text check, a busy chapter reading, the two sentence adjudications and the
  alignment's Batch poll. Nothing was lost; they started late. A test refuses a delayed
  retry in any job that can be sent to the plans queue.
- A source of more than 120,000 words (`LONG_BOOK_WORDS`) gets a production only on the
  owner's yes: a tick on its page or `produce --long-book`; the factory leaves such a book
  on the shelf and names it on the dashboard (`productions/long_books.py`; pipeline
  decisions, "A long book is made only on the owner's yes"). 18 of production's 119 sources
  are over it. Os Maias: its B2 is finished off, no B1.
- A production's ticks are sent by a clock and no longer by the tick before
  (`productions/clock.py`, `manage.py production_clock`, the `clock` container; pipeline
  decisions, "A clock sends the ticks"). The release of 08:43 UTC stopped all sixteen
  productions for an hour and forty minutes: the earlier plans workers, told to finish
  their jobs, held every production's next tick as a delayed message and neither ran it nor
  gave it back. The ticks were sent by hand at 10:25. Now a process of its own sends each
  production under way one tick every thirty seconds, from the database; a tick no worker
  took within a minute is thrown away, and the quarter-hour pass logs an error and sends the
  ticks itself when productions were not looked at for ten minutes. Infra: the `clock`
  service of the studio's Compose file.
- A level closed by a failed probe stays closed when the writer, a judge, an auditor or a
  prompt changes (`adaptation_floor.ladder`; pipeline decisions, "A failed probe closes its
  level until a person tries it again"). It read as untried until now, and the next
  production ordered for the book, or the timer starting a held one again, bought the probe
  again unasked. Trying again is by name: "Probe B1 again" on the source's page, or
  `queue_probe(..., again=True)`. On production 18 B1 levels read as untried that way and are
  closed again; none was about to be probed by itself.
- A closed level can be written afresh by today's writer, by name: "Write B1 afresh with
  <writer> and probe" on the source's page, or `queue_probe(..., afresh=True)` (pipeline
  decisions, the same section). "Probe B1 again" takes the earlier writer's chapters and
  their verdicts, so after a change of writer alone it tried nothing new. The new probe
  passes over the chapters another model wrote, takes those today's writer wrote, and has
  the judges and the auditor read what is written; it costs a whole probe.
- Every handler that catches `Exception` was read for failures it could hide in paid or
  published work: 114 under `src/`, 26 in `lexicon/` (pipeline decisions, "The broad error
  handlers were read"). Three were changed. A measurement the database refused failed the
  ingest it was meant never to fail (`sources/tasks.py`, a savepoint of its own). Two checks
  the in-place passes ask (`note_pass.healthy`, `in_place.refused`) answered for the entry
  when a file of the program would not load, so a changed entry was written unchecked; they
  stop now (`repair_v4.PROGRAM_FAULTS`). The repair step knew a held gateway by the name of
  its class; it asks for the class.
- What starts a held book again reads a code and not the words of the hold's sentence
  (`jobs/causes.py`, `Cause`; pipeline decisions, "Why work stopped is a code, not words in a
  sentence"). A production records the causes with each target it holds
  (`outcomes[target]["causes"]`, `held_for`), and the one module that knows a job's words
  serves every reader and writer of them. Finished productions were given their causes by
  migration `0096_hold_causes`. Read only, the words and the causes agree on every held
  production and outcome: 1,146 and 3,000 on the laptop's copy, 1,190 and 3,115 on production.
- The second Codex account (`codex-family`) is Pro 100 again since 07:37 UTC, after both
  accounts had used up their week; its week is counted at $100 a month in the meters
  (`pricing.ACCOUNT_PLAN_MONTH_USD`), where it was $20. A call's stored cost does not depend
  on it.
- Production's ledger was given the fidelity audit answers of the 34 levels it keeps for
  readers (2,450 answers from the laptop, `working_copy._import_answers`): of their 2,152,687
  words, 318,245 are left for the auditors to read when the levels are worked on, where all
  of them were.
- The code is laid out by what it does (`docs/LAYOUT.md`). The `catalog` package held 120
  modules in one list and four files of 1,500 to 2,900 lines; 104 modules moved into thirteen
  packages beside it (`sources`, `levels`, `difficulty`, `translations`, `alignment`,
  `spellings`, `extras`, `dictionary`, `productions`, `publishing`, `storage`, `spending`,
  `jobs`), and `models.py`, `tasks.py`, `views.py` and `services.py` were cut by subject. No
  definition changed: the fingerprints of every function, class and statement match before
  and after, as do the 56 task names with their queues, the 290 routes, the models and the
  OpenAPI schema. Every task keeps the name it is queued under
  (`name="almonium_studio.catalog.tasks.…"`). The cut version (`INGEST_VERSION`) changed once,
  because `catalog/front_matter.py`'s imports are part of what it hashes. Paths in this file
  before today are the ones of their day.
- A book takes the chapters its passed probe wrote whichever model wrote them
  (`book_adaptation.probe_chapters`, `adaptation.DISCARDED_ADAPTERS = frozenset()`), and a
  pilot the judges' earlier versions assessed can be applied (`pilot_application`); pipeline
  decisions, "The rest of the places that named the model", which also records the places
  read and found right (a level's windows, glosses, a translation's title page) and the ones
  left (a failed probe, a mended paragraph, modernisation advice). Twelve passed probes on
  production were waiting to have their checked chapters written again.
- A translated chapter stands when another model carries the translation on
  (`ai_translation._chapter_request` without the model, `DISCARDED_TRANSLATORS = frozenset()`;
  pipeline decisions, "A translated chapter stands when another model carries the translation
  on"). A translation started again under another model was written from its first chapter.
  Counted on production: no unfinished translation was waiting on it.
- An editor's reading of a translation stands when its model moves to the next version
  (`translation_review._versions`, `DISCARDED_REVIEW_MODELS = frozenset()`; pipeline
  decisions, "An editor's reading of a translation stands when its model moves to the next
  version"). A reading counted for the model's name, so after the editors moved on
  22 December a corrected translation went to both again in full: on 24 December 436,000
  of the 2.37 million words sent to each had been read as they stand by both earlier
  editors, in 29 translations.
- A level's finished fidelity audit stands when its auditors move to their next versions
  (`fidelity_audit.stands_for`, `standing_audit`, `DISCARDED_AUDIT_MODELS = frozenset()`;
  pipeline decisions, "A finished fidelity audit stands when its auditors move to their next
  versions"). The model's name was part of what an audit was found by, so 83 levels on
  production (6.4 million words) with a finished audit of exactly their text read as stale
  after 22 December, and the next production of each would have sent the whole book to both
  auditors: about $283 at list price, $17 as the plans' share.
- A chapter is marked out of date only when its own words change
  (`chapter_projections.words_hash`, `made_from_these_words`; pipeline decisions, "A chapter
  is out of date only when its own words change"). The mark took in the book's fingerprint,
  the chapter's number and its title, so a book brought in again or a preface put in front
  marked chapters whose words had not changed; 1,444 chapters of the copies production keeps
  for readers would have been. `fill_chapter_words` tells the levels stored before which
  words they were made from.
- A level judge's answer stands when its model moves to the next version
  (`pilot_difficulty.stands_for`, `DISCARDED_JUDGE_MODELS = frozenset()`; pipeline decisions,
  "A judge's answer stands when its model moves to the next version"). The model's name was
  part of what an answer was found by, so the move to Opus 5.6 and GPT 6.2 sol on 22 December
  left 20,753 answers on production unfound; 1,408 of 2,217 chapters of the originals kept
  for readers and 443 of 815 of their levels would have been read again. Discarding a
  model's answers is now a name in a constant.
- The first server is given production's questions and book jobs first, and andromeda what
  it has no place for (`QUEUE_CONSUMER_PRIORITY`, `config/celery.py` `prefer_this_worker`;
  pipeline decisions, "The first server is given work first"). It runs book jobs too now, 6
  at once, and 20 questions (16 before; `almonium-infra` `studio.shared.reserve`). The one
  plan job that opens an uploaded file stays on andromeda (`LOCAL_PLAN_QUEUE`,
  `NEEDS_THE_STUDIO_DISK`). Before, the queue shared by free places, andromeda kept three
  questions in five and stood at a load of 7 to 19 beside a server at 1.
- Places moved from andromeda to the first server at the owner's word (`almonium-infra`
  a9f723e): andromeda 8 book jobs and 16 questions at once (12 and 24), the first server 10
  book jobs (6). Andromeda's swap had filled at the old numbers.

## 2026-12-24

- The first server lends 16 question workers to production (`almonium-infra` 483a009,
  `studio.shared.reserve.ask_places`; pipeline decisions, "The first server lends 16
  question workers"): one container there takes the `asks` queue through an SSH tunnel and
  writes to andromeda's database, with plans signed in again on that server. "Prod Pipeline"
  has `reserve_only` to bring it to production's image or a new number of places without a
  release.
- The question "which senses can these words have" (`catalog/sense_candidates.py`, the
  dictionary service's `SenseCandidateStore`) no longer reads `lexeme.spellings`: another
  spelling is already an alias of its entry, and that part cost the service 400 ms a question
  whatever was asked (10 words: 351 ms to 1 ms; 500 words: 1,446 ms to 21 ms, on the live
  dictionary, the same rows for five sets of words). Found when the dictionary's database
  stood at 1.9 cores on the first server after the studio had left it; the other cause, two
  foreign keys without an index, is fixed in `almonium-lexicon`.
- On its own server the studio runs 12 book jobs and 24 questions at once (`plan_places`,
  `ask_places` in `almonium-infra`; 4 and 8 before), at the owner's word, from what a place
  measured on andromeda (pipeline decisions, "On its own server").
- The studio runs on a server of its own, andromeda, since this day
  (`ssh almonium@130.61.85.26`; `almonium-infra` README, "Moving the studio to another
  host"): its database, queue, workers, plan sign-ins and the dictionary's writers and timers
  moved together, and a push releases there (`prod-pipeline.yaml`, `host`). The backend and
  the dictionary service stay on the first server and are reached over HTTPS. The jobs
  waiting in the old server's queue were carried over message by message, so nothing queued
  was lost.
- A level or a translation is made from a reading copy (pipeline decisions, section of that
  name). Production keeps most originals as reading copies, and the only working copies, the
  laptop's, are older than the library: of 32 sources compared, 2 read the same. So nothing is
  imported: a production, a probe, a pilot and their judges read the source and leave it as
  published (`PipelineRun.reads_its_edition`), the source step takes a reading copy's
  level as published (`reader_copy.published_level`), and prepared lists name
  reading copies. `import_working_copy` refuses to put an archive's words over a reading
  copy that reads differently (`--replace-text`).
- The same evening, of the 33 productions started from reading copies, 3 were held. The
  source step asked for every chapter's level and held *A Tale of Two Cities* for a preface
  put back that day; it now asks for the book's level only (8 of 88 reading copies have such
  a chapter). A level ordered from an edition that is not lined up with its original is held
  at once and its probe is refused (`book_adaptation.STANDS_ALONE`; the French
  *Frankenstein* a translator made had a probe bought before the book could fail).
- A production takes a level that is a published reading copy as done and goes on to the
  level below (`production._levels`); it used to send the judges to it, which a reading copy
  refuses (*The Memoirs of Sherlock Holmes*, B2 held and B1 not attempted).
- The French *Die Verwandlung*: the GPT models refuse it, whatever they are told (pipeline
  decisions, "What the first evening showed"); on the owner's word Opus 5.6 wrote it, the
  usual editors read it, 25 corrections, signed off.
- The studio can run on a server of its own (`almonium-infra`, "More than one host"): it asks
  the dictionary service for senses over HTTPS (`LEXICON_URL`, `LEXICON_SECRET`) wherever
  that is set, production included, and a dictionary that is away is waited out by the jobs
  that look words up (`sense_candidates.DictionaryAway`, as a database that is away was
  before). Both ways gave the same rows for 51 words of four languages that day.
- A plan call cut off with its worker is counted (pipeline decisions, "A call cut off with its
  worker is counted"). Each call is noted while it is made (`cut_off.in_flight`, table
  `PlanCall`); one that has not returned after 75 minutes (`cut_off.longest_call()`) is kept as
  lost, and the ledger row it left "submitted" is dated (`AIRun.cut_off_at`). The spend guard
  lists them by day for a week with what they had sent and is red from
  `CUT_OFF_ALARM_CALLS` (10) in a day.
- The part that failed is asked again, not the whole (pipeline decisions, section of that name;
  the owner's rule after the six refused translations, and an audit of the core the same day):
  - a plan that refuses or a network that is down during a translation makes the language wait
    and fails no chapter (`ai_translation._wait_for_the_plan`; 42 of November's 77 refused
    translations were this);
  - a reading of rewritten chapters has its own two starts (`review <language> after <n>
    rewritten`);
  - a step's errors are counted in a row (`production.BROKEN`), and the hold "kept breaking"
    (`BROKEN_HOLD`) is started again by the dashboard's button;
  - held books are started again one by one (`requeue_held`): on production eight of thirteen
    had a source with no working copy and stopped the rest;
  - a probe or a level's writing left by its worker is closed after `production.STALL`
    (30 minutes) by the step itself and started again as an interruption
    (`production._left`); the probe touches its row while it lives;
  - a book started again does not buy a window it already has in halves
    (`queue_pilot(settled=BLOCK_ID_ERROR)`);
  - a level's auditors are sent the changed paragraphs of a chapter, not the chapter
    (`fidelity_audit.read_by_all`, `CHANGED_ONLY_NOTE`), and findings on the rest are kept;
  - a judge's reading of a level is kept by window (`pilot_difficulty.window_hash`,
    `WINDOW_READING`), so a changed paragraph has only its window read again, and a chapter
    written from a pilot keeps the pilot's readings; readings made before are still found;
  - a translation's reading level keeps the good ratings of a batch and asks about the missing
    passages only (`translation_cefr.FOLLOW_UPS = 2`, `FAILED_CALL_WAIT = 300`), and a failed
    assessment is started again (`assess <language>`);
  - a translation's title page is written before its chapter descriptions, and a chapter that
    fails is asked once more and then left out (`metadata_translation.CHAPTER_ATTEMPTS = 2`,
    `RETRY_MISSING_AFTER = 1 day`, `RETRY_MISSING_FOR = 7 days`);
  - a heading or verse line the adapter touched is put back and the window kept
    (`adaptation.RESTORED_PROTECTED = 3`), and a window that got no answer in time is asked
    over its halves (`cli_calls.NoAnswerInTime`, `book_adaptation.SPLIT_ERRORS`);
  - a probe with one chapter of three a level above reads two more and lets one in five
    through, as the book's gate does (`adaptation_floor.EXTRA_SAMPLE = 2`); measured: 24 of 43
    failed probes had failed on exactly that;
  - the source check takes out the small items it is sure of and leaves only what would pass a
    tenth of the book open (`source_check.MAX_SHARE`).
  Measured and left alone: answers that do not fit their schema (none in 394 retried calls in
  seven days), the purge of a level not reached (seven in two months, none on one chapter),
  stopping a probe early ($2.34 in all).
- A release no longer stops a book, and neither does one bad answer (pipeline decisions, "A
  release, a bad answer or a lost lock no longer stops a book"). A start that follows a job cut
  off by its worker is counted apart from the two a step has (`production.INTERRUPTIONS = 10`);
  a judge's reading left by a dead worker is free after five minutes, not 45
  (`pilot_difficulty.ABANDONED`); a production the janitor closed is started again by the
  meter's timer (`requeue_held(interrupted_only=True)`, closed within
  `production.RESUMED_WITHIN`); a judge's answer in another language is asked for once more
  (`chapter_analysis.LanguageRejected`); Portuguese or Spanish read as Galician is settled by
  the second detector (`output_language.GALICIAN_NEIGHBOURS`).
- A sentence-linking job cut off by a release goes on in the next aligner
  (`align_edition_sentences`, `acks_late`; `run_alignment(taken_over=True)`). Its message was
  thrown away on pickup, so the run said "running" with nobody on it, kept every text change of the
  book waiting, and was closed hours later without being started again: eight pairs on
  24 December. The paragraphs already linked are kept.
- A production's tick claims it with a row that ends by itself (`ProductionTick`,
  `production.TICK_CLAIM`), in place of a PostgreSQL session lock that PgBouncer's transaction
  pooling left behind: the production of *Os Maias* could not be moved for 25 minutes.
- A push releases production only when it changes what the image is built from
  (`prod-pipeline.yaml`, `paths`): docs, tests, `lexicon/` and `calibration/` alone release
  nothing. `almonium-infra` `e3cb46e`: every release starts its own plans worker and the earlier
  ones finish their jobs, three at a time (`plans_finishing_max`).
- The words our published books use and the dictionary has not are listed every night for the entry writers
  (`lexicon/book_list.py`, `manage.py book_spellings`, `lexicon/host/list-book-words`): no model, headwords only,
  18,377 words in five languages on the first count. German is looked up in the German Wiktionary too, and its
  transparent compounds are not queued; Portuguese is held for its old spellings. See `docs/LEXICON.md`, "The words our
  books use".
- A production waits for a step that is still being worked on: `STEP_TIMEOUT` (3 hours)
  counts from the last answer a model gave for the step's edition, not from the step's start,
  and `STEP_LONGEST` (24 hours) is the most any step is waited for. A long book's reading was
  held part read and asked about again a day later.
- A reading or a translation whose worker stopped is started again once, when the job itself
  would take the run over (45 minutes), not every half minute from 30 minutes on: those
  starts did nothing and used up the two a step has, then the ten of an interrupted one.
- A translation names the model that wrote it. Chapters taken from another run name that
  run's model in their blocks, a tier given another model no longer renames the runs made
  before, and the translator the editors are ranked against is the translation's own run.
  The six carried translations name gpt-6.1-sol (12 runs and 21,126 blocks put right on
  production).
- The six translations that stood failed are written from the chapters paid for in November
  (`carry_translation`, `catalog/carried_translation.py`): the answers are read out of the
  laptop's ledger by paragraph and held against production's text as it stands, 21,126
  paragraphs in 558 chapters, none left to ask on the words alone. Respelled German, other
  quotation marks and the recut paragraphs of Os Maias keep their answers; both editors read
  each translation before it is published (pipeline decisions, "Chapters written in another
  Studio are carried by paragraph").
- No text of an imported file is left out in silence: the words of the file are compared with the
  blocks made from it, and what no rule placed is kept as a paragraph and logged as an error
  (`ingest/completeness.py`). Mended with it: clock times and sums in tables, verse with an
  element to a line, a stanza in one table cell, the lines between the lines of a TEI song, and the
  title page beside a table cut by size.
- The passages fourteen books had lost at import are back in every edition of them, light copies
  too. A passage put in has a kind now (`text_cleanup.Passage`).
- A reader new to a book starts at the story on the web and on mobile: the page data mark front
  matter (`front: true`), the backend passes it on and both readers start behind it.
- A preface a book lacks can open it as front matter, in every edition at once
  (`text_cleanup.Cleaning.opening`); a front or back chapter nobody has read no longer makes a
  level count as unjudged.
- A paragraph that the source file lacks can be put into a finished book, in every edition at
  once and without paying for the rest again (`text_cleanup.Cleaning.inserts`); the new
  paragraphs go to both editors. Made for six paragraphs of *Le Rouge et le Noir*, chapter XI.
- A paid chapter of a translation is found by what was asked, whichever run asked it
  (`ai_translation._chapter_request`, `_paid_before`). A run is named by the whole source, so
  a page cleaned out of a book or one paragraph mended used to cost every chapter again; now
  only the chapters whose own paragraphs changed are asked for. A chapter taken from a run
  that stopped part way brings its tokens along, once.
- The laptop's ledger is put right for the translations counted more than once: 52 rows,
  $73.09 to $14.54, each keeping what it said before under `recounted` (pipeline decisions,
  "A translation started again was counted again").
- A translation started again no longer counts its kept chapters again. The ledger added the
  tokens of every kept chapter at each start, though nothing was asked: Buddenbrooks stood at
  eleven times what was paid, and November's translations at about $60 too much. This
  corrects the figures given earlier today for the refused translations, $47.82 in the ledger
  and $12.43 counted once (pipeline decisions, "A translation started again was counted
  again"). The ledger's old rows are left as they are.
- The spend guard says what the day paid for answers that were refused, by kind of work, and
  turns red from a dollar (`spend_guard._refused`, `REFUSED_ALARM_USD`).
- A translation held because a check refused a chapter says which chapter and why, where it
  said only "was started 2 times and did not finish" (`production._refused_chapters`).
- Every translation is read by both editors and corrected before it can be published, whoever
  ordered it. Until now one marked itself ready when its text was written, publishing asked for
  nothing else, and 117 serious mistakes the editors had found stood in 12 published
  translations (`translation_gate.translation_blocker`, `production.check_translation`, the
  timer's `check_translations`). What happened and the rules that came of it:
  [POSTMORTEM_TRANSLATIONS.md](POSTMORTEM_TRANSLATIONS.md).
- The spend guard no longer loads the ledger. The database hashes the payloads and returns
  only the calls asked more than once (`spend_guard._asked_again`): 47 seconds and 171 MB on
  the laptop's 394,323 calls, where the morning's run had taken 13 GB, with the same numbers
  to the cent. Production, where the books are made and the guard had never run, now makes
  the day's report from the planner's pass (`factory_tick`, `record_if_due`). A window that
  failed for good long ago no longer keeps the line red: "re-asked" counts the last day.
- A correct translation is no longer refused for reading like its source. A Spanish paragraph
  of Quincas Borba and one of Os Maias, full of Portuguese names, were read as Portuguese and
  refused both finished books; a lone paragraph read as the source language is now refused
  only when a second detector choosing between the two languages agrees
  (`output_language._is_rather`). Both books' stored answers pass in full; 5,215 untranslated
  paragraphs of 26 language pairs are all still refused. Why the translations of November
  were refused, in numbers, is in the pipeline decisions.
- Prose is no longer read as verse. Os Maias had come in as 4,572 "stanzas" (86% of the
  novel) with 667 paragraphs cut in two at page numbers, which is why its B2 failed on a
  protected block. Where a container of loose text ends a line with `<br>`, a newline is now
  only layout, and a page number between two lines ends neither a line nor a paragraph
  (`ingest/common.py::loose_paragraphs`, `is_page_mark`). Of 110 stored EPUB originals read
  both ways, 102 read as before and seven differ in a title page, a contents list or a line.
- A novel that still comes out as verse is `unreadable` (`catalog/source_shape.py`,
  `VERSE_PROSE_WORD_SHARE` and three more): a download takes the next library's text, and a
  file handed in waits in review with `source_unreadable`.
- `manage.py mend_paragraphs <original>` recuts a stored book and every edition made from it
  as its file reads today, without changing a word or asking a model
  (`catalog/paragraph_mend.py`; `text_cleanup.Cleaning` gained `kinds` and `joins`). A
  clean-up now also carries the readings of a translation's level
  (`_carry_translation_level`). Numbers in the pipeline decisions.
- Os Maias was mended on production with it (02:09 UTC): 4,572 "stanzas" are 28, 688 cut
  paragraphs are whole, in the original and its German, English and French; every edition has
  the letters it had, its status and its open findings. Three publications and the sentence
  links of the three pairs followed by themselves. It cost 259 plan calls of the sentence
  adjudicator, which asked again about 2,772 stretches whose lines had been joined; the
  answers it had are not carried (pipeline decisions, same section). The B2 is not written yet.
- A minor finding both auditors stand behind is put right as a serious one is. Where its correction
  does not fit the text, was never given, or its words cannot be found as one piece, the adapter
  rewrites the paragraph with the auditors' wording beside it, and the chapter is read again
  (`production._settle`). Until now only serious ones were; 187 agreed minor findings in 72 finished
  editions had stayed open for an editor who does not exist. A paragraph is rewritten once for its
  minor findings and once for its serious ones, and minor findings alone never use the last of the
  five rounds. Advice that is no text ("Use 'gone'") is kept with the finding (`evidence.advice`).
- Translation review: a paragraph is read once as it stands. A chapter that changed after its
  reading sends both editors the changed paragraphs only, and their findings in the others are
  kept (`translation_review.read_by_both`, `_keep_findings`). The whole chapter went back
  before: 2,755 of the GPT editor's 10,330 readings in the laptop's ledger, USD 36.83 of
  USD 121.00, for text of which 5.3% was new. No prompt or review version moved, so nothing
  read is read again. Why the review costs what it does, and what was left alone, in the
  pipeline decisions.
- The finished editions got the same once: 245 paragraphs in 85 editions of 71 books were put right in
  place, 196 of them rewritten and read again by both auditors, 39 where an earlier correction had
  left a doubled word, a stray full stop or a note to the editor in the text. Nothing was judged again.

## 2026-12-23

- Portuguese levels: only the turns of phrase a level wrote itself are counted; the ones its
  author has in the same paragraph are his (`spelling.evidence(theirs=...)`). A level with
  fewer than 15 of its own says its author's Portuguese like its original, unless what it
  wrote goes the other way (`catalog/spelling.py::follows`). O Cortiço B2 was not rewritten:
  its eight European turns were Azevedo's own. It and Iracema B2 say `pt-BR` now. Measurements
  in the pipeline decisions.
- Dictionary checker: `repair_v4.BACKEND_VARIETIES` has `ar-EG` and `sw-KE`, which the
  dictionary service has accepted since its `b8d492a` of the same day; until now the checker
  called such a variety a fault and its rule took it out of the entry. The test that holds the
  two lists together looked for the service one folder too high and was skipped on every
  checkout; it reads the repository beside this one now and runs.
- Every level and translation writer is told which form of the language to write: British or
  American English, today's German, Brazilian or European Portuguese (`spelling.writer_note`).
  The line is added to each request as it is sent and is not part of the saved prompt, so no
  prompt version moved and nothing that waited is made again: the thirteen books with a passed
  probe keep it, and a paid chapter is found as before.
- Portuguese: what we write is Brazilian and a level follows its author (the owner's
  decision). A Portuguese text of ours says `pt-BR` or `pt-PT`, counted by "está fazendo" and
  "está a fazer"; an original says what its author wrote and is not counted. A text of ours in
  the other Portuguese is a review item, and `manage.py rewrite_variety` puts it right where
  it stands: the translation writer edits it paragraph by paragraph, every paragraph must keep
  its sentences and punctuation, and the change goes through the clean-up, so nothing of the
  book is paid for again. Measurements and the trial of two models in the pipeline decisions.
- Run on production the same evening: the Portuguese translation of Jenny is Brazilian (1,890
  of 2,858 paragraphs changed in 5,804 places, none refused, 59 calls on the plan), the five
  Portuguese originals say what their author wrote, and eleven Portuguese editions were
  published again with their label. `rewrite_variety --matching <pattern>` takes a second look
  at the paragraphs that still have a word of the other side (`menina Winge`).
- A correction that would break its sentence is no longer written in. Auditors quote a few words
  and write their correction for more or fewer than those, which left "But But she began to
  fear" or an editor's note in the text of some forty paragraphs. The correction now takes the
  words the quote left out ("But", "She had"), and one that would still repeat a word, begin a
  new sentence inside another, or leave dots where words are missing stays an open finding for an
  editor, or for the adapter if it is serious (`fidelity_audit.misfits`). Measured over all 12,808 corrections written in so far:
  50 are placed better, 101 are held back. Nine doubled words were taken out of nine books in
  place, with every paid reading kept.
- German texts go to today's spelling (`dass`, not `daß`; `jedes Mal`, `irgendetwas`, `heute
  Abend`): a table of 792 words and phrases made from the library's own German books and checked
  blind by a second model, the same in-place mend as for English (`mend_spelling --original` for
  an original, `--language de` for the rest, `--undo` to take it back), a review item on a
  German original printed before 1996, and the model's German held to today's spelling as it is
  taken in. Almonium is told `de-1996` or `de-1901`. What depends on the sentence (`im
  allgemeinen`) stays as printed. Measurements in the pipeline decisions.
- The German run on production found two things, both fixed: `um so` is joined only before a
  real comparative (not in `um so schwer geprüft zu werden`), and the words of a text typed
  without ß (`heisst`, `Füsse`; In der Strafkolonie) are in the table, 57 rows of a kind of
  their own (`ss`).
- GPT judges a level with a note of its own: raise the level when new words come so often that the
  reader loses the story, not because some can be listed. It had read eight of ten B1 texts as B2.
  A chapter it had already read at the target is not read again. Measurements, with Gemini tried
  as a judge, in the pipeline decisions.
- The contents of a long book (`public/editions/{slug}/chapters/`) answer in half a second: *Os
  Maias* took 2.3 s, *Buddenbrooks* 1.3 s, now 0.5 s and 0.4 s, measured on the server. The
  request loaded the book's text twice, with columns nobody read, and wrote each analysis window
  out again for every block added to it; it reads the text once and adds the sizes up. The cuts
  and the hashes are the same (compared over 220 published books), so no reading was lost.
- A level of a book that spells both ways is written in the English its author wrote (the
  work's `original_variety`), American only where nobody knows; until today it was always
  American. `mend_spelling` holds finished levels to the same rule, and `--undo <slugs>` gives an
  edition back, letter for letter, the words it had before its spelling was mended, from what
  the clean-up kept.
- An original whose spelling we changed says so (`Edition.spelling_updated`, migration 0087):
  Almonium is told as `spellingUpdated`, and the web and mobile book pages say that the spelling
  was updated and no words were changed. Backend `3a6f9cf5`.
- A chapter is marked front matter, story or back matter by where the source check found the
  story, not by its title, and the mark of a finished book can be corrected in place:
  `manage.py chapter_roles` (a preview; `--apply`) changes the original and everything made
  from it, adds the book's estimate up again from the stored readings and asks no model. The
  guess from titles no longer takes a first chapter named after its book for a title page.
- The source check at import is shown every block of a book's first and last chapters and every
  short line below a picture. It had been shown only the edges of them, and nine cleaned books
  kept the first half of a publisher's or transcriber's list, six kept picture captions.

## 2026-12-22

- The lexical step counts every headword of an edition with its frequency rank and says how large
  a vocabulary covers 95% and 98% of the text (artifact `word_counts`, migration 0083). It travels
  with the reader copy and goes to Almonium as `vocabulary`; the web and mobile book pages compare
  the editions of one language. `manage.py count_words` counts the books made before it.
- A new judge of levels no longer bars a published adaptation from being published again when its
  text has not changed, nor a signed-off one from being published at all: 23 finished levels of
  October that had waited since then can go live.
- `manage.py cut_chapters` takes whole chapters out of an original and every level made from it
  without a model; *El sombrero de tres picos* lost its school editor's English matter, 12 of 52
  chapters and 42,000 of 68,000 words. A bundle whose chapters were renumbered now lands.
- Printed line numbers ("1-15", every fifth line of a school edition) are dropped at import like page
  numbers, and `clean_page_markers` takes them out of finished books and their levels: 654 in *El
  sombrero de tres picos*, none elsewhere.
- A level follows its original's title when that is corrected; 15 had kept the title of the file, most
  of them an English one ("The Golem" beside "Der Golem").
- Every English edition says whether it is spelled the British way, the American way or both
  (artifact `spelling`, migration 0084, from a table made from VarCon; no model). A text taken in
  shows it among its import notes and is never respelled; Almonium is told as `spelling`, and the
  web and mobile book pages show it. A level's chapter and a translated chapter are respelled as
  the model's answer is taken in: a level follows its original, American where the original is
  mixed, and a translation into English is American. `manage.py measure_spelling` labels the
  books made before it. Text already stored is unchanged.
- A British printing of an American book, or the reverse, is a review item when it is imported
  (`spelling_source`). One small question a work, of public English originals only, records the
  form of English the author wrote in (`Work.original_variety`, migration 0085); a text clearly
  spelled the other way waits in review until an editor keeps it or another source is imported.
  `manage.py ask_original_variety` asks the books imported before it.
  Asked of the 60 English originals: seven have the item (Gatsby, White Fang, The Age of
  Innocence, The Four Million and The Scarlet Letter are British printings; Black Beauty and The
  Jungle Book American ones).
- `manage.py mend_spelling` holds a level or translation that spells both ways to one spelling
  where it stands, through the clean-up of finished books: nothing is read or judged again, and
  a book whose editions would not stand exactly as before is left alone. A preview unless
  `--apply`. A signed-off level that waits to be published keeps its sign-off when a clean-up
  files its readings under the new text.
- What Studio writes in English is held to one side's everyday words with its spelling: `toward`
  or `towards`, `while` or `whilst`, `learned` or `learnt` (`processing/everyday_en.tsv`, 15 rows,
  each judged twice). No label counts them and no text taken in is changed by them.
  `mend_spelling` now looks at every English level and translation: one that is a single
  spelling keeps it, so a translation that is British all through stays British.
- `manage.py mend_spelling --original <slugs>` puts a printing from the other side of the ocean
  back into the spelling its author wrote, where it stands, and its levels follow; nothing made
  from the book is paid for again. Only for an original with the `spelling_source` item.
- A new public book is asked once whose text it is (`source_check`, migration 0086, Sonnet 5.6 on the
  plan): title pages, introductions by others, advertisements and digitisers' notes go before
  anything is made from the book; what the model doubts waits for a person. Productions wait for it.
- `manage.py clean_source` takes the same out of finished books, in the original and every level and
  translation at once, and files every paid result under the new text. `cut_chapters` runs on it and
  no longer refuses a book with translations.
- Marks in the words (`_so_`, `#so#`, "celui- là", soft hyphens, "(retour)") and first letters that
  were pictures ("ITHIN a short walk") are put right at import, and in finished books with `--marks`.
- The laptop's sync is switched off: production holds the one library and chooses covers itself
  (`docs/SYNC.md`).
- Every Claude seat moved from Opus 5.5 and Sonnet 5.5 to 5.6 (migration 0082 changes a new
  writer's default). Google's plan serves no 5.6, so its Claude writer stays on Opus 5.5.
- Queries no longer keep a cursor on the server: PgBouncer hands the connection to someone else
  between two fetches, so `.iterator()` outside a transaction failed on production alone.

## 2026-12-04

- The service is Almonium Studio, everywhere: the repository `almonium-studio`,
  the package `almonium_studio`, the image, `studio.almonium.com`, the settings
  `ALMONIUM_STUDIO_*`, the signing headers `X-Almonium-Studio-*`, and in infra
  the role, the containers, the database and the vault keys. Before, each had
  `books` or `book-processor` in its place; nothing answers under the old
  names. It makes the books, answers the dictionary writers' AI calls and runs
  them from its dashboard. Kept: the Modal app `almonium-books-embeddings` and
  the backup repository `almonium-books-laptop`.
- Entry generation lives here: `lexicon/` (the writers, prompts, checks, ingest, publishing,
  repair, status, the entry schema, their tests) and `docs/LEXICON*.md` came from the backend
  repository on 4 December 2026. `LEXICON_BACKEND_DIR` is gone; `LEXICON_CHECKOUT_DIR` (this
  checkout by default) says where the host runs them. One word list a language,
  `lexicon/headwords/all-<lang>.json`, replaces the 218 old lists.
- Cover decisions are kept (`CoverDecision`, migration 0065) and the sync pushes them to the
  deployed studio, which tells production's API and staging's without asking a model.
- The Entries page's publish targets are `local` and `dictionary` (the deployed
  dictionary service); `staging` and `prod` are gone, with the rule that staging
  goes first (migration 0064 renames the stored runs).
- The Oracle server sums its written entries for production's Entries page
  (infra `almonium-lexicon-status.timer`, `LEXICON_STATUS_FILE`).

## 2026-12-03

- The plans popover became a dashboard entry, "AI on this machine": the
  accounts this environment can call itself, grouped by provider, each group
  with one switch, Off / In order / Balanced (`plan_pause.switch_off`,
  `switch_on`; Off pauses every account of the provider with the note
  `SWITCHED_OFF`). The meters in the page heading open it.
- An API key is one more account of its provider, added on that entry
  (`catalog/api_keys.py`, `ApiKeyAccount`, migration 0062). For Claude the
  same CLI makes the call with `ANTHROPIC_API_KEY` set. A key is asked after
  the plan accounts, in Balanced too; its calls are recorded at list price
  (`pricing.plan_priced`); it stops for the month at its budget (default
  entered on the form: $200) and is paused when the provider refuses it
  (`api_keys.REFUSED`). The key is stored encrypted under a key derived from
  `SECRET_KEY` and listed by its last four characters. New dependency:
  `cryptography`. Measured: with an empty Claude folder and a key that has no
  credit, the CLI answered `Credit balance is too low` as JSON, cost 0.
- The dictionary's writers ask through the gateway (backend:
  `claude_code_writer.py`, `seat_writer.py --for-dictionary`), so the gateway
  chooses their account and a provider switched off stops them. A request
  may say `prompt_cache` to keep Claude's prompt cache on
  (`outside_calls._body`, `ClaudeCodeProvider._ask`): a writer reads 19,287
  tokens of its rules back from the cache on each word, about a third of the
  word's cost without it. Measured: two entries written this way on the
  laptop, cache read as before. An account's "in use: entries" now comes from
  those calls (`plan_meters`, purposes beginning `lexicon`). Writers already
  running keep calling their own account until they are restarted.
- A request from outside can be handed to the plan workers instead of
  starting the processor for it: `POST /api/v1/internal/ai-requests/` (the
  request `manage.py ask` takes, the publisher secret in
  `X-Almonium-Studio-Secret`) answers 202 with an id, and
  `GET /api/v1/internal/ai-requests/<id>/` says `queued` until a plan worker
  has answered it (`OutsideRequest`, migration 0063,
  `tasks.answer_outside_request` on the `plans` queue,
  `outside_calls.queue`). Measured on the laptop with twelve writers at work:
  `./plan-manage ask` took 17 seconds to start before any model was asked.
  `LEXICON_GATEWAY_URL` (empty by default) puts that address in a writer's
  environment file; setting it restarts the running writers, so it is left
  off until the owner turns it on.
- The Entries section says where the entries were written ("Written on: the
  laptop … · the Oracle server …"), from the machine each entry's record names
  (`lexicon_status.MACHINE_NAMES`).
- The Entries section shows what became of the written entries the schema does
  not allow ("Broken entries"): how many a rule mended, how many a small call
  amended, how many were written again, and each word that is not in the
  dictionary with what is wrong with it. The numbers are the backend's
  `repair_v4.py`, carried in the status file (`lexicon_status._repair`).
- `LEXICON_PUBLISH_TARGETS` names the backends a machine's Entries page
  publishes to: `local` by default (the laptop no longer offers staging and
  production), `staging,prod` on production, where a press sends everything
  again and the bar says the server publishes by itself, none on staging.
- A deployed processor's host can run the dictionary's publish passes:
  `manage.py lexicon_writers --publishes-wanted` prints the ones asked for on
  the page and `--publish-report` records how one went, or a pass the host's
  timer started by itself (`lexicon_writers.publishes_wanted`,
  `record_publish`). The Oracle host publishes new entries to staging and
  production every quarter of an hour this way.
- `ASK_QUEUE` names a queue of its own for single questions from outside
  (`answer_outside_request`), so a dictionary word does not wait behind a
  book job on `plans`. Production sets `asks`, served by its own container,
  one to four processes as the queue grows. Unset, the plan workers answer
  them as before (the laptop).
- A deployed processor's host can run writers: `manage.py lexicon_writers
  --desired` prints what the Entries page wants of each writer and `--report`
  takes what the host found (`lexicon_writers.desired`, `record`). Infra's
  host program reads one and writes the other every two minutes, since the
  containers cannot start anything on the host.
- A schema place that takes two types (`"type": ["string", "integer"]`, the
  dictionary's `Person`) is sent to the Claude CLI as `anyOf` of one type
  each (`claude_code_provider._one_type_each`). On the Oracle host the CLI
  refused the entry schema: `strict mode: use allowUnionTypes`; the same CLI
  version (2.1.334) takes it on the laptop, cause not found. The rewritten
  schema passed the validator on the host and returned a valid entry on the
  laptop.
- `COVER_JUDGE` left empty means no cover is judged in that environment.
  Production set it so (infra): with plans named there on 2 December it
  queued 98 cover judgements the laptop had made already; 17 ran before the
  accounts were paused and the other 81 were taken off the queue.
- Infra: a books deploy no longer cuts a plans job off. The previous slot's
  `plans` container is told to stop, finishes the job in hand (up to six
  hours) and is removed when it exits.

## 2026-12-02

- Production can make the levels of the books its own readers open, without the
  laptop (infra: a `plans` worker and a `planner` loop in production's books
  stack, on the Codex and Claude sign-ins kept on that host).
  `factory._take_own_opened_book` queues a production on an edition opened in
  this environment, with nothing pulled or promoted; the ready adaptations are
  published by the usual sweep, and the judged level replaces the stand-in by
  itself (`release_state.rated_since_arrival`: the last publish run is marked
  `as_arrived` and the edition has a level now). `FACTORY_WANTED_QUEUE=false`
  keeps such a factory from the wanted queue. Tiny calls to
  `claude-opus-5-5`, `gpt-6-astra` and `gpt-6.1-sol` answered from the books
  image on that host; no production has run there yet.

## 2026-11-28

- A ready edition is published by itself on each sync pass (on by default, a
  switch per environment on the dashboard), and the sync carries it to the
  other environments. Publication's own gates still hold it back; an edition
  unpublished by hand stays down (`Edition.keep_unpublished`, migration 0060),
  with what was generated from it. Of the 36 ready editions here, one had been
  taken down by hand and 35 wait on their gates, so turning this on published
  nothing.
- The published library is kept in step between the laptop, staging and
  production (`catalog/sync.py`, `docs/SYNC.md`, migration 0059). Every 15
  minutes each environment compares the fingerprints of its published public
  editions with each peer's against what they last agreed: it pulls what only
  the peer changed, pushes what only it changed (the laptop, which nobody can
  reach) or lets the peer pull it, flags what both changed, and removes a copy
  a day after a peer removed it. The fingerprint leaves out what each
  environment keeps for itself, so a copy that landed unchanged fingerprints
  as its origin; it is cached per edition (Bleak House takes ten seconds).
  The top bar shows the sync's state, the dashboard has a panel with each
  peer's last pass, conflicts and held removals, and the Removed books page
  can keep the other copies of a removal. Removals made before this do not
  spread. `manage.py sync_peers [--dry-run] [--every 900]`,
  `./plan-service install-sync` for the laptop's timer; almonium-infra runs a
  `sync` service per slot and gives production staging as a target.
- Live fetches that never got a text are removed
  (`services.clear_abandoned_live_ingests`, called when the next live text is
  asked for): fetched live, download failed, never published, no paragraph
  stored, failed more than a day ago (`ABANDONED_LIVE_INGEST_AGE`). The work
  goes with its last edition. Each try a reader made had left an empty edition.
- A book a reader opened as it arrived gets its levels by itself
  (`factory.start_live_levels`). Such a book is on the shelf where the readers
  are with a stand-in level and no adaptations, and nothing there may spend
  the plans. That environment's export listing now marks it
  (`awaiting_levels`, with each entry's `language`): fetched live, published,
  no level, no job still running. A factory tick on the host reads the listing
  of each target in `FACTORY_LIVE_FROM` in turn (comma-separated names,
  `FACTORY_PROMOTE_TO` when unset; one that cannot be asked is passed over) before the wanted queue, pulls the first marked
  edition it has not tried (the same edition, so the text and readers' places
  stay), and queues a production of `FACTORY_LEVELS` that promotes and
  publishes back. One book a tick; a live production counts toward
  `FACTORY_MAX_PRODUCTIONS` (`factory.live_under_way`, the run's
  `summary.origin` is `live`); a book tried once is not tried again by itself.
  Promotion with publication now publishes an edition already on the shelf
  again when what landed changes what Almonium is told
  (`promotion.queue_publications`, `tasks.publication_stale`), which is how the
  stand-in level is replaced. Not yet run against a real opened book.
- A source file whose paragraphs are the lines of the print is refused at
  download (`source_shape.unreadable`, `tasks._unreadable`): the next text
  among the request's `fallbacks` is taken, the edition fails with the reason
  when there is none, and Almonium is told the file is `suspect`. Sklepy
  cynamonowe had been published from Gutenberg 8119 as 2,460 paragraphs of 69
  characters, 5% of them ending a sentence, and its B2 probe was paid for on
  those fragments. Of the 120 stored originals the rule refuses that one; the
  nearest other has paragraphs past 144 characters, 95% of them ending a
  sentence. The shape metrics now carry `paragraphs`, `long_paragraph_chars`
  and `sentence_end_share`.
- Wolne Lektury texts come in as the author's alone
  (`ingest/wolne_lektury.py`): the notes the library's editors wrote go, and
  their numbers out of the text and the titles ("Pomona1 z ognia dnia
  rozżagwionego2", "Pan175"); only notes marked `[przypis autorski]` stay.
  In a collection each work is one chapter under its own title, its numbered
  sections inside it and its subtitle joined to the title. Dry run on the
  library's Sklepy cynamonowe: 15 chapters, 347 paragraphs, 99.7% ending a
  sentence, where the same file gave 19 chapters ("1", "2", "3" for Sierpień),
  350 note blocks and a note number in 161 paragraphs. No Wolne Lektury text
  is stored yet.
- Dry runs of the Polish books to come found three more things the adapter
  now does. The author's own notes stand as footnotes under their paragraphs,
  without numbers (W pustyni i w puszczy: 57 of Sienkiewicz's, "Szlachetna26
  Fatma" in 46 paragraphs). A text with no chapter headings is cut at the
  blank lines its author set between chapters (Król Maciuś Pierwszy: 52
  chapters, 50 of them within the pilot limits, where the size cut gave 22
  pieces of 100 to 204 blocks and two that fit); a blank line inside a chapter
  stays as a separator. A story that opens under its title and goes on at
  "II" gets its "I" (Latarnik: its first part, 43% of the story, was read as
  the title page and stood outside the level).

## 2026-11-27

- A source ingest can say a reader is waiting (`"live": true` on
  `POST /api/v1/internal/source-ingests/`). Its fetch and the steps up to
  readable text run on a new `live` queue with a worker of its own (compose
  `live`; `almonium_studio_live_<env>_<slot>` in almonium-infra), and its word
  lists and text checks follow on the ordinary queue, so one reader's book
  never waits for another's. A live fetch waits 20 seconds for the library's
  first byte and a minute for the file (`LIVE_READ_TIMEOUT_SECONDS`,
  `LIVE_DEADLINE_SECONDS` in `catalog/source_download.py`) and is not tried
  again: a library that is down fails the edition at once with the reason.
  Nothing sends `live` yet.
- A live ingest goes to the shelf as it arrives: published when its sentences
  are split, without a level (C1 as a stand-in, `levelProvisional: true`) and
  without waiting for text warnings to be reviewed
  (`tasks.publishes_as_arrived`, `tasks.PROVISIONAL_LEVEL`). A publication
  Almonium refuses shows as a failed ingest. Measured on the laptop with
  Gutenberg down: Through the Looking-Glass asked for from Gutenberg, taken
  from Wikisource's exporter instead, readable in the product 17 s after the
  request.
- A source ingest can name `fallbacks`, other free texts of the same book
  (`SourceDownload.fallbacks`, migration 0058): the next is fetched when the
  one asked for cannot be had, and the row and the status body's new `source`
  name the text that was stored. A live fetch waits 90 s for Wikisource's
  exporter, which builds the file on request.
- Fixed: `check_page_url` held every library but Gutenberg to a Wikisource
  page, so a Standard Ebooks or Wolne Lektury text could not be asked for over
  the API (the factory calls the service directly and never met it).
- Measured the same day on the deployed host (4 ARM cores, staging slot, idle),
  from a queued EPUB to readable text: The Thirty-Nine Steps (742 blocks)
  13.5 s, The Age of Innocence (2,126) 22 s, Au Bonheur des Dames (3,004) 26 s,
  Os Maias (6,547) 46 s, Les Trois Mousquetaires (8,850) 53 s; word lists about
  as long again. Sentence splitting is nearly all of it, about twice the
  laptop's time.
- Fixed the same day: on the deployed broker (RabbitMQ 4.1; the local one is
  3.13) a job waiting for its retry time held the ordinary worker's one place,
  so nothing behind it started until it had run; a download retrying a library
  that was down held a book for three minutes. The cause was kombu 5.7.0, which
  the unpinned image had picked up: it asks RabbitMQ 4 for a fixed per-consumer
  limit, where 5.6 asks for the channel-wide one Celery can raise for each
  waiting job. RabbitMQ 4.1 still serves the channel-wide limit (it lists
  `global_qos` as deprecated, permitted by default), and with it the second of
  two jobs runs at once on a 4.1.8 broker. `celery` and `kombu` are held below
  5.7 in `pyproject.toml`; `tests/test_broker_limit.py` guards the behaviour.
  When RabbitMQ removes the channel-wide limit, the way out is quorum queues
  on a topic exchange, where the broker holds delayed jobs itself.

## 2026-10-08

- `POST /api/v1/internal/source-ingests/` takes a public-domain text by its
  download link on Project Gutenberg or Wikisource's exporter (HTTPS, those
  hosts only, EPUB links only; anything else is a 400) and answers at once
  with a public edition in phase `downloading`. A worker fetches the EPUB
  (60 MB cap, redirects only within the allowlist, three retries for a
  library that is down), attaches it and starts the upload pipeline; a link
  that cannot become a book fails the edition with the reason. The request id
  is the idempotency key. A new `SourceDownload` row keeps the provenance,
  shown on the edition page, where Retry fetches a failed download again.
- The library-ingest status the backend polls also names
  `completed_stages`, the pipeline stages with a succeeded run on the edition
  or on an edition generated from it (a production's adaptations and
  translations), in pipeline order, and `current_stage`, the stage of the
  newest queued or running run, or null.
- An EPUB made by Wikisource's exporter (ws-export) loses its title page,
  its "About this digital edition" credits and the wiki's licence banner at
  import, each noted as `wikisource_matter_trimmed`; on The Time Machine
  (Heinemann text) that is 79 of 473 blocks. An export of a disambiguation or
  "several editions" page fails the import with that reason. Source QA flags
  any block still naming Wikisource (`wikisource_boilerplate`, source-qa-v5).

## 2026-10-06

- A production first asks the product API's rights check whether the work is
  free in Ukraine and Germany; a protected work is held before any paid step,
  with Almonium's explanation, and unknown or unchecked verdicts go ahead
  with the reason logged. The production panel shows the verdict. A
  publication Almonium refuses (HTTP 409) is recorded with its reason and
  shown as "Almonium refused it" in the release table. Backend side:
  `almonium-be` branch `copyright-geoblock`.

## 2026-09-19

- The catalogue heading offers "Promote N behind to <target>" whenever a
  target is behind on, or last failed for, any edition: one click queues a
  promotion per such edition, sources first, repeating each edition's last
  publish choice for that target. Never-promoted editions stay put.
- Every text revision on a judged public edition refreshes its chapter
  analysis by itself, not only one that applies a fidelity finding: a
  phrase-sized change carries the verdict forward for free, a bigger one
  re-queues the run and the judge re-reads only the chapters that changed.
  An edition never judged, a private work or a parallel translation is left
  alone; applying findings no longer buys a book's first analysis.

## 2026-09-18

- `source_edition` now means "generated from, block for block" and is set on
  parallel editions only; an uploaded translation or abridgement names its
  work instead, and the model refuses a source on anything else. Inferred
  alignment for a standalone edition is built on demand against the work's
  canonical edition, is never re-run on ingest or after a revision, and gates
  neither review completion nor publication. The French Frankenstein, whose
  $0.667 adjudication had been orphaned by such a rebuild, was detached and
  its inferred alignment cleared. A rebuild now keeps every reviewed group,
  restored from the block ids on its review, and re-infers only the rest.
- Confirming metadata with a blank blurb or year no longer pins the field, so
  a later "Detect with AI" still fills it (`ae4a21a`).
- Other languages get adaptation prompts of their own (B2 v8, B1 v6) with the
  English-only wording removed; adapted blocks and audit corrections are gated
  by an offline language check and a wrong-language answer is not reused on
  retry (`c23951e`). Docs indexed and refreshed (`41d9cdc`).
- Fidelity findings became an apply-or-dismiss workflow: both sides of every
  finding, a word-level preview of the correction inside its clause, a
  correction replaces the clause the editor rewrote and keeps the sentence's
  punctuation, advice ("Use …") is refused as text, dismissal is undoable
  (`9bb352e`, `a407fc4`, `0e20f1f`, `e29b6b6`, `be47a4d`, `b9cf605`,
  `c65bd67`, `fc5d80a`, `170f2c8`, `6739df3`).
- Audit and difficulty verdicts carry forward when their own suggestions are
  applied or a fix changes a phrase rather than a chapter; a re-read respects
  past decisions and the panel says what carries (`dc23792`, `03bcad4`,
  `a41eed6`, `35e0279`, `e02ab10`).
- The adaptation floor is found per book, one rung at a time, recorded from
  evidence and carried in promotion bundles (decision 13; `c8b1b9e`,
  `56f783b`, `28f0d0e`, `686886e`, `c6874cf`). The published B2 was audited
  on Terra, run `f06a3841`, $1.32: 7 material, 36 minor, 2 uncertain. All
  suggestions were applied from the page; the first bulk apply pasted
  corrections over words still in the text in 14 blocks, which the re-read of
  chapters 1–5 caught and a repair rebuilt from the pre-apply text; two
  "Use …" suggestions were advice and were applied by hand; one minor finding
  (c6.p23) is left to the editor. `adapts_to = B2` is recorded with the run
  ids; incremental spend for the fixes $0.09 (`51162b2`).
- Offline sentence alignment survives corrections: the post-revision refresh
  re-queues the offline job for every companion pair that had one, in its
  orientation and model; unchanged blocks come back from cache (the B2 refresh
  embedded 42 of 815 blocks). The edition page shows a "Parallel companions"
  table per pair with alignment state and a one-click refresh (`055b2af`).
- Generated chapter and metadata prose is validated in the edition language;
  short Ukrainian and Russian are told apart by alphabet and Lingua; rejected
  assessments are retained for review, never served (`a20ca38`, `3bd8a63`,
  `40c71a5`).
- B1 was tried five ways: five prompt versions, blind controls, Terra at high
  reasoning, and a two-stage B2→B1 pass. Every result judges B2 and the
  second pass adds material drift; resumable B1 editions are kept as
  experiments, not products (`c5f01ed`, `f2307bc`, `9480a83`, `ad2521b`,
  `c40fcc8`; `docs/evidence/b1-20260918/`).
- Fidelity audit caches keyed by what changes an answer, not price or tier;
  enough output budget for a reasoning model; quotes verified without the
  quotation marks the model wraps them in (`861df11`, `9fe7231`, `43d854d`,
  `44c9dd3`).
- Local broker acknowledgement timeout raised to six hours (`2fa4a54`); the
  catalogue grouped by work and user imports as one flat table (`e276a3a`,
  `0c14605`); metadata translation retries a transient provider error
  (`a54dab9`).
- Sibling repositories: backend stores and serves `adaptsTo` (`almonium-be
  709df465`), Angular tile captions (`almonium-fe a68db79`) and mobile library
  feet (`almonium-mobile 2cf5b51`) show the levels a work has; level promises
  removed from the web landing and Premium copy (`almonium-fe b07c669`).

## 2026-09-17

- Editions move between environments as promotion bundles with a deployed
  secret, a capabilities check before anything is sent, and retired artifacts
  left out (`90c2b75`, `b69a0e2`, `85c3fa5`, `f202ab5`, `86d97a5`).
  Production follows staging on every push with a hold switch, and `main`
  points at what production runs (`846f386`, `8fde8eb`, `205d9ad`).
- B1 adaptation prompts and standalone chapter pilots (`3195004`).
- A translated edition is named and described in its own language, contents
  included, from the metadata-translation run that fills it (`af5ca63`,
  `1043a70`, `4e7ab19`, `582b0ca`); the level left titles and the Ukrainian
  Frankenstein got its own (`e3a73b7`); the chapter count travels with a
  publication (`d4852c9`).
- Chapter analysis precedes translation and travels with it; a chapter's last
  description keeps serving while its analysis is stale (`fdeee90`,
  `1f16403`).
- Drop-cap detection repaired; clause alignment with passage provenance
  (`39399bf`); machine translations keyed by their text, the API's refusal
  quoted (`c81318d`).
- Edition page: each run's AI calls and spend; the adaptation card collapsed
  and its hardcoded level dropped; the offline alignment form laid out
  (`5554c15`, `3b71de9`, `10a4239`).

## 2026-09-16

- Full-book offline sentence correspondence with staff preview and progress
  (`864b36e`); long-sentence recovery and distinct reciprocal matches
  (`5e388cf`, `docs/ALIGNMENT_FIX_20260916.md`); word-level changes and CEFR
  labels in the parallel reader (`fb216ec`, `52d2dff`, `6bef073`).
- Attested chapter vocabulary served from versioned lexical artifacts
  (`07b0402`, `docs/CHAPTER_VOCABULARY.md`); reached Angular and mobile the
  same day (`almonium-mobile 8387875`).
- Adaptation difficulty failures tracked as reassessment-cleared review
  warnings; a passing review labelled with its target (`0386d66`,
  `7ba3e0f`); publication gated on the source being released (`c716f0f`);
  review items point at the content they ask about (`3b3541a`).
- CI deploys when a supplied digest skipped the build (`485689b`).

## 2026-09-15

- Inherited edition pairs and paid sentence previews served to the product
  API, with no paid inference for exact inherited correspondences (`21c32c4`,
  `9e1a709`); reader-safe chapter metadata for published editions
  (`f803b0c`).
- Adaptations gated on current target difficulty; reviewed chapter pilots
  applied with revision history and reassessment (`79987e0`, `53abd48`).

## 2026-09-14

- Paid B2 chapter adaptation pilots with side-by-side review, prompt v4
  fidelity guards and a prompt-drift check; complete aligned B2 drafts as
  resumable chapter jobs (`c33554a`, `5ab2ba8`, `150daa7`). The full
  Frankenstein draft: 815 aligned blocks.
- Multilingual difficulty fixtures and offline calibration reports
  (`9b1fc9d`); per-chapter difficulty rows; a book's queued and running jobs
  at the top of its page (`8ecde98`, `a90923c`).

## 2026-09-13

- Resumable staff chapter analysis with audited AI attempts; chapter and book
  difficulty projected without new spend; the edition cap raised to 1,024
  windows; a paid window with sloppy citations kept with a reason
  (`29f79d7`, `66f3ae2`, `d2692f2`, `56979ec`).
- The product API orders translations and library ingests as jobs it can
  watch (`552c313`); the translation register is a column (`343de96`); a
  publication hand-off fails fast and says why (`78e5e0b`, `bcb385a`).
- Vocabulary analysis in every language spaCy has a model for (`4048624`);
  a failed attempt's cost kept on retry (`51aca70`); metadata detection on
  demand (`d992853`); page-break-only TEI divisions skipped (`247f938`).

## 2026-09-06

- Metadata detected from the file header and one small AI call, for
  catalogue uploads and private imports (`cbb51ff`, `ea00d72`, `c4e1cf7`).
- A book can leave: purge here, withdraw from Almonium, and a tombstone that
  keeps the ledger honest (`0ea10b6`, `63170dd`).
- A spaCy model is required for vocabulary analysis and the image is built
  with the pinned model wheels (`b2b8b09`, `bf3ad6d`); the AI ledger is
  summed for the product API's spend page (`8f5335a`); the cover page is
  recognised (`1f3aa09`).

## 2026-08-29 – 2026-08-30

- Versioned lexical artifacts and reviewable source-text QA with drop-cap
  detection and a correction workflow (`83297fa`, `29050c8`, `fa1b09b`,
  `deb34a5`).
- The parallel tree is rooted in the schema and built by translation, not
  inference; a staff side-by-side reader (`c4d3b0a`, `24bb474`, `c1a5f7a`).
  Frankenstein was translated into Ukrainian end to end: 30 chapters, 815/815
  blocks, 63,656 words, zero QA warnings, length ratio 0.917, no block below
  0.80 confidence, $2.06 in direct mode.
- Direct (non-Batch) execution added because the provider's Batch service
  began rejecting every input file on 2026-08-30 ("Cannot find file … or
  organization does not have access to it"), reproduced with a single-line
  batch on both endpoints while the same files upload, report `processed`
  and download fine. Batches had succeeded on 2026-08-23. Direct mode runs
  the identical requests through the Responses API, forfeiting the 50%
  discount.
- The blind model comparison (English chapter V into French): Sol, Luna and
  Terra all returned 28/28 blocks in order with correct guillemets; Sol was
  rejected for anachronistic register and a repeated adverb; Terra reads best
  and is the default, Luna the draft tier. Recorded with the calibration
  (`75ad155`).
- The Frankenstein EN–FR alignment calibration (run 2026-08-23): 815/815
  source and 807/813 target blocks aligned, 766 groups (676 1:1, 90
  two-block), mean confidence 0.825, 51 pairs below 0.65, 444 AI-accepted, 66
  human-review warnings (8.6%), $0.667. The residual is not translator
  digression: the printings divide chapters differently and the low pairs
  cluster in the letters, where salutations and signatures segment
  differently; from English chapter 10 on every chapter scores 0.80–0.87.

## 2026-08-23 – 2026-08-24

- Deterministic alignment pipeline with durable retries; the alignment review
  workspace with hierarchical AI review; manual translation for coverage gaps
  (`ecde562`, `4edc476`, `01dce2b`, `bf2dc27`, `2403653`, `d7f0e66`).

## 2026-08-01 – 2026-08-02

- The Django service replaces the conversion scripts: EPUB and TEI
  ingestion, the edition review workflow, publication to Almonium,
  owner-scoped private imports, staging deployed from `develop` (`b306b87`,
  `df38bd6`, `4e809bb`, `6730cfc`, `5788be8`, `409092b`).

## 2025-05 – 2025-06

- The original conversion scripts: HTML to text and back, chapterising,
  drop-caps. Superseded by the service; the sixteen normalised legacy
  artifacts in `build/legacy/` are their output.
