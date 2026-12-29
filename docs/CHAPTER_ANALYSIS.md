# Chapter analysis and projections (P1-1 / P1-2)

From a public edition's staff page, use **Analyze / resume** under Enrichment.
This queues paid AI work; HTTP does not wait for a provider. No analysis is
automatically triggered by upload or by visiting the page. Private imports are
rejected at the service boundary, including calls from staff, until their
entitlement and budget policy is implemented.

The worker assesses reading demand, archaism and modernization usefulness,
source evidence, vocabulary candidates, themes, characters, setting and content
flags. It keeps a spoiler-free description separate from a recap. The staff page
shows book/chapter estimates, coverage and window evidence, with recaps collapsed behind a spoiler
label. CEFR and archaism are estimates, not certified levels or measured token
percentages. Existing editorial CEFR, book text and publication status are
unchanged even when this enrichment fails.

## Scope and limits

- Whole chapters that fit are analyzed in one request. Longer chapters split at
  block boundaries into nonoverlapping windows. Every nonblank text block is
  included once; images without text and empty chapters require no request.
- Each window has at most 24,000 UTF-8 bytes of serialized blocks. Request input
  including chapter metadata is capped at 32,000 bytes, output at 4,096 tokens,
  and the edition at 1,024 windows (roughly 24 MB of text; a 2.3 MB novel such as
  *Bleak House* needs about 130). These are request bounds, not a dollar quota.
- A single oversized block or oversized edition fails before any request is
  queued. Review segmentation or revise the limits with a processor version
  change; text is never silently truncated.
- Window assessments of long chapters feed separate chapter difficulty and
  summary artifacts. Incomplete chapters show partial estimates and remain
  excluded from the book percentile until all their windows have succeeded.
- Every quote and hard word must occur in the block it cites. Exact matches are
  required first; a stray or missing space or a case slip is repaired to the
  exact source substring and the span recorded. Citations the text cannot back
  are dropped and listed in the attempt's `validation_notes` rather than
  discarding a paid window; a window is rejected only when no evidence remains.
  Content flags with no `content` evidence are moved out of `content_flags` into
  the notes as unsupported suggestions. Rejections store our own reason with the
  chapter and window; schema and provider failures stay type-only because their
  messages may quote book text.
- First-encounter words and lexical measurements are not guessed by this prompt.
  They remain corpus-derived follow-up work. P1-3 evaluates the rubric with real
  EN/DE/UK samples; automated tests use fake responses and do not validate model
  quality.

## Chapter and book projections

`EditionArtifact.chapter` scopes an artifact to a chapter; a null chapter still
means an edition-level artifact. Each analyzed chapter has independently
versioned `difficulty` and `chapter_summary` artifacts. Its computed level,
archaism, confidence range, coverage and source evidence live in the difficulty
payload rather than a second mutable copy on Chapter. Historical artifacts
remain available; source/model/projection fingerprints identify current results.

Projection versions are independent: `chapter-difficulty-v1`,
`chapter-summary-v1`, and `book-difficulty-v1`. Upgrading summary assembly does
not regenerate difficulty artifacts or require another model request.

The initial aggregation rules are explicitly provisional heuristics:

- A chapter's level is the nearest-rank 75th percentile of its available window
  levels, weighted by non-whitespace token counts. Partial window coverage is
  retained and labelled. Archaism is the similarly weighted average rubric
  rating, not a percentage of archaic words.
- The book estimate is the unweighted nearest-rank 75th percentile of **complete
  substantive chapters**. It stores min/max, the full six-band distribution,
  complete/total chapters and analyzed/total whitespace-token counts. If some
  chapters remain incomplete, the displayed book estimate is provisional. With
  no eligible complete chapters there is no computed level.
- A whitespace-token-weighted book comparison exposes sensitivity to chapter
  sizes. These simple counts are not spaCy tokens, provider tokens, vocabulary
  measurements or CEFR classifications; they are especially weak length proxies
  for writing systems without spaces. P1-3 must evaluate the heuristics before
  treating them as calibrated reader-facing labels.
