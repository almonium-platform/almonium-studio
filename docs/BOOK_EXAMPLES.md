# Book sentences as dictionary examples

Status on 24 December 2026: **built.** The rules were measured for English and German on
23 December (the scripts and results of the trials are in `calibration/book_examples/`);
the build is described in "How it is built" below. French, Spanish, Italian and
Portuguese run on the English rules with their own small words; French and Spanish were
read by hand once the first answers came, Italian and Portuguese wait for more books.

## What it is for

When a learner looks a word up in Discover, show sentences from our books that use it,
each under the meaning it shows, with a link to that place in the book.

## How a sentence is chosen

Two steps. The first costs nothing; the second is one model call for a batch of words.

### 1. Free rules, when a book is published

The same pass that counts a book's words scores every sentence for every word in it
and keeps the best five for each word and part of speech in that edition
(`KEEP = 5` in `index.py`). For the 138 English originals and levels this was 747,590
sentences and 1,291,866 kept rows, in about 11 minutes on the laptop.

A sentence scores higher when it:

- has 8 to 18 words (5 to 30 allowed);
- starts with a capital and ends with a full stop, question mark or exclamation mark;
- has its quotation marks closed;
- has few rare words beside the looked-up one (frequency below 3.5 on `wordfreq`'s
  scale), and none the frequency list does not know;
- has at most one name;
- does not open with "and", "but", "so", "then";
- has no semicolons, colons, dashes or brackets;
- comes early in the book.

A sentence is dropped for a word when:

- the word is one part of a hyphenated word there (`horse-drawn`, `fine-looking`);
- the word occurs twice in it;
- it is speech written as it sounds (`goin'`, `'em`, `a-spinning`, `tha'`, `'tis`):
  scored at a fifth, which in practice removes it.

The build reads only the story: chapters marked as body (`Chapter.analysis_role`), and in
them paragraphs, dialogue, letters and block quotations (`PROSE` in
`dictionary/book_examples.py`). Front and back matter, headings, verse, notes and captions
are left out (in the trial a dedication showed up as an example for "kind").

### 2. A shortlist of 15, chosen for variety

For one word, across all books (`SHORTLIST = 15` in `trial2.py`):

- the places are shared between parts of speech in proportion to the entry's meanings,
  at least two each;
- one sentence a book, two an author;
- one pattern of neighbouring words once: the word before and the word after the
  looked-up one may not both repeat, and neither may appear more than three times.
  Without this, 14 of the 15 sentences for "charge" were "in charge of";
- one written form may take at most 9 of the 15 places;
- two sentences that start with the same 40 characters count as one (the same story
  printed in two books).

### 3. One model call: which meaning, and whether the sentence stands alone

Model `gpt-6.2-sol`, effort low, ten words a call (`BATCH = 10`). For each sentence
the model answers:

- the number of the meaning it shows;
- `0` when no meaning of the entry fits, with the meaning the book uses in at most ten
  words;
- `-1` when the sentence alone does not decide, or when two meanings both seem possible;
- whether a learner could follow the sentence on its own.

The rule for showing: **a sentence appears under a meaning only when the model named
that meaning.** `0` and `-1` are never shown. When unsure, skip (owner, 23 December
2026). A sentence marked hard to follow is kept only for a meaning that has no other.

### 4. More rounds for the meanings still empty

After the first call, a word whose entry still has a meaning without a sentence gets
another 15, up to three rounds, and stops as soon as a round finds no new meaning.
The next 15 are chosen so that they differ from what was found:

- only the parts of speech of the empty meanings;
- no sentence with the neighbouring words of a sentence already placed;
- sentences that share a word with the definition of an empty meaning go first, and
  only among sentences the free rules score 0.6 or higher.

The model is not told which meanings are wanted, so its answers stay unbiased.

## What was measured

Thirty English words, 206 meanings between them (`words.json`, `result.json`).

| | Meanings with a sentence |
|---|---|
| Best 5 sentences, no variety rules | 69 |
| Best 15, no variety rules | 96 |
| 15 chosen for variety, round 1 | 98 clear (111 any) |
| after round 2 | 135 clear |
| after round 3 | 146 clear |

