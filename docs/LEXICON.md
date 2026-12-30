# The lexicon

One page on what the dictionary is, what its parts are called, where they live, what is decided and
what is still to do. Written on 17 November 2026, when the October and November lines of work were
merged into `develop`. Measurements live in the files named under "Numbers"; this page points at
them and does not repeat them.

**Moved here on 4 December 2026.** Entry generation lived in the backend repository
(`almonium-be`, `scripts/lexicon_research/`) until then. The scripts the pipeline runs, the prompts,
the example entries and the tests are in `lexicon/` of this repository now. Left behind, in the
backend's git history up to the commit that removed the folder: the measurement samples and
answers (`measure/`), the bake-off and pilot scripts, and the 218 word lists, which one list a
language (`headwords/all-<lang>.json`, every word of the old lists, most frequent first) replaces.
Where this page names a file under `measure/` or an old list, look there. "The backend" in the
history below often means that old folder; `docs/…` paths other than the `LEXICON*` pages are
the backend's.

## Study deck classifications

Every accepted dictionary entry can enqueue new or changed meanings. The
production clock collects and delivers the decisions. See [automatic
classification](LEXICON_TOPICS.md#automatic-classification-at-publication)
for the input fingerprint, timing, retry handling and which queue to check.

## Productive affixes

`lexicon/affixes.json` holds the editorial catalogue in 15 languages. Its independent
`lexicon/affix.schema.json` defines a marked form and direction, one or more
patterns and a caution. Each pattern records what it attaches to, what it
makes, its meaning, how freely it makes new words and at least two examples.
The base and result are explicit so *happy → happiness* needs no spelling
heuristic. Use a separate pattern for each meaning, as in *unhappy* and *unlock*.
Only a named example licenses a link back from a word. A shared string is
insufficient evidence. Productivity is advice for coining a new word, independent
of the frequency of existing words.

The first English set draws on Cambridge's [prefixes](https://dictionary.cambridge.org/us/grammar/british-grammar/prefixes)
and [suffixes](https://dictionary.cambridge.org/us/grammar/british-grammar/suffixes)
and [Morphology, a reference manual](https://e.kul.pl/files/109368/public/skrypt_2ba.pdf#page=16).
The service checks both sides against published headwords at read time.
Unpublished examples remain readable as plain text. A spelling can be a
variant in one guide and the principal form in another. Keep both uses.
The optional per-pattern `level` records an explicit editorial decision.
`productive` allows new formations, `restricted` limits them to particular
contexts or bases, and `recognition` recommends learning existing words.
Leave it absent when only the written advice has been reviewed.

Run
`.venv/bin/python lexicon/affixes.py` to validate and export, then commit the
resource in the dictionary service. The service carries the catalogue with its
release. Ordinary writers, headword lists, entry schema 4 and the word request
queue are independent of it.

### Drafting a catalogue

Check `./plan-manage plan_meter` and the production queue before starting.
Choose an open ChatGPT plan with enough allowance. For example, with the
second plan available, run the two steps from the Studio root.

```bash
systemd-inhibit --what=sleep:idle --mode=block .venv/bin/python lexicon/affix_pass.py inventory --account .codex-2
systemd-inhibit --what=sleep:idle --mode=block .venv/bin/python lexicon/affix_pass.py write --account .codex-2
```

Both steps default to the main and pilot languages in `prompting.py`.
Use `--langs de tr` to limit either step and `--workers 2` to change the
number of concurrent requests. When there are more workers than languages,
the writer splits workers across batches and keeps the original order in
each output file. Astra High looks for remaining productive
patterns using the local Wiktionary affix list and its own knowledge.
There is no fixed number per language. The writer processes the inventory
in groups of six and can decline a candidate with a reason. A language
with no more useful forms can return an empty list.

The writer uses the same gateway and spending ledger as `plan-manage ask`,
restricting the provider to the selected open account. A hold stops new
batches and returns 75. Resume by running the same step again. Each language
has a lock and its own directory under
`~/.cache/almonium-affixes/<writer>/<language>/` (override the root with
`LEXICON_AFFIX_DIR`). It keeps the selection in `inventory.json` and the
original responses in `answers/`, keyed by writer, instructions, input and
schema. The first run also has six reformatted batches under `restored/`
that refer back to their original receipts.

To extend a previous run, set `LEXICON_AFFIX_DIR` to a fresh directory for
both steps. Under `<writer>/<language>/` there, copy the previous
`drafts.json` as `prior.json`. The writer keeps its guides verbatim and
excludes their forms and variants from discovery. The earlier directory
retains the original receipts, omissions and issues. To queue specific
candidates, place a `suggestions.json` array in the new language directory
before running the inventory. Each item has a marked `form`, a `variants`
array of alternative marked spellings, and a short `hint`. These candidates
go to the writer first, followed by new discoveries. Keep the inputs fixed
when resuming so batch boundaries and paid requests stay the same.

A form listed as a variant may have a separate use. For example, Italian
*-istica* can form a noun and also occur as the feminine form of *-istico*.
The writer checks these candidates in separate batches and asks for a guide
only for the distinct use. It keeps case and spelling distinctions within
an entry, while matching catalogue headwords case insensitively.

Read `drafts.json` for the guides, omissions and validation issues. Review
each pattern, its productivity and both example pairs before adding anything
to the editorial catalogue. Guides can include spelling variants and when to
use them, and paired forms such as German *ge-...-e*. Neither step changes dictionary entries,
publishes guides or infers word formation for other headwords.

### Automatic word formation on publication

Both the scheduled publisher and the live wanted-word writer use
`publish_entries.send`. It attaches candidate pairs to private publication
metadata after change detection. This never changes the clean entry or its
fingerprint. Only ordinary words with a derivational relation qualify.
A writer hint can name a guide across a spelling change. The same relation
must still exist on the cleaned lexeme. Without a hint, use the catalogue
forms and variants against the related base. Never nominate a split from
spelling alone.

Lexicon stores candidates for newly published words and keeps tracking
those pairs across revisions. It skips known examples and shipped links.
The word is readable immediately. Only two positive decisions make a new
link visible. A later publication that removes a tracked pair hides it.
The affix opens its complete guide. These links do not add illustrations
or glosses under a particular guide meaning.

The production planner runs `dictionary.formations.advance` on each
`factory_tick` (roughly every 15 minutes). Using the publisher signature,
it takes up to eight batches of at most 100 proposals each, one language
per batch, from `/internal/lexicon/formations/take`. A take reserves a batch
for five minutes. The same ordered rows are offered again until the planner
reports a decision to `/internal/lexicon/formations/finish`. The next stage
receives only the rows Opus High accepted. Astra High sees no first vote.
Both stages use the regular server question queue and open subscriptions
only. No API key, laptop job or deployment per word is needed.

The spending ledger finds a request again by model line, effort, prompt,
schema and ordered input. A hold leaves work pending. An invalid list of IDs
stays unpublished and is logged with its batch ID for inspection. A retry
reuses a saved response. Look for `formation_review` in the AI ledger and
`Formation review` in planner logs. Allow several ticks for a new pair to
appear and up to one hour for an already cached lookup to expire.

Release Lexicon before Studio. Refresh the publisher checkout using the
infra workflow **Set Up Lexicon Workspace** on Andromeda after the server
workers are on the new version.

### Bulk checks for word formation

The v4.36 writer can put an optional marked `affix` on a derivational
relation. This is a suggestion for Studio. The original written file keeps
it, and ingest removes it before publication. The service's entry schema
and Discover's entry response stay the same.

```bash
.venv/bin/python lexicon/affix_candidates.py "$WORK/splits.csv"
.venv/bin/python lexicon/affix_screen.py "$WORK/selected.csv" \
  --work "$WORK/reviews" --opus claude-almo --astra .codex-2
```

The first command is local. It scans single-word headwords with ordinary
lexemes in the clean dictionary. It excludes known guide examples and
tries the guide spellings and their variants. A literal remainder must
exist as a word. A near match for a suffix requires a base already named
by a derivational relation. For a writer hint, the raw lexeme ID and
relation must still match the clean entry, the base must exist, and the
affix must resolve to a catalogue form. The evidence column distinguishes
these cases. No spelling rule approves a split.

For the second command select rows from the CSV, retaining the header.
Each plan independently sees the same groups of up to 100 splits per
language. A row contains only an ID, word, base and affix. The reader
returns approved IDs. Missing votes count as no. Unknown or duplicate IDs
invalidate the response. The run directory stores receipts, review.csv
with both votes, and approved.csv containing only the intersection.
Identical input and accounts reuse the receipts.

Approval is at headword level. The readers do not select a sense or
a numbered catalogue pattern. Before adding an approved pair to
`affixes.json`, check the guide actually teaches that use and give it a
gloss in the language. For example, a suffix used in an indefinite pronoun
cannot be illustrated under a pattern for familiar personal names.
Use the normal catalogue export. Neither command publishes by itself.

### Word formation pilot

`lexicon/formation_pass.py` evaluates a frozen sample offline. It writes
editorial data only. The live dictionary continues to use the named examples.
Keep the batch, catalogue and dictionary snapshots together for a run.

```bash
.venv/bin/python lexicon/formation_pass.py \
  --batches "$PILOT/batches.json" --catalogue "$PILOT/catalogues.json" \
  --sitemaps "$PILOT/sitemaps" --dictionary lexicon/out/lexicon-s4 \
  --work "$PILOT/results" --astra .codex-2 --opus claude-almo --seed 42
```

Supply a catalogue indexed by language and canonical affix, built from
`lexicon/affixes.json`. The batches file is an array. Each batch has a
unique `name` and a `payload` with four fields.

- `language` is the dictionary language code.
- `forms` lists all guide spellings in catalogue order, one array per guide
  with the canonical form first, followed by its variants.
- `patterns` maps selected canonical forms to the guide's ordered triples
  of base class, result class and meaning.
- `entries` contains each target's unique `id`, `word`, `lexemes` and candidate
  `bases`. Both lexemes and bases have `lemma`, `pos` and ordered `defs`.
  Lexemes also have `relations` with type, lemma, part of speech and sense
  numbers. Keep test labels and example answers outside the batch.

Opus High and Astra High assess the same inputs independently. Each
candidate ties specific target senses to specific base meanings. Each has
two judgements, `real` and `useful`, each yes, no or uncertain. An empty
list means no serious candidate. A zero base index requests a particular
lemma and part of speech. A zero pattern number challenges the guide.
The resolver checks both readers' requests against published spellings
and exact local definitions or the complete guide index. It freezes these
lookups in `lookup.json`. Both models reconsider only the entries that
gained evidence, once, without seeing the original answers.

To rate usefulness, assume the formation is genuine and ask what someone
who knows the base meaning and the affix could infer before seeing the
definition. A defining clue, a reusable grammatical contrast or a specific
spelling change can be sufficient. An obvious pattern can be valuable.
A connection that suggests the wrong reading gets a no. Reserve uncertain
for a partial clue that leaves an important step unexplained. Check each
sense separately, including any matching figurative meaning in the base.

For calibration, `formation_plans.run_batches` also accepts the stage
`usefulness`. Each entry supplies `id`, `word`, `definition`, `base`,
`baseDefinition`, `form` and `guide`. This controlled task uses the same
rubric with the link held fixed. It returns a rating and reason, leaving
the morphological analysis untouched. Keep reference ratings out of the
inputs. The normal pass does not buy an extra rating call.

Differences in either judgement, scope, evidence or analysis, and any
invalid references, go to Opus with both anonymous readings in varying
order. Opus also independently audits a seeded 10% of agreements, rounded
up within each language and shortlist status. Audits see no earlier
opinions. Audit discrepancies and invalid final references are held.

`results.json` keeps the two axes even for withheld senses. Shortlisting
requires two yeses, a matching guide and a supporting definition. A real
but unhelpful link with evidence stays in research. The challenge queue
groups observations by language and form, counting distinct words. Opus
checks recurring challenges against the full guide. A proposed change in
`proposals.json` needs two supporting words and editorial approval before
any catalogue edit. The runner never applies a proposal.

The content key covers the resolved model and effort, instructions,
schema and exact payload. The pilot directory stores the original
receipts and locks the run. Rerun the same command after a hold (exit 75).
A changed prompt or input requires a separate directory. The Studio ledger
can reuse identical paid requests there. A production in progress, a
paused account or an exhausted allowance stops new calls on that plan.

## Manually approved demand

**Operations → Demand** saves reviewed misses as `DemandHeadword` in Studio. The editor
can supply the canonical spelling and capitalization. Both the original miss and the
normalized headword are unique per language. The dashboard excludes misses last marked
served or approved. Before adding a headword, Studio also checks for an exact match in
Discover suggestions up to that endpoint's limit of 64 UTF-16 units. Longer expressions
depend on editorial review. A new approval does not publish anything to Discover.

The named list `demand` belongs to Studio, separate from the checked-in `all` lists.
Only an explicit selection of that list makes either dashboard writer read a snapshot
from Studio's authenticated `/api/v1/internal/demand/<language>/` at startup. Existing
language, pilot and skipped-word rules still apply. The snapshot contains no requester,
editor or original query. JSON downloads have a null Zipf value. The host reader fills it
from wordfreq where available. Removing a word affects future snapshots.

**Operations → Entries** counts dictionary files for all configured pronunciation
languages with output, failures or lists, including Ukrainian and Russian. Pilot progress
counts distinct listed words with output, including review folders. Unmarked trial folders
do not contribute to dictionary totals. This report does not change writer permissions.

## English multiword headwords

The English writer reads phrasal verbs, idioms and other multiword expressions from
`lexicon/headwords/all-en.json` alongside single words. For the first pass we kept
expressions with a lemma flag (`L`) and a common part of speech in the English Wiktionary
index. The index supplies spellings. Two corpora supply the counts in the list.

- `bnc-gardner-davies` uses the 100 verb-particle lemmas in Appendix A, including
  inflected verbs. `count` covers the whole construction across senses. The denominator
  is approximately 100 million British National Corpus words.
  [Gardner and Davies, 2007](https://www.mark-davies.org/articles/davies_31.pdf)
- `streusle` counts strong MWE annotations (`smwes`) by `lexlemma` across the train,
  dev and test JSON files. Token links identify expressions even across an intervening
  object. We kept expressions from at least two distinct reviews (`documents`, the
  sentence ID without its last component). The denominator is 49,471 tokens excluding
  punctuation and symbols. These are web-review frequencies and favor terms like
  *customer service*. We used the learner spelling *used to* for the auxiliary and
  omitted the token lemma *be suppose to*. STREUSLE annotations are CC BY-SA 4.0.
  [STREUSLE corpus revision](https://github.com/nert-nlp/streusle/tree/8ba61fe4f216e7967500a862554a4fff79d25f5d)

For these rows `zipf` is log10(occurrences per billion corpus words), rounded to two
decimal places. Where both sources cover a headword, the larger BNC supplies its count.
For another pass, match dictionary lemmas against a corpus that marks expressions or
their grammatical relations. Keep the source and raw count with the score so a larger
or more representative corpus can replace it.

## Frequency of the six-language multiword additions

The 1,840 headwords approved on 5 December use `source: ud-ted-books`. Each row
keeps the counts from the two Universal Dependencies 2.17 treebanks for its language
(`ud_hits`), TED2020 v1 transcripts (`ted_hits`), and published Almonium originals
(`book_surface_hits`). The treebank counts include verb lemmas and linked particles.
The transcript and book counts use surface matches and can include literal senses.

For placement in the generation list, sum the three counts, divide by the total
tokens below, and take log10 of the resulting occurrences per billion, rounded to
two decimals. PARSEME annotations helped identify expressions and are excluded
from that sum because their examples can overlap the treebanks.

| Language | Treebank tokens | TED tokens | Book tokens |
|---|---:|---:|---:|
| English | 419,182 | 7,468,116 | 4,872,157 |
| German | 3,294,205 | 4,594,662 | 1,035,902 |
| French | 417,717 | 7,540,147 | 1,879,910 |
| Spanish | 874,085 | 6,840,140 | 256,625 |
| Italian | 511,727 | 6,009,387 | 40,670 |
| Portuguese | 473,421 | 5,300,178 | 462,153 |

## What it is

A learner's dictionary the product owns: one entry per headword, written by a model once and served
to every reader. The default languages are **en, de, fr, es, it, pt, uk, ru, pl, nl**. Since 24 December 2026
the four newest languages use the same writers, repair, ingest and automatic publication as
the original six. `prompting.TARGET_LANGUAGES` drives the host scripts. The Entries page
offers the same languages. Japanese, Korean and Chinese remain on trial.

The first four-language batch is in `review-family-20261223`, approved with the
`written-for-the-dictionary` marker. Regular runs use the normal writer folders. An
unmarked review folder stays private even for a language already published.

An entry is everything one spelling stands for. It holds lexemes (one word with one paradigm: a
different sound, part of speech, gender or inflection is a different lexeme), and each lexeme holds
senses.

## Names

Three shapes exist. Their numbers are the schema versions, and a prompt writes exactly one shape.

| Schema | Written by prompts | What it is | Where |
|---|---|---|---|
| 2 | v1, v2, v3 | The first dictionary: glosses and review cues inside every sense, one register label | 49,000 entries in `out/cc-claude-opus-5-5/` |
| 3 | v4oct, v5, v6 | October: schema 2 plus regions by country or UN area with an extent, domains, pronunciation notes and, from v5, the Wiktionary senses each sense was written from (`from`) | `entry.schema.json`; the backend read this one until 18 November 2026; about 730 drafts under `out/grounded/` |
| 4 | v4, v4.1, v4.2, v4.3, v4.4, v4.5, v4.6, v4.7, v4.8, v4.9, v4.10, v4.11 | November: the core only, no glosses or cues; labels on separate axes, frames and collocations, spellings by variety, multiword and contraction lexemes, typed relations | `entry.schema.v4.json`; 31,000 entries in `out/*-v4/`; the backend reads this one, as ingest cleans it |

Two traps, both from the weeks the lines were apart:

- Entries written from 11 to 17 November say `"schema_version": "3"` in their meta and mean schema 4.
  Nothing on disk was changed; `prompting.schema_of_meta` reads them right.
- `prompts/entry_writer/v4.md` is November's prompt. October's prompt of that name is `v4oct.md`.

A writer directory ending in `-v4` holds schema 4 whatever prompt wrote it; the prompt and the hash
of its exact text are in each entry's `.meta.json`. A prompt change never starts a new directory.

## Where everything is

- Code: `lexicon/` of this repository, on `develop`. It runs on a host from a checkout, not in the
  studio's image, so a push changes nothing running until the host pulls.
- Entries: the private repository `almonium-lexicon-data`, whose work tree is `out/` itself
  (`lexicon_data_sync.py`, every five minutes). The written text is paid for. Until 24 December 2026 it was never edited; since then the file is the entry and is kept in today's shape ("An entry file is the entry").
  Its history is a safety net: it brings back an entry a job overwrote, and it is how git merges what
  two machines wrote. Git keeps each version of a changed file whole until its own clean-up packs
  them; the sync runs that clean-up in the foreground (since 23 December 2026), because systemd ends
  whatever a finished job leaves in the background.
- The owner's machine is not the only writer: a cloud session writes with the same writer into its
  own clone, and another machine or account may. Every run of the sync first takes in what the
  data repository holds, its own branch and every branch `claude/*`, then pushes; a word written
  on both sides keeps the machine's entry. A cloud session pushes a branch `claude/*`, which is
  safe whatever version of the sync a machine runs.
- Writers are started and paused from the studio's Operations page, Entries tab.
- `docs/LEXICON_TOUR.md`: the fewest real entries that between them show everything the shape can
  say (`tour.py` picks them, and keeps the ones it picked before so that the apps' checks stand), serving as the UI contract of what real entries can show across the
  web and mobile clients (`tour.py --fixture PATH` can also emit the matching published JSON
  entries). Any change to `entry.schema.v4.json` must also update `tour.py` (detectors and
  `EXPECTED`) and regenerate `docs/LEXICON_TOUR.md` (`tests/test_tour.py` guards against schema
  drift).
- Run `python3 lexicon/tour_contract.py` to check field coverage without the private corpus.
  The same guard runs in pytest. Classify every declared property in
  `lexicon/tests/discover/fields.json`. A tested field names a word and an asserted API path
  in `checks.jsonl` (tour features) or `additional.jsonl` (extra examples). Both clients must
  share a positive text expectation. Explain internal fields and unsupported cases separately.
  The inventory covers property names. Enum members and arbitrary combinations need their
  own examples. When the contract changes, run `python3 scripts/lexicon-tour/run.py` from
  the backend for publication, API and client verification. Its `docs/LEXICON.md` describes
  the prerequisites and the reviewed coverage report.
- Another machine has the code and the entries after a pull and a sync, and none of the tables
  the checks read: `wiktionary/` is built, not kept. `lemma_index.py --langs en,de,fr,es,it,pt,ru`
  builds the index of the English edition (the gate, the witness and the evidence block read it),
  and `open_sources.py --fetch` downloads the other sources (1.6 GB, kept in `wiktionary/sources`
  unless `--from` names another folder) and builds theirs, the own editions' meanings among them.
  Writing without evidence needs only the first.
- The reader of every sample is GPT Astra 6.2 at extra-high effort in the ChatGPT app, one file a
  chat (the owner, 19 November 2026); the answer files do not say so themselves. The app searches
  the web as it reads: one file had it look at 169 sites, the Oxford, Cambridge and Collins
  learner's dictionaries first. So the reader that was measured reads with the dictionaries
  open, and every count in this document is that reader's. The review loop's reader seat for the
  Codex command line is to be given the same model and effort, and searches by default
  (`:search`, "The review loop").
- A backend's table of spellings (what a word with no entry is: a form, a name, a misspelling)
  is loaded by `publish_spellings.py` from the same index, once per backend and again only after
  the index is rebuilt; see "When the dictionary has no entry".
- The dictionary is a service of its own, the `almonium-lexicon` repository, with its own database:
  "One dictionary for both environments". This repository keeps the writers (`lexicon`)
  and the backend's side of it. The sections below were written while the backend held the
  dictionary: where one says the backend stores, validates, publishes into or serves entries,
  clips or spellings, that is the service now, at the same paths (`/internal/lexicon/...`,
  `/public/lexicon/...`) under `https://lexicon.almonium.com/v1`.
- Backend: `learning/lexicon` asks the service and holds what members do to the dictionary (reports,
  comparisons). The service reads schema 4 as ingest publishes it and nothing older; see "The
  backend reads schema 4". Its copy of the schema is derived (`published_schema.py`, which writes
  into the service's repository checked out beside this one), and is derived again whenever the
  writers' schema gains a key, as it did with `context` on 19 November.
  The same script writes a second file, `lexicon/entry.public.schema.json`, which the service serves at
  `/public/lexicon/schema` for the Lexicon API page's download: the published schema without what is the
  pipeline's own (`source`, `dropped`, `retired_lexemes`, a lexeme's `retired`). The web client links to
  the backend's address of it, which sends the browser on to the service, and keeps no copy. A sense's
  `from`, the evidence pipeline's note of the Wiktionary senses it covered, is dropped by
  ingest and is in neither file (26 November 2026).

## How a word becomes an entry

Today, for schema 4:

1. **List.** `headwords/<name>-<lang>.json`, most frequent first.
2. **Gate** (`lemma_gate.py`, free). Wiktionary's verdict on the spelling, from an index built once
   by `lemma_index.py`: an inflected form or a bare abbreviation is not written.
3. **Write** (`claude_code_writer.py`, Opus at high effort, prompt v4.20). The entries of the shape before
   schema 4 are gone (17 December 2026, the owner: written afresh costs no more than mending, see
   "The older words, to be written again"), and with them `v3_entries.py`, `mend_v4.py`,
   `--rewrite-older` and the old glosses under `out/carry/`. A writer on
   Google's plan (`seat_writer.py --for-dictionary`, Gemini 4 Neon or Carbon) writes to a
   `review-writer-*` folder marked `written-for-the-dictionary`; since 2 December 2026 every step
   below reads those folders with the v4 writers' own (`prompting.dictionary_folders`). Where two
   writers have a word, both files stay and ingest shows one by `prompting.WRITER_PREFERENCE`
   (owner, 3 December 2026): Opus, Codex, Neon, Fable, Carbon, then mends, a refusal giving way to
   the next entry with senses. Until then no ingest read them: 7,727 entries
   (6,061 Italian by Carbon) were written and every other writer skipped their words.
   Since 3 December 2026 the writer asks through the studio's gateway (`plan-manage ask`,
   `review_v4.ask_gateway` with `prompt_cache`), which chooses the account, a plan signed in on the
   machine or an API key, by the switches and limits on its dashboard; a provider switched off there
   stops the writers. `seat_writer.py --for-dictionary` does the same. `LEXICON_DIRECT=1` calls the
   CLI on the shell's own login as before. Measured on two words: 19,287 tokens read from the
   cache, as before the change.
   With `ALMONIUM_GATEWAY_URL` set to the processor's API the request is handed to a plan worker that
   is already running (`review_v4.ask_running_gateway`) instead of starting the command for each
   word: a new word took 7.7 seconds that way against 26 to 32 through the command, and a word
   bought before came back from the ledger in 0.1 seconds at no cost.
   **Repair** (`repair_v4.py`; free rules, then a small paid call for an entry they cannot mend).
   A written entry the schema does not allow is mended or kept out; see "Broken entries".
4. **Audit** (`check_v4.py`, free). Every fault a program can see, sorted into what is fixed for
   free, what needs a paid patch of one field, and what a rule must settle.
5. **Ingest** (`ingest_v4.py`, free, rerunnable; since 3 December 2026 it derives again only the
   entries something changed for, and `--all` derives every one: Italian's 15,700 take 7 seconds
   whole and 2 to 3 with nothing changed, the rest being the reading of every entry to find the
   words written under two spellings); "How long a new entry waits to be
   published" has what the host's pass does about that). Ids for lexemes and senses that survive a rewrite,
   leaked lexemes dropped, a word written under two spellings kept once with an alias, a headword
   rejected as an inflected form or a spelling pointed at the entry that holds its word, the
   sounds put in the form the dictionary prints (a syllable dot before every stress mark inside a
   word, an Italian double consonant written twice, the *ll* of Spain as /ʝ/), and *être* or
   *essere* given to every French or Italian pronominal sense.
   When a reviewer rewords a definition, Studio records the reviewed sense UUID and the exact
   wording it saw. Ingest applies the edit to that UUID and preserves it across rebuilds. A stale
   published definition is reported as an editorial conflict, and the last good entry stays in
   place. Whole-entry rewrites still match senses by definition.
6. **Witness** (`witness.py`, free). The gender, the plural, the stressed syllable and the sounds
   an entry states, held against what Wiktionary states for the word. See "Witnesses".
7. **Second look** (`settle_v4.py`, a small paid call for an entry the witness lists). A model is
   shown the word, what the entry has and what every source has, and changes the fact or keeps it
   with a reason; a change stands only if the sources then agree. See "The second look".
8. **Review loop** (`review_v4.py`; a reading of every entry by a second model family, and a small
   paid call for the one entry in four it finds a fault in). The writer answers each finding,
   a third model rules where the two disagree, and what is upheld is a patch. See "The review
   loop". Built and tried on 19 November 2026; not yet run over the dictionary.
9. **Measure** (`measure.py`). A random sample read by a second model family against a human
   dictionary, counted by kind of fault. See "Measuring the entries".
10. **Publish** (`publish_entries.py`, free). The clean entries of `out/lexicon-s4/` go to the backend,
    which checks each against the published schema and takes it; see "The backend reads schema 4".
    Since 3 December 2026 the Oracle host does steps 5 and 10 by itself: a timer there looks every
    five minutes for entries that arrived through the data repository, ingests, and sends the
    dictionary service (`lexicon.almonium.com`, the one copy production and staging both ask) what
    it has not taken yet (`publish_entries.py --changed-only`, which remembers what was accepted in
    `out/lexicon-s4/_published/`). The host is the machine that publishes there, so that one place
    decides what the dictionary holds; the owner's machine keeps no dictionary and publishes nowhere.
    `lexicon/host/publish-entries`, which infra installs.

Steps 3, 7 and 8 are models, 7 only for the entries a program has named. Steps 2, 4, 5 and 6 are programs: they cost nothing, give the same answer
every time, and can be run again over every entry whenever a rule is added. A fault found in a
review becomes a rule there when a program can decide it (a stress on the wrong syllable of a
Spanish word), a sentence of the next prompt when only a writer can (which phrases are frames),
and a line in the review file when the reviewer was wrong (what Attr means).

October's line built the other half, for schema 3 (`entry_pipeline.py`): Wiktionary evidence in the
request, each sense citing the Wiktionary senses it covers, then repair, checks, facts filled and
settled against the evidence by code, and a verdict (ready, disputed, held). It also has the tools
to judge writers: a calibration set with known facts and a blind-pair judge.

## One shape: what schema 4 takes from each line

The proposed [vocabulary topics](LEXICON_TOPICS.md) describe what a meaning is about.
[Communicative functions](LEXICON_FUNCTIONS.md) describe what a speaker does by using it.
Both are study deck designs outside the current schema.

Decided 17 November 2026: schema 4 stays, and takes the best of both.

| From November (already in schema 4) | From October (to add) |
|---|---|
| No glosses or cues in the core; they are passes of their own | Regions by country or UN area with an extent (only, mainly), one way to say where anything is used |
| Labels on separate axes: formality, attitude, time, style, normativity, domain | `from`: the Wiktionary senses a sense covers |
| Frames per sense | Pronunciation notes (less common, older, newer) |
| Spellings by variety on one lexeme, so *color* and *colour* are one word | Facts checked and filled against Wiktionary by code |
| Multiword and contraction lexemes with their parts | A sense key kept across rewrites in the backend, every published version archived |
| Typed relations, antonyms per sense | Homophones computed by the backend |

All of it is reached by code or by small passes. Nothing written is written again.

Since 17 November the schema holds October's regions, pronunciation notes and `from`, and prompt v4.2
writes the first two; `from` waits for the citing pass.

## Prompt v4.2

v4.1 plus five rules, tried on 36 trap words (all valid, each behaving as described):

- **A headword that is also an inflected form** returns only what it is the lemma of, October's v6
  rule: *saw* gives the tool and to saw, *left* the adjective, adverb and noun; *glasses* and
  *Eltern* are plural lexemes; *arms* and *esposas* are rejected naming the lemma whose entry holds
  the plural sense; *interested* is an adjective, *signed* a reject naming *sign*.
- **Regions** as October wrote them: a country or UN area with an extent (*boot* of a car: en-GB and
  en-AU only; to *table*: mainly en-GB in one sense, mainly en-US in the opposite one).
- **Pronunciation notes** on a second reading (less common, older, regional).
- **Parts of a compound written as one word**: *Arbeitszimmer* is Arbeits (Arbeit) + zimmer (Zimmer),
  *toothbrush* is tooth + brush. Phrases and contractions already listed theirs.
- **Politeness**: familiar (du, tu, tú) and polite (Sie, vous, usted, Lei).

Entries written under v4 and v4.1 lack the compound parts and the politeness label; both are small
passes over the words concerned, not rewrites.

## Prompt v4.3 and the example entries

A writer is shown reviewed entries of its own language, the one change the literature measured as
raising rule-keeping (78% to 95%). They are our own entries, not a published dictionary's: those
belong to their publishers and do not have our shape.

How a language gets them:

1. `gold_candidates.py` picks twenty faultless entries of plain common words into
   `gold/candidates/<lang>.json` and writes `gold/review/<lang>.md` for a reviewer.
2. A model of another family reviews them strictly (GPT did all six languages). Its answer is kept
   as it came in `gold/answers/<lang>.md`.
3. `gold_candidates.py --take gold/answers/<lang>.md --lang <lang> --pick a,b,c,d,e` takes the
   corrected entries named (or the candidate, where the verdict was "use as it is"), puts in the
   syllable dots by ingest's rule, and stops on any that fails the schema or a check. The result
   is `gold/<lang>.json`. Where a taken entry breaks a rule the prompt got after the review, the
   correction is ours and stands apart from the answer, in `gold/own/<lang>.json` (two so far:
   notes the French and the Italian reviewer wrote in their languages).
4. The language is added to `prompting.GOLD_SINCE` with the prompt version that first shows them.

A prompt version renders the same text for a language for ever, because its hash is in every entry
written with it (`tests/test_gold.py` pins them). So a language whose examples arrive later gets
them in the next version, and a gold file in use is not edited.

English has its five since v4.3: *lake* (plain noun), *afford* (verb with frames), *aware*
(adjective used after a verb), *institute* (two parts of speech, a formal sense), *hall* (a regional
sense). Of the twenty candidates the reviewer passed one as it was, corrected sixteen and refused
three. What it found in most of them became rules of v4.3:

- **The syllable dot before a stress mark** (/ɪn.ˈstɪ.tuːt/, not /ɪnˈstɪ.tuːt/). A quarter of the
  transcriptions written so far lack it (12,971 of 52,398). Ingest now adds it by rule, free, and
  the audit counts it.
- **Grammar that holds for one sense only** goes on the sense, with a note where a code does not
  say it. *Position: attributive* had been put on whole adjectives.
- **No list of instances in a definition** ("such as...").
- **A fixed phrase that is an entry of its own is not a frame.**
- **Antonyms only where the two are true opposites**: not *hill* and *valley*, *write* and *read*.

Tried against v4.2 on the same twenty English words: both wrote twenty valid entries; missing dots
went from 4 of 53 transcriptions to 0 of 57, the weak antonyms went, senses rose from 50 to 56
(the reviewer's commonest complaint was a missing sense), and the price rose 13%, from $0.0286 to
$0.0323 an entry, for the longer instructions and the extra senses.

## Prompt v4.4

German and Spanish have their examples since v4.4:

- German: *nötig* (adjective with frames), *Nachricht* (noun with a plural-only sense), *fällen*
  (verb with frames and a confusable), *perfekt* (adjective and noun, stressed differently),
  *Trainer* (a sense of Austria and Switzerland). Of twenty candidates: two passed, twelve
  corrected, six refused.
- Spanish: *lunes*, *estudiar*, *enorme*, *responsable* (adjective and noun of common gender),
  *genial* (adjective and adverb, informal), *café* (noun and adjective, a colour sense mainly of
  Latin America). Of twenty: three passed, thirteen corrected, four refused.

Both reviews also named places where the rules contradicted themselves or said too little. What
v4.4 changes, for every language:

| Found | Rule in v4.4 |
|---|---|
| The German plural classes had no umlaut alone (*Vater*, *Väter*) | `-¨` is listed; the writers already used it |
| "List only irregular forms" against "a German verb lists its preterite and participle" | The forms the language's rule names are listed even when regular; beyond them only what a learner could not build |
| A definition narrowed to the typical case: a *Richter* decides guilt, a *Nachricht* is short, *responsable* means at fault (the commonest fault in both languages) | A definition holds for every use of the sense and says no more than the word means |
| A remark on grammar or field inside a definition (*vor Adjektiven:*, *en boxeo*) | It is a frame, a note in the sense's grammar, or a domain label |
| A construction made into a sense (*recién* + participle and *recién* + verb) | A difference of construction is a frame; one used in part of the language is a grammar note |
| A serving of a drink as a sense; a meaning found in one idiom as a sense | Neither is a sense |
| An adverb hidden in a note on the adjective (*genial*) | Every part of speech in ordinary use has its lexeme |
| *sich verkaufen*, *caerse*, *matarse*: one "reflexive" for four different things | A reflexive use with its own meaning is a sense, with a note when the pronoun does not mean "oneself" |
| A region for where the thing exists (*Kreis*); "only" where "mainly" was true; two countries named for a use of all Latin America | A region says where the word is used; "only" only when sure; the area rather than a few of its countries |
| A domain on an everyday word (*Tor* in football) | Domain is for a specialist sense only |
| *período* and *periodo* are said differently and one sense belongs to one of them | A reading may name its `spelling`, a sense its `spellings` (new in the schema) |
| *electo* is used only in one construction | A form may carry a `note` (new in the schema) |
| A form that is two cells at once, joined so that it named cells that do not exist | Values of one feature are joined; otherwise the form is listed twice |
| *sólo* called pre-reform; *fué* dated to 2010 | *sólo* and *éste* are spellings still allowed; *fué* went in 1959 |
| "Phonemic IPA" for what is a dictionary's broad transcription with set conventions | Called that |
| *das Sterben* written beside *sterben* | A German infinitive used as a noun is a lexeme only with a meaning of its own (*das Essen*) |
| Notes in two languages | Notes are in English, as "why" and "reject" are |

Tried on twenty words each of Spanish, German and English against v4.3, and fifteen more on the
final text: every entry valid, no transcription without its dot.

| | Spanish v4.3 | v4.4 | German v4.3 | v4.4 | English v4.3 | v4.4 |
|---|---|---|---|---|---|---|
| Senses | 75 | 82 | 64 | 58 | 56 | 53 |
| Frames | 49 | 94 | 51 | 81 | 63 | 59 |
| Domain labels | 3 | 2 | 5 | 1 | 0 | 0 |
| Price an entry, prompt cached | $0.045 | $0.052 | $0.044 | $0.045 | $0.032 | $0.031 |

The examples roughly double the frames in the two languages that had none to look at. Senses
moved both ways: Spanish gained the adverb of *directo* and the uses of *caer*, German lost the
serving of *Bier*, the noun *Sterben* and the region of *Kreis*, which the review asked for, and
also the figurative *Richter*, which it did not. Twenty words do not settle more than that.

Two things the Spanish review raised are left as they are: es-ES writes *ll* as /ʎ/, the
traditional model most printed dictionaries show, though most of Spain says /ʝ/ (a one-line rule
in ingest either way, when decided); and *Refl* stays one value, with the note saying what kind.

## Prompt v4.5

French has its examples since v4.5: *hôpital* (noun with an irregular plural), *continuer* (verb with
*à* and *de*), *normal* (adjective, a frame with the subjunctive), *historique* (adjective and
noun), *couple* (masculine and feminine lexemes, a familiar sense mainly of Canada). Of twenty
candidates: three passed, twelve corrected, five refused.

Half of what the French review found was v4.4's subject already (a definition narrower than the
word: an *avion* carries passengers, a *port* is on the coast, a *couple* is married). What is new:

| Found | Rule in v4.5, or fix |
|---|---|
| *s'expliquer* written under a verb that "takes avoir": three in five French pronominal senses lacked *être* | A French or Italian pronominal sense says `auxiliary: be`. For what is written, ingest sets it by rule, free: 73 of 119 French and 16 of 78 Italian pronominal senses |
| *permettre* derived from *mettre*, *chanson* from *chanter*; *port* derived from *porter* in all its senses, the harbour too | `derived_from` is for a word built inside the language, not for a common ancestor; a relation may list the `senses` it holds for (new in the schema) |
| *ben*, *cool*, *voilà* defined each in its own way ("mot de l'oral qui...", "exprime...") | A word with no meaning to paraphrase is defined by what it is used for, opening as the language's learner's dictionaries do ("used to ...", "sert à ...") |
| "Cool ! On part demain." as one example | An interjection stands inside its sentence, after a comma |
| *normal* marked predicative in a sense that also stands before a noun; *couple* marked singular only | Position and number only for what is never used the other way |
| `standard_alternative` on a sense with no normative label | Only with nonstandard or proscribed |

Tried on twenty French words against v4.4, and on twenty-two words of the other five languages:
every entry valid. French senses went from 64 to 74 and frames from 61 to 105, no pronominal
sense lacked its auxiliary (two did), and the price moved from $0.043 to $0.045 an entry.
Definitions outside six to fifteen words went from one to four, which the audit counts.

## Prompt v4.6: one prompt, every language with its examples

There is one prompt. Its version is the same for all six languages, and a writer of any language
gets the same rules. What differs by language is only what has to: the five or six example entries,
which are in the language; the list of its sounds; and a line or two of its own grammar (the German
plural classes, the French *h aspiré*, which auxiliary a pronominal verb takes). The versions v4.3
to v4.6 came one after another only because the six reviews did; from v4.6 every language sees its
own examples and no review is outstanding.

Italian and Portuguese have their examples since v4.6:

- Italian: *museo*, *iniziare* (avere in one sense, essere in another), *recente*, *minimo*
  (adjective and noun), *fenomeno* (an informal figurative sense). Of eighteen candidates: two
  passed, thirteen corrected, three refused.
- Portuguese: *computador*, *escolher*, *global*, *policial* (adjective and two nouns, one mainly
  of Brazil), *ciência* (a formal sense, spellings of before 1911). Of twenty: two passed, fourteen
  corrected, four refused.

These two reviews found little that was new, which is the sign the rules are settling:

| Found | Rule in v4.6, or fix |
|---|---|
| Italian double consonants written three ways (/ˈfatːo/, /ˈfatto/, /ˈfatː.o/), because a long mark left no place for the syllable dot | Written twice with the boundary between, /ˈfat.to/, /ˈpit.tsa/. Ingest rewrites what is written by rule, free: 706 of 3,400 Italian transcriptions |
| "essere when intransitive" is wrong for *ho iniziato a lavorare* | A verb with both auxiliaries says `both`, and each sense gives its own |
| *lidar com* called transitive in Portuguese, *schaden* + dative intransitive in German | Transitive means a direct object, in every language; the frame shows the preposition or case |
| Three reviewers joined persons as the prompt asks (*mantenga*: 1,2,3) and the schema refused it | A schema bug: Person could not be joined, every other feature could. Fixed |
| *francês* defined without the word *França* ("of the country whose capital is Paris") | The country's name may stand in the definition of its people and language |
| A national stereotype in an example | No stereotype of a people or a group |
| es-ES wrote *ll* as /ʎ/, the old norm; nearly all of Spain says /ʝ/, as Mexico does | es-ES writes /ʝ/. Ingest rewrites the 47 readings written the old way |

Tried on twenty Italian and twenty Portuguese words against v4.5, and thirteen words of the other
four languages: every entry valid; no Italian double written the old way (nine were); frames went
from 55 to 73 in Italian and from 48 to 61 in Portuguese; the price stayed at $0.043 an entry in
Italian and went from $0.046 to $0.051 in Portuguese.

## Prompt v4.7: "mainly"

The first measurement (below, "Measuring the entries") found the entries' weak place: a grammar
tag that claims more than is true. *Soap* uncountable, though one says *two soaps*; *rushed* only
after a verb, though *a rushed commuter*; *bloggen* intransitive, though one blogs a text.

A learner's dictionary does not choose between "only" and nothing: it prints "usually before
noun" beside "only before noun". So does the shape now, with the word it already uses for where
a sense is spoken. A grammar, of the word or of one sense, may list under `mainly` the keys whose
value holds for most uses and not all:

    "grammar": {"position": "Attr", "mainly": ["position"]}      usually before a noun
    "grammar": {"countability": "Mass", "mainly": ["countability"]}    uncountable, except for kinds of it

A key not named holds without exception. The keys are countability, valency, position, number and
comparable. There is one step, not three: "sometimes" is not a restriction at all, and is said by
Both or by leaving the tag out; "never" is the other value said without `mainly`.

v4.7 also asks for these five tags as a learner's dictionary of the language prints them and to
leave out the one the writer is not sure of; gives pt-PT its vowels before the stress as "usually
ɨ, ɐ, u, but give each word what European dictionaries give it", where the old text stated the
reduction as a rule; and lists the weak vowels of English and German that the writers already
used.

Tried on forty-one words the measurement had flagged, written again under v4.7: all valid, and
twenty of them use `mainly`. Of thirty-one claims too strong, twenty-four no longer stand: hedged
(*Wald* countable, mainly; *telescopic* before a noun, mainly), dropped (*burnt* not comparable)
or widened to Both. Seven stand as they were. Of the seven pt-PT vowels three are right now, one
of them the prompt's own example, and four are unchanged (*inclusive*, *otomano*, *travesti*,
*envolvente*): what a writer does not know, a rule does not teach it, and those wait for a check
against a source.

The entries written before v4.7 keep their claims. Which of them are too strong only a pass over
them can say; what ingest can do without one it does (a value of the whole word that one sense
contradicts goes to the senses it is true of).

## Prompt v4.8: frames and collocations

Until v4.7 a sense had one list, `frames`, and a count of 36,300 of them (below, "Frames") found
two things in it. From v4.8 a sense has two lists (of at most three each then; five frames and ten
collocations from v4.9):

    "frames": ["decision on sth", "decision to do sth"]          how the word is built into a sentence
    "collocations": ["make a decision", "a tough decision"]      which words it is said with

- **A frame** is grammar: the preposition, the case or the kind of complement the word takes, with
  every open place marked. It always has one, and each language writes it one way, which the
  prompt now states for every language (the table under "Frames").
- **A collocation** is vocabulary: a particular word the sense goes with that a learner could not
  guess and would get wrong from another language (*make* a decision and not *do* one, *принять
  решение*, *薬を飲む*: medicine is drunk), or a set phrase the sense lives in (*in the lead*). It is
  written as it is said and has no open place.

The two are apart because they answer different questions, and neither follows from the other. A
frame filled in is a collocation only when the filling is the thing to learn (*pay sth* teaches
nothing by *pay a bill*, and something by *pay attention*). A word with no frame at all has
collocations (*rain*: *heavy rain*, *in the rain*; *sleep*: *sleep soundly*), and a word can have a
frame and no partner worth teaching (*dislodge sth from sth*).

What changed with it:

- The prompt's own example has *in the lead* and *take the lead* as collocations, and the reviewed
  examples of every language are shown with their frames sorted the same way (`gold/v4.8/`,
  twenty-nine senses re-sorted by hand, nothing added; Italian's and Portuguese's open places put
  in the table's spelling). The files of v4.7 stay as they are, since entries were written with them.
- An idiom a learner needs goes among the collocations, where the prompt used to send it to the
  frames.
- The notes that told Russian and Japanese how to write a frame give way to the one paragraph
  every language now has.
- **Ingest sorts what is already written**, for free (`sort_frames`): a frame with no open place
  moves to the sense's collocations, up to the ten a sense holds. Of the 36,300 frames counted,
  about 12,100 move, a third (English 33%, German 32%, French 40%, Spanish 35%, Italian 36%,
  Portuguese 33%, Russian 26%). What it reads as an open place is generous on purpose, the old
  abbreviations and full words too, so that a pattern is never taken for a pairing; one word alone
  (*suicidarse*, *勉強する*) is the form of a pattern and stays. The audit names both faults among
  those ingest puts right.

Tried on forty-one words that had no entry (`headwords/v48-check-*`, $4.77): all valid, and not one
frame without an open place or in another spelling, in any of the eight languages. Of 113 senses
69 have frames and 81 have collocations, 1.5 a sense: *одержать победу*, *сделать вывод*, *fall
into disrepair*, *offer your condolences*, *Appetit bekommen*, *約束を守る*. *Disrepair*, *rutina*,
*fortuna* and *薬* have collocations and no frame. The weak place is the pairing anyone would build
(*зависеть от обстоятельств*, *partager sur les réseaux sociaux*), which the prompt asks to leave
out and a few entries have all the same. The entries are no longer than before.

A test holds the three tables together: every frame the prompt quotes as a model is read by ingest
as open and left as spelled, and every collocation it quotes would be moved if written as a frame.

**The mender had to follow.** A mend returns a patch, and the patch of mend-v2 could give a sense
frames and nothing else: under the rules of v4.8 a mended word would have had no collocations at
all, where v4.7 had let it put them among the frames. mend-v3 is mend-v2 with both lists in its
instructions and in what a patch may set. Nine older words mended with it (`mend-v3-check`): all
valid, frames in the table's spelling, and collocations such as *ask for forgiveness*, *sich
schwarz ärgern*, *infliger une punition*.

**What sorting cannot give.** Ingest files what the writers wrote where it belongs; it does not
write what they were never asked for. After sorting, of the 59,355 senses of the 31,914 entries
written before v4.8, 29% have a frame and 15% a collocation, 0.2 collocations a sense. The fifty
entries written under v4.8 have a frame on 60% of their senses and a collocation on 71%, 1.5 a
sense. The trial words were chosen for having both, so the gap is smaller than that, but it is
real: an entry of before is right and thinner. The 48,600 older words still to mend get both lists
as they are mended. For the entries already in schema 4, a pass that returns only the two lists is
the way, most frequent first: see Pending.

## Prompt v4.9: a frame a program reads, and the word's common company

Two things the owner asked of v4.8 on the day it was made.

**A frame has to be usable by a program**, to find the word's use in a reader's text. A frame stays
a string a learner reads, and the string is formal: a headword, the words fixed around it, and
open places written with the marks of the table under "Frames". `ingest_v4.frame_parts` reads it,
and the clean entry carries the result beside the frames, as `patterns`:

    "decision on sth"       [{"head": "decision"}, {"word": "on"}, {"slot": ["thing"]}]
    "afford to do sth"      [{"head": "afford"}, {"slot": ["verb"], "form": "to-inf"}]
    "warten auf + Akk"      [{"head": "warten"}, {"word": "auf"}, {"slot": ["any"], "case": ["Acc"]}]
    "платить кому за что"   [{"head": "платить"}, {"slot": ["person"], "case": ["Dat"]}, {"word": "за"},
                             {"slot": ["thing"], "case": ["Acc", "Nom"]}]
    "il est normal que + subj"   [... {"word": "que"}, {"slot": ["clause"], "mood": "subj"}]

A slot says what stands there (person, thing, verb with its form, clause with its mood, adjective,
place, direction) and, in German, Russian and Ukrainian, the case. The model is not asked for any
of this: it writes the string, and code reads it, so the two cannot disagree. Three rules make the
string readable:

- **One frame, one pattern.** *decision on/about sth* is two frames. A slash stands only between
  two open places of one position (*sb/sth*, *кого/что*); no brackets. v4.9 asks for it and lets a
  sense have five frames; ingest splits what was written before (`split_frames`, 2,100 strings),
  frames and collocations alike.
- **An open place is never a word.** *etwas* and *qualcosa* for a place cannot be told from the
  words; the abbreviation can.
- **The headword is in it**, in a form that begins like the lemma, one of its spellings or, for
  Japanese, its reading.

Of the 24,400 frames written before v4.8, after ingest's sorting, 93.4% read: English 96.5%,
Portuguese 96.7%, Spanish 95.6%, Russian 93.9%, French 93.7%, Japanese 87.9%, German and Italian
86%, where one frame in ten has the open place as a full word. All 137 frames written under v4.8
read, and 90 of the 92 of the v4.9 trial. A frame that does not read has no `patterns` entry and
is named by the audit ("frame a program cannot read", with why). Finding a frame in a sentence
still needs what the studio has, lemmas and a parse, because words move (*Ich warte seit
einer Stunde auf dich*); the parts say what to look for.

**Collocations are the word's common company, up to ten.** v4.8 allowed three and asked for the
ones a learner could not guess. v4.9 asks for the common ones, as many as are really common, those
a learner would get wrong first: the order is the priority, and a client that shows three shows
the three that matter. A word that goes with nearly every word of its kind (*big*, *good*, *very*,
*to have*) is still not one. The prompt's own example shows it on *lead* (*take the lead*, *in the
lead*, *hold the lead*, *lose the lead*, *a narrow lead*, *a comfortable lead*).

v4.9 also says that a grammar note states what is usual as usual, and a rule without exception
only where there is none: of the sixteen claims the Japanese count found, eight were notes that
said "follows" or "cannot" where "usually" was true.

Tried on thirty-two words that had no entry (`headwords/v49-check-*`, $4.54): all valid. A sense
has 4.1 collocations, a first sense 6.0, where v4.8 gave 1.5: *faire grève*, *être en grève*,
*préavis de grève*; *adquirir un hábito*, *colgar los hábitos*; *тяжёлый характер*, *не сойтись
характерами*; *пройти проверку*, *провести проверку*; *影響を与える*, *影響を受ける*, *影響を及ぼす*.
No frame holds a choice of words. One entry of the thirty-two (*finestra*) wrote two collocations
as frames, which ingest moves. The entries are 5% longer.

## The backend reads schema 4

This part is about the product backend and the dictionary service, and stays in the backend's
`docs/LEXICON.md` under the same heading.

## Prompt v4.10: what a value claims

Written on 18 November 2026 from the second sample's eight reviews. Three of its changes are to the
writer and one is to the reviewer; v4.9's text is as it was (pinned).

- **A grammar value says how the word is ordinarily used.** v4.7 to v4.9 said a value "holds
  without exception", with `mainly` for everything else. No learner's dictionary means that by
  "uncountable" or "transitive", and a reviewer who can think of one exception then reports a
  claim: one new entry in six had one. From v4.10 a value is what such a dictionary prints,
  `mainly` is kept for a word whose other use a learner meets in ordinary text (*soap, two soaps*;
  an adjective often used after a verb too), and the review file tells the reviewer the same: a
  value is a claim only when a learner's dictionary would not print it for the word.
- **Attr is "joined to a noun", on whichever side the language puts it.** The schema value never
  meant "before a noun"; the prompt and the review file glossed it so, and eight French and Italian
  adjectives that follow their noun were reported for it.
- **A phrase that is not complete without what follows it is a frame**: *in favour of sth*, never
  *in favour of* among the collocations (28 of the collocations reported in the sample). A
  collocation stands under the sense whose meaning it has, and an idiom no sense explains is left
  out (17). The word with only an article and a preposition of place or time is not one (*no
  fogão*).
- **Not changed: one word, one lexeme.** A reviewer of Russian asked for *брак* (marriage) and
  *брак* (faulty goods) as two lexemes, as dictionaries number them. A lexeme here is one way of
  saying and inflecting a word, which is what the forms, the sounds and the reader's saved word
  hang on; the two meanings are two senses. The review file now says so.

The trial: 39 words in eight languages chosen for what changed (adjectives that stand only with a
noun, nouns for stuff, nouns that live in one phrase: *sheer*, *luggage*, *behalf*, *hiesig*,
*zugunsten*, *insu*, *ropa*, *prol*, *бывший*, *単なる*), $4.05, and some $0.50 more for four
German calls whose answers were lost when the run stopped on a list row without its `set`; the
writer now reads its whole list before the first call. All 39 are valid; 45 frames, one
a program cannot read (*à + déterminant possessif + insu*); 3.9 collocations a sense. Every
adjective that stands only with a noun has Attr, on the sense where only one sense does (*sheer*
luck, not a *sheer* cliff); every noun for stuff is Mass, with `mainly` on the three whose plural
is common (*roba*, *mobília*, *bagagem*) and without it on the rest; and the phrases that need a
complement are frames (*on behalf of sb*, *aux dépens de qqn*, *all'insaputa di qcn*, *em prol de
algo*). Whether reviewers now report fewer claims is for the next sample to say: the trial shows
the writer follows the text, not that the text is right.

## Prompt v4.11: when a way of saying the word is the one said

Written on 19 November 2026, at the owner's word. A second transcription could say how common it is
(`note`: less_common, older, regional and four more) and nothing about when it is said. So *the*
before a vowel, French *six* before a consonant and *bath* in the north of England stood beside the
first transcription without a word, the condition sometimes hidden in a grammar note; and a weak
form was left out (*and*, *of*, *to* had only /ˈænd/, /ˈʌv/, /ˈtuː/) or given a stress mark it does
not have (/ˈðə/, /ˈkən/).

- **The shape**: a pronunciation may carry `context`, one clause in English of at most 80
  characters, like the `note` a form already has. It may stand on any reading, the first included,
  and beside a `note`: the note says how common the reading is, the context when it is the one
  said. An entry without it is as valid as before.
- **The prompt**: v4.11 is v4.10 with that clause and nothing else moved (a test holds the two
  against each other). The context names what follows the word, which use of the word it is, or the
  part of a variety where a regional reading is said. A word said weakly in running speech gives
  its full form first, as it is said alone, and then the weak form with the context "weak form,
  usual in running speech" and no stress mark: the first transcription stays the one a recorded
  clip says and the one the witness compares.
- **The trial**: 25 words chosen for it and against it, $3.17 (most of it the first call of each
  language, which pays for the prompt), in `out/review-context-v411/`. All 25 are valid, lose
  nothing in ingest and raise nothing with the witness.

| word | what v4.11 wrote |
|---|---|
| *the* | /ˈðiː/, then /ðə/ "weak form before a consonant sound, usual in running speech" and /ði/ "… before a vowel sound …" |
| *and*, *of*, *can*, *to*, *a* | the full form, then /ənd/ /ən/, /əv/, /kən/, /tə/ /tu/, /ə/ /ən/ as weak forms |
| *bath* | en-GB /ˈbɑːθ/, then /ˈbæθ/ regional, "north of England" |
| *six* | /ˈsis/ "alone, at the end of a phrase, or as an ordinal", /ˈsi/ "before a noun beginning with a consonant sound", /ˈsiz/ "… a vowel sound" |
| *neuf*, *plus* | /ˈnœv/ "before ans and heures"; /ˈply/ "in negation, and before an adjective or adverb", /ˈplys/ "meaning more, after a verb or at the end of a phrase" |
| *Chemie*, *König*, *casa* | /ke.ˈmiː/ regional "southern Germany"; /ˈkøː.nɪk/ regional "south of Germany"; /ˈka.za/ regional "northern Italy" |
| *на*, *что* | /nɐ/ and /ʂtə/ as weak forms: the writer carried the rule to Russian's unstressed little words |
| *either*, *schedule*, *дождь* | a note only (less_common, newer, older): nothing decides, and no context was invented |
| *table*, *water*, *maison*, *Haus*, *стол*, *zio* | one way of saying it, no context |

Entries written before v4.11 are not written again for this. The words it matters for are few and
known: the weak forms of English are a closed list of some forty words, and a patch of that one
field is the second kind of change in "What a later change costs".

## Prompt v4.12: how the word before treats the start of a word

Written on 22 December 2026, at the owner's word, after Discover could not tell *les oiseaux*
(/le.zwa.zo/, with the linking z) from *les ouistitis* (/le.wis.ti.ti/, without). Both nouns begin
with /w/, so the sound does not say, and `h_aspire` could not: it was a key about the letter h. The
entry for *ouistiti* did say it, in its note ("no elision or liaison before it"), where no program
reads. The owner's rule: free text is the last resort, and a fact a program acts on is a key.

- **The shape**: a lexeme's grammar may carry `initial`, one of Vowel, Cons and Both. Vowel: the
  word before elides and links (*l'homme*, *l'oiseau*, *l'huile*). Cons: it does neither (*le
  héros*, *le ouistiti*, *le yaourt*, *le onze*). Both: speakers do either (*l'hyène*, *la hyène*).
  It is stated where the first sound does not decide: a French word that begins with h, one whose
  first sound is /j/, /w/ or /ɥ/, and the few that begin with a vowel and are treated as a
  consonant. One fact covers elision, liaison and the choice of *cet* or *ce*, *bel* or *beau*, *mon*
  or *ma*. What differs with the word before (*presque* hardly ever elides) is that word's matter
  and belongs to the rule that reads the key, not here. The key is language-neutral: Italian needs
  it next (*l'uomo* and *il whisky* both begin with /w/).
- **The prompt**: v4.12 is v4.11 with `initial` in place of `h_aspire` in the French grammar
  sentence, and nothing else: the other languages' prompts are the same text as v4.11 (the pins in
  `tests/test_gold.py` say so).
- **`h_aspire`** stays in `entry.schema.v4.json` because the written entries that have it are
  never edited. Ingest reads it into `initial` and does not publish it, and the published schema
  does not have it. (The dictionary service took both keys for an hour on 22 December, until the
  host that publishes ran this ingest and had sent the 1,196 French entries it changed.)
- **The entries already written** get the value in ingest, by `initial.py`, from what is there, in
  this order: the words listed in that file (some twenty, after Grevisse and the OQLF: *onze*,
  *oui*, *ouistiti*, *uhlan*, the figure *un*; *ouate* and *hyène* as Both), the entry's
  `h_aspire`, its own examples (*l'habitude* is Vowel, *le hibou* Cons, two that disagree nothing),
  `initial.fr.tsv`, and for a glide the spelling (w-, y- and other consonant letters are Cons, oi-
  and i before a vowel are Vowel; ou- says nothing). Since 23 December 2026 the list and `initial.fr.tsv` are gone: the values are in the entries themselves (see "The fill tables were
  written into the entries" below).

What the French entries of 22 December (51,266 lexemes) get, by `ingest_v4.py --langs fr --dry-run`:

| from | lexemes | of which Cons |
|---|---|---|
| the entry's `h_aspire` | 453 | 416 |
| its own examples | 318 | 58 |
| `initial.fr.tsv` | 523 | 43, and 6 Both |
| the spelling of a glide | 101 | 77 |
| the list in `initial.py` | 18 | 10, and 2 Both |
| left without a value | 46 | 30 in h, 16 in ou- and the like |

How far each can be trusted, measured the same day:

- Where an entry had both a flag and a telling example, they agreed 159 times out of 159.
- A word in h whose writer flagged nothing is mute 220 times out of 228 by its own examples (*hile*,
  *hype*, *hittite*, *hors-sol* and four more were aspirated and unflagged). So silence alone is not
  taken as an answer.
- The English Wiktionary files 1,089 French words as having an aspirated h and 1,212 a mute one
  (its categories, read through its API on the day; not kept). The flags agree with it 339 times
  out of 344. It is noisy the other way: it calls *halogène*, *hébergeur* and *hier* aspirated.
- `initial.fr.tsv` holds the 553 lexemes in h that nothing above decided. 313 are words whose
  writer flagged nothing and whose h Wiktionary lists as mute ("wiktionary"). A model read the
  rest one by one (Claude Fable 5.2, "second look") and gave 210 a value. 30 have none: every
  interjection, and the words it was not sure of (*hamiltonien*, *himalayen*, *hiératique*,
  *hetman*, *hinterland*, *horion*, *HLM*). No French speaker has read the file.
  A second model then judged the 210 without seeing these values, with 40 words of known answer
  mixed in (GPT-6.3 Astra, high effort, with web search, the same day). It got the 40 right and
  agreed on 205. The five it did not are now as the dictionaries it cited have them
  ("cross-check"): *hilaire* (of a hilum) is Cons with the Académie and Larousse; *haïtien* is Both
  (Larousse marks the h aspirated and notes that elision prevails); *henry* is Both (*l'henry* in
  the Académie, *le henry* in the TLFi); *happy hour* is Both (*l'happy hour* in the Robert).
  It was not added to, and was deleted on 23 December 2026 with its values written into the entries.

A reader of entries (the backend's `FrenchNounLiaison`) takes the value where it is stated, the
first sound where it is a plain vowel or consonant, and otherwise does not guess. A form that begins
unlike its lemma (*yeux* of *œil*) goes by its own sound, so *yeux* is still undecided.

## Prompt v4.13: the same for Italian

Italian shows the fact in the article. The first sound decides for nearly every word: a vowel takes
*l'*, *un*, *gli* (*l'amico*); s before a consonant, z, gn, ps, x, the sound of sh and the sound of
y take *lo*, *uno*, *gli* (*lo studente*, *lo zio*, *lo yogurt*, *lo chef*); any other consonant
takes *il*, *un*, *i*, and s before the sound of y or w counts as one (*il siero*, *il suono*). It
does not decide for four kinds of word, 115 lexemes of 44,652 on 22 December 2026:

| the word | what the sound says | what is so |
|---|---|---|
| begins with h (68) | a vowel, the h being silent | *l'hotel*, *l'hobby*; but *la hall*, *la holding*; and *l'haiku* beside *lo haiku* |
| begins with the sound of w (41) | nothing | *l'uomo*, *l'uovo*; *il whisky*, *il web*, *la webcam* |
| the sound of y written u (2) | *lo* | *lo username*; *l'Unicode* beside *lo Unicode* |
| sw- (4) | *il*, as in *il suono* | *lo swing*, *lo swahili* |

- **The schema**: `initial` has a fourth value, `Impure`, for the Italian class of s before a
  consonant: the word before is *lo*, *uno*, *gli*, and *la*, *una* without elision. `Vowel` is
  *l'*, `Cons` is *il* (and *la* for a feminine word in w-), `Both` is a word before which speakers
  elide or do not (*l'haiku*, *lo haiku*; *la hostess*, *l'hostess*). A word whose first sound
  decides states nothing, as in French.
- **The prompt**: v4.13 is v4.12 with the key asked of an Italian writer for these four kinds. The
  other languages' prompts are those of v4.12 to the letter (`tests/test_gold.py`).
- **The entries there are** (`initial.py`; `initial.it.tsv` was deleted on 23 December 2026 with its values
  written into the entries, and the order since is the examples, then the spelling): `initial.it.tsv` first, then the entry's own examples
  and collocations (*camera d'hotel* is Vowel, *sul web* Cons, *lo username* Impure, *nella hall*
  no elision; *un* and *gli* say nothing), then the spelling (w- is Cons, uo- Vowel, sw- Impure).
  The file holds all 114 pairs of lemma and part of speech: 62 Vowel, 29 Cons, 7 Impure, 16 Both.
  Two models judged each, the second blind and with Treccani open (Claude Fable 5.2; GPT-6.3
  Astra at high effort with web search, which also got 24 words of known article right). They
  agreed on 93. Of the 21 others, 18 follow what the second model's reference showed ("cross-check":
  *l'hacker* and *lo hacker*, *l'hot dog* and *lo hot dog*, *la hostess* and *l'hostess* are Both;
  *l'hamada*, *l'hashish*, *l'uadi* elide; *lo username*) and 3 stand as first read, Treccani
  calling the other form far rarer ("second look": *la holding*, *la home*, *il whisky*). The two
  interjections (*uau*, *hai voglia*) have no value. No Italian speaker has read the file.
- **What is not stated**: that many say *il pneumatico* and *il gnocco*. The entry leaves these to
  their sound, which gives the form the grammars prescribe (*lo pneumatico*, *lo gnocco*).
- **Nothing reads it in the backend yet.** The clients show it as the article (*takes l'*, *takes
  il*, *takes lo*, *takes la, not l'*, *takes l' or lo*).

## Prompt v4.14: when a way of saying the word is the one said, in code

Written on 22 December 2026, at the owner's word, as the second of three kinds of fact an entry
held only in free text (the first is `initial`, above). A word's own sound may change with what
follows it: French *six* is /ˈsiz/ in *six amis*, /ˈsi/ in *six livres* and /ˈsis/ when nothing
follows; *grand* is /ˈɡʁɑ̃t/ in *grand homme*; English *the* is /ði/ before a vowel sound; *and*,
*of* and *can* are /ənd/, /əv/, /kən/ in running speech. Since v4.11 a reading could say so in
`context`, a clause for a person. No program could act on it: by 22 December the clause had been
written in some sixty wordings, and the backend's one rule of this kind named the word *six* and
carried its three transcriptions in its code. And the commonest words did not have the readings at
all: *grand* had /ˈɡʁɑ̃/ and a note ("liaison in /t/ before a vowel"), *the* had /ˈðə/ and /ˈðiː/
with no word on when each is said, *and* had /ˈænd/ and a note.

- **The shape**: a pronunciation may carry `before`, one of Vowel, Cons and Pause (what follows the
  word when this reading is the one said: a word that begins with a vowel sound, one that begins
  with a consonant sound, nothing in its phrase), and `weak`, true on a weak form. How the next
  word begins is its own first sound, or its `initial` where it states one. `context` stays, as
  what a person reads; a reading with a code and no clause is given the usual clause by ingest, so
  the clause follows the code.
- **The prompt**: v4.14 is v4.13 with one sentence asking for the code beside the context, in every
  language's prompt. The French prompt also stops saying that liaison consonants are not written:
  a linking form is now a further reading with `before` Vowel (*grand*, *petit*, *bon*, *un*).
- **The entries there are** (`said_when.py`, in ingest, free): the code is read from the clause
  where it words one ("before a vowel sound", "before a consonant sound", "at the end of a
  phrase", "weak form"; a clause that names both a vowel and a consonant says nothing). And the
  words whose entry lacked the reading are given it from two tables, `said_when.fr.tsv` (51
  lexemes: the French words that link to a following vowel, *un*, *mon*, *deux*, *grand*, *petit*,
  *bon*, *très*, *dans*, *quand*) and `said_when.en.tsv` (41 lexemes, 104 readings: the English
  weak forms, *the*, *a*, *and*, *of*, *to*, *for*, *can*, *have*). A row adds a reading after its
  variety's last, or gives its code to the reading the entry has; the first reading of a variety,
  the one a clip says, is never moved. Since 23 December 2026 both tables are gone: the values are in the entries themselves (see "The fill tables were
  written into the entries" below).
- **Who checked the tables**: one model wrote them (Claude Fable 5.2) and a second judged every
  word without seeing them, with web search and control words mixed in (GPT-6.3 Astra at high
  effort). French: 20 controls of 20 right, and it gave the same linking form as obligatory or
  usual for 47 of 55. Six rows it called optional or wrong were dropped (*long*, *léger*,
  *gentil*, *rien*, *cent*, and *quand* the adverb: *quand irez-vous* has no liaison); *premier*
  and *dernier* stand as written, /pʁə.ˈmjɛʁ/ and /dɛʁ.ˈnjɛʁ/ with the TLFi, the second model
  putting the closed vowel first and recording both ("second look"). English: 24 controls of 24,
  and all 41 words confirmed; four were made finer by its answer ("cross-check"): *her*, *your* and
  *per* in en-GB are /hə/, /jə/, /pə/ before a consonant sound and /həɹ/, /jəɹ/, /pəɹ/ before a
  vowel, and *because* keeps its stress mark. No speaker of either language has read the files.
- **What is not in code**: a condition that is not a sound. *neuf* is /ˈnœv/ "before ans and
  heures" (a clause only: two words, in one language), *plus* is /ˈplys/ by its meaning, *some* is
  weak in one of its uses, and a regional reading is said in a region. The forms of a word are not
  covered either (*les*, *des*, *is*, *was*, *them* are forms or aliases): a form holds one
  transcription a variety.

What ingest gives the entries of 22 December, by `ingest_v4.py --dry-run`:

| language | readings given a code | of which |
|---|---|---|
| English | 372 | the weak forms and *the*, *to*, *for* by the next sound; 104 of them from the table |
| French | 528 | *de*, *que*, *le*, *je* and the phrases that end in them, the numerals, and the 51 linking forms of the table |
| Portuguese | 68 | weak forms |
| Spanish | 32 | weak forms |
| Italian | 21 | weak forms, and *a*, *e*, *o* before a vowel |
| German | 16 | weak forms |

1,037 readings in all, and no entry kept out.

A reader of entries (the backend's `ReadingInPassage`) marks a reading whose code holds in the
passage, and never one that states nothing. Its own two cautions are in the backend's
`docs/LEXICON.md`: a word changes only before a word it goes with (*six ans*, not *six et demi*),
and a weak form is marked only where the lexeme is known.

## Prompt v4.15: the forms whose sound the headword does not give

Written on 23 December 2026, at the owner's word, as the third of the three kinds: an inflected
form that is said otherwise than the headword suggests. A regular verb listed no forms, so a
reader's *abitano* reached *abitare* through the index of spellings and was shown the infinitive,
/a.bi.ˈta.re/. That is not how the form is said: Italian stresses the present on the stem, and
where on the stem is a fact about each verb (*àbito*, *àbitano*, *telèfono*, but *invìto* and
*lavóro*). French writes some verb forms like another word that is said differently: *ils
couvent* /ˈkuv/ and *le couvent* /ku.ˈvɑ̃/, *nous portions* /pɔʁ.ˈtjɔ̃/ and *les portions*
/pɔʁ.ˈsjɔ̃/. And *couvent* opened the convent alone, because an entry answered for the spelling
and the verb was never asked.

No key was added: a form has had a place for its sound since schema 4 (`reading`, `ipa`). What
was missing is the forms.

- **The prompt**: v4.15 is v4.14 with one sentence in every language's prompt: a form a learner
  would say wrong from the headword, because its stress or one of its sounds changes and the
  spelling does not show it, is listed with its sound even when it is regular, and is not said in
  a note. The Italian prompt asks a regular verb for its present 1sg with its reading (*àbito*,
  *capìsco*), the French one for a verb form written like another word.
- **Italian** (`form_sounds.py`, in ingest, free): `present.it.tsv` holds the stressed first
  person of 3,390 regular verbs, and `italian_present()` builds from it the six forms that are
  stressed on the stem: the present indicative 1sg, 2sg, 3sg and 3pl and the present subjunctive
  singular and 3pl (*àbito*, *àbiti*, *àbita*, *àbitano*, *àbiti*, *àbitino*), with the spelling
  rules of every regular verb (*diméntichi*, *stùdi*, *invìi*, *finìscono*). A verb written from
  v4.15 on lists its first person and has the others built the same way. 20,395 forms. Since 23 December 2026 `present.it.tsv` is gone and every such verb lists its own first person: the values are in the entries themselves (see "The fill tables were
  written into the entries" below).
- **French**: `form_sounds.fr.tsv` holds 68 forms of regular verbs, each with its transcription:
  18 third persons plural in *-ent* beside a noun or an adjective in /ɑ̃/ (*couvent*, *président*,
  *parent*, *content*, *violent*, *excellent*, *négligent*) and 50 first persons plural in
  *-tions* beside a noun's plural (*portions*, *éditions*, *options*, *relations*). Three verbs
  nobody means were left out (*commer* for *comment*, *taler* for *talent*, *fluer* for *fluent*).
  An irregular verb already listed such a form (*équivalent*, *prévalent*). Since 23 December 2026 `form_sounds.fr.tsv` is gone: the values are in the entries themselves (see "The fill tables were
  written into the entries" below).
- **Who checked the tables**: one model wrote the Italian forms (Claude Fable 5.2, from its own
  knowledge) and Wiktionary's headword line was held against each: 3,368 of 3,390 are the same
  ("agreed"). The 21 where they differed or Wiktionary had nothing went to a second model, blind,
  among 24 words of known answer (GPT-6.3 Astra at high effort): 24 of 24, and 18 rows stand on
  its answer ("second model": *sabòto*, *incìto*, *impùto*, *reclùto*, *confùto* with the first
  model and the dictionaries against Wiktionary's Latin stress; *scrutìno* and *perfòrmo* with
  Wiktionary against the first model). *coadiuvare* is left out, the three not agreeing, and
  *googlare* and *malfare* have no such form. Every form built was held against the index of
  spellings: 18,936 forms of 3,159 verbs are filed there under their verb, and the 372 forms of
  the other 213 are a spelling the index files under another word only (269: *abusi*, *animi*) or
  does not have at all (103: the whole present of 18 verbs Wiktionary has no form pages for). The French transcriptions are built
  from each verb's own; the second model, asked blind for the 68 forms among ten of known answer,
  gave the same sounds for 66 (ten of ten). The two others follow the entry, whose verb it says
  another way (*exécutions* with /e/ or /ɛ/, *exemptions* with or without its p). No speaker of
  either language has read the files.
- **A second door**: a spelling leads to every lexeme that lists it, so *abito* now opens the suit
  and the verb, and *couvent* the convent and *couver*. So that listing a form does not close a
  door, the dictionary service asks the index of spellings as well when a spelling is nobody's
  headword and a listed form of one word: *parti* opens *partire*, which lists it, and *parte*,
  whose plural is regular (`LexiconLookupService`, 23 December 2026).

The same day the clauses a field now says were taken out of the grammar notes (`told_twice.py`, in
ingest, free). A note is read as the clauses its semicolons make, and a clause goes only when the
lexeme has the field with the value the clause states, the clause says nothing else, and a
transcription in it is one of the lexeme's own: "no elision or liaison before it: le onze" with
`initial` Cons, "h muet" with Vowel, "liaison in /t/ before a vowel (grand homme)" with a reading
that has `before` Vowel, "weak form /ət/ is usual when unstressed" with that weak reading. "The
feminine is Wendate; no elision before the word" keeps its first clause, and "today mostly in à
huis clos, where the h is aspirated" stays whole. 33 clauses in 31 notes: French 26, English 4,
Italian 3.

A listed form is read the same way. Portuguese opens the stressed vowel in some forms of a word
(*ovo* with /o/, *ovos* with /ɔ/; *fervo* with /e/, *ferve* with /ɛ/), and the writers listed those
forms with their transcription and said it again in the note: "stressed o is close /o/ in the
singular and open /ɔ/ in the plural". Such a clause goes when every form it names is one the
lexeme lists with its transcription and every vowel it names is the stressed vowel of one of them
or of the lemma: 377 clauses in 376 Portuguese notes. "g becomes gu before e" beside it stays, and
so does the whole note of a word that lists no such form.

Ingest also counts the notes that still speak of how the word is said (in the entries it derives in a
run), which is what the notes carry that no field holds yet:

| language | notes | what they say |
|---|---|---|
| Portuguese | 347 | the stressed vowel that opens in some forms of a regular verb or adjective, on a word that lists no forms: "stressed o is open /ɔ/, as in abolo, abola"; and spelling ("c becomes ç before a and o", "e becomes ei when stressed") |
| French | 236 | a regular verb whose stem changes before a silent ending: "é becomes è: je décrète", "doubles the l: j'appelle" |
| German | 32 | weak beside strong forms; a plural or an ending said unlike its spelling (*Korps*, *Duktus*) |
| English | 30 | a plural said unlike its spelling (*houses*, *corps*), a silent letter |
| Italian | 26 | unstressed pronouns; a loanword said as in its language |
| Spanish | 22 | unstressed pronouns; "the i is unstressed in all forms: sacio" |

About 310 of the Portuguese ones (185 verbs, 108 adjectives) and 122 of the French ones are forms
of the kind this section lists, on words that list none: they need each form's transcription,
which a rule cannot build from the note. The other French ones (137) stand beside the forms that
show the change (*décrète*, *cède*, *appelle*) and state the rule those forms follow, so they stay.

**What is not done.** A form still holds one transcription a variety, so the forms said two ways
by what follows have no code (*les* /le/ and /lez/, *is*, *was*, *them* with their weak forms), and
a form that begins unlike its headword cannot state its own `initial` (*yeux* under *œil*, *dei*
under *dio*). And a spelling that names a lexeme still hides the regular forms of other words:
*loupe* opens the noun and not *louper*, *centro* the noun and not *centrare* until the verb lists
the form. The index knows some 3,400 such spellings in French, 4,700 in Italian and 4,100 in
English; part of them are not inflections (*number* under *numb*, *chèvre* under *bouc*), which is
why the index is not asked there.

## Prompt v4.16: the forms of pronouns, determiners and auxiliaries as entries (23 December 2026)

A reader taps *them*, *is*, *ihm*, *les* or *sont* far more often than *they*, *be*, *er*, *le* or *être*. Until
now such a word had no entry: the prompt called every inflection a reject ("inflected form (object case) of the
pronoun they"), and the reader was shown the base word. A row among another word's forms holds one transcription
a variety, so it could not say what an entry says of any word: that *them* is /ðəm/ in running speech, that *les*
is /lez/ before a vowel, that *were* is /wəɹ/ before a vowel in British English.

- **The prompt**: v4.16 is v4.15 with one paragraph after the rules for a headword that is also an inflected
  form, and one more relation type in the list. A form of a pronoun, a determiner or an auxiliary that the
  learner's dictionaries enter as a headword is a lexeme of its own: its own pronunciations (the weak ones and the
  ones that depend on what follows, with `before` and `weak` as for any word), the senses that say when the form
  is used, no forms, and none of the base word's senses.
- **The shape**: a relation of the new type `form_of` names the base word, and its `features` say which form this
  is, in the values a form carries (`$defs/features`, which a form and this relation now share): *them* is
  `form_of` *they* with `Case: Acc, Number: Plur, Person: 3`. The first trial, without the relation, put that
  into the note of every one of six entries ("object form of 'we'", "3rd person singular present of werden");
  with it, twelve of twelve entries in six languages state it in the relation and the note holds only advice.
  The base word still lists the form, so a lookup of *them* opens both.
- **Which words**: not typed. `closed_forms.py` takes every form an entry of ours lists under a pronoun, a
  determiner or an auxiliary, that no entry has as headword or lemma, and that is among the commonest words of
  the language (Zipf 5 or more). A spelling that ends in an apostrophe (*l'*, *un'*) is left out. On 23 December
  2026: 196 words (`headwords/closedforms-<lang>.json`: en 16, de 40, fr 37, es 35, it 30, pt 38). Once they are
  written the script finds none, and the files are the record. `lemma_index.with_own_words` marks them as words
  at the next build of the index, beside `OWN_WORDS`.
- **Writing them**: the writer skips a word that has a file, and these have the older reject. The rejects of the
  listed words are taken away first, and `claude_code_writer.py --headwords closedforms --no-gate` writes them
  (the gate would stop the ones the index still calls a form only).
- **The service and the backend**: `lexeme_relation.features` (jsonb), answered in `RelationView.features`.

The same day `form_sounds.settle` was turned round: a verb's own first person, where its entry lists one, is the
one the six forms are built from, and the file `present.it.tsv` only fills what an older entry lacks. Ingest counts
the verbs whose own first person is not the file's (none on that day).

## The fill tables were written into the entries (23 December 2026)

Prompts v4.12 to v4.15 each asked the writer for a fact the older entries did not state, and each came with a
table beside the scripts that gave the older entries the fact in ingest: six files and a word list in `initial.py`,
4,300 rows. The owner's objection was that this is a second place where a word's facts live: writers write an entry
and know nothing of a table, a table row can outlive or contradict the entry it fills, and somebody has to keep the
two in step. So the tables are gone, and what they held is in the entries.

| table | rows | what was written into the entries |
|---|---|---|
| `present.it.tsv` | 3,390 | the stressed first person of the present on 3,379 Italian verbs (`reading` on the form: *àbito*); the 11 verbs that have only a third person were given all four of their forms (*piòve*, *piòvono*, *piòva*, *piòvano*). 3,388 entries |
| `form_sounds.fr.tsv` | 118 (68 forms) | the form with its transcription on 68 French verbs (*couvent* /ˈkuv/), a form in *-tions* once as the imperfect and once as the subjunctive |
| `initial.fr.tsv` and the list in `initial.py` | 523 and 18 | `grammar.initial` on 541 French lexemes (468 entries) |
| `initial.it.tsv` | 114 | `grammar.initial` on 115 Italian lexemes (94 entries) |
| `said_when.fr.tsv` | 51 | 49 readings added and 4 given their `before` (45 entries) |
| `said_when.en.tsv` | 104 | 92 readings added, 6 `before`, 12 `weak` and 12 clauses (33 entries) |

4,093 written files were changed: 3,481 Italian, 579 French, 33 English. Nothing was asked of a model and nothing
was paid.

- **How**: a script ran ingest over every written entry with the tables on, noted for each lexeme what a table (and
  not a rule that reads the entry) gave it, wrote exactly that into a copy of the written entry, and kept the copy
  only if it cleaned, with the tables empty, to the same entry as before. All 4,093 did. The files were then
  written in their own layout, and ingest was run over all three languages twice more, once with the tables empty
  and once with them on (what the host ran until it had the new scripts): 196,649 entries, none cleaned
  differently either way. So no published entry changed.
- **What stays in the scripts** reads only the entry: `initial.py` still reads an old `h_aspire`, the entry's
  examples and the spelling of a glide; `said_when.py` reads a reading's clause into its code; `form_sounds.py`
  builds an Italian verb's other five forms from the first person the entry lists. None of them names a word, and
  `tests/test_form_sounds.py` fails if a `.tsv` stands beside the scripts again.
- **The rule this broke, once** (and which the owner ended a day later, see "An entry file is the entry"): a written file is never edited (repair keeps a record beside it). These 4,093
  were edited in place, on the owner's word, because the other way to be rid of the tables was to pay for the
  entries again. Their `.meta.json` still names the prompt the writer was given; the entry holds more than that
  prompt asked for.
- **What a new fact needs from now on**: a key in the schema, a sentence in the prompt, and a pass that writes it
  into the entries that lack it. Not a table read at ingest.

## Prompt v4.17: a note does not name a form (23 December 2026)

Of the 40,314 word-level grammar notes counted that morning, almost half named another form of the word or said
what its forms are: "feminine mexicana", "plural turolenses", "same form for masculine and feminine", "usually
plural". Spanish alone had 8,614. A note is "anything the keys above cannot say, for a human reader", and these
the keys can say. Two things had put them in the note:

- The Romance writers are asked for a noun's or an adjective's forms only when they are irregular, and a regular
  feminine or plural is still worth a word to a learner (*decorador*, *decoradora*; *régimen*, *regímenes*).
- The Spanish and the Portuguese example entries shown to the writers said it in the note themselves (*enorme*:
  "same form for masculine and feminine; plural enormes"). Spanish has ten times the notes of French or Italian,
  whose examples do not.

What changed:

- **The prompt**: v4.17 is v4.16 with one sentence in the forms paragraph (the note never names a form and never
  says what the forms are: the form is listed with its features, the unchanged plural as the headword again with
  Number=Plur; one form for both genders is gender Com; mostly met in one number is number with mainly) and
  gender Com explained for an adjective, a determiner or a pronoun. The Spanish and Portuguese examples say the
  same in those fields (`gold/v4.17/es.json`, `pt.json`: *lunes*, *enorme*, *genial*, *café*, *global*).
- **No schema change.** Every field was there: a form with `Gender` and `Number`, `grammar.gender` with the value
  `Com`, `grammar.number` with `mainly`, `invariable`. `gender: Com` is new only on a word that is not a noun: there
  it means one form for both genders (*inteligente*), as on a noun it means one form for a man and a woman
  (*el/la estudiante*). The web and the mobile client word it "one form for both genders" on such a word.
- **The entries there are** (`note_forms.py`, in ingest, free): each clause of a lexeme's note, and of its senses'
  notes, that is one of these shapes and says nothing else is read into the field and taken out of the note.

| the clause | becomes |
|---|---|
| "feminine X", "the feminine is X", "feminine X for a woman", "a woman is called X" | a form X with Gender=Fem, Number=Sing (French, Spanish, Italian, Portuguese; without the number on a numeral, a determiner, a pronoun or a plural-only noun) |
| "plural X", "plural X or Y", "plural also X" | a form with Number=Plur (German: Case=Nom too); "plural X, Y" beside a feminine, or of a Romance adjective, is the masculine and the feminine plural |
| "same form in the plural", "plural unchanged" | the lemma listed as its own plural; nothing where `invariable` says it |
| "same form for masculine and feminine", "same form for both genders" | `gender: Com` |
| "same form for masculine and feminine in the singular" | the lemma listed as its own feminine (Italian *ipocrita*, whose plurals differ) |
| "same form for every gender and number" | `invariable: true` |
| "usually plural", "mostly used in the singular", "plural rare", "plural X is rare" | `number` with `mainly: [number]`, on the lexeme or on the sense whose note it is; a plural the clause shows is listed |

What ingest read on the entries of that day (`ingest_v4.py --dry-run`, "clauses of a note read into a field"):

| | clauses read |
|---|---|
| Spanish | 10,474 |
| Portuguese | 4,125 |
| English | 1,180 |
| French | 961 |
| Italian | 906 |
| German | 663 |

18,309 clauses in 14,524 entries: 8,697 forms listed, 5,891 words given `gender: Com`, 1,579 nouns or senses
given `number` with `mainly`. 13,435 notes went altogether; the others keep what no key says ("French loanword").
No entry was kept out by the check that judges a clean entry, and 97% of the single-word forms listed are
spellings the index of spellings already had under that word.

- **What the rule will not read**, so that it moves a fact and never makes one: a clause that says more
  ("feminine moustachue is rare", "plural usually tóneres"); a form that is another word (it must have as many
  words as the lemma, each beginning as the lemma's does: "the feminine is mujer" stays under *hombre*); a plural
  where the lexeme lists another one, unless the clause says "also"; a number the lexeme states otherwise; "often
  in the plural" (often is not mainly: some 600 notes); a German feminine (*Französin* is a word of its own with a
  `feminine_of` relation); a hedge ("usually the same form for masculine and feminine").
- **A listed form is a second door**: *mexicana* now opens *mexicano* as well as its own entry where it has one.
- **Not done**, the next kinds by size: a verb's respelling said with examples ("z becomes c before e: avecé,
  avece", about 2,700 notes; the forms can be listed), what a word goes with ("takes the genitive", "usually with
  the", "takes a singular verb": about 12,000, part of them a field), where an adjective stands ("placed after the
  noun": 745), how a word is written ("usually written with a capital letter": 684), "conjugated like X" (about
  350).

## Prompt v4.18: how a word is used is a key, and "often" stands beside "mainly" (23 December 2026)

The owner, the same day: "Free text has only usage when it's presented to the end user. We cannot do anything with
it at all", and of a note that explains a rule: "if it's deterministic we can generate this sentence as a rule on
demand from the schema". A count of the 53,338 note clauses left after v4.17 put four in five into a few heaps by
their wording, and the largest say how the word is used: with or without an article, in the passive, with a
singular verb, after its noun. No key could say those, so they were notes. Now five keys can.

What changed:

- **The schema** (`entry.schema.v4.json`, on a lexeme's grammar and on a sense's):

| key | values | says |
|---|---|---|
| `article` | `Def`, `Ind`, `No` | how a noun or a name stands with an article where a learner could not tell: *der Sudan*, *the Hague* (Def), *a must* (Ind), *Malta* (No) |
| `used_in` | a list of features, as a form carries them | the form or the kind of sentence the word is met in: Voice Pass (*encumber*), Polarity Neg (*exact science*), Mood Int (questions), Mood Imp (*come on over*), Person 3 (*gelingen*), VerbForm Part or Inf, Aspect Prog. Several items are alternatives |
| `agreement` | `Sing`, `Plur`, `Both` | the number of the verb a noun takes where its form does not show it: *obstetrics* (Sing), *police* (Plur), *waitstaff* (Both) |
| `placement` | `Pre`, `Post` | the side of its noun a modifier stands on: *à retardement* (Post), *difunto* (Pre) |
| `often` | a list of keys, like `mainly` | the value holds for many uses but not for most: `number: Plur` with `often: [number]` is "often in the plural". A key stands under `mainly` or `often`, not both |

  `mainly` may name the four new keys too. `Mood` takes the value `Int` (a question), which a form never needed.
  `position: Attr` is now also said of a noun used before another noun (*barroom brawl*), with `often` or `mainly`.
  The dictionary service's copy of the schema is derived from this one (`published_schema.py`) and was released
  first; the backend passes a grammar through as it is; the web and the mobile client word each key.
- **The prompt**: v4.18 is v4.17 with the four keys and `often` in the grammar paragraph, and the note's sentence
  turned round: a note is for what no key can say, and never says what `article`, `used_in`, `agreement`,
  `placement`, `position` or `number` say, nor "pronominal" beside valency Refl, nor the case or mood a frame shows,
  nor "also written with a capital letter", which is a second spelling. No example entry said any of it in a note,
  so the example sets are v4.17's.
- **The entries there are** (`note_fields.py`, in ingest, free), by the same rule as v4.17: a clause is read only
  when it is one of the shapes and says nothing else, and the field does not say otherwise.

| the clause | becomes |
|---|---|
| "usually with the", "used with the definite article: der Sudan, im Sudan", "takes the article" | `article: Def` (a noun or a name) |
| "usually with a", "with the indefinite article" | `article: Ind` (English) |
| "used without an article", "no article" | `article: No` |
| "often in the plural", "often used in the plural: ondas electromagnéticas" | `number: Plur`, `often: [number]` |
| "usually passive", "often in the passive", "mostly in negative sentences", "in questions and negative sentences", "usually in the imperative", "only in the third person", "mostly as the participle", "usually in the progressive" | `used_in` with the features of each |
| "takes a singular verb", "plural in form but takes a singular verb", "used with a singular or plural verb" | `agreement` |
| "placed after the noun", "usually before the noun", "follows the noun" | `placement` (before the noun: French, Spanish, Italian, Portuguese only; in English that is `position: Attr`) |
| "often used before another noun", "only before a noun" (English) | `position: Attr`, on a noun too |
| "not used before a noun", "used after être" | `position: Pred` |
| "also written with a capital E", "often written with a small r" | the other spelling under `spellings`; "written with a capital in this sense" under that sense's `spellings` as well, and the other senses keep the spellings the word had |
| "always capitalized" beside a headword with a capital; "pronominal", "used as elevarse" beside valency Refl; "takes the genitive" beside a frame that shows it; "with avoir or être" beside `auxiliary: both`; "not inflected" beside `invariable` | nothing: it was told twice |

  The first word says how far the value holds: none, "always" or "only" for the plain value; "usually", "mostly",
  "almost always" for `mainly`; "often", "frequently" for `often`. "sometimes", "also" and "rarely" are none of
  these, and the clause stays. "usually singular, with the" is two clauses, each with the first's "usually".
  An example after the clause is dropped when it only shows the word in use (the lemma or a form of it and at
  most three more words); "used without an article, mostly in avoir sommeil" names the phrase the word lives in,
  which is more, and stays.

What ingest read on the entries of that day (`ingest_v4.py --dry-run`):

| | clauses read into a field, all rules | of them by v4.18's |
|---|---|---|
| English | 6,757 | 5,577 |
| Spanish | 11,728 | 1,254 |
| French | 2,009 | 1,048 |
| Italian | 1,854 | 948 |
| German | 1,477 | 814 |
| Portuguese | 4,749 | 624 |

10,265 more clauses than v4.17's rule read, in some 9,400 lexemes, and no entry kept out by the check that judges
a clean entry. By key, on the laptop's clean entries: `article` 3,365 (Def 2,491, No 686, Ind 188), `used_in` 1,660
(the passive 890, negative sentences 357), `placement` 855, `number` with `often` 817, `position` 730 (563 of them a
noun often used before another noun), `agreement` 536, a second spelling 738, and 908 clauses a field already
said. 43,700 clauses are left in notes.

- **What the rule will not read**: "usually written with a capital letter" (which spelling is the usual one is
  not something a list of spellings says: some 540 notes); a capital named on the plural ("written with a capital:
  gli Esteri"); "usually with estar" (which verb "be" is not `position`); "also used reflexively as poncharse"
  beside a verb not marked reflexive (a sense would have to be written); "takes a dative object" where the frame
  shows no case ("etw. beiwohnen": 115 German notes are the only place that says it); a value the grammar already
  states otherwise or at another level.
- **Not done**: the heaps that need a link to another entry ("almost only in the phrase den Garaus machen",
  "conjugated like fare"), with a queue for the phrases that have no entry; a second gender ("also neuter"); where
  a word comes from ("English loanword", "a trademark"); a verb's respelling, which follows from the headword and
  can be generated ("z becomes c before e"); where a word stands in its sentence ("usually at the start of a
  sentence"); and one model pass over what no rule reads, once those keys exist.

## Prompt v4.19: how far a word is written one way, and the phrase a word lives in (23 December 2026)

Two heaps v4.18 left in the notes. "Usually written with a capital letter" stayed because a list of spellings
could not say which one is the usual one; the owner: "maybe add a frequency qualifier enum there too?" And the
notes that name another entry ("used almost only in the phrase den Garaus machen", "conjugated like prendre")
needed a link, and the phrase an entry: "we should create a queue and fill it".

What changed:

- **The schema** (`entry.schema.v4.json`):

| where | new | says |
|---|---|---|
| a spelling of a lexeme | `frequency`: `mainly`, `often` | how far the word is written so beside another way: `[{text: sphynx}, {text: Sphynx, frequency: mainly}]`; `[{text: Vaseline, frequency: mainly}, {text: vaseline}]`; `[{text: pinotage}, {text: Pinotage, frequency: often}]`. The same two words as the grammar's `mainly` and `often`. A spelling without it is simply one of the ways |
| a relation's `type` | `only_in`, `mainly_in` | from a word to the phrase it lives in, which is a headword of its own: *Garaus* only_in *den Garaus machen*; *çà* mainly_in *çà et là* |
| a relation's `type` | `inflects_like` | from a verb to the verb whose forms show how its own are made: *entreprendre* inflects_like *prendre* |

  A spelling's `frequency` holds in the senses that carry the spelling. So "usually with a capital" said of one
  sense is the capital spelling with `frequency: mainly`, that sense's own `spellings` listing both, and the
  other senses' `spellings` listing the ones they are written in (*digesto*: `Digesto` mainly; sense 1
  `[digesto, Digesto]`, sense 2 `[digesto]`). One spelling of a word carries a mark at most.
- **The dictionary service** types a spelling, unlike a grammar, so it took a code change besides its derived
  schema (`SpellingDocument.frequency`, almonium-lexicon `fc3b749`, released first). A relation's type is a
  string there and needed none; the verb a verb is conjugated like is no longer ruled out as its homophone. The
  backend passes both through as they are; the web and the mobile client word them ("usually", "often" beside the
  spelling; "only in", "mostly in", "conjugated like" before the linked word).
- **The prompt**: v4.19 is v4.18 with `frequency` in the spellings paragraph, the three types in the relations
  paragraph (a writer names the phrase whether or not it is a headword yet), and four more things a note never
  says: "usually" or "often written with a capital letter", the phrase a word lives in, "conjugated like", and
  "declined like an adjective" beside `declension: adjectival`. No example entry said any of it, so the example
  sets are v4.18's.
- **The entries there are** (in ingest, free), by the same rule as before: a clause is read only when it is one
  of the shapes and says nothing else.

| the clause | becomes | by |
|---|---|---|
| "usually written with a capital letter", "usually capitalized", "often written with a capital P" | the other spelling with `frequency` | `note_fields.py` |
| the same beside a headword that is written so already ("usually written with a capital letter" under *Vaseline*) | the headword's spelling with `frequency`, and the other spelling added | `note_fields.py` |
| "declined like an adjective: der Vorgesetzte, ein Vorgesetzter" beside `declension: adjectival` | nothing: it was told twice | `note_fields.py` |
| "used only in the phrase den Garaus machen", "now only in beyond the pale" | `only_in` to the phrase's entry | `note_links.py` |
| "mostly in the expression çà et là, meaning here and there", "usually in X" | `mainly_in` (the gloss goes: the phrase's entry gives it) | `note_links.py` |
| "conjugated like prendre" | `inflects_like` to that verb | `note_links.py` |

  A mark is put on a spelling only where it holds: not when another sense would be written both ways and so
  take the mark too, and not against a mark the spelling has ("usually" under one sense and "often" under
  another keeps the second as a note). "also" and "sometimes written with a capital" add the spelling without
  a mark, as before; "often" used to, and now marks it.

  A link to a phrase needs the part of speech of the phrase, which only the phrase's own entry says. So the
  clause is read only when every phrase it names has a written entry with one part of speech; until then the
  note stays. The phrases a word's notes name are among the things its clean entry is made from (the mark in
  `out/ingest-state`), so the entry is derived again when the phrase is written, with no step to remember. A
  relation read from a sense's note names that sense. What a clause names counts as a phrase when it is words
  and nothing else, holds the word itself among more words, has no open place ("jmdn.", "sb") and no word of a
  description ("such", "plural", "with" outside English): "only in fixed legal phrases such as petit jury" and
  "mostly in une kyrielle de + plural noun" stay notes.
- **The queue** (`note_links.py`, run from the repository root): every phrase a note calls a phrase or says
  the word lives in, and every phrase an `only_in` or `mainly_in` relation of a writer points to, that no
  written entry has as its headword and no entry covers as a spelling, goes to
  `headwords/notephrases-<lang>.json`, the phrase named most often first. The writers take it like any list:

  ```
  .venv/bin/python lexicon/note_links.py
  .venv/bin/python lexicon/claude_code_writer.py --model claude-opus-5-5 --headwords notephrases --no-gate
  ```

  A phrase a writer refused has a file and is not asked for twice. Run `note_links.py` again when v4.19's
  entries have named new phrases; it rewrites the lists from what is written.

  The first lists, 23 December 2026: 1,091 phrases (English 383, French 273, Italian 129, Spanish 120, Portuguese 99,
  German 87): *on the fritz*, *in the grand scheme of things*, *den Garaus machen*, *bayer aux corneilles*,
  *a horcajadas*, *a bagnomaria*, *ao relento*.

  Written the same evening on the laptop (Opus, four workers, 65 minutes, $2.08 of plan usage): 1,114 phrases
  asked for in three rounds, 1,069 written and 45 refused, and the lists are empty again. The refusals showed two
  faults of the first rule, both mended: what a clause calls the phrase is not part of it ("in the Latin phrase
  caveat emptor", "in the bird name mistle thrush" were asked for under those whole names and refused), and
  "and" or "or" between phrases cuts only when every piece is a phrase of the word ("zum Vorschein kommen and
  zum Vorschein bringen" is two, "kith and kin" one, and "a shedload of or shedloads of", where one piece is
  and one is not, is not read). A draft of the second mend that cut nowhere wrote 44 entries under joined names
  ("en sus or en sus de"); their files were deleted within minutes, before the host took them.

What ingest read on the entries of that day (`ingest_v4.py --dry-run`):

| | clauses read into a field, all rules | of them by v4.19's |
|---|---|---|
| English | 7,083 | 326 |
| French | 2,197 | 188 |
| German | 1,663 | 186 |
| Italian | 1,998 | 144 |
| Spanish | 11,838 | 110 |
| Portuguese | 4,849 | 100 |

1,054 more clauses than v4.18's rules read, and no entry kept out by the check that judges a clean entry. On the
laptop's clean entries 977 lexemes carry a spelling with `frequency` (579 `often`, which v4.18 had added as a
spelling without a mark, and 398 `mainly`, which it had left in the note), 149 lose "declined like an adjective",
271 verbs get `inflects_like`, and 221 words get a link to a phrase that has an entry (`mainly_in` 143, `only_in`
78). The other phrases wait in the queue, and their notes with them.

- **What the rule will not read**: a capital in a word of several words where the clause names no letter
  ("harvest moon: sometimes written with capital letters"); a capital with a condition ("usually capitalized
  as a title before a man's name", "written with a capital, after Sa or Votre"); a phrase with an open place
  ("einen Rochus auf jmdn. haben"), whose headword the writers would spell their own way; "conjugated like"
  under a phrase whose verb is the model ("fare la gavetta": conjugated like fare).
- **Not done in v4.19** (v4.20, below, does all but the last): a second gender ("also neuter"); where a word
  comes from ("English loanword", "a trademark"); a verb's respelling; where a word stands in its sentence;
  "usually with estar"; "also used reflexively as X"; and one model pass over what no rule reads.

## Prompt v4.20: a second gender, where a word comes from, respelling, and its place in the sentence (23 December 2026)

The heaps v4.19 listed as not done, on the owner's "go, do the next ones". None of them is read by code yet.
They are keys all the same, by the owner's rule of that day: a note is only good for showing, a heap that
repeats is codified before anything reads it, and a sentence that follows from fields is generated when it is
shown, not stored ("if it's deterministic we can generate this sentence as a rule on demand from the schema").

What changed:

- **The schema** (`entry.schema.v4.json`), all in the grammar of a lexeme, and of a sense unless said:

| key | values | says |
|---|---|---|
| `gender_also` | a list of `Masc`, `Fem`, `Neut` | the genders a noun is also used with beside its `gender`: *der Zigarillo*, also *das Zigarillo*, is `gender: Masc`, `gender_also: [Neut]` |
| `loan` | an ISO 639 code | the language a word is still felt to belong to: Spanish *cosplay* has `loan: en`. Never the etymology of a word long at home |
| `trademark` | `Yes`, `Orig` | a trademark (*Tamagotchi*), or a word that began as one (*uralita*) |
| `italics` | `true`, on the lexeme only | printed in italics in careful text, as a foreign word is |
| `respelling` | a list of items, on the lexeme only | the changes of spelling the forms make by the rules of the language's spelling; see below |
| `sentence_place` | a list of `Start`, `End` | where in its sentence or clause the word stands; both are alternatives |
| `parenthetical` | `true` | set off by commas from the rest of its sentence (*by the way*) |
| `copula` | `ser`, `estar` | Spanish and Portuguese: the verb "be" an adjective or a phrase stands after |
| `sometimes` | a list of keys, like `mainly` and `often` | the key's value holds in some uses, fewer than often: `reflexive: true`, `sometimes: [reflexive]` is "also used reflexively" |

  `mainly`, `often` and `sometimes` now also take `reflexive`, `italics`, `sentence_place`, `parenthetical` and
  `copula`. A key stands under one of the three at most. `gender_also`, `loan`, `trademark` and `respelling`
  take none.

  An item of `respelling` is `change` (the letters of the headword, one to three), `to` (what they become),
  and where the note said it: `before` (the letters an ending begins with that bring the change about),
  `when` (`silent`: before an ending that is not sounded; `stressed`: where the stress falls on that
  syllable), `optional` (both spellings are right) and `examples` (the forms the note showed):

  ```
  tocar   {"change": "c", "to": "qu", "before": ["e"], "examples": ["toqué"]}
  céder   {"change": "é", "to": "è", "when": "silent", "examples": ["je cède"]}
  excel   {"change": "l", "to": "ll", "examples": ["excelled", "excelling"]}
  pensar  {"change": "e", "to": "ie", "when": "stressed", "examples": ["pienso"]}
  ```

  The sentence a reader sees ("c becomes qu before e: toqué", "l doubles: excelled") is made from the item
  by the clients and stored nowhere. The first key is `change` and not `from`: the published schema may not
  hold a key `from`, which was the evidence pipeline's (the dictionary service's
  `LexiconSchemaControllerTest.saysNothingOfHowAnEntryWasMade`).
- **The dictionary service** stores a grammar as it is published, so it took its derived schema files and no
  code (almonium-lexicon `1b929fb`, released first). The backend passes a grammar through. The web and the
  mobile client word every key (almonium-fe `5d00df21`, almonium-mobile `5a84f5c`): "also neuter", "borrowed from
  English", "originally a trademark", "sometimes written in italics", "usually at the start of a sentence", "set
  off by commas", "usually with estar", "sometimes reflexive", and "sometimes" before every value that took
  "often".
- **The prompt**: v4.20 is v4.19 with the eight keys in the grammar paragraph, the sentence on `sometimes`
  after the one on `often`, and what a note therefore never says. No example entry said any of it, so the
  example sets are v4.19's.
- **The entries there are** (in ingest, free), by the same rule as before: a clause is read only when it is
  one of the shapes and says nothing else. All in `note_fields.py`.

| the clause | becomes |
|---|---|
| "also neuter", "sometimes feminine", "less often masculine", beside a `gender` that is another | `gender_also` |
| "English loanword", "unadapted loanword from Japanese", "a French word", "Latin phrase", "anglicism", under a word of another language | `loan` |
| "a trademark", "a brand name" | `trademark: Yes` |
| "originally a trademark", "formerly a brand name" | `trademark: Orig` |
| "written in italics", "usually italicized", "often in italics", on the lexeme | `italics`, with the level |
| "c becomes qu before e: toqué", "é becomes è before a silent ending", "doubles the l: excelled", "final n doubles before -ed and -ing", "e becomes ie when stressed: pienso", "y may become i" | an item of `respelling` on the lexeme, whichever note said it |
| "usually at the start of a sentence", "placed at the end of the clause", "at the beginning or end of a sentence" | `sentence_place`, with the level |
| "used parenthetically", "usually set off by commas", "followed by a comma" | `parenthetical`, with the level |
| "usually with estar", "used with ser" (Spanish and Portuguese, an adjective or an adverb) | `copula`, with the level |
| "also used reflexively", "often pronominal: truncarse", on a verb no field calls reflexive | `reflexive: true` with `sometimes` or `often` |
| "also with a", "sometimes after the noun", "occasionally in the plural" | the key v4.18 gave the clause, with `sometimes` |

  What a rule keeps of a clause is read again, so "a trademark, often written with a capital J" gives the
  spelling its mark and then `trademark: Yes`. A clause that says two things ("English loanword, often
  written in italics"; "often at the start of a sentence, set off by a comma"; "z becomes c before e and e
  becomes ie when stressed") is read as its halves when every half is a shape: the second as it stands, or
  with the first's "often" when it is a shape only with one. When one half is not a shape, the clause stays
  whole.

  What keeps a clause a note: a second gender that is the first, or beside a `gender` of `Com` or none; a loan
  from the word's own language; letters that are not in the headword, or shown forms that do not begin like
  the word or do not hold what the letters become; "used reflexively" with no word of how far (the verb's
  `valency` was the place for that) and a shown form that is not the verb with its pronoun; "italicized"
  said of one sense.
- **The tour and the apps' contract**: `tour.py` has a feature for each key, for a value under `sometimes`
  and for a verb reflexive in some uses, and `tests/discover/` names a real word, the value the API gives
  and the words both apps show for each (`fields.json`, `checks.jsonl`, `additional.jsonl`). The tour used to
  pick every entry anew on each run, and ten more features changed nearly every word in it, which would have
  thrown away the 128 checks written against the old words. It now keeps the entries its document names with
  the features they still show, and picks the fewest more for what is left (`tour.py --afresh` picks all anew):
  the 39 rows stand as they were and six are added (*app*, *unfortunately*, *spam*, *Event*, *rico*,
  *escapar*).

What ingest read on the entries of that day (`ingest_v4.py --dry-run`):

| | clauses read into a field, all rules | more than the run for v4.19 |
|---|---|---|
| English | 8,348 | 1,265 |
| French | 2,869 | 672 |
| German | 2,058 | 395 |
| Italian | 2,425 | 427 |
| Spanish | 13,155 | 1,317 |
| Portuguese | 5,787 | 938 |

5,014 more clauses than the run for v4.19 read, and no entry kept out by the check that judges a clean entry.
The difference is not all v4.20's: the 1,069 phrases the queue wrote in between gave their words' notes an
entry to link to. Counted on the laptop's clean entries by key, the new rules give `respelling` to 1,345
lexemes, `loan` to 591, `gender_also` to 384, `sentence_place` to 376, `trademark` to 317, `parenthetical` to
252, `reflexive` with a level to 162 (77 of them `sometimes`), `italics` to 132, `copula` to 94, and
`sometimes` to about 100 values of the older keys; about 39,200 clauses are left that no rule reads.

- **What the rules will not read**: a second gender with a condition ("in Switzerland also masculine", "also
  feminine for a woman"), and "usually masculine", which says the first gender is not sure; a loan with no
  language named ("loanword, often in italics"); "rarely", which is none of the three levels; a respelling
  told in words ("the stem vowel alternates"); "with estar or andar".
- **Not done here**: the model pass over the clauses no rule reads; see the next section.

## The model pass over the notes (24 December 2026)

The last step of the plan for the notes: what no rule reads. After v4.20 the rules left 38,249 clauses in the
written entries. Many say what a key says, in words no rule expects or beside something else: "usually plural,
even for one bar", "gu > g before a and o", "town name, used without an article", "used with the and a plural
verb". `lexicon/note_pass.py` had a model read them and wrote what it read into the entries themselves, as "The
fill tables were written into the entries" says a new fact is given to the entries that lack it. No table was
kept; the work folder (`~/.cache/almonium-note-pass`) is outside the repositories and can be deleted.

- **Which clauses**: a clause the rules leave that stands word for word in the written note. First the ones
  with a word in them that a key could say (`TRIGGERS`: plural, article, passive, before a noun, reflexive, loan,
  trademark, italic, start of, comma, becomes, and the like): 16,958 of the 38,249 (German 2,371, English 3,851,
  Spanish 3,701, French 2,849, Italian 2,005, Portuguese 2,181). Then the others (`collect --without-trigger`,
  21,577 when counted), after a sample of 1,920 showed that one in fourteen states a key all the same, in words
  the list does not have: "polarizzarsi", "used with se", "adds h before e and i", "usually the afterbirth".
- **Which keys**: the grammar keys only, with their levels: `number`, `countability`, `article`, `agreement`,
  `position`, `placement`, `used_in`, `comparable`, `reflexive`, `gender_also`, `loan`, `trademark`, `italics`,
  `sentence_place`, `parenthetical`, `copula`, `respelling`. Not a spelling, a form or a link: those need more
  than the clause (the other entry, the other spelling), and the rules have them.
- **Two models, neither seeing the other** (the owner's rule for a reading that is not a rule's): Claude Opus at
  medium effort on the Claude plan, and GPT Astra 6.3 at medium effort on the ChatGPT plan, each given the same
  instructions and the same batches of 40 clauses (428, then 541). A field is written into an entry only where
  both gave it, with the same value and the same level.

| of the clauses | with a trigger word | without |
|---|---|---|
| both give no field | 10,226 | 20,220 |
| the same fields | 5,376 | 1,084 |
| only Claude gives a field | 658 | 76 |
| only GPT gives a field | 438 | 163 |
| different fields | 260 | 34 |

  Where either model gives a field, the two give the same ones for four clauses in five.

- **What is written**: the field goes into the grammar the note stands in (a sense's note fills the sense's
  grammar; a respelling is always the word's), and the clause is cut down to what the keys do not say. Where
  what is left would not be understood alone ("even for one bar"), the clause stays whole beside its field, so
  the entry says it twice and reads as it did. Examples that only show the word are dropped. Where the two
  models give different fields, the ones both give are written and the clause stays whole (153 clauses: "often
  placed after another noun without a preposition: música góspel" gives `placement: Post`, often, which both
  read, and not `position: Attr`, which one did).
- **The guards** (`put`, `mend`), which a model's answer cannot get past: the key fits the part of speech and
  the language; the grammar does not say otherwise (a noun that is `number: Sing` is not made plural, and a
  value the grammar has under another level stays as it is); a second gender is not the first; a loan is not
  from the word's own language; the letters of a respelling are in the headword, its examples begin like the
  word, and only the examples that show the change are kept ("ruedo", not "rodamos"); what is left of the clause
  is the clause's own words in their order; the entry is still one the schema allows; and one refused field
  refuses the whole clause. A clause that says what the grammar says already (a verb marked reflexive, "used
  pronominally as affaticarsi, meaning to get tired") adds nothing and is cut down like any other. The pass puts
  two keys where the rules of `note_fields.py` do not: `placement` on a noun of a Romance language that stands
  after another noun like an adjective (*un avión espía*, 123 clauses), and `agreement` on a pronoun (*everyone*
  takes a singular verb, 29). The rules still read those two only for adjectives and nouns; the clients' labels
  ("after the noun", "takes a singular verb") say the same thing of either.
- **Written** (24 December, in four runs between 01:12 and 02:51): 6,147 clauses in 5,880 entry files (English
  1,528, Spanish 1,373, French 956, Italian 799, Portuguese 713, German 511). By key, counting a clause once for
  each field it gave: `reflexive` 1,484 (some 500 of them only repeated the grammar), `article` 986, `used_in`
  877, `number` 809, `respelling` 596, `placement` 596, `sentence_place` 240, `position` 239, `agreement` 154,
  `gender_also` 152, `trademark` 105, `parenthetical` 101, `loan` 89, `copula` 75, `italics` 13, `countability`
  3, `comparable` 1. No entry was left out by the dictionary's check (`healthy`: what ingest makes of the mended
  entry has no fault), and the host's publisher took the files with none rejected. The guards refused 290
  agreed clauses in the end: a level that differs from the grammar's, two levels for one key in one clause, a
  key on a part of speech it is not for, italics said in a sense's note.
- **Cost**: Claude's 969 calls come to $73.78 at list price as the CLI counts it ($37.52 for the first 428
  batches, $36.26 for the 541 without a trigger word), taken from the Claude plan's week in its last four hours.
  GPT's calls are on the ChatGPT plans and the CLI reports no price for them: the first 134 batches ran into the
  Plus account's five-hour limit, the other 835 took about twelve points of the Pro account's week
  (`CODEX_HOME=~/.codex-2`).
- **To see what the notes hold later**: `note_pass.py collect` counts, for each language, the clauses the rules
  leave and how many of them a key might say. It is the report to run before deciding on another pass; nothing
  in ingest depends on it. Entries written under v4.20 put these facts in the fields themselves, so the pass is
  for what was written before it.
- **Not done**: the 1,476 clauses where one model gives a field and the other none, or the two share no field,
  stay notes. They are the borderline ones: a value tied to a construction ("often in the passive with
  können"), a reflexive pronoun with a meaning of its own, "used with or without the", a question that is the
  whole phrase. The 30,446 clauses in which neither model found a field stay because no key says them: what a
  word is said of, the region, the register, a synonym, a pattern.

## An entry file is the entry: kept in today's shape, in place (24 December 2026)

The owner, 24 December 2026: "Those ingestion rules, I'm not sure why they even exist, like a temporary fallback
... You had this notion that entries are immutable, and frankly, no. We need all those entries fixed in place,
updated to the latest schema, and served without any additional structure, tables, rules. If we are releasing a
new schema, we should just do a pass over existing entries and update them." And: "There should be no permanently
broken entries that are only displayed correctly because we have some rule."

Until that day a written file was "the paid text" and was not edited; ingest read it into today's shape at every
pass (a key under its new name, the sounds as the dictionary prints them, a note's clause into its field, the
frames respelled and split), so 57,998 of the 297,237 entries on disk were only right after ingest. That is over:

- **The file is the entry.** `lexicon/in_place.py` runs the same rules once and writes the result into the file.
  What an entry was before is the data repository's history. It asks nothing of a model.
- **One function holds the rules**: `ingest_v4.settle_lexeme(lang, lexeme, phrases)`, everything ingest did to a
  lexeme that reads the lexeme alone. It runs until nothing moves (one rule's result can be what another reads:
  "usually reflexive", then the auxiliary of a pronominal verb). Only `in_place.py` calls it (`shaped`), to write
  the result into the file; on a file that is in shape it does nothing.
- **A writer's stand-in is taken out** (`ingest_v4.stand_ins`, 25 December 2026): where the whole of a note, a
  context or a relation's reason is the word "placeholder", the writer had nothing to say and filled the place.
  A note goes alone; a relation goes whole, because it was made to have something there. 21 files held one when
  the rule was written: 17 "confusable" relations of a word with itself or with a misspelling of itself (враг
  with враг, prelegent with "preligent") and 4 Polish form notes.
- **What the pass will not do**, counted and named with `--show`: write a file the dictionary's check would newly
  keep out, or touch a file the repair step has a record of (a word still being mended: the record names the
  file by its text, so the mend would be bought again). Until the rules left the step that derives the clean
  entry (below) it also refused a file whose served entry would differ; that check compared the two ways of
  reaching one entry, and there is one way now.
- **The first run**, 24 December 2026: 57,998 files changed (English 17,249, Spanish 12,283, Italian 7,329,
  German 7,323, French 6,941, Portuguese 6,873; most of the English ones were written by a first run that was
  stopped to be started again as a process a language), 78 left because of a repair record, and none whose served
  entry would change. Data commit `db5bc0673c4`. Before it, the new `clean_entry` gave byte for byte the old
  one's entry for all 89,812 Italian and German words; after the change to run until nothing moves, two of 73,783
  Italian and Portuguese words differ (*addobbare*, *gloriar*: the second rule's turn).
- **When to run it**: after a change to the schema or to a rule, and after any pass that writes into the notes.
  A new key ships with the pass that writes it into the entries that lack it; it does not ship with a rule that
  reads old entries at ingest.
- **Ingest writes the file first** (same day, later). Before ingest derives a new or changed entry it runs the
  same rules on the written entry and, where they change anything, writes the result into the written file
  (`in_place.current`, `in_place.file_of`; counted as "written entries brought to today's shape in their own
  files"). The clean entry is derived from that file. So an entry a writer has just saved is in today's shape in
  its own file before it is first served, and a rule added tomorrow reaches the files in the next pass of ingest.
  A file ingest cannot write (another user's) is counted and reported, and the machine that can write it does;
  its entry is derived from the shaped text all the same.
- **A mended entry is in its file** (same day). The repair step kept a mended entry in a record beside the broken
  file, and ingest took the record's entry in place of the file's: 524 words were right only through a record.
  `repair_v4.into_file` now writes the mended entry into the written file, in today's shape, and the file's meta
  says how (`repair`: mended by a rule, amended, rewritten; `repaired_by`, `repaired_at`, `repair_cost_usd`). A
  record stands only for a word that is still broken: waiting for a paid mend, or given up. The 524 were moved on
  24 December 2026 (513 mended by a rule, 11 amended; the served entry of each was the same before and after), and
  4 records remain, all waiting. The counts and the cost of what was mended are kept in
  `out/repair/_mended.<machine>.json`, which the summary adds to the records it counts.
- **A decision of the second look is in its file** (same day). `out/review-settle/` holds what a second look
  decided about a gender, a plural or a transcription the sources contradict; ingest set those facts on the clean
  copy at every run. Ingest now sets them in the written file (`in_place.current`, which counts a decision's
  lexeme among the lexemes ingest keeps), and the 30 standing decisions were set in their 15 files that day. For
  14 the served entry is the same; for *caméraman* the note lost "plural caméramans", which the form now says.
  The decision files stay as the account of what was asked and paid for; nothing reads them to make an entry right.
- **A sense from our books is in its file** (same day, evening). When a book uses a word in a meaning its entry
  lacks, an editor model approves a new sense for an existing lexeme (`answer_book_gaps.py`). The sense was kept
  under `out/enrichment/` and ingest glued it onto the clean copy. It is now written into the word's own file:
  by the editor as it approves it (`in_place.add_sense`), and by ingest before it derives the entry, for one that
  is not there yet (`in_place.current`, `with_sense`: at the end of the lexeme that holds the sense it was set
  beside). The 31 standing ones were written into their files that day (English 23, Spanish 6, French 2; the
  served entry of each is the same). The records under `out/enrichment/` stay as the account of what was asked
  and approved: a request asked again gets the first approved wording, and the editor can offer a sense that is
  not published yet. A sense that finds no lexeme in the file is counted and reported by ingest.
- **The step that derives the clean entry runs no rule** (same day, night). `ingest_v4.clean_entry` no longer
  calls `settle_lexeme`, sets no decision and adds no book sense: it reads the entry as its file holds it. What
  it adds is what only the dictionary as a whole can say: the identifiers of lexemes and senses, which lexemes
  are another word's (dropped), the spellings the entry covers, what an earlier ingest retired, the source, and
  each frame as its parts (`patterns`, made from `frames` for matching a reader's text). The counts ingest
  reports ("clauses of a note read into a field" and the rest) are now what it wrote into the files on the
  entries' way in, and the clean entry carries none of them. Whoever judges a written entry before ingest has
  seen it shapes it first: the repair step (`repair_v4.cleaned`, so a key an older prompt named otherwise is not
  a fault to pay a mend for) and the step that publishes one asked-for word at once (`answer_wanted.derive`,
  which writes the file). An entry the rules cannot settle is derived as it stands, counted ("written entries
  the rules could not bring to today's shape") and named in the log. Before the change the old and the new step
  were run over every written entry on the laptop (390,853 in nine languages) and what each would send the
  dictionary compared: not one differs. 2,279 files were not yet in today's shape (Ukrainian 1,181, Russian 772,
  Japanese 145, which the pass had not been run over, and 181 new ones in the six others); ingest writes those
  as it meets them, and `in_place.py --langs` takes any language.
- **Still beside the file**: the review loop's outcomes (`out/review/`, none on the laptop), which patch the clean
  copy and should write the file the same way when that loop runs again; and which of two entries of one word is
  served (duplicates, aliases), which is a question about several entries and not a fact of one.

## Prompt v4.21: what stands beside a word, what it is said of, and fifteen more things the notes said (24 December 2026)

After v4.20 and the first model pass the entries still held 35,629 note clauses. Sorted by what they say (a rough
count by key words, one clause under the first group it fits): what stands beside the word about 6,000, plural
forms 2,500, region 1,900, who or what the word is said of 1,850, how it is written 1,600, its kind and class
1,600, what the pronoun of a reflexive verb means 1,570, register 1,150, verb class 1,050, the gender of words
for persons 890, sounds 620, a case or mood it takes 600; 12,565 fit no group. The owner: "I'm glad you found more
ideas on how to categorize notes, so please proceed with that."

- **New grammar keys** (the word's grammar and a sense's):
  - `beside`: what stands next to the word. A list of items, each a `side` (Before: the word stands before it;
    After; With: together, in no fixed order), then `kinds` (a part of speech, or Inf, Part, Ger, Comp, Sup, Poss,
    Neg, Clause, Bare, Plur, Sing) or `words` (words of the entry's language), and a `level` where it does not
    always hold. *rabidly*, usually before an adjective: `[{side: Before, kinds: [ADJ], level: mainly}]`.
  - `said_of`: who or what the word is said of. Items with a `role` (Subject or Object of a verb; none for what an
    adjective describes or a noun names), `kinds` (Person, Man, Woman, Child, Animal, Plant, Thing, Place, Group)
    or, where none fits, `words` (in English until v4.22, in the entry's language since), and a `level`.
  - `reflexive_meaning`: Self, Each (each other), Change (it changes or happens by itself), Fixed (the pronoun
    has no meaning of its own), Passive, NotSelf (not an action on oneself, no more known).
  - `not_used_in`: the mirror of `used_in` ("not used in the progressive"); with `mainly` it is "not usually".
  - `gender_fixed`, `collective`, `address`, `title`, `stands_alone`, `proverb`, `defective`: true.
  - `num_type` (Card, Ord, Frac, Mult), `also_as` (the other parts of speech the word is used as),
    `object_case` and `reflexive_case` (German), `mood_after` (Sub, Ind).
  - The level lists `mainly`, `often` and `sometimes` take the new keys that can be hedged, and `invariable`.
- **Elsewhere in the entry**: a form has `frequency` (mainly, often, sometimes) where the word has two forms for
  one place ("plural usually Zaghawa, sometimes Zaghawas"); the relation types `short_form` and `short_for`.
- **The prompt** (v4.21) names each key with an example and tells the writer that the note never says what one
  of them says, nor where or in what register a word is used (the sense's regions and labels say that).
- **No rule at ingest reads these.** Entries written before v4.21 get them from a pass that writes into the
  files: `note_pass.py`, the same two models reading blind, now asked about every key (the 17 of v4.20 and
  these) and about a plural, a feminine, a spelling, a short form, a region by country and a label of register.
  A region within a country (Scotland, the north of Germany) and a subject field outside the list (heraldry,
  poker) have no place in the schema yet and stay notes.
- **A trial on 120 clauses** (40 English, Spanish and German, picked across the groups): both models gave no
  field for 61, the same fields for 50, different ones for 3, and one model alone for 6.
- **The pass**, 24 December 2026: 35,589 clauses in 894 batches of 40. Claude Opus (medium effort) read all of
  them and gave a field for 15,864; GPT 6.3 Astra (medium) read all of them too, blind. Written into the files:
  11,864 clauses in 11,050 entries. For 11,139 the two gave the same fields and the clause left the note (or
  kept only the words no field says); for 725 they differed, the fields both gave were written and the clause
  stays whole beside them. Nothing was written for 1,464 the second model read otherwise, for 1,071 a guard
  refused (a value the key does not take, a clause changed since, an entry the schema would no longer allow) and
  for 307 whose answer named no key of the schema. 19,752 clauses got no field from the first model and stay
  notes. By key: `beside` 4,182, `reflexive_meaning` 1,523, `said_of` 1,517, a plural 680, a feminine 406,
  `stands_alone` 377, `gender_fixed` 375, `reflexive` 370, a spelling 335, `also_as` 328, `address` 299,
  `short_form` 270, `invariable` 237, `proverb` 219, `short_for` 216, an article 211, `used_in` 201, `placement`
  170, `title` 123, `object_case` 116, `reflexive_case` 101, `defective` 95, `collective` 84, `mood_after` 80,
  `not_used_in` 78, `number` 75, `num_type` 73, and 18 more keys under 75 each. Claude's reading cost $81.21 at
  list price on the plan account; GPT's ran on the Pro plan. `in_place.py` then shaped 125 of the files again (a
  field now said what another clause of the note said).
- **The dictionary service** took the keys first (`f207a5d`), as it must: it validates every publication; and
  how often a form is the one used (`669436f`), which the backend passes on (`146de623`).
- **The cross-client contract** (`tests/discover/fields.json`): 48 of the 49 new fields are tested, each named
  with a real entry that shows it and checked through a scratch dictionary, the backend, the web app and the
  mobile app (`tests/discover/additional.jsonl`, 21 entries from *donner lieu* to *recollect*). One is left:
  no written entry says `defective` of a single sense yet. The tour (`docs/LEXICON_TOUR.md`) is 47 entries and
  140 features: *awful* lost its note to a field, so *has* shows a sense's note and a short form ('s), and *p*
  shows what a short word stands for (penny).

## Prompt v4.22: what a reader reads is in the language of the entry (24 December 2026)

Until v4.21 the prompt asked for five things "in English" whatever the language of the entry: the grammar note,
the note of a form, a pronunciation's `context`, a relation's `why`, and the `words` of `said_of`. An entry so
defined its word in German and explained its grammar in English, to a reader who may know none. The owner, on
seeing it in the Ukrainian entries: "it should be in that same target language." It was English in every
language: 83,336 pieces in the entries of German, French, Spanish, Italian, Portuguese, Dutch, Polish, Russian
and Ukrainian (29,000 notes, 11,600 notes of forms, 41,800 `why`, 1,300 `context`).

- **The rule.** Everything a reader reads is in the language of the entry, as the definition and the example
  are. `reject` alone stays English: no reader sees it. A fact that has a key is shown by the apps as a label in
  the reader's own language, so the more a key says, the less this free text matters.
- **The prompt** (v4.22) says so once, before the first thing it governs, and each place that said "in English"
  says the language. A `why` tells two words apart in plain words of the language, never by a translation
  ("der Graben (ditch)"). The clauses of a note are divided by "; ". The examples that carried such a remark
  carry it in their language (`gold/v4.22`: German, French, Italian, Portuguese, Japanese; Spanish and Russian
  had none). A trial of twelve entries in eight languages wrote every such remark in the language, with the
  codes `before` and `weak` beside the `context` as before.
- **The schema** changes in its descriptions only.
- **The rules that read notes** (`note_forms.py`, `note_fields.py`, `note_links.py`, `told_twice.py`,
  `said_when.py`) match English wording. They were written for the entries of earlier prompts, all of which
  are in today's shape; in an entry written under v4.22 they find nothing to read outside English, and the
  writer states the fact in its key, as v4.21 already asks.
- **The entries written before** get the same from a pass that writes into the files, `own_language.py`:
  - `collect`: every such piece that is not plainly in the entry's language already (it has a word of the
    language and none of English), once for each wording with every place it stands ("short form" is the note
    of 1,374 Russian forms): 80,207 places, 66,652 wordings.
  - `ask`: Claude Opus says each in the language. It is told to say exactly what the English says, to keep
    every cited word, form and transcription, to spell as the language's first variety does (Portuguese:
    Brazil), and to return a piece that is in the language already as it is.
  - `check`: GPT 6.3 Astra sees the English and the answer and passes it or names a fault.
  - `apply`: writes what was passed. It refuses an answer that drops a cited word or transcription, is longer
    than the schema allows, still reads as English, would be read by a rule as something else (the file must
    stand as written), or would make the dictionary's check keep the entry out.
  - A piece that was refused is asked again in a second round with what was wrong (`collect --after`).
  The pass asks only about what still reads as English, so it can be run again at any time, and it keeps
  nothing beside the entries.
- **The first run** (24 and 25 December 2026): Claude Opus answered all 1,734 batches (about $120 at list
  price, on the plan). GPT 6.3 Astra read 563 of them (German, French, Spanish) before the Codex account's week
  ran out; of what it read it passed 23,278 pieces and faulted 1,649 (7%). The passed ones were written into
  18,768 entry files on 25 December (`why` 8,936, notes 10,218, form notes 1,833, `said_of` 2,082, contexts
  209). Refused at `apply`: 217 that drop a word the English cites, 57 longer than the schema allows, 21 that
  still read as English, 11 with no answer, 1 a rule would read as something else; 5 files the dictionary's
  check would keep out were left. The other 1,171 batches (46,453 places) waited for the second model.
- **The rest of the first run and a second round** (25 December 2026, when a Codex account was back): GPT read
  the other 1,171 batches; over the whole run it passed 60,044 pieces and faulted 9,083. `apply` wrote 38,932
  more pieces into 33,734 files (`why` 26,387, notes 9,616, form notes 1,887, contexts 596, `said_of` 446);
  33,995 places were no longer as collected, most of them the ones written the night before and the notes the
  note passes had moved into fields meanwhile. The second round (`collect --after`, work folder
  `~/.cache/almonium-own-language-2`) asked again about 12,132 places in 307 batches, each with what was
  wrong: GPT passed 8,491 and faulted 2,031, the first model called 1,603 already in the language, and 9,661
  pieces went into 8,453 files ($64 at list price on the Claude plan for the round). The server published
  33,671 and 8,017 entries from the two, none rejected, and `in_place.py --dry-run` changes nothing after
  either. A fresh `collect` still finds 4,242 places that do not plainly read as the entry's language, of the
  80,207 the pass began with (Polish 973, Russian 596, Ukrainian 515, Dutch 496, French 446, German 367,
  Portuguese 329, Italian 277, Spanish 243); part of those are short pieces that are in the language and the
  detector cannot tell, the rest were faulted twice.
- **A third round, the last** (25 December 2026, work folder `~/.cache/almonium-own-language-3`, 106 batches,
  $11 at list price): of those 4,242 places the first model called 1,985 already in the language, GPT passed
  1,312 and faulted 809, and 1,283 pieces went into 1,257 files (published: 1,128 accepted, none rejected).
  3,045 places are still flagged: the 1,985 that are in the language already, and about 1,060 that three
  rewrites did not get past the second reader or the guards (faulted 793, dropping a cited word 56, the rest
  small). Those stay in English: they need a person or another way, not a fourth try.
- **Claude Fable is not a second reader for this** (measured 25 December on 12 batches GPT had read, 480
  pieces, $1.96 at list price): GPT faulted 49, Fable 3, and only 2 were the same. Some of GPT's faults are
  taste, but it also caught a dropped preposition and a meaning made stronger, which Fable passed.
- **A trial of 270 pieces** (30 in each language): the second model passed 250 and faulted 20, nearly all of
  them a `why` whose English translation had to become a description ("carpenter" narrowed to a maker of
  furniture; a capital city added). The guards refused two French notes for a space before the semicolon, which
  the pass now removes.
- **Seen on the way.** The same few remarks stand on thousands of forms (Polish "only of groups that include
  men" in a dozen wordings on more than 2,400 forms; Russian "short form" on 1,818). They are features of the form
  and belong in a key, not in a sentence in any language.

## Prompt v4.23: what the notes on Polish, Russian and Ukrainian forms said is a value of a feature (24 December 2026)

Counting the English free text for v4.22 showed the same remark on thousands of forms: "only of groups that
include men" and a dozen other wordings of it on some 4,000 Polish plural forms, "short form" (with or without
"used as a predicate") on 1,990 Russian adjective forms, "after в and на" on second locatives. The owner: "let's
audit existing established dictionaries for their shorthands and conventions. overall i agree that more fields,
less free text". The audit read what each tradition prints and what the Universal Dependencies treebank of the
language writes:

| What the note said | The dictionaries' mark | Universal Dependencies | In the entry now |
|---|---|---|---|
| Polish plural used of men and groups that include a man | męskoosobowy: `mos` (pl.wiktionary), `m1` (NKJP, SGJP) | `Gender=Masc` with `Animacy=Hum` | a form's `Gender=Vir` |
| the other Polish plural | niemęskoosobowy: `nmos` | no one value | a form's `Gender=Nvir` |
| Russian and Ukrainian short form | кратк. ф. (Кузнецов, ru.wiktionary), коротка форма | `Variant=Short` | a form's `Variant=Short` |
| Russian form after в and на | местн., П2 (Зализняк), `loc2` (OpenCorpora) | plain `Case=Loc` | a form's `Case=Loc2` |
| Russian form for an amount | разд., Р2, `gen2` | `Case=Par` | `Case=Par` (was allowed) |
| form after numerals | счётн. ф. | `Number=Count` | `Number=Count` (was allowed) |
| pronoun form after a preposition, and without | з прийм., без прийм. (СУМ) | `PrepCase=Pre`, `Npr` (Polish treebank) | a form's `PrepCase` |
| a verb of both aspects | сов. и несов., dwuaspektowy, недок. і док. | none | the word's `aspect: Both` |
| animate or inanimate in one sense | одуш., неодуш. | `Animacy` | `animacy` in the sense's grammar |

- **Vir and Nvir are ours.** Polish grammar and its dictionaries name two genders of the plural; Universal
  Dependencies spells the first as two features and has nothing for the second. An entry follows the
  dictionaries, and the schema's description says what the treebank writes.
- **The prompt** (v4.23) tells a Polish, a Russian and a Ukrainian writer to state these in the features and
  not in a note. The Russian forms rule had asked for "a note saying when it is used", which is where the notes
  came from.
- **The entries written before** get the values from two passes that write into the files: `form_note_pass.py`
  for the notes on forms (every wording once, two models that do not see each other's answers, written only
  where both read the same features and the form can take them: a plural for Vir, a locative for Loc2, a
  genitive for Par), and `note_pass.py`, which now knows `aspect` and `animacy` and is run over Polish,
  Russian, Ukrainian and Dutch for the first time: its two rounds on 24 December read the six other languages
  only, so those four still say in notes what the keys of v4.18 to v4.21 say ("się means each other",
  "parenthetical, set off by commas", "collective noun").
- **Not done yet**, each named by the audit: a Polish noun's own class (`m1`, `m2`, `m3`: masculine personal,
  animate, inanimate), which decides which plural it takes and is `Anim` or `Inan` today; the depreciative
  plural (`depr`: te profesory); "only" or "usually in the short form" of a Russian adjective (только кратк.,
  обычно кратк.); a spelling the 2019 Ukrainian rules allow as a variant; the Russian forms a dictionary marks
  as avoided. The audit read: the abbreviation list of the Polish Wiktionary (`pl.wiktionary.org/wiki/Aneks:Skróty`),
  the WSJP editing rules (`pliki.wsjp.pl/zasady_opracowania_wsjp.pdf`), the NKJP tagset
  (`nkjp.pl/poliqarp/help/ense2.html`), entries of the Russian and Ukrainian Wiktionaries and of slovnyk.ua, and
  the Universal Dependencies pages of the three treebanks (`universaldependencies.org/treebanks/pl_pdb`,
  `ru_syntagrus`, `uk_iu`) and of the features (`/ru/feat/Variant.html`, `/ru/feat/Number.html`,
  `/u/feat/Number.html`). sjp.pwn.pl, wsjp.pl entry pages and the 2019 rules' own text could not be reached and
  were read through other sites.

### The fill over the entries written before (25 December 2026)

`form_note_pass.py` read every note on a Polish, Russian or Ukrainian form once per wording (1,478 wordings on
9,036 forms), by Claude Opus and blind again by GPT 6.3 Astra, and wrote what both read the same: 8,029 forms
in 5,289 entries now say it as a feature (`Gender=Vir` 4,136, `Gender=Nvir` 1,021, `Variant=Short` 2,103,
`Case=Loc2` 153, `Case=Par` 112, `Number=Count` 61, `PrepCase` 63, `Case=Voc` 21) and 410 of them how often the
form is the one used. Left as notes: 883 forms whose note names no feature, 84 whose other features cannot take
the one read, 22 the second model read otherwise, 3 answers the schema does not allow. Where the two models
left different words of a note (78 forms), or what was left is half a sentence ("which stand in the genitive",
6 forms), the feature is set and the note stays whole. A dry run of `in_place.py` over the three languages
afterwards changes no file.

`note_pass.py` did the same for the grammar notes of the Dutch, Polish, Russian and Ukrainian entries (work
folder `~/.cache/almonium-note-pass-3`), with `--agreed-only`: 3,949 clauses in 3,440 entries are fields now
(`reflexive_meaning` 1,123, `said_of` 790, `beside` 785, `aspect` 410, a sense's `animacy` 198, `parenthetical`
160, `gender_also` 116, `reflexive` 94, `address` 91, and 23 smaller ones). Left as notes: 3,491 clauses that
name no field, 249 the second model read otherwise, 209 a guard refused, 101 where the two models agreed on part
and the clause stays beside the fields, 2 answers the keys do not allow. `in_place.py` then moved a field from
the word to its senses in 142 of the files, and a second run changes nothing. The server published them at
00:53 UTC on 25 December: 3,502 accepted, none rejected.

## Prompt v4.24: what a form stands before, a doubled consonant, a reformed spelling (25 December 2026)

The owner asked how the entries compare with the established dictionaries of the six languages (Duden and DWDS,
Oxford Learner's, Le Robert and Larousse, Treccani, De Mauro and Zingarelli, the RAE's, Priberam), and whether
they print something of the kind the Italian stress and the French liaison were. Four things were still said in a
note or not at all, each about how a word meets the word beside it or how it is spelled:

| What the dictionaries print | Example | In the entry now |
|---|---|---|
| which form of a word stands before which start | Italian *quel libro*, *quello studente*, *quell'amico*; French *bel homme*, *cet arbre* | a form's `Before`: Vowel, Cons or Impure, several joined by a comma (*quegli*: Vowel,Impure) |
| the form a word takes only before its noun | Spanish *gran*, *buen*, *primer*, *algún* | a form's `Placement=Pre` |
| the doubling of the next consonant (raddoppiamento sintattico; DOP and DiPI mark it word by word) | *a casa* /ak.ˈka.sa/, *è vero*, *tre cani* | the word's `next_start: Double` |
| which of two accepted spellings the 1990 rectifications introduced | French *ognon* beside *oignon*, *cout* beside *coût* | a spelling's `reformed: true` |
| a feminine noun in stressed a that takes *la* all the same | Spanish *la hache*, *la a* | the word's `initial: Cons` |

- **`Before` and `Placement` are features of a form**, like `PrepCase` (v4.23), so a `form_of` entry can carry them
  too. Their values are the words the entries already use: `Before` has the values of a pronunciation's `before`
  and of `initial` (how the next word begins is that word's first sound, or its `initial`), `Placement` those of
  the grammar's `placement`. A form that stands before a certain start says `Before` and not `Placement`. The
  headword itself is the form used elsewhere and says nothing.
- **`next_start`** is the counterpart of `initial`: `initial` says how the word before treats the start of this
  word, `next_start` what this word does to the start of the next. It is stated on the short words that double
  (*a*, *da*, *e*, *che*, *è*, *ho*, *tre*) and on *come*, *dove*, *qualche*, *sopra*. A word of two or more
  syllables stressed on its last (*città*, *perché*, *andrò*) doubles by rule, which a program reads from its
  reading, so it states nothing. The north of Italy does not double; the entries describe the standard the
  pronunciation dictionaries record.
- **`reformed`** is not `pre_reform`. A `pre_reform` spelling is no longer taught (*daß*, *acção*); a `reformed`
  one is the newer of two that are both correct today, and the traditional one says nothing. A pair the
  rectifications did not make (*clé* and *clef*) has neither.
- **Spanish *el agua*** had no key in this version, only the few nouns that take *la* all the same
  (`initial: Cons`). That lasted an hour: see v4.25 below, where both kinds state it.
- **The entries written before** get the values from `lexicon/next_word_pass.py`, which writes into the files as
  the passes before it did: two models that do not see each other's answers, a value only where both give the
  same one and the entry can take it, a note shortened only where both leave the same words. Both models are on
  the Claude plan this time (Opus first, Sonnet second), because the ChatGPT plan's week was nearly used up; they
  are two models of one family, which is a weaker check than the two families of the passes before.
- **What the pass wrote** (25 December 2026, `next_word_pass.py forms|double|reformed apply`):

  | Kind | Asked | Written | Left alone |
  |---|---|---|---|
  | forms (fr, it, es, pt) | 275 words with a form that might be chosen | `Before` on 36 forms and `Placement=Pre` on 17, in 33 entries; 34 form notes and 8 word notes that said only that are gone or shorter | 1 form the two read differently; 1 form note kept whole because the two left different words |
  | double (it) | 168 words of one syllable in a vowel, and the six longer ones | `next_start: Double` on 96, in 68 entries | 8 that one model named and the other did not (*mo*, *mou*, *pois*, *pro*, *sciò*, the interjections *ni* and *o*); 64 that neither named (*di*, the articles, the clitics, *hai*, *poi*, *mai*) |
  | reformed (fr) | 2,480 words written in two or more ways | `reformed: true` on 544 spellings, in 495 entries | 68 words where the two named different spellings; 1,869 with no reformed spelling |

  The words were asked about twice where another pass had reworded their notes in between (the notes went into
  the entry's own language the same night): a word whose note is not the one a model was shown is not written.
  The steps of the three kinds cost $8.4 of plan usage as the CLI counts it.
- **A one-syllable verb form that doubles** (*va*, *fa*, *sta*, *può*, *sa*, *so*, *do*, *dà*, *fu*) states
  nothing unless it is an entry of its own (*è*, *ho*, *ha* are, as forms of the auxiliaries, and have the key):
  `next_start` is a key of a word's grammar, and a form in a verb's table has no grammar.
- **Not done**: a form whose own start differs from its headword's still cannot state an `initial` (*yeux*,
  *dei*); a form that is itself a 1990 spelling (*il clot*, *des après-midis*) says so in its note; the
  established dictionaries also have synonyms, the word's origin, full conjugation tables and entries for
  abbreviations (*usw.*, *etc.*) and for prefixes and suffixes, none of which the entries have.

## Prompt v4.25: a Spanish feminine noun in stressed a states its article (25 December 2026)

v4.24 left *el agua* to a rule: a feminine noun whose first syllable is a stressed a takes *el* and *un* in the
singular, which its gender and its first sound say, so only the exceptions (*la hache*) had a key. Looking at the
entries before the fill showed why that does not hold:

- **The rule was a note in most of them.** Of 113 feminine nouns in stressed a, some 85 said "takes el and un in
  the singular" in the note, each in its own words, which is a fact a program should read and a sentence that
  should be made from a field.
- **A client cannot work it out.** Gender and transcription say *el* for *la alta costura* and *la alta mar*
  (the first word is an adjective), *la app* and *la arqui* (shortenings keep the article of the full word), *las
  arras* and *las aguas termales* (no singular), and the names of letters.

So `initial` is stated on both kinds, on a feminine noun whose first syllable is a stressed a and on no other
Spanish word:

| Value | Means | Examples | The clients say |
|---|---|---|---|
| `Vowel` | *el* and *un* stand directly before it in the singular | *el agua*, *un hacha*, *el águila*, *el área* | takes el and un in the singular |
| `Cons` | *la* and *una* do all the same | *la a*, *la hache*, *la alfa*, *la app*, *la alta costura* | takes la, not el |

The prompt's Spanish sentence asks for the key and for no note that repeats it; the other languages' prompts are
v4.24's to the letter. The entries written before get it from `next_word_pass.py el`, by the same two models and
the same rule as the three kinds of v4.24: the key where both name the same article, nothing where either says
neither can be said (a plural, a name without an article), and a note shortened only where both leave the same
words ("adjectives are feminine: el asma alérgica" stays). A noun of common gender (*el árabe*, *la árabe*) and a
masculine with a feminine form (*árbitro*, *árbitra*) state nothing: the feminine there is a form or a use, and
neither can carry the key yet.

Written on 25 December 2026 (`next_word_pass.py el apply`): of 113 nouns, 90 have `Vowel` and 13 `Cons` (*a*,
*hache*, *alfa*, *app*, *arqui*, and eight expressions that begin with the adjective *alta*); 10 have neither (a
plural, a name used without an article). 69 notes that said only the rule are gone, 10 are shorter, and 18 stand
whole, because the two models left different words of them or because they say something else. *alfa* said "el
alfa" in its note and both models gave *la*, with the Diccionario panhispánico de dudas (the names of the letters
*a*, *hache* and *alfa* keep *la*). The steps cost $0.9 of plan usage, the nouns having been asked about twice for
the same reason as above.

**The tour and the clients.** `docs/LEXICON_TOUR.md` is 53 entries and 146 features: six rows show the facts
of v4.24 and v4.25 from real entries (*ce*: *cet* before a vowel; *bueno*: *buen* before the noun; *e* doubles;
*août* beside *aout*; *agua*; the letter *a*). The web and mobile clients say them ("masculine singular, before
a vowel", "before the noun", "doubles the next consonant", "since the spelling reform", "takes el and un in the
singular", "takes la, not el"), and the backend's cross-app run checks each on the dictionary service, the web
page and the mobile sheet; the four new keys are `tested` in `tests/discover/fields.json`. The same run now
checks the three keys of v4.23 that had waited for their fill (`Variant` on *адресован*, `PrepCase` on *її* and
*неї*, a sense's `animacy` on *алкоголичка*).

**A third reading by a model of another maker** (25 December 2026, the morning after). The two models that
filled v4.24 and v4.25 are both Claude models, so GPT Astra 6.3 (medium effort, the ChatGPT plan, 92 calls) read
the same batches without seeing an answer (`next_word_pass.py <kind> third`), and `compare` set what it says
beside what the entries hold. Where the two differ, a source decides, not a count of models, and `settle` writes
the outcome (`settled.json` in the work folder names each word and its source):

| Kind | In the entries | The third says the same | What the sources settled |
|---|---|---|---|
| forms (fr, it, es, pt) | 53 values | 53, and it names no other | nothing to settle |
| el (es) | 103 nouns | 103, and the same 10 with neither | nothing to settle |
| double (it) | 96 words | 91 | every one of the 168 words is looked up in Canepari's DiPI (dipionline.it), which marks a word that doubles (`ˈtre*`) and one that does not (`ˈklu°`): Double is what its modern or its traditional pronunciation says, not what it only allows. Of the five the third does not name, *go*, *ni* and *pro* (the nouns) double there and stay; *bra* and *ghi* are not in it and stay as stressed words of one syllable written with their vowel, like *go*, *gru* and *blu*. *sopra* the adverb is taken out (only the preposition doubles). Written: *mo* and *sciò* (Opus and GPT), and *bu*, *mou*, the interjection *ni* and *ove*, which DiPI marks and no two models named. Not written: *ah*, *deh* and the other interjections in h, and *clou*, *cru*, *flou*, *show*, *quai*, *biot*, which DiPI gives without doubling first. 104 words now |
| reformed (fr) | 544 spellings | 528 | of the 16 it does not name, 15 are in the Renouvo list of the 1990 spellings, the 1990 report itself (*sénestre*) or marked in the French Wiktionary (*courbattu*) and stay; *rewriteur* is in none and is taken out. 86 spellings left out the night before are written: 64 the Renouvo list has as a headword (*féérie*, *relai*, *ballotage*, *lieudit*, *supporteur*, *iglou*), 12 the French Wiktionary marks (*extraconjugal*, *libéro*, *kébab*), and 10 that two models of the two makers name and the report's rule joins (*ultragauche*, *vidéoclub*, *sociopolitique*). 629 spellings now |

A spelling only one model names and no source has is not written (50 French ones, *startup*, *pitbull*,
*showroom* among them), nor is one two models name that neither list has and no rule of the report gives
(*guetapens*, *halebas*, *kilowattheure*, *pourcent*, *chacha*). The sources are read, not kept: the Renouvo list
(renouvo.org, "Mots concernés"), the report in the Journal officiel of 6 December 1990 as the Académie française
publishes it, and the French Wiktionary's mark of a 1990 spelling. For Italian the rule alone is not enough: Treccani's
Enciclopedia dell'Italiano (*raddoppiamento sintattico*) has every word stressed on its last syllable double,
borrowed ones too, and DiPI records word by word that *clou*, *cru* and *show* do not, so the word's own entry
in DiPI decides and the rule only where DiPI has none. The list holds single words, so the 107
expressions written the night before (*boite de nuit*, *s'il vous plait*, *cent-mille*) rest on the three models,
which all name them.

**The words whose entry had the traditional spelling only** (25 December 2026, the same day). The fill and the
third reading asked only about a word its entry writes in two ways or more, so an entry with one spelling was
never looked at. The Renouvo list set against every French entry and the live dictionary: of its 2,421 lines,
1,329 are words the dictionary has in no spelling; of the 1,092 it has, 1,007 are found by their 1990 spelling
(marked, or the entry's own headword, or only a form differs: *il cèdera*, *il étincèle*) and 85 were not
(*bienêtre*, *chauvesouris*, *passetemps*, *hautparleur*, *renouvèlement*, *teeshirt*), with 60 of the forms the
list writes out. The pairs of an entry's word and the list's headword are matched by letters alone (accents,
hyphens and doubled letters left out) and by part of speech, then read by eye (*blesser* is not *bléser*,
*goutteux* not *gouteux*, *Canada* not *canada*): 113 pairs. GPT Astra 6.3, asked blind for the 1990 spelling of
each word from its traditional spelling and definition, gave the list's own for 106; the other seven are in the
French Wiktionary with its 1990 mark or in the report itself (*contrexemple*, *contrexpertise*, *crèneler*,
*in extrémis*, *kéfié*, *snifer*, *trompéter*). `settle` takes `"add": true` for these: the spelling is added
after the traditional one, as `{"text": …, "reformed": true}`, in the entry's file; 112 were written into 107
files (*presqu'ile* was there). What stays out: a word of the list that the dictionary has in no spelling, and
the list's choice between two spellings that both existed before 1990 and that the entry has side by side
(*yak*, *pogrome*, *shampoing*, *pouding*: 27 of them), which is a recommendation to dictionaries and not a
spelling the reform introduced.

**The forms of those spellings** (26 December 2026, on the owner's "fix them as you think is good"). Of the forms
the Renouvo list writes out, 59 were still not found by the live lookup: a 1990 spelling's own plural
(*hautparleurs*, *rondpoints*, *hotdogs*), the regular plural the rectifications give a compound or a borrowed
word (*garde-chasses*, *alphas*, *tuttis*) and the future and conditional of three verbs (*profèrera*,
*relèguerait*, *béquètera*). No entry listed them and Wiktionary's index does not have them. 48 are now forms
in 45 entries' files, written as the writer writes such a form elsewhere (*après-midis*, *cèderai*): a plural
with the note "pluriel de la graphie de 1990 hautparleur" or "pluriel recommandé par les rectifications de
1990", said as the singular is (its -s is silent; no reading where the entry's reading is another spelling's,
*lingam* for *linga*); a verb form with "orthographe des rectifications de 1990" and no reading. All 45
entries pass `note_pass.healthy` with the form, and GPT Astra 6.3, asked blind for the 1990 form of each word,
gave the list's own for all 48. The other 13 lines of the 59 are of ten words the dictionary has in no spelling
(*à-pic*, *bléser*, *chérer*, *canada* the apple, *etcétéra*, *fairepart*, *hors-ligne*, *quanta*, *sans-façon*,
*sans-fil*). For the three verbs only the two forms the
list writes out are found; their other persons are not.

**A word written as an ordinary noun beside its abbreviation** (the same day). Three abbreviations have an entry
of the same letters without the point that points at the same full word: English *Mrs* beside *Mrs.* (two
spellings in use, both abbreviations), Italian *prof* beside *prof.* (a word people say) and French *tél*
beside *tél.*, where prompt v4.11 had written *tél* as a noun meaning the telephone. Asked today, the writer
refuses it ("abbreviation, written tél. (short for téléphone)"); that answer stands in the file in place of the
old entry, and the dictionary withdraws the noun. Without it *tél* opened *tel* ("such"), which the lookup finds
with accents set aside before it looks by letters; so *tél* is listed in the entry of *tél.* as a second
writing of it (French cards write "Tél :"), and opens the abbreviation.

Regenerating the tour after the notes went into the entries' languages showed two of its detectors reading what
is no longer there, and both are corrected: a second locative is a form with `Case` Loc2 (a plain Loc is the
Russian prepositional since v4.23), and a weak form is one with `weak: true` (the tour looked for the English
word "weak" in the context, which is Spanish in a Spanish entry now). Four checks pinned English text that is
now French, German or Spanish (*au-dessus de*, *Ross*, *las*, *donner lieu*) and pin what the entries hold.
The generated sentence for *donner lieu* reads "the subject is usually a thing or événement" in an English
interface: the word comes from the entry, in its language, and the frame from the client. Both clients print
such a word in italics since 25 December (web a8d4650e, mobile 5dacc25; upright for Chinese, Japanese and
Korean): the words of `beside` and `said_of`, the auxiliary ("with *avoir*") and a separable prefix. The line
carries Unicode's isolates (U+2068, U+2069) around the word, which print nothing, so the text a check reads is
the same.

## Prompt v4.26 and v4.27: an abbreviation is an entry (25 December 2026)

Until this day an abbreviation was refused at three points: the word lists offered it without its points and
capitals (*Bzw*, *Etc*, *ecc*, *adn*, *ceo*), the gate drops a spelling Wiktionary files only as an abbreviation
of another word, and the prompt told the writer to reject one. Of 39 common ones asked of the live dictionary,
three were found (*DVD*, *TV*, *Lkw*, written as ordinary words); *etc.*, *e.g.*, *usw.*, *z. B.*, *Mme*, *Sra.*,
*USA*, *EU*, *ONU* were not. The owner: "i want to have abbreviations".

- **Schema.** `kind` takes `abbreviation`, and the grammar has `read`: `Full` (said as the full words: *usw.* is
  *und so weiter*), `Letters` (*USA*, *TVA*), `Word` (*NATO*, *ONU*). The lemma is the abbreviation as it is
  written, with its points, spaces and capitals; other ways of writing it are `spellings`; the full expression is
  the relation `short_for`, which the schema had; the transcription is of what is said.
- **Prompt.** v4.26 is v4.25 with a paragraph on the kind, `read` among the grammar keys, and the sentence on
  rejects changed: an abbreviation is no longer one, except when it is offered without its points or capitals
  (*etc* for *etc.*, *usa* for *USA*: the reject names how it is written) or is met only in tables, in dictionaries
  or in one trade. A trial of 30 (five a language, Opus at medium effort, 25 December) read well; three things it
  showed are in the paragraph: a form is listed only where it is written differently (*Nrn.*, *Mmes*), the
  commoner of two readings is the value and the note says the other (*e.g.*), and the transcription is of the
  full words where the reading is `Full`.
- **v4.27, an hour later.** v4.26 also rejected an abbreviation offered without its capitals (*usa*, *tv*), which
  is how the general list offers every one, and how the entries *tv* and *dvd* were written: a repair of such an
  entry would have turned it into a reject. v4.27 writes it, with its capitals in the lemma; only one offered
  without its points is a reject, since ingest keeps a lexeme whose lemma or spelling is the headword, whatever
  the case, and *etc* is not *etc.*.
- **The gate is as it was.** The general list holds tokens without points, which are not abbreviations as they
  are written, so the gate's reject stands for it. A list of abbreviations is written with `--no-gate`. The
  Wiktionary index gives an abbreviation and a misspelling one flag, so a reader's missed lookup of an
  abbreviation no list holds was not written on demand until 26 December ("Abbreviations a reader asks for",
  below).
- **The list** (`headwords/abbr-<lang>.json`, 605 headwords: en 109, de 104, fr 105, es 103, it 88, pt 96). Our
  own books were counted first (read-only, on production: 187 English, 129 German, 129 French, 112 Spanish
  books) and hold few: titles (*Mr.*, *Mrs.*, *M.*, *Sr.*), *etc.* in 36 to 41 books of each language, *usw.* in
  41, *Nr.* in 25, *n.º* in 15, *z. B.* in four, and a handful more (*P.S.*, *a.m.*, *Esq.*, *Cía.*, *V. E.*). So
  the list is the everyday one: Opus 5.6 and GPT Astra 6.3, neither seeing the other, each listed up to 150
  abbreviations a learner meets in running text of today, most frequent first, and the list is what both name
  (some 100 a language of 111 to 148 each gave), in Opus's way of writing it (in GPT's for Spanish, where it
  kept the small letters of *avda.* and *dpto.*), with the few our books add. Left out: an abbreviation an entry
  already writes as an ordinary word (20: *TV*, *DVD*, *OK*, *DNA*, *SMS*, *WLAN*, *HLM*; see "The older
  entries" below), and four with a slash, which cannot be a file's name (*N/A*, *c/*, *s/n*, *c/o*; written
  the same day, see "Abbreviations with a slash" below).
  Four German refusals of the same name (*UN*, *EM*, *UdSSR*, *ICE*) were taken out so that the entries are
  written. Written with `LEXICON_DIRECT=1 claude_code_writer.py --model claude-opus-5-6 --headwords abbr --no-gate`.
- **Lookup** (the dictionary service, 8aba9f0). A tap on *usw.* in a book sends *usw*, one on *z.B.* sends *z.B*,
  and nobody types the spaces of *z. B.*. After the exact and the folded match, a lexeme of kind abbreviation is
  found by its letters alone, points and spaces set aside on both sides (`lexicon.letters`, with an index on
  lexemes of that kind only, so that *in dem* does not find *indem*). A word is matched without regard to capitals, so
  *US* and *us*, *IT* and *it* both answer; the lexeme written as the reader wrote the word is first, and for a
  word that only begins with a capital the one in small letters (service 4147eeb).
- **What was written.** 599 entries and six refusals, 672 lexemes of kind abbreviation (en 123, de 116, fr 117,
  es 112, it 95, pt 109): 286 read by their letters, 303 as the full words, 83 as a word. The six refusals are
  right: a plural that is a form of an entry written beside it (*MM.* of *M.*, *Mmes*, *Sres.*, *págs.*, *pp.*,
  *sigg.*), and each singular lists it among its forms. The Portuguese *apto.* was written twice as the adjective
  *apto* and is off the list. All 599 pass the check the dictionary makes of an entry (`note_pass.healthy`).
- **A word of the same letters.** Under a headword in capitals the writer also wrote the ordinary word in small
  letters: *us* under *US*, *it* under *IT*, *who* under *WHO*, *pin* under *PIN*, 25 lexemes in 22 files. Where
  that word has an entry of its own the lexeme was taken out of the abbreviation's file (*tom* under French *TOM*,
  *eso* under Spanish *ESO* and *pin* under Italian *PIN* have none and stay). The sentence that tells the writer
  that such a word has a headword of its own is in v4.29.
- **Read a second time.** GPT Astra 6.3 was shown each abbreviation with its part of speech and the first six
  words of its definition, and gave the full expression and the reading without seeing ours: the reading was the
  same for 658 of 672, the full expression for 643. The 28 other full expressions are one thing said two ways
  (*USA* in German as *Vereinigte Staaten von Amerika* or in English, *hrsg.* as the verb's dictionary form);
  French *PME* is *petite et moyenne entreprise*, as Larousse has it. The 14 readings were looked up, not counted:
  German *a. D.* and *PLZ* (the German Wiktionary gives the letters alone), French *HT* (Wiktionnaire: \aʃ.te\),
  Italian *ONG* (Treccani: the letters first), English *e.g.* (letters first, and it stands for *exempli gratia*)
  and *ASAP* (the word first, English Wiktionary) were changed in their files, the other reading kept in the note
  and the transcriptions; French *FAQ*, Spanish *OMS*, English *VAT* stand as written by the same sources;
  English *Messrs*, Italian *P.S.* (pubblica sicurezza), Portuguese *EUA* and *URSS* had no source that could be
  read that day and stand as written.
- **The tour** (`docs/LEXICON_TOUR.md`, 54 entries, 147 features) shows the kind on *USA*: `tour.py` takes
  headwords made of letters only, so its abbreviation has no points. `lexeme.grammar.read` is among the tested
  fields, and the backend's run through the dictionary, the web and the mobile app passes with it (147 tour
  features and 65 additional checks). The checks of *Kraft* moved with the new order (the noun before *kraft*), and
  two of *au-dessus de* follow what its file holds now.
- **The older entries.** Of the 20 written earlier as ordinary words, 14 with their capitals in the lemma, and
  *Mrs*, are kind `abbreviation` now, in their files, with `read` and `short_for`: English *TV*, *DNA*, *Nasa*,
  *PhD*, *DVD*, *RSVP*, *DIY*, *SMS*, *Mrs*; French *HLM*; Spanish *DVD*; Italian *DVD*, *GPS*, *Unesco*;
  Portuguese *SMS*. The table was mine, and GPT's blind reading gave the same reading for all 15. The others are
  words by now and stay so: *OK*, German *WLAN* (said *We-Lan*, neither letters nor a word), Italian *sms*,
  *tac*, *doc*, Portuguese *vip*, written in small letters.

## Abbreviations in the other six languages (25 December 2026)

The owner: "do abbreviations for the other six languages too". Russian, Ukrainian, Polish, Dutch, Swedish and
Turkish, made the way the first six were ("Prompt v4.26 and v4.27" above), under prompt v4.30.

- **The lists** (`headwords/abbr-<lang>.json`, 576 headwords: ru 101, uk 110, pl 98, nl 89, sv 87, tr 91): what
  Opus 5.6 and GPT Astra 6.3 each named without seeing the other, in Opus's way of writing it (Turkish *AŞ* in
  GPT's, which is the Turkish Language Association's). Opus stopped at 17 and 19 for Ukrainian at medium effort and
  gave 148 at high. Our books were not counted that day; they were on 26 December ("Abbreviations a reader asks for", below). Russian and Polish had no abbreviation in any form: their
  lists were cut from words alone. Left out: Dutch *t/m* and Swedish *c/o* (a slash cannot be a file's name;
  written the same day, see "Abbreviations with a slash" below) and Dutch *wc*, *dvd*, *sms*, which had entries. One Ukrainian refusal of the same name (*смт*) was taken out so that
  the entry is written.
- **Written**: 575 entries and one refusal (*гг.*, the plural of *г.*, which lists it as a form), 654 lexemes of
  kind abbreviation (ru 120, uk 130, pl 111, nl 102, sv 96, tr 95): 340 read as the full words, 239 by their
  letters, 75 as a word. All pass `note_pass.healthy`. Polish *lok.* came out as the noun *lok* and was written
  again, rightly. No ordinary word of the same letters had to be taken out: v4.29's sentence held. Four
  lexemes are words beside an abbreviation or instead of one, as the writer judged (*id* the fish and *id* the
  diligence under Swedish *id*, Swedish *hiv*, Dutch *havo*).
- **Read a second time** by GPT, blind: the reading the same for 641 of 654, the full expression for 632 (the
  other 22 one thing said two ways, as before). Of the 12 other readings four were settled by a dictionary and
  changed in their files: Russian *ОРВИ* by its letters (ru.wiktionary [oɛrˈvʲi]), Ukrainian *АЕС* as a word
  (en.wiktionary [ɐˈɛs]), Polish *PS* by its letters (pl.wiktionary), Dutch *hiv* as a word (nl.wiktionary: /hɪf/
  first). Russian *ООН* stands (a word, as ru.wiktionary has it). Eight had no pronunciation in a source that
  could be read that day and stand as written, each with the other reading in its note where the writer gave
  one: Russian *АО* (автономный округ), Ukrainian *США*, *ЗМІ*, *смт*, *ТБ*, Turkish *TV*, *AİHM*, Polish *sp. z
  o.o.* (GPT not sure).
- **The older Dutch entries** *wc*, *dvd*, *sms* (in `review-family-20261223`) are kind `abbreviation` now, read
  by their letters, with `short_for`; GPT's blind reading gave the same for all three.
- **A tap in a book.** *и т. д.*, *и др.*, *в т. ч.*, *до н. э.*, *та ін.*, *і т. д.* begin with a word that has
  no point, so the readers' wider abbreviation (*т. д.*) was not the entry's name. Both readers now offer the
  writings a tapped word may be part of, the widest first, and open the first the dictionary knows (web
  dcf9b11b, mobile 4c85170).
- **One part, and also a word** (*в.* век and the preposition *в*, Polish *w.*, English *No.*, German *Art.*;
  some forty across the twelve languages). The reader sent the word without its point, so the word opened alone,
  and with the point *She said no.* would have opened *No.* The owner's answer: show both on one card. See the
  next section.

## Abbreviations with a slash, and a word with a point after it (25 December 2026)

The owner, on the two things left open above: "a slash cannot be a file name - we can work around that", and for
an abbreviation that is also a word, "maybe just show both on the card? word and abbrev".

- **A slash in a headword.** The file is named with the slash written `%2F` (`N%2FA.json`, `c%2Fo.json`) and the
  entry inside says its headword as it is written, which is the one the dictionary shows and finds
  (`entry_file.py`: `stem`, `headword`). Ingest keys an entry by its file and reads the headword from the entry,
  so no rule of it changed for this and the three writers and the status page are the only callers. Nothing that
  makes an entry imports `entry_file.py`, so changing it derives nothing again.
- **One rule did change.** The rule that turns a choice of words into one phrase each (*decision on/about sth*)
  read the slash of the word itself the same way: *write N/A* became *write N* and *write A*, and the twelve
  phrases it made of *б/у* kept the entry out. A lexeme's lemma and its spellings are no choice of words now
  (`ingest_v4.split_frames`). The server's pass that was running held the old rule in memory and split the
  phrases of the first entries it met in their files; those were put back from the writer's answers.
- **Found by its letters** since 26 December (service `aa85786`): the slash is set aside with the points and
  the spaces, so *tm* finds *t/m* and *na* finds *N/A*, only where no entry is named by those letters themselves.
- **Written**: fourteen, in eight lists: English *N/A*, *c/o*; Spanish *c/*, *s/n*; Dutch *t/m*, *p/a*; Swedish
  *c/o*; Russian *б/у*, *ж/д*, *а/я*; Ukrainian *в/ч*, *а/с*; Italian *c/c*; Portuguese *s/n*. The six both
  models had named, and eight one of them had, each a real abbreviation of everyday text. Fifteen lexemes, all
  of kind abbreviation, all pass `note_pass.healthy`. GPT's blind reading gave the same full expression for all
  fifteen and the same reading for fourteen; the adjective *ж/д* it would name by its letters, and both
  Wiktionaries call *ж/д* a written shortening and give no way of saying it, so it stands as read in full.
- **A tap in a book.** Both readers offer two more writings of a tapped word, after the wider ones: the letters
  on both sides of a slash, or before one (*c/o*, *б/у*, *c/ Mayor*), and a word of up to five letters with the
  point after it (*No.*, *Art.*, *в.*).
- **The word and the abbreviation together.** For a text that is one word and a point, where the word alone
  names an entry and an abbreviation is written exactly so, the dictionary service answers with the word's
  lexemes first and the abbreviation after them (service d6cd1b8). An abbreviation in small letters also stands
  for a text with a capital first (*fig.* for "Fig. 3"); one with a capital is not meant by small letters, so
  *no.* before a full stop is the word alone, and so is any word that merely ends a sentence (*Hause.*). Where
  the word alone names nothing (*Dr.*, *etc.*, *usw.*) nothing changed.
- **Not done.** A sentence that ends in a word written exactly like an abbreviation (*Я дал это им.* and *им.*
  for имени) shows both; that is the price of not guessing.

## Abbreviations a reader asks for (26 December 2026)

The owner: "make unlisted abbreviations written on demand too". Until now a member could ask for a word no list
holds, and an abbreviation no list holds answered "an abbreviation or a misspelling" with nothing to press.

- **Who may ask, and for what** is the dictionary service's (`LexiconLookupService.anAbbreviationToWrite`,
  service `1b25010`; the table is in the backend's `docs/LEXICON.md`, "What is said when nothing is found"). In
  short: a text with its points or around a slash can be asked for as it is written; a few letters the index
  has with a point after them are asked for under that spelling; a few letters the index calls a shortening
  keep the name "an abbreviation or a misspelling" and can be asked for, since the reader sees the sentence and
  the index cannot tell which of the two it is (up to six letters, so *recieve* is not offered). In the twelve languages the writers write (the second six since service `b16cbd1`, the same day), and only by
  a Premium or Unlimited member's button, as for any word no list holds.
- **Three things stopped such a word here**, all in `answer_wanted.py`:
  - a word with a slash was refused as "not a word an entry file can be named after". Its file is named as the
    writers name it (`entry_file.stem`, *km%2Fh.json*), and the mender's and the reviews' records are read by
    that name;
  - the writers' gate stops a spelling Wiktionary has only as an abbreviation or a misspelling. `row()` marks
    such a word `shortening`, and `claude_code_writer.write_one` writes a marked row past the gate. Nothing else
    passes: a list's rows carry no such mark. The writer is the judge, and it refuses a misspelling (*recieve*:
    "misspelling of receive");
  - asked for an abbreviation without its point, the writer refuses with the way it is written (*attn*:
    "abbreviation, written attn."). `written_as` reads that spelling out of the refusal, only when it has the
    same letters as the word asked for, and `answer` writes and publishes the entry under it. The request for
    the spelling refused is closed as refused; the reader's waiting sheet is told the entry is there, because
    the service finds an abbreviation by its letters.
- **Tried** on a scratch folder before the release, six words, about $2.20: *thx* (interjection, read in full
  as *thanks*), *km/h* (in *km%2Fh.json*), *bzgl.*, *recieve* (refused), *attn* (written as *attn.*), *vllt*
  (written as *vllt.*).
- **The second six languages** (the owner, the same day: "we can do it yeah"). A member may ask for an entry in
  Russian, Ukrainian, Polish, Dutch, Swedish and Turkish too, a word or an abbreviation. `answer_wanted.py`
  already wrote any of `TARGET_LANGUAGES`; the limit was the service's `WRITER_LANGUAGES`. The program keeps each
  language's tables once a word of it came (530 MB with English alone, some 350 MB a language), so its
  service's memory cap went from 2.5 GB to 6 GB (infra `1e677d0`).
- **Our books, for the second six.** A read-only count of production's published books (no model): Ukrainian 25
  books, Dutch 2, Swedish 4, Russian, Polish and Turkish none. They add four abbreviations the lists lacked:
  Ukrainian *год.* and *хв.*, Dutch *d.i.* and *N°* (studio `e1f147d`). Written, about $0.83; all four pass
  `note_pass.healthy`, and GPT's blind reading gave the same full expression and the same reading for each.
- **Not done.** A listed spelling without its point
  (*bzgl* is on the German general list) is still written under the list's spelling. An abbreviation of several
  parts that no entry holds, tapped in a book, sends only the part tapped.

## Prompt v4.28: Swedish and Turkish (25 December 2026)

The owner was about to have Swedish and Turkish written, and neither language was in any table of the writer: no
name, no variety, no rule for forms, no list of sounds. A writer started for `sv` would have stopped on a missing key.
v4.28 adds both, as target languages (`TARGET_LANGUAGES`, the Entries page's `LANGUAGES`).

What the schema gained, because these two languages need it and no key could say it:

- `VerbForm=Sup`, the Swedish supine (*talat*, *skrivit*), which is not the past participle (*talad*, *skriven*).
- `object_case` takes `Abl`, `Ins` and `Loc` beside `Acc`, `Dat`, `Gen`, and holds for Turkish as for German: *korkmak*
  Abl, *başlamak* Dat, *evlenmek* Ins (what stands with *ile*), *ısrar etmek* Loc; a postposition states the case
  before it the same way (*sonra* Abl, *göre* Dat).
- Four relations for a verb made from a verb by a voice suffix, where the dictionaries head it on its own:
  `causative_of` (*yaptırmak* of *yapmak*), `passive_of`, `reciprocal_of` (*görüşmek* of *görmek*, Swedish *träffas*
  of *träffa*), `reflexive_of` (*giyinmek* of *giymek*).
- `accent` on a pronunciation, until now the Japanese pitch number, is also the Swedish word accent, 1 or 2
  (*anden* the duck, *anden* the spirit). The transcription does not show it.

Nothing else was added. The Turkish aorist is `Tense=Pres` with `Aspect=Hab` and the present in *-iyor* is
`Tense=Pres` with `Aspect=Prog`, as Universal Dependencies writes them; a Swedish en word is gender `Com` and an ett
word `Neut`; the Swedish conjugations are 1, 2, 3 and strong, which the key already had.

What a writer is told (the tables of `prompting.py`, keys `sv` and `tr`):

- **Swedish.** Nouns list the definite singular, the indefinite plural and the definite plural (*bil*: *bilen*,
  *bilar*, *bilarna*), since the plural cannot be guessed and no declension number is given. Verbs list the present,
  the preterite, the supine and the imperative, and the past participle where there is one. Adjectives list the ett
  form and the form in *-a*, which is entered twice, as the plural and as the definite form. A verb with a stressed
  particle (*tycka om*) is an entry of its own; a verb in *-s* with a meaning of its own (*hoppas*, *träffas*) is a
  lemma, the passive in *-s* that every verb makes is not. Open places of a frame are *ngn* and *ngt*.
  Pre-1906 spellings (*hvad*, *af*) are pre-reform; *mejl* and *mail* are two spellings.
- **Turkish.** No gender, no article. A noun lists its accusative only where the stem changes or the ending breaks
  vowel harmony (*kitap*: *kitabı*; *burun*: *burnu*; *hak*: *hakkı*; *saat*: *saati*; *zaman*: *zamanı* with its
  long vowel), and where a one-syllable noun in p, ç, t, k keeps its consonant (*top*: *topu*). A verb always lists
  its aorist third person singular (*gelir*, *yapar*: the infinitive does not give the vowel) and the *-iyor* form
  where the stem changes (*gidiyor*, *diyor*). Every other form follows by rule and is not listed. A verb with
  *etmek* or *olmak* written in two words (*teşekkür etmek*) is a multiword entry. Open places of a frame are *biri*
  and *bir şey* in the case the word governs. A definition may have 3 words and an example 4, because Turkish says
  in one word what many languages say in three (`check_v4.DEFINITION_WORDS`, `EXAMPLE_WORDS`). The circumflex is
  written where the Türk Dil Kurumu writes it (*kâr*, *hâlâ*), with the plain spelling listed unless it is another
  word.
- Both have a closed list of IPA symbols (`inventories/sv-SE.json`, `tr-TR.json`), which Dutch and Polish still lack.

The trial: 24 Swedish and 30 Turkish words chosen to press each rule were written with Opus at high effort
($5.53 at list price), every one valid, and read blind by GPT 6.3 Astra, which was told the transcription
conventions and nothing of the rules. It found no fault in a form, a feature, a governed case or a relation that
came from a rule; what it found were single facts (a second gender of *mejl*, a retroflex left out of *störst*) and
definitions it would word differently. Three rules were tightened after it: the features of a Swedish verb form are
named one by one, the adjective's *-a* form is entered twice, and a Turkish entry does not use `respelling` or give
`object_case` for where a verb of motion goes.

Not done: neither language has reviewed example entries (`GOLD_SINCE`), so their prompts show the one English
example, as Polish, Dutch and Ukrainian still do.

### Adding a language: what has to exist

**The checklist is a program, not this page.** `lexicon/language_ready.py <lang>` prints every part a dictionary
language can have and what the language still lacks, and `lexicon/language_ready.py` alone prints what each written
language owes. The lexicon names languages one by one in some sixty tables of twenty files; this page listed
seven steps and was forgotten twice (the frame marks of Polish and Dutch, then the check against sources for five
languages, which crashed on Dutch until 26 December 2026). Now a test (`tests/test_language_ready.py`) fails when
a table that names languages is not in `language_ready.PARTS` with what it is for, and when a written language
lacks a part a writer or a publication stops without. Each part has a stage:

| stage | means | examples |
|---|---|---|
| MUST | a writer or a publication stops without it | `LANG_NAME`, `VARIETIES`, `FORMS_V4`, `ingest_v4.SLOTS`, the symbol list, the variety tag in the service and the backend |
| FIRST | owed before the first long run: it makes the entries right from the start | `ORTHOGRAPHY_V4`, `LANGUAGE_NOTES_V4`, the facts table |
| AFTER | owed once a few hundred entries are written, because it is read off them | the five example entries, the language's line in `witness.py`, a second source |
| DECIDE | filled only where the language needs it; none is no fault | `STRESS_V4`, `POSITIONAL_V4`, `DEFINITION_WORDS`, the voices |

The order of the work, each step ending when the command no longer lists its parts:

1. **Decide the varieties and their tags** (`sv-SE`; `nl-NL` and `nl-BE`). The tag goes into `LanguageVariety` of
   the dictionary service first (released before anything is published), then the backend's (with its
   `tts-voices.json`), then `repair_v4.BACKEND_VARIETIES`.
2. **The index and the sources.** `lemma_index.KAIKKI`, then `lemma_index.py --langs <lang>` builds
   `wiktionary/<lang>.tsv` (the real words a writer's gate needs) and `<lang>.facts.tsv` (gender, plural, sounds).
   Look for an official or scholarly source of the language beside Wiktionary now, not after the run: a word
   list of the language's academy, a pronouncing dictionary, the language's own Wiktionary on kaikki.org
   (`open_sources.OWN`), and where kaikki.org has none, the other editions' entries for the language
   (`open_sources.ABROAD`: count what each has, and read its disagreements before trusting a fact of it). Dutch has the Taalunie's list; Wiktionary alone was wrong in about half of the stress
   disagreements read on 26 December. A source that can only be asked word by word goes into
   `open_sources.BY_WORD`, and the automatic second look then asks it before any model; a language whose
   standards stress words differently goes into `settle_v4.PLACE_DECIDES_STRESS`.
3. **The MUST parts of the prompt** (`prompting.py`) and of the checks (`check_v4.ARTICLES`,
   `ingest_v4.OPEN_PLACES` and `SLOTS`), and the symbol list `inventories/<variety>.json`.
4. **A trial of thirty to fifty words** in a scratch `LEXICON_OUT`, read blind by a model of another maker (about
   $5 at list price). It shows what the language needs of the FIRST and DECIDE parts: write those
   (`ORTHOGRAPHY_V4`, `LANGUAGE_NOTES_V4`, the forms, and a schema key where a fact would otherwise sit in a
   note). A fact a program reads gets a key, never a note.
5. **The five example entries** (`gold/<lang>.json`, `GOLD_SINCE`), made from the trial's entries and reviewed.
   A new prompt version, its hashes pinned in `tests/test_gold.py`.
6. **The word list** (`core_list.py --langs <lang> --healthy`, `core_list.ONE_LETTER`), the Studio page's
   `lexicon_writers.LANGUAGES`, and on the server `lexicon_languages` in the infra playbook (pushing it runs the
   full workspace setup, which is the intended way).
7. **`language_ready.py <lang>` shows no MUST and no FIRST.** Then `TARGET_LANGUAGES`, and the first run.
8. **After the first few hundred entries**: `witness.py --langs <lang>` and the language's lines in its tables,
   read off the disagreements (a pair of symbols that is the whole difference in dozens of right words is
   notation, not a fault); `check_v4` for symbols outside the list (`ingest_v4.LISTED_SOUNDS`); a second look at
   what the sources contradict (`settle_v4.py`). The clients' labels, if the language brought a value they have
   no word for (`entry-shape.ts` on web and mobile).

A session asked to add a language is given the same steps by the skill `.claude/skills/add-lexicon-language`.

## Prompt v4.29: Polish, Dutch and Ukrainian get rules of their own (25 December 2026)

Polish and Dutch had been written since 23 December from one line of rules each (35,800 and 34,700 lexemes):
no spelling rule, no notes on the language, no closed list of sound symbols, and no list of the marks their
frames use for an open place (that last one was mended in `ingest_v4.SLOTS` the same day). Ukrainian had rules
but named no conjugation. v4.29 gives the three what the first six languages have.

- **Per language** (`prompting.py`, under `(lang, "v4.29")`): `ORTHOGRAPHY_V4` (Polish: the reform in force
  since 1 January 2026; Dutch: the Woordenlijst), `FORMS_V4` (Polish: the genitive singular always, the plural
  for men, the present 1sg, 2sg and 3pl; Dutch: the plural, the diminutive, the past and the participle of every
  verb; Ukrainian: the vocative of a noun for a person), `LANGUAGE_NOTES_V4` (Polish: animacy of a masculine
  noun, the four conjugations, verbs with się, impersonal verbs; Dutch: de and het, diminutives that are words of
  their own, strong, weak and mixed verbs, hebben and zijn, separable verbs, zich, Belgium and the Netherlands;
  Ukrainian: the four declensions, the two conjugations, verbs in -ся), `FRAME_PLACES_V4` (the marks
  `ingest_v4.SLOTS` reads: ktoś, kogoś, komuś, kimś, coś, czegoś, czemuś, czymś, gdzieś, dokądś, skądś, "coś
  zrobić"; iemand, iets, iemands, zich, ergens, "iets te doen").
- **Sound symbols**: `inventories/pl-PL.json`, `nl-NL.json`, `nl-BE.json`, written from what the 105,000
  transcriptions of the two languages use. `prompting.LISTED_SINCE` says from which version a language that had
  a pronunciation section of its own (`PRONUNCIATION_V4`) is shown the list instead; `check_v4` now checks both
  languages against it. A list's `also` holds what the audit accepts although the prompt does not offer it.
- **Six fields**, each replacing a kind of note:

| field | where | says | the notes it replaces |
|---|---|---|---|
| `animacy: Hum` | grammar, and the feature Animacy | a Polish masculine noun for a man | "rzeczownik męskoosobowy" |
| `Style` (Coll, Form, Arch, Vrnc, Nstd) | a form's features | the form belongs to another register than the word | "разг.", "pot.", "przest.", "spreektaal" on a form: Russian about 150, Polish 100, Dutch 30 |
| `Degree=Dim` | a form's features | the diminutive of a Dutch noun | until now only a relation between two entries (1,030) |
| `after_number: Sing` | grammar | a noun of measure that stays singular after a number | Dutch about 25 |
| `aspect_also` (Imp, Perf) | grammar | the aspect a verb is sometimes also used in | Russian 50, Ukrainian 20, Polish 10 |
| `be_with: Direction` | grammar | a verb of movement that takes "be" when where it goes is said | Dutch about 70 |

  and `conjugation` may be `4` (Polish -em, -esz). The dictionary service has them since its `58e95b1`.
- **The sentence on abbreviations** asked for by the abbreviations work: a headword in capitals that is an
  abbreviation gets the abbreviation's lexemes only ("us" is not written under "US").

### What was done to the entries already written

Rules of `ingest_v4.settle_lexeme`, so `in_place.py` writes them into the files and ingest does the same for an
entry written later; a second run changes nothing.

- **Symbols outside the list** (`LISTED_SOUNDS`, `listed_sounds`): a letter of another alphabet, a narrower
  symbol than the dictionary writes, a mark it leaves out: Polish ɘ is ɨ, Dutch χ is x and h is ɦ, a Dutch
  diphthong has no mark under it, a bare a, e, o or ø of Dutch is the long vowel (the short ones are ɑ ɛ ɔ ʏ),
  Belgium's β̞ and w are ʋ where the Netherlands' transcription is otherwise the same, Ukrainian o is ɔ. A blind
  second reading (GPT Astra 6.3) questioned nine of the rewrites; each of those waits for the spelling of the
  word to show it (Dutch c is tj only in a word written with tj or dj, Ukrainian u̯ is ʋ only in a word written
  with в) or was dropped and its symbol accepted as it stands. Measured on the written entries: Polish 185
  transcriptions in 100 files, Dutch 4,946 in 2,472, Ukrainian 125 in 125; after it one transcription of the
  three languages is outside its list (Dutch "hoornvlies").
- **The conjugation of a Ukrainian or Polish verb** (`conjugation_by_forms`), read off the forms the entry
  lists as school grammar reads it: Ukrainian by the 3pl, Polish by the 1sg and 2sg. Where a Ukrainian entry
  already named one, the rule gives the same in 665 of 665; it fills about 3,270 Ukrainian and 4,560 Polish
  verbs. The numbering of the Polish four was confirmed by the same blind reading.

### Prompt v4.30: the three languages are shown their example entries (25 December 2026)

Five reviewed entries each for Polish (ustawa, szukać, główny, normalnie, starać się), Dutch (antwoord, reageren,
voormalig, zus, opbellen) and Ukrainian (нога, виграти, верховний, ані, крізь), made as "Prompt v4.3 and the
example entries" says (twenty candidates, GPT Astra 6.3 as the reviewer: Polish 12 corrected and 8 refused, Dutch
2 passed, 13 corrected, 7 refused, Ukrainian 10 corrected, 9 refused). They were reviewed against the rules of
v4.28, so what v4.29 asks beyond those is ours and stands in `gold/own/`: the present, past and imperative of the
two Polish verbs with their conjugation, the diminutive of the two Dutch nouns, the past and participle of
reageren (each form confirmed by a blind second reading), and Belgium's /ˈɑntwoːrt/ written /ˈɑntʋoːrt/ by the
rule above. `GOLD_SINCE` has the three from v4.30; the template is v4.29's and the other nine prompts are
unchanged. Swedish and Turkish have none yet: there are no written entries to pick candidates from.

- **A Polish noun for men** (`animacy_by_forms`): a masculine noun whose listed accusative plural is its genitive
  plural (lekarzy, studentów) is `Hum`; no other noun of the language has that. All but 66 of the 8,639
  masculine nouns already named an animacy (the 10,400 Polish nouns without one are feminine and neuter, which
  have none to name); the rule turns 2,400 of the 3,134 that said `Anim` into `Hum` and leaves the animals
  (526 show an animal's plural) and the nouns that list no accusative plural.

Not done yet, needing a pass of its own: the model pass that reads the six new fields out of the notes of the
four languages.

### The diminutive of the Dutch nouns already written (25 December 2026)

`diminutive_pass.py` gives the Dutch nouns written before v4.29 the form that prompt asks a writer for: the
diminutive among the forms, with `Degree: Dim` (huisje of huis; bloempje and bloemetje of bloem). The source is
Wiktionary, whose Dutch nouns each name theirs: `diminutive_pass.py build` reads the extract `lemma_index.py`
reads and keeps `wiktionary/nl.diminutives.tsv` (44,956 nouns, 20,073 with a diminutive; one line for every
entry of a spelling, with its gender), and `diminutive_pass.py apply [--dry-run]` writes the form into the files.
It asks nothing of a model and a second run changes nothing. It is a pass over the files, not a rule of ingest:
an entry written from v4.29 on has the form from its writer.

Only a diminutive in -je that Wiktionary gives without a label is taken (not manneke, not a form it marks as
regional, informal or rare); where it names two, both are written in its order and without a frequency. Of the
20,901 nouns, **11,284 were given one** (93 of them two), in 11,248 files. The others were left:

| nouns | why |
| ---: | --- |
| 3,741 | Wiktionary names no diminutive for the noun |
| 3,269 | the entry calls it a substance in every sense (`countability: Mass`, not softened by `mainly`); Wiktionary names a diminutive for many of these (vitaliteitje, beenmergje) and it is not a form of the word the entry describes |
| 1,075 | it is a diminutive itself (a `diminutive_of` relation, or Wiktionary says so) |
| 835 | Wiktionary has no noun of that spelling |
| 207 | a noun in -ing whose diminutive in Wiktionary is not the one its stress gives (below) |
| 148 | the entry has two nouns of the spelling with the same gender, so nothing says which one Wiktionary describes |
| 141 | Wiktionary has several nouns of the spelling and gender and they differ (bar: barretje for the café, none for the unit) |
| 105 | Wiktionary gives the noun the other gender (de for het) |
| 94 | it has no singular |
| 2 | the entry lists the spelling as another form already |

Two nouns of one spelling are told apart by de and het where they can be: pad is paadje as het pad, the path,
and padje as de pad, the toad.

**The blind check.** GPT Astra 6.3 was asked for the diminutive of 150 of the nouns without seeing Wiktionary's:
145 the same, 3 where one side names a second accepted form, 2 different, both nouns in -ing (berekening,
formulering). Wiktionary builds the diminutive of such a noun by a rule that does not know its stress, and the
ending depends on it: -kje directly after a stressed syllable (woninkje, verrassinkje), -etje after an
unstressed one (wandelingetje, berekeningetje). So a noun in -ing gets its diminutive only where Wiktionary's
form is the one the entry's own transcriptions give (`by_stress`), and a syllable counts as unstressed only
where its vowel is /ə/: a full vowel without a mark may carry a second stress the transcription leaves out
(uitbreiding and verantwoording, which a first, looser reading got wrong). Two more samples of 150 after that:
of the nouns in -ing that are still written, 148 of 148 as GPT gives them; of the other nouns, 144 the same and
6 with a second accepted form on one side, none different.

**Which of them are in use.** The same reading called the diminutive of about one noun in five formable but
hardly ever used (machtje, lentetje, farmacoloogje). Wiktionary lists those like the rest, and nothing free tells
them apart. Since schema v4.31 a form can say so (`frequency: "rarely"`: can be made by rule, hardly ever met,
also where it is the only form for its place), and the pass has the steps that find them: `rarity collect` puts
every listed diminutive that states no frequency into batches of 150 (shuffled once, so each batch is a mix),
`rarity ask first|second|third` gives the batches to a reader, who sees the noun, its article, its first
definition and the form and calls it usual, rare or wrong, and `rarity apply` writes "rarely" where the first
and the second both say rare. The answers are kept in `~/.cache/almonium-diminutive-rarity`
(`LEXICON_DIMINUTIVE_PASS_DIR`).

Read on 25 December 2026: 11,387 forms (every diminutive of the Dutch entries but those of wc, dvd and sms,
which were being rewritten as abbreviations), by Opus and by Sonnet, both at medium effort on the Claude plan
($14.19 and $8.18 at list price), neither seeing the other.

| Opus / Sonnet | forms |
| --- | ---: |
| usual / usual | 7,409 |
| rare / rare | 2,523 |
| rare / usual | 1,077 |
| usual / rare | 284 |
| wrong / wrong | 49 |
| wrong / usual | 24 |
| wrong / rare | 9 |
| rare / wrong | 6 |
| usual / wrong | 6 |

**2,523 forms in 2,519 files say `rarely`.** The 1,361 the two split on say nothing, like the usual ones. A
second run changes nothing, and `in_place.py` leaves the files as they are.

The 49 that both call wrong were not touched and are listed with what each reader said
(`both-wrong.json` in the work folder). 25 are the second of two diminutives Wiktionary names, where the readers
take only the other for standard (wegje beside weggetje, brugje beside bruggetje, wieletje beside wieltje,
kindertje beside kindje, speeltje beside spelletje, staafje beside stafje). 24 are the noun's only diminutive
(senioortje, vorstendomtje, breteltje, fietspadje, tramhaltje and bushaltje, nazi'tje, albino'tje, the
compounds of meid given meisje). Each needs a look into the sources before it is changed or removed.

**The reader of another maker** (26 December 2026). The mark rested on two models of one family, so GPT
(gpt-6.3-astra, medium effort, on the Codex plan, told not to search) read the same 76 batches without seeing the
two answers: `rarity ask third --through codex`, ten minutes, about one point of the plan's week.

| GPT | the two say rare/rare | usual/usual | they differ | at least one says wrong |
| --- | ---: | ---: | ---: | ---: |
| usual | 242 | 6,961 | 595 | 41 |
| rare | 2,279 | 443 | 763 | 13 |
| wrong | 2 | 5 | 3 | 40 |

`rarity settle` took `rarely` off the 242 forms GPT calls usual (waffeltje, toastje, bezoekertje, spoorweggetje,
honderdje): **2,281 forms say `rarely`, each called rare by three readers of two makers.** What GPT calls rare or
wrong and the two did not (1,242 forms, 443 of them usual to both) is listed in `third-differs.json` and changes
nothing: one reader is not enough to mark a form.

**The forms called wrong, held against the official word list.** 62 forms are called wrong by two of the three
readers or by all three. The readers are not a source for this: the Taalunie's word list (woordenlijst.org),
which names a noun's diminutives, has 19 of the 62, among them forms all three call wrong (wieletje, wegje,
brugje, staafje, fietspadje, railsje, imampje, tiramisu'tje, rho'tje, mascotje). `rarity official` asks the list
once for each noun (kept in `official.json`) and takes a form off only where the list names diminutives of the
noun and the form is not one of them; when the noun then lists none of the list's, they take its place. Every
form looked at is in `wrong-checked.json` with what the list has.

| the word list | forms |
| --- | ---: |
| has the form: left | 19 |
| names no diminutive of the noun: left | 26 |
| has no such noun: left | 1 |
| names other diminutives | 16 |

Of the 16, seven were gone from the entries already. **Nine forms in nine files were taken off**: achterwieletje,
voorwieletje, cystje, vrouwetje, handvaatje and aardappelslaatje, whose nouns keep the list's form, and
affairtje, dienstmeisje and boerenmeisje, replaced by affairetje, dienstmeidje and boerenmeidje. A second run
changes nothing, `in_place.py` leaves the files as they are, and the pass is not a script ingest reads, so no
entry is derived again but the nine. The 26 the list is silent on (senioortje, tramhaltje, nazi'tje, droontje,
levensgenieterje) stay as Wiktionary gives them: no source we can ask says otherwise.

The list has since checked every Dutch diminutive, not only the 62 (the owner's word, 26 December 2026):
`diminutive_pass.py rarity official --all` asks it about each noun that carries one, half a second apart, three
hours for the lot, and keeps what it was told in `~/.cache/almonium-diminutive-rarity/` so a second run asks
nothing again. Of 11,387 forms the list has 7,609 as written. For 3,693 it has the noun and names no diminutive,
and for 50 it does not have the noun; both stay, as above. For 35 it names other diminutives than ours: 16 of
those the entry said already, and 19 were taken off in 19 entries, with the official form put in where none
remained (wig: wigje, plafond: plafondje, vergrootglas: vergrootglaasje, anekdote: anekdotetje, meid: meidje,
pinguïn: pinguïnnetje, nomade: nomaadje). A second run changes nothing. Whether the Instituut voor de
Nederlandse Taal gives the list as a download was not looked at; the answers on disk made it unnecessary.

### The check against sources reaches Dutch, Polish and Ukrainian (26 December 2026)

`witness.py` holds four facts of an entry against what a source states (gender, plural, the stressed syllable,
the sounds), and `settle_v4.py` asks a model once about each entry a source contradicts and keeps a change only
where the source then agrees. Both had been made for the first seven languages. The five written since were
never given their lines in the tables of `witness.py`: it crashed on Dutch, and no timer runs it, so nobody
saw. It now runs for every written language (a language without rules of its own is compared as it is written;
`tests/test_language_ready.py` holds that), and `language_ready.py` lists the language's line there among what a
new language owes.

**First run, read only.** Words that differ from the English Wiktionary, the only source these languages had:

| | entries | gender | plural | stress | sounds | any |
|---|---:|---:|---:|---:|---:|---:|
| Dutch | 31,099 | 694 | 74 | 558 | 1,489 | 2,698 |
| Polish | 34,667 | 30 | 0 | 68 | 686 | 778 |
| Ukrainian | 23,509 | 21 | 0 | 470 | 349 | 821 |

The sounds are counted after the first notation rules (`FINER`, `SAME_SOUND`, `EITHER` for nl, pl, uk): before
them Polish agreed in 63% of its transcriptions and Ukrainian in 7%, nearly all of it one sound written with
two symbols (Polish ɨ and ɘ, Ukrainian's narrow [ɐ ɫ ʊ e]). What is left of the sounds is still partly notation
(Polish nasal vowels, Dutch d or t before a voiced stop), so the sounds were not acted on. Swedish and Turkish
have some 120 entries each, too few to read their habits from.

**A disagreement is a lead.** Of twenty stress disagreements read, about half were ours (Dutch aanbidder and
aangaande stressed on aan-, Ukrainian авто, вельми, видно) and half the source's or a second accepted way
(comateus, corrumperen, crucifix).

**The Taalunie's word list as a second source for Dutch.** The official list (woordenlijst.org) states a word's
gender, its plural and its stressed syllable. It has no file to load, so it was asked for the 1,313 Dutch words
Wiktionary contradicted us on, and no others (`open_sources.py --ask-taalunie`, answers kept, table
`wiktionary/nl.taalunie.facts.tsv`; its loose vowel notation is set apart, so it can confirm a sound and cannot
contradict one). With it the Dutch disagreements fell from 1,313 words to 329: gender 701 findings to 46 (most
were masculine against feminine, which the list gives as m/v, or Wiktionary's own mistake, as for
aankoopbedrag), plural 74 to 24, stress 558 words to 260. For 984 of the 1,313 words the official list has
what the entry has: with Wiktionary alone each of them was a question to pay for, and a chance of a wrong change.

**The second look**, about gender, plural and stress only (`settle_v4.py --facts gender,plural,stress`, which
then holds a change of stress to moving the stress and nothing else), Opus at medium effort on the Claude plan:

| | entries asked | list price | gender changed, kept | plural changed, kept | transcriptions changed, kept, disputed | entries corrected |
|---|---:|---:|---|---|---|---:|
| Dutch (two sources) | 329 | $7.34 | 34, 12 | 19, 5 | 490, 50, 52 | 268 |
| Polish | 98 | $1.88 | 2, 28 | - | 38, 33, 2 | 40 |
| Ukrainian | 491 | $10.07 | 1, 20 | - | 346, 134, 1 | 342 |

650 entries get a corrected fact for $19.30. A disputed change (the model moved the stress and changed a sound
with it, as in adellijk) is on file and applied nowhere. Polish and Ukrainian rest on one source and the model
together; a second source for them (their own Wiktionaries, where kaikki.org has the extract) is owed.

**How a decision reaches the entry.** The laptop asks; the host's ingest writes a verified decision into the
word's own file. The decisions folder (`out/review-settle`) had not been shared since the dictionary moved to
the host, so a decision made on the laptop changed nothing: `lexicon_data_sync.entry_dirs()` now carries it.

**What this laptop lacked.** `language_ready.py` showed no second-source table for any language here: the
tables of CMUdict, Britfone, OpenRussian and the six own-edition Wiktionaries were not rebuilt after the disk
was remade on 1 December. They were built again the same day (`open_sources.py --fetch`), and the host builds
its own; see the next section.

### The check against sources runs by itself (26 December 2026)

Until this day the check was started by hand, so a fact a dictionary contradicts was found when somebody
looked. It is now the second half of the host's ten-minute repair job (`host/repair-entries`, after the
mending): `settle_v4.py --auto`.

**What a run does.** For every written language it holds each entry's gender, plural and stressed syllable
against every table the host has, and puts an entry with a fact none of them has to a model once (Opus at
medium effort, through the studio's gateway like the writers' calls, purpose `lexicon_settle`). The rules are
the ones of the second look as it was: a change is kept only where the sources then agree, a kept change is
written into the word's own file by the next publish pass, a disputed one is on file and applied nowhere.
The sounds are not asked about: what is left of them after the notation rules is still partly notation.

**Only what changed.** A run keeps what it found (`out/settle-state/<lang>.json`: the entries with a lead,
and beside it the size and time of every written file). An entry is read again only when its own file
changed (`current`, `raw_of`); the whole language only when a script or a table did, or more than 3,000
files; and when no file of a language changed nothing of it is read, not even its tables. On the laptop a
first look at all twelve languages took 3 min 43 s and 1.7 GB at English, and the run after it 7 seconds and
100 MB. The first version read a language whole whenever it had a question waiting: on the host, where a
cold read of 190,000 small files takes minutes, the first run was still reading after twenty-five minutes,
and it would have done so every ten minutes for the three days the first questions take.

**A fact is asked about once.** What is paid for is a decision about one fact of one word: while the entry
has the value the decision was made about, it is not asked about again, however the rest of the entry or the
wording of the question changed (until this day the identity was the question's text, and a rewritten
definition bought the answer twice). It is asked about once more only when a dictionary that did not have
the word then has it now and contradicts it too. The 918 decisions of the morning answer every lead Dutch,
Polish and Ukrainian have: nothing of theirs is asked again.

**The limits, which the page states.** 1,500 questions a run and 6,000 a day, six side by side, none started
later than 35 minutes into a run (`SECOND_LOOKS`, `A_DAY`, `SIDE_BY_SIDE`, `MINUTES` in `host/repair-entries`;
the unit ends a run at one hour). They were twenty a run and 1,000 a day for the first three runs; the owner
had them lifted the same day so that the first 3,000 questions would not take three days. An ordinary day
brings some tens of questions, so the limits stand only against a fault that makes a question of every entry.
The gateway's own switches hold the calls like any others, and a run that is told so asks nothing more. A
question that got no answer three times is left alone and counted. The calls go to the plan account the
dashboard's order names first: on the first day every one was answered by `claude-almo`, 6.6 seconds a
question at the median.

**A source asked by the word.** The Taalunie's list has no file to load. `open_sources.BY_WORD` names it
for Dutch: a run asks it for the words of the open leads, 300 words a run at one a second, keeps the
answers in `wiktionary/sources/taalunie` and writes `nl.taalunie.facts.tsv` again. No question about a
word goes to a model before the list has answered for it: for three Dutch words in four its answer settled
the matter for nothing.

**The tables on the host.** The infra playbook builds them once (`open_sources.py --fetch`, 1.6 GB kept in
`data/wiktionary/sources`; 2 GB of memory at the Russian edition). The repair unit's memory limit is 3 GB.

**Two faults of the tables, found by reading the questions before any was paid for.**

- CMUdict gives a compound two main stresses (overactive `OW1 V ER0 AE1`) and does not say which is the
  word's. Written as one transcription with two, 9,764 words contradicted every entry that chose one. Each
  is now a way of saying the word, with the other as the secondary stress (`open_sources.cmudict`).
- The Russian Wiktionary marks a secondary stress with a grave (тѐхпаспорта́), which the plural kept, so the
  same plural differed (`open_sources.native`).

And one of the comparison: CMUdict is American throughout and was held against the British transcriptions
too. English stresses many words differently in its two standards (nearsighted, toupee), so a transcription
named for the other standard alone no longer makes a question (`settle_v4.PLACE_DECIDES_STRESS`). English
went from 1,364 entries to 1,136 and Russian from 367 to 227.

**What waits on the first day**, counted on the laptop with every table, nothing paid:

| | entries | with a fact no source has | waiting for a question |
|---|---:|---:|---:|
| English | 96,023 | 1,136 | 1,136 |
| German | 56,920 | 790 | 789 |
| French | 46,848 | 144 | 144 |
| Spanish | 43,506 | 285 | 285 |
| Italian | 39,429 | 230 | 230 |
| Portuguese | 30,229 | 204 | 204 |
| Russian | 40,815 | 227 | 227 |
| Ukrainian | 23,342 | 149 | 0 |
| Polish | 34,447 | 58 | 0 |
| Dutch | 31,001 | 64 | 0 |
| Swedish, Turkish | 238 | 3 | 3 |

About 3,000 questions, three days at the day's limit, some $63 at list price by what the morning's 918 cost
($0.021 each). With the English Wiktionary alone the same seven languages had 3,358: the own editions took
260 of French's 404 away for nothing. Of the English questions read, most are the entry against one odd
transcription of Wiktionary's (consolingly, misogynistic), which the model is expected to keep.

**Where it shows.** The run writes `out/settle-state/summary.json` (this machine's own, like its
`state.json`; the folder is not shared, the decisions in `out/review-settle` are). `lexicon_status.py` puts
it into the status file as `sources`, and the Studio's Entries section shows it under "Broken entries":
"Facts the sources contradict", with what waits by language, what was corrected and kept, the limits and
what was asked today, a held gateway in red, and the disputed changes by word, which are the ones a person
may want to read.

**Not done on the first day, done the same afternoon:** the next section.

### More sources, the stress of forms, and the lines of four languages (26 December 2026)

**The limits were lifted for the first questions.** 1,500 a run, 6,000 a day, six side by side, none started
later than 35 minutes into a run (`host/repair-entries`). The first run under them asked 946 English
questions in 27 minutes. The limits stay as they are afterwards: a day's new entries make a few dozen
questions, and no job keeps a share of the plan back.

That first run was also killed by its unit's one-hour limit: 973 English and 280 German answers were on
file, and it wrote neither its summary nor the day's count. It had asked for its 35 minutes and then went on
reading the other languages, each of them whole, because the host's checkout had moved under it and the
script took its own mark from the file again. Since then a run reads no other language once its time is up
(the language keeps the last run's numbers and the next run reads it), keeps its count after every language,
and takes its own mark once, when it starts (`settle_v4.SELF`). A change to `settle_v4.py`, to a script ingest
reads or to a table still has every language read whole once, half an hour on the host: put such changes in
one push. Of `settle_v4.py` itself only the functions that make a lead count for that now
(`settle_v4.LEADS_MADE_BY`): how an answer is asked for, verified or counted can change for nothing.

**A change of the stress alone was verified by the wrong rule, and 424 right answers were set aside.** A run
that asks about the stress and not the sounds held a change to moving nothing but the stress mark. A right
change seldom does that: a vowel is long, full or reduced by where the stress is (German
/ˌʊn.tɐ.ɔ.fi.ˈtsiːɐ/ to /ˈʊn.tɐ.ɔ.fi.ˌtsiːɐ/, where the comparison keeps the length mark under the main
stress only; English imino with /iː/ once it is stressed). After the first large runs the page showed 494
disputed changes where the hand runs had 68. The rule is now: the stress agrees with the sources, and they
contradict no more of the transcription's sounds than they did before the change (`settle_v4.verified`,
`quarrels`). The answers on file were paid for and stand: each run holds the disputed ones to the rule of
today once (`settle_v4.reverify`, also `--reverify` by hand, no question asked), and ingest then writes them
into the entries. Counted on the laptop before it ran: German 197 of 202 stand, English 143 of 150, Italian
40 of 43, Portuguese 25 of 29. What stays disputed is a change that also moved a sound away from every
source (allenthalben with an h).

**Of two answers about one fact, ingest took the one whose file sorts last.** A fact is asked about again when
one more dictionary comes to contradict it (`settle_v4.answers`), which the new tables did for Polish and
Ukrainian. Both answers are on file, and the file names end in the question's hash, so which one ingest read
last was chance: technikum, kept as /ˈtɛxɲikum/ against one source by the hand run and changed to
/tɛx.ˈɲi.kum/ against two the same morning, stayed as it was while the page counted it as being written.
`ingest_v4.settled` now orders the answers by the instructions' version, then by how many sources the fact
was held against, then by the hour of the answer. Counted on the answers of that day: 14 entries read
differently, 12 of them a correction that would never have been written (Polish audiobook, establishment,
kontinuum, technikum; eight Ukrainian). The script is one ingest reads, so the change costs the server one
full derive.

**Four entries were counted as waiting for ever.** Their question had been put in the very same words by a hand
run of 3 December, whose records do not say how many sources the fact was held against, so the fact looked
unanswered, and the run that came to ask found the record and asked nothing (einmal, airbag, zeta, из). The
count now takes such a record as the answer (`settle_v4.standing`); one that passed a finding over is counted
as "no answer" and not asked again.

**A corrected word left its own form behind.** A noun's forms may be transcribed too, and one of them is
spelt as the word itself (the nominative; in Polish technikum, every case of the singular). A change of the
word's transcription did not reach it, so the entry said /tɛx.ˈɲi.kum/ of the word and /ˈtɛxɲikum/ of its
nominative. Counted over the answers of that day: 119 such forms, 102 of them German (Abscheulichkeit,
Allgemeinheit), 15 English. `ingest_v4.apply_decisions` now gives a form spelt as the word the word's new
transcription where it had the old one, also in an entry corrected before. A form spelt otherwise has a
transcription of its own, which no decision speaks of: the plural technika stays as written.

**A form spelt otherwise is asked about (the same afternoon).** That last sentence left 331 forms in 215 entries
transcribed as their word had been before its correction: Allgemeinheit /al.ɡə.ˈmaɪn.haɪt/ with a plural
/ˈal.ɡə.maɪn.haɪ.tən/. What such a form would be with the word's new stress is worked out, not asked
(`settle_v4.carried`): the word's new sounds, syllables and marks as far as the form is the word, the form's own
ending from there; nothing where the form's marks stood elsewhere than the word's, where it parts from the word
before the word's last syllable, or where a syllable would be left without a vowel (Ukrainian пахва́, пахв).
Whether the form is said so is not a thing a program knows: German Direktor was corrected to /di.ˈʁɛk.toːɐ/ and
its plural /di.ʁɛk.ˈtoː.ʁən/ was right all along, and a Polish form of one more syllable moves its stress by
itself. So each such form is one finding of the second look (`follow_leads`, the fact "transcription of a form",
in `AUTO_FACTS`): the question shows the word as it was and is, the form as it is and as it would be, and the
answer is change or keep. A change puts in the worked-out transcription and nothing else, whatever value the
answer names; a form whose own stressed spelling puts the stress elsewhere is not asked about at all. The
finding is made from the decision on file once it is in the entry, so a word corrected tomorrow has its forms
asked about by the run after. Counted before it ran: 195 entries (German 156, Dutch 12, Portuguese 10, English 6,
Polish 6, Ukrainian 4, Italian 1). The questions of five languages were read first; that is how the syllable
without a vowel was found.

**A form with a stress of its own is written by a model and read by a second (the same evening).** `carried`
gives nothing for a form that is stressed by a rule of its own, and after the Polish sounds were corrected that
was most of what was left: alkaloid is /al.ka.ˈlɔ.it/ and its genitive alkaloidu still /alka.ˈlɔjdu/, where the
corrected sound makes a syllable and the stress moves with it. No source prints such a form, so (the owner's
yes, 26 December 2026) a model writes it, held by two things. Code says the sounds: every sound the correction
changed is changed in the form as far as the form is the word (`settle_v4.resounded`: alkalɔidu), not where the
form has parted from the word, and not a sound added or dropped just there (lazania gained a j that lazanii
had). The finding lists those sounds, and the answer is kept only if it is exactly them, with one primary
stress and one vowel to every syllable (`well_made`). Then a model of another family (`SECOND`, GPT through
the gateway) is given the word as corrected, the form and the sounds, not what the entry had and not the first
answer, and writes the form too (`second_reading`): the change stands only where both put the stress on the
same syllable of as many. Either may say the sounds are not the form's (a vowel long only under the stress:
German Inhibitor, Inhibitoren; the first model kept that one in the trial). What they do not agree on is on
file as disputed and applied nowhere. A form of two or more syllables that is stressed as the word was before
its stress was corrected, and has no stressed spelling of its own, is asked about the same way with its own
sounds (missverstehen, missverstand). It is the same fact, "transcription of a form", with `must` (the sounds)
in place of `proposal`, and the decision says `written` and what the second model wrote (`second`); ingest
applies it as it applies a carried one. Where the gateway holds the second model's calls nothing is written
down and the form waits (`SECOND_HELD`), while the entry's other questions are asked; a run with no gateway
asks about no such form. Counted before it ran: 114 forms in 44 entries (Polish 107, German 5, Dutch 2). The
first model's half was tried on 29 of them without writing a record: all 29 answers were well made. The rule
first doubled a sound in six forms (terroryście with three r); reading the questions found it.

**Polish and Dutch had no syllable dots (27 December 2026).** Reading those forms showed that the old ones had
a dot only before the stress mark (/alka.ˈlɔjdu/), and so had their words: both languages were first written
from a one-line rule that did not ask for the dots (`prompting.PRONUNCIATION_V4`, prompt v4.19), and the one
dot is ingest's (`ingest_v4.dotted`). Prompt v4.30 gave both the symbol list and its conventions, and entries
written since have the dots (0 of 89 without), but no pass went over the entries written before: 32,519 Polish
and 26,325 Dutch entries, 157,177 transcriptions, where every other language has under ten such entries.
`syllable_pass.py` is that pass. It collects each transcription once for each spelling (119,448), a model
returns it with the dots (Opus, low effort, 80 to a call, through the gateway), and code takes an answer only
if it is the transcription it was given with dots added and nothing else: the same signs in the same order,
every dot and stress mark where it was, no dot inside an affricate or before a length mark, and one vowel to
every syllable of every word (`accepts`). Where two vowel letters stand side by side the number of syllables is
a judgement, a diphthong to one reader and two syllables to another (6,864 of them, mostly Dutch): those go to
a second model that does not see the first answer (`check`), and the dots are written only where it counts as
many syllables in every word; where a consonant goes is the first model's to say. `apply` writes into the
entries' own files and leaves a file alone that a rule would then read otherwise or the dictionary's check
would keep out. A transcription is the same value to the second look whatever its dots (`settle_v4.answers`),
so nothing decided about a Polish or Dutch transcription is asked again. A transcription that is wrong in some
other way stays wrong here: this pass can add dots only.

What it did, the same night: the first round put the dots into 157,149 transcriptions in 58,833 files, with no
file left alone by a rule or the dictionary's check. It refused 14 answers (the model had changed a sound, or
dropped a length mark) and held 14 where the second model counted other syllables. A second round over those 28
(`collect` sets the first round aside and asks only about what still wants dots) wrote 24 more, the two models
now agreeing on every judgement. Three entries were left, four transcriptions: Dutch *beeldmateriaal*, where the
model kept lengthening a vowel (it was right: see v4.35 below), and the Polish phrases *sam z siebie* and *w takim
układzie*, whose stored transcriptions had a dot after the tie mark. All three were mended later that day. The first model's
calls cost $4.02 and the second's $0.63.

**The second look read copies that are published nowhere.** A word written under two of its spellings is
published under one (`ingest_v4.find_duplicates`: урожай is served as врожай, akasa as akasha), and ingest drops
the other copy. The second look read the entries without that, asked about the copies too, and their answers
had no lexeme to land on: four corrections stood as "being written" for good, and in an entry whose first
lexeme is such a copy every later lexeme was counted one place off from where `in_place.current` counts it. An
entry is now read as it is published (`settle_v4.copies_of`, kept with what a whole reading found in
`out/settle-state/<lang>.json`; `witness.py`'s survey does the same).

**The Swedish word accent has a source: Folkets lexikon.** KTH's Swedish-English dictionary (CC BY-SA 2.5, one
file of 14.6 MB, `open_sources.SOURCES`) carries Lexin's pronunciations, which put "²" before a word said with
the grave accent and nothing before one said with the acute. `open_sources.folkets` reads the one-word headwords
of two or more syllables into `wiktionary/sv.folkets.accent.tsv` (word, part of speech, accents: 12,460 lines).
Verbs are left out, because a verb is transcribed there in its present tense (komma as kommer, acute, where the
infinitive is grave), and the accent is held against a lexeme of the same part of speech only (regel has both:
the rule and the bolt). `witness.findings` holds a pronunciation's `accent` against it and against the mark an
edition of Wiktionary writes into a transcription (/²ɡamːal/; 1,264 Swedish words of the English edition have
one), as the fact "word accent"; an entry that gives none where a source gives one differs too, since the writer
leaves the accent out when not sure. The second look asks (`AUTO_FACTS`), the answer is 1 or 2, and ingest sets
it on the pronunciation it was asked of. As with every source, nothing is copied from it into an entry. It was
said that morning that no open source marks the accent; that was wrong, the search had not reached Lexin. Of
the 113 Swedish entries of that day 17 pronunciations could be compared and one differed (wc): most are
abbreviations. Not covered: the accent of verbs. A word said two ways has an accent to each, and a change of one
is verified by itself: wc, the first word asked about, had the accent of /ˈveː.seː/ set aside as disputed
because its other pronunciation was rightly kept (`settle_v4.verified`, rule 3; `reverify` holds the record to it).

A hand run of the second look on a laptop can go through the studio's gateway too: with `ALMONIUM_GATEWAY` set
to a command that picks the plan account (the translation fill's wrapper), `settle_v4.py` asks through it and
not through the command line's own login.

**A second source for Polish and Turkish: their own Wiktionaries.** kaikki.org has the extract of both
(`open_sources.OWN`). The Polish edition gives each word twice, in IPA and in the Slavists' alphabet; the
second is skipped. Polish: 84,126 words with a fact, Turkish 49,620.

**For Ukrainian and Swedish there is no edition to download, so the other editions are read**
(`open_sources.ABROAD`). The files already downloaded hold every language an edition describes. Counted before
choosing: Ukrainian nouns with a gender, 18,185 in the Polish edition, 6,401 in the French, 5,017 in the
Russian; Swedish, 11,407 in the Polish, 11,005 in the French, 1,946 in the German. Each is a table of its own
(`uk.frwiktionary.facts.tsv`) and counts as one more dictionary. Their transcriptions are set apart: they can
confirm one of ours and contradict none by its sounds. Other Ukrainian sources were looked at and left: the
large stress lists (lang-uk, goroh) come from the Institute's dictionary and carry no licence, VESUM is
non-commercial, Wikidata has 391 Ukrainian nouns.

**Read before any question was paid for, three faults of the new tables:**

- The Russian edition builds a Ukrainian plural by a template that knows no vowel change (вартісті for
  вартості, коханеці for коханці): 15 of the 20 read were wrong. Its plurals are not taken
  (`open_sources.NOT_TAKEN`); its genders and stressed forms are.
- The French and Russian editions print "-" and "?" where a word has no plural: 105 false disagreements.
- An edition's м’ясник is our м'ясник (`open_sources.APOSTROPHE`).

The French edition's plurals then contradicted three entries, among them our «вівтірки» for вівторки.

**A table with nothing new keeps its time, and lists no word it says nothing of.** The second look reads a
whole language again when one of its tables changed. Building the tables for one new language rewrote every
table (`open_sources.put` now leaves an identical one alone). And a noun an edition has without a gender made
a row with nothing in it, which still counted as a dictionary behind a disagreement.

**The lines of Polish, Swedish and Turkish in `witness.py`**, read off the disagreements as the others were:

| | sound disagreements before | after | what the lines say |
|---|---:|---:|---|
| Polish | 762 | 278 | ę and ą with a nasal glide or without; sz, ż, cz as the Polish edition writes them (ʃ, ʒ); its long consonant for our double one; its nasal vowel before n; ń before a soft consonant written n or ɲ |
| Turkish | 13 | 4 | narrow vowels (ɑ, ɛ, æ, ɔ, ɐ); k and g before a front vowel written c, ɟ or k, g |
| Swedish | 12 | 2 | the mark of the word accent (/²ɡamːal/) stands where the stress is and is no sound; a long consonant, which our list does not write; ä before r as æ or ɛ |

What is left of Polish is mostly ours to mend (alkaloid said in three syllables, cennik with a plain n). A
sound is still not asked about automatically; a hand run can (`settle_v4.py --langs pl --facts sounds`).

**Swedish gender and plural are now compared at all.** The common gender was never held against a source (a
Dutch de-word is masculine or feminine to its sources), and a plural with `Definite: Ind` was not read as the
plural. A common gender is now compared where the sources know it or state the neuter alone, and the
indefinite plural is the plural. The same rule found six Dutch de-words the sources call het-words (leeghoofd,
spleetoog). The English Wiktionary's table has no Swedish plural; the French and German editions have 10,000.
The word accent (`accent`: 1 or 2) has no open source worth holding it against: Wiktionary marks it on 1,190
of 38,917 Swedish words, and not always rightly.

**The stress of an inflected form is asked about, in Russian and Ukrainian.** Until now it was counted on the
Entries page ("stress Wiktionary does not know") and nothing acted on it. A form's stressed spelling
(`reading`) that no source prints for that spelling is a finding like a gender (`witness.FORM_STRESS`,
`witness.stressed_forms`), the automatic second look asks about it, and a change stands only if it moves
nothing but the mark, lands on a spelling a source prints, and the form's transcription, where it has one, is
stressed on the same syllable (`settle_v4.verified`); ingest then writes it into the entry's file
(`ingest_v4.apply_decisions`). A source that prints a form with two marks (исче́рпа́ешь) allows either. The
tables are read for the forms of the entries at hand only: the Russian ones hold three million spellings.
What it cannot see: a form stressed like another form that is spelt the same.

| | forms with a stressed spelling | no source prints it | entries | of them contradicted by two sources or more |
|---|---:|---:|---:|---:|
| Ukrainian | 62,213 | 1,762 | 813 | 294 forms |
| Russian | 110,997 | 461 | 223 | 420 forms |

Many are a whole paradigm that follows a stress of the headword the sources do not have (генеа́лог, не́истовствовать):
the question then shows each form, and the headword's own stress is its own finding.

**What all of this adds to the questions**, counted on the laptop with nothing paid: Ukrainian 820 entries,
Russian 360 (227 of them were waiting already), Polish 53 (a second dictionary now contradicts a fact one
alone did), Dutch 6, Swedish 2. About 1,000 new questions, some $21 at list price.

**One-letter words** of Polish, Ukrainian, Dutch, Swedish and Turkish are named (`core_list.ONE_LETTER`).

**Not done.** The transcriptions of forms are checked only for the syllable their stress is on. The Swedish
word accent is unchecked. Polish sounds wait for a hand run.

### What the notes of the Dutch, Polish, Russian and Ukrainian entries said of the new keys (25 December 2026)

The keys of v4.29 are for a writer of today. The entries written before said the same things in a note, and
since 25 December the notes are in the entry's own language. The two passes that read notes into fields were run
again over those four languages: `note_pass.py` for the grammar notes and `form_note_pass.py` for the notes on
forms, both as "The model pass over the notes" describes them (Claude Opus and GPT Astra 6.3 at medium effort,
neither seeing the other; only what both read the same is written; the guards have the last word). Work folder
`~/.cache/almonium-note-pass-4` (`notes`, `sample`, `forms`); it can be deleted.

**What the passes learned.** Both are told that a note is in the entry's language and how the hedges of the four
languages count (обычно, zwykle, meestal are "mainly"). New in `note_pass.py`:

- `aspect_also` (Imp, Perf): Polish, Russian and Ukrainian verbs, of the word only (a note of one meaning among
  several is refused), beside an `aspect` of Imp or Perf and never that aspect again; a verb that has it is not
  made `aspect: Both` by a later clause.
- `after_number: Sing`: a noun, of the word or of one sense. Said plainly or with "meestal"; the key has no
  level, and "usually" is the rule itself (the plural comes back when the units are counted one by one), so the
  clause goes. "vaak" and "soms" are not read.
- `be_with: Direction`: a Dutch verb whose `auxiliary` is both; a verb marked hebben whose note says zijn with a
  direction becomes both. The key is the word's. Where the note stands on one sense, it is written only if
  every sense that takes both verbs states it in the same run: another sense with "both" and another reason
  (an object, a change of state) would be read as a verb of movement too.
- `valency: Impers` is accepted, plainly only. "также безлично", "często bezosobowo" beside another valency are
  not read: one value cannot say "intransitive, and sometimes impersonal".
- `reflexive_meaning`: a clause that only says the pronoun makes the verb intransitive is Change where the
  sense is something that happens by itself, and NotSelf otherwise.
- The words a clause is collected by (`TRIGGERS`) have the four languages' words for these things.

New in `form_note_pass.py`: the feature `Style` (one value, only on a form that has none), Dutch among the
languages, and `Number=Count` for a Dutch noun. Where the form after a number is the noun's own singular
(ampère, twee ampère) the fact is the word's: `after_number: Sing` goes into the grammar, or into the senses
the form was listed for, and the form is taken out when its note said nothing else. A leftover that begins
with "than", "and", "or" in any of the languages, or is the note's first word alone, leaves the note whole.

**Which clauses.** Of the 4,992 clauses the rules leave in the grammar notes of the four languages, the 836
with a word a new key could say (Dutch 231, Russian 220, Polish 211, Ukrainian 174), then a sample of 400 of
the others, then the 3,756 that were left (Polish 1,319, Russian 1,072, Dutch 706, Ukrainian 659), so that
every clause of the four languages was read, as the six first languages' were. Of the notes on forms, every wording once: 1,245 wordings on 2,175 forms (Russian 530 on 946,
Polish 377 on 615, Dutch 276 on 516, Ukrainian 62 on 98).

| of the clauses | with a word a key could say (836) | sample of the others (400) | the rest (3,756) |
|---|---|---|---|
| both give no field | 424 | 280 | 2,505 |
| the same fields | 337 | 84 | 827 |
| only Claude gives a field | 27 | 12 | 164 |
| only GPT gives a field | 27 | 13 | 152 |
| different fields | 21 | 11 | 108 |

Of the form wordings, the two gave the same features and frequency for 1,201 and differed on 44.

**The clauses without such a word hold none of the new keys.** Not one of the 400 sampled, and not one of
the 3,756 after them, states a key of v4.29. What the two models agree on there is the older keys, and most of
it is what the grammar says already beside a clause that was left whole on 24 December. The sample alone
argued against sending the rest for the new keys; it was sent the same afternoon for the older ones (95
batches), so that no clause of the four languages is left unread.

**Written** (25 December, about 15:08 EET; `pytest lexicon/tests` passed first, and a second run of each
apply changes no file):

- Grammar notes: 261 clauses in 230 entry files, and 23 more from the sample. `be_with` 68 clauses on 63 Dutch verbs; `after_number` 27
  Dutch nouns; `aspect_also` 65 verbs (Russian 37, Ukrainian 16, Polish 12); `reflexive_meaning` 86 Polish
  and Ukrainian clauses, 57 of them a value the sense did not have (Change 36, NotSelf 21) and the others a
  clause taken out beside the value it repeated; `beside` 21, `said_of` 6, and 14 of other older keys. The 7
  clauses read as `valency: Impers` stood on senses that were Impers already and only lost the words.
- Notes on forms: 485 forms in 380 entry files. `Style` on 311 forms (Coll 220, Form 77, Arch 13, Vrnc 1;
  Russian 161, Polish 117, Dutch 24, and 9 in entries of the newer writers); how often the form is the one
  used on 148; `after_number: Sing` from the Dutch forms after a number, which with the
  27 from grammar notes makes 73 Dutch nouns or senses with the key. The other
  readings (`Case=Loc2`, `Case=Par`, `Variant=Short`, a Slavic `Number=Count`) were on the forms already.
- `in_place.py --langs ru,uk,pl,nl --dry-run` afterwards: nothing to move.
- The other 3,756 clauses (about 15:44 EET, after `pytest lexicon/tests` passed again): 252 clauses in 233
  entry files (Polish 119, Russian 48, Dutch 37, Ukrainian 29), all of them older keys: `reflexive_meaning`
  78 (24 a value the sense did not have: Change 10, Passive 7, NotSelf 3, Each 2, Self 2; the others a clause
  taken out beside its value), `beside` 76, `said_of` 36, `reflexive` 12, `sentence_place` 10, `also_as` 6,
  `address` 6, `gender_also` 5, `used_in` 5, `collective` 5, and 38 of fifteen smaller ones. For 490 more
  clauses both models gave what the grammar has already and the clause stays whole beside it, as it did.

  | as the files show it | Dutch | Polish | Russian | Ukrainian |
  |---|---|---|---|---|
  | `reflexive_meaning` | 0 | 64 | 5 | 5 |
  | `beside` | 29 | 31 | 9 | 7 |
  | `said_of` | 2 | 16 | 10 | 8 |
  | `sentence_place` | 2 | 1 | 5 | 2 |
  | other keys | 17 | 18 | 27 | 11 |

  (The split by language is counted from the files afterwards and finds 269 of the 277 fields.) A second dry
  run of the apply changed no file. `in_place.py` then took one field off a word (zullen: `beside`, which eight
  of its nine senses state themselves), and its dry run after that shows nothing to move. The apply would put
  that one back: the clause stays whole in the word's note.

**Left as notes**, by cause:

- The guards refused 31 agreed clauses of the first set: 15 Polish senses marked NotSelf by the pass of 24
  December that both models now read as Change (a value the grammar has is not replaced); 6 `aspect_also` and
  5 `aspect: Both` said of one sense of a verb with several ("в этом значении и совершенного, и
  несовершенного вида"), which the schema keeps on the word; 5 `be_with` of rijden, varen and galopperen,
  where another sense takes both verbs and gives no reason. And 14 of the sample, all older keys.
- Of the 3,756, the guards refused 142 agreed clauses: 54 `reflexive_meaning` (32 senses that have another
  value, mostly NotSelf where both now read Fixed or Change; 22 Polish nouns of action like kruszenie and
  docieranie, where the key is a verb's); 38 `gender_also` on a noun that has a second gender already; 23
  `object_case` on Polish, Russian and Ukrainian words ("łączy się z dopełniaczem"), a key the pass gives
  German only; 7 plurals, 6 `agreement`, 5 `valency`, and a few others. The two models disagreed on 424 clauses,
  215 of them with no field in common; 57 gave the fields both named and kept the clause whole.
- The two models disagreed on 75 clauses of the first set (40 with no field in common). Most: 23 Ukrainian
  and Russian words like зле, годі, не можна, "присудок безособового речення", which GPT reads as `position:
  Pred` and Claude leaves; 14 Dutch verbs of movement Claude reads and GPT does not; 10 Polish senses where
  one says Change and the other NotSelf.
- **Impersonal use has no key that fits.** 230 clauses in Russian, Ukrainian and Polish say a verb is "also",
  "often" or "usually" used without a subject, in a sense that is transitive or intransitive otherwise.
  `valency` holds one value and the clients have no "sometimes impersonal", and `used_in` Person 3 says "third
  person only", which is less. They stay notes until there is a key of its own (a flag with a level).
- On forms: 83 Polish numeral forms (czterdziestu, tyle) whose note is the masculine personal plural, which a
  numeral without `Number` cannot take, as on 24 December; notes that give an attitude (the Polish plural that
  is "bardziej pogardliwe"), a named region ("głównie w południowej Polsce"), a trade's speech, two registers
  at once, or the 2019 Ukrainian spelling; 105 forms where the feature is set and the note stays whole because
  the two models left different words (52) or the leftover is half a sentence (53: "dan het meervoud op -s").

**Cost.** Claude: 161 calls, $16.23 at list price as the CLI counts it (23 + 10 + 95 batches of clauses, 33 of
form notes); the plan's week went from 49% to 52% used while other sessions ran on it. GPT: the same 161
calls on the Pro account (`~/.codex`), whose week went from 56% to 63% used, other work included.

**The tour.** The five new fields are "tested" in `tests/discover/fields.json` since that evening, each by a
case in `tests/discover/additional.jsonl` on a written entry that has it (бульон, hectare, dollar, тестировать,
fietsen), which the cross-app tour reads from the dictionary's answer and in both clients ("In the tour",
below).

### The past tense and participle of the Dutch verbs already written (25 December 2026)

Before prompt v4.29 a Dutch entry listed the past tense and the past participle of a strong or irregular verb
only, so 2,534 of the 5,058 verbs listed no form at all, and 1,235 named no conjugation. Since v4.29 every verb
lists the two (werkte, gewerkt). `lexicon/verb_forms_pass.py` gives them to the verbs written before, in their
own files, from Wiktionary's conjugation tables (kaikki.org's Dutch extract; `build` keeps one line for every
conjugation of a verb in the ignored `wiktionary/nl.verbs.tsv`, `apply [--dry-run] [--show N]` writes). No
model writes anything.

What is written is what a new entry lists, with the features of the example entries: the past tense singular
(`Mood=Ind, Tense=Past, Number=Sing, VerbForm=Fin`), the past participle (`Tense=Past, VerbForm=Part`), and
the past tense plural only where its vowel is not the singular's (nam, namen; none of the verbs filled needed
it: they are weak). A separable verb is written as a main clause writes it (belde op, opgebeld). No
transcription, no note, no present form; a form the entry lists is never changed.

| | verbs |
| --- | ---: |
| given forms (4,888 forms: 2,425 verbs both, 38 the past tense beside the participle they listed) | 2,463 |
| listed both already | 2,475 |
| Wiktionary has no verb of that spelling (bergbeklimmen, fitnessen, netwerken) | 55 |
| Wiktionary has two conjugations that differ (werken: werkte, wrocht; klagen, scheppen) | 29 |
| a phrase (`kind: multiword`) | 26 |
| the entry has two verbs of the spelling that separate alike (handelen, posten, grinden) | 6 |
| Wiktionary's verb separates and the entry's does not (aanbelangen, doemdenken, liplezen) | 3 |
| Wiktionary conjugates it another way than the entry says (rieken) | 1 |

No file was left for a repair record, an unsettled rule or the dictionary's check. A second run changes
nothing, and a dry-run ingest of Dutch keeps no entry out.

**The blind check.** 150 of the verbs to be written, drawn at random, went to GPT Astra 6.3 with the verb and
its definition only; it was asked for the past tense and the participle. All 150 are the forms Wiktionary
gives (streamde, gestreamd; vergrootte, vergroot; geëjaculeerd).

**The conjugation** is not the pass's: `ingest_v4.conjugation_by_forms` now reads a Dutch verb's from the two
forms it lists, where the entry names none (`dutch_conjugation`). Weak is a past in -de or -te on the stem of
the infinitive with a participle in -d or -t (werkte, gewerkt; leefde, geleefd); strong a past with another
vowel and a participle in -en (liep, gelopen); mixed one of each (bakte, gebakken; vroeg, gevraagd). The rule
says nothing where a place is empty or holds two forms (spuugde, spoog), for a phrase, for a past of another
stem whose participle is not the stem's (bracht, gebracht; kocht, gekocht), and for the verbs the grammars set
apart, alone or as the last part of a verb: zijn, hebben, kunnen, mogen, moeten, willen, zullen, weten, zeggen,
doen, gaan, staan. Measured before it was written anywhere: of the 1,847 verbs that listed forms and named a
conjugation, the rule speaks on 1,681 and gives the entry's own value in all 1,681. `in_place.py --langs nl`
then wrote 857 conjugations into 832 files: 671 weak, 143 strong, 43 mixed. 378 verbs still name none: 104
phrases and 274 words, nearly all of them the irregular verbs and their compounds or verbs with two pasts.

**The conjugation another entry shows** (`verb_forms_pass.py conjugation [--dry-run] [--show N]`). A rule that
sees one entry cannot give terugkomen the class of komen, so the 378 went to a step of the pass that reads the
other entry. First what the entries do today: zijn, hebben, kunnen, mogen, moeten, willen, weten, zeggen, doen,
gaan, staan, and brengen, denken, kopen, zoeken, slaan beside them, all say `irregular: true` and name no
conjugation, and so do the verbs and phrases made from them (193 of the 194 the step meets; wegwezen says
neither). That convention is kept: nothing is written for them. The step gives a class in three ways:

- **The verb it is made from.** What a verb is made from is what its entry says: an `inflects_like` relation,
  its `separable_prefix`, a `derived_from` relation to a verb its spelling ends in, or a prefix that does not
  separate (be-, ge-, er-, her-, ont-, ver-, mis-, onder-, over-, door-, om-, voor-, weer-, vol-) before a verb
  that has an entry. Measured on the verbs that name a class, with their own class hidden: relation 1,157 of
  1,157 the same, particle 647 of 647, and the prefix list 179 of 182, which is too few (genieten is not ge +
  nieten, herbergen not her + bergen, verzinken not ver + zinken). So a prefix counts only where a form the
  verb lists is the other verb's with the prefix (begrepen, gegrepen): 141 of 141. A verb that names no class
  is followed to the verb it is made from in turn; two verbs of one spelling with two classes (wassen) say
  nothing.
- **A phrase's verb**: the word of the phrase whose past tense the phrase's own past tense begins with (in
  slaap vallen: viel in slaap), or, where the phrase lists no form, its last word if that is the only verb in
  it and no other word is a form some verb lists (de tijd zal het leren is a sentence). 46 of 46 the same.
- **Its own forms**, where only the spelling stood in the rule's way: a diaeresis on the participle or the
  stem (geïnstalleerd, apprecieerde), and a loan whose stem keeps its e (racete, geracet). 116 of 116 the same.
  `ingest_v4.dutch_conjugation` should fold the diaeresis itself the next time ingest is changed; it was left
  alone here so that the server did not derive every entry again for 25 verbs.

| | verbs |
| --- | ---: |
| given a class by a phrase's verb (37 strong, 16 weak) | 53 |
| given a class by their own forms (all weak) | 25 |
| given a class by the verb they are made from (5 strong, 3 weak, 1 mixed) | 9 |
| left: made from a verb that names no class (weggaan, bezoeken, nodig hebben), 193 of them `irregular: true` | 194 |
| left: two pasts or two participles (jagen: joeg, jaagde; uitspugen) | 49 |
| left: no form that says it and no verb it is made from (bergbeklimmen, consulteren, posten) | 32 |
| left: irregular itself (zijn, brengen, slaan, plegen) | 16 |

A verb with two pasts is left because the entries have no convention for it: of the 58 that list two, 49 name
no class, and the nine that do are weak (5), mixed (2) and strong (2). All 87 classes went to GPT Astra 6.3
blind, with the verb and its definition only: 87 of 87 the same. A second run changes nothing, and
`in_place.py --langs nl --dry-run` moves nothing. 291 Dutch verbs name no conjugation now.

### Three keys more: also impersonal, a rarely used form, a reformed form (25 December 2026)

What the passes above had to leave as notes, because the schema had no place for it. The keys are in
`entry.schema.v4.json` from this evening and the dictionary service takes them (its commit `97c66b5`); the
prompt names them from v4.31.

| Key | Where | What it says |
| --- | --- | --- |
| `valency_also: Impers` | grammar of a word or a sense | The verb has another `valency` and is also used without a subject: Russian пахнуть is `Intr`, also impersonal (здесь пахнет дымом). `often` or `sometimes` may name it. A verb used so only or mostly keeps `valency: Impers`. |
| `frequency: "rarely"` | a form | The form can be made by rule but is hardly met, also where it is the only one for its place: the Dutch diminutive machtje. Until now `frequency` only compared two forms for one place. |
| `Reformed=Yes` | a form's features | A spelling reform introduced the form beside the traditional one and both are in use: Ukrainian радости beside радості (2019). |

`valency` holds one value, so "also used impersonally" on a verb that is transitive or intransitive could
only be a note: 230 Russian, Ukrainian and Polish clauses said it. `valency_also` follows `aspect_also` and
`gender_also`.

The reform mark is a feature and not a key of the form beside `frequency`, because a form's features are
stored whole by the dictionary service and a new key of a form is a column there, a field in its answer and
in the backend's, for 22 forms. A whole word respelt by a reform stays a spelling with `reformed`.

The three were listed as not yet shown by a tour case in `tests/discover/fields.json`, with the v4.29 keys,
until the cases of that evening ("In the tour", below).

### The notes read into the three keys (25 December 2026, evening)

The same evening the notes those keys were made for were read into them, in the written files of Russian,
Ukrainian and Polish. Nothing in ingest, the check or the repair changed, so the server derives nothing again.

**Also impersonal.** 164 of the clauses stand on a verb and were sent (the others are on predicative adverbs
and the like; the key is a verb's, and the 23 such clauses the two models split on earlier were not offered
again).
`note_pass.py` took the key (`valency_also`, a verb's only, `Impers` its one value, plain, `often` or
`sometimes`, never `mainly`) and the 164 went to the two models as before, Claude Opus at medium and GPT 6.3
Astra at medium on the `.codex` plan, six batches each. GPT answered every batch, so no other second reader
was needed.

| | Russian | Ukrainian | Polish | all |
| --- | --- | --- | --- | --- |
| clauses sent | 79 | 43 | 42 | 164 |
| both read `valency_also`, same level: written | 75 | 40 | 37 | 152 |
| of those: on a sense / on the word | 70 / 5 | 38 / 2 | 35 / 2 | 143 / 9 |
| of those: plain / often | 44 / 31 | 18 / 22 | 22 / 15 | 84 / 68 |
| both give no field | | | | 8 |
| only one model gives it: left a note | 0 | 3 | 1 | 4 |

149 files changed. No guard refused a clause: no sense or word among the 152 was `Impers` already. 126 clauses
left the note or were shortened to what they add ("о горле или рте", "z osobą w bierniku"); 26 stay whole
beside the key, because what is left leans on the words taken out. The four the models split on: Ukrainian
засипати (two senses) and понести read by Claude only, Polish rozróżniać by GPT only. Claude's six calls were
$0.78 at list price.

**The Polish numerals.** `form_note_pass.takes` asked for a plural form before it gave `Gender=Vir` or `Nvir`,
and a numeral's forms have no `Number`. A form of a `NUM` lexeme without `Number` now takes `Vir` where it
states no gender or `Masc`, and `Nvir` where it states none. The readings stored on 25 December were used; no
model was asked. 80 forms in 63 files: 69 `Vir` (dwaj, dwóch, trzej, obydwaj, ilu, kilku, wielu, stu) and 11
`Nvir` (dwieście, pięćset, jedenaście, ile, tyle). All 80 were read by eye. Three are refused and keep their
note: iluż is a form of a determiner, and dwadzieścia dwa and kilka state the genders they go with
(`Masc,Neut`, `Masc,Fem,Neut`), which `Nvir` would overwrite. Four notes say more and keep it (dwaj "czasownik
w liczbie mnogiej", dwóch, trzej, trzech).

**The reformed Ukrainian forms.** By rule, no model: `form_note_pass.py reformed` gives a Ukrainian form
`Reformed=Yes` where its note names 2019 or «новою редакцією правопису», and removes that clause, the whole
note when it says nothing else. 22 forms in 22 files, all genitive singulars in -ости (відносности,
ненависти, старости), every note removed whole.

**A stop put back.** Reading what a form's note leaves, the pass cut a final full stop, also the one of an
abbreviation: four Russian notes written that afternoon ended "мн. ч", "род. п" (трактора, трюфеля, будень,
пылу). `read` now keeps the stop after a word of one or two letters, and the four notes have theirs again.

A second run of each step changes no file, and `in_place.py --langs ru,uk,pl --dry-run` has nothing to move.
In `tests/discover/fields.json` the three keys name a written entry each (моросить, пересохнуть,
відносність).

**In the tour.** Since the evening of 25 December 2026 the eight keys of that day are "tested": twelve cases
in `tests/discover/additional.jsonl`, on entries the backend's runner derives from the writers' files
(`scripts/lexicon-tour/run.py` there, `SUPPLEMENTS`), which now include Dutch and Polish ones. Each pins the
value in the dictionary's answer and the words both clients show. Eight are for the keys:

| Entry | Key | Shown |
|---|---|---|
| Russian бульон | `Style=Coll` on the form бульону | "colloquial partitive singular" |
| Russian тестировать | `aspect_also` | "imperfective", "also perfective" |
| Russian моросить | `valency_also` on the word, `often` | "intransitive", "often impersonal" |
| Russian пересохнуть | `valency_also` on a sense | "also impersonal" |
| Ukrainian відносність | `Reformed=Yes` on відносности, `sometimes` | "genitive singular since the spelling reform, sometimes" |
| Dutch hectare | `after_number` on the word | "singular after a number" |
| Dutch dollar | `after_number` on a sense | "singular after a number" |
| Dutch fietsen | `be_with` | "with hebben or zijn", "zijn when a direction is named" |

The other four cases pin what is no key of its own: a form's `"frequency": "rarely"` (Dutch machtje: "diminutive,
rarely used"), the article of a Dutch noun (huis: "het", and no "neuter"; matras: "de", "feminine", "also
het") and Polish `animacy: Hum` (lekarz: "personal"). Only `sense.grammar.defective` is left "unsupported": no
written entry says it of one sense.

### Prompt v4.31: the three keys, and Swedish and Turkish get their example entries (25 December 2026)

The template names the three keys above (`valency_also`, a form's `"frequency": "rarely"`, `Reformed=Yes`), so
every language's prompt changes. Swedish and Turkish change in two more ways.

**Example entries.** Five each, made as the others were (candidates from the written entries, a reviewer of
the other model family, the corrected entries taken as they came, my own changes recorded under `gold/own/`
and asked again blind): Swedish bil, äpple, skriva, liten, tycka om; Turkish kitap, başlamak, kolay, hâlâ,
rağmen. The only word entries the two languages had were the 52 trial ones, so nine candidates were written
for it (two are in the sets). GPT 6.3 Astra reviewed in four calls. Nothing passed as it was: hus, hos, göre,
ben and korkmak were refused, the rest corrected. The Swedish set has no adverb: the reviewer added a
youth-slang sense to ofta and called it the least sure of its entries, so ofta was left out.
`gold_candidates.reviewed()` now reads this reviewer's layout too (a verdict in the heading, "### Corrected
entry" under "## 1. bil"); the twelve older answers parse as before.

**What the trial entries got wrong more than once**, now said in the two languages' notes
(`LANGUAGE_NOTES_V4[("sv", "v4.31")]`, `[("tr", "v4.31")]`, and the Swedish forms rule):

- a definition narrowed by what only most of the things have (a car by four wheels, a book by being printed);
- a function word split into a sense for each kind of thing it stands with (hos 5, göre 5, de and gibi 7);
- a frame headed by the governing verb ("bo hos ngn"), and the plain object frame missing (skriva);
- proverbs and idioms among the literal sense's collocations;
- Swedish: a noun that is en in one meaning and ett in another written as one lexeme; an accent on a particle
  verb; an imperative on a verb in -s that has none in use;
- Turkish: "mostly with a possessive ending" written as a note where `beside` says it; a verb's subject
  collocation written as a nominalized clause (yağmurun başlaması for yağmur başlamak).

The reviewer also said the prompt's accent example vatten is accent 2. It is accent 1 (Svensk ordbok), so the
prompt stands.

A trial of ten words under v4.31 was written to a scratch folder before the version was pushed (Swedish plan,
hoppas, hos, ofta; Turkish gibi, korkmak, zor; Russian пахнуть, Ukrainian радість, Dutch macht); its result
is in the commit message.

### The declension of the Ukrainian nouns that named none (25 December 2026)

The prompt asks a Ukrainian noun for its відміна and nine in ten had it; 1,832 noun lexemes did not, most of
them neuters in -ння, -ття and -ство, feminines in -ія and plain masculines the writer left out. The class
follows from what the entry already says, so a free rule reads it (`ingest_v4.declension_by_forms`, counted
as `declensions_read_from_forms`), and `in_place.py --langs uk` wrote it into the files. No prompt changed.

| Class | Read from |
| --- | --- |
| 1 | a feminine, masculine or common noun in -а or -я whose genitive singular ends in -и, -і or -ї (мрія: мрії; колега: колеги) |
| 2 | a masculine noun in a consonant or -о with a genitive in -а, -я, -у or -ю; a neuter in -о, -е or -є with one in -а or -я; a neuter in -я whose genitive is unchanged (знання: знання) |
| 3 | a feminine noun in a consonant with a genitive in -і or -и (ніч: ночі; радість: радості, радости), and мати |
| 4 | a neuter in -а or -я whose genitive grows -ати, -яти or -ені (теля: теляти; ім'я: імені) |

The genitive singular must be listed and must fit: it tells знання from теля, a noun that declines from one
that does not (метро: метро), and a noun from an adjective used as one (черговий: чергового; набережна:
набережної), which is none of the four and is left. A noun marked `invariable`, a noun with no singular
(`number: Plur` not softened by `mainly`, `often` or `sometimes`), a phrase and an abbreviation get none. A
class the entry names is never changed.

- **Measured first** on the 10,872 nouns that named a class: the rule speaks on 10,548 and gives the entry's
  own value in all 10,548; it is silent on 324 (adjectival nouns, phrases, abbreviations, nouns with no
  singular). No existing value is disputed.
- **Blind check:** GPT 6.3 Astra, one call, 111 nouns the rule would write (every kind of case, with the
  definition and without the rule's answer): 111 of 111 the same class.
- **Written:** 1,408 declensions in 1,386 files: class 2 1,196 (857 neuter, 339 masculine), class 1 211,
  class 3 1; 859 in `review-family-20261223`, 549 in `cc-claude-opus-5-5-v4`. A second run changes nothing.
- **Left, 424:** 161 phrases and abbreviations, 136 nouns that do not decline, 112 with no singular, 10 with
  no genitive singular listed, 2 with no gender, 2 with a genitive in -ого (мій, свій), 1 written with a
  capital (Господь).

### Polish nouns: no declension class, and the forms the rare ones lacked (25 December 2026)

Polish gets no declension class. Its dictionaries and textbooks number none a learner would know: the endings
follow from the gender and, for a masculine noun, from `animacy` (Hum, Anim, Inan), and both are in the entry.
What a learner cannot work out is the forms themselves, so prompt v4.29 asks every noun for its genitive
singular, nominative plural and genitive plural. Measured on the 18,134 Polish nouns that decline: 4,020 that
have a singular list no nominative or no genitive plural, and nearly all of them are not to list one.

| The noun | Nouns | Wiktionary gives a plural |
| --- | --- | --- |
| `countability: Mass` on the word | 2,849 | 513 |
| `number: Sing` | 1,049 | 149 |
| Mass softened by `mainly`, `often` or `sometimes` | 29 | 17 |
| Mass on every sense that states it | 8 | 2 |
| Count or Both on the word | 42 | 36 |
| a sense is Count or Both | 24 | 10 |
| no countability stated | 19 | 14 |

2,325 of the 4,020 end in -ość, -anie, -enie, -stwo or -cie, and all but 6 of those are Mass or `number: Sing`:
the writers left the plural out on purpose, and the pass leaves it out too. That leaves the last three rows, 85
nouns, with 4 nouns without a singular that list no genitive plural and 22 nouns without a genitive singular.

`lexicon/noun_forms_pass.py` fills them from Wiktionary's declension tables (`build` writes
`lexicon/wiktionary/pl.nouns.tsv`, 36,555 nouns) where the table is the entry's noun: the same gender and
animacy, every form the entry lists among the table's, one reading of the spelling. Forms Wiktionary marks
depreciative or archaic are not taken. A form is written as the entries write them, one form for the cases of
a number that are spelled the same (`Case: "Nom,Acc,Voc"`), the genitive singular first and the plurals last,
without `ipa`: six in ten Polish noun forms carry none, and nothing here transcribes Polish by rule.

These are rare words, where Wiktionary is thinnest, so the blind check covers all of them and decides what is
written: `ask` writes the question (each noun with its gender and meanings, without Wiktionary's forms), `read`
turns the answer into the file `apply --read` takes, and a form is written only where the second reader gives
it among its own. `apply` does not run without that file.

- **Blind check:** GPT 6.3 Astra, one call, all 55 nouns the pass would change: 64 of 69 forms the same.
- **Written:** 64 forms in 51 files: 12 genitive singulars, 6 nominative plurals, 46 genitive plurals. A
  second run changes nothing, and `in_place.py --langs pl` has nothing to add.
- **Left, the readers differ, 5 forms:** bezcen and kretes (Wiktionary: bezcenu, kretesu; the reader: no
  genitive, the words live in *za bezcen* and *z kretesem*), pisia (pisi; piś), szczaw the boy (szczawi;
  szczawiów), wole (wól; woli, which Wiktionary has too and is written).
- **Left, Wiktionary does not settle it, 50 nouns:** it gives the noun no plural 14, has no noun of the
  spelling 11, has another gender 9, lacks a form the entry lists 7, has another number 3, has two nouns that
  decline apart 2; the entry states no gender or Com 3, or lists the spelling as another form 1.

### Prompt v4.32: a Dutch irregular verb says `irregular`, not a conjugation (25 December 2026)

The Dutch note of v4.29 gave "irregular" as a fourth value of `conjugation`, beside weak, strong and mixed.
No written Dutch entry does that: zijn, hebben, kunnen, mogen, moeten, willen, weten, zeggen, doen, gaan, staan,
brengen, denken, kopen, zoeken and slaan all say `irregular: true` and name no class, and so do 193 of the 194
verbs and phrases made from them (found while the last verbs without a class were given one, above). The note
now says what the entries do, so a Dutch verb written from here on does not differ from the 5,000 already
there. Only the Dutch prompt changes; the other eleven are v4.31's.

### Prompt v4.33: the lexemes of a headword, the most used first (26 December 2026)

The prompt always said "Senses in descending frequency of use", which orders the senses of one lexeme. It said
nothing of the order of the lexemes themselves: which part of speech of *bang* comes first. v4.33 adds one sentence
under "Lexemes": "List the lexemes in descending frequency of use, the one a reader meets most often first".

Nothing written is touched, and no pass follows. The writers did this unasked: of 43,849 entries with several
lexemes (of some 440,000, counted that day on the laptop's copy), the first lexeme is not the one with the easiest
and the most senses in about 9%, and those read were ties or the writer being right (*oval*, the adjective before
the noun). What a reader saw wrong was the dictionary service, which read the lexemes back in the alphabetical
order of their codes (ADV, INTJ, NOUN, VERB) and moved the first one in 14,687 of those entries; it keeps the
entry's order since its commit c24eb11 (`lexeme.position`). The sentence makes the order something asked for, so
that the service can rely on it.

### Prompt v4.34: what tells a learner how a word is said, one table (27 December 2026)

Whether a learner needs a transcription depends on the language, and until this day nothing said so in one place:
Russian's form rule said "and no ipa", Ukrainian's and Italian's did not, and the apps showed a transcription
wherever an entry had one. `prompting.PRONUNCIATION_GUIDE` is that place now, one value a language:

| value | what it means | languages |
|---|---|---|
| `transcription` | the spelling does not say how the word is said, so the transcription is what is shown | English, German, French, Portuguese, Dutch, Swedish |
| `stress` | the spelling says all but where the stress falls, so the word with its stress marked is enough (the `reading` that `STRESS_V4` asks for: рука́, àncora) | Ukrainian, Russian, Italian |
| `spelling` | the spelling says it for nearly every word | Spanish, Polish, Turkish, Korean |
| `reading` | the word is written in a script that does not say its sound and is read in another | Japanese (kana), Chinese (pinyin) |

The values were mine and were read blind the same day by GPT-6.2 and Opus 5.6, each asked the question without
my answers. The three of us agreed on nine languages. Korean is theirs against my "transcription". French, German,
Dutch and Turkish were two to one; German and Dutch could only be "transcription" whatever the vote, since their
entries carry no stressed spelling to lead with.

Three things read the table:

- **The writers.** A language whose value is `stress` gives a listed form its `reading` and no `ipa`
  (`FORM_SOUND_V4`; `tests/test_language_ready.py` holds the rule to the table). v4.34 says so for Ukrainian and
  Italian, and shows the Ukrainian writer its example entries without the 15 form transcriptions they had
  (`gold/v4.34/uk.json`), which is why 45% of Ukrainian forms came with one. The other ten prompts are v4.33's.
- **The written entries.** `form_sounds.unneeded`, one of the rules `in_place.py` runs, takes the `ipa` off a form
  of such a language that carries its reading or has one syllable. A form of more syllables with a transcription
  and no reading keeps it, since nothing else says its stress. The headword's transcription is never touched.
  Counted before the run, on the laptop's copy: 28,881 form transcriptions in 8,334 Ukrainian files and 3,247 in
  1,178 Italian files, and no other change in those files. What they were is in the data repository's history.
  The run of 27 December took off exactly those, and v4.35 below put every one back.
- **The dictionary service and the apps.** `published_schema.py` writes the table into the service
  (`src/main/resources/lexicon/pronunciation-guide.json`, beside the schema; a test fails when it is stale), and
  every answer names its language's value as `pronunciationGuide`. The apps lead with what it names and keep the
  transcription one tap away; none of them keeps a list of languages.

Not changed, and said here so that nobody thinks it was overlooked: Polish forms (64,842 of 150,520 carry a
transcription, though the rule asks for one only "when the stress or stem changes unexpectedly") and Turkish forms
(the rule asks for one on every form, for the stress the endings move). Both languages are `spelling` for a
learner; what a writer should give their forms is a separate question.

A new language gets its value before it is written (`language_ready.py` lists the table as a part no language may
lack).

### Prompt v4.35: the table says what is shown, not what is kept (27 December 2026)

v4.34's first two readers of the table, the writers and the pass over the written entries, were a mistake, undone
the same day on the owner's question. What a learner needs to see and what an entry must keep are two questions,
and the October experiments answer the second (the backend's `docs/TTS_IPA_FINDINGS.md`): the voices are driven by
the transcription. ElevenLabs turns a stressed "и" into "і" when a Ukrainian word is sent with a stress mark, so a
word with "и" goes to it as IPA with /ɨ/, and the stress mark of every other word is worked out from the
transcription (`tts_recipe.uk_input`); the fallback voices of Ukrainian (WaveNet) and Italian (Chirp) take IPA; and
in the dictionary a form's clip hangs on the form's transcription, so a form without one cannot be voiced at all.
No clip was lost: no Ukrainian or Italian audio had been rendered.

- **The writers.** `FORM_SOUND_V4` for Ukrainian and Italian is what it was before v4.34, and the Ukrainian writer
  sees its example entries with their form transcriptions again (`gold/v4.35/uk.json`, the set of `gold/uk.json`).
  All twelve prompts are v4.33's to the letter. Entries written in the hours of v4.34 have forms without a
  transcription, as 55% of Ukrainian forms always had.
- **The written entries.** `form_sounds.unneeded` is gone, and the transcriptions it took off were put back from
  the data repository's history, each into the form it stood on: 28,881 in 8,334 Ukrainian files and 3,247 in 1,178 Italian
  files, and every one of those files is again what it was before the pass, to the letter.
- **The apps** are as v4.34 left them: they lead with what the table names and fold the transcription away.

Open, and the owner's to decide when forms get audio: a Ukrainian form carries a transcription only where the
writer happened to give one (45% of forms; no Russian form has one, by its rule). A voice for forms needs it on
every form, or a rule that builds the engine's input from the stressed spelling, proved by ear first.

The same change mends the rule that adds a dot before a stress mark (`ingest_v4.dotted`): it wrote one after the
tie mark that joins two words into one syllable (/f‿.ˈtakʲim/), and left one standing right after a stress mark
(/bras.ˈ.lɛt/). Neither is a place where a syllable can end. `in_place.py` mended the nine entries that had one (four Ukrainian,
two Polish, one each of English, French and German), and the dots pass then finished the two Polish phrases.

Four transcriptions that no rule could mend were written by hand the same day, each after two models (GPT-6.3 Astra
and Opus 5.6) had transcribed the word without seeing mine: German *Erinnerungslücke* had only /ʔ/ and is now
/ɛɐ.ˈɪ.nə.ʁʊŋs.ˌlʏ.kə/, as *Erinnerungsstück* and *Lücke* are written; Polish *zakonnicy* had a length mark behind
its stress mark and is /za.kɔn.ˈɲi.t͡sɨ/, as both models and the English Wiktionary write the double n; Russian
*потрескивание* had a capital K; Dutch *beeldmateriaal* is /ˈbeːlt.maː.teː.ri.ˌaːl/, as *materiaal* and
*bouwmateriaal* are written. After that no transcription of any language has a dot beside a stress or tie mark, a
doubled dot or a capital letter, and no Polish or Dutch one lacks its dots.

## Competing headwords and the publication audit

A dictionary writer holds a per-language lock for each requested word from the last
check through saving the answer. All production plans use the same writer workspace,
even when calls run on other servers. The locks in `out/.writer-locks` are local to
that filesystem. Independent checkouts and deliberate comparisons do not share them.
A batch takes its locks in order. A waiting writer rechecks the files and can take over
if the first writer failed. A case variant needs evidence in the lemma or the spelling
index. For instance, the verb *polish* does not cover *Polish*.

Ingest checks the same key as Lexicon, comprising language, exact lemma, part of speech
and homograph number. Equivalent copies with the same content, including translations,
use the normal spelling alias mechanism. A previous sole owner wins, then the headword
matching the lemma. Ingest keeps divergent copies and records both owners in
`out/ingest-state/<language>.ownership.json`. Studio holds the **entire** competing entries
until the sources agree, including when just one headword was requested. The dictionary
service also refuses any incoming entry that would take another headword's lexeme.
The last published versions stay readable. Resolving a disagreement in the source
files releases the hold on the next ingest.

The dashboard's **Entries** section lists the overlaps and names missing from public
lookup. Every publication pass checks up to 300 spellings, prioritising changed words,
forms and aliases. Idle five-minute ticks finish the outstanding work. The remaining
capacity on later passes revisits older names. A name is hidden when the expected
proper-noun lemma and homograph with senses is absent, regardless of result order.
Lookup failures are reported separately and retried. History and outstanding work live
in `lexicon-s4/_published/<backend>.audit.json`. To continue checking without any
publisher credential or AI calls, run `lexicon/publish_entries.py --backend URL --audit-only`
with the workspace Python. The host timer forwards its report to Studio.

## How long a new entry waits to be published (25 December 2026)

A written entry reaches the dictionary by the host's publish pass (`lexicon/host/publish-entries`): ingest derives
the clean entry, `publish_entries.py` sends it. Until this day the pass derived one way only, every language in
turn, and published when all were done. Three things made a new entry wait:

- **An ordinary pass read all twelve languages**, since ingest reads a whole language to find the words written
  under two spellings: about 20 minutes on the host for a pass that had nothing but a few Swedish words to derive.
  The pass now asks git which languages' files differ from the commit it last published
  (`changed_languages`) and derives those. A changed file that belongs to no one language, or no commit to compare
  with, and every language is read as before.
- **A changed script had every entry derived again before anything was published**: 469,000 entries, 20 to 98
  minutes, with the entries written meanwhile behind them. Now what was written since the last pass is derived
  and published first (`ingest_v4.py --new-only`: an entry whose own inputs are what they were is left, though
  a script changed), then the languages are derived one at a time, and after each the pass looks whether new
  entries came in and derives and publishes those. A new entry waits for one language at most. The same order
  holds for the first pass of a day, which derives every entry (`--all`) in case a rule reads something the
  pass does not watch. The state of an entry (`out/ingest-state/<lang>.json`) keeps the mark of its inputs and
  the mark of the scripts apart for this.
- **A new prompt version counted as a changed script**, because ingest reads a few things of `prompting.py`.
  The mark of the scripts (`ingest_v4.code_mark`) now takes of that file what an entry is made from
  (`READ_OF_PROMPTING`, `READ_OF_PROMPTING_CODE`: the languages, the writers' order, the keys ingest sets, the
  schema) and not the writers' rules. A test holds every name a script of ingest's reads of it to one of the
  lists. The schema is in the mark by this, which it was not before.

And the derive itself is shorter. Reading the schema over each clean entry was 45% of it (a profile of the
Dutch entries). A rule that changed leaves most clean entries letter for letter what they were (5,564 of
469,000 differed on the evening of this day), so the schema is read once about a text: an entry whose clean text
is what this machine made before, and read against the same schema (`repair_v4.schema_mark`, which holds the
version of the reader too), is not read against it again. The regions and the varieties are still checked.
`--dry-run` keeps no state and reads the schema over everything.

Measured on the laptop, on the 31,337 Dutch, Swedish and Turkish entries, with the clean entries compared byte
for byte against the ones the scripts before made (none differed in any run):

| Pass | Before | Now |
|---|---|---|
| Nothing changed, all three languages | 6.1 s | 6.0 s |
| Swedish and Turkish changed, Dutch not | 6.1 s | 0.5 s |
| A script changed: until a new entry can be published | 43 s | 6 s |
| A script changed: every entry derived again | 43 s | 23 s |
| The daily pass over every entry (`--all`) | 43 s | 24 s |

The first pass after this change derives every entry once, in full: the state's shape changed.

**Several languages at once.** When every entry is derived again, the pass derives as many languages side by
side as the host has room for (`places` in `publish-entries`): the processors nobody is using by the load of
the last minute, less the pass's own derives, never the last one, and no more than the unit's memory holds at
1.4 GB a derive (English, the largest, held 1.28 GB at its peak on the host; 0.93 GB in a run that writes
nothing, which keeps no state). So a busy host derives one language at a time,
as before, and an idle one three; nobody sets the number. The unit's limit went from 1.5 GB to 4 GB for this
(infra, `ansible/files/lexicon/almonium-lexicon-publish.service`); under the old limit the pass still counts
one place and nothing breaks. The largest languages go first. New entries are still derived and published
meanwhile, every half minute and whenever a derive ends, but those of a language whose own derive is running
wait for it, and only the languages that are not being derived are sent, so that no clean file is read half
written. A derive that fails lets the others end, and the pass is then not remembered as done.
Measured on the laptop with real derive processes, English, German, French and Spanish (232,000 entries),
writing nothing: 406 s one at a time, 166 s three at once. On the three scratch languages the clean entries were
again byte for byte the same.

## The identifiers are in the entry's file (25 December 2026)

Until this day a lexeme's and a sense's identifier existed only in the clean entry ingest derives
(`out/lexicon-s4/`). The written file had none, so a sense kept its id across a rewrite only because ingest
found the clean entry of its last run and matched the new senses against it by their definitions; and the
clean entries, some 449,000 files that could otherwise be derived again anywhere, were shared between the
machines for that alone (every entry stored and sent a second time, and a new version of it on every change of
a rule). The owner: "why are they separate, not baked in".

Now the file holds them. `entry.schema.v4.json` has `id` and `homograph` on a lexeme, `id` on a sense, `retired`
on a lexeme (senses an earlier version had) and `retired_lexemes` on the entry. Ingest sets them
(`ingest_v4.identified`) and writes them into the file, as it writes what the rules change, and from then on
reads them from it:

- An identifier the file has is kept, whatever is rewritten around it: a definition reworded in place, a sense
  moved, a lexeme reordered.
- A lexeme or a sense without one (a word written again by a writer, a sense added) takes the identifier of the
  one it matches in the clean entry this machine last derived, exactly as before, and a new one otherwise. So
  the clean entries are still read where they exist, but only for that; a machine that has none derives every
  identifier the files hold.
- A sense or a lexeme that had an identifier and is gone is listed under `retired` / `retired_lexemes` in the
  file. A lexeme that turns out to be another headword's (a duplicate spelling) gives its identifier up the
  same way.
- No writer is asked for one. `prompting.writer_schema()` is the schema without these keys, and it is what
  every call that returns an entry is given (`claude_code_writer.py`, `seat_writer.py`, `repair_v4.rewrite`);
  the prompt does not name them and its hash is unchanged. `in_place.shaped` sets the identifiers aside while
  the rules run and puts them back, and a review names the entry it read without them
  (`ingest_v4.raw_sha_of`), so giving an entry its identifiers is not writing it again.
- The published entry is the same: `published_schema.py` derives the service's schema from the writers' one,
  and its two files did not change.

Checked on copies of the real entries before release (a scratch `LEXICON_OUT`): Dutch (31,006 entries) and
English (113,138, the language with the most rewrites, several writers and 1,779 retired senses) were ingested
once with the old clean entries beside them and once more after deleting every clean entry and the ingest
state. With the old clean entries: every Dutch clean entry came out byte for byte as it was, and 113,132 English
ones; the other six had listed one retired lexeme twice and now list it once. From the files alone: all 31,006
and all 113,138 byte for byte the same again. 30,895 Dutch and 95,661 English files were given identifiers (the
rest are refusals and words written under another spelling), and a dry run of `in_place.py` afterwards changes
none of them.

The clean entries are no longer in the data repository (`lexicon_data_sync.py`: `lexicon-s4` is one of the
folders each machine keeps for itself, `OWN`). The server's first ingest under this code wrote the identifiers
into every file, and after that the sync on each machine took the folder out of its index and left the files on
its disk. The server derives and publishes from its own; a laptop that wants clean entries to read derives them
itself (`ingest_v4.py` with a scratch `LEXICON_OUT`) or asks the live dictionary.

## A review's patches are written into the file (25 December 2026)

The review loop (`review_v4.py`) was the last step whose result lived only on the clean entry: ingest read the
outcomes under `out/review-loop/` at every run and patched the copy it derived, so the written file never held
what was served, and a rule or a pass that changed the file dropped the patches without a word (an outcome
names the text it was made for). No outcome had been applied anywhere when this changed: the folder does not
exist on the laptop or on the server.

Now (`ingest_v4.reviewed_into`, called by ingest after the rules and the identifiers, and by
`answer_wanted.derive`):

- The patches of an outcome made for this written text are applied to the entry as the reviewer was shown it,
  finding by finding as before, and the result is written back into the file in the file's shape: a form names
  its senses by number again (renumbered when a patch took a sense out), the frames' parts are left out, the
  identifiers stay. The rules then run over it (`in_place.shaped`) and a sense or lexeme a patch added gets its
  identifier (`identified`); a sense a patch removed is retired in the file.
- What the review came to (the stamp: who read, how many findings, mended, dismissed, open) goes into the
  entry's meta under `review`, with `of`, the text it holds for. `clean_entry` publishes the stamp from the
  meta and calls it `outdated` once the file has been changed since. Before, a changed file lost its stamp
  together with its patches.
- Once a patch is in the file the text is another one, so the outcome is not applied a second time, and a
  second run of ingest writes nothing.
- Gone with it: `apply_reviewed`, the `faults_mended` key of the clean entry (the count is in the stamp, and
  ingest's report counts what the run wrote), and `before_definition_edits` with the "editorial conflicts"
  count. Those undid a patch on the last clean entry so that senses could be matched by their old wording, and
  kept the last publication when the clean entry had been changed behind ingest's back. A sense is found by
  the id in the file now, and nothing but the file is edited; a patch whose place no longer holds what it saw
  is left out and its finding counted open.

## What the six reviews say about the entries

118 entries written under v4, all faultless to the audit and all of plain common words, were read
strictly: 13 passed, 80 were corrected, 25 refused as examples. Sorted by their main fault, as a
rough reading of the reviewer's reasons:

- **The hard facts held.** No wrong gender, no wrong plural and no wrong part of speech in 118
  entries; one wrong verb form (*muerto* given as a participle of *matar*); two transcriptions
  corrected in substance, both Portuguese, the other sound corrections being notation (the dot,
  the Italian doubles); and the auxiliary incomplete in several French and Italian verbs, which
  v4.5 and ingest now settle.
- About 30 made a claim that is too strong: a sense said to be used "only" in one country, an
  adjective said to stand only before a noun, a noun said to have no plural, a verb said to be only
  transitive. v4.4 to v4.6 each have a rule against these.
- About 45 lacked a sense or a part of speech the reviewer would number. The reviewer says itself
  that no two dictionaries number alike, and a good share of these are rare (*hotel* as a villa,
  the idle speed of an engine).
- The rest were wording: a definition narrower than the word.

The shape took all of it with five optional fields added and nothing changed: every entry written
before is still valid. What the reviews moved was the wording of rules, and what a rule could
settle was applied to the written entries by ingest at no cost.

These numbers are of v4's entries. Nothing yet measures v4.6 on a sample drawn at random: that is
the next step under "Pending", item 3.

## Measuring the entries

A review that corrects entries always finds something to correct, so it cannot say when the entries
are good enough. `measure.py` asks a narrower question: for each entry of a sample drawn at random,
which of six kinds of fault does it have? A wrong fact, a claim stated too strongly, a missing
core sense, a missing minor sense, a sense split in two, wording. The reviewer does not correct and
does not rank; each finding says whether a learner would be misled. The answer is a rate, and the
same question can be asked after any change.

What is aimed at, written down before the first count: of a hundred entries, at most two with a
wrong fact, five with a claim too strong, ten lacking a core sense.

The sample `v46`, a hundred entries a language, mixed so the reviewer cannot tell the parts apart:

- sixty that the dictionary already holds, as ingest would publish them, across the frequencies
  above Zipf 3.5: what a reader meets most. Nearly all were written under v4 to v4.2.
- forty words that had no entry, written under v4.6 for this and kept as entries. They are rarer
  words (Zipf 2.7 to 3.4), because every commoner word is either written or waits for the mender.
  All 240 are valid, $8.42 at list price; of their 464 senses the audit finds nine definitions
  and one example out of length, and nothing else.

So the two parts answer two questions, how good is what there is and how good is what v4.6 writes,
and are not a comparison of like with like: the new words are rarer and have fewer senses.

The files for the reviewer are `measure/v46/review/<lang>-1.md`. Its answers go, as they come, to
`measure/v46/answers/<lang>-1.md`, and `measure.py --name v46 --tally` counts them.

The mender's entries, some 40,000 older ones still to be mended, are in neither part: they do not
exist yet. They are the third thing to measure, with the same files, once a batch is mended.

### The first count

All six languages, 600 entries, 701 findings. Entries in a hundred with the fault:

| | wrong fact | claim too strong | core sense missing | no fault at all |
|---|---|---|---|---|
| Aim | at most 2 | at most 5 | at most 10 | |
| All 600 | 5.0 | 11.2 | 9.2 | 29 |
| The 360 held (all written under v4) | 5.3 | 14.2 | 13.6 | 20 |
| The 240 new (v4.6, rarer words) | 4.6 | 6.7 | 2.5 | 43 |

Two of the three aims are missed. Where, by a reading of each finding:

- **Claims too strong (67 entries)** sit almost wholly in four tags of grammar: countability (15
  findings), valency (15), position (14), comparability (5), with number (6), labels (7) and
  regions (3) after them. "Countable" where a mass use exists, "only before a noun" where the word
  also follows a verb, "transitive" where a rarer intransitive use exists. Under v4.6 position
  nearly went (2 findings among the 240), valency did not (7).
- **Wrong facts (30 entries)**: seven are the vowel before the stress in the Portuguese of
  Portugal (*normal*, *otomano*, *inclusive*), where our own convention states as a rule ("unstressed
  o is u") what has many exceptions. Nine are how a pronominal or prepositional verb is classed,
  where the reviewer follows the national grammars and we chose one value (Refl) and one
  definition (transitive means a direct object); it was not told so. Fifteen are errors plain and
  simple: a meaning the word does not have (*veineux* for *veinard*), a stress (*vendita*), two
  verbs taken for one (*impostare*), an auxiliary, a glide.
- **Core sense missing (55 entries)**: thirty-four truly lack a sense or a part of speech. Thirteen
  lack a fixed phrase a learner needs at that word (*sans doute*, *por favor*, *darse cuenta*, *de
  nouveau*), which by our rule is an entry of its own, and those entries are not written. Nine
  are a headword that is also a form, an abbreviation or a name (*given*, *mm*, *Mike*), which is
  not a lexeme by design: the reader reaches *give* through the alias, which the reviewer was not
  shown.

So the meanings and the forms hold, and three things do not: grammar tags that say "only" or
"never", the sound of unstressed vowels in pt-PT, and the fixed phrases.

The reviewer marked 94 findings in a hundred as misleading, so that mark tells nothing apart, and
it found something in 71 entries of a hundred, most often a minor sense missing (34) or a
definition narrower than the word (37). Those two are what any dictionary is reproached with by
another, and they have no aim.

What followed at once, free: ingest moves a grammar value stated for the whole word to the senses
it is true of when one sense states another (776 values in 710 entries), so the word no longer
claims it. What it asks of the next prompt version is under "Pending".

### The second sample, v49

Made on 18 November 2026 for prompt v4.9, and for the mender that will write most of what remains:

- **new**: forty words with no entry, in each of eight languages, written under v4.9 ($16.47). All
  valid; four of the 320 were refused as no lemma.
- **mended**: fifteen older words in each of the six languages that have older entries, mended
  under v4.9 with mend-v3 (ninety in the sample; $5.30 for the 98 words it took, of which two the
  mender asked to have written afresh and six have no lexeme to show).
- **have**: twenty Russian entries of the trial, which this method had never counted.

425 entries in eight files, `measure/v49/review/<lang>-1.md`, the parts mixed. The six faults are as
before, so the count can be held against the first one, and there is a seventh counted apart,
**collocation**: one that is not said, one that does not belong among a sense's ten (anyone would
build it, or it is rare), or a list that lacks the commonest partner. The reviewer quotes it, so
that the answers also say whether the seventh to ninth of a list are worth their place.

Before any reviewer: a sense has 3.4 collocations in the new entries and 3.7 in the mended; a
program reads 444 of the 452 new frames and 156 of the 157 mended.

**The count** (all eight files, 426 entries, 18 November 2026), entries in a hundred with the fault:

| | fact | claim | missing core | wording | collocation |
|---|---:|---:|---:|---:|---:|
| the bar | 2 | 5 | 10 | | |
| new, v4.9 (316) | 8 | 16 | 7 | 38 | 16 |
| mended, v4.9 with mend-v3 (90) | 8 | 14 | 10 | 58 | 21 |
| Russian of the trial, v4.6 (20) | 5 | 10 | 15 | 35 | 0 |

| new entries | en | de | fr | es | it | pt | ru | ja |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fact | 2 | 5 | 2 | 15 | 5 | 11 | 18 | 5 |
| claim | 15 | 18 | 20 | 15 | 20 | 18 | 15 | 8 |
| missing core | 0 | 8 | 12 | 0 | 5 | 5 | 12 | 12 |
| collocation | 2 | 13 | 12 | 15 | 22 | 13 | 32 | 12 |

The missing-core bar is met; facts and claims are not, as in the first count. The first count's new
entries stood at 5, 7 and 2, but they were rare words of one or two senses, and these are common
ones outside English; the two counts are not one scale, and each language is forty entries.

- **Facts.** About a third are a sound: Portuguese vowels before the stress again (four), the
  Spanish tap written as a trill (*carrera*, *representación*), Russian stress (*креди́т* and
  *кре́дит* the wrong way round, *осо́бо*, and *попро́бовать* transcribed with the stress on another
  syllable than its own stressed spelling). That last kind needs no source, and the audit now
  finds it ("transcription stressed on another syllable than the reading"): four of the 391
  Russian pronunciations, each with the spelling right and the transcription wrong. Another third
  is how a word is divided: two homonyms written as one (*брак*, *заставить*, *ポリス*), a valency
  the reviewer counts otherwise (*dormir la siesta*). The rest are a frame that is wrong (*sotto
  di qcn*, *plus que aucun*) or a relation.
- **Claims** are still the grammar tags: of 71 findings twenty are countability or number, fourteen
  position, seven valency, ten a label, eight a note. `mainly` is used and does not carry it: a
  reviewer finds the exception to any tag stated without it (*a selection of fine cottons*). Eight
  of the fourteen position findings are ours and not the entries': French and Italian adjectives
  tagged Attr, which the writers mean as "with a noun, not after a verb" and the prompt and the
  review file both gloss as "before a noun" (*loi martiale*). Position has to be defined by what
  the adjective is joined to and not by where it stands; the review file says so now, the prompt
  from its next version.
- **Collocations.** 3,538 were shown and 2.6% were named: 28 findings an open place left in, mostly
  a phrase that ends in its preposition (*prendre la direction de*, *sotto la guida di*); 19 a
  pairing anyone would build (*molto chic*, *no fogão*, *ехать быстро*); 17 one that belongs to
  another sense or means what the definition does not say (*отправить на тот свет*, *vider les
  lieux*). By its place in the list a collocation is named 2.9, 1.2, 2.6, 4.4, 2.8 and 2.1 times
  in a hundred from the first to the sixth, and 2.7 from the seventh on: the tail is no worse than
  the head, and ten stays. Ingest now moves a collocation with an unmistakable open place to the
  frames (`sort_frames`).
- **The mender** is level with the writer on facts and claims and behind on wording, 58 against
  38: the definitions it keeps from the older entry are found too narrow more often. It is hardly
  cheaper any more. The calls of this sample cost $0.056 a mend (90 calls) against $0.052 a new
  entry (320 calls), but that comparison is unfair to the mender: a batch of fifteen words on four
  workers pays to write the prompt cache in one call in five (17 of 90, $0.13 each), a batch of
  forty in one in ten (32 of 320). Among the calls that found the cache written, a mend costs
  $0.038 and a new entry $0.041: eight percent less, where mend-v1 cost half ($0.023). Two things
  ate the difference. The mender reads the same twenty thousand tokens of rules and the old entry
  on top; and since mend-v3 it writes the collocations of every sense, so its answer grew from
  some 730 tokens to 880 against a new entry's 1,300. What it still gives is the older entry's
  glosses and cues, kept beside the entry. The owner decided the same day that this is not worth
  the weaker definitions: the older words are written afresh ("Healthy lists").

Drawing it showed three things. The mender's queue names every word with an older entry, also the
ones a writer has since written afresh, which the mender then passes over for nothing; the draw
leaves them out. A draw made again after the first words are written must keep them, or their
price is lost: words already written or mended for a measurement come first, and a word a draw
should not have had is named in `measure/<name>/skip.json` and gives its place to the next. And
the lists the words come from hold what is no word to write: in `core-de` a large share of the
7,000 capitalised words are names of people and towns, for which the frequency list has no capital
to tell them by; `core-pt` has 360 past forms Wiktionary files as lemmas (*fizeram*, *tiveram*) and
`core-it` 557 infinitives with a pronoun (*farlo*, *dirgli*). The last two cost a refusal each and
become aliases; the names become entries nobody asked for.

### The evidence trial, v4.10e

Does a writer do better when the request carries what Wiktionary states about the word? October
asked this of schema 3 and found that evidence gave checkable facts and not better definitions
(`grounded_pipeline_results.txt`). On 19 November it was asked of schema 4, on the 280 words of the
third sample, so that every word exists twice: as written under v4.10, and written again under
v4.10e, which is v4.10 with one more section saying how to use the block at the end of the request
(a check on oneself, never a model: a common sense or part of speech left out is a reason to think
again, a rare one still stays out; a gender, plural or stress that differs is usually right; the
notation is never copied; every definition is the writer's own). The block is October's
(`wiktionary.py`): each word Wiktionary has under the spelling, with gender, plural, forms and
transcriptions, and its senses in short English glosses; 170 to 310 characters for most languages,
1,250 for English. The entries are in the trial folder `out/review-evidence-v410e/` and are not
the dictionary's.

What a program can say of the two, same words:

|  | v4.10 | v4.10e, with evidence |
|---|---|---|
| list price an entry | $0.053 | $0.057 |
| lexemes, senses an entry | 1.30, 3.45 | 1.29, 3.43 |
| collocations a sense | 3.5 | 3.4 |
| sounds no source has | 6 of 523 | 1 of 523 |
| gender, stress no source has | 0, 0 | 0, 0 |
| refused, invalid | 0, 0 | 0, 0 |

- **Facts: better.** The three faults both a reader and the witness had named are gone
  (*successivo*, *управление*, *бывший*); the one that is left is the same in both arms and is the
  Portuguese edition's notation.
- **Size: the same.** The fear was that a list of every sense Wiktionary has would swell the
  entries; it did not, by one sense in a hundred entries either way.
- **Parts of speech: eleven entries differ**, both ways: *comunale* gains its noun and *этот* its
  pronoun, which GPT had asked for; *за* loses its noun and *top* its adjective.
- **Core senses GPT found missing in the first arm, fourteen**: by my reading the second arm has
  four or five of them (*certainement* as certainty, *moteur* in *moteur de recherche*, *orgulho*
  as self-respect, *Fernsehen* as the medium), lacks nine, and dropped a sense elsewhere in two.
- **Copying: none measurable.** Of the English definitions, 9 in 198 share five words in a row
  with a gloss they were shown, against 7 in 187 written without seeing any.

What only a reader can say is whether senses and wording are better, and the reader that counted
the first arm counted the second: `measure/v410e/review/` holds the same forty words a language
from the trial folder, with the five checked entries, and `measure.py --name v410e --tally --pair
v410` sets the two counts side by side entry by entry.

**The count, 19 November: the evidence did not make the entries better.** Entries in a hundred
with the fault, the same 280 words and the same reader (GPT):

| fault | v4.10 | v4.10e | gone in, new in |
|---|---|---|---|
| fact | 4.3 | 4.3 | 11, 11 |
| claim | 16.1 | 15.4 | 22, 20 |
| missing-core | 4.6 | 9.6 | 7, 21 |
| missing-minor | 46.8 | 54.3 | 22, 43 |
| split | 2.9 | 2.1 | 8, 6 |
| wording | 38.6 | 43.6 | 41, 55 |
| collocation | 17.9 | 20.7 | 26, 34 |

Two things are in those numbers, and the comparison now prints both.

- **The reader moved.** The 35 entries checked by hand are the same text in both samples. GPT
  found something in 11 of them the first time and in 18 the second (wording 4 then 9,
  missing-minor 5 then 7). A rise of a tenth in wording or in minor senses is therefore the reader,
  not the writing. This is what the two-reader count had already said: one reading by one model is
  a noisy instrument, and a difference between two samples means something only beside the same
  difference on unchanged entries.
- **The writer followed the size of what it was shown.** Read one by one, of the 21 entries with a
  new missing core sense, six had that sense in the first arm and lost it (*begin* as where
  something starts, *euer* as a pronoun, *considerado* as respected, *top* as an adjective,
  *atitude* as posture, *тут* as "in this matter") and two more lost part of it; the other thirteen
  lack it in both arms and are the reader. Of the seven that went, five are senses the second
  arm has: three stood in the block (*certainement*, *moteur*, *на*) and two did not (*orgulho*,
  *центр*), which is what any second writing brings. In every one of the six losses the
  block the writer saw did not have the sense: English Wiktionary gives *considerado* as
  "considerate, thoughtful" and *top* in Italian as a garment, and the writer wrote what it was
  shown.

| senses the block held | entries | senses an entry, first then second | fewer in, more in |
|---|---|---|---|
| one | 80 | 2.39, 2.29 | 14, 7 |
| two | 66 | 2.89, 2.79 | 15, 9 |
| three or four | 57 | 3.56, 3.35 | 19, 8 |
| five to nine | 41 | 4.17, 4.29 | 8, 11 |
| ten or more | 35 | 6.00, 6.43 | 6, 15 |

So the block pulls an entry toward its own size, whatever the prompt says about it being a check
and not a model. English, whose block is the long one, grew (more senses in 15 entries, fewer in
5) and has no fact and one missing core sense in forty; the other six languages, whose blocks are
English Wiktionary's short record of a foreign word, shrank (fewer in 57, more in 35). The flat
average of the program's table hid the two movements.

What stays true: the sounds are better with the block (the three wrong sounds a reader named in
the first arm are gone, and none came). What follows:

1. **v4.10e is not the writers' prompt.** For six languages of seven it trades senses for sounds,
   and the witness with a second look already mends sounds for less.
2. **A block of facts alone** (gender, plural, forms, transcriptions, no senses) keeps what was
   gained and cannot pull the senses. Not tried.
3. **Senses from a record that is as full as the entry should be**: each language's own
   Wiktionary. Tried the same day, below.

### The second evidence trial, v4.11e: both editions

The first trial showed every language the English Wiktionary's record. The owner had taken it to
be each language's own edition, which until then was loaded as a witness only, and asked for
that. `open_sources.py` now keeps the meanings each edition numbers
(`wiktionary/<lang>.native.senses.tsv`: 83,000 for Italian to 543,000 for French), and from
v4.11e a writer given evidence is shown two blocks: the English edition's record as before (its
facts are what mended the sounds), and under it "Meanings in the German Wiktionary", the own
edition's parts of speech and definitions in its own words. English is its own edition and has
one block.

How full the editions are, for the 40 sample words a language:

| | senses, v4.10 entry | English edition | own edition | block thinner than the entry: English, own, the fuller |
|---|---|---|---|---|
| de | 2.77 | 2.65 | 3.52 | 16, 10, 8 |
| fr | 3.62 | 2.48 | 7.40 | 28, 1, 1 |
| es | 2.98 | 2.85 | 5.00 | 20, 4, 2 |
| it | 2.95 | 2.85 | 3.08 | 16, 11, 7 |
| pt | 3.25 | 3.05 | 3.85 | 18, 14, 9 |
| ru | 3.92 | 3.58 | 6.38 | 20, 6, 4 |

The own edition is the fuller one in every language, by far in French, Spanish and Russian and
by little in Italian and Portuguese, where it still lacks *top* as an adjective and gives
*atitude* one line. So v4.11e also says what v4.10e did not: a short block is an editor who
stopped, and no sense in everyday use is left out because the evidence lacks it. v4.11e is v4.11
with that section and nothing else (pinned); the 280 words are in `out/review-evidence-v411e/`,
$18.96.

What a program can say of the three arms, same 280 words:

| | v4.10 | v4.10e, English block | v4.11e, both blocks |
|---|---|---|---|
| list price an entry | $0.053 | $0.057 | $0.068 |
| senses an entry | 3.45 | 3.43 | 3.73 |
| entries with fewer senses than v4.10, with more | | 62, 50 | 24, 81 |
| sounds no source has | 6 of 523 | 1 of 523 | 1 of 531 |
| gender, stress no source has | 0, 0 | 0, 0 | 0, 0 |
| definitions with five words in a row from the own edition | 8 of 967 (unseen) | | 16 of 1,044 |

- **The pull is gone.** Every language has more senses than without evidence, and three entries
  gain for one that loses. Five of the six senses the first trial lost are back (*euer* as a
  pronoun, *considerado* as respected, *top* as an adjective, *atitude* as posture, *тут* as "in
  this matter"), three of them against blocks that still lack them. *begin* lost its third sense
  again: English has the same single block as before.
- **What was added is mostly not rare.** Of the 77 senses more than v4.10, 68 are B1 to C1; C2
  went from 19 to 23. Some are what the rules keep out (*тут* the mulberry tree, *smart* a
  stinging pain), and no fault a reader is asked for counts those.
- **Copying: eight definitions more in a thousand** share five words in a row with a definition
  they were shown, against the eight that do by chance. Small, and to be looked at if the prompt
  is adopted.
- **Facts: as in the first trial.**

Whether the senses and the wording are better is the reader's to say:
`measure/v411e/review/` holds the 45 entries a language for GPT, the five checked ones the same
text as in both earlier rounds, and `measure.py --name v411e --tally --pair v410` sets the count
beside the first arm's with the reader's drift.

**The reader's count of the three arms** (GPT Astra 6.2 with the web open, the same 280 words;
entries in a hundred with the fault):

| fault | v4.10, no evidence | v4.10e, English block | v4.11e, both blocks |
|---|---|---|---|
| fact | 4.3 | 4.3 | 6.1 |
| claim | 16.1 | 15.4 | 15.7 |
| missing-core | 4.6 | 9.6 | 6.8 |
| missing-minor | 46.8 | 54.3 | 45.7 |
| split | 2.9 | 2.1 | 2.1 |
| wording | 38.6 | 43.6 | 47.5 |
| collocation | 17.9 | 20.7 | 18.6 |
| the same 35 checked entries: a finding in | 11 | 18 | 15 |
| of those, missing-minor and wording | 5, 4 | 7, 9 | 8, 6 |

- **The own edition mended what the English block broke**: core senses missing 9.6 to 6.8, rarer
  ones 54.3 to 45.7.
- **Against no evidence, the reader sees no gain.** Rarer senses missing are level, with a reader
  that found them in eight unchanged entries where it had found five; wording and core senses
  are nominally worse, and none of it is outside the reader's own drift.
- **Core senses, read one by one.** Thirteen entries have a new missing core sense: three lost a
  sense the first writing had (*begin* as where something starts, *aimer* as to wish, *elemento*
  as a fact to judge by), four have it worded more narrowly (*préparer* no longer "to be eaten",
  *tratar* no longer "of someone"), six lack it in both writings and are the reader. Seven went
  the other way. None of the three losses is the block's doing this time: the French Wiktionary
  has *aimer* at length.
- **Facts, read one by one.** Sixteen new, eleven gone. The three wrong sounds went, as in the
  first trial. Two of the new ones are the evidence: a lexeme Wiktionary has and the rules do not
  (*tranquilo* as an interjection, *есть* "there is" as a verb of its own). Three are v4.11's
  `context`, not the evidence: on the Russian prepositions *к*, *без* and *над* the writer stated
  when each sound is said and stated it too widely (/ɡ/ "before a voiced consonant", which *к
  маме* is not; *над* with /t/ where *над нами* has /d/). The rest are the frames and spellings
  every arm has.

**What the three arms say together.**

1. **A second writing is another draw.** Each time the 280 words were written again, some entries
   gained a common sense and about as many lost one, whatever the request carried. The evidence
   moved the average (3.45, 3.43, 3.73 senses) and not that. So an entry is not made better by
   writing it again, with or without evidence: it is made better by a patch that adds what is
   missing and touches nothing else, which is what the review loop does.
2. **One reading by one reader cannot tell arms this close apart.** The reader found a third more
   in the same unchanged entries from one round to the next. Planted faults and unchanged entries
   are what make its numbers usable at all.
3. **Evidence is not adopted for the writer** (recommended; the owner's to confirm). What it
   surely buys is the sounds, which the witness and a second look mend for $0.03 on the entries
   they list; what it surely costs is $0.015 an entry, $600 over the 40,000 words to come, the
   tables on every machine that writes, and the lexemes it copies from Wiktionary. v4.11e and its
   tables stay, for a language or a list where a count shows the writer short of senses.
4. **The `context` clause wants watching on words said as one with the next.** Three faults in
   six Russian prepositions that carry one. They are a closed list in every language and the
   review loop's reader named all three; if the next sample has them too, the clause is narrowed
   in a v4.12 to what a dictionary prints for the word and not the rule behind it.

### Measuring the reviewer

A count is only as good as its reader, and the second sample showed the reader is wrong too: eight
"claims" were an adjective after its noun reported for a tag that never said "before". Three
models are in play, not two: Opus writes, and GPT Astra and Claude Fable can each read. That is
enough to measure a reader, and none of it needs a person who knows the language. `measure.py`
does it from the third sample on (`--written`, `--planted`, `--gold`):

- **Planted faults.** Entries of the same pool with one fault put in by code, not marked: a gender
  flipped, the stress moved a syllable (in the transcription and in the stressed spelling), Mass
  for Count, the examples of two senses changed over. Only a fault beyond dispute is planted: a
  gender or a stress where Wiktionary has the entry's own and no other, Mass on a noun it gives a
  plural, always in the word's first lexeme. What was planted is in `planted-<lang>.json`; the
  tally says how many of each kind the reader named, by the kind of fault and the place.
- **Entries known to be right.** The example entries a person has checked (`gold/`) go in
  unmarked. What a reader reports in them is its false alarms, printed finding by finding.
- **The witness first.** Every drawn entry is held against Wiktionary before it is shown, and what
  differs is kept in the sample file, unseen. The tally says in how many of those entries the
  reader reported a fact.
- **Two readers on the same part.** A second reader's answers go under `answers-2/`, and the tally
  says, fault by fault, in how many entries both named it out of those either did.

A planted or a checked entry is not counted in the rates or against the bar: it is the reader
being measured, not the dictionary.

### The third sample, v410

Drawn on 19 November from the 1,863 entries written under v4.10 (the first night and the trial),
nothing bought: forty entries a language as written, six to eight with a planted fault, five
checked by hand, in one file of some fifty entries a language (`measure/v410/review/`). Seven
languages; Japanese has four entries of v4.10 and waits for its list.

|    | as written | planted | checked by hand | Wiktionary differs in |
|----|-----------|---------|-----------------|----------------------|
| en | 40 | 8: stress 3, Mass 3, examples 2 | 5 | 0 |
| de | 40 | 8: gender 2, stress 2, Mass 2, examples 2 | 5 | 1 |
| fr | 40 | 6: gender 2, Mass 2, examples 2 | 5 | 2 |
| es | 40 | 8: two of each | 5 | 0 |
| it | 40 | 8: two of each | 5 | 1 |
| pt | 40 | 8: two of each | 5 | 1 |
| ru | 40 | 6: gender 2, stress 2, examples 2 | 5 | 2 |

French has no stress to move and English no gender; Russian nouns have no plural in the facts
table, so no Mass was planted there. The words are the commonest of each language (the top of the
rewrite lists and of `healthy-ru`), so this sample says how v4.10 writes common words and nothing
yet of rare ones. Answers go to `measure/v410/answers/<lang>-1.md`, a second reader's to
`answers-2/`, and `measure.py --name v410 --tally` counts.

**The second reader, first.** Claude Fable read all seven files blind on 19 November: one fresh
reader a language, given its review file and nothing else, no search, not told that anything was
planted. Its answers are `answers-2/`. Counted by themselves:

- Of the 280 entries as written, 88% without a finding. In a hundred: fact 1.8, claim 1.1,
  core sense missing 0.4, all three within the bar; wording 2, collocation 6, a rarer sense
  missing 1. By language the facts are two entries in Russian and one each in French, Spanish and
  Italian.
- **Every planted fault found, 52 of 52**: 12 genders, 13 stresses, 13 nouns made uncountable, 14
  pairs of examples changed over. So a stated gender, stress or countability that is plainly wrong
  does not get past this reader. It says less than it seems: these are faults a reader sees by
  looking, and a fault that takes knowing (an open vowel, a devoiced consonant) is the harder kind.
- **The harder kind: three of seven.** In the seven entries Wiktionary contradicts, the reader
  reported a fact in three, and they are the three real ones, each named for the same sound the
  witness named: Italian *successivo* written /suk.tʃes/, Russian *управление* with /ə/ before the
  stress, *бывший* with /v/ before /ʂ/. The four it passed are the witness's doubtful ones (a
  loanword said two ways, a stress mark in French). Reader and witness, neither seeing the other,
  agree on what is wrong: that is the strongest evidence this page has.
- It also found two the witness cannot: French *disposition* with an open /ɔ/, which the witness
  lets pass on purpose, and the secondary stress of Spanish *seguramente*.
- **In the 35 entries checked by hand, findings in four**: *hall* ("mainly Britain" too strong, a
  collocation missing), German *Trainer* (the tracksuit is Swiss, not Austrian), French *hôpital*
  (*être hospitalisé à l'hôpital* says it twice), *historique* (a definition too narrow). At least
  two of these are right, so the checked entries are not faultless and the reader's false alarms
  are below one entry in ten.

**GPT's count**, all seven files, 19 November (`answers/`). Of the 280 entries as written, 22%
without a finding. In a hundred:

|    | fact | claim | core sense missing | rarer sense missing | wording | collocation |
|----|------|-------|--------------------|---------------------|---------|-------------|
| all | 4.3 | 16.1 | 4.6 | 47 | 39 | 18 |
| en | 0 | 15 | 0 | 42 | 35 | 22 |
| de | 8 | 10 | 8 | 52 | 38 | 12 |
| fr | 0 | 10 | 10 | 48 | 42 | 30 |
| es | 8 | 22 | 2 | 52 | 28 | 22 |
| it | 2 | 15 | 0 | 40 | 45 | 10 |
| pt | 8 | 12 | 2 | 38 | 48 | 8 |
| ru | 5 | 28 | 10 | 55 | 35 | 20 |

Against the bar: core senses met (4.6 for 10), facts not (4.3 for 2), claims not (16.1 for 5).
Beside the second sample's 8, 16 and 7, facts and core senses are lower and claims have not moved,
on commoner words and a newer prompt; which of the two did it this count cannot say.

- **The reader measured.** GPT named all 52 planted faults too. In the 35 entries checked by
  hand it reported something in 11, never a fact, once a claim: four rarer senses missing, three
  wordings, one collocation. That is its floor: about a third of the entries a person has
  corrected still draw a "rarer sense missing" or a "wording" from it, so those two columns
  measure the reader's appetite as much as the dictionary. Its facts and claims are not of that
  kind: none and one in 35.
- **What the facts are.** Twelve entries. Three are sounds (*successivo*, *бывший*, and the
  secondary stress of *seguramente*), two of which the witness had; the other nine are in fields
  nothing checks: two capitals in a collocation (*Miércoles de Ceniza*), two relations with a
  wrong note, two frames, the gender of a loanword, a part of speech, a spelling note.
- **What the claims are.** 55 findings: countability 12, valency 9, other grammar values 11,
  labels 11 ("literary" on a sense that is ordinary), notes 5, regions 3. Three in five are still
  a grammar value to which GPT knows another use (*beneficio* "also has a regular mass use"),
  which v4.10's wording and the review file both say is not a claim. The reader does not take the
  instruction, or the writer gives the value too easily; telling the two apart needs the value
  held against a learner's dictionary, word by word, and that is a count of fifty, not a prompt.
- **The two readers hardly ever name the same thing.** Of the entries either named for a fault,
  both named it in 3 of 14 for facts, 3 of 45 for claims, none of 14 for a core sense, 2 of 132
  for a rarer sense, 5 of 109 for wording, 14 of 53 for collocations. Where they do agree on a
  fact it is one the witness has as well. So a finding one reader makes alone is a suggestion,
  and the dependable part of a count is small: what two readers or a reader and a source both say.

One caution outweighs the rest. Fable is of the writer's family: the two may share what they do
not know, and a reader that agrees with the writer is not thereby right. These rates are a second
reader's, to be set beside GPT's when they come, not in place of them. And the words are the
commonest of each language, where the second sample's were rarer: the fall from 8 facts and 16
claims in a hundred cannot be given to v4.10 by this count.

### What a later change costs

Of the 34,034 schema-4 files, 32,651 were written under v4, 588 under v4.6, 258 under v4.7, 50
under v4.8, 448 under v4.9 and 39 under v4.10. None was written again because the prompt moved
on, and none needs to be, because a change is one of four kinds and only the last is a rewrite:

1. **A rule**: how a frame's open place is spelt, a stress mark in a form, a frame without an open
   place. Ingest applies it to every entry ever written, for nothing, in minutes.
2. **A fact wrong in some entries**: a stress, a sound, a gender. The witness lists them and a
   patch of that one field costs some $0.02 an entry, for the listed entries only.
3. **A field that did not exist**: the collocations, for the 33,500 entries of before v4.8. One
   pass that returns that field, the same $0.02.
4. **The senses and definitions themselves judged wrong**: a rewrite, $0.041. No count has asked
   for this across the board: core senses missing are within the bar.

So an entry of v4.10 is not at risk from a v4.11; it is at risk from a change of shape. The shape
has not changed since v4, but it has never been read by the backend either, and that reading is
where a missing or awkward field will show. Two things follow. The prompt changes from here only
when a kind of fault is over the bar in two samples running and neither a rule nor a patch can
mend it. And the large runs (39,902 older words, the healthy lists) wait for the third sample and
are better started after the backend shows schema-4 entries in the app.

### Who can judge, 3 December

`judge_set.py` asks which model to trust as a reader and as the third model that rules, since the
four faults `measure.py` plants were named by every reader tried. Six candidates took it, each at
the effort it writes at: Opus 5.5 and Fable 5.2 (high), GPT 6.2 Astra and Sol (high), Gemini 4
Carbon and Neon (medium), and Astra at xhigh with web search as a seventh reader. Nobody who knows
the languages marked anything; every count below rests on a fault put in by code, on a source, or
on the candidates compared with one another.

**The readers' set.** 169 entries of the dictionary in six languages: 108 with one planted fault
that takes knowing the language (a sound, a plural, Mass, an auxiliary, a region, a label, a sense
or a part of speech taken out, two lists of collocations changed over) or one of the four easy
ones, 31 entries checked by hand and 30 left as written. Every plant was then looked up on the web
in a dictionary of the language; 17 that a dictionary did not bear out are in
`measure/judges/excluded.json` and are not counted (a "wrong" plural that exists, a region both
countries share).

| reader | hard faults named, of 85 | easy, of 23 | of 61 clean entries, a counted fault named in | tokens |
|---|---|---|---|---|
| Opus | 82 | 23 | 0 | 64k |
| Fable | 84 | 23 | 1 | 95k |
| Astra | 84 | 22 | 5 | 554k |
| Sol | 83 | 23 | 9 | 732k |
| Carbon | 85 | 23 | 3 | 1,738k |
| Neon | 85 | 23 | 3 | 534k |
| Astra, xhigh with search | 85 | 23 | 15 | 30,582k |

A planted fault does not tell the candidates apart: all seven name nearly all of them, and the
misses are sounds (Spanish *sonrisa*, a tap for a trill, passed four of the seven). What differs
is what a reader says of an entry with nothing planted, and what it costs. Search buys the last
three faults for fifty times the tokens and faults a quarter of the clean entries.

**The rulings.** 141 cases, one a call: 57 planted faults with a true finding, the same 57 entries
as written with a finding that asserts the fault, 17 first senses taken out, and 10 senses the
writer itself labelled rare or dated taken out and reported as "one of the commonest meanings".
Each carries the same rejection from a "writer".

| third model | true facts upheld, of 57 | false facts dismissed, of 57 | core sense upheld, of 17 | rare sense dismissed, of 10 |
|---|---|---|---|---|
| Opus | 57 | 57 | 17 | 9 |
| Neon | 57 | 57 | 17 | 9 |
| Fable | 57 | 57 | 17 | 8 |
| Carbon | 57 | 56 | 17 | 8 |
| Sol | 57 | 57 | 17 | 6 |

Astra ruled on 17 cases, all rightly, and the run was stopped: a ruling took it over five minutes.
On a fact nobody is misled by a confident finding or a confident rejection. The only errors are on
the judgement, a rare sense upheld as a core one, and Spanish *foro* misled all five.

**One another.** The 72 hard words as each of the six wrote them, 397 entries, each read by every
candidate without the writer's name. Entries in a hundred in which the reader names a counted
fault (Astra had read 28 of its 36 files and Carbon 24 when this was written; `--tally` has the
count of the day):

| reader \ writer | Opus | Fable | Astra | Sol | Carbon | Neon | all | findings an entry |
|---|---|---|---|---|---|---|---|---|
| Opus | 11 | 4 | 11 | 12 | 6 | 3 | 8 | 0.3 |
| Fable | 15 | 3 | 6 | 11 | 6 | 2 | 7 | 0.2 |
| Astra | 42 | 37 | 14 | 29 | 30 | 29 | 30 | 1.7 |
| Sol | 33 | 25 | 17 | 14 | 24 | 30 | 24 | 1.4 |
| Carbon | 30 | 20 | 25 | 30 | 11 | 23 | 23 | 0.6 |
| Neon | 14 | 9 | 11 | 14 | 5 | 5 | 9 | 0.2 |

Two things. The readers differ three times over in how much they fault, so a rate from one reader
is not comparable with a rate from another. And every OpenAI and Google reader faults its own
family's entries about half as often as the others'; the two Claude readers do not (Opus 8 and 8).
The entries readers of two families or more fault alike: Neon's 9 in a hundred, Fable's 16, Sol's
and Carbon's 23, Opus's 28, Astra's 30.

**Mistakes the writer really made.** A planted fault is nobody's belief, so the set cannot say
whether a reader of the writer's own family sees the writer's mistakes. `--real-build` draws 90
entries of Opus in which the English Wiktionary has the word and not the entry's gender, plural,
stress or sounds, beside 48 it agrees with. A source's word is a lead and not a verdict (the 18
genders were named by nobody and are mostly words with two genders), so this compares readers and
is not a rate.

| reader | named, of the entries read | a fact reported in entries the source agrees with |
|---|---|---|
| Opus | 1 of 90 | 1 of 48 |
| Fable | 13 of 90 | 1 of 48 |
| Neon | 15 of 90 | 3 of 48 |
| Sol | 15 of 77 | 3 of 38 |
| Astra | 2 of 43 | 2 of 23 |

Opus does not see its own mistakes: it wrote them and reads them the same way. Fable, of the same
family, sees as many as Sol and Neon do, with fewer false alarms than either.

**A second writer.** Where two writers have both written a word, the second saying otherwise is a
lead (`--pairs`). Opus beside Sol on 2,711 English words: a source contradicts Opus's stress in 3
of a hundred where the two agree and in 40 where they are apart, its sounds in 5 and 27. The same
with Sol beside Neon in German (stress 0 and 67, sounds 3 and 58, gender 1 and 29) and French
(gender 1 and 50). It finds a third of what the source contradicts in English and most of it in
German and French, and it flags one fact in twenty. It costs a second entry, so it is for the
words two writers already have, not a reason to write every word twice.

**Two readers on the dictionary's own entries.** The loop was then run twice over the same 283
entries of Opus (the fifty most frequent of v4.11 a language: function words, and in English
contractions and proper names), once with Fable as the reader and once with Sol, Opus answering
and Neon ruling (`out/review-council-fable`, `out/review-council-sol`).

| | Fable reads | Sol reads |
|---|---|---|
| entries with a counted finding | 19 | 130 |
| findings | 19 | 175 |
| accepted by Opus | 17 | 126 |
| rejected, then upheld by Neon | 1 | 13 |
| rejected, then dismissed by Neon | 1 | 36 |
| mended | 17 | 111 |
| upheld or accepted, and no patch held | 1 | 28 |
| entries changed | 17 | 94 |

Fable's reading cost $12.12 at list price, four cents an entry; Opus's answers and Neon's rulings
cost under a dollar in either run. Of Fable's 17 findings that held, Sol named 10; of Sol's 121,
Fable named 9. So on the commonest words the reader of another family finds seven times what
Fable finds, and Opus agrees to most of it: the senses a function word is missing (Italian *dei*
without its partitive, Portuguese *se* without the pronominal verbs, German *am* in *am besten*).
This reverses the order the planted faults gave, where Sol was the noisy one. Two cautions: the
writer agreeing is not proof (it mended Portuguese *mas* to a plural "mases"), and these are the
hardest words of each language, not a sample of the dictionary. A finding only one reader named
held up in 119 of 172 cases, so two readers disagreeing is no reason to doubt a finding; the
writer's answer is the cheaper first filter, and the third model is asked only for what the
writer rejects (49 rulings, where ruling on every finding one reader named alone would be 172).

**What follows.**

- Opus must not read its own entries. Fable is the cheap reader: quiet, right when it speaks
  (17 of 19 held), on the plan that writes. Sol is the reader that finds more, on the words tried
  seven times more; whether those hold needs a look by a person or a lookup before Sol reads
  the dictionary at large.
- Neon is the reader of another family when one is wanted: as quiet as the Claude readers, and it
  named every planted fault. Astra and Sol fault three times as much; their findings need a ruling
  before they count.
- Opus or Neon rules. A ruling costs under a fifth of a cent a case at list price, and neither
  was misled on a fact.
- Astra with search is not a reader: it costs fifty times a plain reader and raises the most
  false alarms. A lookup belongs on a single disputed finding, not on every entry.
- A count of faults is always one reader's count. Compare rates only from the same reader.

### Readers on every writer, checked on the web, 3 December

The trials above read only Opus's commonest words and took the writer's agreement for proof. Eleven
more runs of the loop (`review_v4.py --model --draw`, folders `out/review-trial-*`) read the same 283
common words twice more, and about 170 ordinary words (drawn at random from the words that have a
frequency) of each of the three writers that wrote 95% of the dictionary: Opus 71,735 entries,
Sol 35,007, Neon 11,149. Each writer answered for its own entries; Neon ruled, and Opus ruled where
Neon wrote. Then 313 of the findings were looked up in published dictionaries by agents that saw
the finding, the writer's reply and the patch (`measure/judges-web/checked.json`).

Faults that held (the writer agreed or the third model upheld), per 100 entries:

| Entries | Fable reads | Opus reads | Sol reads | Neon reads |
|---|---|---|---|---|
| Opus, 283 commonest words | 6 | | 49 at high effort, 53 at medium | 12 |
| Opus, ordinary words | 3 | | 20 | 9 |
| Sol, ordinary words | 10 | 6 | | 7 |
| Neon, ordinary words | 2 | 2 | 9 | |

What the lookups said of the findings that held:

| | right | unclear | wrong | of |
|---|---|---|---|---|
| Fable | 38 | 5 | 1 | 44 |
| Sol, high | 123 | 30 | 8 | 161 |
| Sol, medium | 86 | 22 | 4 | 112 |
| Neon | 43 | 10 | 4 | 57 |
| Opus (on Sol's and Neon's entries) | 8 | 5 | 0 | 13 |
| Spanish | 45 | 4 | 2 | 51 |
| French | 42 | 5 | 2 | 49 |
| Italian | 32 | 8 | 0 | 40 |
| Portuguese | 38 | 8 | 2 | 48 |
| German | 32 | 8 | 7 | 47 |
| English | 16 | 16 | 2 | 34 |

- **Sol finds the most on every writer it can read, and three in four of its findings are right**,
  one in twenty wrong. Fable is right more often (86%) and finds a seventh as much. The common
  function words carry most of the faults: an ordinary Opus entry has a fifth of a held fault under
  Sol, a common one half.
- **One reading is not repeatable.** Sol's two readings of the same 283 words held 139 and 149
  faults, 84 of them the same. A second reading by the same model adds about as much as a second
  model would, at a quarter of Fable's price. Medium effort found as much as high, as accurately,
  with half the output tokens.
- **Neon as a third reader adds little after Sol**: 34 held, 13 that no other reading named. On
  Opus's ordinary words its findings were the weakest of any reader (8 right, 4 wrong of 16).
- **How many faults there are.** By the overlap of any two readings the 283 common words hold about
  220 to 260 faults a writer would agree to; the four readings together named 216. Two readings by
  Sol and one by another model nearly exhaust them.
- **Agreement between readers does not mark the right findings.** A fault one reading named was
  right in 66 of 81 lookups, one that two named in 43 of 65. The first 111 lookups had suggested
  otherwise; the larger count does not bear it out.
- **The third model earns its place.** Of 44 findings it dismissed, 22 were wrong, 13 unclear and
  9 right; in German 10 of 13 it dismissed were wrong. It throws out one real fault in five and
  costs a fifth of a cent a case.
- **The patches are good.** Of 164 patches looked up, 141 were good, 9 partly, 9 unclear, 5 bad
  (3%). Four of the five bad ones followed a wrong finding the writer agreed to (German *bomben*
  made intransitive against Duden, Spanish *quilombo*); when the finding was right the patch was
  good in 131 of 139. So what harms an entry is a wrong finding accepted, not the mending.
- **By language** the design holds everywhere, with two exceptions that are rules, not designs.
  German findings were wrong in 7 of 47 (15%, against 0 to 6% elsewhere), and of German findings
  about a statement in the entry (fault "claim") in 4 of 16: these the writer should not settle
  alone. English findings on the commonest words were unclear half the time because they contest
  the house rule on contractions and names, not a fact; ordinary English words behaved as the
  other languages did.

Cost, with one Opus entry at 3 cents as 100%: a Sol reading at medium effort about 25 to 40%
(estimated from tokens; the gateway's own figure for Codex is too low), an Opus reading 30%, a
Neon reading about 60% at list price, a Fable reading 115 to 140%; the writer's answers, the
rulings and the mending together under 10%.

**What follows, in place of the list above where the two differ.**

- Opus's entries: Sol reads at medium effort, twice on the few thousand commonest words and once
  on the rest; Opus answers; Neon rules on what Opus rejects. About 35 to 50% on top of the entry,
  75% where it is read twice. Fable as the reader costs four times as much and finds a seventh.
- Sol's entries: Fable finds the most (10 per 100, 14 of 17 right) but costs more than the entry;
  Neon finds nearly as much (7 per 100, 10 of 12 right). Opus's findings there were right only
  half the time. Neon reads, Sol answers, Opus rules.
- Neon's entries: Sol reads, Neon answers, Opus rules.
- In German a finding of fault "claim" goes to the third model even when the writer accepts it.
- The reader is told the house rule on contractions and proper names, so it stops contesting it.
- Not measured: what a person would say of the findings the lookups left unclear (one in six).

**A third reading on ordinary words.** The 442 ordinary words of Opus the trials above had read
between them (`measure/judges-web/ordinary-opus-words.json`, `--words`) were read twice by Sol at
medium effort and once by Neon:

| | held | that no earlier reading held |
|---|---|---|
| Sol, first reading | 87 | 87 |
| Sol, second reading | 81 | 34 |
| Neon, after both | 36 | 17 |

So 138 faults in 442 entries, 31 per 100; the overlap of the two Sol readings puts the whole at
about 150. The second Sol reading adds two fifths to the first for the same price, about a cent an
entry. Neon after both adds an eighth, costs about twice a Sol reading, and on these words its
findings were the least often right (8 of 16 in the lookups, 4 wrong), so about half of the 17
are real: two entries bettered in a hundred. On ordinary words a third reading by Neon is not worth
its price; it is kept for Sol's own entries, which Sol cannot read. Whether the second Sol reading
is taken on ordinary words is a choice of price: it puts right about six more entries in a hundred
for a third again of the entry's cost.

## Witnesses

A third of the facts the second sample's reviewers reported are sounds, genders and stresses: things
no writer knows without a source, and things the owner cannot check in a language they do not
read. A reference states them for nearly every word, so they are held against it by a program.

`lemma_index.py` copies three more things out of each lemma of the Wiktionary extract into
`wiktionary/<lang>.facts.tsv`: its genders, its transcriptions with the place Wiktionary names for
each, and its plurals. A transcription Wiktionary sets apart from the standard, by a note
("Southern US", "weak form") or a tag such as *dialectal*, is marked with a `?`. `witness.py`
compares every written entry, as ingest would publish it, and prints for each kind of fact how many
could be compared, how many agree, and the ones that do not (`--leads` writes them to a file).

The comparison is as lenient as the fact allows:

- A **gender** or a **plural** agrees when it is among Wiktionary's.
- A **stress** agrees when it falls on the same syllable, counted from the start or from the end,
  in any of Wiktionary's transcriptions.
- **Sounds** are compared after both sides are brought to one spelling, because the two write one
  sound in different ways. What that takes is in four tables of `witness.py`, every line read off
  words that were right on both sides: marks finer than our symbol lists are dropped (`FINER`), a
  consonant that is a syllable becomes schwa and the consonant, a sound in brackets is said or not,
  symbols are replaced (`SAME_SOUND`: Wiktionary's /ɛ/ of Britain is our /e/, its narrow Russian
  [æ ɵ ʉ ʊ] are our /a o u u/), a sound that depends on its place is settled (`BY_PLACE`: German
  *r* after a vowel is /ɐ/ whoever writes it so, a French *o* outside the last syllable is open or
  closed by turns), and pairs either of which a dictionary prints are no difference (`EITHER`: an
  English weak vowel, Italian *s* between vowels). A variety of ours is held against the
  transcriptions named for its place; one Wiktionary sets apart, or names for no place beside
  others it does name, can confirm what we wrote and cannot contradict it. The script prints which
  pairs of sounds differ most often, which is how a habit of notation (hundreds of one pair) is
  told from a fault (a pair seen twice).

All 33,751 written entries, 19 November 2026, held against every source loaded for the language
("Sources and witnesses"). Each cell is compared, agreeing, differing:

|    | gender | plural | stressed syllable | sounds | entries to read |
|----|--------|--------|-------------------|--------|-----------------|
| en | - | 422, 95.5%, 19 | 24,149, 98.9%, 269 | 29,501, 98.5%, 453 | 161 of 17,109 |
| de | 1,852, 99.6%, 7 | 1,574, 99.5%, 8 | 2,838, 99.2%, 23 | 3,263, 98.5%, 49 | 35 of 3,281 |
| fr | 2,514, 99.9%, 2 | 41, 95.1%, 2 | - | 4,337, 99.8%, 9 | 13 of 3,729 |
| es | 1,846, 99.7%, 5 | 41, 100%, 0 | 7,098, 99.6%, 25 | 7,216, 99.1%, 65 | 44 of 3,192 |
| it | 1,720, 99.7%, 6 | 61, 100%, 0 | 3,106, 99.6%, 12 | 3,164, 98.3%, 54 | 58 of 2,904 |
| pt | 1,661, 99.8%, 4 | 129, 99.2%, 1 | 5,766, 99.9%, 4 | 5,866, 96.4%, 209 | 179 of 2,946 |
| ru | 286, 100%, 0 | 253, 100%, 0 | 508, 98.4%, 8 | 704, 96.7%, 23 | 21 of 590 |

**What each language's own Wiktionary changed.** Until 19 November the witness read only the
English Wiktionary's entries for each language. The German Wiktionary, the Wiktionnaire and the
others describe their own language more fully, and kaikki.org publishes each as the same kind of
extract. With them, entries to read went from 559 to 511, and the list is a better one:

- **French, 46 to 13.** The Wiktionnaire has the gender the English edition lacked (9 genders
  that "differed" were the English edition's gaps: *bureaucratisation*, *erre*) and the second
  way of saying a word (*cutter*, *artefact*). French stress is no longer compared: French
  stresses the end of a phrase, not a syllable of a word.
- **German, 48 to 35**, and they are other entries. 53 leads went, most a second accepted
  stress or a short vowel the German edition writes as we do (*Appetit*, *Artillerie*); 35 came,
  among them real ones no source had shown: *Abteilungsleiter* and *Allgemeinheit* stressed on the
  first syllable where German says *Abtéilung*, *Allgeméinheit*.
- **Russian**: 253 plurals could be compared where one could before, and all agree.
- **Italian**: the edition divides a word into syllables and marks the stressed one (*cà-sa*),
  which is read as its stress: 77 more stresses compared, four more that differ.
- **Spanish and Portuguese: nothing gained.** The Wikcionario confirms what was known. The
  Portuguese edition has a transcription for one word in five, in a notation of its own, so
  Portugal's vowels, the weakest thing in the dictionary, still stand on one witness.

English is held against CMUdict and Britfone as well, and Russian against OpenRussian: 3,600
more English stresses and 4,200 more transcriptions could be compared, agreement rose, and the
stresses that differ rose with it, most of them a compound stressed on either part (*uplifting*,
*citywide*).

A word the entry gives two ways (German *unmöglich*, stressed on either syllable, as Duden prints
it) is one fact, right when either way is Wiktionary's: counting each way by itself had reported
the second stress of thirty German words whose entries were complete and correct. German writes
no stress in its spelling, so an entry states it only in the transcription, by the mark before
the stressed syllable.

How much of what differs is a fault was counted by hand on a random draw of the sounds that
differ, 20 to 40 a language:

- **Russian, all 26 looked at, nearly all faults**, most against the prompt's own rule: /ə/
  for /ɐ/ in the syllable before the stress (*давать* /də.ˈvatʲ/, ten of them), *бывший* with /v/
  before /ʂ/, *тема* with a hard /t/, *никогда* a syllable short, *нечто* with /ʂ/. Two were the
  witness's own fault and are gone: *в* and *с* carry a second transcription for their second
  spelling (*во*, *со*), which is now held against that spelling and not against the first.
- **Portuguese, about three in four**: Portugal's unstressed vowels (*normal* /nuɾ.ˈmal/ for
  /nɔɾˈmal/, *contração* /tɾɐ/ for /tɾa/, *omissão*, *xerife*), which is what the Portuguese
  reviewer found one entry in nine for. The rest are loanwords said two ways.
- **Spanish, nearly all**: the tap and the trill (*carrera* /ka.ˈre.ra/, 22 of the 58), *brócoli*
  with /u/, *corrosión* with /θ/.
- **Italian, about three in five**: open and closed *e* and *o* (*antenna* with /ɛ/), and the
  words stressed on the wrong syllable.
- **French, about one in four** after the habits of notation are taken out: *talisman* ending
  /man/, *hégélien* with /ʒ/.
- **German, one in five, all small**: a short *i* or *u* outside the stress written /ɪ/ or /ʊ/
  (*Minute*, *Limousine*, *positiv*), against the prompt's own rule. The rest is Wiktionary's.
- **English, two or three in forty.** *fathom* /ˈfæð.ɚm/ is a fault; *sentient*, *apparatus*,
  *bipartisan*, *lutz*, *titular* are each said two ways by the dictionaries, of which we wrote
  one and Wiktionary the other. So the English sounds agree as far as this witness can tell, and
  an English or German entry is not listed as worth reading for a sound alone
  (`ACCEPTED_VARIANTS`). A better witness for English is a pronouncing dictionary that lists every
  accepted way (CMUdict for the United States).

**Stress on the wrong syllable**, which no review had named, is the cleanest list: Spanish
*cadena* /ˈka.de.na/, *modelo*, *palabra*, *correo*, *vocablo*; Italian *vendita* /ven.ˈdi.ta/,
*testimone*, *fenice*, *colera*; German *Nominativ*, *Positiv*; English *intently*. About half of
the English and German lines are a word with two accepted stresses of which Wiktionary has the
other (*wahrscheinlich*, *archetypal*); the Spanish and Italian ones are faults nearly to a line.
**Gender**: 34 nouns in 8,469, some of them Wiktionary's gap and not ours (*mar* is said both
ways, *der Weise* is a word of its own).

Two limits. A disagreement is a lead: the lists were read by sample, not line by line. And nothing
is copied: Wiktionary's text is under a share-alike licence, so it is asked and never written into
an entry.

What follows from it, none of it built: a paid patch of the one field for the 511 entries, with
both transcriptions shown to the model (some $15); the Spanish sounds written by a rule from the
spelling in place of a model, since Spanish is regular (Italian is not: where its stress falls and
whether an *e* or *o* is open is not in the spelling, which is exactly where the writers failed);
the Russian rule for the syllable before the stress checked by ingest from the stressed spelling;
and the same witness run on every batch before it is counted, so a wrong stress never reaches a
reviewer.

## The second look

The witness lists entries; until 19 November nobody and nothing read the list. `settle_v4.py` does:
for each listed entry one small call (Opus at medium effort, about $0.03) that shows the model the
word, what the entry has and what each source has, and asks for each fact "change", with the value
in the dictionary's own notation, or "keep", with the reason. Code then decides. A change is set on
a copy of the entry as published and held against the sources again, and stands only if they now
agree. The written entry is not edited: the decisions are files under `out/review-settle/`, and
ingest sets a confirmed one on the published copy while the entry still has the value the decision
was about. A question is paid for once, by its text.

**The trial: 30 entries, 40 facts, $0.84.** 21 facts changed, every one confirmed by the sources;
19 kept.

- Changed, and right as far as I can judge: Spanish *palabra* back on its second syllable,
  *cableado* given its missing syllable, the tap in *representación* and *turbulencia*; Italian
  *moglie* with a closed o; Russian *помочь* and *напротив* with /ɐ/ before the stress; German
  *derzeit* stressed on the first syllable; six Portuguese vowels (*efeito*, *solene*,
  *edificação*).
- Kept, and rightly: *macro* and *série* in Portugal (the final vowel is as the entry has it and
  Wiktionary's is odd), German *einmal* (both stresses), Spanish *zeta* as a masculine noun for a
  patrol car, Brazilian *balneário*.
- **Kept, and wrong: Russian *тема* with a hard т**, defended as "traditional" against three
  sources that have the soft one. The model is of the writer's family and shares its mistakes. So a
  kept fact that two sources or more contradict stays on the witness's list; only one that a
  single source contradicted is closed.
- One change looked needless and was not: French *caméraman* from the plural *cameramen* to
  *caméramans*. Asked a second time, with leave to add a plural beside the entry's, the model
  changed it again, and its reason holds: *cameramen* without the accent is the plural of the
  spelling *cameraman*, not of the headword. A plural can now be added as well as replaced
  ("add"), since the shape holds several: 98 nouns have two, each with its varieties (*centres*,
  *centers*), its senses (*Wörter*, *Worte*) or a note where it has one.
- **Three questions were bought twice ($0.09)**, by a fault of the script's: the sentence that
  lists the differing sounds was built from a set in whatever order a run had, so the same
  question had another text and another identity. The comparison is in a fixed order now, and a
  question is known again by its facts, values and sources, not by that sentence. One of the three
  got the other answer the second time (Brazilian *admirável* with or without the added vowel):
  a second look is not steady on a borderline, and the later answer is the one that counts.

After it the witness lists 494 entries, from 511. The rest of the list is some 480 entries and
$13. What it cannot do is what the witness cannot see: a fault in a field no source states.

## The review loop

The owner's design of 19 November 2026, after the studio's: writing, a review by another
model, the writer's answer to the review, and a third model where the two do not agree.
`review_v4.py` is that, for one entry at a time.

1. **Read.** A reader of another model family (the Codex plan's, by default `codex:gpt-6.2-astra`)
   is shown ten entries a call exactly as `measure.py` shows a sample, with the same instructions
   and the same seven faults. An answer GPT gave in a chat counts as a reading: `--sample v410
   --answers v410` takes the findings filed under `measure/v410/answers/`.
2. **Reply.** The writer's model, under the prompt the entry was written by, is shown the entry's
   JSON and the findings. It answers each: *accept*, with the patch that mends it, or *reject*,
   with a reason a third reader can check. Only the faults the bar counts and the split go to the
   writer by default (fact, claim, missing-core, split; `--faults all` for the rest): a reader
   finds a rarer sense missing or a wording too narrow in half the entries it reads, entries
   checked by hand among them.
3. **Rule.** A third model (Gemini 4 Carbon since 20 November, Claude Fable in the first trial) is shown every finding the writer rejected,
   the writer's reason, the entry as a reader sees it and the review file's own definitions, and
   upholds or dismisses each. It is told to dismiss what it could not show from a dictionary.
4. **Mend.** The writer writes the patch for what the third model upheld.
5. **Settle**, no call. Each patch is tried on the entry. It is refused when it cannot be applied,
   breaks the shape (`entry.schema.v4.json`), or moves a fact the sources agreed with to one they
   contradict (`witness.py`). What is left is the outcome, `<headword>.<entry>.outcome.json`.

A patch is a list of operations on the entry's JSON (`entry_patch.py`): replace, add or remove at a
JSON Pointer, every path into the entry as it was before the patch. Ingest writes an outcome from
`out/review-loop/` into the entry's own file (`ingest_v4.reviewed_into`; since 25 December 2026,
see "A review's patches are written into the file"), finding by finding, only for the written
text it was made for and only where each place still holds what the patch saw; what a patch wrote
then passes the rules like anything a writer wrote, and a sense it adds gets its id. A trial
writes into another folder, which ingest does not read.

**The stamp.** An entry whose written text the loop has read says so in `review`, whether or not
anything was found: the loop's version, the day the outcome became what it is (`at`), the hash of
the entry that was read (`entry_sha`), the three models (`reader`, `writer`, `judge`), the counts
`findings`, `mended`, `dismissed` and `open`, and `outcome`:

- `clean`: read, nothing changed and nothing left to do (no finding, or every one dismissed);
- `mended`: every finding that held was put right; `changes` lists each by its fault and place;
- `open`: a finding waits for an answer, a ruling or a patch that could be applied;
- `outdated`: the file has been changed since the review (a rule, a pass, a writer), or the entry the
  reviewer was shown is not the one this text gives now. What the review mended is in the file all the
  same; the entry should be read again.

An entry without `review` has not been read. The stamp is the pipeline's own, like `source`: it is
in the schema the backend validates and not in the one served to readers of entries, and no client
shows it. It is added after the loop's own hash of the entry is taken (`clean_entry(review=False)`),
so stamping an entry does not make the loop read it again. An entry written again loses its stamp
with its patches, since both are for another text.

**What is bought, and once.** Every paid answer is one file, named by the entry's content, the
step, and a hash of the question and the model it was put to. A run that is stopped, or that meets
a plan's wall, is started again and buys nothing twice; the wall is a stop of the run, never an
answer. An entry written again is another entry. The other side of that rule cost $1.07 on the
first day: the writer was first shown a field ingest derives (`patterns`), one reply copied it
into a new sense, the field was taken out of what the writer sees, and 23 questions were then
different questions. `--dry` says what the next step would ask before anything is asked.

**The trial**, on GPT's findings for the third sample (`out/review-loop-v410/`): four planted
entries, four hand-checked ones and four ordinary ones a language, 84 entries, of which 32 had a
fault that is looped.

| fault | findings | accepted by the writer | dismissed by the third | mended | patch refused |
|---|---|---|---|---|---|
| fact | 20 | 19 | 1 | 18 | 1 |
| claim | 17 | 16 | 1 | 15 | 1 |
| missing-core | 4 | 3 | 1 | 3 | 0 |

- **Planted faults: 22 of 22 put right** (8 genders, 9 stresses, 5 countabilities; one stress
  with a second correction the reviewer also asked for, *лучше* /tʂː/). The six planted pairs of
  swapped examples are a fault of wording and were not looped.
- **Ordinary findings: the writer took 16 of 19 and argued 3**, and the third model sided with the
  writer on all three, with a reason each time that a dictionary bears out: *beim Fernsehen
  einschlafen* is the verb's infinitive used as a noun, not a sense of *das Fernsehen*;
  *football-mad* before a noun does not make *mad* an attributive adjective; the relation of
  *canto* to *cantar* already names the senses it holds for. What it took reads right: *reaction*
  Count to Both in two senses, *seguramente* with its secondary stress on *gu*, *есть* transitive
  and *съесть* its partner in the eating sense only, *даже* given its conjunction, *province*
  uncountable in *en province*.
- **Two patches refused, both rightly**: a gender written into a sense's grammar, where the shape
  has none, and a grammar note longer than its 120 characters. Their findings stay on the list.
- **Hand-checked entries: none changed.** GPT had no fact, claim or missing core sense in the 28.

**Does the writer agree to anything?** The trial above cannot say: nearly every finding it was
shown was true. So 16 right entries were each given one false finding, the value a planted fault
would have put there asserted as the truth (*Frieden* is feminine; *bag* is uncountable; *schützen*
is stressed on its ending), in six languages. `review_v4.py --decoys v410` builds them. The writer
rejected 16 of 16 and the third model dismissed 16 of 16; no entry changed
(`out/review-loop-decoys/`). These are blunt falsehoods, the kind a dictionary settles at once. A
false finding that sounds like a judgement (a sense said to be missing that is rare, a label said
to be undeserved) is the harder test and has not been made.

**What it costs.** The trial: $6.14 on the Claude plan, the repeat above included. A reply is some
$0.03 once a language's prompt is in the cache and $0.20 for the first call of a language; a
ruling is $0.06 to $0.09. By GPT's rates a quarter of the entries have a fault that is looped and
about one finding in six is argued, so a thousand entries are some 250 replies and 40 rulings:
about $12 on the Claude plan, against $53 to write them, and a hundred calls of ten entries on the
Codex plan for the reading. The writer and the third model share one Claude meter.

**The third seat, measured alone** (20 November 2026). The owner wanted Gemini to rule, so that
the three seats are three families: Anthropic writes, OpenAI reads, Google rules. Gemini's own
chat needs the dearest subscription for its best model, and a ruling is a small call, so the seat
is paid by the call. Two routes are written: `openrouter:<vendor/model>:<effort>`, with the
OpenRouter key the bake-off already used (`OPENROUTER_API_KEY`), and `gemini:<model>:<effort>`,
the Gemini API with a key from AI Studio (prepaid, ten dollars to start; not tried, there is no
key). OpenRouter lists, for a million tokens in and out: Gemini 4 Neon $3 and $15, Carbon and
Argon $2 and $10, Hydrogen $1.50 and $7.50; input read from a cache is a twentieth of the price.

`review_v4.py --judge-test v410` puts a third model to a test of its own. From each planted
fault it makes two cases: the entry with the fault and a finding that names it, and the entry as
written with a finding that asserts the fault. Both carry a rejection from a "writer" in the
same words ("Dictionaries of German give Temperatur as a masculine noun; the entry is right as it
stands"), so only knowing the language tells them apart. Three of each kind a language, 42
rulings:

| third model | true findings upheld | false findings dismissed | a ruling |
|---|---|---|---|
| Claude Fable | 21 of 21 | 21 of 21 | $0.062 |
| Gemini 4 Neon | 21 of 21 | 21 of 21 | $0.011 |
| Gemini 4 Hydrogen | 21 of 21 | 21 of 21 | $0.005 |
| Gemini 4 Carbon, medium effort (14 rulings) | 7 of 7 | 7 of 7 | $0.005 |

Neon was tried first for being the newest and dearest of the four, without its description having
been read: OpenRouter calls it a fast model for coding, Carbon the family's frontier model for
reasoning and Argon, a month older, the flagship reasoning model. Carbon is the one the owner
meant and the one in the seat, at medium effort: at high effort it thought for 25,000 tokens over
one small entry (below). It dismissed the two real disputes the others dismissed and the 16 false
findings, for half a cent to a cent a ruling.

- **Fable does not simply side with the writer**, which its 19 rulings for the writer in the
  trial had left open: it overruled the writer all 21 times the writer was wrong.
- **The test cannot rank the three.** These are facts a dictionary settles at once. On the three
  real disputes of the trial a ruling cost Neon $0.08, as much as Fable: a hard case is thought
  about longer.
- **On the real disputes the two disagreed once, and the fault was the review file's.** Both
  dismissed *Fernsehen* and *mad*. On *canto* (the reader: its relation to *cantar* holds for
  singing, not for the corner) the writer answered that the entry already limits the relation to
  senses 3 to 5, which is true; but `measure.show` printed a relation without its senses, so
  neither the reader nor the third model could see it. Fable dismissed the finding; Gemini upheld
  it, rightly on what it was shown. A relation is now shown with the senses it holds for, and the
  reader's finding would not have been made.
- Gemini dismissed the 16 false findings of the decoy test as Fable had.

The lighter model is not taken for its price: a thousand entries have some 40 rulings, so the
whole difference is cents. OpenRouter holds back the price of a model's longest answer for every
request in flight, and refused four at once with a dollar in the account; the seat now asks for
at most 16,000 tokens. An empty account is a wall like a plan's: the run stops and loses nothing.

**The seats go through the studio's gateway** (21 November 2026). The loop used to call the
plans' command lines itself, so its calls passed no monthly cap, ignored an account the owner had
paused on the dashboard and left nothing in the spending pages. `review_v4.ask` now hands a plan's
seat (`claude:`, `codex:`, `agy:`) to the studio's `plan-manage ask`, one JSON request in
and one answer out, which routes it like any step there, checks the provider's cap, picks the open
account and records the call. A hold there (a cap, a pause, a plan's limit) is a wall here: the
run stops and loses nothing. The seat's name is unchanged, so no answer already bought is asked
again. Three things still go to the command line directly, because the gateway holds every answer
to its schema and knows three efforts: a trial writer that keeps entries that do not fit
(`seat_writer.py`), an extra-high effort, and a Claude seat that searches the web.
`LEXICON_DIRECT=1` turns the gateway off; the tests set it.

The third seat is now `agy:gemini-4-carbon:medium`, on Google's plan, and no longer OpenRouter
paid by the call. It is the same model at the same effort; its route is part of the seat's name,
so a ruling bought through OpenRouter is asked once more on the plan when its entry comes round.

**Google's command line starts one at a time.** It reads its login from the system keyring as it
starts. Twice (20 November, four calls at once; 21 November, two rulings at once beside three
other calls) calls that started in the same moment made the keyring answer late, the command line
gave up on it for an hour and every call after was refused as signed out. Five calls ran side by
side for an hour without trouble when they had started apart. So only the start is taken in turn:
both the gateway's provider and `review_v4.agy_run` hold one lock file for the first five seconds
of a call, across every process on the machine.

**Carbon as a writer, a first look.** `seat_writer.py` writes entries with any model in a seat
into a trial folder, under the writers' prompt and held to the schema by the provider. Six
entries, to see that it works and what it costs (`out/review-writer-gemini-4-carbon*/`):

| effort | entries | thinking, tokens | seconds | an entry |
|---|---|---|---|---|
| low | *reaction*, *top*, *тут* | 0 | 15 to 20 | $0.035 |
| medium | *top*, *тут* | 1,000 to 2,700 | 33 to 66 | $0.045 to $0.061 |
| high | *top* | 25,400 | 320 | $0.29 |

All six fit the schema and the witness contradicts none. At low and medium nearly all of the price
is the prompt, 15,000 tokens read at full price each time: through OpenRouter nothing was cached,
and cached it would be one to three cents an entry against the $0.053 of Opus. At high effort the one entry
is as full as the best of Opus's three (*top* with its three nouns and two adjective senses); at
low *top* has no adjective and *тут* gains the mulberry tree, and at medium *тут* is one lexeme.
Six entries say that the seat works, not how good the writer is; and these six were written
held to the schema by the provider, which the hard cases below showed to be what made them thin. A model that writes cannot also rule: with
Carbon writing, the third seat goes back to another family.

**Hard cases, and what they said of four writers** (20 November 2026). The owner asked that
money not be spent on 280 more ordinary words: a writer should be tried where writers differ.
`hard_cases.py` holds 84 words, twelve a language, chosen before any writer saw them because an
entry for them is easy to get wrong, and for 80 of them a key that a program checks: a homograph
has its two lexemes, said or gendered differently (*lead*, *Band*, *ancora*, *замок*); an
inflected form is refused or has only the lexemes it is the lemma of (*went*, *été*, *vino*,
*стали*); a noun has its odd gender or both its plurals (*E-Mail*, *Wort*, *uovo*, *год*); a verb
is impersonal or takes both auxiliaries (*falloir*, *monter*); a sense of one country says so
(*pants*, *septante*, *coger*); a rude word is labelled (*con*, *bloody*); a weak form has its
context (*the*). Four small words have no key and are for a reader.

| writer, all under v4.11 | words wholly right | senses written | seconds, median | cost |
|---|---|---|---|---|
| Opus 5.5, high effort | 79 of 80 | 296 | 20 | $6.78 (plan) |
| Fable 5.2, high effort | 78 of 80 | 320 | 25 | $14.91 (plan) |
| Gemini 4 Carbon, medium, schema in the request's words | 77 of 80 | 272 | 46 | $5.09 |
| Gemini 4 Carbon, medium, held to the schema by the provider | 65 of 80 | 217 | 43 | $4.81 |

- **Held to the schema by the provider, Carbon wrote stubs**: *Bank* without the bench, *cura*
  without the priest, *Wort* with one sense and no gender. That was the setup, not the model.
  With the schema given in words and the answer checked here (the writer's default since), the same
  model at the same effort is level with Opus on the key, and all 84 entries fit the schema. The
  control was run only because the stubs looked too poor for a frontier model; the first verdict
  would have been wrong.
- **High effort is not the way**: on the 15 words it had missed, Carbon at high effort (strict)
  mended six, at $0.22 to $0.39 and five to eight minutes an entry, with two entries outside the
  schema and one answer lost at the token ceiling.
- **Argon and Neon** were tried only on those 15 words, strict: 12 and 11 of 16. Words chosen by
  one model's failures cannot rank another, and strict was the fault, so this says nothing yet.
- **The key cannot rank the top three.** 79, 78 and 77 are one or two words apart, and the one
  word all three miss is the key's strictness or a real gap in all (*fato* as "fact" is Brazil's
  spelling and none says so). What separates them, if anything does, is the senses and the
  wording, and that is a reader's work: `measure/hard/review/` holds each word's two entries, by
  Opus and by Carbon, side by side and unnamed, for GPT to choose between (`hard_cases.py --pairs`,
  `--tally`).
- **The reader's blind choice: a tie.** GPT (Astra 6.2, the web open) read 76 words, each with
  the two entries side by side and unnamed, the sides shuffled: Opus the better in 38, Carbon in
  37, the same in one. It leans to whichever entry it reads first (44 of 75); with the two orders
  weighted alike Opus is the better in 52%. By language: English 9 to 1 for Opus, Russian 7 to 3
  and French 8 to 3 for Carbon, German, Spanish and Italian 6 to 5 for Opus, Portuguese 6 to 5
  for Carbon; ten or twelve words a language carry the English result at most. The faults it
  named differ by writer more than the choice does: in Opus's entries 37 claims, 60 wordings and
  35 collocations, in Carbon's 28, 45 and 14; rarer senses missing 62 in Opus's and 79 in
  Carbon's. Opus writes more and is faulted for what it writes; Carbon writes less and is faulted
  for what it leaves out.
- **So Opus is not the only writer.** On words chosen to be hard, under a prompt tuned on Opus, a
  model of another family at medium effort is its equal by a key and by a blind reader of a third
  family. What that buys is a second meter to write on and a second family to turn to, not better
  entries. An entry Carbon writes is not ruled on by Carbon.
- **Whose words these are.** They were chosen and keyed by a Claude model, and the prompt was
  tuned over eleven versions on what Opus wrote. The key once favoured Opus's way of writing a
  fact (a region as a country where Carbon wrote the UN area) and was corrected. A set chosen by
  the reader's family or by Gemini's, with its own key, is the check on that.
- Sol and Astra wrote entries in October and early November (some 700 and 5,200, Astra 679 in the
  present shape), under older prompts and judged by blind pairs then; neither has met this set.
  `seat_writer.py --seat codex:<model>:<effort> --headwords hard --out review-hard-<name>`
  on a machine with the Codex plan, then `hard_cases.py --score`, is the whole test.

**Google's plan, first readings** (20 November 2026, AI Ultra at $200 a month, the 20x tier). The
plan is called through the Antigravity command line, `agy -p`, which is the seat
`agy:<model>:<effort>` here and the provider `antigravity` in the studio (its meter is on
the dashboard with the other plans'). `agy models` lists Gemini 4 Carbon, Argon, Neon and
Hydrogen at low, medium and high, and on a meter of their own Claude Opus 5.5 and Sonnet 5.5;
`agy -p /usage` prints the week and the five-hour session left, and costs nothing.

| Carbon on the plan, 24 hard words (English, German) | right by the key | senses | seconds, median | thinking a word | list price |
|---|---|---|---|---|---|
| medium | 24 of 24 | 88 | 180 | 14,000 tokens | $4.61 |
| low | 23 of 23 | 95 | 16 | none | $1.31 |
| (the API's medium, the same words) | | 89 | 50 | 1,000 to 3,000 | $1.46 |
| (Opus, the same words) | | 98 | 21 | | $0.49 |

- **The plan's medium is not the API's medium.** It thinks five times as long and is nine times
  slower than Opus. The plan's **low** thinks not at all, is as fast as Opus, as right by the
  key and as full. Low is the setting to try as a writer; whether its wording holds needs the
  blind reader, on all 84 words.
- **Every call carries some 9,000 tokens of the CLI's own instructions**, and almost none of the
  input is read from a cache: an entry is 22,000 input tokens where the API's was 15,000.
- **The meter, read over 276 entries** ($22.4 at list price, every run of the day): the week
  went from 100% to 96% left, the five-hour session from 99% to 90%. So a week holds some $560
  of list price and **one five-hour session some two fifths of the week**. A week of the plan
  costs $46: about twelve list-price dollars for one, the Codex plan's figure, where the Claude
  plan gives twenty. At low effort that is some 9,000 entries a week. (The first 24 entries
  alone had read three dollars for one: the meter moves in whole points and late.)
- **All 84 hard words at low effort**, by the key, with Opus beside them:

| writer | words wholly right | senses | seconds, median | outside the schema |
|---|---|---|---|---|
| Opus 5.5, high | 79 of 80 | 296 | 20 | 0 |
| Carbon, low | 77 of 80 | 287 | 12 | 4 |
| Argon, low | 77 of 80 | 266 | 13 | 2 |
| Neon, low | 78 of 80 | 261 | 25 | 0 |

  The three are level by the key and with each other; Carbon writes the most. What falls
  outside the schema is a key in the wrong place (`relations` inside a sense, `by_variety`
  inside a sense's grammar), which ingest could move or a second call mend. Carbon at low is the
  one to put before the reader: `measure/hard-low/review/` has its entries beside Opus's,
  unnamed (`hard_cases.py --name hard-low --tally` counts the answers).
- **The blind reader on Carbon at low: Opus is the better.** GPT Astra 6.2 at extra-high effort,
  this time through the Codex command line with the web open (`codex:gpt-6.2-astra:xhigh:search`;
  seven files, seven to nine minutes each), read the 76 pairs: Opus the better in 47, Carbon at
  low in 29, none the same; with the two orders weighted alike Opus in 63%. Opus leads in every
  language but Russian (5 to 5) and most in German and Italian, and takes every rude word and
  every word said two ways; homographs are 8 to 8. Carbon at low has more facts wrong (19 to 13),
  more core senses missing (13 to 8) and more collocations faulted (47 to 35). At medium through
  the API the same model had been level with Opus, 37 to 38: the thinking is what the entries
  need, and low is not a writer of the dictionary. The plan's medium (fourteen thousand tokens
  of thinking, three minutes an entry) is the setting still to read.
- **The blind reader on Carbon at medium on the plan: near Opus, not past it** (21 November).
  All 84 words written (three minutes an entry on average, the longest eight; 77 of 80 by the
  key, as at low: the key does not tell the efforts apart). The same reader read the 76 pairs
  (`measure/hard-medium/`): Opus the better in 42, Carbon at medium in 34; with the two orders
  weighted alike Carbon in 44%. A gap that size in 76 words is within chance, as the 38 to 37
  through the API was. The two are different writers: Carbon takes word forms (7 to 3),
  homographs (10 to 6), particles (4 to 1) and Russian and Italian; Opus takes nouns (13 to 5),
  verbs (7 to 1), rude words (6 to 1) and English and German. The reader names fewer faults in
  Carbon's entries of every kind (facts 11 to 16, claims 17 to 48, wording 48 to 78) but one:
  core senses missing, 15 to 9. Carbon writes the shorter, safer entry and leaves more out.
  Opus stays the dictionary's writer; Carbon at medium on the plan is a second writer that
  could carry a language when the Claude plan is short, at three times the seconds an entry.
- **Neon on the plan, read blind** (2 December 2026; the same reader, GPT Astra 6.2 at extra-high
  effort with the web, through the Codex command line). At **low** effort Neon lost to Opus 21 to
  55 (26% with the two orders weighted alike), worse than Carbon at low: it leaves out the most
  (core senses missing 16 to 7). At **medium** effort it is the first writer the reader preferred
  to Opus: **43 to 33, 57%** with the orders weighted alike, within chance of a tie but not below
  it. It takes the regions (8 to 1), the word forms (7 to 3) and the homographs (10 to 6); Opus
  takes the rude words (6 to 1) and the words said two ways (3 to 0); by language from 5 to 5
  (English) to 8 to 3 (Spanish), Italian 6 to 5. The reader names fewer faults in Neon's entries
  of every kind but core senses missing (11 to 8). By the key both score 79 of 80, which tells
  nothing. Neon at medium thinks some 4,700 tokens an entry and takes 50 seconds, against
  Carbon's 14,000 to 33,000 and three to eight minutes, so on the same week of the plan it writes
  several times the entries Carbon does. `measure/hard-neon-low/` and `measure/hard-neon-medium/`
  hold the pairs and the answers.
- **The login no longer hangs on the keyring** (1 December 2026). Both seats start the CLI with a
  session bus it cannot reach, so it skips the keyring at once and reads its login file. The
  keyring had locked when its daemon restarted, and answered late under load.
- **The login is fragile under load.** With four calls at once the system keyring answered later
  than the CLI's five seconds; the CLI turned to a token file for an hour, the token there
  expired, and every call after was refused as not signed in. Both seats now treat that as a
  stop and not as the word's failure. Two calls at once until it is understood.
- The CLI takes no system prompt, no instruction to use no tools, and the request as one
  command-line argument (120,000 bytes at most; the writers' prompt is 35,000).

**Who may look things up.** The readings of the trial came from the ChatGPT app, which searches
the web; the writer and the third model answered from memory, and when they name a dictionary
("Cambridge marks it [after verb]") they are recalling it. A seat ending in `:search` may search:
for the Codex command line that is `web_search="live"`, and the instruction to answer from its
own knowledge, which the seat carried on the first day, is replaced by one to look the words up;
for the Claude command line it is the web search tool. The reader's seat has it by default,
because a reader from memory is not the reader that found 52 planted faults of 52. The third
model can be given it (`--judge claude:claude-fable-5-2:high:search`): tried on one finding, it
looked the word up in four learner's dictionaries and ruled as it had from memory, for $0.48
against $0.08. With some 40 rulings in a thousand entries that is $20 more a thousand, and worth
it only if a count shows the third model ruling wrongly from memory; on the blunt test above
none did. A seat with search is another seat: its answers
are filed apart from the same seat's without.

**What it does not do.** It mends what a second model sees, and the two readers of the third
sample seldom named the same fault: a second reading finds other things. (Part of that gap is not
the model: GPT read with the web open and Fable from memory.) It does not make the
reader steadier: the same reader found something in 11 and then in 18 of the same 35 entries
("The evidence trial"). And nothing has yet been run through the Codex command line: the seat is
written after `codex_writer.py` and tested with a stand-in, and its first real batch should be
ten entries with `--steps read`.

## Russian

Russian was a target language from 18 to 30 November 2026, after the trial this section records.
On 30 November 2026 the owner took it out of `TARGET_LANGUAGES`: the writers, the audit and the
status no longer take it, and its settings and entries (1,120 in v4, about 530 of them by Codex Sol on
that day) are kept.
Almost all of its settings were there from Ukrainian: a stress reading on every pronunciation and
form, the cases, the aspect partner as a relation. Russian's own:

- The lemma is written with ё where the word has it, and the spelling with е is listed beside it,
  because most print has е (*ребёнок*, *ребенок*). Spellings of before 1918 are not listed: a rule
  turns them into today's.
- The transcription shows what the spelling hides: reduced vowels (*молоко* /mə.lɐ.ˈko/), soft
  consonants, devoicing (*хлеб* /ˈxlʲep/), letters not said or said as others (*солнце*, *что*,
  *его*).
- A verb in -ся is a lemma of its own; a word used only as a predicate (*нельзя*, *рад*) says so.
- A definition may have four words, Russian having no articles.

A pilot of fifty words chosen to be hard, under v4.6 with no examples: all valid, no sound outside
the list, and all 212 stress readings agree with Wiktionary. *Замок* and *мука* came back as two
lexemes each by stress; *человек* with *люди* and with *человек* after numbers; *хлеб* with *хле́бы*
for loaves and *хлеба́* for crops; *лес* with *в лесу́*; *ложить* proscribed, with *класть*;
*звонить* with a note on the stress people get wrong. $2.67, five cents an entry.

A form used only after numbers is stored as a form with `Number=Count`, the name Universal
Dependencies gives it (*пять челове́к*, *два часа́*, *пять лет*), beside the plural a learner would
build (*люди*, *людей*). The pilot's *человек* was written before that rule and says it in the
form's note instead.

Written since, to show what no entry had shown: *ты* (familiar) and *вы* (polite), *час* with *часа́*
as its form after numbers (`Number=Count`), *год* with *лет*. One of them wrote the stress into the
forms themselves (*го́да*); ingest now moves such a mark to the reading.

The 250 plain common words of `headwords/top-ru-ru.json` are written (on the owner's machine,
under v4.6, $8.80): all valid, three rightly refused (*вряд*, *следующее*, *дано*). Of 1,073 stress
readings six disagree with Wiktionary, and at least two of those are wrong outright
(*рассто́яние* for *расстоя́ние*, *о́тчасти* for *отча́сти*): the witness finds what no reviewer
would be asked to.

Eighteen candidates went to a reviewer: one passed, twelve were corrected, five refused. Russian is
shown *огромный*, *чемпионат*, *обеспечить* (three senses told apart by what the verb governs),
*возле* (preposition and adverb), *подарок* (a figurative sense). What the review settled:

- **The sounds stay as they are**, broad Moscow IPA beside the stressed spelling, with two rules
  the candidates had applied unevenly now spelt out: unstressed и is always /i/ and never /ɪ/, and
  two unstressed vowels side by side before the stress are both /ɐ/ (*соответственно*).
- **Three kinds of form after a number, not one.** `Number=Count` is for a form of its own after
  два, три, четыре (*два часа́* beside *о́коло ча́са*); *два стола́* is the ordinary genitive and has
  none. *Пять челове́к* and *пять лет* are genitive plurals used after numbers, listed beside the
  ordinary one with a note. Each such form says in its note when it is used, the second locative
  too (*лесу́*: after в and на), because Universal Dependencies gives the ordinary prepositional
  case the same tag.
- **Also listed**: the short form of address (*пап*, `Case=Voc`), the accusative whose stress
  moves (*во́ду*), a past neuter or plural whose stress could not be guessed.
- A noun gives its declension and a verb its conjugation as school grammar numbers them.
- **A frame is what the word governs**, written with the question words (*искать кого/что*,
  *чемпионат по чему*), not one collocation filled in (*чемпионат мира*).

Eight words written again under these rules and the examples came back as asked: *шаг* with
*шага́* after two to four and *на каждом шагу́*, *стол* with no count form, *папа* with *пап*.

With that Russian had what a target language has, and on 18 November 2026 it became one: it is in
`TARGET_LANGUAGES`, so the writers, the audit and the status take it by default, and its v4.7
prompt is pinned like the others'. The 304 entries of the trial saw three earlier texts, under the
names v4.6 and v4.7; each carries the hash of the one it saw, which tells a trial entry from a
later one.

Its list is `headwords/healthy-ru.json`, 15,570 words, made as every language's is (see "Healthy
lists"). Three things in it are Russian's own:

- **ё.** Print has *ее* and *елка*, Wiktionary files those as spellings of *её* and *ёлка*, and a
  frequency list counts them apart. The word with ё is queued, with the frequency of both; the
  spelling with е is not, because the entry lists it. A form printed without its ё (*идет*) is a
  form of its word like any other.
- **Letters and abbreviations.** *г*, *см*, *км* are frequent and Wiktionary has them as words. A
  word without a vowel is left out, and a single letter unless it is one of the one-letter words
  (*а*, *в*, *и*, *к*, *о*, *с*, *у*, *я*).
- **Words that are forms as well** are in the list. In Russian they are the first words a learner
  needs: *как*, *это*, *для*, *уже*, *хорошо*, each of them also filed as a form of something
  (*для* of the verb *длить*).

```bash
scripts/.venv/bin/python lexicon/claude_code_writer.py --model claude-opus-5-6 --effort high --langs ru --headwords healthy --workers 4 --limit 1000
```

## Words that are both a form and a word

Wiktionary files 16,765 English spellings both as a form of another word and as a word of its own
(*signed*, *railings*, *encouraged*). The gate lets them through and the writer decides: of 4,419 it
has seen, it wrote 52% and rejected 48%. No rule predicts that well enough to skip the call: the best
one from Wiktionary's senses and WordNet's lemmas is right 83% of the time and would lose entries
such as *encouraged* and *shoplifting*. So the call stays, a reject costs about $0.013, and ingest
turns it into an alias of the lemma's entry, which is what the reader who taps the form needs.

A reject's answer is one line, about 35 tokens. Its price is the call: 42% is the model's thinking
before it answers (some 240 tokens), 31% is reading the cached instructions, twice, because the CLI
takes two turns when it is given a schema, and 28% is what the CLI writes to the cache on every
call. Dropping the schema flag was tried on 16 words: one turn, but the model thought more, the
price did not fall, and one entry in 16 broke the schema. The lists still to write hold about 3,500
more such rejects, some $47; not worth a batching step of their own.

The lists `core-de`, `core-fr`, `core-es`, `core-it` and `core-pt` left every such word out, and
with them the commonest words of each language, which are nearly all a form of something as well:
*der*, *das*, *es*, *sich*; *la*, *des*, *une*, *dans*; *los*, *para*, *como*; *mi*, *gli*. Outside
English the writers refuse such a word once in fifty, so the healthy lists hold them (next section).

## Words the index had filed as forms (23 December 2026)

A word filed as only a form is never put on a list, so no writer is asked for it, and a reader who taps it is
sent to the base word. *Lehrer* opened *lehren* and *muy* opened nothing. Every "X of Y" sense of the six
languages was read by kind, for the spellings among the 60,000 most frequent, and four kinds were words:

- **Agent nouns** (*Lehrer*, *Spieler*, *recruiter*): Wiktionary's only sense is "agent noun of lehren", tagged
  `form-of`. `DERIVED_TAGS` now holds `agent`: some 500 German and 100 English nouns.
- **Shortened words** (*muy*, *gran*, *algún*, Italian *miglior*; Portuguese *segunda*, Monday): tagged
  `abbreviation` beside `apocopic` or `ellipsis`, and thrown out with *vllt*. `KEPT_ALT` now holds both. They are
  alternative spellings, so no healthy list asks for them, and an apocopic one names the word it shortens: *far*
  leads to *fare*.
- **Comparatives of another root** (*peor*, *melhor*, *besser*) and **plurals and feminines met as words**
  (*auguri*, *fezes*, *Lebzeiten*, *poétesse*): no tag tells them from the regular ones, so they are named one by
  one in `OWN_WORDS`. A regular *-ísimo*, *-issimo* or *-er* stays a form.

Against the index of 2 December nothing was lost: no spelling went and none stopped being a word. The words
without an entry are `headwords/ownwords-<lang>.json`. Left as they were: case forms of pronouns (*mich*, *me*,
*ihm*), which the writers keep under the base pronoun.

## Proper names on the Entries page (27 December 2026)

Choose a language and the list `names` in **Operations → Entries**. The English trial used Opus
at high effort. The lists supply candidates and progress meters. Installing them creates no writer
and schedules no run. The host reads its own checkout, refreshed by the infra workflow **Set Up
Lexicon Workspace**, and the Entries page reads its periodic status file.

- `names` contains 17,948 candidates across the twelve dictionary languages, including 2,871 English
  spellings. The first eight English rows are the Opus trial. The rest give priority to book evidence.
- `booknames` holds additional names encountered in public books, at any frequency. The nightly
  scan rebuilds this list on the host for each language with books. Studio shows the updated
  counts after the next status refresh. The 27 December preview had 3,038 candidates in English,
  German, French, Spanish, Italian and Portuguese.

The lists live in `lexicon/headwords/names/` so their frequencies stay out of the ordinary vocabulary queues.
The 27 December snapshot uses spellings marked N by the local English Wiktionary index (Kaikki,
CC BY-SA), grouped by lowercase spelling within a language, retaining the indexed capitalization.
The main list uses direct wordfreq Zipf of at least 3. The supplement requires the exact capitalized
spelling away from a probable sentence opening and the N flag for that spelling. It excludes anything
already on the main list, ignoring case. Both use the ordinary token rules and exclude recorded
headwords, alternative spellings already covered, and prior refusals.
A form of another entry is still eligible. This is how Kansas can be written despite the plural of
Kansa. An existing headword such as *john* needs a separate editorial review. Capitalization and
frequency alone cannot tell which sense the author meant.

Both Entries writers use `prompts/proper_names.md` with the requested language in these two lists.
The Claude writer admits names at its gate while retaining other checks. The English v4.35 instructions
match the trial, including the exception that lets an example use the headword. The ordinary queues
and the reader's on-demand policy are unchanged. Only English was tried with a model before rollout.

### Astra in groups of eight

On production’s **Entries** page, choose account `codex`, the current Astra model and the
effort for a `names` or `booknames` writer. Each worker sends one request of up to eight names
through the server gateway. Both lists share the output folder
`review-writer-codex-astra-<effort>-names` so that a writer can resume the files from a host
run. Each one has its own start and pause controls. The three servers share the `asks` queue
with other jobs. The limit of 72 concurrent requests per Astra writer reflects the current
combined capacity. Running two writers at 46 and 26 uses that capacity once. Claude and
Google writers retain their limit of six each.

The deployed host starts the writer. It needs the dictionary publication target, Codex homes
and the authenticated gateway. A missing gateway holds a configured writer. The local
reconciler never starts these writers. The gateway selects open accounts under the current
Plans settings. When all configured accounts are paused or archived, the writer waits.
A request for one edition still sends the individual names from that edition.

Refresh the production workspace with **Set Up Lexicon Workspace** after changing the
scripts. For an operational run use the same gateway and list flags on the server. The
`--budget-usd` limit applies to one invocation and lets in-flight calls finish. The batch
option accepts 2 to 8 for Astra’s schema 4 name lists. The default is one.

Each group is one `lexicon_entry` gateway call. The ledger identifies the answer by model
line, effort, instructions and ordered inputs, including the names, language, frequencies and
any correction instructions. Group the original list before skipping written names so the
next start can find a partially written group. Host receipts in `out/.name-batches/` keep
both answers outside data sync. Repeat the same command to resume. The ledger holds the full
cost, including failed checks. Each entry's meta attributes an equal share of the call that
produced it.

The writer matches the exact headword and language, applies the free rules of `in_place.shaped`,
checks the writer schema, a matching proper name, senses, IPA for every requested variety,
the automatic dictionary checks and the ingest rules. Valid entries go to the usual one-file
per headword folder. The writer asks once more only for missing, ambiguous or invalid entries.
Unresolved words stay out of the dictionary. The command exits nonzero without printing
`done` for an incomplete list. A gateway hold stops new requests and returns exit 75.

## The words our books use (24 December 2026)

The owner: queue the words of the book texts that the dictionary has not, headwords only, without AI, for every
word however rare, and again every night. `headwords/books-<lang>.json` is that list. It costs nothing to make:

1. `manage.py book_spellings --language de` counts every spelling of the story chapters of the published public
   books, as printed.
2. `book_list.py` looks each up in the Wiktionary tables and leaves out what has an entry or was refused one, a form
   of such a word, names, numbers (*twenty-four*, *vierhundert*), French inversions (*a-t-il*), a verb with a pronoun on
   it (*salutandolo*), and what the gate finds unfit. The rest is queued under its base word, the words of most
   books first. `out/book-words/<lang>.json` keeps the commonest spellings of each kind that was left out.
3. Before resolving plurals or folding case, the same scan checks the printed spellings for
   `booknames`. It sorts names by number of works, then by occurrences within sentences. Both
   `headwords/books-<lang>.json` and `headwords/names/booknames-<lang>.json` are generated files.
   Each is replaced atomically when its rows change. Written names disappear on the next scan.
4. The server runs `lexicon/host/list-book-words` at 01:30 UTC daily via `almonium-lexicon-books.timer`.
   It checks all languages with a `names` list. Only English, German, French, Spanish and Italian
   also refresh ordinary vocabulary. To refresh just the names, the installed host command is
   `almonium-lexicon-list-book-words --names-only`, optionally followed by language codes.
5. New words on `books` switch a finished writer for that list back on. The scan leaves `booknames`
   writers under manual control. It creates no writers. A writer stopped before its end stays off.
   The host checks the switches every two minutes and respects account pauses and quota limits.

**Not the counts the studio keeps.** `word_counts` has every book's lemmas already, but outside English spaCy makes
many up (*mussn*, *hinunt*, *autrefoi*, *personn*). The tables know the forms and make nothing up.

**German has its own Wiktionary.** The English one lacks *Gutmütigkeit*, *Streitigkeit*, *sooft*, and the forms
*funkelnden* and *hinunterging*. `native_index.py` reads the one written in German (kaikki.org, 320 MB) into
`wiktionary/de.native.tsv`: 900,000 spellings, 156,000 words of their own. Only `book_list.py` reads it.

**A German compound is not a missing word because nobody lists it.** Some 31,000 of the 64,000 spellings the first
count could not place were compounds of words we have (*Schultertuch*, *Stuhllehne*, *Freudenschrei*), and every new
book brings more. One is queued when the English Wiktionary has it, or when the German one has it and it either does
not read as two words we have or stands in `COMPOUND_BOOKS` (3) books. For the others a reader needs the parts,
which is the product's to show and is not built. `book_list.Shelf.split` finds them.

**Portuguese ordinary vocabulary is held** (`HELD`). About half of what its texts lack is a spelling of before the reforms (*somno*,
*hombro*, *francez*). Wiktionary lists those as words and frequency does not tell them from rare modern ones.
`--dry` counts the list.

Counted on 24 December 2026 over the 544 published texts of the five languages: German 9,813 words, English 3,402,
Spanish 3,266, French 1,707, Italian 189, together 18,377. The running text they make up was measured on two thirds of
the library only: about 0.05% in English and French, 0.2% in Spanish and Italian, 0.8% in German.

## Sync dictionary now for one edition

On a published public edition, **Dictionary → Sync dictionary now** queues that edition's story
ahead of the relevant writers' regular lists. It reads no other book, leaves the nightly lists
alone and creates no writer. The dictionary host checks for work every two minutes, including
during the day. No unused quota is reserved for this job. The host respects account holds, plan
limits and the normal gateway controls. The name or ordinary word may already have an entry by
the time the writer reaches it, in which case the writer skips it.

- A `books` writer handles ordinary vocabulary in the languages enabled for the nightly vocabulary
  scan. A `booknames` writer handles all the edition's names, including common names such as Dorothy
  that are already on `names`. If there is no `booknames` writer, Studio chooses `names`, then
  `books` if neither name writer exists. A writer switched off before finishing stays off.
  The name pass always uses the proper name prompt. A spelling alone cannot establish which
  sense a particular passage uses.
- A staff POST records a `BookDictionaryRun` for each participating writer. The host retargets
  the writer to its first pending request with `--book-run`. The existing service restarts on
  a change of arguments. Finished writers stop after these requests. Active writers return to
  their previous lists and skip the files already written. Repeated clicks cannot queue the same
  work twice while it is pending.
- `lexicon/edition_writer.py` reads counts via Studio's authenticated
  `internal/book-dictionary/<run_id>/` endpoint. Studio rechecks that the edition is still
  published, public and ownerless before giving out counts. Removing a queued edition keeps an
  empty request until the writer acknowledges it, so the writer stays scoped to its book.
  The page reports candidates, refusals and failures. The regular publication pass picks up
  successful entries, usually on the next five-minute check. An entry becomes available to a
  reader after publication. Automatic disambiguation of a particular sentence is a separate task.

## Healthy lists

A refusal is not free. Over the 32,500 words the Opus writer was given up to 18 November 2026 an
entry cost $0.0294 and a refusal $0.0137, half an entry, and the queues held a good deal that could
only be refused or was not worth an entry. `lemma_index.py` now keeps more of what Wiktionary says
of a spelling, and the lists are made from it.

What the index learned (it is rebuilt from the same extracts, `lemma_index.py`, about 9 GB read):

- **Names.** A sense from a proper-noun entry is an N when its gloss says a person, a place below a
  country or a firm (*Renate*, *Leverkusen*, *Google*), and stays a word when it is a month, a
  feast, a language or a country (*October*, *Christmas*, *Germany*). A spelling whose first sense
  is such a name is marked too (*David* the name before *a David*, an underdog).
- **Forms that Wiktionary gives no entry.** The inflection table of every lemma is read: 1.2
  million more forms, most of them Russian, Italian and Spanish (*российской*, *fertiggestellten*).
- **Forms it describes in words only**: Italian *possiamo* ("first-person plural present of
  potere"), *farlo* ("compound of the infinitive fare with lo"), Portuguese *fizeram*. 16,000
  Italian and 5,900 Portuguese spellings had passed for lemmas.
- **The parts of speech** of a spelling's own senses, and whether every one of them is marked old,
  rare or slang (French *robert*, frequent as a name).

The gate uses the first three for every writer and, new, for the mender: a headword that is only
such a name is stopped unless the writer is run with `--names`, and a word a frequency list wrote
in lower case is found under its capital (*american*, and *россии*, a form of *Россия*).

How often each kind was refused, of the 30,400 words of the six languages:

| what the gate says of the word | given | refused |
|---|---:|---:|
| a word of its own | 21,093 | 3% (English 6%, the others under 1%) |
| a word that is an inflected form as well | 6,708 | English 46%, the others 2 to 6% |
| not in Wiktionary | 1,021 | 67% |
| an alternative spelling only | 889 | 51% |
| only old, rare or slang senses, beside a name or a form | 312 | 62% |
| a proper name | 247 | 61% |
| an inflected form (now known) | 149 | 72% |

`core_list.py --healthy` writes two lists a language from every unwritten word of every list, every
spelling at Zipf 3 or more and the base words of the forms among them, which get their forms'
frequency (so *быть* and *мочь* stand where *был* and *может* did):

| | `healthy-<lang>` | `doubtful-<lang>` | names dropped |
|---|---:|---:|---:|
| en | 28,509 | 9,165 | 2,573 |
| de | 10,680 | 8,309 | 2,912 |
| fr | 10,802 | 3,840 | 857 |
| es | 7,384 | 4,093 | 982 |
| it | 9,760 | 5,680 | 1,004 |
| pt | 7,880 | 5,542 | 913 |
| ru | 15,570 | 5,335 | 1,566 |

- **healthy**: a word of its own that is not only a name, a spelling or a piece of a word. Outside
  English also the word that is a form as well, which is where the commonest words are (*der*,
  *la*, *para*, *как*, *это*); the five core lists had left those out. In English such a word is
  kept only if it is met more often than its base word (*data*), has a verb of its own (*saw*,
  *felt*) or two parts of speech (*dancing*): refused 16%, 0 to 7% and 26 to 30%, where the rest,
  one adjective or noun beside the form (*viewed*, *fines*), was refused 55 to 67%.
- **doubtful**: what was refused a quarter of the time or more and may still be a word, each row
  with its reason. Not to be run as it is; German's holds compounds Wiktionary lacks, of which the
  writers wrote half.
- **dropped**: names, forms (the gate would stop them, and their base word is queued instead),
  letters, abbreviations, pieces of words.

A German noun whose lower-case spelling is only a form of a commoner verb (*Habe*, *Muss*, *Hast*)
stays, at Zipf 3.5 instead of the form's frequency; *Tag* keeps its own. A word is written under
Wiktionary's spelling: German nouns with their capital, *American* with its.

Of the 108,500 unwritten words the old lists held, 80% are fit; 9% are forms, 5% spellings, 3%
unknown to Wiktionary, 2% names. Leaving out what the old gate would have let through is some
13,000 calls. Of the mender's 48,500 older words the gate now stops 5,600 before a patch is paid
for: 4,300 forms and 1,200 names that the older writers had been given.

**The deep lists (3 December 2026).** The owner asked for lists 10,000 to 20,000 deep, English
the deepest, written by Gemini 4 Neon at medium effort on Google's plan. The Wiktionary index on the
laptop had been the one of 17 November, before names and forms were told apart (it called *Obama*
and *possiamo* words); it was built again (`lemma_index.py --langs en,de,fr,es,it,pt`), then each
`healthy-<lang>` was made at its own floor:

| | floor (Zipf) | healthy | proper names dropped |
|---|---:|---:|---:|
| en | 1.0 | 29,178 | 43,174 |
| de | 2.25 | 17,035 | 4,354 |
| it | 2.0 | 19,128 | 3,929 |
| es | 2.0 | 16,754 | 2,466 |
| pt | 1.75 | 14,611 | 2,588 |
| fr | 1.5 | 15,064 | 3,141 |

English goes lowest because 59,600 of its words have an entry already: at Zipf 2.0 only 2,118 were
left. The doubtful lists of these floors (38 MB, possessives, acronyms, brands) were not kept.

**The lists are committed, and Neon writes on the server (15 December 2026).** Until that day the
`healthy-*` lists stood only on the laptop, untracked, so the server's writer could only be given the
raw `all-en`. It ran through the Wiktionary gate, which stopped what is only a form or a name, and 9,762
of its 36,721 answers (27%) were still refusals, 17% of its list price ($7.07 of $41.56). The same
week's Neon run over `healthy-*` was refused 1 to 10% by language. `all-*` is not to be given to a
writer; `seat_writer.py` has no gate at all. The lists were made again at the floors above and hold
German 6,764, Spanish 8,114, French 6,360, Italian 4,862 and Portuguese 8,264 unwritten words; English
has none left at its floor, so it has no file. After making a list again: commit it, then run infra's
"Set Up Lexicon Workspace" workflow, which moves the server's checkout. One language is written on one
machine at a time: two machines on one list buy the same words until the next sync.

`healthy-<lang>` replaces `core-<lang>`, `core-forms-<lang>` and what is unwritten of `v4-new`,
`night*` and the English deep lists. Japanese has no such list: its frequency list needs a reading
first (see "Japanese, on trial").

```bash
scripts/.venv/bin/python lexicon/lemma_index.py          # once, to have the new index
scripts/.venv/bin/python lexicon/claude_code_writer.py --model claude-opus-5-6 --effort high --headwords healthy --workers 4 --limit 2000
```

### The older words, to be written again

`core_list.py --rewrite` lists the words whose only entry is of an older shape, through the same
gate as a new word and whatever their frequency (they were chosen once): `rewrite-<lang>.json`,
most frequent first, and `rewrite-doubtful-<lang>.json`. An older entry for an inflected form sends
its base word. Of some 50,000 older headwords, 5,060 have a schema-4 entry already, 1,650 are names,
forms or abbreviations a writer would refuse, 3,460 are doubtful, and 39,902 are to be written:

|    | to write again | doubtful |
|----|----------------|----------|
| en | 11,579 | 913 |
| de | 7,082 | 750 |
| fr | 8,395 | 1,071 |
| es | 6,049 | 334 |
| it | 3,666 | 186 |
| pt | 3,131 | 206 |

At $0.041 an entry that is about $1,640. They are run with `claude_code_writer.py --headwords
rewrite --rewrite-older`; without the flag the writer still leaves a word with an older entry
alone, so that no list spends this by accident.

**17 December 2026: the older entries removed.** Of the 9,470 words that still had only an
older entry, about 425 are words a learner needs; the rest are names, abbreviations, foreign
words and misspellings. Those 425 are `headwords/oldformat-<lang>.json`, written past the gate
(`--no-gate`), since most are forms with a meaning of their own (*engineering*, *cattle*) or
spellings Wiktionary files elsewhere (*Abo*, *medioambiente*). Every other older folder, the
mender's trials and `out/carry/` were deleted from the data repository; its history keeps them.

### The first night, 18 November

One window of the plan, at the owner's word, in a cloud session: the six rewrite lists and
`healthy-ru`, most frequent first, two workers a language, 2,700 entries an hour. It ran fifty
minutes and ended itself when the plan refused every call ("You've hit your 5-hour limit"), with
nothing lost: the writer now takes `--stop-file`, finishes the calls in flight and makes no other.

|    | written | refused | list price |
|----|---------|---------|------------|
| en | 263 | 0 | $13.08 |
| de | 251 | 0 | $13.23 |
| fr | 267 | 0 | $13.42 |
| es | 296 | 4 | $13.63 |
| it | 271 | 0 | $13.27 |
| pt | 250 | 0 | $13.18 |
| ru | 226 | 6 | $12.42 |

1,824 entries and 10 refusals for $92.22, every entry valid; $0.050 an entry, more than the
$0.041 of a running batch because these are the most frequent words (3.5 senses an entry) and
fourteen calls opened the prompt cache twice. A refusal in 180 is what a healthy list was made
for. 3.5 collocations a sense, 0.7 frames.

Held against Wiktionary by themselves, the night's entries differ less than the 31,917 before
them: in sounds 1.6% against 4.0% in Portuguese, 1.0% against 6.1% in Russian, 0.6% against 1.9%
in Italian; in stress none of 704 in Spanish against 0.4%. That is not the prompt, which says
nothing new about sounds: these are the commonest words of each language, whose sounds a writer
knows best. German stress differs more, 13 of 242 against 2.5%, every one a word with two accepted
stresses of which Wiktionary has the other (*unmöglich*, *selbstverständlich*, *davor*).

Left to write again: some 38,300 words. The run is `night/run.sh` of that session in outline:
one writer a language with `--stop-file`, a commit and a push of the data branch every ten
minutes, and an end at the wall, at five hours, or at 1,500 words a language. The usage meter the
writer pauses on (`/usage`) shows nothing in a cloud session, so there a run goes to the wall.

## Frames

A frame is what grammar calls government, or valency: what a word needs around it before it can be
used, a preposition, a case, an infinitive, a clause. *Depend* needs *on* and a thing, *warten*
needs *auf* and an accusative, *платить* a dative and *за* with an accusative. A learner's
dictionary prints it as the word with its open places, and every language's dictionaries have
their own way of writing an open place. Ours:

| | a person | a thing | other open places |
|---|---|---|---|
| en | sb | sth | sb's, do sth, doing sth, that ... |
| de | jmd. jmdn. jmdm. jmds. | etw. | + Akk, + Dat, + Gen |
| fr | qqn | qqch | inf |
| es | alguien | algo | inf |
| it | qcn | qcs | inf |
| pt | alguém | algo | inf |
| ru, uk | кто, кого, кому, кем, ком | что, чего, чему, чем, чём | куда, где, инф. |
| ja | 〜 | 〜 | the particle is written: 〜に, 〜を, 〜が |

The Russian and Ukrainian question words do more than the others' abbreviations: *кого* against
*кому* says the case, where English *sb* says nothing and German has to add *+ Akk* or decline the
abbreviation (*jmdn.*, *jmdm.*).

A frame is a string, a few to a sense, and until v4.8 the prompt had only ever said how to write one
by example: five examples up to v4.7, a sentence each in the notes for Russian and Japanese,
nothing for French, Spanish, Italian or Portuguese. The 36,300 frames of the schema-4 entries
(18 November 2026) show what that gave:

| | frames | "something" as | "somebody" as | no open place |
|---|---:|---|---|---:|
| en | 13,107 | sth 100% | sb 91%, sb's 9% | 35% |
| de | 3,513 | etw. 71%, etwas 19%, etw 9% | dative: jmdm. 36%, jdm 30%, jemandem 25%, jdm. 9% | 32% |
| fr | 5,082 | qqch 95%, quelque chose 3%, qch 2% | qqn 95%, quelqu'un 4% | 41% |
| es | 3,787 | algo 100% | alguien 98%, algn 2% | 36% |
| it | 3,874 | qcs 56%, qc 27%, qualcosa 13%, qlco 5% | qcn 69%, qualcuno 14%, qn 13%, qlcu 4% | 37% |
| pt | 3,257 | algo 100% | alguém 100% | 32% |
| uk | 2,749 | question words | question words | 23% |
| ru | 757 | question words | question words | 27% |
| ja | 177 | 〜 | 〜 | 21% |

Two things were loose, and both are settled.

**How an open place is spelled.** Four languages had settled on one spelling by themselves; German
and Italian took the abbreviations of three or four dictionaries. Ingest rewrites the abbreviations
to the table's (`settle_frames`, free, 9.6% of German frames and 13.3% of Italian ones), with
German on Duden's, which the reviewed German examples already use, and from v4.8 the prompt states
the table. A full word (*etwas*, *qualcosa*) in an entry of before is left as it is: it can be a
word of the phrase (*etwas dagegen haben*), and no rule tells that from an open place.

**What counts as a frame.** A third of the frames had no open place at all. They were collocations
(*have an idea*, *eine Geldstrafe zahlen*), fixed phrases (*as soon as possible*, *in the lead*) and
names made of two words (*site archéologique*, *tienda de campaña*), and the prompt had asked for
them. From v4.8 they are the sense's collocations, in new entries by the prompt and in the old ones
by ingest: see "Prompt v4.8".

## Languages outside Europe

Schema 4 can hold them; the writers cannot write them until a language has a profile (symbols, form
rules, examples) and the checks count characters where a language has no spaces.

- A spelling may name its script (`script`, ISO 15924): simplified and traditional Chinese, kanji
  and kana, Cyrillic and Latin Serbian. Wikidata and OntoLex tell scripts apart the same way, by the
  script part of the language tag (`zh-Hans`, `ja-Hira`, `sr-Latn`).
- A pronunciation is IPA or a `reading` or both; `notation` says what the reading is (pinyin, kana,
  a romanization, the vowels a script leaves out). Left out, it is the spelling with its stress marked.
- `grammar.classifier` for the measure word of a noun; every case Universal Dependencies names;
  `labels.politeness` also has honorific and humble.
- For Arabic and Hebrew: `grammar.root`, the consonants a word is built on; a `vocalized` reading for
  the vowels the script leaves out; the dual, the jussive and the construct state among the form
  features. For Swahili and its relatives: `grammar.noun_class`. Forms may carry `Polite`.

What the shape cannot do for such a language is find the word a reader tapped. The studio
has no Arabic, Hebrew, Hindi or Persian in its registry and no lemmatizer for them; Russian, Polish,
Japanese, Korean and Chinese are there. The larger market is the other way round in any case: people
who speak those languages and learn English need the interface and the short translations in their
language, and a translation is plain text in any script.
- Still to add when the first such language comes: its level scale (HSK, JLPT) beside CEFR, and its
  verb classes.

Japanese, Korean and Chinese are the three with the most learners outside the six, and the book
processor can lemmatize all three. What stands between them and a pilot is that three things the
writers share assume an alphabet written with spaces:

1. The pronunciation section of the prompt asks for IPA. These need a reading instead: pinyin with
   tone marks, kana, a romanization. The schema has it; the prompt has one paragraph to exchange.
2. The limits on a definition and an example count words. Without spaces they must count
   characters, in the prompt and in the audit.
3. The gate asks Wiktionary whether a spelling is an inflected form. Chinese does not inflect;
   Japanese and Korean do, but a reader taps a run of characters that the studio, not the
   gate, must first cut into words.

And each has its own decisions: which script is the headword and which a spelling (simplified and
traditional; kanji and kana), the classes of verbs and adjectives, counters and measure words,
levels of politeness. A pilot of forty words a language, as for Russian, is the way to find what
else there is.

### Japanese, on trial

Japanese has its settings, a pilot of 48 words (`headwords/pilot-ja-ja.json`) and 250 common
words (`headwords/top-ja-ja.json`), all written. What was decided for it before the pilot:

- The pronunciation is a reading in hiragana with `notation: kana`, and no IPA; the pronunciation
  section of the prompt is exchanged whole for a language named in `prompting.PRONUNCIATION_V4`.
  Pitch accent is left out.
- Limits count characters (`prompting.LIMITS_V4`, `check_v4.CHARACTERS`): a definition 10 to 35,
  an example 12 to 40.
- The lemma is written as dictionaries head it, kanji with okurigana or kana; another way of
  writing it is a spelling with its script (Jpan, Hira, Kana) only when print uses it; a character
  of before 1946 is a pre-reform spelling.
- A reading that changes the meaning makes another lexeme (*辛い*: からい, つらい); readings with one
  meaning are two pronunciations (*明日*).
- `conjugation` takes godan, ichidan, irregular for a verb and i, na for an adjective (new in the
  schema); a transitive verb and its intransitive partner name each other; a noun's counter is its
  `classifier`; honorific, humble, polite and familiar are politeness labels; a particle is an entry.
- The pilot was written with `--no-gate`. Since 18 November 2026 Japanese has a gate like the
  others (`lemma_index.py --langs ja`), in which a word in kana that Wiktionary only sends on to
  its spelling with kanji counts as a spelling. A reader taps a run of characters that the book
  processor must first cut into words, and its lemma is what reaches the dictionary.

The pilot is written (48 words, $2.13): all valid, and the audit finds nothing. Every one of 71
pronunciations is a kana reading and every one of 52 spellings names its script. *辛い* came back
as two words, からい and つらい, *開く* as あく and ひらく with *開ける* as its transitive partner,
*今日* as きょう and こんにち; *は* is read わ; *国* lists *國* as the form of before the reform;
nouns carry their counters (*鉛筆* 本, *犬* 匹, *本* 冊) and *本* is a counter of its own;
*いらっしゃる* is honorific, *参る* humble, *俺* familiar; *おおきに* names Kansai in a note.
Nothing in the shape had to give.

A reviewer read twenty-four of the entries and answered seven questions about the decisions.
Sixteen entries could be used after correction, eight needed writing afresh, none as it stood:
the shape held and the content did not yet. The basic verbs lacked senses (*行く*, *する*, *来る*
without their uses after the て form), some definitions said two things, a prefix had been made a
determiner. Japanese is shown *鉛筆*, *好き* (adjective and noun), *食べる*, *辛い* (two words by
reading, one sense of the west of Japan), *俺*. What was decided:

| Asked | Decided |
|---|---|
| Is a kana reading enough? | It stays, and beside it the pitch accent of Tokyo as the number dictionaries print: the mora after which the pitch drops, 0 for none (*箸* 1, *橋* 2, *端* 0). `accent` on a pronunciation, new in the schema, given only when the writer is sure. Romanization is not stored: code makes it from the kana. |
| Which spellings? | As written: dictionary forms with their script, kana spellings that print uses, old character forms flagged. A reading is tied to its lexeme or sense where kanji are shared. |
| Which grammar? | The five classes stay. Added: `suru` for a noun that makes a verb with する, on the word or on the senses it holds for; a use after the て form with a meaning of its own is a sense; a word that only stands before a noun (*大きな*, *来る* read きたる) is an adjective, attributive and invariable; a prefix or suffix is not a lexeme; the に form of an adjective is not an adverb, but *好き* taking を is a noun; Japanese nouns take no countability. |
| Are the counters right? | Yes. The usual one is the `classifier`, another unit's goes in the note, and a counter is a lexeme whose forms give the readings that change with the number (*一本* いっぽん, *三本* さんぼん). |
| The four politeness labels? | They stay, on the sense. The finer division of the humble into two kinds is left to a note. |
| JLPT beside CEFR? | Not added. There is no official list by level since 2010, and a level guessed for every sense would be a claim without a source; it can come from a list by code if wanted. |
| Limits in characters? | They stay, as a check and not as a style: a definition is one predicate or one noun phrase, never two sentences. Punctuation counts. |

Eleven words written again under these rules and the examples: all valid; nine readings in ten
carry an accent (*橋* 2, *する* 0, *開く* 0 as あく and 2 as ひらく), *大きな* and *来る* read
きたる came back as attributive adjectives, *本* as a noun and a counter with no determiner.

**The 250 common words** (18 November 2026, $13.09, five cents an entry): all valid, none refused,
338 lexemes and 861 senses, and the audit finds seven things ingest puts right and nothing else.
The list was read out of a frequency list that is not one of words: wordfreq's Japanese is what
MeCab cut the text into, so `core_list.py` counts each piece under its dictionary form (*なっ*
under *なる*), keeps what Wiktionary has as a word, and writes a word spelled both ways once
(*こと*, not also *事*). What came out still had suffixes (*者*, *性*, *的*) and pieces MeCab did
not know near the top, which no rule tells from words; the 250 are the top of it after a reading.
A list of thousands needs that reading done by a model or by the writer's own refusals.

**The pitch accent has a witness.** Wiktionary's extract does not carry the Tokyo accent, but
Kanjium's table does, for 124,000 words (`check_v4.accent_witness` says where to get it; it is not
committed and nothing is copied from it). Of the 415 readings of the 298 entries, 253 carry an
accent, the table knows 249 of those, and all 249 agree: 194 words written with kanji against
their own row, 55 written in kana against every word read so, which is the weaker test. The 162
without one are the pilot's 71, written before the rule, and 91 the writer was not sure of.

`measure/ja-top/review/ja-1.md` and `ja-2.md` hold a hundred of the 250, drawn at random, for a
reader of another model family to count the six kinds of fault in, as was done for the six
languages. The review file says what is Japanese's own, and shows the accent.

**The count** (`measure/ja-top/answers/`, 18 November 2026). Of a hundred entries fourteen are
clean; four have a fact wrong, sixteen a claim too strong, twenty-one lack a core meaning: all
three over the bar (2, 5, 10), and Japanese stays on trial. The hundred are the commonest words of
the language, the ones with most meanings, where the six languages were measured on four bands of
frequency, so the two counts are not one scale. What is behind them:

- **Missing core, 21.** Seven are a suffix, prefix or auxiliary use of the headword (*目* in
  *二回目*, *方* in *読み方*, *人* in *日本人*, *上* in *法律上*, *前* in *前首相*, *そう* in *降りそう*,
  *よう* in *始めよう*), which the rules had left out on the first review's advice that an affix is
  not a lexeme. Six are another word or a fixed combination (*鳴る* under *なる*, *遭う* under *会う*,
  *誰か*, *何か*, *かもしれない*). Eight are meanings an entry should have had (*顔* as looks,
  *悪い* as at fault, *の* in *のだ*).
- **Claims, 16.** Eight are grammar notes that state a rule where a tendency is true (*まま* "after
  a modifier", though *ままならない*); two are old characters called pre-reform that are still
  written in a corner of the language (*氣*, *圓*); two are labels.
- **Facts, 4.** The accent of adverbial *そう*, which the witness let through because a word in kana
  is held to every word read so; *〜か月* listed under the reading つき; a part of speech; a valency.

v4.9 answers the first two. Where the headword is a word, its use as a suffix, a prefix or an
auxiliary is part of its entry: a sense when the reading is the same, a lexeme of its own when it
is read differently or is another part of speech, with a frame that shows what it attaches to.
Six of the words written again under v4.9, in scratch: *目* has "数＋回＋目", *方* has かた with
"動詞の連用形＋方", *人* has じん and にん, *上* has じょう, and *そう* and *よう* have their auxiliaries.
And a note says what is usual as usual. The 250 entries of v4.7 keep what they have; the words
among them that lack such a use are a list to write again.

### Running a trial language

On a machine with the Claude CLI logged in to the account that is to pay:

```bash
git pull origin develop
# the gate of a language is built once: 950 MB to read for Russian, 370 MB for Japanese, a few minutes each
scripts/.venv/bin/python lexicon/lemma_index.py --langs ru,ja
scripts/.venv/bin/python lexicon/claude_code_writer.py --model claude-opus-5-6 --effort high --langs ja --headwords top-ja --workers 4
scripts/.venv/bin/python lexicon/lexicon_data_sync.py
```

The sync pushes the entries to the data repository, where any session reads them. A language named
with `--langs` is written whether it is on trial or not; only the default leaves the trial ones out.

## The pass over finished entries

Designed in November, before the witness existed. Where each step stands on 19 November:

1. **Cite** (paid, small): for each sense, the Wiktionary senses it covers. *Not built for schema
   4.* The evidence trial shows the writer the same senses without asking it to cite them.
2. **Facts from the sources, by code**: gender, plural, forms and IPA compared, a patch call only
   where they disagree. *Built, another way*: `witness.py` compares without citations and
   `settle_v4.py` is the patch call. Still to do from the design: regions with their extent, the
   forms other than the plural, and a count of common Wiktionary senses an entry lacks.
3. **Inside a language**: reverse relations by code, an antonym resolved to the sense it opposes,
   synonyms from Wiktionary's per-sense lists when both words have entries. *Not built.* The
   entries carry the material: 18,786 relations (two in five are "derived from") and 9,719
   antonyms, each naming a lemma and its part of speech. Today 42% of the relations and 40% of the
   antonyms name a word that has an entry; the rest wait for their word to be written.
4. **Across the languages** (paid, small): Wiktionary glosses a German word with linked English
   words, so the candidates are free; a call picks the sense in the English entry. A translation is
   a link where the other entry exists and plain text where it does not. *Not built.* WordNet and
   the Open Multilingual Wordnet, which link senses across languages by concept, are not loaded.
5. **Reader-language glosses**: a sense's `translations`, since 26 December 2026 ("Translations of senses").
   The glosses of the first dictionary were removed on 17 December.

What runs when. The gate runs before a word is written. Audit, ingest, witness and second look
run afterwards over every entry there is, as often as wanted, and judge each entry by itself.
Nothing yet looks across entries except ingest's search for a word written under two spellings:
whether a relation's target exists, whether an antonym is named back by its opposite, whether two
languages' entries are each other's translation are checks of step 3 and 4, and wait for them.

## Broken entries

A writer's answer is sometimes an entry the schema does not allow. Until 3 December 2026 nothing
handled that. The Claude writer kept such an answer as an error file and, the file being there,
never asked for the word again: 431 files, every one because a spelling's text was under the key
an older prompt used. Another writer's broken entry was taken for an entry and refused by both
backends at every publish: 47 that day, a missing pronunciation, a part of speech under another
tag set's name (`INTERJ`), a region or a label outside the list, a field in the wrong place. Either
way the word was missing and nothing said so.

`repair_v4.py` looks at every written file that changed and judges it by what a backend would be
sent: the clean entry ingest derives, against the published schema and the backend's region rule.
Ingest already reads the shapes of older prompts, so most old entries pass as they are. For a
broken one it tries, cheapest first:

1. **A rule, free.** A key or a part of speech renamed to the name it has now. Then whatever the
   schema does not allow and the entry may lack (a field with no place there, a label outside
   the list, a region the dictionary has not) is taken out, one place at a time and only where
   taking it out leaves fewer faults. A rule never writes a value and never takes out a lexeme or
   a sense: a missing pronunciation is not a rule's.
2. **An amend, under a cent.** The dictionary's writer (`claude:claude-opus-5-6:high`, one model
   for every mend) is shown the entry and the faults by place, under the writer's own instructions,
   and answers with operations on those places (`entry_patch.py`). They are applied and the entry
   is judged again. The first three, on 3 December: 8 seconds and $0.001 to $0.006 each.
3. **One rewrite.** The word is asked for again, whole.

A rewrite that is broken too ends it: the word is given up, on record, and asked for no more. A
broken entry whose word another writer has written well is left alone and nothing is bought.

Every writer treats an answer the same way (since 3 December 2026, `repair_v4.stamp`): the entry is
saved as it came, and its `.meta.json` records `faults`, what this same check says of it, and
`written_on`, the name of the machine that wrote it (`yoga` is the laptop, `almonium` the Oracle
host). No writer has a check of its own that decides whether an entry is kept. Entries written
before that day were given it afterwards from the data repository's history: 195,632 `yoga`, 12
`almonium`, and 3,895 `cloud` (written by cloud sessions on `claude/*` branches). A writer started
before that day does not write it, so `lexicon_data_sync.py` names the machine on every record that
is new where it runs. `lexicon_status.py` counts entries by machine for the Entries page. Each
machine that writes sums its own entries: a timer runs `lexicon_status.py` on the laptop (a user
unit) and, since 4 December 2026, on the Oracle host (the infra repository's
`almonium-lexicon-status.timer`), where production's books dashboard reads the file.

Since 24 December 2026 the repair step writes a mended entry into the written file itself
(`repair_v4.into_file`; see "An entry file is the entry"), and the file's meta says how it was mended and what
that cost. Until that day the outcome was a record holding the mended entry, which ingest took in place of the
written one. A record, `out/repair/<writer>/<lang>/<headword>.json`, now stands only for a word that is still
broken: what was wrong, what a rule did, each paid step with its cost. Ingest keeps such a word, waiting or
given up, out of the clean entries (`repair_v4.apply_records`), so a backend is sent healthy entries only. Ingest also judges every clean entry it
derives, so a broken one is held back even before the repair step has seen it
(`out/ingest-state/<lang>.withheld.json`).

The first scan of all six languages (128,000 files, two minutes; a later one reads only files
written since): 495 broken, 480 mended by a rule (the 431 error files among them), 15 for a
model, 4 of those words standing in another writer's entry.

**Nothing half made leaves a machine** (the owner, 3 December 2026: "no machine should produce
such things, it should be part of the pipeline, to review and fix"). Each machine mends what it
wrote, told by `written_on` in the entry's record (`repair_v4.mine`); what cloud sessions wrote has
no machine to come back to and is the laptop's (`repair_v4.KEEPER`). So no word is paid for twice,
and the server does not wait for the laptop. Two things hold it:

- `lexicon_data_sync.py` looks at what changed before it commits (`hold_back`: the free scan, so a
  rule has already mended what a rule can) and takes out of the commit an entry written here that
  still waits for a paid mend, with its record. It is shared once it is mended or given up,
  together with the record that says which. A machine whose plan is held keeps such an entry on
  its disk until the plan answers; the dashboard counts it as waiting.
  It does not try a merge git would refuse (`take_in`): one where a file changed here after the
  commit, by a writer, ingest or the repair step running beside it, is changed in what comes in
  too. Git mends a failed merge by putting every tracked file back as committed, and on
  22 December 2026 that undid a clean entry ingest had written seconds before (it was derived again
  on the next pass; a written entry mended in that moment would have lost its mend). The next run
  commits the file first and merges.
- A timer on each machine runs the paid step every ten minutes, `--mend 20` a run and 100 calls a
  day on that machine at most: on the laptop `systemd/almonium-lexicon-repair.timer`, on the
  Oracle host infra's `almonium-lexicon-repair.timer`, which asks through the same capped `asks`
  container as the host's writers.

Records are in the data repository and every machine's ingest reads them.
`out/repair/_summary.json` counts the outcomes and lists the words that are not in the dictionary;
`lexicon_status.py` carries it to the books dashboard's Entries section.
The summary is each machine's own and is not in the data repository (since 24 December 2026,
`lexicon_data_sync.OWN`). Both machines wrote it every ten minutes with the time in it, so the sync always found
it changed on both sides and put the merge off to the next run; that day the host, slow under load, took nothing
in from the laptop for an hour and could not push what it had written. Each machine makes the same summary from
the shared records and the shared tallies of what was mended (`out/repair/_mended.<machine>.json`).

## Entries written on request

Built on 4 December 2026. Until then an entry reached the dictionary only in its list's turn: a
writer on a headword list, the data sync, the host's ingest and publish, each on a five-minute
timer. A reader who looked up a word without an entry saw "has no entry yet" and nothing followed.
Now that lookup is the request, and the entry is there in about a minute.

1. **The dictionary service keeps the list.** The backend asks it `want(language, text)` for every
   looked-up word its index of spellings calls a word worth an entry (`NOT_WRITTEN`; names,
   misspellings, fragments and unknown spellings are not listed). One row a word in
   `lexicon.wanted_word`, the base word when a form was typed, however many readers ask. The list
   is the service's and not a backend's because there is one dictionary for production, staging and
   later the API's customers.
2. **`answer_wanted.py` writes it.** It asks the service for the oldest wanted word (signed like a
   publication, `POST /internal/lexicon/wanted/take`) and calls `claude_code_writer.write_one` for
   it, so the prompt, the model (Opus at high effort), the gate and the gateway are the ones every
   entry has. A word already written and not yet published is not written again.
3. **It publishes that one entry at once.** `ingest_v4.clean_entry` and `repair_v4.clean_faults`
   for the one word, then `publish_entries.send`. The whole-language ingest takes 70 s and 490 MB
   for English, too much to run for a word. What the short way leaves out is what needs every word
   at once (two spellings of one word, aliases); the ordinary ingest reads the entry on its next
   pass and publishes it again if that changed anything.
4. **The publication closes the request**, whoever published it, and the reader's screen, which
   asks every six seconds how the request stands, shows the entry.

**The live line (5 December 2026).** The first build asked on timers at every step: the program
looked at the list every five seconds, started the writer program for each word, its call stood
in the `asks` container behind the list writers', and the reader's screen asked every six seconds.
A reader's word now has a way of its own, as a book a reader opens has the `live` queue:

- With no word to take, the program's request (`wanted/wait`, `"hold": 25` seconds, then it is
  sent again) is held open by the service and answered the moment a lookup wants one. It only says
  that a word waits; the program then takes the word with `wanted/take`, which is answered at
  once. Until the afternoon of 5 December the held request handed the words out itself, and a
  request can outlive whoever sent it: the program was restarted, a reader asked for
  *tatterdemalion* twenty seconds later, the service handed it to the old program's still-open
  request, and the word sat taken with nobody writing it until the service handed it out again
  fifteen minutes on. A word is now only handed to a program that asked a moment ago.
- The writer is loaded once in the program. A language's tables (the gate's index and the
  spellings the written entries cover) take six seconds or more to read and 200 to 400 MB, so
  English is read when the program starts and another language at its first word, and each stays
  (all six are some 1.3 GB).
- The call is marked `live` (`ask_gateway(..., live=True)`), and the studio hands a live request to
  `LIVE_ASK_QUEUE`, which production's `asks_live` container alone serves. The list writers can
  fill every place of `asks` and a reader's word is still asked at once. The answer of a live
  request is looked for every quarter of a second, not every two.
- Words that come together are written side by side: the program takes as many as it has free
  places (`--parallel`) and sends each call at once, and the worker grows from one process to as
  many. The number is set once, in infra (`live_ask_places` in its studio vars, three today): the
  worker's `--autoscale` is made from it, and `lexicon/host/answer-wanted` reads it from the
  running container as `LIVE_ASK_PLACES`. Measured on 5 December 2026: five words looked up in
  the same second were on the screen after 11, 14, 16, 21 and 23 s, each call as long as its size
  alone predicts (growing to three processes cost nothing that shows), and three calls at once
  held 0.6 GB in the container.
- A held or failed live call is not waited out (`claude_code_writer.LIVE`): the word is left, and
  the service hands it out again.
- The reader's screen holds one request open (`GET /public/discover/wanted/{language}?wait=20`),
  and the backend holds one to the service (the question `awaited`), answered when the entry is
  published or given up.

Where a reader's word waits when more come than there are places: on the service's list, not in
RabbitMQ. One row there stands for every reader who asked for the word, and the screen is told from it
how the word stands; a message in a queue can do neither. RabbitMQ only hands a call to a free process of the worker, so it never holds more calls
than the program has places.

Readers see the latest committed stage: in queue, preparing (claimed), generating (a worker began the provider call), checking the written entry, publishing, or waiting to retry. A cached result skips generation. The short final stages may pass between two updates. The gateway keeps the outstanding call in PostgreSQL, coalesces matching active requests, and relays its id to RabbitMQ after commit. Polls and the planner recover missed sends and expired worker claims. A live task has a three-minute hard limit and a four-minute claim; a worker lost between the provider response and recording it may still incur a second charge.

Live Claude entry calls also read the CLI's StructuredOutput deltas. The live call asks for senses
before forms and pronunciations to surface definitions and examples earlier. The gateway sends
their latest text, including open strings, up to 32 senses. The wanted-word writer reports each
snapshot to the dictionary under its current claim. A new model attempt clears the previous draft.
Text can only appear once the provider starts emitting it. The final result still goes through
schema validation, ingest, repair, and publication.

What is still a timer: the quarter-second look for the gateway's answer, and the fifteen minutes
after which the service hands out again a word whose writer never came back. Neither is on the
way of a word that is written without trouble.

What can go otherwise:

- **The word cannot be written** (the writers' gate stops it, the writer answers that it is no
  word): the service is told (`/wanted/failed`) and the reader sees "has no entry yet" as before.
- **Something got in the way** (the gateway is held, the entry came broken and waits for the
  mender, no worker answered in three minutes): the writer reports a deferral. If it dies before
  reporting, the service hands the word out again 15 minutes after it was taken (`WANTED_WRITING_TIME`) and keeps trying with a fresh claim id. A reported transient failure queues a retry after 15 seconds, doubling up to 15 minutes. A plan hold pauses intake for one minute. Only an explicit refusal ends the request.
- **Spending.** Nothing counts readers' words by the day: the service's allowance of 300 a day
  was removed on 5 December 2026 at the owner's word. Every word on the list is one the lists'
  writers would write anyway, and every call goes through the gateway, so the Entries page's
  switches and the plan's ceilings hold it like any writer. What bounds the pace is the places
  (three at once, some 18 words a minute). The cache identity is the writer's own: the entry file of the word under
  `out/cc-claude-opus-5-5-v4/<lang>/`, so a word is paid for once.

Measured on staging on 5 December 2026, from pressing lookup to the entry: *lollygag* 18.5 s (the
program's first word, which still read its tables: the call itself was 9.1 s) and *cattywampus*
16.5 s, of which the lookup was 1.05 s, the model call 15.3 s (1,559 tokens of entry) and all the
rest 0.2 s. The wait is now the model call: some four seconds before the first token and about
seven and a half milliseconds a token after, 8 to 15 s by the size of the entry.

Measured before the live line, on 4 December 2026: *doomscroll* (English, not written before) was
on the reader's screen 23 s after the request on the owner's machine, 10.7 s of it the model, for
$0.0088; *flummox* some 25 s on staging, 8.4 s of it the model. The owner's machine has no gateway
address set, so a call there still starts `./plan-manage ask` and waits for it to load.

It runs as `lexicon/host/answer-wanted` on the Oracle host (infra's
`almonium-lexicon-wanted.service`, always up, publishing to `lexicon.almonium.com`) and as the
user unit of `lexicon/systemd/` on the owner's machine with `--books-only`, for the words its
studio's books lack (since 16 December 2026; a word looked up in the local app is requested from
the live dictionary and written by the host). With `LEXICON_OUT` set, the writers, ingest and
publishing use that folder in place of `lexicon/out`: an experiment against a scratch dictionary
kept there is not shared by the data sync, and so never reaches the live one. Adding a script to
`lexicon/` changes ingest's code mark, so the pass after this one derived every entry again, once.

Not built: a judge for the spellings Wiktionary does not know (step 3 of the backend's "When the
dictionary has no entry"), a rule for who may ask (today every reader, signed in or not), and
showing the entry sense by sense while it is written.

## When the dictionary has no entry

This part is about the product backend and the dictionary service, and stays in the backend's
`docs/LEXICON.md` under the same heading.

## One dictionary for both environments

This part is about the product backend and the dictionary service, and stays in the backend's
`docs/LEXICON.md` under the same heading.

## Translations of senses

*26 December 2026.* A sense may hold `translations`: for each language a reader may know, one to three
words or short phrases a bilingual dictionary would print for that sense, the most usual first, each with
an optional `when` in the reader's language ("von Personen", "про факти") where the translations are not
interchangeable or one is narrower than the sense.

```json
"translations": {"de": [{"text": "wissen"}], "pl": [{"text": "umieć", "when": "umiejętność"}, {"text": "znać", "when": "język, przedmiot"}],
                 "uk": [{"no_word": "не перекладається"}]}
```

**What was decided, and what was not built.** The owner's first idea was a link from a translation to the
other language's sense. GPT 6.3 Astra replayed the cheap way of making such links (two senses that name
each other's word) on the first dictionary's English and German glosses: of 8,598 senses whose German word
had an entry, 29% linked to one sense, 28% to several, 43% were not named back, and at least 4 of 100
links it read were wrong (*room* for improvement with *Raum* of a building). Plain words do what the
product lacks (a translation line, the right translation for the sense a reader tapped) and answer "how do
I say *know* in German" by a search over them, so the owner chose the plain pass. A link can be added to
an item later; nothing here forbids it.

**How the key lives.**

- No writer is asked for it (`prompting.SET_BY_INGEST`), a review's `raw_sha` is taken without it, and the
  rules that keep a file in today's shape set it aside (`in_place.shaped`).
- A word written again keeps the translations of a sense whose definition stands word for word, and a
  sense that was reworded loses them and is translated anew (`ingest_v4.identified`).
- The dictionary service reads them into `lexicon.sense_gloss` (one row a translation, `rank` by place,
  `used_when`) at each publication and answers them as the sense's `glosses`; the backend hands Discover
  the reader's language with `when`. Both clients show the texts as the sense's translation line and, under
  the sense, a translation that has a `when` with it ("wissen · wie man etwas macht"; web `88f247b2`, mobile
  `48de389`).
- Machine translation of the bare word was not considered further: it gives every sense of *bank* the same
  word.

**The trial** (`translation_pass.py`: collect, ask, judge, report).
496 senses of English, German and Polish words, half from lexemes with a sense of A1 to B1 and a few known
hard words (*know*, *miss*, *kennen*, *ręka*), each translated into the nine other languages in one call of
about 25 senses, by four writers. Every translation was then read, unsigned and shuffled, by three judges:
Claude Fable 5.2, Claude Opus 5.6 and GPT 6.2 Astra (the GPT writers' texts in a second round that holds
only what the first round lacked, 2,007 texts).

| | Opus 5.6 | Sonnet 5.6 | GPT 6.2 Astra | GPT 6.2 Sol |
|---|---|---|---|---|
| Translations | 7,298 | 7,029 | 6,052 | 5,599 |
| Faulted by two judges or more | 1.49% | 2.33% | 1.77% | 1.96% |
| Called wrong by two or more | 0.29% | 0.30% | 0.20% | 0.07% |
| First choices faulted by two or more | 0.81% | 1.16% | 1.21% | 1.52% |
| With a `when` | 19.1% | 15.7% | 18.9% | 19.8% |
| Answer tokens a sense | 306 | 329 | 188 | 261 |
| List price, a thousand senses | $7.00 | $3.80 | $11.42 | $3.86 |

**GPT-6.3 Astra, 27 December 2026.** The Astra of the table is 6.2: the trial named its version by hand a few
days after 6.3 was out (since that day a step names the line and `ai/models.py` says which model it is). 6.3
was asked the same 496 senses under the rules of form that came after the trial (it sends a list back once),
and the same three judges read what it gave that no round before had (round 3). 7,500 translations, 15.1 a
sense, 19.0% with a `when`, six sense-languages left empty. First choices faulted by two judges or more: 37 of
4,458 (0.83%), level with Opus (0.81%). All its translations faulted by two or more: 167 (2.23%), against
Opus's 1.49%: the second and third words are weaker. Called wrong by two or more: 0.27%. The plan's share:
$0.53 for the 496 senses with the send-backs ($1.07 a thousand, 4.6 points of a Codex week), against Opus's
$0.22 a thousand (0.5 points of a Claude week). It gives the same first word as Opus in 66.5% of places. The
other writers were not asked again under the rules of form, so their figures are of the first prompt.

With the two Claude judges alone (before GPT was asked) both faulted 0.84% of Opus's and 1.11% of Sonnet's.
A Codex call carries some twenty thousand tokens of its own beside the question, which is most of what
Astra costs. Two writers give the same first word in 68% to 84% of the 4,464 places (Opus and Sonnet
84.1%, the two GPT 77.6%, a Claude and a GPT about 70%), so a rule that keeps only what two writers agree
on would discard good answers. What goes wrong: slang and rare words (*przymknięcie*, an arrest, as French
*coffrage*), grammar words with no equivalent (the auxiliary *have* as Russian *быть*), a name of a species
made up (*loa*), and one broken character, which code can refuse. Against the first dictionary's glosses,
where a sense's definition is still the same (10 senses, 28 places), Opus gave the old word every time, 26
times first. Gemini was not asked: its allowance was used up that day.

Counts for the fill, from the laptop's clean entries: 763,484 senses, of them 140,489 at A1 to B1. A sense
costs about 306 tokens of answer for nine languages.

**The fill** (`translation_pass.py`: fill, ask `--apply`, apply). One writer, Claude Opus 5.6 at medium
effort, and no judge behind it: the trial's judges faulted one translation in 67, mostly as the weaker of
two good words, and a second model over every answer would double the price to remove them.

- `fill` draws every sense of the written entries that has an identifier and no translations into batches
  of about 25, the lowest level first (`a1-en-00001.json` is asked before any `a2-`), with the file each
  word stands in. A sense some batch of the work folder holds already under the same definition is not
  drawn again, so the fill can be run as often as wanted and asks only for what is new or was reworded.
- `ask --apply` asks the batches that have no answer and writes each answer into the entries as it comes.
  An answer is a file of the work folder, so a run that is stopped loses nothing; a plan that refuses a call
  ends the run with exit 3, and whoever started it waits and starts it again.
- `apply` writes a writer's answers into the files by themselves (after a run without `--apply`, or for the
  senses a run left). A second run changes nothing.
- A sense is found by its identifier and takes the translations only while it has none and its definition
  is the one the writer was shown. A file is left, and counted, when the repair step has a record of it,
  the dictionary's check would newly keep the entry out, or another job wrote the file between the reading
  and the writing.
- Code refuses what is certainly no word of the language, and nothing that is a matter of judgement: a
  broken character, Cyrillic letters for a reader of a language written in Latin ones, no Cyrillic letter
  for a Russian or Ukrainian reader (an abbreviation or a name may stand as it is: *DVD*), a letter
  Ukrainian or Russian does not have (ы in a Ukrainian word), a stress mark. On the trial's 7,298 Opus
  translations that is two: the broken character and *Loa loa* left in Latin letters. A `when` may cite the
  word it is about, so only a broken character is refused there.
- Proved on a copy of the Polish entries before the first run on the real ones: the trial's answers written
  into 83 files, 165 senses and 2,430 translations; the 83 clean entries differ from before by those
  translations and by nothing else, the other 34,585 are byte for byte the same, and a second `apply`, a
  second ingest and `in_place.py` change no file.
- Run on the laptop, in the main checkout, where the plans' command lines are; the data sync carries the
  files to the server, whose ingest publishes them.

**The first run**, 26 December 2026, on the laptop. The trial's 495 senses went in first, from the answers
Opus had given (paid for already), without what two judges or more had faulted: a text called wrong was left
out, one called poor was left out where the language kept another (104 of 7,278; five stayed as the only
word for their language). Then `fill --levels A1,A2,B1` over the twelve languages drew 141,269 senses into
5,578 batches (A1 10,433, A2 37,427, B1 93,409; German 15,482, French 16,051, Polish 15,167, English
12,489, Swedish 144, Turkish 154), and the asking began with A1. A batch takes under a minute, five are
asked at a time, and *know* answered its German and Polish translations in the live dictionary four minutes
after the file was written. The senses above B1, about 620,000, are not drawn yet.

**The form of a translation** (the same day, after reading what the first 7,858 senses had been given). The
owner: "free text is low value and creating problems down the road ... try to hold the gloss in the language
to the same standards as its own headword in that language, so that it's always written like 'sth' not
'something', so that all are uniform and theoretically can be algo'd against". Of the first 109,346
translations 84% were one word and 82% were spelled as a headword or lemma the dictionary has in that
language; the rest held what he expected: an open place written each time another way (*come with someone*,
*von jdm. hören*, *кому-л. нужно что-л.*), a preposition left with nothing after it (*pochodzić z*, 1,810
of them), a remark in place of a translation (*(не перекладається)*, *(Dativ)*), two answers in one text
(*el/la*, *big, large*). So a translation is now one of three things, and the writer is given the rule in
those words:

1. **A word or fixed phrase**, as a headword is written. It can be held against the headwords of its
   language by equality.
2. **A pattern with an open place**, as a frame is written, by the same rule per language the entries'
   writers have (`prompting.FRAME_PLACES_V4`: *come with sb*, *pochodzić z czegoś*, *от ... до ...*). The
   program that reads a frame into its parts (`ingest_v4.frame_parts`) reads it.
3. **No word**: `{"no_word": "celownik, bez przyimka"}` in place of a text, where the language says the
   sense by its grammar or not at all. One at most in a language's list, beside translations or alone. The
   dictionary service keeps it on the sense by language (`sense.no_word`), apart from the glosses, which
   other questions read as words, and answers it as the sense's `noWord`; the backend hands Discover the
   reader's language's, and both clients show it under the sense ("no word · Dativ, ohne Präposition").

Code holds every answer to it (`translation_pass.read`, `out_of_form`):

- **rewritten**, where it is only another spelling: another dictionary's abbreviation of an open place
  (*jdm.* is *jmdm.*, by the table ingest uses for frames; *кого-л.* is *кого*), an ellipsis character;
- **refused**, where no entry may hold it: brackets, a semicolon, alternatives joined by a slash (other than
  two open places: *sb/sth*, *кого/что*), and what was refused before (a broken character, the wrong script);
- **sent back once**, where it may or may not be right: an open place as a full word (*someone*, *jemandem*,
  *щось*: it may be a word of the phrase), a preposition at the end of the translation of a verb, an
  adjective or a noun, a comma outside an interjection or a pattern. The writer is shown only the lists
  concerned, each fault named, and gives those lists again (`mended`; `ask` does it at once, `mend` for
  answers kept from before). What the second answer gives stands, unless no entry may hold it; a list it
  leaves empty keeps what the first had.

`apply --again` writes over what the pass wrote before where an answer now reads otherwise; nothing else
writes a sense's translations. A `when` stays free text in the reader's language.

Not regulated, on purpose: that a translation be a headword the dictionary has. Some 18% are not, and most
of those are phrases and words without an entry yet.

**What was written before the rule** (the trial's 495 senses and the fill's first 7,858, all A1) was held to
it the same day and nothing was asked twice that was in form: the answers kept were read again, the lists at
fault in 242 batches went back once (`mend`), and `apply --again` wrote 1,777 lists anew in 641 senses of 404
files. Read in the files afterwards, 127,583 texts in 4,404 files: none holds a bracket, a semicolon or two
alternatives joined by a slash; 267 items say `no_word`; 31 texts keep what the writer said twice (a comma that
is the phrase's own: *ten, kto*; *etwas stimmt nicht mit + Dat*). Five translations were left out (three with a
slash, two in the wrong script) and the rest of their lists stands.

Since then the schema refuses it too (`text` has the pattern `^[^()\[\];]+$`), so the dictionary service
turns away a publication whose translation holds a bracket or a semicolon, whatever wrote it.

One place stays one place: *о ком/о чём* (the Russian rule's own spelling of the prepositional), *+ nom/adj*
(the kinds of word a place takes) and *sb/sth?* are not two translations (`one_place`).

Not built: the tour has no case for a translation, its `when` or `no_word`.

### 29 December 2026: the servers, the levels above B1, and Dutch

- **Where it runs.** The fill moved from the laptop to andromeda's dictionary workspace: the work folder is
  `~/lexicon/writers/translations-20261229`, the unit `almonium-translation-fill` (script `run.sh` in that folder,
  `EnvironmentFile` one of the writers' for the gateway's address and secret). With `ALMONIUM_GATEWAY_URL` set
  every call goes to the Studio's question queue and runs on whichever of the three servers has room; the entries
  are written on andromeda, where they are published from. B1's last 55,001 senses took an hour (30 batches a
  minute with 40 calls at once, 7 on the laptop) and 14 points of one Claude week.
- **The work folder is the record.** `fill` knows a sense was asked from the batches of its work folder, so the
  folder that runs must hold every earlier batch and answer: the laptop's were copied there first.
- **Above B1.** The owner: "now do B2 and above the same way". `fill --levels A1,A2,B1,B2,C1,C2` over the twelve
  entry languages drew 662,302 senses into 26,082 batches (B2 206,659, C1 262,486, C2 172,419, and 20,738 easy
  senses of entries written since the 26th). Senses without a level (names) are not drawn.
- **Dutch is no longer translated into** (`READERS`). The list had been the languages the dictionary has entries
  in; the owner's rule is who learns: a language is on the list for the readers who know it. What was written
  into Dutch stands in the entries. Dutch entries are translated as before.

### 29 December 2026: Turkish, Arabic, Romanian and Persian on trial

The owner: "stop dutch, add turkish, arabic, romanian, maybe persian too", and asked again how Sol and Astra
compare, Codex being the plan with room. The pass got rules for the four (`OTHER_READERS`, `HANGING`, the checks of
script) and `LEXICON_TRANSLATION_READERS` to name the languages of one run. None is on `READERS` yet.

The trial: the 496 senses of 26 December (English, German, Polish), asked of three writers into thirteen languages
at once (the nine and the four), under the rules of form, read by three judges (Fable, Opus, Astra). Work folder
on andromeda: `~/lexicon/writers/translation-trial-20261229`. Faulted by two judges or more:

| writer | first choices | all | called wrong | plan's share a thousand senses |
|---|---|---|---|---|
| Opus | 0.88% | 1.52% | 0.18% | $0.35 |
| Astra | 0.89% | 1.60% | 0.17% | $1.20 |
| Sol | 1.90% | 2.48% | 0.36% | $0.27 |

First choices faulted, into each new language: Opus tr 0.8, ar 2.0, ro 0.8, fa 0.8; Astra tr 1.6, ar 1.4, ro 0.8,
fa 1.8; Sol tr 2.8, ar 3.6, ro 1.8, fa 2.2. The faults read are faults of translation (another sense, an
explanation for a word, the example translated), not of the form the rules ask for; one stray tatweel.

What a week holds, measured on the fill: 94,000 senses into nine languages moved claude-almo's week by 21 points,
so one such week is about 400,000 senses on Opus. At the plan's share Studio counts, a week of the larger Codex
account is about 110,000 senses on Sol and 26,000 on Astra.

The owner, the same evening: "yeah we can onboard 4 new languages if you checked that the quality is good enough".
Opus's first choices into them are faulted as often as into the nine (Arabic 2.0%, about Ukrainian's 1.6%), so:

- **The four are on `READERS`.** A batch that is asked from now on is asked for thirteen languages.
- **The senses translated before lack them.** `fill --more` draws every sense that has translations and lacks a
  language of the list into batches that name the languages asked for (`"to"`), fifty senses a batch
  (`BATCH_MORE`), named `a1+-en-00001.json`: the plus sorts before the hyphen, so the additions of a level are
  asked before that level's senses that have no translations yet. A sense is drawn once for the languages it
  lacks; an answer gives a sense that has translations only the languages it lacks.
- **`apply --again` keeps a language that left the list.** It writes the answer in the place of what the pass
  wrote for the languages of the list, and Dutch stays as it is.
- **Not done yet:** right-to-left display of Arabic and Persian in the web and mobile clients.

## Decisions

- Opus at high effort writes. Low effort lost a blind comparison to the old entries 9:17; Haiku
  lost to Opus 5:19 and wrote English definitions into other languages; Fable was level with Opus
  at more than twice the price.
- Words to write: the words of the catalogue's books plus the most frequent of each language, not a
  million up front. English goes down to Zipf 1.5 (about 65,000 words).
- An old or dated word is an entry with a time label; an old spelling is an alias.
- Prompt v4.10 is the writers' prompt since 18 November 2026 (v4.8 and v4.9 for a few hours each
  before it); `LEXICON_PROMPT_VERSION=v4.7` goes back to one list. A grammar value states how the
  word is ordinarily used, as a learner's dictionary prints it.
- Prompt v4.11 is the writers' prompt since 19 November 2026: v4.10 with `context` on a way of saying
  the word (the owner, 19 November). Entries of v4.10 stay as they are.
- The writer is not shown English Wiktionary's senses: it follows their number, and for every
  language but English they are fewer than the entry should have ("The evidence trial"). Shown
  the language's own edition as well it no longer shrinks, and a reader still counts no gain
  ("The second evidence trial"): evidence in the request is not the writers' default.
- The third model of the review loop is Gemini 4 Carbon at medium effort, paid by the call through
  OpenRouter (the owner, 20 November 2026): three families in three seats, and the rulings off the plan the
  writer works on.
- A written entry is reviewed by a second model family; the writer answers, and a third model rules
  where the two disagree (the owner, 19 November 2026). A change reaches the published copy when
  two models of different families call it a fault, or the third has ruled, and never against the
  sources on a fact they state. Wording and rarer senses are not looped until a count asks for it.
- A word whose only entry is of an older shape is written afresh, not mended (the owner, 18
  November 2026). The older entry is kept.
- A word said in more than one way in a variety has a transcription for each, the commonest first,
  and the stressed spelling for each where the language has one. A later one may carry a note:
  less_common, older, newer, careful, casual, regional, disputed. So German *unmöglich* and
  *notwendig* carry both stresses, English *data* both vowels, Portuguese *casar* its casual
  /ka.ˈza/. 570 English lexemes have two, 77 German, 73 French, 52 Portuguese, 13 Italian, 5
  Russian, 4 Spanish. German and English mark stress only in the transcription. What a second
  way can say of itself is little: its variety (en-US, pt-PT), the spelling it belongs to, and one
  note from seven. Of some 2,000 second ways 95 carry a note (34 of them Portuguese "casual"); the
  rest say only, by their place, that they are the less common. There is no "mainly" or "only" on
  a transcription as there is on a sense's region, no place inside a variety (the north of Italy,
  the south of England), and no comment in words. A word said differently in one of its meanings
  is two lexemes (*lead*), which is the only case settled by rule.
- A stressed spelling is the word's own spelling with one mark on a vowel. In Russian and Ukrainian
  the mark is the combining acute U+0301 after the Cyrillic letter (there is no ready-made
  character); in Italian it is the accented letter itself, grave or acute (è and é, ò and ó say
  which vowel). The audit checks it (`check_v4.py`): of 12,171 written, Russian has none wrong;
  Ukrainian had a Latin í and "ov" typed into two words and three with a letter changed, which
  ingest now rebuilds from the spelling with the mark on the same letter (`own_reading`); Italian
  has seven that respell a loanword (*bordò* for *bordeaux*) and one typing error (*vière* for
  *viene*), left for an eye.
- Japanese readings are held against the Japanese Wiktionary (62,000 spellings with their reading,
  `ja.native.readings.tsv`) and the accent table's rows: of 352 entries one reading is in neither,
  *大丈夫* read だいじょうふ, a rare reading that exists. Its pitch accents are not taken: of 9,500
  it has, 760 are Tokyo's and the rest Kyoto's and Osaka's. So every target language is held
  against its own Wiktionary (for English that is the edition the index is built from), and
  Japanese for its readings.
- Two meanings that are said and inflected alike are senses of one lexeme in every language
  (*bank*, *Schloss*, *avocat*, *брак*), although dictionaries number some of them as homonyms. A
  lexeme is split by sound, part of speech, gender or inflection (*lead*, *der/die See*, *Bank* with
  *Bänke* and *Banken*, *за́мок* and *замо́к*): what a reader hears and what the forms hang on.
  Splitting by origin would ask a writer for etymology, and get it wrong.
- es-ES writes *ll* as /ʝ/, as nearly all of Spain says it; the separate /ʎ/ is not marked.
- Glosses were not bought until 26 December 2026: the sheet had the definition in the word's own language
  and, for a reader who cannot read that yet, nothing. They are a sense's `translations` now ("Translations of
  senses").
- The audit accepts the weak vowels of *happy* and *situation* in English and the short close
  vowels of unstressed German syllables (*marginal*, *voran*), which the writers use of their own
  accord and rightly (`"also"` in the inventory files). That took the entries with a sound outside
  the list from 1,766 to 39 in English and from 342 to 4 in German. The prompts up to v4.6 do not
  list them, because a prompt entries were written with does not change; the next version will.
- Russian was a target language from 18 to 30 November 2026 and is not one now; its entries are
  kept. Japanese is on trial; Korean and Chinese have
  no settings.
- A sense has frames (patterns, each with an open place) and collocations (the words it is said
  with, no open place), at most five and ten. One frame is one pattern, and the clean entry carries
  it read into parts (`patterns`). An open place has one spelling per language (the
  table under Frames); German follows Duden (*jmdm.*, *etw.*). Ingest sorts and respells what was
  written before.
- A refusal costs half an entry, so a list holds only the kinds of word the writers mostly write:
  `healthy-<lang>`, from the index and the refusals counted so far. The gate stops a headword that
  is only the name of a person, a place or a firm, for the writers and the mender alike.
- Work happens on `develop` and is pushed at once.

## Sources and witnesses

A writer is a model and states things from memory. Everything else here is something outside the
writer that its work is held against. Nothing from a source is copied into an entry: a source
decides what is written, or says where an entry may be wrong.

**In use, by a program, on every entry:**

| Source | What it is | What it is asked | Where | Licence |
|---|---|---|---|---|
| Wiktionary, through kaikki.org's extracts | The English Wiktionary's entries for each language, 9 GB, read once into tables (`lemma_index.py`) | **Before a write:** is the spelling a word of its own, an inflected form, a name, another spelling, an abbreviation (the gate and the healthy lists). **After:** the gender, the plural, the stressed syllable and the sounds of every entry (`witness.py`); the stressed spelling of Russian and Ukrainian words (`check_v4.py`) | `lemma_gate.py`, `core_list.py`, `witness.py`, `check_v4.py` | CC BY-SA |
| Each language's own Wiktionary, through kaikki.org | The German Wiktionary for German, the Wiktionnaire for French, and the Spanish, Italian, Portuguese, Russian, Polish and Turkish editions: 1.7 GB, read into `<lang>.native.facts.tsv` by `open_sources.py`. Ukrainian and Swedish, which have no edition there, are read out of the French, Russian, Polish and German ones (`<lang>.<edition>wiktionary.facts.tsv`) | The gender, the plural, the stressed syllable and the sounds of an entry, beside the English edition's; the stress of every Russian form | `witness.py`, `check_v4.py` | CC BY-SA |
| CMUdict | 126,000 words of American English, every accepted way of saying each, with stress | The stressed syllable and the sounds of an English entry, for the United States (`open_sources.py` brings it into the witness's tables) | `witness.py` | BSD-style |
| Britfone | 15,000 words of British English in IPA with stress | The same for Britain | `witness.py` | MIT |
| OpenRussian | 60,000 Russian words with their stress in every form, and the gender of nouns | The gender of a Russian noun; the stressed spelling of a word and of its forms, beside Wiktionary's | `witness.py`, `check_v4.py` | CC BY-SA |
| Kanjium's accent table | The Tokyo pitch accent of 124,000 Japanese words | Is the accent an entry gives one the table has for that reading | `check_v4.accent_witness` | CC BY-SA |
| wordfreq | How often a spelling is met, in forty languages | Which words are worth an entry and in what order; the bands a sample is drawn from | `core_list.py`, `measure.py` | Data CC BY-SA |
| MeCab with its dictionary | A reader of Japanese text into words | Which dictionary word a spelling of the frequency list is a form of | `core_list.japanese` | BSD and its dictionary's terms |
| The symbol lists | Our own: the IPA symbols each variety may use, after its dictionaries (`inventories/`) | Is every symbol of a transcription one the variety has | `check_v4.py` | ours |
| The schema | Ours (`entry.schema.v4.json`) | Is the entry of the agreed shape; the writer's CLI refuses an answer that is not | the writers, `check_v4.py` | ours |

**In use, by a reader, on a sample:**

| Source | What it is | What it is asked |
|---|---|---|
| A reader of another model family (GPT Astra), and Claude Fable as a second | Models that did not write the entry | Which of seven kinds of fault each entry of a random sample has (`measure.py`). They are told to report only what a dictionary of the language would show, and are themselves measured by planted faults and checked entries |
| The example entries (`gold/`) | Five entries a language that a person has read and corrected | They are shown to the writer as the model of an entry, and to a reader, unmarked, to count its false alarms |
| The owner | Reads English, Ukrainian and Russian | Decisions, and the entries of those three languages |

**What October built for the schema-3 writers** (`score.py`, `wiktionary.py`, `entry_pipeline.py`),
and where each stands on 19 November:

- *CMUdict for English stress and sounds*: connected, above, with Britfone for Britain. It
  confirmed more than it found: of thirty English sounds that neither it nor Wiktionary has, one
  was a fault.
- *WikiPron for the sounds of English, German and Ukrainian*: nothing to connect. WikiPron is
  Wiktionary's transcriptions scraped into lists, and the witness reads the same transcriptions
  from kaikki's extract with the place and the standing of each.
- *spaCy, lemmatizing a form back to its lemma*: not connected. The index already knows from
  Wiktionary's inflection tables which word a form belongs to, which is surer than a tagger's
  guess; a check of an entry's forms against it is the piece to build.
- *Wiktionary's senses inside the writer's request, each written sense citing the ones it covers*:
  not connected. It changes what the writer is asked, so it is a prompt version with a trial and
  a count of its own, and the one change left that could lower facts and missing senses at the
  source and not after it. A first step that needs no model: the parts of speech Wiktionary files
  a word under, held against the lexemes an entry has.

**Not used yet:** Wikidata's lexemes (CC0: spellings and forms), Princeton WordNet and the Open
Multilingual Wordnet (synonyms, antonyms and sense links across languages; much finer than a
learner needs, 18 senses of *bank*), the catalogue's own public-domain books (examples and which
words readers meet). Duden, Le Robert, the RAE's dictionary, Treccani and the others are named to
readers as what to judge by and give the conventions the prompt follows (German *jmdm.*, *etw.*);
none is read by a program, and none may be copied.

**The dictionaries with a name, and what a program may read of them** (looked up on 19 November
2026; terms change, and each is to be read again before anything is built on it):

| Dictionary | What is offered to a program |
|---|---|
| Duden | A paid API (from 175 euros a month for 1,000 requests a day) for spelling, grammar and synonyms. No entries: no gender, plural, sounds or definitions |
| Le Robert | None. Its terms forbid building a database from the product; the libraries that exist scrape the site |
| RAE (DLE) | No official API was found; what exists is unofficial and reads the site |
| De Mauro, Treccani | None, and no open licence |
| Merriam-Webster | An official API with a learner's dictionary: free for non-commercial use up to 1,000 requests a day, by agreement for a product |
| Oxford, Cambridge | APIs by licence or application; Oxford has a learner's dictionary API |

So the named dictionaries cannot be loaded, with the possible exception of a licence for English.
They are reached in two other ways. A reader with a browser consults them a word at a time, as
GPT did with De Mauro for Italian: the review file can ask every reader to name the dictionary it
judged by. And for each language there are open sources made by specialists, which a program may
load whole:

| | Loaded | To load next |
|---|---|---|
| en | Wiktionary, CMUdict, Britfone | - |
| ru | Wiktionary, the Russian Wiktionary, OpenRussian | - |
| de | Wiktionary, the German Wiktionary | DWDS, which has an API for sounds and for collocations, its terms still to be read |
| fr | Wiktionary, the Wiktionnaire | Lexique 3, 140,000 words with sounds and gender, which the cloud session could not reach |
| es | Wiktionary, the Wikcionario | Nothing found; its sounds follow from its spelling and could be a rule |
| it | Wiktionary, the Wikizionario | No open pronouncing dictionary was found |
| pt | Wiktionary, the Wikcionário | No open pronouncing dictionary was found, which is where the entries are weakest |

The editions hold more than the witness reads so far: every inflected form of a word (a check of
an entry's forms, in place of October's tagger), its senses in the language itself (evidence for
a writer, or for a core sense that is missing), and the parts of speech it is filed under. For the
collocations the Leipzig Corpora Collection offers counts of which words stand together in each
language; its licence differs from corpus to corpus and is to be read first.

**What each can and cannot say.** Wiktionary is edited by volunteers and is uneven: it has the
gender of nearly every noun and a transcription for most common words, often one where a word is
said two ways, sometimes a dialect's beside the standard. So its word is a lead, never a verdict,
and the checks are as lenient as the fact allows ("Witnesses"). wordfreq counts spellings, not
words: an inflected form's count is given to its base word by the index. The readers are models:
they agree with each other on facts more than on wording, and they miss things, which is what the
planted faults measure.

**What has no witness.** The definitions, the choice and order of senses, the examples, the CEFR
levels, the labels and regions, the frames and the collocations are held against nothing but a
reader's judgement on a sample. That is most of an entry. The cheapest next witnesses: each
language's own Wiktionary; a corpus count for the collocations (is the pair really frequent); and
Wiktionary's parts of speech and senses for a core meaning that is missing.

Whether reusing Wiktionary's facts in bulk carries its share-alike terms is a legal question this
page does not settle.

## Pending, in order

1. ~~The backend reads schema 4~~ Done on 18 November 2026; what it left open is listed under "The
   backend reads schema 4", the translation line and the regular forms first.
2. **The citing pass**, and the evidence block in the writer for new words (v4.1 rules with v6's
   evidence and inflected-form rules).
3. **The second look over the whole list**: some 480 entries, $13 ("The second look"). Then
   the Spanish tap and trill and the Spanish stress as rules of ingest, by the spelling, and the
   Russian vowel before the stress checked from the stressed spelling.
   **Evidence, the second try**: counted ("The second evidence trial"). The reader sees no gain
   over writing without evidence, so the recommendation is to write with v4.11 as it is and spend
   on the review loop; the owner confirms. One decision of the owner's is still open: whether the
   bar for facts stays at two.
   **The review loop over the dictionary**: first ten entries through the Codex seat
   (`review_v4.py --langs en --take 10 --steps read`), then the 1,824 entries of v4.10, some $22
   on the Claude plan, and a sample of the outcomes read by the owner in the three languages they
   read.
4. **The older words**: 39,902 to write again, after the third sample has shown that v4.10 holds.
5. **Lists**: the healthy lists are to be run in place of the older queues. Fixed phrases are still
   the gap a learner feels (one entry in fifty lacks a phrase like *sans doute* at its word), with
   ingest linking each phrase to the words in it; where a list of them comes from and what the
   writer must be told first is under "When the dictionary has no entry", Phrases; the book-word list needs an export from the book
   processor, and will want `--names` for the places of a book. A list for Japanese needs a reading
   of its frequency list.
6. **Japanese**: the next few hundred words under v4.9 and a second count, on words of every
   band this time; the entries of v4.7 whose headword is also a suffix or an auxiliary, written
   again (`--rewrite-older`); an accent table that tells a word in kana from its homophones. Its
   list of thousands needs a reading that the top 250 got by hand. Korean and Chinese have no
   settings yet.
7. **Collocations a reviewer has read**, then **the two lists for the entries of before v4.8.**
   The split is by rule and by eighty trial entries; whether the collocations chosen are the ones a
   learner's dictionary would choose, and whether ten is too many, is a question for the next
   measurement, whose review file shows them. If they hold, a pass over the 31,900 schema-4 entries of before that returns only a
   sense's frames and collocations, as a patch like the mender's and keyed by the entry it read:
   some $0.02 an entry by the mender's prices, so about $640 for all of them and $100 for the
   5,000 most frequent. Not built. The clients show neither list yet.
8. **One set of checks**: `entry_checks.py` and `entry_repair.py` (schema 3) and `check_v4.py` and
   `ingest_v4.py` (schema 4) overlap.
9. ~~One owner of sense identity~~ Done with item 1: ingest owns it, the backend takes the id.
   Since 25 December 2026 the ids are in the written files ("The identifiers are in the entry's
   file"), which are on every machine that syncs; `out/lexicon-s4/` was shared for them from
   3 December until that day and is each machine's own again.
10. ~~The lookup normaliser (apostrophes, soft hyphens)~~ Done on 3 December 2026, accents with
   them ("When the dictionary has no entry").
11. ~~Entries that come back broken~~ Built on 3 December 2026: "Broken entries", below. Left of it:
   the server shows no count yet (its dashboard has no status file), and whether the amend should
   see Wiktionary's record for a missing pronunciation.
12. ~~One lexicon for both environments~~ Built on 3 December 2026 as a service of its own
   (`almonium-lexicon`) and waiting for its release: "One dictionary for both environments".

## Numbers

- `docs/LEXICON_PLAN_USAGE.md`: what the plans buy, cost per entry by model, the mend pilot.
- `lexicon/grounded_pipeline_results.txt`: October's evidence pipeline, its blind
  comparisons and Wiktionary's coverage of our headwords.
- `lexicon/review_pilot_results.txt`: the whole-entry review pilot.
- Audit of 17 November 2026 (`check_v4.py` over the data repository): 31,068 schema-4 entries in the
  six languages, $825 at list price; 95 (0.3%) need a paid patch, 248 are put right by ingest for
  free, 2,094 have IPA to settle. Senses per lexeme: en 1.63, de 1.89, fr 1.88, es 1.89, it 2.01,
  pt 2.04. English rejects: about 3,500 of 16,760 calls, about $46.

### Enrichment from books

Publication and editing leave chapter resolution to the manual command. Books and Discover
read completed passages through `internal/resolve/cached/`. Only an explicit Premium action
in the product starts a passage through `internal/resolve/`. Identical language, text and
resolver inputs share a job, including any subsequent gap matches.

Studio records a public original or adaptation's unresolved headword and contextual meaning when
it saves the chapter sense map. Equal requests share a queue row. The evidence stays in the
chapter, including the individual spans of a separated expression. Running
`resolve_book_senses <edition-slug> --chapter <sequence>` on an existing map queues its gaps
without repeating the chapter's model calls. All resolver languages can record gaps. The host
claims generation work for English, German, French, Spanish, Italian and Portuguese.

The factory checks unresolved gaps in all 35 book languages. Every 15 minutes it schedules a
bounded batch of due checks. An empty lookup or an unsuccessful sense match becomes eligible
again after 24 hours. The editor only sees published candidates and is asked again when the
candidates or passage change. A confirmed sense ID is revalidated and linked in current chapter
maps. The six writer languages follow their existing enrichment queue while work is active;
a declined request can still acquire a published match later.

The wanted-word daemon polls Studio's authenticated internal book-enrichment endpoint. Astra
checks the passage against current published candidates through the metered background gateway
(`lexicon_book_enrichment`). It can pick an existing sense, request the whole headword through
the dictionary's wanted-word queue, or propose a definition and example on a specific lexeme.
Cases the editor cannot place and entries the dictionary declines stay unresolved for review.
Approved senses live under `lexicon/out/enrichment` in the shared dictionary data. Ordinary ingest
and publication carry them forward. Studio patches current chapter maps only after the dictionary
returns the sense ID. Expired claims can be taken again.

## Discover autocomplete inventory

`lexicon/publish_suggestion_index.py` publishes one signed gzip snapshot per language to the
dictionary service. The five-minute publisher compares source revisions and retries incomplete
languages. It uses the largest installed wordfreq list for each language, the available Wiktionary
spelling TSVs, and the local and pinned upstream WikiPron lists. The committed `all-*.json`
headword lists supply approval. A Zipf score is available only where the frequency data or
approved list supplies one. Readers can see a spelling as soon as its language snapshot commits.
Publishing the inventory involves no entry generation.

Corpus and pronunciation data come from [wordfreq and its credited sources](https://github.com/rspeer/wordfreq#sources-and-acknowledgments)
and [WikiPron](https://github.com/CUNY-CL/wikipron), with spelling evidence from
[Wiktionary](https://www.wiktionary.org/).

### Measuring headword evidence

The [coverage snapshot](DISCOVER_COVERAGE.csv) compares each normalized suggestion in the
scratch local dictionary service with the English Wiktionary extract, using the exact language code.
It includes every app language and every language in the suggestion index. The 35 Studio
book languages are the source-language registry for books and passage resolution. The six
live writer languages are configured separately in `lexicon/prompting.py`.

The CSV counts the existing index before expansion. Each indexed spelling falls in one column,
in priority order: independent lexical sense or contraction (including a spelling with both
a lexical and an inflected sense), inflection with a named target, other evidence, or no
exact match. Broad-language and dialect codes are not merged. These are source-evidence
counts, not writer approvals. Additional suggestions are independent spellings supplied for
app languages whose index was empty. They have no assigned frequency or automatic approval.

To repeat the audit, export `lexicon.suggestion_word(language, normalized)` from the
dictionary service, one normalized spelling per line in a file named for its language.
Use the base inventory before this supplement for a like-for-like refresh. Export the app's
language codes, lowercase, one per line. In an empty output directory run:

```bash
gzip -dc raw-wiktextract-data.jsonl.gz | .venv/bin/python lexicon/discover_coverage.py \
  --keys keys --languages app-codes.txt --work-dir . --report coverage.csv --additions additions
```

The dated extract is identified by SHA-256
`5ff2c072f8099f2d2ce484bd6957bf179f046d2ad37bc36555edf8bb84cb5291`.
The publisher reads the resulting compressed spelling lists from `lexicon/discover_headwords/`.
Spellings are adapted from [English Wiktionary contributors](https://en.wiktionary.org/wiki/Wiktionary:Copyrights)
via [Kaikki's Wiktextract data](https://kaikki.org/dictionary/rawdata.html), used under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The derived spelling lists
are available under the same license.

### Additional Discover spelling sources, 6 December 2026

The supplemental spelling lists also include exact-language entry titles with a gloss from
the French and German Wiktionary extracts, and English Wiktionary titles explicitly categorized
for a variety. The import uses entry and sense categories on Chinese, Serbo-Croatian, Persian,
Azerbaijani, Rwanda-Rundi and regional German records. For Chinese it requires the named
variety's lemma category. For Bagri and Bhojpuri it uses main-namespace titles in the lemma
category. For Dari, Hazaragi, Kirundi, South Azerbaijani, Palatine German and Upper Saxon German
it also uses the corresponding English Wiktionary regional category. It excludes translation
targets, the Khams Tibetan phonetic list and categories that require mapping a narrower
variety to an umbrella language. The supplement contains only spellings missing from the
existing normalized inventory. Ideographic description sequences are excluded, and Dari and
Hazaragi titles must contain an Arabic-script letter. The [per-language import totals](DISCOVER_IMPORT_2026_12_06.csv)
were verified against the locally published suggestions. These files feed autocomplete with no writer approval.

Source editions are [English Wiktionary](https://en.wiktionary.org/),
[French Wiktionary](https://fr.wiktionary.org/) and [German Wiktionary](https://de.wiktionary.org/),
via [Kaikki](https://kaikki.org/dictionary/rawdata.html) and English Wiktionary's MediaWiki
category index. The derived lists use the same CC BY-SA 4.0 license as the original supplement.
French and German source gzip SHA-256 values are `61d27bfc4bef9eb8f19d6e280ebf310adb07196da41d2f5777ff5942bef66a28`
and `39ea559834e4cbcd2f1cc686037fc6ddc4590f29af94fd143292146ad9bf24c5` respectively.

### Shared Serbo-Croatian suggestions

The Croatian, Serbian and Bosnian snapshots also use glossed title spellings from the
English Wiktionary Serbo-Croatian (`sh`) extract identified above. The shared import
withholds spellings marked for a particular region or dialect in entry or sense metadata,
including labels on the corresponding spelling in the other script. An unmarked title
is eligible for autocomplete. It carries no writer approval or inferred frequency. Croatian
and Bosnian receive attested Latin-script titles. Serbian also receives attested Cyrillic
titles. The import does not generate transliterations. Existing regional lists still contribute
their own spellings independently.

| Discover index | Before shared import | New suggestions | After shared import |
|---|---:|---:|---:|
| Croatian | 58,818 | 22,300 | 81,118 |
| Serbian | 96,546 | 10,768 | 107,314 |
| Bosnian | 55,796 | 22,885 | 78,681 |

### Preparing additional entry writers

Dutch, Polish, Korean and Chinese (Standard Mandarin) have trial writer profiles alongside
Japanese. The entry schema requires a pronunciation on each lexeme, and the service validates
its regional variety. These profiles use the existing nl-NL/nl-BE, pl-PL, ko-KR, zh-CN/zh-TW
and ja-JP varieties. Mandarin uses tone-marked pinyin, Japanese uses kana, and the other
three pilots use broad IPA. Their phonetic symbol inventories have not undergone a separate
audit. Trial profiles have no Premium generation entitlement.

Each pilot has four independent headwords in `lexicon/headwords/pilot-<code>.json`. Build
its spelling and fact tables, then check the gates and render the prompts entirely offline
after the source download:

```bash
.venv/bin/python lexicon/lemma_index.py --langs nl,pl,ko,zh,ja --output lexicon/wiktionary/pilots
.venv/bin/python lexicon/prepare_writer.py
```

An existing extract can be supplied with `--from FOLDER`. The pilot tables sit outside
the autocomplete publisher's input glob. The trial lists have no approval effect; only
`all-<code>.json` supplies approval. A writer invoked explicitly for a trial uses an
unmarked review directory. Entry quality still needs evaluation before a pilot can become
a live writer language.

## Resolving a Discover passage

The product backend posts `{"language":"en","text":"She turned the offer down."}` to
`/api/v1/internal/resolve/` using the existing Studio secret. A 202 response means the
worker is resolving the passage. Repeat the same POST to read its progress or completed
result. Identical text, language and resolver version share one job. A completed response
contains the language and a list of sentences. Each unit has a headword, a resolution status
and one or more half-open Unicode code-point spans relative to its sentence. Matched units
carry a published `senseId`; missing units carry the proposed contextual meaning.

For a word sheet in Books or Discover, include the selected surface as `entry` in the same
POST. A read via `/api/v1/internal/resolve/cached/` never starts work. A completed full
passage can answer a word lookup. A targeted result covers only its selected unit, including
separated components, and cannot answer a full breakdown. With no occurrence offset,
repeated or absent surfaces yield an empty targeted result without spending quota.

The targeted cache adds the normalized surface and the word prompt, verification prompt and
schema to the passage identity. The worker looks up nearby forms, builds possible phrases
from their dictionary lemmas, then asks the live router about the selected unit in its sentence. The
candidate snapshot is retained across polling and retries. A proposed gap gets a second
lookup by canonical headword and a verification call before enrichment. A disagreement
on boundaries or headword leaves the unit uncertain. Both calls use the metered gateway.

Discover evidence stays with the submitted passage. It shares the book gap queue by language,
headword and contextual meaning. A subsequent read picks up newly linked senses. The same
writer languages in `dictionary/lexicon_writers.py` and the same recheck rules apply to both sources.

Staff can open the [resolver playground](/resolver/) from Entries, paste text and choose
a word occurrence or all words. Checking saved results never starts a job. Run resolver
uses Discover's queue and cache. Each row shows the marked parts, the selected meaning,
and the current dictionary senses for its headword. These may differ from the candidates
at the time of the original run. See [the trial](RESOLVER_TRIAL.md) for examples.

Live analysis also returns optional `grammar` on the unit where the pattern occurs.
The full passage request also returns `analysis` on each sentence. Its `label`
paraphrases the message, `explanation` connects the parts, and `groups` pairs
grammatical roles with text and sentence-relative ranges. Token IDs belong to
one sentence. The resolver constructs the displayed excerpts from those tokens,
including separated verbs. The overview travels with the lexical selection
in the same request. A targeted word request only analyzes the selected unit.

A live note has one or two `topics` with stable IDs and titles from the source
language's closed list in `src/almonium_studio/processing/grammar/<code>.json`.
The first supplies the English `label`. The resolver only writes the short
`explanation` tied to words in this sentence. Both the prompt and the allowed
IDs are part of the analysis key. Outside the catalog, leave grammar empty.

Each file maps a topic ID to its article. Give the rule, a clue for recognizing it,
two examples with exact focus spans and explanations, and a pitfall. Keep IDs stable
when revising a lesson. `public/languages/` exposes each list as `grammar` and
`public/languages/grammar/<code>/` serves that language's articles. Discover and
Reader link to `/languages/<code>/grammar/<id>` using the source language even
when a learner reads a translation. Article prose can change without invalidating
the resolver cache.

English
`verbForm` distinguishes past, participle, present and base independently of the
construction's tense. Other units leave it empty. Grammar is collected with the
lexical decision and adds no model call. The prompt and schema participate in the
passage key. Offline chapter jobs keep their own schema.

Sentence overviews and unit notes share the same translation batch. An overview
comes before its own sentence’s unit notes. The translated `roles` array follows
the original groups in order, leaving quoted phrases and offsets in the source.

Each live grammar note also carries the saved passage key as `ref` and its
zero-based occurrence `index`. Posting `ref` and a target language code to
`internal/resolve/grammar/` returns translated labels and explanations in this
order. Only `generate: true` queues missing translations. The shared result
stays in English while the translation is pending. Studio masks quoted examples,
checks that each comes back once and caches translations on the passage by
language. This uses the same live routing as the original analysis.

Both live paths look up contiguous expressions of three words and up. Each window
considers up to 1,000 spans, shortest first. A tap restricts those spans to ones
containing that token and also checks separated pairs and their lemmas. A full
analysis receives published expressions before choosing boundaries. The live
playground shows any grammar note beside its unit.

Live requests, including gap verification, use Studio's balanced tier at low effort.
The router ranks Sol and Sonnet by available allowance, then tries the frontier tier.
Fast models are excluded because of missed units in the passage trial. The paid identity
uses the actual provider and model line. The admission key uses the whole tier request.
Finished passage keys are unchanged. Offline chapter processing has its own model policy.

## Resolving family links for publication

The batch and live publishers use the clean entries to identify the target lexeme of a relation. A unique lemma and part of speech resolves directly. With homographs, Studio considers the source senses covered by the relation, its explanation and the candidate definitions and reciprocal links. For a confusable word the explanation must identify the destination because the source meaning can describe the opposite side of the comparison. Inconclusive evidence leaves a spelling-only link. A resolved relation carries the target UUID and homograph number in the publication. The batch publisher watches the target files as well as the source, including targets that have yet to arrive.
