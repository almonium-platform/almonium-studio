# Book sentences as dictionary examples

Status on 23 December 2026: **measured for English and German, not built.** Nothing in Studio, the backend or
the clients reads this yet. The scripts and the results of the two trials are in
`calibration/book_examples/`.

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

Not yet possible outside Studio, to add in the build: leave out front matter and back
matter by the chapter marks (a dedication showed up as an example for "kind").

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

## Not decided yet

- Where the chosen sentences are kept and how Discover asks for them.
- Whether sentences from our levels are labelled differently from the author's own.
- Whether sentences from our translations may be shown as examples at all. In German
  they are four fifths of what there is.
- French, Spanish, Italian and Portuguese: not measured.