Most of the 60 meanings still empty are ones these books cannot have: the trunk of a
car, a strike in baseball, the pound sign.

Of 1,094 sentences sent in the three rounds: 655 placed and clear, 239 placed but
marked hard to follow, 125 "no meaning fits", 75 "cannot tell".

Accuracy, checked by reading: in the first trial (one word a call, 450 sentences) no
placed sentence was clearly under the wrong meaning and about eight were arguable
between two close meanings. Ten words a call agreed with one word a call on 421 of 450
and is bolder: it places some sentences the single call left out, rightly ("the bows of
his dress tie") and loosely ("a fine family" as "very good quality"). The `-1` rule for
two possible meanings was added for that.

The hint rule of round two pulled poor sentences up in this trial (a long business
letter for "charge", a sentence with `'em`), so the 0.6 floor was added and rounds two
and three were asked again from the same first-round answers
(`result-with-floor.json`). With the floor, 139 meanings have a sentence instead of
146, and the share of later-round sentences the free rules score below 0.6 falls from
17% to 6%. The floor stays: seven meanings fewer, for sentences worth showing.

## German

Measured the same day on the public German shelf: 124 editions, 606,833 sentences,
1,441,744 kept rows. Only 39 of the editions are German originals (21) and levels (18);
the other 85 are our translations into German, and they hold 487,126 of the sentences.

What German needs beside the English rules (`SETTINGS["de"]` in `index.py`):

- its own quotation marks („ “ and » «) and capitals (Ä Ö Ü) for the checks on a
  complete sentence;
- the headword keeps its capital (`Bank`, not `bank`);
- rare words weigh less (`rare = 3.0`, an unknown word costs a fifth and not a half): a
  compound is rare without being hard;
- its own marks of speech written as it sounds (`hab'`, `'ne`, `nich`, `det`);
- **separable verbs.** "Sehr schnell zog es Schuhe und Strümpfe aus" is `ausziehen`,
  not `ziehen`. The particle (tag `PTKVZ`) goes back to the nearest finite verb before
  it and the sentence counts for the joined verb; a pair no frequency list knows is left
  out. Before this rule 100 of 270 verb sentences came back "no meaning fits" (37%),
  nearly all of them a separable verb offered for its base verb; after it 80 of 284
  (28%). `ziehen` went from 24 such sentences to 12, `halten` from 19 to 9.

Thirty German words, 149 meanings (`de-words.json`, `de-result.json`):

| | Meanings with a clear sentence |
|---|---|
| Originals and levels, round 1 | 77 |
| after round 2 | 87 |
| after round 3 | 90 |
| With our translations included, three rounds (run before the separable-verb rule, where the figure without them was 91) | 94 |

Read by hand, one sentence for each of the meanings found: none under a wrong
meaning. The meanings left empty are again mostly ones these books cannot have (a goal
in football, a set in tennis, `scharf` for spicy).

What differs from English:

- "No meaning fits" is more common: 143 of 843 sentences (17%) against 11%. Beside the
  separable verbs still missed, it is a word offered for an entry of another part of
  speech (the noun `Zögern` for the verb `zögern`: a lookup joins both spellings) and
  real gaps ("gut aufgehoben sein"). Its list is `de-missing-meanings.tsv`; rows that
  name a separable verb or the other part of speech are not gaps in the dictionary.
- The translations add little for the meanings of common words (94 against 91) and a
  great deal for how many words have a sentence at all: 27,698 with them, 12,415
  without.
- The language model misreads some forms: `schloss`, the past of `schließen`, is filed
  under `Schloss`. The meaning call still places those sentences correctly, under the
  verb.
- One round for one word costs the same as in English, 0.27 cents.

## German on Claude, and French and Spanish, first answers (24 December 2026)

Read by hand on production, clear placed sentences of randomly chosen words with the
meaning each was put under:

| Language | Asked by | Read | Under a wrong meaning |
|---|---|---|---|
| German | Claude Sonnet, strict note | about 40 sentences of 20 words | none |
| French | GPT | 32 sentences of 16 words | none |
| Spanish | GPT | 30 sentences of 16 words | none (one noun use of `joven` under the adjective's meaning) |

The splits that matter came out right: `halten` (a promise, a train stopping), `leiden`
(to suffer, to like), `gagner` (to reach a place, to earn), `devoir` (noun and "was to"),
`caer` ("caer en" for understanding, "caer en sus manos"), `aire` (a look, the air). One
German sentence in dialect the rules did not catch ("Wenn ich nu nach Hause komm").
First shares: French 2,364 placed, 371 "no meaning fits", 196 "cannot tell"; Spanish
2,226, 336 and 91. The "no meaning fits" answers name real gaps and fixed phrases
(`tomber` for falling in battle, `tout à fait`, `tener` an intuition).

## Cost

At API prices of `gpt-6.2-sol` ($2 a million tokens in, $10 out):

- one round for one word, 15 sentences: about 0.26 cents (these 30 words have seven
  meanings each; an average entry has 2.5 and costs less);
- all three rounds for the 30 words: 20 cents.

English today has 14,746 words with a usable sentence. About 40% of entries have one
meaning for each part of speech and need one round; the rest need two on average. That
is $50 to $60 for English.

On a plan, each Codex call carries about 14,500 tokens of its own before our text. One
word a call cost ten times as much as ten words a call. Use batches of ten or more.

Reading every sentence of every book with its words' meanings would cost about $800
for English; that is why the model only sees shortlists.

### What the built run costs (production, 24 December 2026)

The figures above are for our text alone. The built run goes through the plan workers'
queue, where every call also carries the CLI's own 14,500 tokens. The first two calls on
production (20 of the commonest words, 262 sentences, 212 placed):

| | A call of ten words |
|---|---|
| Tokens in / out | about 22,000 / 1,500 |
| At list prices | 5.6 to 6.3 cents, so 0.6 cents a word round |
| As the plan ledger counts it (`AIRun.estimated_cost_usd`) | 0.44 to 0.50 cents |

So the "$50 to $60 for English" above is too low for this route: it left the CLI's tokens
out and counted only words with a good sentence. With every headword the dictionary knows
(17,798 after 50 of 184 English editions) and about 1.6 rounds a word, English is several
thousand calls: about $20 as the plan ledger counts, close to a whole week of the larger
Codex plan, which the level judges also live on. The run is therefore taken in parts,
commonest words first (`--words`), and not in one go.

The first part, 24 December: 2,000 word rounds over the 944 commonest words (202 calls,
4.4 million tokens in, 0.3 million out; $11.80 at list prices, $0.54 as the plan ledger
counts, 20 points of the larger Codex plan's week together with what else ran that
night). Of 27,918 sentences asked about, 22,783 were placed under 3,510 meanings
(16,075 of them clear), 3,116 came back "no meaning fits" and 2,019 "cannot tell".
English has 26,032 headwords with a candidate sentence in 184 editions, German 41,457
in 124.

### One-meaning words (measured 24 December 2026)

From the 27,918 English sentences already answered:

| The word's entry has | Sentences | "No meaning fits" | "Cannot tell" | Placed, hard to follow |
|---|---|---|---|---|
| one meaning | 338 | 0.6% | 1.8% | 41% |
| several, one for the sentence's part of speech | 1,380 | 14.1% | 1.4% | 29% |
| several | 26,178 | 11.1% | 7.6% | 24% |

For a one-meaning word the model hardly ever changes where a sentence goes; what it
adds is the "hard to follow" mark. A word with one meaning for a part of speech is not
safe to place without it. The model is kept for every word (owner, 24 December: quota is
not the constraint). More words a call is still unmeasured.

### Claude as a second reader (24 December 2026)

`--seat` names who is asked; the default stays `codex:gpt-6.2-sol:low`. Thirty words
GPT had answered (406 sentences) were asked again of `claude-code:claude-sonnet-5-6:low`:

| | Same instructions | With the strict note |
|---|---|---|
| Both placed, same meaning | 332 | 317 |
| Both placed, different meaning | 5 | 3 |
| Only Claude placed | 29 | 20 |
| Only GPT placed | 3 | 20 |
| Neither | 37 | 46 |
| Called clear by GPT only / by Claude only | 0 / 82 | 89 / 23 |

On the same instructions Claude was bolder ("if I only knew" under "no more than") and
called a sentence hard to follow a seventh as often ("Their bodies covered her" passed).
With the note in `NOTES["claude-code"]` the two are about as careful as each other; the
differing placements are between near-identical meanings (a door as the opening and as
the panel). A Claude call carries no 14,500 tokens of its own: about 6,900 tokens in and
4,500 out for ten words, 0.3 cents as the plan ledger counts, 5.9 cents at list prices.
Which model answered a sentence is in the AI run ledger, not on the sentence.

## Meanings the dictionary lacks

Every `0` answer names a meaning a book uses and the entry does not have, for example
"bank: a raised slope or ridge of ground" (16 sentences), "miss: absent from where one
is expected to be", "out of countenance". The trial's 125 are in
`calibration/book_examples/missing-meanings.tsv`: word, the meaning in the model's
words, book, level, sentence.

**This is a list to read, not a queue.** Nothing on it is sent to the writers, and
nothing may add its rows to the gaps the writers work from (`LexiconGap`) without the
owner's yes (owner, 23 December 2026: "build a list out of it, but don't immediately
send off to producing"). When the full run is built, it writes the same columns and
counts how many sentences and books support each meaning, so the list can be read
from the most common down.

Some rows are too fine a distinction ("strike: to deliver a blow" beside "to hit
someone or something hard"); a count across books is what separates those from real
gaps.

## How it is built

One copy of the data, in Studio. The backend keeps nothing: it asks Studio when a word is
looked up.

| Step | Where | When |
|---|---|---|
| Free rules | `processing/example_sentences.py` (`VERSION`, `KEEP = 5`, `RULES` for each language) | — |
| Candidates of one edition | `book_examples.build`, rows in `ExampleCandidate`, one `ExampleBuild` an edition | queued after every publication (`dictionary.tasks.queue_book_examples`); skipped when the text did not change |
| Which meaning | `book_examples.tick` (and `tag` by hand), answers in `BookExample`, a word's progress in `ExampleWord`, calls under way in `ExampleAsk` | by itself, in the pipeline's 15-minute pass (`factory_tick`), where `BOOK_EXAMPLES_AUTO` is on |
| What readers get | `book_examples.public_examples`, `GET /api/v1/public/examples/?language=en&word=bank` | on every lookup, no model call |

The public route answers a headword from the stored rows alone (measured on production,
24 December: about 0.02 s); only another form of a word ("kinds", "ran") costs a call to
the dictionary to find its entry (0.2 to 0.3 s). The backend waits three seconds for the
answer and shows nothing after that.

Only headwords the dictionary has an entry for become candidates. `BookExample` keeps
every answer, also "no meaning fits" and "cannot tell", so that a sentence is asked about
once; only `placed` rows are ever shown.

The constants, all in `dictionary/book_examples.py`: `SEAT = "codex:gpt-6.2-sol:low"` (the default of `--seat`),
`SHORTLIST = 15`, `BATCH = 10` words a call (30 on Claude, `BATCH_OF`), `ROUNDS = 3`, `FLOOR = 0.6`,
`TRANSLATED = 0.85`, `PER_MEANING = 12` (the most the public route returns for one
meaning; the product shows three). A shortlist ranks a sentence by its free score times
how well the book's level suits a learner around B1 (B1 and unlabelled easier books 1.0
and 0.9, B2 0.8, C1 0.55, C2 0.4; `_fit`) times `TRANSLATED` for a translation.

What keeps it right over time:

- **A book's text changes** (a correction, a re-cut): the next publication builds its
  candidates again, answers about sentences that no longer stand in the text are deleted,
  and the public route checks each sentence against the paragraph before returning it.
- **An entry is rewritten**: a word's answers are kept with a fingerprint of its
  meanings (`ExampleWord.senses`); when it differs, the answers are dropped and the word
  starts again at round one.
- **A new book**: its words are opened again. A word whose meanings all have a sentence
  closes again without a question. A word that already had its three rounds is asked
  only about sentences of books built since it was last asked (`ExampleWord.updated_at`,
  which moves when an answer is recorded and at no other time) that share a word with
  an empty meaning's definition, and only once three such sentences from three books
  have gathered. Before 24 December 2026 it was asked about the whole library again:
  four editions republished after the first run reopened all 944 words it had covered,
  and the next run would have bought each a fourth round.
- **A book leaves the shelf** (unpublished, made private): its sentences are no longer
  returned at once, and its rows are removed at the next build of that edition.
- **A call fails or the plan's allowance is used up**: nothing is recorded for its words
  and they stay open; `--tag` stops and can be started again.

### Translations

Decided 23 December 2026 (owner: "yes allow translations, labelled, ranked below"):
sentences from our translations are shown, the product labels them as translated, and
they rank below sentences from originals and levels — in the shortlist by `TRANSLATED`,
in the product strictly after them.

### Running it

Library jobs run on production's Studio, not on the laptop.

```
manage.py book_examples                         # where it stands, by language
manage.py book_examples --build --language en   # editions not built yet; no model call
manage.py book_examples --build --only <slug>,<slug> [--force]
manage.py book_examples --tag --language en --words 2000
manage.py book_examples --tag --language de --words 2000 --seat claude-code:claude-sonnet-5-6:low
manage.py book_examples --missing --language en > missing.tsv
```

`--build` took about 45 seconds an edition on the laptop for the first few; most of it is
asking the dictionary which headwords it knows, which a run remembers between editions.
`--tag` asks one round for the commonest open words first, ten words a call, through the
plan workers' queue (`outside_calls`), and goes on to the next round of the same words
before taking new ones; `--words` is how many word rounds it may ask. This is the step
that costs (see "Cost").

### It runs by itself (24 December 2026)

Nothing is asked when a reader looks a word up: a lookup reads stored answers. The asking
is part of the pipeline (owner, 24 December: "maybe just make it a part of the pipeline?").
A published book's candidates are chosen at once; the 15-minute pass that drives the
productions (`manage.py factory_tick`) then calls `book_examples.tick`, which never waits
for a model:

1. it keeps the answers that have come for calls an earlier pass queued;
2. for each language it queues the next round for the commonest open words that no call
   still under way asks about, ten words a call, up to `AUTO_WORDS_UNDER_WAY`.

| Constant (`dictionary/book_examples.py`) | Value | What it limits |
|---|---|---|
| `AUTO_WORDS_UNDER_WAY` | Codex 2,000, Claude 4,000 (1,500 each until the laptop answered too: two Codex accounts then took 36 calls a minute and Claude 20 calls of 30 words, and both queues ran empty between passes) | words of one language in calls not yet answered, on each plan. Every pass tops the queue up to it and leaves alone the words under way, so the workers are never idle between passes. Each is more than its plan answers in 15 minutes (Codex about 270 calls of ten words, Claude about 400 with the workers to itself) |
| `AUTO_MIN_EDITIONS` | 20 | a language with fewer editions is not asked about yet: one sentence a book, so a thin shelf spends a word's three rounds on a poor choice (Italian has 2, Portuguese 13) |
| `HELD_REST` | 30 minutes | how long a seat is left alone after its plan refused a call (6 hours until 24 December 2026: a refusal is free, and a plan refilled within the day should be used at once) |
| `ASK_GIVEN_UP` | 6 hours | a call without an answer is given up and its words asked again |
| `AUTO_FAILURES_AN_HOUR` | 3 | a language with this many failed calls in an hour waits. A call given up for waiting (`ASK_GIVEN_UP`) is not counted: it says the queue was slow. On 24 December 2026 eight calls that had waited six hours behind the outage of that afternoon made German wait an hour, and were answered twenty minutes after they were given up |

There is no limit by the day. The first release had one (4,000 word rounds a language in
24 hours); it was removed the same day, 24 December 2026, at the owner's word, because the
first fill is done once. A seat whose plan refuses rests `HELD_REST` and the next one is
asked.

How fast it goes is the question workers (as many as the servers' load allows since 25 December 2026; 16 since
24 December 2026). Measured that day on production with 8: a call takes 23 seconds (median;
32 at the ninth decile), 573 calls in 95 minutes, 3% of the Pro Codex week, $1.00 as the
ledger counts. The owner wanted both Codex accounts used up within the day, their banked
resets expiring: hence 16 workers and a queue that is never empty.

Sixteen workers on one account were no faster than eight (18 calls a minute, each call 54
seconds instead of 23): one Codex account answers only so many calls a minute. With Codex
set to **Side by side** on the dashboard (every call starts at another account) the two
accounts answered 33 to 40 calls a minute together, 26 seconds a call.

The second Codex account is a Plus plan with a 5-hour window besides its week: some 240
calls (17% of the week) filled it, and it refused until the window reset. The owner's
second plan to use up is Claude, of which there are many: so both seats are asked at once,
Claude's accounts side by side too. The workers stayed at 16: 20 were tried and taken back within the half hour, the host having 4.5 GB free and a Claude call being twice a Codex call's 0.1 GB. What was left that afternoon: 111,000
words never asked about (10,000 done, the commonest first), some 21,000 calls; the words
found in ten sentences or more are 35,000 of them, some 6,600 calls.

Claude's first calls then took 96 seconds where they had taken 43: the host's four cores
were full (load 54, nothing idle), and a call's program stood ready to run for most of its
time, having used two seconds of a core in a minute. More workers would only have made
that worse, so a Claude call asks about 30 words instead of ten (`BATCH_OF`). Measured on 30
French words, 205 sentences: one call of 30 and three calls of ten gave the same answer for
195; the ten others were "cannot tell" against an answer, never one meaning against
another. The call of 30 took 63 seconds, the three 87 together; 15,500 tokens in and 9,200
out against 18,700 and 10,400. Codex stays at ten, which is what was measured there.

Sixteen workers were too many for this host. At 14:04 UTC that day a release could not
stop its old containers in the 70 seconds it allows, the load being about 50; both sets
of containers then ran side by side (32 question workers), swap filled, the load reached
123 and the host, almonium.com with it, did not answer for some ten minutes. The release
was run again and removed the old set. `ask_places` is 8 again, with 4 GB.

Who is asked is `BOOK_EXAMPLES_SEATS`: `codex:gpt-6.2-sol:low` and
`claude-code:claude-sonnet-5-6:low`, both at the same time since 24 December 2026 (until
then Claude only while Codex's plan had refused), each about other words, their calls
queued in turn so that the workers are on both plans at once. A seat whose plan refused is
left out for `HELD_REST`.

`BOOK_EXAMPLES_AUTO` is on only in production's Studio (the infra Compose template). The
laptop runs the same pass over a stale copy of the library and must not pay for it.
`manage.py book_examples` shows the calls under way; `--tag` by hand still works and is
only needed to hurry a language along.

### What the product does with it

The backend's `GET /public/discover/examples/{language}?entry=` asks the route above,
drops sentences from books the reader's country may not open, takes each book's title,
author, level and kind from its own record, and returns at most three sentences a
meaning, one a book: clear ones first, originals and levels before translations, then by
score (`docs/ACCESS_MATRIX.md` there: free for everyone). The web reader opens the
chapter and finds the sentence by its text; the paragraphs carry no ids there.

## Not decided yet

- French and Spanish have no measured rules of their own (they run on the English rules
  with their own small words) and no count of meanings covered; see "German on Claude,
  and French and Spanish, first answers" for what was read. Italian and Portuguese wait
  for more books.
- The 9-of-15 limit on one written form caps a word with a single form (an adverb) at
  nine sentences a round. Measured that way; not revisited.