- Confidence is a min/max range of contributing model judgments; there is no
  average presented as book accuracy.
- Summaries retain ordered window sections, with spoiler-free descriptions
  separate from recaps. There is no extra AI merge call and no claim that a
  concatenated multi-window recap is a newly edited chapter summary.

Chapters default to **Substantive chapter**. Staff can explicitly label front or
back matter in each chapter's assessment or Django admin. There is no guessed
exclusion based on chapter size or title. These roles affect only book
aggregation, not the paid analysis hash. Empty chapters do not contribute.
After changing roles, use **Refresh saved assessments (no AI calls)** to update
the book projection. This action also backfills artifacts for P1-1 runs and
works without an API key. Completed analysis can be refreshed repeatedly
without duplicating artifacts or spend.

The worker projects after each successful window, so a later failed request
leaves partial results and explicit coverage. The staff UI distinguishes pending,
queued/running, partial, complete, stale, failed and no-substantive-chapters
states. Source edits and language changes invalidate artifacts; rendering also
checks current content, model and chapter-role fingerprints. A late old-model
completion may add historical results but cannot replace current projections.
Editorial `Edition.cefr_level` remains separate and is never automatically
prefilled, cleared or overwritten by the projections. Product API publication
of these artifacts is separate contract work (P0-2).

## Configuration and audit

The stage reuses `OPENAI_API_KEY` and `OPENAI_TRANSLATION_DRAFT_MODEL`, which are
already deployed settings. It takes a separate immutable snapshot of the draft
model, the existing estimated draft price schedule, rubric/prompt, schema,
processor version and request bounds. No new deployment variable is required.
If substituting a different model, review the draft price schedule too; costs
are estimates from the recorded schedule, not provider invoices.

Snapshots create dedicated `ModelConfiguration` rows and a versioned
`PromptTemplate`. Disabling these records stops future execution. Editing their
contents in place is refused; change prompt/processor version for a new
contract. Queued requests retain their original model configuration.

`PipelineRun.Stage.CHAPTER_ANALYSIS` records edition coverage, progress, errors
and references to successful window results. `AIRun` holds each individual
provider attempt, its request metadata/text, validated output, provider request
ID, tokens, estimated cost and failure state. Usage is persisted before parsing
so invalid or incomplete responses do not disappear from spend reporting. A
transport failure without usage leaves cost unknown (`NULL`), not falsely zero.
No raw provider error or validation input is copied into the public error text.

Evidence and hard-word surface strings must occur in their cited blocks.
Validated half-open offsets use Unicode code points. A repeated identical quote
currently points at its first occurrence within that block. Content flags require
content evidence but remain proposals requiring editorial judgment.

## Retries, concurrency and revisions

Use the same button to retry a failure. Successful windows with exactly matching
chapter content, source hash, language, chapter identity/title/sequence and
analysis configuration are reused, including across runs where another chapter
changed. Failed attempts remain separate ledger rows. There are no automatic
SDK retries of paid calls; explicit retries may incur additional spend.

A ten-minute renewable worker lease prevents simultaneous deliveries from
starting the same run. Busy Celery deliveries retry after 30 seconds, up to 25
times. After a worker crash, a later delivery or staff retry can reclaim an
expired lease; interrupted attempts remain recorded with potentially unknown
usage. This cannot guarantee exactly-once provider billing after a process or
network failure, but avoids presenting an unknown attempt as free.

Input snapshots are checked before requests and before accepting results.
Changed text or chapter metadata cancels the old run; queue a new snapshot.
The staff page rechecks current hashes and hides stale proposals. The public
chapters endpoint does the opposite: a chapter whose current projection is
missing or incomplete keeps serving its latest complete description and level
from any earlier run, because a stale description is better for a reader than
none. Its `analysisStatus` is `complete` when the chapter's own text hash still
matches and `stale` when that chapter's text changed since. A text correction
therefore never blanks the book page. On an edition that has been judged, a
correction refreshes the analysis by itself: a phrase-sized change carries
the verdict forward for free, a bigger one re-queues the run and re-bills
only the windows of the chapters that changed. Text already
returned by a provider after deletion is discarded; its usage is retained on
the tombstone ledger without restoring request/response payloads. A broker
dispatch failure leaves a visible failed run that the same button can requeue.

## Non-English and parallel editions

Decided 2026-09-17, after a chapter-analysis run on the Ukrainian machine
translation of *Frankenstein* was cancelled at 17 of about 50 windows
(input 69k tokens, output 21k, $0.036):

- The model reads Ukrainian competently. Every window returned a coherent
  spoiler-free description, exact hard-word surface strings from the cited
  blocks with sensible glosses, and evidence quotes present in the text. Levels
  were C1 for most windows and B2 for four, with confidence 0.93 to 0.98.
- The prompt is not designed for non-English input. It says "write
  explanations and summaries in English"; one window (Letter II) came back
  entirely in Ukrainian, including content flags and hard-word glosses, and
  nothing in the schema enforces the language. A single run would have mixed
  two languages of metadata on one edition.
- The metadata is in the wrong language for the reader regardless: an English
  description of a Ukrainian chapter helps nobody on the Ukrainian edition.
- CEFR for the translated text is not what the learner reads for. A parallel
  translation supports reading of the canonical edition, so the reading demand
  that matters is the source's. The archaism score did carry one useful
  signal: the translation chose a period register (`вельми`, `аби`, `на
  смертному одрі`) and scored 0.5 on almost every window, which is a fact
  about the translation's style, not about the original.

Therefore chapter analysis is a **canonical-edition stage that precedes
translation**, and translation jobs carry its reader-facing output across:

1. Chapter analysis must be complete and current on the canonical edition
   before it is offered for translation. It becomes part of the canonical's
   publication readiness, alongside sentences, lexical enrichment and source
   QA, rather than an optional staff button pressed afterwards. A translation
   order is settled in the product backend by a paying user, so the check
   belongs where the offer is made, not on the order.
2. The translation job translates each chapter's `spoiler_free_description`
   (and the other reader-facing summary fields worth localising: themes,
   setting, content flags) into the target language in the same job, keyed
   like the text by the source chapter hash and the summary's
   `analysis_spec_hash`. No second analysis run is made for a parallel edition,
   and the rubric is never applied to machine-translated text.
3. The public chapters endpoint serves a parallel edition its translated
   descriptions and the **source edition's** `cefrEstimate` and
   `analysisStatus`. If the canonical analysis is stale or missing, the parallel
   edition is stale or missing too; it never shows a level of its own.
4. Standalone non-English editions (a human translation read on its own, or a
   non-English original) are a separate case and may run analysis on their own
   text, but only once the output language is an explicit per-run parameter in
   the prompt and the spec hash. Until then the button is English-only.

Point 4 is implemented (a20ca38 on 2026-09-18): an edition in any language
but English is analysed with `LOCALIZED_SYSTEM_PROMPT`, v4 of the same prompt,
which writes every generated field in the input language code, and
`validate_analysis_language` rejects an answer that does not validate as that
language before it is recorded. The same-language adaptation prompts followed
on 2026-09-18; see `ADAPTATION_PILOT.md`, "Other languages".

Points 2 and 3 are implemented (2026-09-17) as a run of their own rather than
inside the translation job: `translations/metadata_translation.py` names a parallel
translation (title, author and blurb, from the source's) and translates the
source's current chapter descriptions, one small direct call per chapter, each
keyed by what it translates and reused on retry. It is queued when a
translation completes and again when the source's analysis completes, and staff
can queue it from the edition page. A translated chapter description stays
current while the ordered list of spoiler-free descriptions for that source
chapter stays the same. Edits to the body, a revised rubric or a new reading
level can leave that list unchanged. The reader gets the source's latest
level and status alongside the saved translation. When the wording or order
changes, the chapter shows "pending" until its new translation is ready.
Publication of a parallel translation requires
its title page to be current. Point 1, the readiness condition, is still open.

Since 2026-12-24 one chapter's descriptions cannot hold the rest back. The
title, author and blurb are written as soon as the title page has its own
answer, and the title page counts as current from then on
(`title_page_written` in the run's summary). A chapter whose answer fails its
check or whose call breaks is asked once more by itself
(`CHAPTER_ATTEMPTS = 2`) and the other chapters go on; a plan or a network
that refuses ends the asking for that run. The run then succeeds and names
the chapters it left out in `chapters_failed`. Those chapters show no
description, never one that failed its check, and the quarter-hour timer
queues the run again a day later (`RETRY_MISSING_AFTER`), which pays only for
the chapters still missing, and goes on doing so for a week after the run was
first made (`RETRY_MISSING_FOR = 7 days`). The language check is told the
source's language, as the check on the book's text is.

Open follow-ups: point 1 above, the readiness condition for translation. A
text correction on a judged public edition has refreshed its analysis by
itself since 2026-09-19 (see "Retries, concurrency and revisions").

## Verification

`tests/catalog/test_chapter_analysis.py` exercises full/partial coverage,
bounded windows, source evidence validation, retry cost retention, model and
metadata changes, concurrent redelivery, stale input, deletion during a request,
staff authorization, private-import exclusion, percentile aggregation, front/back
matter exclusion, partial chapter coverage, independent projection versions,
free backfill and broker failures. No paid
provider is contacted by these tests.

## Who’s Who

The first block of each chapter carries its optional `character_cast` for Contents.
Each row has the approved name, aliases and reminder from before this chapter.
`mentioned` groups exact matched names in this chapter above the remaining cast.
Parallel text lists each person once, from the edition being read. The
companion's list is used only when that edition has none, with its cutoff at the
first aligned chapter. (Until 29 December 2026 both lists were joined, and every
person stood in it twice.) The list travels with downloaded text.


Open **Who’s Who** on an edition’s studio page. Generation uses the saved,
complete summaries for that edition’s reading chapters. It sends the names,
recaps and short source excerpts in one Codex call per edition. The gateway
reuses a paid answer when the prompt, model and input match. Parallel
translations that inherit chapter summaries have no edition analysis of their
own for this step.

The model selects passage IDs from the excerpts supplied with the request.
Studio resolves them to exact source quotes and their chapter numbers. A missing,
unknown or future passage selection leaves the update without evidence and
blocks approval until it is corrected. Each draft card has chapter-ordered
updates with a name, aliases, a reminder and source quotes. Studio staff can edit or remove updates,
add characters and preview the draft at any finished chapter. Check the
meaning of each quote during review. The approval action checks that the quotes
are exact and come from reading chapters available by the time of the update.

Approval releases a snapshot. Later draft edits stay separate until approved
again. A text revision retires the cast alongside other edition artifacts.
The Studio reader API serves only approved cards on publicly published editions.
Use `GET /api/v1/public/editions/{slug}/characters/?through={sequence}` with the
last finished chapter. Before reading starts, the client can show an empty cast. Future cards, future
aliases and staff evidence are omitted. The web and mobile readers will need
to supply that cutoff when they adopt the endpoint.

The public block and parallel-text responses also include exact character
mentions. For each edition, matching uses the latest approved card available
strictly before the text’s chapter. Shared spellings, shared bare surnames and
generic aliases do not become links. Mentions use the same Unicode character
offsets as dictionary senses and require no model request.

## Book summaries

The hosted planner runs `extras.book_summaries.dispatch_due` in
`factory_tick` every 15 minutes. `BOOK_SUMMARIES_AUTO` is off by default
and enabled only for the authoritative library. Each pass can queue one
published public original. Finish a refused draft with repairs left first,
then start missing guides in order of most recent publication. A recent
running or queued summary holds the next one. Dispatch happens before the
book example scan, which can take several minutes.
Private imports, withdrawn editions, adaptations and translations stay out.
This post-publication stage never holds the book itself.

The plans worker uses `claude-code` with `CLAUDE_CODE_MODEL` and medium
effort. Automatic jobs require a fresh meter and an account whose week is
not used up; no share of the week is kept back since 25 December 2026 (an
account to be left alone is paused). A full session meter
also holds the account. The [operator command](RUNBOOK.md#repair-one-refused-summary-on-a-named-subscription)
names the account for one reviewed draft. The gateway excludes metered
keys and inherited API credentials. Each call still observes the dashboard
cap and account pauses. Neither the web process nor a reader's request
generates content.

1. Match complete `chapter-summary-v1` artifacts to the chapter hash,
   including retained readings. Reuse the ordered plot recaps. For missing
   or stale recaps, group only the affected source passages into calls of
   at most 72,000 characters and 32 passages. This also supports older reader
   copies that carry only spoiler-free descriptions. Their imported supplements,
   text and CEFR readings stay intact.
2. Give Claude recaps and opening and closing excerpts. Write the nutshell,
   quick and detailed plots, ending, characters, themes and ordered chapter
   copy in the edition language. Above 32 chapters, write chapter batches
   separately from the overview. Include framing narratives. Every position
   needs a recap or an explicit omission of non-story material.
3. Validate the shape and exact sequence coverage. A separate Claude call
   compares the guide with the supplied evidence and checks the omissions.
   This is a check against recaps and excerpts, not an exhaustive independent
   reading of the full source.
4. On a refusal with feedback, give Claude the evidence, current guide and full
   critique. Ask for replacements only for affected paragraphs, chapter rows
   or lists of characters and themes. Address paragraphs by field and index
   and chapters by their original position. Reject duplicate or unknown
   targets, no changes, invalid coverage and invalid copy. Check the whole
   revised guide independently against the evidence, without the critique.
   Allow at most two repairs. Only an explicit approval releases the guide.
5. The worker assigns real reader sequences, including zero. It checks for
   source changes before and after each repair and again before releasing
   the `book_summary` artifact in a transaction. A refusal with no feedback,
   an invalid patch or a third refusal leaves the book without a new guide.

See [Production book summary diagnostics](RUNBOOK.md#production-book-summary-diagnostics)
for the read-only production login and verdict query.

The edition's pipeline runs show **Book summary**. The run records its source
stamp, repair count and full refusals in `summary.feedback`. The ledger
records the cost and answer of each paid pass through
`outside_calls.ask`. Paid identities use the seat, instructions, schema and
editorial inputs. Edition ids, reader sequence numbers, prices and run ids
do not enter those calls. Repair requests also include the specific critique.
The first draft and review retain their original prompts and schemas. On
resumption, replay cached answers in order, including the unabridged verdict
even for runs whose error field showed only the first 500 characters.
A retry can reuse earlier paid answers even when only a reader link moved.
A plan hold cancels the attempt with `held` in
its summary. The planner resumes held or stranded work after two hours.
Transient call failures get at most three attempts. A permanent refusal
waits for changed inputs or an editorial revision. Bump `VERSION` when
changing the editorial specification so the planner revisits affected work.

The product backend uses authenticated internal GETs at
`internal/book-summaries/` (metadata only) and
`internal/book-summaries/{workSlug}/` (one approved guide). Both validate
the current text revision, publication state, chapter layout, source,
processor, model and chapter artifact hashes. Reading permissions and
country filtering remain with the product backend. The public chapters API
continues to expose only spoiler-free descriptions.
