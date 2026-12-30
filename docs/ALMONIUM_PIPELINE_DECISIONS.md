# Book pipeline: decision record

**Date:** 2026-09-13
**Status:** decisions, not options. Overrule with a reason.

---

## 1. The edition tree

**Invariant: every derived edition has exactly one parent, and the chain is
monotonic in distance from the author.**

```
Work
└── original (es, C2 computed, C2 editorial)
    ├── modernised (es, C1)          ← one step: lexis and syntax only
    │   ├── B2 adaptation (es)       ← derives from modernised
    │   └── B1 adaptation (es)       ← also from modernised, NOT from B2
    ├── AI translation (uk, period-faithful)
    └── PD human translation (en, inferred alignment)
```

**B1 derives from the same source as B2, never from B2 itself.** Chaining two
AI paraphrases compounds drift and destroys your ability to regenerate one rung
without the other. The vocabulary-subset property you'd gain is not worth
generation loss.

**Adaptations chain from the modernised edition when one exists.** Adapting
raw Cervantes to B2 asks one model call to do two unrelated jobs, and the label
must say which ancestor it came from.

### When to modernise

Two signals, one operator decision. Never automatic.

1. Publication year — pre-1900 is elevated risk, pre-1800 near-certain.
2. Archaism score from chapter analysis — share of tokens the model flags as
   obsolete or no longer current.

If archaism exceeds threshold on a majority of chapters, the edition page
*recommends* modernisation with the evidence. The operator confirms. Period-
faithful Poe is a legitimate product; a modernised Dickens is a small crime.

### How far modernisation goes

**Test: could a writer today have written this sentence, and if not, is the
obstacle the language or the content?**

| Change | Verdict |
|---|---|
| `ere` → `before`, `thou hast` → `you have` | Modernise |
| Obsolete spelling, dead idioms | Modernise |
| Long Victorian subordinated periods | **Keep** — that is style |
| Carriages, valets, social forms | **Keep** — that is setting |
| Imagery, metaphor, sentence rhythm | **Keep** |

Modernisation changes how it is said, never what is said or what is depicted.

### Which levels to generate

**At most two rungs below the source, never below B1.**

- C2 → C1, B2
- C1 → B2, B1
- B2 → B1
- B1 → nothing

Below B1 the adaptation stops being the book and becomes a plot summary with
character names. That is a graded reader, which is a different product and
Beelinguapp's territory, not yours.

### Abridgement

Separate operation, rare, only above ~150k words. **Cut whole scenes and
chapters; never compress prose.** What remains must still be the author's
sentences. Anything else is a retelling and should be labelled as one.

---

## 2. Chapter as a first-class analytical unit

Yes. The model already exists between Edition and ContentBlock; what it lacks
is analysis. Add to Chapter:

- `cefr_estimate`, `cefr_confidence`
- `archaism_score`
- lexical profile (mean sentence length, clause density, band distribution)
- `summary` (2–3 sentences)
- `hard_words` (above the chapter's band)
- `first_encounter_words` — useful words appearing here for the first time in
  the book
- `content_flags`
- `themes`, `setting`

Book level is the **75th percentile of chapter levels**, stored with min, max,
and confidence. The operator's `cefr_level` remains a separate editorial
override column and must never be overwritten by republication.

Within-book variance is large and real — Frankenstein's frame letters and the
creature's monologue are not the same text — so a single book-level badge
without per-chapter data will mislead readers.

---

## 3. CEFR estimation: LLM primary, deterministic as the referee

CEFR is a judgment about communicative complexity, not a formula. Sentence
length and frequency bands correlate with it; they do not constitute it. A text
of short sentences about abstract moral reasoning is not A2. Calibrating
deterministic features properly needs a labelled corpus you do not have and
would have to build by hand.

So:

- **LLM judges**, from the whole chapter.
- **Deterministic features go into the same artifact as evidence**, not as the
  primary signal. They cost nothing and you already compute them.
- **Disagreement of two bands or more raises a review warning.** That is where
  the deterministic path earns its keep.
- Store computed estimate separately from editorial level. Always.

### Feed whole chapters, not snippets

Snippets would suffice if CEFR were all you wanted. It is not. Summary,
archaism, hard words, themes, content flags, and register recommendation all
need the whole chapter, and input tokens are the cheap half. A 5,000-word
chapter is roughly 7k input and 300 output; a 24-chapter book lands well under
a dollar at flash tier with batching.

### What to extract in the same call

Worth taking:

- CEFR with evidence (vocabulary, syntax, register) and confidence
- Archaism score + `modernisation_would_help`
- Chapter summary — feeds SEO, the reader's "previously", and resumption
- Hard words with band
- First-encounter vocabulary
- Themes, setting, named characters — powers recommendation and search
- **Content flags** — period racism, violence, sexual content, suicide. Public-
  domain literature is full of the first, your audience includes teenagers, and
  you want this on file before a parent writes to you rather than after.

Not worth taking here:

- **Comprehension quizzes.** They go stale the instant you adapt the text, they
  test reading comprehension rather than vocabulary, and they are off-mission.
  If you want them later, generate per-edition, not in the analysis stage.
- Difficulty of individual sentences. Too granular to act on.

---

## 4. Adaptation: pass every chapter, tell the model what you found

Do not skip chapters already at the target band.

**Uniform pass, level-aware instruction.** For a chapter already at B2 in a
B2 adaptation, the prompt says so and asks for minimal intervention. You get:

- Consistent voice across the edition — mixing original and adapted chapters
  reads as tonally broken even when each is individually fine
- Uniform provenance labelling, rather than per-block machine-generated flags
- A `blocks_changed` ratio per chapter, which is a QA signal: a chapter that
  changed 2% when the estimator said it was two bands high means something
  failed

The cost of not skipping is a couple of dollars per book. Not a consideration.

---

## 5. "See the original" — yes, as a toggle, not a reading mode

Sustained side-by-side reading of two versions of the same text in the same
language has no pedagogical value. You are comparing paraphrases, not learning.

But a per-paragraph reveal is worth building:

- It earns trust in the adaptation — the reader verifies you did not butcher it
- It is a genuine wow moment and a good screenshot
- It costs nothing; `align_group` already makes it a join
- It doubles as a **ladder prompt**: "You have been reading at B1. Here is this
  paragraph at C1." Nobody else can offer that, and it is a retention mechanic
  rather than a novelty

Gate the toggle, not the reading. The adapted edition is the product; the
original is the reveal.

---

## 6. SEO: one page per chapter

Agreed, and it is the highest-leverage thing the pipeline feeds.

Each chapter page carries: full text in both languages, CEFR, summary, useful
words with frequency, first-encounter vocabulary, and links to adjacent
chapters and other editions of the same work.

One book becomes 24 indexable pages instead of one, and the summary plus word
list is what keeps them from reading as thin duplicate content. The
auto-generated "most useful words in chapter N" list is a second long-tail
surface that falls out for free.

Server-rendered. An Angular SPA will not rank.

---

## 7. Book-sourced examples in Discover

Strong yes, and it needs no IR system.

You already produce every sentence with stable offsets during the sentence
stage. Add one table, populated in the same pass:

```
lemma_occurrence
  lemma, language, edition_id, chapter_id, block_id, sentence_id,
  sentence_cefr, is_first_encounter
  INDEX (lemma, language)
```

A 100k-word book yields roughly 80k rows. Fifty books is four million. That is
an ordinary Postgres index, not a search problem.

Ranking for a lookup, in order:

1. Sentences from the book the learner is currently reading
2. Books in their library or already started
3. Any book in the catalogue, preferring sentences where every other word is at
   or below their level

Then: **link back to the book.** "This word appears in *Der Vorleser*,
chapter 3 — read it there."

This is a real differentiator. "Example sentences from real books you can go
read" beats a generated example sentence decisively, it closes the loop between
Discover and the reader, and it is one of the few features where your content
investment produces compounding product value rather than just catalogue size.

---

## 8. Private imports

**Same ingestion and normalisation. No translation. No adaptation. No parallel
editions. No sharing.**

The legal line here is sharper than the hosting question. Hosting a user's own
copy of a book has safe-harbour arguments. Generating a Ukrainian translation
or a B1 adaptation of a copyrighted novel on your servers is creating a
derivative work, which is precisely what copyright protects and where no
safe harbour helps you.

Private imports get: ingestion, sentence splitting, lexical profile, level
estimate, word lookup, save-to-cards, reading progress. That is a complete and
genuinely valuable product.

**Two consequences.**

First, private imports become almost free — deterministic NLP only, no model
calls beyond level estimation. So **3 per month is too stingy.** Make it a
library cap rather than a rate cap: **10 imported books held at once**, delete
to make room. Easier to reason about and it is storage you are actually
limiting.

Second, add a **"request this for the public library"** action on any import.
If the title is public domain, it routes into your catalogue queue. User demand
then drives your content roadmap instead of your guesses, which is the cheapest
catalogue prioritisation signal you will ever get.

---

## 9. Language support: capability is per (language, feature)

Your instinct is right. Do not limit the language list. 130 on the backend,
support varying underneath.

The mechanism: **capability resolves per feature, at runtime, from a table.**
Not a global tier per language.

```
language_capability
  language, feature, level, provider
```

Features resolved independently: `sentence_split`, `tokenize`, `lemmatize`,
`pos`, `morphology`, `frequency`, `tts`, `translation`, `books_available`,
`collocations`.

So Ukrainian resolves spaCy + wordfreq + TTS + books. Welsh resolves regex
sentence splitting, no frequency, no books, LLM-only lemmatisation. Both work.
Welsh gets a plainer Discover sheet and manual cards, which is a real product.

Three rules:

1. **Never block a language. Degrade.**
2. **Never render a control that will fail.** Hide the feature, do not disable
   it with an error.
3. **Be honest at the picker** — a small support indicator, not a warning that
   blocks.

The LLM is the universal fallback for anything spaCy cannot do. It will
lemmatise Welsh; it just will not do it for free, so cache aggressively.

The spaCy ceiling of ~24 languages genuinely does not constrain you, because
you will not have books in languages spaCy does not cover. Overlapping
constraints resolve naturally when each is expressed as its own capability
rather than as one tier.

---

## 10. Phrase-level alignment

Layer on top of sentence alignment. Pair-specific. Generated only for pairs
someone opens. Cached forever.

**Do not start with an LLM.** Word alignment is a solved NLP problem with free
offline tools. Look at `awesome-align` and `SimAlign` — both use multilingual
transformer embeddings to produce unsupervised word-level alignments. Then
group words into phrases using the dependency parse: a phrase is a subtree
whose aligned counterparts are contiguous on the other side.

Pipeline:

1. Sentence pair from the existing alignment
2. Word-level alignment (offline model)
3. Group into phrases via dependency subtrees
4. Confidence score per group
5. **LLM only for low-confidence groups** — idioms, separable verbs, anything
   where the grouping is genuinely ambiguous

**Store as character ranges on both sides, keyed to sentence IDs.** Never word
indices; a tokeniser change silently corrupts every stored alignment.

A separable German verb maps as one unit with two discontiguous ranges. Make
sure the schema allows multiple ranges per side from the start.

---

## 11. Bugs and gaps to close before anything above

| Issue | Why it matters |
|---|---|
| Backend `cefrLevel` is NOT NULL, processor allows null | Publication fails or writes garbage |
| Republication overwrites operator-corrected level | Editorial work silently lost |
| Editorial level and computed estimate share one column | Cannot ever compare them |
| `UserErrorReport` is a model with no workflow | Your only QA on machine translation at scale |
| No language-mismatch QA gate | A mislabelled EPUB ships as the wrong language |
| No chapter-size gate | Split failures publish silently |
| Register stored inside the translator string and re-parsed | Make it a column |

Status, 2026-09-18: the register is a column (`Edition.literary_register`,
migration 0021) and the editorial level is separate from the computed estimate
(P1-2). The language-mismatch and chapter-size gates and the `UserErrorReport`
workflow are still open. The `cefrLevel` nullability and the republication
overwrite need a check against the current backend before they are closed.

---

## 12. The thing worth saying plainly

The pipeline is now more finished than the reader.

Frankenstein exists in Ukrainian at 815 of 815 aligned blocks, with provenance,
cost accounting, and a tombstone if you delete it. There is no public page
where a stranger can read a single paragraph of it.

Everything in this document is correct work. None of it is the next work. The
next work is one server-rendered chapter page with that Ukrainian text beside
the English, indexable, with a sign-up card at the bottom.

---

## 13. The adaptation floor is found per book, never promised

**Decided 2026-09-18.** We do not force a book down to a level by abridging
it. An adapted edition keeps every proposition, image and degree of certainty
of the original; the level it lands at is whatever that constraint allows.

Evidence that settled it, on Frankenstein: five B1 prompt versions and a
Terra high-reasoning run all judged B2 by a judge that passes calibration
(known B1 → B1, published B2 → B2, original → C1); the published B2 edition
is B2 in 32 of 32 windows, so there is no hidden B1 core; adapting the B2
edition to B1 in a second pass still judges B2 and adds a material meaning
change on top of the minor drift (`docs/evidence/b1-20260918/`). Pushing
harder trades fidelity for a label, and the label is the thing we must not
sell. Full record in [ADAPTATION_PILOT.md](ADAPTATION_PILOT.md).

Consequences:

- **`adapts_to` is per-book metadata**, discovered by pilots and recorded
  with their evidence, and it is the lowest level a faithful adaptation of
  that book reached its gates at (blind difficulty judge at target, fidelity
  audit clean or with documented acceptable findings). Frankenstein:
  `adapts_to = B2`. It is never set by hand and never before the pilot.
- **The library shows it.** A book's card lists the editions it actually
  has and the levels they reach. Product copy states the rule, not a level:
  "adapted down to the lowest level that keeps the author's meaning".
- **No page promises a level in advance.** Marketing, plan features and
  onboarding may not name B1 (or any level) as something every book gets.
  Fixed in the web client on 2026-09-18 (`almonium-fe b07c669`).
- **Abridged retellings are a different product**, if we ever want them:
  disclosed as retellings, judged on readability and coverage rather than
  fidelity, chosen for books whose content suits it. Not on the roadmap.

## 14. An adaptation's level promises its wording, and the judge is a panel

**Decided 2026-10-05, by the owner.** Section 13 stands: the floor is found
per book and never promised, and nothing is abridged. What changed is who
judges and what the level means.

What we learned, on Frankenstein on 2026-10-04:

- **The September judge could not tell B1 from B2.** Given B1 attempts and
  B2 adaptations of the same chapters, the chapter-analysis model called all
  sixteen B2, although they differ measurably (2.0 to 2.5 percent rare words
  against 4.1 to 5.3). Opus 5.5 and GPT-6.1-sol, asked the same blind
  question, separated them and agreed on 17 of 18 texts. So "five prompt
  versions all judged B2" was evidence about the judge at least as much as
  about the book. None of the judges is validated against human-rated text.
- **A judge wavers at a boundary.** The same judge read the same text B1 once
  and B2 once.
- **Ideas raise a holistic level that no rewording lowers.** The
  confrontation with the creature read B2 for its allusions and sarcasm
  while its sentences were plain.

The rules now:

- **A level on an adaptation promises the wording**: the vocabulary and
  sentence structure. The author's ideas, allusions and irony stay as
  written and do not count toward it. The judges of an adaptation are told
  to rate the wording alone (`ai/chapter_analysis.py`, `WORDING_NOTE`).
- **The judge is a panel** (`DIFFICULTY_JUDGES`): each judge reads the text
  three times and its middle reading counts; the strictest judge decides.
  (Since 25 December 2026 one judge at the target is enough: see "One judge
  at the target is enough" at the end of this document.)
  With no panel configured, a deployed environment keeps the single judge.
- **A chapter read above the target goes back to the adapter once** with
  what the judges cited. The revision stands only if they read it easier.
- **Front and back matter may sit above the target.** Only substantive
  chapters hold a level; an author's introduction is an essay.
- **Fidelity is audited by two auditors from different vendors**
  (`FIDELITY_AUDITORS`). A material finding only one raised holds the gate
  only if the other confirms it. A probe's sampled chapter fails on fidelity
  when more than a tenth of its blocks carry a material finding; every
  finding of a full edition still goes to the editor's queue and holds
  publication there.
- **A whole adaptation is held to what its probe passed at**: the same
  judges read every chapter (`check_adaptation_wording`), and where they
  have read a chapter's current text, theirs is the level its gate uses.

Under these rules the B1 probe of Frankenstein passed on 2026-10-05 (Letter
I, Chapter X after one revision, Chapter XXIII). `adapts_to` still changes
only when a full edition passes both of its gates.

The library's own chapter levels were settled the same day (section 15): the
judges read originals too. Whether the reader should be told which chapters
of an adaptation carry demanding ideas at plain wording is a product
question, open.

## 15. A book is finished without a person, and one judge reads levels

Decided by the owner on 2026-10-05, after a week in which the pipeline grew a
second judge, a second checker and three ways to mend a chapter beside the
ones it had.

- **The pipeline must be able to finish a book with nobody reading it.** The
  owner will prepare books in bulk, in languages they cannot read, and sign
  them off on the judges' and auditors' word, with corrections applied
  automatically and promotion as an explicit switch. Review by a person
  stays possible and is never required: in the automatic flow a review item
  is a note, not a gate.
- **One judge reads levels: the pair.** The level of every chapter, of an
  original as of an adaptation, comes from the configured judges
  (`DIFFICULTY_JUDGES`, on the owner's machine Opus and gpt-6.1-sol
  together, not either alone). gpt-5.6-luna is retired as a judge of
  levels: it read B1 attempts as B2 and disagreed with both stronger models,
  and its estimate beside theirs was the "25 chapters at B2, one chapter
  blocking" mismatch on the B1 Frankenstein.
- **The level of an adaptation is not a ceiling on every chapter.** One
  substantive chapter in ten may sit one level above the target when the
  judges disagree about it (`SPLIT_CHAPTER_SHARE`; removed on 25 December
  2026, when such a chapter came to hold the target however many there are:
  "One judge at the target is enough"). The strict ceiling took
  the stricter of two judges on every chapter, so among thirty chapters one
  wavering reading held a sound book: the B1 Frankenstein stood at 27
  chapters B1 and one, its last, read B1 by Opus and B2 by gpt-6.1-sol after
  three rewrites. A chapter both judges read above the target, or one two
  levels above, still holds the book, and so do more disputed chapters than
  the allowance.
- **The production** (`productions/production.py`) is that pipeline for
  adaptations. It starts the same jobs a person started and asks the same
  gates; it adds no judgement of its own, only an order, limits on how often
  anything is tried, and the rule for corrections: one is written in when
  more than one model stands behind it (both auditors raised it, or the
  other confirmed it), and the chapters it touched are audited again rather
  than taken as read. Translations go through it too, after the levels and
  independent of them: written, read by the two editors, corrected where
  both stand behind a correction, held only by a serious agreed finding that
  could not be placed.
- **A production asks about copyright before it spends.** Almonium decides
  whether a work may be prepared (free in both Ukraine, where editions are
  made, and Germany, where they are hosted) and the processor only asks:
  the production's first step is the backend's rights check, and a
  protected work is held with its explanation. An unknown verdict or an
  unanswered check goes ahead and is logged, because the publication is
  checked again and refused with HTTP 409 there; a refusal is recorded on
  the publish run as Almonium's reason, not as a transport failure. The
  per-step buttons on the edition page are not gated: a person pressing one
  has chosen to.
- **Judges read once, and three times only where they disagree.** Of 48
  texts both judges had read three times, their first readings gave the same
  level on 37; Opus never gave two different levels for one text, and
  gpt-6.1-sol did on 11. Stopping at an agreeing first reading would have
  changed one verdict of the 48, from "one judge a level above" to "at the
  target", which the allowance for disputed chapters grants anyway, and
  makes 188 calls where there were 336. Where the first readings differ each
  judge reads twice more and its middle reading counts, as before
  (`pilot_difficulty.panel_readings`). A single configured judge still reads
  `DIFFICULTY_READINGS` times: it has nobody to agree with.
- **A Claude call is costed at the CLI's own price of it**
  (`pricing.plan_priced`), and the CLI's prompt cache is off for these
  requests. The price table undercounted Claude by about 40%: the CLI wrote
  every prompt to a one-hour cache at a premium and a chapter is never read
  back from it. The plan's meter can be read in code after all
  (`claude_meter`, the /usage screen), on a meter every Claude Code session
  of the account shares.
- **A translation review reports serious findings only, and nobody rules.**
  The first review asked two editors for everything they would change, had
  the translator's model write a final wording for each correction and a
  third model (Fable) rule on every disputed and stylistic finding: 1,286
  findings and about USD 7.30 on Frankenstein, against USD 1.08 for the
  translation. The owner: "rest is stylistic noise". The editors now report
  only what misleads or stops a reader; a finding one raised alone goes to
  the other, whose yes confirms it and whose no leaves it for a person
  without a replacement. The final-wording pass and the adjudicator are
  gone, as the adaptation audit never had them.
- **Luna keeps the easy work**: bibliographic metadata, and chapter notes
  (description, recap, themes) where no judges read, which the owner likes
  and which a privately uploaded book should get too.
- **How it is built**: the judges did not become a second pass beside the
  chapter analysis; they became it (`chapter_analysis.edition_spec`). A
  judge answers the same contract the single model did, so the strictest
  judge's reading of a chapter carries its level, its evidence and its
  description and recap, and everything downstream (the book's level, the
  ladder, the adaptation gate, the published projections) reads one source.
  An original is read once per judge, by the whole rubric: its level is a
  label drawn from all its chapters. An adaptation is read three times, for
  its wording: each chapter has to hold the level. Known waste, left for the
  next change of the judges' prompt: every reading writes a recap, and only
  the strictest judge's is used.
- **All three ways to translate stay**: Codex on a plan, Claude Code on a
  plan, and the paid API with gpt-5.6-terra. The plan CLIs are a workaround
  that works on one machine; prices and tools keep changing; the processor
  must be able to run on the paid API alone, at least in principle. Which
  plan translates is a matter of quality for the price at the time.
- **A Claude model is named with its version** in settings and records
  (`claude-opus-5-5`), so a judge cannot change under its own readings.
- **Every answer is held to its schema and a failed call is tried again**
  in the plan CLIs' wrappers, so that one bad answer cannot fail a book.
- **Privately uploaded books** are a second path through the same
  processor: no translation is offered for them (copyright), chapter notes
  are.
- **The marginal notes are written by gpt-6-astra where a plan is there**
  (`GLOSS_WRITER`). On six passages of Frankenstein, three writers under the
  same brief and two other models judging blind: astra was ranked first (75
  of 78 judgements "good", none "wrong"), Opus second (79 of 82, two
  "wrong"), gpt-5.6-terra last by both judges (56 of 62, none wrong, and the
  fewest notes). On the plan astra costs about what terra costs on the API.
  With no wrong note in 39, one writer is enough: no second model checks the
  notes, and a person still approves them before readers see them.
- **Passages the owner rates** (`calibration/level_passages.json`,
  `manage.py judge_passages`): ten passages, the same paragraphs at three
  levels among them, to hold the judges against one person's reading.
- **The writers rank each other** (`manage.py compare_writers`, results
  under `calibration/compare/`). On 2026-10-09, eight passages of Bleak
  House, four writers (Opus 5.5, Fable 5.1, gpt-6.1-sol, gpt-6-astra) and
  the same four judging blind, counting only what the other three said of
  each writer (mean rank of 4, lower is better):
  - Ukrainian translation: astra 2.08, sol 2.29, Opus 2.79, Fable 2.96.
    Both GPT models beat both Claude models in every judge's eyes, the
    Claude judges' included; astra leads sol by a fifth of a rank at
    4.7 times the price ($1.88 against $0.40 for the eight passages).
  - B1 adaptation: Opus 2.54, Fable 2.62, astra 2.88, sol 2.96. Judges
    agreed on the best candidate on 0 to 4 passages of 8, so the order is
    soft; Opus costs 40% of Fable. But the pipeline's own level judges
    (`--read-levels`) read the GPT writers' B1 at B1 on 6 passages of 8
    (both judges), Opus's on 4 and Fable's on 1: the Claude writers
    simplify less, which the ranking rewarded as prose and the level gate
    would send back to be mended. The adapter stays astra; sol lands as
    often at a fifth of the price and is the one to try on a book.
  - Every judge put itself first or second except Fable on translation;
    Fable and astra ranked their own adaptations at 1.38 where the others
    put them at 2.6 and 2.9. A single judge's verdict on its own family
    is not evidence.
  - The same shape as the dictionary entries (`lexicon`
    in the backend, 99 German words): the dearest model is best by a
    small margin, never in proportion to its price. The whole comparison
    cost $22 at list on the plans.
- **The writer never checks its own work.** Every model ranked itself
  about 0.4 of a rank above where the others put it, and the sol judge
  passed sol's own B1 on 7 passages of 8 against astra's 6. A sibling
  may check it, as one of two from different vendors. So since gpt-6.1-sol
  translates (The Time Machine, 2026-10-09: 21 chapters in ten minutes,
  14 agreed corrections, signed off, 2 Codex points), its second editor
  is gpt-6-astra, not sol; that gives back about USD 0.40 of the USD 0.90
  a book that sol saves over astra. Sol as the adapter is on trial on
  Alice's Adventures in Wonderland with the Opus + sol judges, and astra
  reads the result once, blind, as the independent check; if the levels
  hold under astra too, sol adapting is a matter of price (about USD 0.95
  for two levels against USD 1.69), if not, astra stays.
- **Alice (2026-10-10) decided nothing about sol and found a rule instead.**
  Its B1 probe was held on the Caterpillar chapter under both writers: sol
  kept the "Father William" verse word for word, as the protected-block rule
  requires, and the sol judge read the chapter B2 three times on the verse
  alone (Opus read it B1); astra changed the verse and its generation failed
  twice. The sol judge was not soft on sol's own text. A kept verse is the
  original by rule, like front matter, and the level gate has no allowance
  for it; the choice is the owner's: let the judges leave protected verse
  out of a chapter's level, or let a B1 adapter rewrite or cut verse with a
  note. The owner chose the first: an adaptation's judges read its chapters
  without the protected verse (`ContentBlock.PROTECTED_VERSE`,
  `chapter_analysis.judged_blocks`); an original is still read whole.
  A chapter that is only verse has nothing for the judges: Alice's B1 was
  held once more on its dedication poem ("All in the golden afternoon"), which
  the rule first read as it stood and then sent to a mender that may not touch
  it. Such a chapter has no level of its own, does not hold the book and is
  never a probe chapter (`adaptation_floor.probe_sample`). Nobody tags front
  matter by hand any more: ingest reads the chapter roles off the titles
  (`catalog/front_matter.py`): the story runs from the first to the last
  chapter with a story title, numbered or at least not a word for the matter
  around a book; untitled chapters and prefaces before it are front matter,
  notes after it back matter. Editions made from a source copy its roles;
  `manage.py chapter_roles` retags what exists. (Since 23 December 2026 a public
  book is marked by where the source check found its story, not by its titles.)
  The uk translation by sol was signed off in twelve minutes with 19 agreed
  corrections; the whole production cost USD 0.47.

## 16. The factory lives where the plans are

Readers want books and Almonium ranks the wants; the writers and judges run on
the owner's Codex and Claude plans, which are signed in on one host. A
scheduler in the backend would have to ask its own processor to make the book,
and that processor has no plan workers, so the loop is driven from the host
instead (`productions/factory.py`, a timer every fifteen minutes): it reads its
own plan meters, asks Almonium for the queue, reserves a row, fetches the free
text, runs the production and promotes the result, pushing the progress back
to Almonium as it goes. Almonium's part is three signed internal calls
(`/internal/books/factory/*`) and a `reporter` column on preparations so the
rows it is not polling are left alone. Two books at once and a 15% reserve of
every plan's week are the starting settings; the reserve is what keeps the
owner's own sessions from hitting the limit.

## 17. A production ends every level itself, and a source is checked before it is spent on

**Decided 2026-10-24, by the owner**, after a night in which thirty-nine books
stalled on two empty Codex meters and forty-nine finished adaptations waited in
the review queue for a reading nobody will give them. "Days of me manually doing
this are over." The rules, with their numbers:

- **A level ends as ready, not needed or not reached. It is never held for a
  person to read.** Chapters both judges read one level above the target go back
  to the adapter as before, the cited paragraphs once and the whole chapter once.
  Those still above after both tries are *tolerated up to a fifth of the body
  chapters* (`adaptation_quality.ABOVE_CHAPTER_SHARE = 0.20`) and shown to the
  reader at their own level, which every chapter carries anyway. More of them, or
  one chapter two levels above, *drop the level*: the edition is kept unpublished
  (it was purged until 25 December 2026, see the end of this document), a record
  on the source says the level was tried and not reached
  (`adaptation_floor.record_unreached`, processor version `level-outcome-v1`),
  and the ladder shows `not_reached` so no production or factory run tries it
  again. A person who disagrees purges the record and starts the book. A failed
  probe drops the level the same way, and the levels below are not reached with
  it. The production finishes well with these outcomes; only a hold still marks
  it failed. On 24 October 2026 Dubliners' B1 (one chapter of sixteen at B2)
  passes under the rule; Arsène Lupin (eight of nine) and Heart of Darkness
  (three of three) drop theirs.
- **The disputed-chapter allowance stays** (section 15): one in ten body
  chapters read at the target by one judge and a level above by the other.
- **A hold by circumstance is not a verdict and is started again.** A plan's
  used-up allowance raises `AllowanceUsedUp` in the CLI wrappers; the job
  records "Allowance used up … try again at <time>" and the production holds the
  level without counting a start. `manage.py requeue_held` starts again the
  productions held by a start counter, an allowance or a worker that died
  ("Left behind"); `plan_meter --record` runs it for the allowance holds the
  moment a Codex account answers. The janitor leaves silent jobs alone while
  the plans queue is paused (workers answer, none takes the queue), which is
  how the owner pauses the plans: `celery control cancel_consumer plans`, and
  `add_consumer` to resume.
- **No translations are made in the automatic flow** (owner, 2026-10-22):
  levels only. The routes stay in code. A stored ingest plan or a held
  production carrying a language is a mistake to scrub, not a wish to honour:
  a re-ingest replays the stored plan (`SourceDownload.production`).
- **The fidelity review card is the production's to-do, not a person's.** It
  says what the production is doing, under way or held with its reason, and
  asks for a reading only where no production looks after the book.
- **A source's shape is checked before anything is spent on it.** Wrong splits
  show only at scale: 12 of 86 ingested originals had three body chapters or
  fewer, A Christmas Carol was two pieces of which one was 91% of the book, and
  18 counted the Gutenberg preamble as a body chapter. `sources/source_shape.py`
  measures what ingest would store and judges it with fixed thresholds: a book
  of 60,000 characters or more in two body chapters or fewer; one body chapter
  over 40% of the body among more than three; contents, illustrations and
  preface pages as body; more than a quarter of the body chapters under 400
  characters. `manage.py shake_down` runs it over Gutenberg's
  most read books per language without keeping them (no edition, no AI call,
  about a hundred books in minutes) and records each verdict with the download
  URL and file digest (`SourceShape`), so the catalogue knows a source was
  checked and what was found before a reader's request ingests it. The first
  hundred (20 each in en, fr, de, es, it) ran on 2026-10-24: 38 sound, 50
  suspect, 13 unreadable. What recurred, and what changed the same day:
  - *Contents, index and preface pages counted as the story* in 20 books: the
    front-matter words were English only. `front_matter.MATTER` now knows
    INDICE, TABLE DES MATIÈRES, Prólogo, INTRODUZIONE, Inhaltsverzeichnis,
    ILLUSTRATIONS and the Gutenberg editions note, in every library language.
  - *A heading followed at once by another heading became a chapter of its own
    title* in 30 books (Zarathustra's "Erster Theil", a poem's title ahead of
    its numbered sections). Ingest now folds a chapter that holds headings and
    at most images into the chapter after it, as that chapter's part label
    (`ingest/common.py`, `fold_heading_only_chapters`); the next chapter keeps
    its own title.
  - *The title page counted as the story* in 13 books. A leading chapter named
    after the book is front matter (`chapter_roles(..., book_title=)`).
  - *No EPUB at the address we use* for 10 books. Two of them had the plain
    build only; the downloader now tries `.epub.images` and `.epub.noimages`
    after `.epub3.images` answers 404 (`source_download.download`). The rest
    were audio recordings, which Gutenberg lists among ebooks; the backend's
    catalogue already offers text entries alone.
  - *No author in the file* for 3 books, anthologies and scripture: ingest
    took the whole book away over a label. It now reads "Unknown" and leaves a
    warning; the metadata step proposes the author afterwards.
  - The size rule flags two body chapters or fewer, not three: Die Verwandlung
    and Heart of Darkness are three parts, rightly. Short chapters count only
    when more than a quarter of the body is short: Zarathustra's aphorisms are
    the book, the Cambridge Shakespeare's 29 one-line "chapters" of 51 are not.
  - A contents, notes or preface page inside the story's span is still matter
    (Dracula's "Contents" sat between its title page and its first chapter), a
    page named after the author is a title page, and a title page is never a
    numbered chapter whatever its letters look like ("D R A C U L A").
    After the fixes the same hundred read 80 sound, 11 suspect, 10 unreadable.
    The unreadable are audio recordings and texts with no EPUB at all.
  - *A text with no chapters at all is cut by size.* Damiano (766,000 characters
    in four files with a heading or two) and Venus im Pelz (241,000 in one) have
    no chapter marks, and their tables of contents are as bare as their headings,
    so the EPUB's own navigation would not have helped. Any chapter longer than
    `UNSPLIT_DOCUMENT_CHARS` (60,000) is now cut between its blocks into parts of
    about `SIZE_SPLIT_TARGET_CHARS` (20,000), a file that continues the chapter
    before it included (`chapter_split.split_by_size`). The parts carry
    `cut: size` and the chapter roles take them for the story wherever they fall;
    a closing word ("FINE.", "THE END") is back matter. Damiano reads 39
    chapters, 37 of them story; Venus im Pelz 13 and 11. With this the hundred
    read 90 sound, 1 suspect (the Cambridge Shakespeare, a collected works) and
    10 unreadable, which are the audio recordings and texts with no EPUB.
  - *Standard Ebooks is a second source.* Its files are one chapter per
    document with a complete table of contents: ten titles measured sound
    without a finding. The processor downloads from standardebooks.org
    (`SourceDownload.Kind.STANDARD_EBOOKS`; the address needs
    `?source=download`, without it the site answers a page). Offering its
    catalogue beside Gutenberg's is backend work still to do: the OPDS feed is
    for patrons, the HTML listing (about 128 pages) is public, and a title has
    to be matched to a catalogue work by author and title. The backend ranks a
    work's sources by rights, then whole edition before page, then original
    before translation, then by the kind's name, which puts Gutenberg before
    Wikisource by the alphabet, not by quality; a source's recorded shape is
    the quality signal that ordering lacks.

- **Other libraries, measured the same way on 2026-10-24** (`shake_down --urls
  --any-host`, `--files` for TEI; the processor's own TEI adapter reads ELTeC):
  - Standard Ebooks (en): 10 of 10 sound. One chapter a file, a full table of
    contents.
  - ELTeC English (TEI, 87 novels on the owner's disk): 87 of 87 sound once a
    chapter number had to be a well-formed roman numeral and the whole first
    word ("CIVIL WAR" had opened a story at its 27th chapter). ELTeC exists for
    about twenty European languages under CC BY.
  - Wolne Lektury (pl, open API, 7,665 titles): the text is one file with
    proper headings; the "suspects" were their fundraising pages between the
    chapters. Ingest now drops the library's own pages (title, `fund*`,
    support, editorial; `ingest/wolne_lektury.py`, recognised by the publisher
    or the identifier's host) and keeps the footnotes ("Przypisy") as back
    matter; the downloader takes `wolnelektury.pl/media/book/epub/<slug>.epub`
    (`SourceDownload.Kind.WOLNE_LEKTURY`). Measured again: 11 of 12 sound, the
    twelfth a diary of nine hundred dated entries.
  - Bibliothèque électronique du Québec (fr): 8 of 10 sound; the two are
    collections of short tales.
  - Ebooks libres et gratuits (fr): 7 of 10 sound; three downloads came back
    as an HTML page, the site throttles unattended downloads.
  - Liber Liber (it): its download links are not in the page's HTML; needs
    their catalogue API or a browser, not tried further. The Prague library's
    listing was not found in an hour. Projekt Gutenberg-DE and Zeno.org are
    HTML only, with site terms to read before any reuse.
- **Calibre's cut against ours**, forty of the hundred through `ebook-convert`
  with its default chapter detection and then our own reader on its output:
  the same chapter count on 19 books, within two on 30, every book sound both
  ways. On the books without chapter marks Calibre found none either; the size
  cut did the work on its output as on the original. It costs about a second a
  book and nothing it found is missing from ours, so it stays a possible
  fallback converter for formats we cannot read, not a splitter.
- **Sources are to be ranked per language**, the owner decided: a language's
  list names the libraries that carry it, best first (Italian: Liber Liber,
  then Gutenberg; English: Standard Ebooks, then Gutenberg; Polish: Wolne
  Lektury), and a library that does not carry the language is simply not on
  its list. Within the order, rights first as today, then a file the shape
  check marked suspect sinks below the rest, then a file measured sound comes
  before one never measured. The backend orders; the processor has to report
  its verdicts to it. Not built yet.

- **A second hundred, ten books each in pt, nl, sv, da, fi, pl, hu, ru, cs and
  el, on 2026-10-24**: 73 sound, 20 suspect, 6 unreadable before the fixes it
  brought, which were all shapes the first hundred had not shown:
  - *Text with no paragraph elements at all.* Gutenberg's verse and its
    plain-text-born books put the words straight into a `<div>`, lines parted by
    `<br>` and paragraphs by a blank line (Os Lusíadas: 2,656 `<br>` and not one
    `<p>`; five Portuguese books came in as a few hundred characters each). The
    extractor reads a container's own text now: a paragraph ends at a blank
    line or a double break, and lines under 60 characters on the median are a
    stanza, longer ones prose (`ingest/common.py`, `loose_paragraphs`).
  - *A whole book inside one layout table* (R.U.R.: a play in a centred table,
    chapter headings and all). A table holding 80% or more of a document's text
    is its layout, not data: headings inside it start chapters and the size cut
    descends into it (`LAYOUT_TABLE_SHARE`).
  - *A poem as a numbered table*, one line a row (the Greek Iliad: 13,989 rows,
    629,000 characters, two headings). The size cut follows the dominant child
    through table, body and rows, and a row is read as one line with a cell
    that is only a number dropped; rows under 60 characters are verse lines.
    The Iliad reads 32 chapters now, the Odyssey volumes 9 each.
  - *Plays cut at every speaker* (Palvelusväkeä: 307 chapters called PEKKA and
    HANNA). A heading text that comes back three times or more in one document
    names a speaker, not a chapter (`REPEATED_HEADING_TIMES`).
  - *An images build too large to download* (82 MB against the 60 MB limit)
    falls back to the plain build like a missing one.
  What stays suspect is what it is: collections of folk tales, prayers or
  nursery rhymes with many short pieces, and a Greek lexicon.

- **An edition says which cut made it.** Its ingest run's `processor_version` is
  the package version and `ingest/common.py`'s `INGEST_VERSION`, `cut-` and a
  digest of the code that cuts and reads a book (the ingest package and the
  chapter roles, taken from the syntax tree without docstrings), so it changes by
  itself with any change to the splitter, the extractor, a library's trimming or
  the roles, and nobody bumps anything. Until 2026-10-24 every edition carried
  0.2.0 alone, which never changed, so nothing said whether the old splitter or
  the new one had cut a book. The editions an older cut made are the ones to
  re-cut; a re-cut costs their derived editions today, about $8 for the ten
  damaged originals of 2026-10-24, and a re-chapter that regroups blocks and
  aligned adaptations without rewriting is the day of work to spend the first
  time a bad split is found under several finished levels.

- **A better cut is applied without rewriting a word** (`manage.py recut_source
  <slugs> [--apply]`, `sources/recut.py`), decided by the owner on 2026-10-24:
  no level adaptation is paid for twice because its chapter boundaries moved.
  The stored file is parsed with the current rules, every stored paragraph is
  matched to the fresh cut by its text, the paragraphs move into the new
  chapters, and the adaptations' paragraphs move the same way, since an
  adaptation mirrors its source block for block. More than 2% of the text
  unmatched either way means the file or the reader changed materially, and
  the book is not re-cut. The chapters' readings are given up on purpose: there
  are more chapters now and each needs its own level and recap from the
  judges. The re-cut is recorded as an ingest run with the current cut version.

- **Every real ingest is measured** (`source_shape.record_shape`, from the ingest
  task): the same shape check the shake-down runs, its verdict and metrics kept
  in `SourceShape` under the download address (or `upload:<digest>`) and a note
  on the edition. A note, not a review item, and never a hold: of two hundred
  Gutenberg books the dozen "suspect" by shape were collections of short pieces
  that are what they are. The verdict is for ranking sources and for a person
  looking at the edition page, not for stopping a book.

- **The verdicts reach Almonium** (`source_shape.report_shape`): after every
  real ingest and every shake-down measurement the processor posts the file's
  verdict, signed like its publications, to the catalogue's
  `/internal/books/sources/shape`; the catalogue ranks a work's sources on it
  and shows a reader "checked" beside a library's text. Best effort: a
  catalogue not configured (`ALMONIUM_API_URL`, `ALMONIUM_STUDIO_PUBLISHER_SECRET`)
  or not reachable loses a ranking signal, never a book. The catalogue side,
  the per-language source order and the reader's choice of a library are in
  the backend's `docs/COPYRIGHT_AND_CATALOGUE.md`.

- **A book is written once, whatever happens to its production** (2026-10-24,
  `production._written`). A production killed before its verdict leaves the
  adaptation it wrote standing in review. The next production of that source
  adopts the newest standing adaptation at the level (review, ready or
  published, with text, not lightly modernised) at its probe or write step and
  goes straight to the judges; only a level the ladder remembers as not
  reached or probe-failed is dropped instead. Before this, the ladder read an
  existing but unjudged edition as "probe passed" and the next production
  wrote the whole book again: on 2026-10-24 five finished B2 editions had
  duplicate writes under way and eight B1 editions had already been written
  twice. The duplicates were cancelled and purged by hand and the finished
  editions adopted.

- **A queued job is never "left behind"** (`janitor.abandoned_runs`). The
  janitor closes a job only when a worker took it and went silent for two
  hours; a queued one waits in the broker for a free worker, however long the
  plans queue is. Two productions queued behind a full queue were closed for
  "nothing worked on this job" and had to be queued again by hand.

- **The catalogue says what a production is doing, not "needs review"**
  (`catalogue.EditionRow.production`). An adaptation whose review items a live
  production will close itself at its verdict reads as processing, with the
  production's step on the row ("Production · audit (B2)"), and does not count
  towards the works needing attention. Review is for a person; a production's
  own checks are not.

### 17.x Where money was paid twice, and what now stops it (2026-10-24)

A review of the pipeline after the duplicate writes, with the call ledger as
evidence (31,669 recorded requests; 7,488 identical requests had been paid for
more than once, 13,676 extra calls, about $40 at API-equivalent prices). Each
rule below names its constant or function.

- **A mend try counts once the adapter has answered** (`production._mend`). A
  rewrite that broke on the way (timeout, refused plan, lost worker) is made
  again and is never the reason a written book is dropped; a chapter too long
  to rewrite whole holds the book instead of dropping it; a revision pilot
  that did not come back is tried again, not counted. (`_drop` purged the
  edition until 25 December 2026; it keeps it now.) Before this, two broken calls purged a finished
  adaptation and marked the level unreachable for the work.
- **A re-queued production keeps its mend history**
  (`queue_production(carried=)`, used by `requeue_held`): `mended`,
  `repaired` and `settled` travel to the new run, so no chapter gets two more
  paid rewrites and the settle rounds do not start again from zero.
- **"Nothing finished" is a circumstantial hold** (`CIRCUMSTANTIAL_HOLDS`): a
  step that outlasted `STEP_TIMEOUT` is a slow job, and what it made is
  adopted when the production starts again.
- **A write resumes into its own edition** (`book_adaptation._stranded`): a
  failed write's edition, with no text, is written into again when the plan
  hash has moved (a title corrected, a chapter's role set), instead of a twin
  edition being made.
- **An answer to the same text is never bought twice**
  (`adaptation.text_identity`, `_paid_answer`): a pilot window is identified
  by its blocks, level, language, prompt and feedback, not by the chapter or
  work title or the source digest. Before a call, the newest paid answer to
  that identity under the same source (a twin, a probe, a staff pilot) is
  taken, recorded as an AI run with `reused_from` and no cost. Answers made
  before the identity was kept are compared by their text.
- **Prices are not part of what was asked** (`chapter_analysis.spec_identity`,
  used by `judge_text`, `_standing`, `snapshot`, the projections): the price
  table changed five times in October and each change re-read every chapter
  with both judges. Readings kept under the old price-bearing keys still stand
  (`judge_text` looks them up by the legacy key; `_attempt` accepts a window's
  `legacy_hash`), so the change itself re-reads nothing.
- **A judge window is re-asked only for a bad citation**
  (`chapter_analysis.CitationRejected`, `pilot_difficulty._read`): a schema or
  transport failure was already tried twice on its way up and was asked twice
  more here, eight paid calls per window over two starts.
- **A used-up allowance is named wherever a job fails** (`AllowanceUsedUp`
  recorded in full by `run_pilot`, `_ask_spot_fix`, `judge_text`,
  `analyze_chapters`), and `production._refused` matches by `finished_at`, so
  a refused job holds the book without a start instead of burning its starts.
- **A CLI timeout is not retried in the same call** (`cli_calls.tried_twice`):
  the model may have finished and the plan paid; the window fails and the next
  attempt reuses every kept answer. The direct OpenAI path sends one request
  with `max_retries=0` and `DIRECT_TIMEOUT_SECONDS` (the SDK retried a slow
  request twice on its own, each generation billed).
- **A probe's chapters survive a judge or auditor change**
  (`book_adaptation._generation`): only the generation keys of the probe spec
  must match for the book to take the three written chapters.
- **A paid partial write is not purged by hand** (`purge_edition(force=)`): an
  adaptation with no text whose windows were paid for is refused unless forced
  or removed for copyright; `reingest_source` forces.
- **Long jobs keep their run alive** (`jobs/heartbeat.py`, around
  `adapt_book` and `audit_edition_fidelity`): a run touched every minute is
  not taken for dead at `STALL` and queued a second time beside itself.
  `_busy` counts a queued job as busy whatever its age; `_stalled` applies to
  running jobs only.
- **One tick per production** (`production._one_tick`): a PostgreSQL advisory
  lock for the length of a tick, so a redelivered or doubled tick does not
  read the same state and start the same paid steps beside the first.
- **Translation jobs claim their run** (`ai_translation.DIRECT_RUN_STALL`,
  `translation_review.REVIEW_STALL`): a direct translation or a review another
  worker is making is left to it; one silent for 45 minutes is taken over.
- **The worker layer** (`config/settings.py`, `config/celery.py`,
  `plan-service`): `CELERY_TASK_TIME_LIMIT` 18000 s (a hard limit kills the
  job and acks its message, so it must outlast `STEP_TIMEOUT`),
  `CELERY_WORKER_PREFETCH_MULTIPLIER` 1, the startup sweep runs only in a
  worker that takes from the plans queue, `plan-service restart` refuses while
  `manage.py running_plan_jobs` lists a running job (add `--force`), and the
  janitor's silence window grows with the CLI timeouts
  (`janitor.abandoned_after`).
- **The Codex meter reads a recent log before it probes**
  (`codex_provider.METER_FRESH_SECONDS`, 300 s): a probe is a real plan turn.
- **Not done, on purpose**: the fidelity audit's identity still carries chapter
  sequence and title, so a re-cut re-audits the chapters after the cut; and
  the single-model analysis is still re-paid after a title or sequence change
  when queued directly. Both are bounded to re-cuts and metadata edits and
  wait for a quiet week.

- **The spend guard** (`spending/spend_guard.py`, `manage.py spend_guard
  --record`, the dashboard's "Spend guard" line and its "Run now" button, the
  host's `almonium-spend-guard.timer` at 06:30 daily). The ledger is read for
  the ways money has gone twice before: identical requests (same payload, same
  model, same input hash; a judge's deliberate second reading carries another
  hash and is not counted), two adaptations of one source at one level, a
  window asked more than twice with the same failure, and paid text purged in
  the window. The dashboard line turns red when any number in the last 24 h is
  not zero. Nobody watches sixty books; this does.

- **A network outage is a hold that lifts itself** (`cli_calls.NetworkDown`,
  `NETWORK_DOWN`, `production.PROVIDER_HOLDS`). On the evening of 25 October
  2026 the host lost its network for a few minutes; both CLIs answered "can't
  reach the API server" and "workspace routing discovery failed", the pipeline
  read that as broken calls, and all 54 running books burned their two starts
  within twenty minutes. A call that still cannot reach its provider after the
  one retry is now a `NetworkDown`; every job records it in full, the
  production holds the book without a start, and the meter's timer starts it
  again once a provider answers, exactly as for a used-up allowance.

- **Accounts can be paused, and the pause is remembered**
  (`spending/plan_pause.py`, `PlanWorker`, `PlanAccountPause`, the meter
  panel's buttons). A worker registers the Codex and Claude accounts it works
  on when it starts; pausing an account tells every worker on it to stop
  taking plan jobs, and a worker that starts on a paused account stops itself,
  so the pause no longer lives only in a worker's memory (on 25 October a
  paused account came back on a restart and drained alongside the other).
  The second Claude account (`~/.claude-2`, the Max 5x plan bought on 26
  October) is the pipeline's Claude seat; the owner's own `~/.claude` is read
  for its meter but not used for book calls.
- **A Claude call goes to the first open Claude account** (1 November 2026,
  `ClaudeCodeProvider.respond`, `plan_pause.open_claude_accounts`). Pausing
  `~/.claude-2` at its limit used to stop both workers, Codex steps included,
  while `~/.claude` stood idle. Now each call tries the accounts in
  `CLAUDE_CONFIG_DIRS` order, skips the paused ones, and hands the request on
  when an account refuses for its allowance (that account rests 15 minutes in
  the process). A paused Claude account no longer stops a worker; only a
  paused Codex account does. `~/.claude` stays out of book calls exactly while
  it is paused, which the owner controls from the dashboard. Answers are cached
  by content, not by account, so a fallback never pays for an answer twice.
- **Codex accounts are pooled the same way** (1 November 2026,
  `cli_calls.on_open_account`, `plan_pause.open_codex_accounts`). A worker's
  own `CODEX_HOME` no longer decides which account a call uses: every Codex
  call takes the first open account in `CODEX_HOMES` order. Pausing one
  account therefore no longer takes its worker, and that worker's Claude
  capacity, out of the pipeline; the workers stop only when every account of
  both plans is paused. Book calls are `--ephemeral` and write no session log,
  so each account's meter is still read from its own probe.
- **A refused call makes the book wait, never hold** (16 November 2026,
  `production._refusal`, `REFUSAL_RETRY` = 30 minutes, `QUEUED_TIMEOUT` = 12
  hours, `cli_calls.recorded_error`). With both Claude accounts' five-hour
  windows full, 45 translations were held as "'review fr' was started 2 times
  and did not finish": the review job recorded only the type `AllowanceUsedUp`,
  so the production did not know a refusal, and a known refusal held the book
  for a person anyway. Now every job records a refusal's words in full
  (translation review, modernisation and the adaptation floor recorded the type
  alone), a refused job or model call of the source or the target edition
  (translation chapters and reviewer windows are model calls) makes the target
  wait 30 minutes and then start the step again, the refused attempt's start is
  given back, and the step's 3-hour clock restarts when the plan answers. A
  step whose job is queued for a worker gets 12 hours: thirty books under way
  share a few workers.
- **What a week of Codex book work needs from Claude** (16 November 2026, from the
  ledger). About 90% of a Codex week on translations into EN, FR, ES and DE cost about
  USD 615 at list price on Codex (gpt-6.1-sol translating ~250, gpt-6-astra reviewing
  ~370) and about USD 250 of Opus 5.5 as the first reviewer: USD 0.40 of Opus per
  Codex dollar, about a third of a $100 Claude week per Codex week. Both Claude
  accounts are on the $100 plan from November 2026 (`pricing.PLAN_WEEK_USD`). The
  `docs/LEXICON_PLAN_USAGE.md` keeps these numbers with the entry writers'.
- **The Operations page shows the dictionary** (16 November 2026, `dictionary/lexicon_status.py`,
  `LEXICON_STATUS_FILE`). The Entries tab reads the JSON
  `lexicon/lexicon_status.py` writes on the owner's machine: entries per
  language and writer, model, effort, prompt and schema version, faults, queues left and
  words to mend. Nothing of it is in the database; a deployed processor has no file and
  says so.
- **Entry writers are switched from the Operations page** (17 November 2026,
  `dictionary/lexicon_writers.py`, `LexiconWriter`, `almonium-lexicon-writers.timer` every
  minute). The writers had run only as processes started by hand in a terminal or a chat,
  which died with the session that started them or with the laptop's sleep. A row per writer
  on the page now says what should run; the host timer makes systemd match it, so writers
  survive restarts and reboots and need no session. The web container cannot start host
  processes, so a press takes effect within a minute. The command skips Django's system
  checks (`requires_system_checks = []`): they load every view and with them spaCy, which made
  each pass 20 seconds and 1.2 GB; without them it is under a second and 100 MB.
- **The factory never fetches a text it has fetched before** (17 November 2026,
  `factory.already_fetched`). Almonium's wanted queue has a row per work and wanted
  language, and the factory reserved and fetched each row, so on 17 October Candide and
  Marianela were fetched twice an hour apart (Gutenberg 4650 and 17340): one copy got the
  levels, the other the translations. The copies were merged on 17 November 2026 (the
  first copies removed as superseded, the second renamed). A want whose source page is
  already on the shelf is now left in the queue; serving several wants from one book needs
  a reservation table, since a SourceDownload holds one reservation.

## Gemini 4 Carbon as a translator and adapter: a first comparison (20 November 2026)

Google's plan (AI Ultra, $200 a month) is a third plan provider, `antigravity`, called through
the Antigravity CLI (`ai/antigravity_provider.py`); its meter is on the dashboard. `compare_writers`
put Carbon at low and at medium effort beside the four earlier writers on the eight Bleak House
passages, and Opus, Astra and Carbon at medium judged all six blind
(`calibration/compare/*bleak-house*`; the four-writer judgements are kept under
`judgements/four-writers/`).

Mean rank by the two judges that are not the writer's own model, 1 best of 6:

| Writer | Ukrainian translation (Opus, Astra) | B1 adaptation (Opus, Astra) | Output tokens, 8 passages | List price |
|---|---|---|---|---|
| gpt-6-astra | 2.88, own | 4.38, own | 15,000 | $1.9 |
| gpt-6.1-sol | 3.38, 2.25 | 4.38, 2.75 | 15,000 | $0.4 |
| gemini-4-carbon, medium | 3.12, 3.62 | 3.62, 2.62 | 205,000 and 499,000 | $2.2 and $5.1 |
| claude-fable-5-1 | 3.88, 3.38 | 2.12, 3.25 | 38,000 | $2.3 |
| claude-opus-5-5 | own, 3.75 | own, 4.25 | 40,000 | $0.9 |
| gemini-4-carbon, low | 3.00, 5.75 | 3.88, 5.62 | 18,000 | $0.3 |

- Every judge ranked its own model first or second, Carbon too; a model's reading of itself is
  left out above.
- **Carbon at medium is in the leading group for both tasks** and no judge puts it last. It gets
  there by thinking: thirteen to thirty times Astra's output tokens for the same passages.
- **Carbon at low is not a prose writer.** Opus placed it second and fourth; Astra placed it last
  in both tasks. (For dictionary entries low is level with Opus by a key: the backend's
  docs/LEXICON.md.)
- The two outside judges agree on little: Opus prefers the Claude adaptations and Astra's
  translation, Astra prefers the GPT ones. Eight passages and two judges are a first look.
- The plan: a week holds some $560 of list price and one five-hour session two fifths of it
  (`ai/pricing.py`). The CLI adds some 9,000 input tokens to every call, takes the request as
  one argument of at most 120,000 bytes, and loses its login for a while when four calls at once
  make the system keyring answer late; the provider holds the work then. A unit started by
  systemd needs node on its PATH for Codex and found none.

Nothing in production names Carbon yet. Before it does: the same comparison on a second book and
a second language, and a chapter-sized request to see that it fits the argument.

## Three Gemini models beside the three writers, on two more books (21 November 2026)

The second book and the second language the first comparison asked for. Dracula (English to
Ukrainian, and to B1) and Der Prozess (German to English, and to B1), eight passages each,
six writers: Opus 5.5 at high effort, Sol and Astra at medium, and Gemini 4 Carbon, Argon and
Neon at medium on Google's plan. Three judges read every passage blind: Opus, Astra and Carbon.
(`calibration/compare/{translation,adaptation}-dracula-en-original-*` and
`…-der-prozess-de-original-*`; the plan lost its login near the end, so Carbon judged 6, 6 and
2 passages of the last three. Its readings are not in the table: it wrote two of the six.)

Mean rank by the two outside judges, 1 best of 6; a judge's reading of its own model is left out:

| Writer | Dracula uk (Opus, Astra) | Dracula B1 | Prozess en | Prozess B1 | Mean, Opus | Mean, Astra | List price, 32 passages |
|---|---|---|---|---|---|---|---|
| gemini-4-carbon, medium | 2.62, 1.75 | 3.75, 1.62 | 3.50, 2.88 | 3.00, 2.50 | 3.22 | 2.19 | $13.74 |
| gemini-4-neon, medium | 3.12, 3.38 | 1.88, 3.00 | 4.12, 1.75 | 2.38, 3.25 | 2.88 | 2.85 | $9.14 |
| gpt-6.1-sol, medium | 4.00, 3.50 | 4.25, 4.38 | 2.88, 3.50 | 3.25, 3.38 | 3.60 | 3.69 | $1.56 |
| gpt-6-astra, medium | 2.75, own | 4.38, own | 4.00, own | 4.00, own | 3.78 | own | $6.42 |
| claude-opus-5-5, high | own, 4.75 | own, 3.12 | own, 4.50 | own, 3.88 | own | 4.06 | $4.61 |
| gemini-4-argon, medium | 4.50, 5.25 | 4.50, 4.88 | 4.25, 4.88 | 4.88, 5.62 | 4.53 | 5.16 | $1.32 |

- **Carbon and Neon at medium lead on both books, both tasks and for both outside judges.**
  Neither outside judge puts a GPT or Claude writer ahead of both of them on average. With
  Bleak House that is three books and three language pairs pointing the same way for Carbon.
- **Neon is the cheaper of the two.** It thinks a third to two thirds as much as Carbon
  (550,000 output tokens against 1,320,000 over the 32 passages) and Opus ranks it higher;
  Astra ranks Carbon higher.
- **Argon is last for both judges** and is not a candidate.
- Carbon and Neon pay for their place in thinking: forty to ninety times Sol's output tokens.
  On the plan that is quota that would otherwise lapse; on the API it would be nine times
  Sol's price.
- Still eight passages a book and two outside judges; the judges agree on the Gemini pair and
  on Argon, and on little else.

What this decides: Google's plan is worth using for translation and adaptation, and the next
step is one whole book written by Carbon or Neon at medium through the pipeline, read by the
usual judges, before any setting names them. A chapter-sized request still has to fit the
CLI's one argument of 120,000 bytes.

The plan also serves Claude Opus 5.5, on a meter of its own. Twenty-four dictionary entries at
high effort used 10% of that meter's week and 18% of its five-hour session: some 240 entries a
week. It is not a second supply of the dictionary's writer.

## One whole book translated by Gemini 4 Neon (21 November 2026)

Translating has a fourth plan tier, `antigravity`
(`./plan-manage translate_on_plan <source> <language> --through antigravity`), whose model is
`ANTIGRAVITY_TRANSLATION_MODEL` (Neon) at medium effort, four chapters at a time. No setting
makes a production use it.

The Thirty-Nine Steps into Ukrainian (`the-thirty-nine-steps-uk-parallel`), 12 chapters and
213,073 characters:

- Written in 12 minutes. 222,089 tokens in, 384,605 out (112,783 of them thinking): $0.50 as
  the plan's share, about $6.30 at list price. The plan's week went from 93% to 91% left and
  its five-hour session from 100% to 97%, with a comparison's judge on the same meters. Two
  chapters came back once as text that was not JSON and were asked again.
- Every chapter passed the translation's own gates the first time the run ended.
- The two editors (Opus 5.5 and Astra 6, review v3) raised 29 material findings and 7
  uncertain ones: 13.6 material findings in 100,000 characters. The seventeen Ukrainian books
  Sol translated and the same pair read have between 0 and 12.9, the middle one 7.2.
- What they found is mostly English read word for word: "a white man" (a decent one) as a man
  of the white race, "sweet milk" as sugared, "stepped out like a four-year-old" as a child,
  "in the small hours" as dawn, "printed" in a handwritten notebook as typeset. Sol's books
  have the same kind, less often.

One book, and one with Scots speech and 1915 slang, so the count does not rank Neon below Sol
by itself; it does not show Neon above it either, which the eight-passage comparisons had
suggested. Neon stays a trial translator. What would settle it is the same book from both, read
by the same editors: a second edition of one work and language, which the spend guard counts
as a twin and nothing here makes without the owner's word.

The owner asked for that twin the same day: The Call of the Wild into Ukrainian by Neon
(`the-call-of-the-wild-uk-parallel-2`), beside Sol's edition of 14 October, both read by Opus
5.5 and Astra 6 under review v3.

| | Sol | Neon at medium |
|---|---|---|
| Material findings (first reading) | 17 | 23 |
| In 100,000 characters | 9.7 | 13.2 |
| Uncertain | 4 | 7 |
| Raised by both editors | 4 | 3 |
| Output tokens | 69,982 | 231,635 (thinking counted) |

Neon wrote it in seven minutes for 1% of the plan's five-hour session. Its rate is the one it
had on The Thirty-Nine Steps (13.6), so the first book was not the book's fault. Neon is not
the translator: Sol stays, and the Gemini plan's use in translating is as a spare when the
Codex plan is held.

Carbon at medium then wrote the same book (`the-call-of-the-wild-uk-parallel-3`; set
`ANTIGRAVITY_TRANSLATION_MODEL=gemini-4-carbon` for the command), in eleven minutes and 1% of
the plan's week: 26 material findings and 6 uncertain, 14.9 in 100,000 characters, and ten of
them raised by both editors where Sol had four and Neon three. Seven are Ukrainian grammar
(a wrong gender or case: "цей витівку", "швидкою перевальцем"), which Sol's and Neon's have
less of. Neither Gemini model translates a whole book as well as Sol; the passages judged
blind ranked them the other way round, so a ranking of eight passages does not choose a
translator, and an editors' reading of a whole book does.

A translation on this tier is recorded under a configuration named with its model
(`antigravity-translation-gemini-4-carbon-v1`), since the plan serves several and a retry
resumes on the one the run began with. The third edition's title page and three chapter
summaries were translated again on Codex though the second edition had the same ones ($0.008;
the spend guard counts four calls paid twice): those are asked for each edition and not found
by their content, which only a twin shows.

## One whole book adapted by Gemini 4 Neon (21 November 2026)

A Study in Scarlet to B2 (`a-study-in-scarlet-en-original-b2`), a whole production with Neon
at medium as the writer and the usual judges and auditors (Opus 5.5 and Sol 6.1):

- The probe passed; all 17 chapters held B2 at the judges' first reading, none was mended.
- The auditors found no material difference from the source; 6 corrections both stood behind
  were written in over two rounds, and the verdict was READY with both gates passed. Astra's
  English B2 books took between 1 and 7 corrections (The Sign of Four 2, The Hound of the
  Baskervilles 4, Treasure Island 7).
- Neon wrote it in 25 minutes: 18 calls, 219,567 tokens in and 561,727 out, $0.71 as the
  plan's share, 2% of the plan's week. It is left without a sign-off for the owner to read.

So as an adapter Neon went through the gates as Astra's books do, where as a translator it
left more for the editors than Sol. One book, in English.

How it was run, and what stands in the way of another:

- The writer of a production is the worker's `ADAPTATION_GENERATOR`, one for every book. This
  one ran in a process of its own with that setting and tasks run inline, ticked by a loop
  (run inline, the production's own tick calls itself until Python stops it). Sentence
  alignment could not be queued from there and was queued afterwards by
  `queue_sentence_alignment`.
- An adaptation is found again by its source text and level, not by who wrote it
  (`adaptation._paid_answer`). A second writer on a book the first has written or probed is
  handed the first one's text: a B1 trial on In der Strafkolonie was stopped for that after
  its first chapter. Only a source nothing has been written from tests another writer.
- The French Frankenstein (a human translation) passed Neon's B2 probe, three chapters at B2
  with nothing material, and could not be written whole: it has no block correspondence with
  an original.
- The Gemini login was lost once more between 13:02 and 13:10 with the start lock in place,
  while some thirty judge calls were running; why is not known. The production held and went
  on when the owner had signed in again.

## Neon's book read blind, and its B1 probe on White Fang (21 November 2026)

Two checks on the adapter after the book above.

A reader that wrote neither text (Fable 5.2) read chapters I and II of Neon's A Study in
Scarlet beside chapters I and II of Astra's The Sign of Four, both B2, without being told who
wrote which. Out of ten: natural prose 8 for Neon and 7 for Astra, Conan Doyle's voice 9 and
7, right for B2 6 and 8, free of errors 8 and 8. Neon's is the better read because it changes
less: stretches are the original with a few words swapped ("a re-agent which is precipitated
by hæmoglobin", "grazed the subclavian artery"), where Astra's is levelled evenly at the price
of some flat glosses. The reader would give a B2 learner Astra's, by a small margin, and a
B2+ or C1 reader Neon's. Two chapters of two different books by one reader; the level judges
had passed all 17 of Neon's chapters as B2.

White Fang, which nothing had been written from, was probed by Neon at B2 and then at B1 (a
rung opens when the one above has passed its probe, so B1 could not be asked for first):

- B2 passed: three chapters at B2, nothing material.
- B1 failed: two of three chapters reached B1 after the revision; PART I was still judged B2.
  No book was written. Astra's B1 probes on English books stand at 36 passed and 18 failed, so
  one failed probe does not set the two writers apart.
- Ten calls, 112,801 tokens in and 321,522 out, $0.40 as the plan's share, a point of the week.
- The login was lost again at about 15:47 UTC, with this one process at work, and was back by
  16:27 without anyone signing in.

White Fang's ladder now carries Neon's probes: B2 reads "probe passed", and B1 reads untried
for the worker's own writer, whose configuration differs.

What this leaves: Neon keeps more of the original than Astra does, which reads well and sits
high for the level, and nothing here shows it reaching B1 where Astra does not. Astra stays
the writer.


## Finish started work only (1 December 2026)

The owner asked to stop all new work and finish what was left part way: 63 productions were
under way, most with languages held by the three-hour step limit (`STEP_TIMEOUT`) while 132 plan
jobs queued behind eight worker slots, and several still to begin languages and levels nothing
had touched. The dashboard's **Finish started work only** (`FactorySwitch.only_started`,
`productions/only_started.py`) makes that a setting rather than a one-off edit:

- No new book or production: the factory's tick says so and starts nothing, and
  `queue_production` raises unless it is given a held production's `carried` state.
- A production under way does not begin a target nothing has begun; it records
  `not started` (not a failure) and goes on to the next.
- Begun means: an outcome other than `not attempted` in any production of the source, a start
  counter for the target (`probe`, `book`, `levels`, `audit`, `translation`, `review`, or an
  `error:` counter), a recorded edition, or an edition of the source for that level or language
  in any status, failed included.

The same day the plan workers went from 4 to 8 jobs each (`PLAN_WORKER_CONCURRENCY=8` in the
host's worker env files), so that steps stop timing out in the queue.


## Translation corrections: one review's mark, and a paragraph rewrite (1 December 2026)

Of 56 languages held in two hours with "serious finding(s) both editors stand behind could not
be corrected by replacing the words they quote", 54 had never had a correction written in. The
corrections step wrote in the agreed corrections once per language and marked it
`settled[language] = 1`; `queue_production` carries `settled` into a held production started
again, and the editors then read the changed text again, so the new reading's findings met the
old mark and held the language untried. 476 of the 501 findings left were placeable, with a
replacement. The spend guard found nothing paid twice: the reviews' windows are reused by
content, so the held languages lose only time.

- The mark is now the id of the review whose findings were written in; a later reading is
  written in on its own. The bare `1` of older productions names no review and no longer
  blocks anything.
- A serious agreed finding no replacement can place has its translated paragraph rewritten for
  its meaning (`repair_translation_chapter`, the adapter's seat with a translator's prompt; the
  length check is against the current translation, not the original in another language), once
  per paragraph, and the production goes back to the editors. What they still both stand behind
  after that holds the language, as before.

## Opus 5.6 and Sonnet 5.6 in every Claude seat (22 December 2026)

The owner moved every Claude seat from 5.5 to 5.6, on the laptop and on the server. The list
price is the same, and a cached token costs half as much as the table had for 5.5 (`ai/pricing.py`).

- `claude-opus-5-6`: `DIFFICULTY_JUDGES`, `FIDELITY_AUDITORS` (infra's studio vars and the
  laptop's `.env`), `TRANSLATION_REVIEWERS`, `CLAUDE_CODE_MODEL`, the dictionary's writer
  (`lexicon_writers.MODELS`, `answer_wanted.py`), its mends (`repair_v4.SEAT`), `settle_v4.py`
  and the writer's seat in `review_v4.SEATS`.
- `claude-sonnet-5-6`: `COVER_JUDGE` and `SENTENCE_ADJUDICATION_MODEL`.
- Google's plan still serves Claude 5.5 only, so `lexicon_writers.GEMINI_MODELS` keeps
  `claude-opus-5-5`.
- New entries go to `cc-claude-opus-5-6-v4/`, beside `cc-claude-opus-5-5-v4/`, which stays as it
  is: a word with an entry in any writer's folder is not written again.
- A finished level stays finished and a passed probe stays passed. A failed probe, or a text
  read again, is judged by the new model.
- The publication gate now keeps that promise (`adaptation_quality.judged_as_it_stands`, the same
  day). It called every estimate outdated once a judge changed, so all 102 published adaptations
  were barred from being published again, with not a word of their text changed: 60 of them could not
  tell Almonium their word counts. A published edition whose chapters are word for word what the
  judges last read now passes. A draft, or a changed text, still waits for the judges of the day.
- The same now holds for a level that was signed off but never published
  (`adaptation_quality.finished`): status ready, a completed review later than its last reading, and
  the text unchanged. 32 levels of October sat ready for two months. A price was part of what named a
  reading until 24 October (17.x), so theirs counted as outdated, and only the levels under way were
  read again; automatic publishing then passed them over on 25 November. All 32 had been read by the
  same two judges under the same instructions as the 102 live ones. 23 had not changed and were
  published. In nine the punctuation repair of 18 November had moved a mark into its sentence: seven
  were read again by the judges of the day, and the two of *Hemsöborna* stay unpublished, because
  Swedish is not a language people learn here.
- The judges' calibration and the writer comparisons in these documents were measured on 5.5
  and have not been repeated on 5.6.

## Word counts and the vocabulary a book asks for (22 December 2026)

The owner wanted each book's word counts, both for a reading test ("which classics can you read?")
and to show what an adapted level saves the reader. Dracula asks for about 17,300 English words
at 98% of the text and its B1 for about 6,200; its sentences go from 17.8 words to 10.0.

- **One document per edition, not a row per headword.** The library has about four million
  edition-headword pairs. As rows their overhead would outweigh them, the mistake
  `docs/STORAGE.md` had just undone for alignments. A document is 75 to 240 KB before compression.
- **A rank is found by frequency**, not by looking the headword up in a ranked list: the lemmatizer
  that reads a sentence and the one that reads a bare word list disagree on some headwords. The
  frequency is the larger of the headword's and its forms', as for the useful words.
- **Names do not count** as words to know. A headword is a name when most of its occurrences are
  tagged one, or are written with a capital inside a sentence and its rank is beyond
  `EVERYDAY_RANK` (3,000), so "I" and "Count" stay words.
- **A compound is as hard as its hardest part** (`COMPOUND_JOINTS`: German, Dutch, Swedish, Danish,
  Norwegian; parts of at least `SHORTEST_PART`, 4 letters). Before it The Trial asked for 108,000
  words at 98%, after it 37,000: *Gerichtssache* is read by whoever knows *Gericht* and *Sache*.
- **Languages are not compared with each other.** German still asks for more words than English for
  the same book. Danish, Greek and Hungarian have short frequency lists (18,000 to 33,000
  headwords), so their 95% or 98% figure can be missing.
- `WITH_HELP` is 95% and `AT_EASE` 98%, the thresholds reading research uses.
- **The book pages say 95%, for every book** (changed the same day; they had shown 98%, or 95% for a
  group with a figure over 30,000, and nothing where that was over 30,000 too). The owner asked what
  makes 29,000 mean something and 31,000 nothing: nothing does. At 95% the medians are 3,800 words
  for an English B1, 6,500 for a B2 and 8,900 for an original. Past `LARGEST_FIGURE` (30,000) the page
  reads "30,000+": there the word lists are too thin to tell figures apart.
- **Only the languages people learn have the card** (`LEARNED_LANGUAGES`: English, German, French,
  Spanish, Italian, Portuguese). simplemma knows 19,000 Ukrainian headwords, so the list stays full of
  inflected forms and *дванадцятий* ranks 23,060th; nobody reads those texts to learn Ukrainian.
- **What the extreme figures found**: Portuguese originals in their first spelling (*cousa*, *anno*,
  *elles*) ask for 79,000 to 142,000 words, and `the-three-cornered-hat-es-original` for 124,000
  because about 42,000 of its 68,000 words are a school edition's English introduction, notes and
  vocabulary.

## An editor's matter in another language is cut out (22 December 2026)

The owner: "cut the english parts out of three-cornered hat". The file was a school edition:
its editor's title page, preface, introduction, notes, Spanish-English vocabulary and footnotes, 12
of 52 chapters, had been read, levelled and adapted as if Alarcón had written them.

- `manage.py cut_chapters <original> 2-5 44-51 [--keep <block>] [--apply]` (`sources/chapter_cut.py`)
  takes the chapters out of the original and of every level made from it in one transaction. A level
  mirrors its original block for block, so the paragraphs that stay keep their text, their links and
  their readings, and no model is asked anything. `--keep` saves a block the splitter left in the
  wrong chapter: here "AL SEÑOR", the first line of the dedication.
- A chapter's reading is filed under the chapter's number and text. The chapters behind the cut get
  new numbers, so their readings are filed again under them, as the other clean-ups do. The book's
  summary is made again from the chapters that are left.
- It refuses a work with a job in progress, a level that does not mirror its original, and an
  explicit gloss on a chapter that goes. (Translations it refused for a day; see the next section.)
- What was cut is kept in the edition's ingest run (`chapters_cut`).
- A bundle now lands over a copy whose chapters have other numbers. Rows land by id, so a renumbered
  chapter could meet the one still in its place, and the database refused the whole bundle.
- A scan of the 58 originals that are not in English (the share of common English words in each
  chapter) found no other such book.
- The same edition prints the page and line after every fifth line, and Gutenberg marks them
  (`class="linenum"`). `PAGE_MARKERS` did not know that class, so 601 of them stood inside the
  sentences, and 53 more came through into the levels. It does now, and a level loses a number only
  where the paragraph of the original it was made from has the same one marked.
- A clean-up that carries a book's readings also makes them the current ones when the judges have
  changed since; before, the summary of the longer text stayed current and a second clean-up lost
  the readings.

## Only the author's text (22 December 2026)

The owner, after the hat: "sometimes our source text contains smth it shouldn't have / can you run
checks across all books to see how widespread it is and how to prevent it / maybe we should do a
small ai sanity call". Then: "remove brod's afterword, build the import check and clean all books /
just replant hashes or whatever to avoid disrupting ready/published and repaying".

**What was in the 118 originals.** Two models (Claude Sonnet 5.6 and GPT-6.2 Sol) read an outline of
each book and named what is not the author's. 117 of 118 held something: title pages and contents
almost everywhere; introductions by others in *Pride and Prejudice* (Saintsbury, 4,300 words),
*Iracema* and *La Barraca*; Max Brod's afterword in *Der Prozess*, under copyright in Germany until
the end of 2038; publishers' lists; a digitiser's notes; Beuchot's footnotes in *Candide*. 25,800
words in all, and as much again in every level and translation made from them.

**The check at import** (`sources/source_check.py`, stage `source_check`, migration 0086).

- `SOURCE_CHECK_SEAT` (default `claude-code:claude-sonnet-5-6:low`) is asked once per text, on a
  plan only, with the outline: every chapter's title, length, opening and ending. Not the book.
  (Since 23 December 2026 also every block of the first and last three chapters and every short
  line below a picture; see "What the source check was not shown".)
- It is asked for public originals, after an import has its text. A reader who waits for a book
  gets it first; the clean text replaces it a minute or two later. Private uploads are not checked.
- A production waits for it before it reads or writes anything, so nothing foreign is levelled or
  translated again. A plan that is used up is asked again every 15 minutes.
- What the model is sure of is taken out. What it doubts becomes the review item
  `source_not_the_authors`, holds the production, and waits for a person: resolve it to keep the
  text, or remove it with `clean_source`.
- A model alone may not take out more than `MAX_SHARE` (10%) of a book's words, nor a stretch of
  more than `MAX_INSIDE_WORDS` (80) inside the story, nor anything its own answer calls the
  author's. Those are left to a person.
- The same answer says which chapters stand before and after the story, so their roles no longer
  rest on their titles.
- An author's own preface, dedication, epigraph and notes stay. So do "THE END", and Percy
  Shelley's preface to *Frankenstein*, written in Mary's voice and printed with it since 1818.

**Marks in the words** (`ingest/text_marks.py`, rules, no model). At import and, with
`clean_source --marks`, in finished books: `_so_` and `#so#` for italics (*Heidi*, *Ved Vejen*), a
hyphen that only broke a line ("celui- là", 236 in three French and Portuguese books, 20 in Greek),
soft hyphens inside words (25, all in our own translations), leftover HTML, "(retour)" before a
note. German and Scandinavian "Hin- und Hergehen" is left alone.

**The first letter of a chapter was a picture** in *Pride and Prejudice* and *Kidnapped*: we stored
"ITHIN a short walk". The picture's own description is the letter; it goes back into the text.

**Cleaning a finished book** (`sources/text_cleanup.py`).

- The original and everything made from it are cleaned in one transaction, block for block. Every
  paid result is filed under a hash of the text it was made for; each is filed again under the new
  one: readings, wording checks, links, reviews, audits, word meanings, the cast, glosses.
- It is all or nothing. If an edition would change its status, stop being publishable, or show a
  reader another level or description for a chapter that stays, the book is left as it was.
- What was removed is kept in the edition's ingest run (`chapters_cut`, `blocks_cut`,
  `blocks_edited`).
- The words are counted again and editions on Almonium's shelf are published again, by themselves.

## One Studio database (22 December 2026)

The owner: "we only need one copy of studio db basically, local is just for migration testing". It
had been decided for staging (3 December) and the dictionary (16 December), and left open for the
books because they were made on the laptop. The last book was made there on 2 December. Since then the
sync carried recomputed results: the word counts, made on the laptop in half an hour, needed hours to
travel ten editions a pass. The timer is off and `docs/SYNC.md` says what is left.

## British and American spelling (22 December 2026)

The question came from The Great Gatsby: an American novel that reads "colour" in Almonium. The 1925
New York edition writes "color" 21 times and "colour" never; the Project Gutenberg text (#64317,
made from Project Gutenberg Australia's transcription), Standard Ebooks and our original all write
"colour" 21 times. We took in a British printing. Our levels then drifted on their own: Anne of
Green Gables' original has 1 British spelling and 117 American, its B1 has 75 and 48.

The owner decided: no switch for the reader; a text we take in is labelled and never respelled;
"mixed" is a label of its own; what we write is held to one spelling, American by default.

- **The table.** `processing/spelling_en.tsv`, 5,277 words (1,297 that only an American text
  writes, 3,980 that only a British one does), made from VarCon by `processing/spelling_table.py`.
  It keeps a word only where one side does not accept the other's spelling, so it leaves alone
  every word whose spelling depends on its meaning (tire and tyre, check and cheque, curb and kerb,
  practice and practise, story and storey) and every choice of word (towards, whilst, learnt).
  `KEPT_LEVEL = 60`: VarCon's rarer, unverified rows are wrong too often ("ernest" to "renest").
- **Checked against a real edition.** Turning the 1925 Gatsby into British with the table makes 92
  of the changes its British publisher made, leaves 3 that depend on meaning and 2 where British
  accepts both, and makes none the publisher did not.
- **The label.** `MIN_EVIDENCE = 15` words that tell, or the text says nothing. `CLEAR_SHARE =
  0.90` one way, or it is mixed. At 0.95 Sense and Sensibility (350 British, 29 American) and The
  Memoirs of Sherlock Holmes (176 and 18) came out mixed; at 0.90 the mixed originals are the ones
  that read half and half.
- **What the library says** (158 English editions on 22 December): originals 43 British, 8
  American, 8 mixed (Bleak House 525 and 321, Poe's Tales 131 and 175, Tom Sawyer 27 and 70);
  levels 42 British, 2 American, 9 mixed; translations into English 22 British, 3 American, 19
  mixed, 2 too short to say.
- **What we write.** `spellings/spelling.py::written_in`: a level takes its original's spelling,
  American where the original is mixed or says nothing; a translation into English is American.
  The model's answer is respelled as it is taken in, before a judge, an audit or a hash reads it,
  so the text that is judged is the text that is read. A paragraph handed back unchanged is the
  author's and stays. A word the text writes with a capital inside a sentence is a name and keeps
  its spelling.
- **No prompt version was raised.** A level's paid probes are found again by the prompt's version,
  so a new version would pay again for every book whose probes are done and whose levels are not.
  The respelling does not need the model's cooperation. A line about spelling can ride with the
  next change to those prompts.
- **Not covered.** Spot fixes to a level's wording, applied fidelity suggestions and modernised
  spellings are stored as the model wrote them. Text already stored (the 9 mixed levels and 19
  mixed translations among them) was unchanged that day: every paid reading of a text is found
  again by its words. `mend_spelling` is that separate piece of work (below).
- **At import.** Every English text taken in gets a note with its label and counts.

### The wrong printing, said at import (22 December 2026)

The owner asked for the Gatsby case to be caught when a book comes in: "that book should
theoretically be American but is actually British, so we should look for another source".

- **The fact.** `Work.original_variety` (migration 0085): the regional form of the language the
  author wrote in, as a BCP 47 tag, blank until a model was sure. It is asked about the author's
  own text, not about where the book came out first: Huckleberry Finn was published in London
  before New York and is American all the same.
- **The question.** `spellings/original_variety.py`, prompt `original-variety` v1, the metadata
  tier (`OPENAI_METADATA_MODEL`), asked once a work from its title, author, language and year,
  only of a public English original. It is its own call and not a new field of the metadata
  proposal: a new version of that prompt would describe every published book again.
- **The rule.** `spellings/spelling.py::WRITES` maps a tag to the spelling it expects (`en-US`
  American; `en-GB`, `en-IE`, `en-AU`, `en-NZ`, `en-ZA`, `en-IN` British; `en-CA` neither).
  `check_source` opens the review item `spelling_source` (a warning) only when the label is the
  clear opposite. Mixed raises nothing: old American books mix on their own (Tom Sawyer 27
  British and 70 American, Poe's Tales 131 and 175), and the note already says so.
- **What it holds.** A new import with the item lands in review, as with any open warning, and is
  not published until an editor resolves the item or the book is imported from another source. A
  book already ready or published keeps its status. The item does not hold the automatic
  sign-off of a level made from that original.
- **Not covered.** The tag is not in a bundle (`promotion.WORK_FIELDS`) and has no field on the
  metadata form; a wrong answer is dismissed by resolving the item. Languages other than English
  are not asked.
- **Asked of the library** (60 English originals, 22 December, $0.011 on the plan's price list).
  Seven have the item. Written American and spelled British: The Great Gatsby, White Fang, The
  Age of Innocence, The Four Million, The Scarlet Letter. Written British and spelled American:
  Black Beauty, The Jungle Book. A second model (GPT-6.3 Astra, without the first's answers)
  gave the same tag for 56 of the 60 and no opposite one: Gulliver's Travels and Dorian Gray it
  called British where the first was not sure, The Secret Garden and The Turn of the Screw it
  was not sure of where the first said American. None of the four has an item either way.
- **The run belongs to the work.** A model call that belongs to an edition is refused by a light
  reading copy, which 48 of production's 60 English originals are, and would turn a working
  copy's reader values off (`AIRun.save`). The question is about the work, so its run has no
  edition.

### Mending what was already written (22 December 2026)

The owner: "experiment with replacing in-place safely without trigger AI and ruining
ready/published status". 37 texts of ours spelled both ways: 18 levels and 19 translations.

- **The ordinary correction is the wrong path.** One level (Anne of Green Gables B1, published,
  90 words in 77 paragraphs) put through `revise_block_text` on the laptop's copy, in a
  transaction that was taken back: every stored result stopped being current, the level could
  no longer be published ("complete, current difficulty estimates are required"), its sentence
  links went stale, and 77 analyses were queued.
- **The path that works** is `text_cleanup.clean`, which a clean-up of the same day built for
  taking foreign text out of finished books. A respelling is a set of edits inside paragraphs
  (`processing/spelling.py::edits`), so `spellings/spelling_mend.py` hands them to it. The same
  level through it: status, level, sign-off, audit, publication and every sentence link as
  before; no job that asks a model; one free recount of the words and one publication queued.
  A second, separate implementation written for the experiment moved the same 157 sentence
  links and gave the same state.
- **Tried on the laptop's full copies**, each book in a transaction that was taken back, with
  every edition of the family compared before and after. Of 25 books: 22 carried with nothing
  changed for any edition; one carried but its level lost its standing (next point); one was
  refused for a job left running there; one the experiment's own script failed to measure.
  After the mend each text reads American or British, with at most one word of the other side
  left.
- **A signed-off level lost its sign-off.** A level that is ready, not yet published, is
  finished while its sign-off is later than its last reading (`adaptation_quality.finished`).
  A clean-up files the readings under the new text as new rows, dated today, so the sign-off
  looked older than the reading. The clean-up's own check did not see it where the level could
  not be published for another reason (no publication year). `finished` now leaves out a
  reading that carries a clean-up's mark (`chapter_projections.CARRIED`): nobody read
  anything. A reading really made after a sign-off still counts.
- **The mend checks for itself.** Besides the clean-up's refusals, every edition of the book
  must stand after the mend as it stood before (`spelling_mend._standing`: status, whether it
  can be published, level, sign-off, judged as it stands, audit). One difference and the book
  is left as it was.
- **Open findings stay.** The clean-up retires an open finding whose quoted words are gone.
  For a respelled word that is wrong, so the quotes of the open findings on the changed
  paragraphs are respelled first.
- **Only the mixed ones.** 24 translations and 3 levels of mixed originals are British
  throughout. They are consistent and say so on their label; the mend leaves them, though a
  new one would be written American.
- **Not covered.** A paragraph with an approved gloss on a respelled word stops the book (the
  clean-up refuses an edit inside a glossed phrase); none of the 37 has a gloss. The laptop's
  copies are not mended and must not be sent to production.

### Words with the spelling, and four printings put back (23 December 2026)

The mend of the day before ran on production with the owner's "apply the fix, yes": 36 texts
(18 levels, 18 translations), 35 to American and The Sign of Four B2 to British, in 41 minutes.
Every one of the 196 editions of those books kept its status, no model was called, and each
recount and publication that followed succeeded.

The owner, of the texts of ours that are British throughout: "the problem is spelling is not
the whole story, right? they could use British-only words.. which would make them
inconsistent".

- **Measured on production's levels and translations.** In the 86 that are spelled British,
  `towards` 5,043 times and `toward` 255, `afterwards` 1,168 and `afterward` 28. In the 7 that
  are spelled American, `towards` 6 and `toward` 236, `afterwards` 2 and `afterward` 81, and no
  `whilst`, `amongst`, `learnt`, `leant`, `spilt`, `spoilt`, `backwards`, `forwards`,
  `downwards` or `onwards` at all. A model writes one English: its words go with its spelling.
  The 36 that spelled both ways were half and half in their words too (700 and 408 in the
  translations), chapter by chapter.
- **A text that is one spelling keeps it** (`spelling_mend.held_to`). The 24 British
  translations and the British levels are British all through; American spelling alone would
  make them read both ways, which is the fault the mend exists to remove. A level still follows
  an original that is one spelling, and a text that spells both ways still goes where a new one
  would.
- **Everyday words** (`processing/everyday_en.tsv`, `processing/spelling.py::everyday_words`):
  14 words an American text of ours gets in another form (`towards`, `afterwards`, `upwards`,
  `downwards`, `onwards`, `outwards`, `homewards`, `whilst`, `amongst`, `learnt`, `leant`,
  `spilt`, `spoilt`, `dreamt`) and one a British text does (`afterward`). A word is in the file
  when our own writing shows it to be one side's (the counts above) and when every occurrence
  can be replaced whatever it means. That second question was judged twice, the second time
  blind by GPT-6.3 Astra: the two agreed on 29 of 32 candidates, and the three the second
  refused are out with the ones both refused (`backwards` for "backwards and forwards",
  `inwards` the noun, `toward` to `towards` for the old adjective; `forwards`, `burnt`,
  `spelt`, `smelt`). `amidst`, `leapt` and `knelt` were safe and are out because both sides
  write them.
- **Not spelling.** VarCon lists these beside spellings and the spelling table leaves them out
  on purpose (`spelling_table.NOT_SPELLING`, `DROPPED`): Hawthorne has `towards` 48 times and
  `toward` never. So no label counts them (`spelling.version()` did not move and nothing was
  counted again), and they are never changed in a text we took in.
- **New writing** is held to them as the model's answer is taken in (`respell_written`), with
  the spelling. No prompt version was raised, for the reason given on 22 December: a level's
  paid probes are found again by the prompt's version.
- **Four printings put back.** Of the seven originals with the import item, the owner had
  Gatsby, White Fang, The Age of Innocence and The Four Million fixed where they stand
  ("fix in place for free with the same command - agree"). Their words are the author's and
  only the spelling is the publisher's: Gatsby has `toward` 47 times and `towards` 5 beside 106
  British spellings and no American one. Importing another source would have thrown away what
  was made from them: across the seven, 8 levels and 23 translations, $4.33 to $6.68 a book on
  the ledger where it was recorded. `mend_spelling --original` is the exception to "a text we
  take in is never respelled": by name, only for an original that is clearly one spelling where
  its author wrote the other (`spellings/spelling.py::other_printing`), spelling only. Its
  English levels follow it in the same pass, and a paragraph a level kept as the author wrote
  it changes exactly as the original's does. The result is today's spelling of that side, not
  the first edition letter for letter (said to the owner on 22 December: the table restores 88
  words of Gatsby and modernises 19 that the 1925 edition itself spelled the British way).
- **The Scarlet Letter was checked, not changed** (the owner: "check"). Its text is Project
  Gutenberg's #33 to the word (281 British spellings, 16 American; `recognised`, `connexion`,
  `labour`). The Boston edition of 1878 (James R. Osgood, late Ticknor & Fields; Gutenberg
  #25344) has 77 British and 156 American: `labor`, `splendor`, `honor`, and still `centre`,
  `marvellous`, `offence`, `mould`. So ours is a British printing, and the American one is
  itself mixed; the table would restore about 204 words and modernise 77. `towards` is 48 to 0
  in both: Hawthorne's own.
- **Black Beauty and The Jungle Book were left.** Their American printings changed the words
  too (`toward` only), so they read American throughout, and the table knows 1,297 words on
  the way to British against 3,980 on the way to American.
- **Not covered.** Word choice beyond the list (`railway`, `fortnight`, `shan't`) and grammar
  are the model's; a line in the level and translation prompts saying which English to write
  still rides with the next change to those prompts. A printing is put back by the table, not
  against a copy of the right edition.

### The author's English for a book that spells both ways, a way back, and telling the reader (23 December 2026)

The owner, on the rule of the day before: "yesterday's 'American when the original is mixed'
rule / maybe let's rethink it / if mixed, let's do that variety (Am/Br) what author originally
wrote?" And on what a respelled original is: "i prefer improvement, not author's exact. i like
polish/refinement. but we should probably disclose that somehow.."

- **The rule** (`spellings/spelling.py::written_in` for new writing, `spelling_mend.held_to` for
  finished text). A level follows an original that is one spelling, as before. Where the
  original spells both ways, or is too short to say, the level is written in the English the
  book's author wrote: `WRITES[work.original_variety]`, the tag asked for on 22 December for the
  import warning. American only where that is not known (three works nobody could place, and a
  Canadian one), and for a translation into English. It replaces "American where the original
  is mixed". Why: every change to a text should go toward its author, and of the nine originals
  that spell both ways six are American books and three are British (Bleak House, The Lost
  World, The Shadow Line), whose levels the old rule turned American.
- **For a finished level the author's English overrides the spelling the level is in.** The
  day before, a level that was one spelling kept it whatever its book was; that stays true
  where the original says nothing about its author, and for translations. Six levels stood
  against their author when the rule changed: Bleak House B2, The Lost World B2 and The Shadow
  Line B2 (British authors, American since that morning's passes), and Ethan Frome B1, The Call
  of the Wild B1 and The Legend of Sleepy Hollow B1 (American authors, British as the model
  wrote them).
- **A way back** (`mend_spelling --undo`, `spelling_mend.plan_undo`, `processing/spelling.py::
  put_back`). The morning's words pass turned `towards` into `toward` in those three British
  levels (241 words in Bleak House B2), and the table cannot turn them back: of the everyday
  words only `afterward` goes the British way, by the blind check's refusals. The clean-up
  keeps every paragraph as it read before it was changed, so an edition gets back the words it
  had before its first mend, letter for letter, through the same clean-up and the same
  refusals, and is then held to British. Only a word that is the respelling of the word that
  stood there is put back: a sentence a spot fix wrote since is not the mend's. What an undo
  took back is kept under the reason `spelling undone`, and the mends before it are spent.
- **Improved, not reconstructed.** A printing put back into its author's English gets today's
  spelling of that side, not the first edition's letters (the table restores 88 words of
  Gatsby and modernises 19 the 1925 edition itself spelled the British way). The owner prefers
  that to the exact text, on condition that the reader is told.
- **Telling the reader** (`Edition.spelling_updated`, migration 0087; `spellingUpdated` in the
  publication; `spellings/spelling.py::spelling_updated`). The mend of a printing sets the flag
  on the original, and an undo of it clears it. Almonium is sent `spellingUpdated: true` for an
  original that is flagged and still one spelling, and nothing for any other book; the key is
  added to `publication_input_hash` only when true, so only those originals are published
  again. The web and mobile book pages say, under the spelling label: "Spelling updated to
  modern American. No words were changed." Levels and translations never say it: they are
  our own writing. The line says what we did and not whose the words are: The Jungle Book's
  American printing may have changed `towards` to `toward`, and we cannot tell. A stored fact and not a rule in the clients, because code reads it.
- **The remaining printings.** The Scarlet Letter (a British printing of Hawthorne; its level
  followed it) goes to American, and The Jungle Book (an American printing of Kipling) to
  British: every word the label counts as one side's is in the other side's table, so both
  come out one spelling. That corrects the entry above, which called the British table too
  thin for it. Black Beauty stays as it is and its item is resolved: its American printing
  changed words, not only letters (`check-rein` 17 times and `bearing rein` once; Sewell's
  word is the bearing rein), and words are not ours to guess back.
- **Run on production the same day**, each after a preview that refused nothing, with no model
  asked. The undo gave Bleak House B2 back 738 words in 605 paragraphs, The Lost World B2 98
  and The Shadow Line B2 71. The Scarlet Letter went to American (281 words in the original,
  329 in its B2) and The Jungle Book to British (72 and 55 in its B1). The four originals put
  back that morning were flagged by hand, once, and announced with `measure_spelling`; with
  the two of the afternoon, six originals carry `spellingUpdated`. Black Beauty's item was
  resolved. The pass over everything else had 44 texts and 775 words to change: the six
  levels above, and 38 texts that keep their side and lose stray words.
- **Two steps counted one text at once.** A mend counts an edition's spelling as soon as it
  has changed it, and so does the lexical job the change queued; with an idle worker both
  inserted the same count and the command died after the book was saved, twice in six books.
  `spellings/spelling.py::measure` now takes the count that was kept first.
- **Not covered.** The flag does not travel in a bundle. A spot fix to a level's wording is
  still stored as the model wrote it, so a stray spelling can come back until the next pass.
  Nothing compares a respelled original with a copy of the right edition.

### German in today's spelling (23 December 2026)

The owner asked whether the spelling work carries over to other languages. Measured on
production: of 130 German editions, the 89 machine translations into German are all in today's
spelling, 19 of the 21 originals are in the spelling that was official from 1901 to 1996
(`daß`; Heidi had been modernised by its source, and In der Strafkolonie came typed with no ß
at all, see the end of this section), and of the 20
levels 11 mixed the two in one text (Buddenbrooks B2: `daß` 1,171 times and `dass` 31) and 6
were old all through. The owner: "start with german, update to modern de".

- **Every German text is in today's spelling**, originals included. That is the difference
  from English, where an original keeps its spelling unless it is a printing from the other
  side: no German reader is taught `daß`, and the owner wants the text improved, not
  reconstructed. The reader is told with the same line as for an English original
  (`spellingUpdated`; "Spelling updated to today's German. No words were changed.").
- **Spelling and nothing else.** The table (`processing/spelling_de.tsv`, 792 rows that day)
  holds what
  the 1996 reform, as amended in 2006, changed in every sentence. The originals turned out to be
  in the 1901 spelling already (no `Thür`, no `seyn`), so nothing older had to be decided. A
  word form of the author's is not spelling and stays (`Türe`, `frug`, `Kopfe`), and so does
  what today's rules still allow (`Photographie`, `selbständig`, `kennenlernen`, `Geschoß`).
- **Where the table comes from.** Every word with ß in the German originals and levels (2,275
  with the phrases) was sorted by what the library's own German translations write: 448 old
  forms they never write and whose ss form they do; 865 they write as they are; the remaining
  815, mostly compounds and names, were decided from those (`Walnußbaum` from `Nuß`,
  `Mengstraße` from `Straße`) and one by one. The other words are the reform's list as far as
  the 21 books use them, with the splits and the fixed phrases counted in the text first
  (`jedesmal` 178 times, `irgend etwas` 178, `um so` before a comparative 147, `heute abend`
  and the like 197).
- **Checked blind.** `gpt-6.3-astra` was given the 2,275 words without the table's answers and
  asked for today's spelling of each: 2,245 the same. The 30 others: 4 Geschoß words it puts
  into Germany's spelling and the table leaves (Austria writes them so, and four of the authors
  are Austrian); 12 it splits or hyphenates under rules the table does not take on
  (`schwarzweißrot`, `blendendweißen`); 4 names, typos and dialect forms it changed against its
  brief; `ausgeschoßner`, which the table had missed and now has; `bißken`, `g'faßt` and
  `geradesogut`, which were taken out of the table; `ebensogut`, `ebensowenig` and
  `Gemütsroheit`, which stay in it because the same model changed `ebensoviel` and `Roheit` and
  the library's translations never write the joined forms.
- **Names.** A capital says nothing in German, so a name is a table word that follows a title
  at least twice in a text (`_NAMED_TIMES = 2`). Tried on production's text before anything was
  changed, it finds one, the teacher Stengel in Buddenbrooks; his genitive (`Marcellus
  Stengels`) had slipped through the first trial and is kept now.
- **What stays as printed, and how much.** Phrases whose capital depends on the sentence:
  `im übrigen` 71 times, `aufs neue` 106, `im allgemeinen` 37, `im stillen` 24 among them,
  about 300 places in the 19 books. A rule that capitalises `im allgemeinen` also capitalises
  the adjective in `im allgemeinen Interesse`; a model could read each place, and nobody has
  asked for that.
- **Counted with the same bars** (`MIN_EVIDENCE = 15`, `CLEAR_SHARE = 0.90`). A German text
  says `de-1996` or `de-1901`; half and half is never told to a reader. The count's shape
  changed with it (`counts` and `words` by label), so `spelling.version` now carries the
  language and every English edition is counted again the next time it is measured, to the same
  label.
- **The trial.** The new rules run over production's 41 German originals and levels, changing
  nothing: 24,955 words and phrases would change (Buddenbrooks 3,058 and its B2 2,834, Der
  Untertan 1,848), 847 different ones, and no word with ß is left that the table has not seen.
- **Not covered.** A German book imported later brings words the table was not made from; they
  are named in the edition's note and wait for a row. The prompts of the level and translation
  writers still do not name a spelling: the answer is respelled as it is taken in.

**The run, and two things it found (the same day).** `mend_spelling --original` over the 21
originals on production: 39 editions respelled, none refused, every status, sign-off and
sentence link kept, no model asked, all 39 labelled `de-1996`.

- **`um so` before a word that only looks like a comparative.** The preview of the
  translations wanted `umso` in three places that are not one: `um so schwer geprüft zu werden`,
  `Um so sicher manövriert zu werden`, `um so voller Sehnsucht zu sein`. Nothing of that was
  applied, and all 147 places changed in the originals and levels were read again and are
  comparatives. The rule now refuses the adjectives whose own form ends in -er and the small
  words (`_NO_COMPARATIVE`, `_ENDS_IN_ER`; a second model was asked blind for such words, 248,
  and the list was widened from its answer), a bare form before a noun, and a clause that ends
  in an infinitive with `zu`. It still takes every one of the 61 different comparatives of the
  originals and of the 207 that follow `umso` in the translations; of the 147 places it would
  now leave one (`um so kleiner schien er zu werden`), which stays changed. An undo finds every
  place a phrase could have been joined (`edits(..., loosely=True)`), so it does not depend on
  which reading of the rule made the change.
- **A text typed without ß.** In der Strafkolonie and its B2 level have no ß (`heisst`,
  `schliesslich`, `Füsse`), about 115 places each: the source was typed the Swiss way, which is
  not what a learner of German is taught. Its 57 such words are rows of the table now (kind
  `ss`), each with the ß the translations write (`heißt` 949 times, `heisst` never); a second
  model, given them among 49 words that are right as they are, agreed on all 57. They are a
  kind of their own because the ß they get is written by both spellings: as `new` rows they
  made `heißt` and `groß` signs of today's spelling and an old text half and half, which a test
  caught before the release. They apply only to a text typed without ß (`_TYPED_MIN = 5`: at
  least five such words, and more of them than words with ß): tried on production's text
  first, the rows also changed `Weiss & Co.` and `Gross & Hankey's` in two Sherlock Holmes
  translations, `Burgen-strasse 16` in Dracula and `die Sassen der Hasen` in Le Grand Meaulnes,
  where such a word is a name, a quotation or another word. Words that are another word with ss
  have no row (`Masse`, `Busse`, `floss`), and `Ass` the card is a `noun` row. Only this book's
  words are covered. The second trial: 99 places in the original and 99 in its level, and in
  the 89 translations 12 places in 9 books, all of them the reform's words (`Roheit` 8 times,
  `statt dessen`, `daß`, `schneuzen`, `Zierat`).

### Which form of the language a writer is told, and Portuguese (23 December 2026)

The owner chose for Portuguese ("brazilian") and asked, before anything was built, how much
work was in progress and whether a changed writer prompt throws it away ("can we avoid that
for currently pending?").

- **What was in progress.** Nothing queued or running that depends on a writer prompt.
  Thirteen books had a passed probe and no level yet (six English B1, Der Prozess B2, Os Maias
  B2, Trafalgar B1, three French, one Hungarian).
- **What a new prompt version costs.** A level half made stops ("Generation configuration
  changed", `book_adaptation.run_book`) and starts again; a passed probe keeps its verdict
  (`adaptation_floor.ladder`) and its three chapters are written again
  (`book_adaptation.probe_chapters` takes them only when the probe was asked with today's
  prompt; until 25 December 2026 also only when today's model wrote them);
  finished levels and translations are not touched. (The section of 23 December on words
  with the spelling says the line "rides with the next change to those prompts" because a new
  version would pay for the probes again. It would not: the verdict is kept.)
- **The line is added to the request, not to the prompt** (`spellings/spelling.py::writer_note`,
  `WRITER_NOTES`). It goes in where a reviewer's corrections go, after the saved prompt:
  `adaptation.queue_pilot` for a level's chapter, `ai_translation._prepare_translation_run` for
  a translation. No prompt version moved (level `PROMPT_VERSION = 7`, `B1_PROMPT_VERSION = 5`,
  `LOCALIZED_PROMPT_VERSION = 8`, `LOCALIZED_B1_PROMPT_VERSION = 6`; translation
  `PROMPT_VERSION = 1`), so `generation_spec` and `probe_spec` are what they were, a paid
  chapter is still found by `text_identity` (text, level, language, processor, prompt version,
  feedback), and a translation's run key is the one it had. A chapter asked for again makes a
  new pilot run, whose request differs by the line, and takes the paid answer. A chapter that
  was paid for before the line keeps the form it came in; its spelling is held as before.
- **What a writer is told** is what `written_in` answers: British or American English as
  decided on 22 and 23 December, today's German, and for Portuguese the rule below. One
  sentence each, naming the form and three or four words that show it.
- **Portuguese.** A translation is Brazilian. A level follows the Portuguese of its author
  (`Work.original_variety`: `pt-BR`, `pt-PT`), the same direction as English, so a level of Eça
  de Queirós is European. Where the work has no tag the writer is told nothing.
- **No table.** Brazil and Portugal differ in grammar and words ("está fazendo" and "está a
  fazer", `trem` and `comboio`, `me disse` and `disse-me`) more than in letters, so nothing
  respells one into the other and Portuguese is not in `spelling.LANGUAGES`. It is in
  `spelling.TOLD_APART`: a text is counted by the progressive with the verb estar, the one
  turn of phrase that is frequent and belongs to one side. With any verb ("continuou a
  andar") it is said on both sides. Same bars (`MIN_EVIDENCE = 15`, `CLEAR_SHARE = 0.90`).
- **Measured on production**, European and Brazilian turns, as the released rule counts
  them: Huckleberry Finn 0 and 223, Jenny 79 and 0, White Fang 4 and 45; the levels Dom
  Casmurro B1 1 and 59, Quincas Borba B1 0 and 90, Dom Casmurro B2 4 and 36, O Cortiço B2 8
  and 31, Iracema B2 0 and 1. So Jenny was European all through, O Cortiço B2 goes both ways
  and says nothing, and Iracema B2 is too short on such sentences to say.
- **An original is not counted.** Machado de Assis and Aluísio Azevedo write "está a fazer"
  beside "está fazendo", as Brazil did in their century, so the count would call a Brazilian
  novel mixed. An original tells Almonium the Portuguese its author wrote (the work's tag,
  asked once a work like an English one, `ASKED`), and nothing where there is no tag.
- **A text of ours in the other Portuguese** is a review item (`spelling_written`). It is
  told to the reader as what it is (`pt-PT`), not as what it should be.
- **Putting it right where it stands** (`spellings/variety_rewrite.py`, `manage.py
  rewrite_variety`). The owner had asked for "small chunks, super cheaply": the text is not
  translated again, a model edits it in stretches of `BATCH_CHARS = 10_000` characters, and the
  result goes through the clean-up, so no reading, audit or link is paid for again.
  - **Tried first on three stretches of Jenny** (61 paragraphs, 16,890 characters, read-only,
    nothing kept), with the small tier (`gpt-5.6-luna`) and the translation writer
    (`gpt-6.2-astra`), both at low effort. Both returned every paragraph under its id with its
    punctuation untouched; nothing was refused. The small model changed 32 paragraphs in 79
    places and left what the label counts where it stood ("estás a falar", "estás a pensar"),
    and once changed who is spoken to ("Estás a ver" to "Está vendo"). The translation writer
    changed 48 paragraphs in 142 places, took those phrases, kept tu, and made the changes
    an editor would: `guitarra` to `violão` with its article, `candeeiro` to `lamparina`,
    `rapariga` to `moça`, `connosco` to `conosco`, `apetecia-lhe` to `tinha vontade de`. So the
    writer is the translation writer (`variety_rewrite.seat`). On the plan it costs no dollars;
    a call is about 19,000 tokens in, most of them the command line's own, and 1,500 to 2,000
    out, 35 to 40 seconds.
  - **What is checked of each paragraph** (`refused`): it is not empty; its sentence ends,
    dashes and quotation marks are the ones it had, in the same order; its length moved by no
    more than a quarter (`LENGTH_SHARE = 0.25`), or 20 characters where it is short
    (`LENGTH_FLOOR = 20`). The sentences must stay because the links to the original are by
    sentence. One that fails is asked once more, then left and printed.
  - **Left on purpose.** How people address each other: in Jenny who says tu to whom is part
    of the story, the European text says `a menina` and `você` where it is formal, and a
    rewrite to `você` would fold the two together. Quotation marks: the Brazilian levels of
    Machado de Assis print «» as well. A paragraph a level kept as its author wrote it.
- **The run on production** (the same evening). The five Portuguese originals were asked
  about (`ask_original_variety`, five small calls, $0.001): Machado de Assis, José de Alencar
  and Aluísio Azevedo `pt-BR`, Eça de Queirós `pt-PT`. Jenny: 58 stretches and one second ask,
  59 calls on the plan (1.23 million tokens in, most of them the command line's own, 182,000
  out; $0.88 of the plan's share, no dollars), about twenty minutes three at a time. All 2,858
  paragraphs came back and none was refused; 1,890 changed, in 5,804 places. The most
  frequent: `a olhar` to `olhando` (43), `menina` to `senhorita` (42), `riu-se` to `riu` (34),
  `rapariga` to `moça` (28 and 13 in the plural), `em baixo` to `embaixo` (26), `própria` to
  `mesma` (26), `mamã` to `mamãe` (24), `elétrico` to `bonde` (20), `comboio` to `trem` (12).
  Formal `si` and `consigo` became `você` (18 places); tu stays (128 places before, 136
  after, te 292 and 287); every « » and — is where it was. The seven editions of the book stand as they stood,
  the 17 open findings of the translation are open on the new words, 2,337 sentence links
  were carried, and the text counts 79 Brazilian turns and no European one (79 European and
  no Brazilian one before). The preview had been released on three stretches first.
- **What the first pass left.** Each stretch is edited by itself. `menina Winge` and
  `senhorita Winge` stood side by side in the translation as it was written (36 and 8) and
  did after the first pass (21 and 23), because the brief said that forms of address stay.
  Counted on the stored text after it: `menina` as a title before a name in 46 places of 44
  paragraphs (Winge 21, Jahrmann 19, Eck 3, three other names once) beside `senhorita`
  before a name in 55, and `um bocado` once. Nothing else of Portugal was found: `menina`
  for a girl (49 places), `sítio` for a small farm, `camisola` for a nightdress and
  `continuar a` are Brazil's too and stay. The brief now names `senhorita` as a word
  (`EDITORS`), and `rewrite_variety --matching <pattern>` sends only the paragraphs that
  still have such a word: for this book `'\b[Mm]eninas? [A-ZÀ-Ý]|\bum bocado\b'`, one
  stretch of 8,300 characters, run once this was released. In a few places where Portugal
  joins two pronouns (`meteu-lhos na boca`, `ansiava por lho entregar`) the Brazilian
  sentence names one of them only.
- **The labels after it**: Huckleberry Finn, White Fang and Jenny `pt-BR`; Dom Casmurro B1
  and B2 and Quincas Borba B1 `pt-BR`; the four Brazilian originals `pt-BR`, Os Maias
  `pt-PT`; O Cortiço B2 (31 Brazilian turns and 8 European) and Iracema B2 (one turn) say
  nothing. Eleven editions were published again with their label.
- **A level counts only what it wrote itself** (the owner, 23 December 2026, later that
  night: "count only what the level wrote itself"). O Cortiço B2 was to be evened out to
  Brazilian. Read before anything was run, all 8 of its European turns were Azevedo's own,
  kept from the same paragraphs of the original: narration ("Toda ela estava a pedir homem")
  and the speech of his Portuguese ("Estás a queixar-te da sorte sem razão!"). The original
  has 15 such turns beside 23 Brazilian ones, and Os Maias, written in Portugal, has 54 of
  the Brazilian kind beside 29. A rewrite would have changed the author's sentences in a
  level that is to follow him, so nothing was rewritten and the count changed instead. In a
  Portuguese level of a Portuguese book we took in (`spellings/spelling.py::_level_of`), as
  many turns of a side as the author has in the same paragraph are his and are left out
  (`processing/spelling.py::_own`: the ones in his very words first, then one more for each
  turn of his that is left, so a level that puts his "estivesse a espiar" into "estava a
  espiar" has kept his turn). The kept count names how many were left out (`authors`), and
  so does `measure_spelling`'s line. The count's version moved, so every Portuguese text is
  counted again; a translation counts what it did.
- **A level with too little of its own says its author's Portuguese**
  (`spellings/spelling.py::follows`). What a level writes itself is seldom `MIN_EVIDENCE` = 15
  turns. Measured on production's five levels: Dom Casmurro B1 41 Brazilian and 1 European,
  Quincas Borba B1 59 and 0, Dom Casmurro B2 11 and 0, O Cortiço B2 8 and 0, Iracema B2 1
  and 0: of 121 turns the levels wrote themselves, one is European. Under 15, a level says
  what its original says, the Portuguese its author wrote (`Work.original_variety`), as long
  as `CLEAR_SHARE` = 90% of what it did write is that Portuguese, and nothing otherwise.
  With 15 or more the count decides as it did, and a level that is clearly the other
  Portuguese is the review item. Nothing is followed where nobody knows what the author
  wrote. After it O Cortiço B2 and Iracema B2 say `pt-BR`, Dom Casmurro B2 keeps `pt-BR` by
  this rule, and the two B1 levels keep it by their count. `rewrite_variety` refuses such a
  level as it refuses any text that reads right already (`stands_in`).
- **Not covered.** A translation of ours that goes both ways says nothing and has no item.
  An unattended production whose translation came out in the other Portuguese is held at
  sign-off by the item and waits for the command; the pipeline does not run it by itself.

## Which chapters are the story (23 December 2026)

Every chapter is marked front matter, story or back matter. The level gate, the book's own
estimate, the probe, the character cards and the check for untranslated paragraphs read the
story only. In 37 of the library's 118 books at least one mark was wrong, 55 chapters in all.
29 of them were story that nothing counted, the first chapters of *Ethan Frome*, *Anne of
Green Gables*, *Madame Bovary* and *Emma* among them; 26 were prefaces and notes counted as
story.

**Why.** The marks were a guess from the chapters' titles, made once at import.

- A chapter takes its title from its first heading, and over a first chapter that is often the
  book's own title or "PREMIÈRE PARTIE". The rule of 24 October that took title pages out of
  the story looked for exactly that, a leading chapter named after the book, and never at
  what the chapter held. The rule itself was wrong about 31 of the 55.
- The other 24, in 13 books, the rule had right by now. It was corrected several times that
  month, and a correction reached only the books imported after it: the ones before kept their
  marks until somebody ran `manage.py chapter_roles` over them.
- Words it did not know: "FIM", "Footnotes.", an author's letter with a title of its own.

**What decides now.** The source check reads each new public book once for where its own story
starts and ends. That answer is kept by paragraph (`summary["story"]` of the `source_check`
run), so it holds when chapters are renumbered or cut anew, and it stands over the titles
everywhere: at import, in `recut_source` and in `chapter_roles`. The titles remain the first
guess, and the only one for private uploads, which are not checked. Against the 118 books read
by two models the guess was wrong for 79 chapters in 35 books; it now also weighs how much prose
a chapter holds (`PROSE_WORDS` 150 words, in paragraphs of `PARAGRAPH_WORDS` 25 or more) and is
wrong for 29 in 13.

**Correcting a finished book costs nothing.** A judge's reading belongs to its chapter and does
not name the mark; only sums made from the readings do. `front_matter.remark` changes the marks
of an original and of everything made from it in one transaction, through the clean-up of
finished books, and `chapter_projections.reckon_book` adds the book up again from the stored
readings, whichever judge made them. The old way retired the estimate and queued a new one from
a run of *today's* judges, which a book read by earlier ones does not have; that would have
closed the gate of a published level, and is why the marks were left alone the day before. A
book is left as it was if any edition would change its status, its level, its gate, or what a
reader is told of a chapter. In the library's 37 books none does.

## What the source check was not shown (23 December 2026)

**What went wrong.** The outline showed 14 blocks from the opening of a first or last chapter and
8 from its end. A publisher's list or a transcriber's list of corrections is longer than that, so
its first half was among the blocks left out. The models said so ("it may begin before p80, in
unseen blocks"), and nothing read what they said. Of the 118 originals cleaned the day before,
nine kept such matter: *Amok*, *Taugenichts*, *Der Golem*, *Professor Unrat*, *Peter Schlemihl*,
*La barraca*, *Os Maias*, *Through the Looking-Glass*, and two notes of Beuchot's in *Candide*.

Captions were the other half: a line below a picture, in the middle of the book, where only 4 and
3 blocks of a chapter are shown. *Pinocchio* had 70, *The Jungle Book* 45, *A Pál utcai fiúk* 36,
*Pride and Prejudice* 12, *Vingt mille lieues* 3, *A Christmas Carol* 2.

**What it is shown now** (`source_check.outline`).

- Every block of the first and last three chapters: the opening and ending as before
  (`EDGE_SIZE` 240 characters a block), those between by their first `MIDDLE_SIZE` 60.
- In every chapter, each line of up to `CAPTION_WORDS` 45 words that stands directly below a
  picture, marked "after a picture". It is a caption if it names the picture or repeats a line
  of the story, and the author's if the story runs on through it.

The library was not asked again: what the outline had hidden outside the stories was read in full,
and the captions were found by the words they repeat. All of it was removed with
`clean_source --remove`, with every paid result kept.

## A note of its own for GPT, and Gemini tried as a judge (23 December 2026)

**What was wrong.** GPT read nearly every B1 text as B2. On 216 chapters written for B1 that
Opus 5.6 and GPT-6.2-sol both read, they agreed on half, and GPT was the stricter one in all the
others but one. The two list largely the same hard words and quote the same sentences, and GPT's
own notes call the sentences easy. They drew the line in different places: the last sentence of the
judges' note (`WORDING_NOTE`) says to raise the level "only for words a reader at that level would
not know", and not how many. GPT raised it for having found some.

**What was measured.** One chapter of ten English books at B1, at B2 and as the author wrote it, and
all 17 windows of *The Jungle Book* B1; one reading each. "Right" is the level we wrote for, not a
teacher's mark, and these judges helped to approve many of the texts.

| Judge | B1 texts at B1 | B2 texts at B2 | *Jungle Book* windows above B1 |
|---|---|---|---|
| Opus 5.6, the note as it was | 10 of 10 | 10 of 10 | 0 of 17 |
| GPT-6.2-sol, the note as it was | 2 of 10 | 10 of 10 | 7 of 17 |
| Gemini 4 Neon, the note as it was | 7 of 7 | 8 of 8 | 0 of 13 |
| Gemini 4 Carbon, the note as it was | 6 of 7 | 6 of 6 | 0 of 14 |
| **GPT-6.2-sol, "how often, not how many"** | **9 of 10** | **10 of 10** | **0 of 17** |
| Opus 5.6, "how often, not how many" | 10 of 10 | 6 of 10 | 0 of 17 |

In the other languages it helps less. On thirteen German, French, Spanish, Italian and Portuguese
books GPT called two of eight B1 chapters B1 under the old note and four under the new one, and all
eleven B2 chapters B2. The four it still puts at B2 are *Michel Strogoff*, *La Dame aux camélias*,
*El sombrero de tres picos* and *Quincas Borba*, one chapter each.

**What changed.** The owner agreed the same day. GPT reads an adaptation with `FREQUENCY_NOTE`
(prompt version 7, 8 in other languages): two or three new words in a hundred are within what a
reader copes with, and the level rises when the reader would keep losing the story. Opus keeps
`WORDING_NOTE` (5 and 6), because the new note makes it too mild. The note goes by the model's name
(`gpt-`), in `pilot_difficulty.judge_specs`. Originals are read by the whole rubric, as before. The
strictest judge still decides, and `ABOVE_CHAPTER_SHARE` (0.20) and `SPLIT_CHAPTER_SHARE` (0.10) did
not move.

**Nothing finished is read again.** In 55 texts read under both notes the new one never gave a higher
level (34 the same, 21 lower). So a reading GPT made under the old note stands where it held the
target (`adaptation_wording._standing`), and only a chapter it put above the target is asked for
again. A level that was dropped after a probe is not tried again by itself: a probe records the
first judge's prompt, which did not change.

**Gemini is not one of the judges.** Neon tells B1 from B2 as well as Opus does, but called all seven
originals it read B2, where Opus called some of them C1, so it would not notice a B2 text that is
still too hard. Its allowance goes to the dictionary's entries.

## Corrections that would break the sentence (23 December 2026)

**What was wrong.** An auditor quotes the words it objects to and writes a correction. The quote and
the correction often cover different stretches: it quotes "she began to fear" and writes "But she
began to fear", and the sentence already began with "But". `replacement_span` widened the replaced
stretch only when the correction was longer than the quote by whole matching words, and
`repeats_text` looked only for a repeated sentence. The auditors read a chapter again after `produce`
corrects it and did not report these; after "Apply audit corrections" nobody reads it, because a
change of two percent of a chapter's words keeps its readings.

**What was measured.** All 12,808 corrections written into the books so far were placed again with the
new rule, from the text as it stood before each.

| | Corrections |
|---|---|
| The same as before | 12,644 |
| Placed over more of the sentence, which reads right | 50 |
| Held back: would double words, start a sentence inside another, or leave dots | 67 |
| Held back: a note to the editor, not a text | 34 |
| Held back already | 13 |

Of the 67, a handful would have been harmless (the name "Das Dores", a pause the correction meant to
add). They cost an editor's look or one paragraph from the adapter, and a broken sentence costs a
reader's trust, so the rule stays on the strict side.

**The rule** (`misfits`, `usable_suggestion`, `replacement_span` in `fidelity_audit.py`):

- A correction that starts with the words the sentence starts with replaces them too, even when the
  quote left out only one or two ("But", "She had").
- It is not written in when it repeats the word beside it (one word where only a space or a dash
  stands between, two within a sentence, three across a stop), unless the text repeated it before.
- It is not written in when it starts or ends with dots the quote did not have, or starts a new
  sentence in the middle of another.
- A correction that holds a note to the editor, such as "(or: a pauper)" or a paragraph's number, is
  advice.

The finding stays open in all these cases, and `produce` gives the paragraph to the adapter (below).
Translation reviews go through the same code.

## Minor findings are put right too (24 December 2026)

**What was wrong.** A correction that could not be written in went to the adapter only when the
finding was serious. An agreed minor one stayed open "for an editor", and nobody edits by hand, so in
practice it was dropped. On 24 December 187 of them were open in 72 editions, 156 of those in
published ones: 57 with a correction that did not fit, the others with no wording or with words that
could not be found as one piece. Another 1,231 held-back corrections were one auditor's word alone;
those are not applied, whether they fit or not.

**The owner's decision:** a correction both auditors agree on is fixed and applied, whatever its size.

**The rule** (`production._settle`, `adaptation_wording.repair_chapter`):

- The adapter is given the paragraph of every agreed serious or minor finding that could not be
  written in, with the finding and the auditor's own wording or advice (`evidence.suggested_correction`,
  `evidence.advice`). A finding marked uncertain is not sent.
- A lost dialect comes back as a touch of it, a greeting or a word the reader can guess. In a trial on
  *Buddenbrooks* B2 the adapter otherwise put whole speeches back into Low German, which both auditors
  liked and no B2 reader could read.
- A paragraph is rewritten once for its minor findings (`polished`) and once for its serious ones
  (`repaired`). They are counted apart so that a rewrite for a detail that went wrong can still be put
  right.
- Minor findings alone do not start the last of the `SETTLE_ROUNDS` (5): what a round changes is read
  again, and a serious finding from that reading must still have a round to be corrected in.
- A rewrite is refused for its length (`SPOT_FIX_LENGTH`, 0.6 to 1.8) only when it strays from both
  the original paragraph's and the paragraph's own. Measured against the original alone, a one-line
  paragraph with an explained word was refused every time.

Translations are unchanged: their editors report only serious findings.

**The finished editions.** The same was done once for the adaptations that were already made, without
running a production again. 212 agreed findings (195 minor, 17 serious) stood open in finished levels.
The adapter rewrote 196 paragraphs in 70 editions, and both auditors read each new paragraph beside the
original, with its neighbours, before it replaced the old one; what they still objected to was
rewritten again, up to four times. Ten more got the correction as it was given. The 39 places where an
earlier correction had left a doubled word, a stray full stop or a note to the editor in the text were
mended by hand in the same pass, without a model. In all 245 paragraphs in 85 editions of 71 books
changed. They were written in with `text_cleanup.clean`, which moves the sentence spans and links with
the words, so no judgement, level or translation was made again. *Gulliver's Travels* B2, which is not
published, keeps its five agreed findings for now.

## Reading levels for translated editions (24 December 2026)

A public machine translation gets its own CEFR assessment. A production waits
for the two fidelity editors and all their corrections before requesting it.
Every translation goes through a production, whoever ordered it (next section
but one), so none is judged before its corrections are in.
Publication of a new order waits for the level, title page and sentence split.
A change to the original's level leaves the translation alone. A text edit
invalidates the translated assessment. An editor's explicit book level stands.

`translations/translation_cefr.py` sends every body chapter to both
`DIFFICULTY_JUDGES` with low effort by default. The judges see numbered
passages in the target language and the reading-demand rubric. They return a
level and short evidence. Each call covers up to twelve passages or 92,000
bytes of text. A longer chapter splits into balanced passages. The 75th
percentile of a judge's passage ratings gives that judge's chapter rating.
The higher chapter rating wins, and the 75th percentile across body chapters
gives the book level. Chapter descriptions still come from metadata translation.

The existing model gateway coalesces outstanding requests and caches answers
by provider, model, effort, prompt, schema and exact input. The edition job
keeps its chapter mapping and checks the translated text again under lock.
Only a complete pair of readings can change the book and chapter levels.
When a published book changes level, Studio requests publication through the
usual gates. Rating a book alone does not sign it off.

The job uses the chapter analysis stage with processor version
`translation-cefr-v1`. `translation_cefr.queue(edition_id)` resumes a failed
job using saved calls. To queue a collection, pass `dispatch=False` for each
edition, then call `translation_cefr.dispatch_due()` once. The factory tick
recovers interrupted deliveries. Bulk work runs on three books at a time.

## Every translation is checked, and publishing asks for it (24 December 2026)

**What was wrong.** A translation marked itself `ready` when its text was written, and publishing asked
a translation for nothing else. The editors' findings were a list on the edition's page. 117 serious
ones they agreed on stood in 12 published translations
([postmortem](POSTMORTEM_TRANSLATIONS.md)).

**The owner's decision:** a fix applies everywhere, nothing waits for a person, and a book with a serious
mistake is not published.

**The rule.**

- A written translation is in `review`. Only a sign-off makes it `ready`.
- `continue_after_translation`, which every way of writing one ends in, gives it to a production
  (`production.check_translation`) that reads, corrects, judges the level and signs off. A production
  that wrote it already has it.
- `translation_gate.translation_blocker` refuses publication and sign-off while both editors have not read
  it since it was last written, or while a serious finding both stand behind (`fidelity_material`) is
  open. A finding one editor raised and the other refused holds nothing. A light reading copy is held
  for findings only, since it does not always bring the record of its reading.
- The factory's timer runs `production.check_translations`: published ones first, `CHECKS_AT_ONCE` (3)
  at the same time. A check that a used-up plan or a dead worker stopped is made again after
  `CHECK_RETRY` (1 day); one held for the book itself is not, until somebody reads the text again.
- Only the Studio that keeps the library does this: `FACTORY_ENABLED` on and `FACTORY_LIVE_FROM` empty.
  The laptop's timer runs the same command over old copies of the same translations and would pay for
  every reading twice.
- The original is only read, so its light copy will do (88 of the 118 originals are light, and 9 of the
  12 published translations with mistakes were made from one). Remaking the sentence links
  (`ALIGN`, `sentence_adjudication`) leaves a light copy alone too. Making a level or a new translation
  needed the full original that day; it does not any more ("A level or a translation is made from a
  reading copy").
- A corrected translation that readers have already is published again by itself.
- A translation both editors have read is not read again as a whole to put its findings right. Those are
  written in as they stand, and only the chapters with a paragraph rewritten for one go back to the
  editors (`production._review`). The answers of most earlier readings are in the laptop's ledger, so
  without this production would have paid for the full reading of about ten books again, *Os Maias* with
  its 241,605 words for one finding.
- Those chapters are read again even where the rewrite found nothing to change. In *Great Expectations*
  in German the four paragraphs had been put right earlier, and their findings stayed open because
  nobody had read them since.
- A reading of some chapters leaves the findings of the others open (`_keep_findings`). It used to
  supersede every open finding of the edition.

**On what is published.** Of 338 published translations 326 pass as they stand. 7 were never read (3 full
editions, 4 light copies) and 12 had serious findings open. The timer takes the full ones; the light
copies were corrected with `text_cleanup.clean`.

## Workers grow with the queue (24 December 2026)

Production ran every book job on one process. While it read one long translation for an hour, every other
book waited, for steps of a second too. The owner's decision: more workers when there is load, for
every flow.

- `plans` (book jobs on the plans) grows to 4 processes, `asks` (single questions: entry writers, book
  examples) from 4 to 8, the general `worker` (publishing, sentences, word counts) to 2. Each shrinks to
  one when idle. The numbers live in the infra repository, `ansible/vars/apps/studio/vars.yaml`
  (`plan_places`, `ask_places`, `worker_places`), with what they were measured from.
- The timer checks 3 translations at a time (`CHECKS_AT_ONCE`, was 2), so one place of `plans` is left for
  short steps and other books.
- Every job still makes one model call at a time (`CODEX_WORKERS` and the like stay 1).
- The limit is the host's memory, then its 4 cores. The plans' weekly allowance is the same: more
  places use it sooner, and a job whose plan is used up waits and goes on by itself.

### On its own server: 12 book jobs and 24 questions at once (24 December 2026, evening)

The numbers above were the first server's, shared with the backend, the dictionary service and
the rest; 16 question workers took it down that afternoon. The studio moved to andromeda the
same day, and the owner asked for the limits to go up so that queues drain fast: Os Maias's
B2 text had waited 50 minutes behind 68 other book jobs for one of 4 places.

- `plan_places` 4 to 12, `ask_places` 8 to 24; `worker_places` stays 2 (its queue was empty,
  and each process holds 1.9 GB of language models).
- Measured on andromeda with 8 questions and 4 book jobs in flight and 160 jobs waiting: load
  3 to 3.6 on its four cores, 12 GB free, 0.14 GB a question and 0.17 GB a book job. The new
  numbers come to about 14 GB in use on an ordinary day.
- If the load stands above 8 or swap fills, lower `ask_places` first (RUNBOOK, "Speed").


### The first server lends 16 question workers (24 December 2026, night)

The owner: the first server "is a reserved capacity", "let's try 16 workers on old one". At
the new limits andromeda's four cores were full (load 15 to 45 with nothing idle), and the
first server, with the studio gone and the dictionary's database fixed that evening, used
about one of its four.

- A container on the first server (`almonium_studio_asks_reserve_prod`) takes the `asks`
  queue through an SSH tunnel to andromeda and writes its answers to andromeda's database.
  The number is `studio.shared.reserve.ask_places` in `almonium-infra` (16; 0 removes it).
  One database and one queue: nothing is synced, nothing is picked up by a timer.
- Single questions only, of any kind: a dictionary writer's word, a book sentence's meaning.
  Book jobs (`plans`) stay on andromeda: they run for hours, and only there does a release
  let the earlier worker finish.
- The plans are signed in again on the first server by the owner. The sign-ins copied there
  at the move are the same sessions as andromeda's and were never used: the first host to
  renew a shared session signs the other out. Same accounts, so more processors and no more
  allowance.
- It starts nothing and publishes nothing: `FACTORY_ENABLED`, `BOOK_EXAMPLES_AUTO` and
  `BOOK_SUMMARIES_AUTO` are off in it whatever production has.
- Every release brings it to the release's image after the studio itself; "Prod Pipeline"
  run by hand with `reserve_only` and production's digest touches it alone.

### The first server is given work first, and takes book jobs too (25 December 2026)

The owner asked why the reserve was not taking the load off andromeda, and who balances it.
Nobody did: the queue hands a job to whichever worker has a free place, andromeda had 24 of
the 40 question places, so it kept three questions in five and stood at a load of 7 to 19
while the first server stood at 1. The owner: "yes, do both, book jobs on old server too,
increase reserve capacity to 20".

- **The reserve first.** A worker started with `QUEUE_CONSUMER_PRIORITY` (settings; the
  reserve's are started with 10, `studio.shared.reserve.consumer_priority` in
  `almonium-infra`) tells the queue so for each of its queues (`config/celery.py`,
  `prefer_this_worker`; RabbitMQ's consumer priority). The queue then gives a job to that
  worker while it has a free place and to the others only when it is full. 0, the default
  everywhere else, is the even sharing of before. Tried on a scratch queue with two workers
  of three places: twelve jobs sent one after another all went to the worker with the
  number; of a burst of twelve three-second jobs it took six and the other six.
- **Book jobs.** The first server runs a `plans` worker too
  (`almonium_studio_plans_reserve_prod_r<time>`, `studio.shared.reserve.plan_places`: 6,
  which is this session's choice, half of andromeda's 12, and not a number the owner gave).
  As on andromeda, each release starts its own and the earlier one finishes the job it has.
  It keeps production's switches: `book_summaries.generate` does nothing where
  `BOOK_SUMMARIES_AUTO` is off, and a book job must do the same wherever it runs. The passes
  those switches start are the planner's, which runs on andromeda alone.
- **The one job that needs andromeda's disk.** Of the jobs on `plans`, only
  `detect_edition_metadata` opens a file there (a reader's upload, to see whether it carries
  a cover; without the file it would say "no cover"). `NEEDS_THE_STUDIO_DISK` in settings
  names it, and `LOCAL_PLAN_QUEUE` (production: `asks-live`, which only andromeda takes)
  is where it goes. Unset, as on the laptop, it goes with the other plan jobs. A new plan
  job that reads `MEDIA_ROOT` has to be added to that set.
- **Places.** 20 questions and 6 book jobs at once on the first server (16 and none before);
  andromeda keeps 24 and 12 and now gets what the first server has no place for.
- **What it costs when the tunnel drops.** The jobs in hand on the first server fail: their
  calls are marked cut off and asked again, and a production started too many times is held
  until `requeue_held`. A question is seconds, a book job can be an hour of a plan. The
  owner was told and took the risk.
- If the first server's load stands above 6 or the site slows, lower
  `reserve.plan_places` first (RUNBOOK, "Speed").
- **Places moved, not added (the same night).** With the first server at work andromeda was
  still full: load 17 to 22, swap 4,030 of 4,095 MB used, two book-job workers at 3.5 and
  2.1 GB. More places anywhere drain the queue faster and leave andromeda as loaded. The
  owner agreed to move them (`almonium-infra` a9f723e): andromeda `plan_places` 12 to 8 and
  `ask_places` 24 to 16; the first server `reserve.plan_places` 6 to 10 (its worker held
  2.06 GB with six at work, 0.34 GB a place, so `plans_memory_limit` went to 5g). Together
  18 book jobs and 36 questions at once, as many as before, with a third less on andromeda.

### What follows a change of text runs on the lending servers too (26 December 2026)

The owner asked why, with andromeda at a load of 20, more jobs did not go to the third
server. The model calls already did: andromeda's own book-job worker used a hundredth of a
processor. What filled it ran nowhere else: the database, and the jobs that follow every
change of an edition's text. The owner: "any load sharing is good".

- **Which jobs.** `TEXT_TASKS` in settings: `split_edition_sentences`,
  `analyze_edition_lexicon`, `analyze_edition_source_quality`,
  `refresh_edition_after_revision` and `enrich_adapted_book`. They read and write the
  database, reach the backend over the network, and open no file; the
  language models are in the image. In three hours of that night the word count alone ran
  202 times over 142 levels, 14,388 seconds of a processor.
- **Where they go.** To `TEXT_QUEUE` where one is named (production: `text`); unset, as on
  the laptop and on staging, to the ordinary queue as before. The lending servers each run
  `almonium_studio_text_reserve_prod` (`studio.shared.reserve.text_places`: 3, the number of
  andromeda's `worker_places`; this session's choice), given a job first like their other
  workers; andromeda's `worker` takes `celery` and `text`, so nothing waits when they are
  full or away.
- **What stays on andromeda.** Publishing, imports and every job that opens a file under
  `MEDIA_ROOT`: they are on the ordinary queue, which only andromeda takes. A job a reader
  waits for is sent to `LIVE_QUEUE` by name and is not moved by this.

## A translation's paragraph is read once (24 December 2026)

The owner asked why reviewing a translation costs 3.34 times what writing it does. Most of that
is price and stays. The translation is written by the cheap model (list price USD 2 in and 10
out a million tokens). Each of the two editors reads the original and the translation, twice the
text, and costs more a token (USD 8 and 40, USD 4 and 20). For one chapter that is about two
and a half times the translation before anything else. A dearer translator would cost more
than the whole review and would still need it.

What it buys, in the laptop's ledger of 25 November to 3 December (274 reviewed translations,
USD 187 at plan prices): 4,912 corrections both editors stand behind, about 18 a book, four in
five of them a changed or lost meaning. Only 735 were raised by both on their own. The GPT
editor raised 3,989 of them and Opus 1,658, so neither reading is spare: without Opus's
reading 19% of the corrections go, without GPT's 66%.

One part was waste. When a chapter changed after its reading, both editors were sent the whole
chapter again. Of the GPT editor's 10,330 readings 2,755 were of a chapter it had read before,
USD 36.83 of its USD 121.00. In half of those readings 4% of the chapter's text or less had
changed, in nine of ten 14% or less, and of all the text sent again 5.3% was new.

**The rule** (`translations/translation_review.py`):

- A paragraph is its place, the original and the translation (`_pair_key`). Both editors have
  read it when a finished reading of each carried it as it stands now (`read_by_both`). A
  reading counts for the editor, effort and prompt version that made it, as a window's cached
  answer does; until 25 December 2026 it counted for the model's name too (see "An editor's
  reading of a translation stands when its model moves to the next version").
- A chapter with no such paragraphs is sent whole, as before. Otherwise the editors are sent the
  paragraphs not yet read by both, with one line saying the rest is not shown
  (`CHANGED_ONLY_NOTE`), so a gap is not taken for a passage left out. The line is in the
  request, not in the prompt: `PROMPT_VERSION` and `TRANSLATION_REVIEW_VERSION` did not move and
  no finished reading is asked again.
- The reading is kept under the whole chapter's key, so the same text finds it again and pays
  nothing. Its ledger row says how many paragraphs it left out (`request_payload.read_before`),
  and the review says how much it read (`summary.review.paragraphs`).
- What the editors found in a paragraph that was not sent is still their word on it. Those
  findings, open and dismissed, are filed under the new review (`_keep_findings`,
  `summary.review.kept_findings`) instead of being superseded. A paragraph that changed is
  always sent, and its older findings are superseded as before.

**What changes for a book.** A paragraph with a serious finding both editors stand behind that
the rewrite left as it was (the same words came back, the length strayed, it is a heading) is
not read again. Its finding stays and holds the translation. Before, the chapter was read again
and the finding stood only if the editors happened to raise it a second time.

**Not covered.**

- A changed paragraph is read without its neighbours. A fault that shows only across two
  paragraphs (who "she" is, du or Sie) is the first reading's to find.
- The clean-up (`text_cleanup`) carries a review over its own changes without a reading. The
  paragraphs it changed count as unread, and are sent the next time their chapter changes.
- Another model in an editor's seat, or a new prompt version, has read nothing: both editors
  read whole chapters then.
- A level's fidelity audit (`FIDELITY_AUDITORS`) was as it was until later the same day; see
  "The part that failed is asked again, not the whole", below. A level's chapters still go
  back to the judges whole: a judge needs the whole chapter to say its level.

Expected, not yet measured on production: about a quarter less for a reviewed translation,
since the two calls for a changed chapter remain and carry a twentieth of the text.

## Prose read as verse, and a book recut where it stands (24 December 2026)

Os Maias B2 failed with "Protected block changed: c1.vs21". The block was no verse. Gutenberg's
file of the novel (40409) has no paragraph element: two `<br>` part its paragraphs, and inside a
paragraph every line of the 1888 print is a line of the file, with nothing but the newline
between them. The import of 5 November read a newline as the end of a line, found the lines
short and called 4,572 paragraphs stanzas: 86% of the book's words. An empty
`<span class="x-ebookmaker-pageno">` on a line of its own between two lines left a blank line
behind and cut 667 paragraphs in two. The songs the characters sing, which do end their lines
with `<br>`, came in as paragraphs of one line each, because the `<br>` and the newline after
it made a blank line too. Three translations were written, reviewed and linked from that text
before a level was tried; a level may not rewrite verse, so none could be written.

**How loose text is read now** (`ingest/common.py::loose_paragraphs`).

- Where a container ends any of its lines with `<br>`, also inside a `<span>` or `<i>`, that is
  how it ends all of them: a newline in its text is only how the file was typed. A container
  with no `<br>` is read as before, a line to a newline, as a book born as plain text needs.
- A paragraph ends at two line breaks in a row or at a blank line in the text, as before.
- A page number between two lines ends neither a line nor a paragraph, whether it is a tag
  (`is_page_mark`) or a bracketed number on a line of its own. A maker's own class name counts
  when it ends in one of ours: `x-ebookmaker-pageno`, `wst-tpl-pagenum`
  (`PAGE_MARKERS`, `ingest/page_markers.py`).
- `VERSE_LINE_CHARS = 60` is unchanged: two lines or more, short on the median, are a stanza.

Read both ways on production's stored files, in memory, with the rules as released (all 110
EPUB originals, 24 December): 102 read exactly as before. Os Maias reads as 5,691 paragraphs
and 57 pieces of verse (4,581 "stanzas" before). The other seven differ only in matter around
the book or a line or two: a title page (Der Untertan, Der Prozess), a contents list (Contes
du jour et de la nuit, Through the Looking-Glass), a publisher's list (Peter Schlemihl), a
visiting card of three lines that is now one block (The Age of Innocence), and a quoted poem
whose lines the file had wrapped, with two single quoted lines beside it (Boule de Suif:
seven blocks). Nothing stored changes by this; it is how the files would read if read again.
An earlier count here said 103 and six: it was taken before the last change to the reading of
a line break inside a `<span>`, and Peter Schlemihl was not in it.

**A novel that still comes out as verse is refused** (`sources/source_shape.py`). Another
file can end every printed line with `<br>`, and then lines are what its markup says. The
shape of the whole tells: `unreadable` says so when at least `VERSE_PROSE_WORD_SHARE = 0.30`
of the body's words stand in verse, there are `VERSE_PROSE_MIN_LINES = 200` lines or more,
fewer than `VERSE_LINE_END_SHARE = 0.50` of them end on punctuation and more than
`VERSE_LOWER_START_SHARE = 0.50` start in lower case. Measured on the library's originals
with any verse to speak of:

| original | words in verse | lines ending on punctuation | lines starting in lower case |
|---|---|---|---|
| Os Maias | 86% | 33% | 74% |
| The Jungle Book | 5% | 84% | 8% |
| Alice's Adventures in Wonderland | 5% | 71% | 0% |
| Through the Looking-Glass | 3% | 84% | 1% |

Both shares must fail: a poem of run-on lines keeps its capitals, and one set in lower case
keeps its line ends. A download refuses such a file as it refuses one whose paragraphs are
lines of print, and takes the next library's text (`sources.tasks._unreadable`). A file that was
handed in is stored, and the review item `source_unreadable` (`UNREADABLE_WARNING`) holds the
book in review until someone has looked; it is written for both shapes.

**A stored book is recut where it stands** (`sources/paragraph_mend.py`,
`manage.py mend_paragraphs`). Importing Os Maias again would have thrown away 159 translation
calls, 564 review calls, 228 chapter readings and 535 sentence adjudications. The mend reads
the stored file again with today's rules, in memory, and holds the stored blocks against it by
their words alone (letters and digits, so earlier clean-ups do not matter). Where the two
differ only in how the words are cut, the stored text follows the file, in the original and in
every edition made from it, through `text_cleanup.clean`:

- a paragraph stored as a stanza is a paragraph and its lines are joined (`Cleaning.kinds`,
  and an edit per line end);
- the pieces of a cut paragraph are one paragraph again, and the lines of a song one stanza
  (`Cleaning.joins`): the first block takes the words, sentences and findings of the others,
  which go. A translated piece that begins with its comma stands against the piece before it.

No word changes and no model is asked. Readings, reviews, audits, findings and the sentence
links of every block that was only retyped or had its lines joined are filed under the new
text, as for any clean-up. Not carried are the sentence links of a joined paragraph, which
were made for its pieces: the local sentence job makes them again once the mend is committed
(`parallel_status.refresh_sentence_alignment`), at no cost. The adjudicator that follows it is
not free. It knows a stretch by its words as they stand, line ends included
(`sentence_adjudication.Region.identity`), so a paragraph whose lines were joined is new text
to it and its stretches are asked again; the answers it had are not carried. The mend refuses
a file that no longer holds
`MATERIAL_CHANGE_SHARE = 0.02` of the stored blocks, a book with a level in it (a level kept
"verse" word for word and rewrote paragraphs, so one written while the two were mixed up must
be written again), and any change after which an edition would stand otherwise than before.
What the file reads otherwise in any other way is reported and left.

Not done by the mend: the chapters stay as they were cut. Os Maias has 51 because a long
document is cut by size at about 20,000 characters, which is the rule and no fault; a recut
is `recut_source`'s work and loses the chapters' readings. At the seam of a joined paragraph
the two halves of a sentence stay two sentence spans.

**A translation's level is carried too** (`text_cleanup._carry_translation_level`). The two
paid readings of a translated edition's level (`translation-cefr-v1`, same day) are filed
under the whitespace-joined text of its body chapters. A clean-up that changed that text
left the reading filed under the old one, to be paid for again when the level was next
asked for. Where the same chapters stand after the clean-up, the reading and its run are
filed under the cleaned text.

Planned on production's text before release (read-only): of the 6,478 stored blocks of Os
Maias, 1,566 stand as they are, 3,957 stanzas become paragraphs, 4,802 blocks have their lines
joined, and 688 paragraphs and stanzas are put together from 1,433 pieces (660 paragraphs, 28
songs; six of them reach over a chapter boundary). Nothing stored is missing from the file,
and the 57 blocks the file has more are the front and back matter cut on 22 and 23 December.

Done on production on 24 December (02:09 UTC, 4 minutes 38 seconds, after a preview with the
same numbers). Each of the four editions with text went from 6,478 blocks with words to 5,733:
5,682 paragraphs and 28 stanzas where 1,883 and 4,572 stood. The letters and digits of every
edition, in reading order, are the same before and after; the German has one word fewer by
count, a comma that now stands against its word. The chapters (51), the statuses (original,
German and French published, English in review) and the open findings (37, 12 and 25) are as
they were. 13,236 sentence links were filed under the new text, four vocabulary counts and
three publications followed by themselves, and the sentence job made the links of the three
pairs again in ten minutes.

| pair with the original | stretches | answers found | asked again | calls |
|---|---|---|---|---|
| German | 1,967 | 747 | 1,100 | 102 |
| English | 1,797 | 722 | 934 | 90 |
| French | 1,470 | 661 | 738 | 67 |

That is what the mend cost: 259 calls of `SENTENCE_ADJUDICATION_MODEL` on the plan, 979,000
tokens in and 191,000 out, for 2,772 stretches most of which had an answer under the text
with its line ends. A carry of those answers is not built. Of 110 stored originals only Os
Maias has its story read otherwise today, and a new book of this shape is stopped at import, before a
translation or a link exists. Whoever mends a second book that has adjudicated links should
build the carry first.

No level reading was there to carry: the bulk run of `translation-cefr-v1` was paused before
it reached the three translations, and queued them again on the mended text. The B2 of Os
Maias has not been written again.

## Why whole translations were refused (24 December 2026)

The owner asked whether the failed translations of November were quota trouble. They were
not. The laptop's ledger holds every translation made before the library moved: 362 finished
and 77 refused.

The first version of this section, written the same morning, took the ledger's dollars at
their word: $47.82 for the refused translations, "a third of the translation money". That was
wrong by a factor of four. The ledger had counted the same chapters again every time a
translation was started again (next section), and the refused ones were started again most.
Both figures are below; "counted once" is each stored chapter's tokens once.

| Why the translation was refused | Refusals | In the ledger | Counted once |
|---|---|---|---|
| A provider outage (HTTP 502, 24 October and 18 November) | 42 | $1.49 | $0.72 |
| A paragraph came back as the source has it ("copied in the source language") | 17 | $28.71 | $5.19 |
| A paragraph or page read as the wrong language | 14 | $17.21 | $6.47 |
| The paragraphs returned were not the chapter's | 4 | $0.40 | $0.05 |
| All | 77 | $47.81 | $12.43 |

$4.47 of the language row is four Ukrainian translations of October whose chapters are no
longer stored, so it could not be counted again and stands as the ledger has it.

The outage is the only part that was a provider's trouble. The rest is one rule: one unusable
chapter refuses the whole book (`ai_translation.py`, "A partially translated book is not a
book"), and the chapters that refused books were mostly not the story. Buddenbrooks was
refused in English, French and Spanish on the last paragraph of a transcriber's list of
spellings ("Breite Straße/Breitestraße Comp./Komp. ..."), which can only come back unchanged:
the ledger says $18.40, and about $3.00 was paid, a whole pass over the book twice in each
language. Bahnwärter Thiel was refused on its publisher's advertisements, Ein Landarzt on its
title page, The Golem on its contents list. Voyage au centre de la Terre, Le Rouge et le Noir
and Quincas Borba were refused on quotations in a third language.

What has changed since. Quotations in another language and the pages around the story stopped
being refused on 2 December (`_validate_chapter`, `reads_as`). The clean-up of 22 and 23
December removed those pages from production: Buddenbrooks ends at its last chapter, The Golem
begins at "Schlaf". The stored answers of the refused attempts, checked again on the laptop
without asking a model: of twelve attempts refused only as copied, six pass today's rule as
they stand and the other six, all Buddenbrooks, fail only on the list production no longer
has.

One fault in the checks was left, and is mended today. The language check read a correct
Spanish paragraph as Portuguese at 1.000 for the names in it ("Doctor, aquí está mi amigo
Christiano de Almeida e Palha", Quincas Borba, chapter 54; one paragraph of Os Maias likewise)
and refused each whole finished book. A lone paragraph read as the source language is now
refused only when a second detector, choosing between the two languages alone, also reads it
as the source (`output_language._is_rather`, `_pair_identifier`). Measured on the laptop's
text:

- the stored Spanish answers of both books pass in full, 201 and 52 chapters; of 937 and
  3,183 long paragraphs the first detector took one each for Portuguese;
- 5,215 untranslated paragraphs of 26 language pairs, offered as if they were the
  translation, are all still refused, Portuguese offered as Spanish included (165 of 165).

Norwegian has no second detector under that code and keeps the old rule.

What asking again costs. A refused chapter is asked once more by itself, and again at each
later start, with the same request. That is one or two cents a start, and it does not help
where the check's verdict cannot change. It is left as it is: a third try sometimes does
bring a whole chapter, and a book held for a person costs more attention than the cents. What
was missing is the reason. The hold said "'translation en' was started 2 times and did not
finish"; it now ends with the chapters the checks refused and why
(`production._refused_chapters`).

What was really paid twice. A refused attempt keeps its good chapters for the next attempt of
the same run (`run_translation_inline`), and the run is named by the source's text, the model
and the prompt. An attempt after the source was touched started from nothing: on 24 to 26
November six refused books were translated whole a second time, about $2 counted once. Since
the same day a chapter is found by what was asked of it, whichever run asked ("A paid chapter
is found by what was asked", below).

Six translations stand refused on production: Buddenbrooks in English, French and Spanish,
The Golem in English, Quincas Borba and Os Maias in Spanish. Nothing found here would refuse
them again. Every chapter of all six is stored in the laptop's ledger and belongs to a
paragraph production still has under the same id: all 3,466 of Buddenbrooks and all 2,971 of
The Golem (1,460 and 782 of them respelled since, the same paragraphs), all 2,024 of Quincas
Borba, 5,045 of 5,733 of Os Maias, whose other 688 were recut on 24 December. No tool writes
a translation from them yet. They are not started again by this change: no translation has
been made since 30 November, and starting one is the owner's decision.

## A translation started again was counted again (24 December 2026)

`run_translation_inline` keeps the chapters an earlier attempt got back, so that they are not
asked for twice, and meant to add their tokens to the run once. It asked whether the run had
failed, to know whether those tokens were already counted. By then `_prepare_translation_run`
had marked the run queued, so the answer was always no, and every start added the tokens of
every kept chapter again. Nothing was asked and nothing was paid; the ledger said it was.

How it shows: a run's tokens are a whole multiple of its stored chapters' tokens. The first
run of Buddenbrooks in English has 4,026,778 input tokens, exactly twice its 98 chapters'
2,013,389. The second has eleven times its chapters'. Of the refused runs that still hold
their chapters the ledger says $46.36 and the chapters say $8.25. Finished translations lost
their chapters when they finished, so theirs is an estimate from tokens per translated word:
19 of the 325 written on the Codex plan since 1 November carry more than 1.6 times the median,
$28.62 in the ledger and about $4.22 at one count, so those 325 cost about $57 where the
ledger says $81.26.

What follows from it:

- The ledger's November figure for translations was too high by about $60, and with it every
  sum built on it: the Codex line of the spending page, a book's cost, and the provider's
  monthly cap, which a book is held against. The rows were put right the same day (below).
- Where the review of a translation was measured against the ledger's translation figures
  ("3.34 times the translation"), the translation side was overstated, so the true ratio is
  higher, not lower.
- The spend guard did not see it and could not: it compares requests, and no request was made.

The mend: the chapters kept by an attempt that reached its end are stored without their
tokens from then on (`_complete_translation_batch_locked`), so a kept chapter carries tokens
only until they are added, and the next attempt needs to ask nothing about the run's state.
`test_a_translation_started_again_asks_only_for_the_chapters_it_does_not_have` counts the
ledger's tokens across two restarts. Offline alignment keeps answers the same way and counts
them only when the run succeeds; it has no such fault.

The old rows, put right on the laptop, where they are (production's translations came over
without tokens or cost and had nothing to correct). The owner asked for it. Each corrected
row keeps what it said before under `response_payload["recounted"]`, with how often it had
been counted and how that was found, so the correction can be read and undone.

| Rows | How | Before | After |
|---|---|---|---|
| 30 refused runs that still held their chapters | from the chapters | $43.32 | $9.85 |
| 22 finished runs | estimate | $29.77 | $4.69 |
| All 52 | | $73.09 | $14.54 |

- A refused run held, counted N times, its kept chapters and N attempts' asks of the refused
  ones. N is the run's tokens over its stored chapters' tokens, rounded (2, 8, 10, 11: whole
  numbers in all but a few); the run now holds the kept chapters once and every ask of the
  refused ones. The cost falls in the same proportion at the run's own prices. The chapters
  of these runs are stored without their tokens now, as a run that ends today leaves them.
- A finished run has no chapters left to count. It was taken as counted N times where it had
  been started again more than five minutes after it began, went through direct calls and not
  the Batch service (whose retry was a real second payment), and carries more than 1.5 times
  the median output tokens per translated word of its model and language; N is that ratio,
  rounded, and tokens and cost are divided by it. Voyage au centre de la Terre in English had
  fourteen times the median: it was refused from 24 November and passed on 2 December, when
  the rule changed.
- Left as they were: one run that stopped part way with $3.03 on it (The Three-Cornered Hat in
  English, no longer in the library), whose tokens do not fit the pattern; two Ukrainian
  translations of 5 October, begun before chapters were kept across restarts, when a restart
  was paid for; and the seven of October whose chapters are gone ($4.49).

The ledger's translation rows now stand at $73.53 finished, $14.34 refused and $3.03 stopped,
where they said $98.61, $47.82 and $3.03.

## A paid chapter is found by what was asked (24 December 2026)

A translation run is named by the whole source, the model and the prompt, and it kept its
chapters only for another attempt of the same run. Touch the source anywhere (a page cleaned
out, one paragraph mended, a chapter renumbered) and the next attempt was a new run that had
nothing, so every chapter was asked for again. That is what happened to six refused books in
November, and it is what a restart of the six translations refused on production would do.

Each chapter now carries a fingerprint of its own request in the run's manifest
(`_chapter_request`, the manifest's `request`): the prompt's version (and until 25 December
2026 the model; see "A translated chapter stands when another model carries the translation
on"), the system
prompt with all that is written into it (the work, the register, the two languages, the
writer's note), and the chapter's paragraphs as they stand. The chapter's number and title
are not part of it. A run that starts looks for the chapters it still needs among the earlier
runs of the same translation that did not finish (`_paid_before`), takes the ones with the
same fingerprint, and checks each as it checks any answer before using it.

The tokens follow the answer once. A run that reached its end has counted its chapters, and
they are taken without tokens. A run that stopped part way never counted anything, so its
chapters bring their tokens to the run that uses them and are left without them where they
were. A run another worker is writing at that moment (touched within `DIRECT_RUN_STALL`) is
left alone.

What it does not do. A paragraph whose text changed is a new request, and so is another
prompt: the German respelling changed 1,460 paragraphs of Buddenbrooks and 782 of The
Golem, the recut of Os Maias most of its paragraphs, and their chapters would be asked for
again. The runs of November carry no fingerprint, so their chapters are not found this way
either. The next section is the tool that brings them over.

## Chapters written in another Studio are carried by paragraph (24 December 2026)

Six translations stood failed on production: Buddenbrooks into English, French and Spanish,
The Golem into English, Quincas Borba and Os Maias into Spanish. Every chapter of each was
written in November on the laptop (gpt-6.1-sol on the Codex plan) and is in the laptop's
ledger; production's ledger never had them. Since then production's text moved on: 20
paragraphs of publisher's and transcriber's matter left Buddenbrooks, 55 The Golem, 7
Quincas Borba; the German was respelled; and Os Maias was recut from 6,538 blocks to 5,733
(`paragraph_mend`). A restart would have paid for 558 chapters a second time.

`translations/carried_translation.py`, command `carry_translation`:

- `stored(edition)` (`carry_translation FILE --read SLUG ...`, on the Studio whose ledger has
  the answers) writes every answered paragraph beside the text it was written from. Only runs
  made since the source last changed there are read.
- `carry(edition, answers, tier=, apply=)` (`carry_translation FILE`, where the library is)
  holds them against the book as it stands. A chapter whose every paragraph has its answer,
  and whose answer passes the checks every answer passes (`_validate_chapter`), is filed as a
  chapter of a run that did not finish, with today's fingerprint, so the translation finds it
  when it starts (`_paid_before`). The run is marked `imported_answer` and carries no tokens:
  the bill is in the ledger that asked. `--apply` files, `--start` files and queues the
  translation; without either it only reports.

When a paragraph has its answer:

| How | Rule | Buddenbrooks | The Golem | Quincas Borba | Os Maias |
|---|---|---|---|---|---|
| same | the text is the text the answer was written from | 2,006 | 2,189 | 2,024 | 1,566 |
| set otherwise | the same letters and digits (`paragraph_mend._key`): line ends, quotation marks, ß for ss | 1,422 | 778 | 0 | 3,479 |
| respelled | at most `RESPELLED_LETTERS` = 2 letters differ (1 under 50 letters, none under `LETTERS_FOR_ONE` = 25, one in `RESPELLED_SHARE` = 100 of a long paragraph) | 38 | 4 | 0 | 0 |
| joined | the words of several stored pieces that are one paragraph today | 0 | 0 | 0 | 688 |
| asked again | anything else, with its whole chapter | 0 | 0 | 0 | 0 |

The 42 respelled paragraphs were read one by one: "Thür" to "Tür", "giebt" to "gibt",
"Aermel" to "Ärmel", one or two letters each. The answers of joined pieces are put together
as `text_cleanup._joined` puts together a translation that exists: the lines of a paragraph
become one line, its pieces stand a space apart (none before a comma), and the lines of a
stanza stay lines. So Os Maias in Spanish comes out as its French, English and German did
when the book was recut.

Why this is safe to publish from: the answers are not trusted because they were paid for.
Each chapter passes the same structural, copied-text and language checks as a fresh answer,
and then both editors read the whole translation against today's text, as they read every
translation, and their agreed findings are written in before it is published.

What it does not do. It does not match a paragraph whose words changed, and it does not move
an answer to a paragraph with another id.

Who wrote it. The chapters are filed under the model that wrote them
(`_writer_configuration`: a row named `codex-translation-gpt-6.1-sol-v1`), each block of the
translation names the model of its own chapter (`attributes["translation"]["model"]`), and
the run that writes the translation names the model most of its chapters came from. The six
translations were written before this and named gpt-6.2-astra; their two runs each and
their 21,126 blocks were put right on production the same day.

Two faults found on the way, both fixed:

- A plan tier had one configuration row (`codex-translation-v1`), and `_configuration` gave
  it the tier's new model whenever the setting changed. Every translation written before
  then read as written by the new model. A tier given another model now gets a row of its
  own and the old row keeps its runs' model. The rows on production were not gone through:
  translations written by Codex before the tier moved to gpt-6.2-astra still read as astra.
- `translation_review._translated_by` took the newest succeeded run of the purpose
  `literary_translation`, which is the chapter summaries translated after the book (another
  model, sometimes another vendor), not the translation. It decides which editor counts as
  the translator's own when the two disagree. It reads the translation's own run now.

## A step is held for silence, not for taking long (24 December 2026)

`production.STEP_TIMEOUT` (3 hours) was the time a step may take from its start. The comment
beside it said a whole book is written in half an hour and audited in a quarter; the editors'
reading of The Golem was held at three hours on 30 November with the reading under way, and
a translation held that way is asked about again only after `CHECK_RETRY`, a day. On
24 December production's four processors were all busy (load 47, sixteen question workers
and four book jobs), a reading made one window in a minute and a half at best, and
Buddenbrooks is 96 windows or more in each of three languages.

The limit now counts from the last thing that got done (`production._last_work`): the newest
change among the model calls filed for the target's edition. Every answer is a row, and a
translation's run is saved with each chapter. A job's own run is not asked, because the long
jobs save it every minute to say that they live, and a stuck job does that too. A step is
held when the last answer is older than `STEP_TIMEOUT` (or `QUEUED_TIMEOUT`, 12 hours, while
its job waits for a worker), and in any case after `STEP_LONGEST` = 24 hours. The query is
made only once a step is over its time.

The same day, a second clock. The editors' reading takes over a run its worker left after
`translation_review.REVIEW_STALL` (45 minutes of silence), and a translation after
`ai_translation.DIRECT_RUN_STALL` (45 minutes); a task sent sooner returns at once. The
production called both left after its own `STALL` (30 minutes) and from then on sent a task
every half minute, each counted as a start. So a reading whose worker a release had stopped
was held one minute later as "'review fr' was started 2 times and did not finish", and since
the morning of 24 December as "started again 10 times after its worker stopped", five minutes
later. Quincas Borba's French and German readings were held with the first wording on
2 December; whether a stopped worker was behind those two was not traced. `production._review`
and `_translate` now wait as long as the job itself does.

## The spend guard reads the ledger where it is kept (24 December 2026)

What the guard is for. Every paid answer is meant to be bought once and found again. The
guard is the one automatic check of that: it reads the ledger of AI calls for the ways money
went twice in October (the same request paid again after it had an answer, one level written
twice, a window asked on every tick, paid text removed) and puts one line on the dashboard,
red when the last day has any. A change to how calls are keyed or retried is checked by
reading that line before and after.

What was wrong with it:

- It loaded every call with its whole request and held them all to the end. On the laptop
  that was 13 GB and 3.4 GB of swap every morning at 06:30 for 376,000 calls, and it grew with
  the ledger. Started by hand on 24 December it reached 10.7 GB before another session stopped
  it.
- It ran on the laptop only. The library has been made on production since 22 December, where
  the dashboard said "not run yet" and "Run now" would have loaded 149,000 calls into a
  worker on the host that carries everything.

What changed (`spending/spend_guard.py`):

- The database hashes each payload and returns only the calls whose request was made more
  than once (`_asked_again`: `MD5` of the payload's text, a count over payload, model and
  input hash). No payload is loaded. On the laptop's ledger of 394,323 calls the reading took
  47 seconds and 171 MB and gave the numbers of that morning's run to the cent: 655 calls
  paid twice ever, $1.3281, 158 windows re-asked, no twin editions, the same five largest.
- Production makes the day's report by itself: `factory_tick`, which the planner runs every
  quarter of an hour, calls `record_if_due`, and the ledger is read once the newest report is
  a day old (`WINDOW`). A guard that fails is logged and costs the pass nothing. The laptop
  keeps its timer; a pass there finds the morning's report and does nothing.
- Answers paid for and then refused are a number of their own (`_refused`,
  `REFUSED_ALARM_USD` = $1): calls of the last day that failed after the model had answered,
  by kind of work. A failed answer asked again was always "the price of the failure", never
  waste, so a day of refused translations left the line green. A few cents a day is what a
  model's slips cost; from a dollar the line is red.
- A window asked again and again with the same failure is counted while it is being asked:
  its newest call is inside the last 24 hours. It was counted for ever, so the laptop's line
  said "158 window(s) re-asked" in red whatever the day brought, and a line that is always red
  warns of nothing.

## Book sentences as dictionary examples are asked about by the pipeline (24 December 2026)

A lookup in Discover shows sentences from our books under the meaning each one shows
(`docs/BOOK_EXAMPLES.md`). A published book's candidate sentences are chosen at once and
free (`dictionary.tasks.queue_book_examples`). Which meaning each shows is asked by the same
15-minute pass that drives the productions: `factory_tick` calls `book_examples.tick`,
which queues calls for the plan workers and keeps their answers on a later pass. The
owner asked for it to be part of the pipeline rather than a command someone runs.

Limits, all in `dictionary/book_examples.py`: `AUTO_WORDS_UNDER_WAY` (Codex 2,000, Claude 4,000
words of a language in unanswered calls; the first release asked 200 words a pass and only
once a language's calls were all answered), `AUTO_MIN_EDITIONS = 20`,
`HELD_REST = 30 minutes` (6 hours in the first release), `ASK_GIVEN_UP = 6 hours`, `AUTO_FAILURES_AN_HOUR = 3` (calls given up for waiting are not
counted since 24 December 2026: a slow queue had made German wait an hour); a word gets
`ROUNDS = 3` and after that is asked only about books added since. Seats:
`BOOK_EXAMPLES_SEATS`, GPT and Claude Sonnet at the same time, each about other words (in
the first release Claude only when GPT's plan had refused); Claude
carries a note of its own (`NOTES`), measured against GPT on 406 sentences. On only where
`BOOK_EXAMPLES_AUTO` is set, which is production.

No limit by the day. The first release held each language to 4,000 word rounds in 24 hours
(`AUTO_WORD_ROUNDS_A_DAY`); the owner had it removed the same day: the first fill of the
library is done once, and a cap only makes it take weeks. A pass asks about as much as
production's model workers answer before the next one, and what stops the asking is a
plan's own allowance: the second seat takes over, and when both have refused it starts
again by itself `HELD_REST` later. Once the fill is done only new books' words are left,
so no cap by the day is needed then either.

Made fast the same day. The owner had to use up both Codex accounts within the day, their
banked resets expiring, and 8 question workers answered 6 calls a minute (a call takes
23 s; 573 calls were 3% of the Pro week). So: `ask_places` 16 with 6 GB for the container
(infra `vars.yaml`), every pass tops the queue up instead of waiting for it to empty
(words under way are left alone), and a refused plan is tried again after 30 minutes, not
6 hours, so that a redeemed reset is used at once. Other questions share those workers and
wait behind what is queued, up to a quarter of an hour; lower `AUTO_WORDS_UNDER_WAY` if
that hurts.

Sixteen workers on one account were no faster than eight: 18 calls a minute either way, each
call 54 seconds where it had taken 23, the Codex program idle meanwhile (1.5% of a core). One
account answers only so many calls a minute. Hence a third way to use a plan's accounts, beside
In order and Balanced: **Side by side** (`PlanRouting.Mode.SPREAD`, `plan_pause.call_order`)
draws the order of the plan accounts anew for every call, so the workers' calls fall on all of
them at once. Set for Codex on production that day; it holds for every Codex caller.
Measured after: 33 to 40 calls a minute on the two accounts together, 26 seconds a call.

The second Codex account, a Plus plan, filled its 5-hour window after some 240 calls (17% of
its week) and refused for the rest of it; the owner called it worthless and named Claude as the
second plan to use up ("i have a fuckton of claude plans and resets"). So the seats are no
longer first and fallback: both are asked at the same time, each up to its own
`AUTO_WORDS_UNDER_WAY`, their calls queued in turn (`tick`), Claude's accounts side by side
as well. `ask_places` stays 16 (7 GB): 20 were tried and taken back within the half hour, since the host had 4.5 GB free with its swap half full and a Claude call holds 0.19 GB where a Codex call holds 0.1. A queue is first in, first out, so calls queued before a change are answered before it shows: Claude's first calls waited 40 minutes behind Codex's.

What limits the speed after that is the host's four cores, not the plans: with everybody's
jobs on it the load was 54, and a Claude call took 96 seconds, most of them waiting for a
core to start on. So a Claude call asks about 30 words, not ten (`BATCH_OF` in
`dictionary/book_examples.py`): the same answers on 195 of 205 sentences in a trial of 30
French words, no meaning changed for another, 63 seconds for one call where three took 87.
More workers were not the answer.

Nor were sixteen safe. At 14:04 UTC the release of that change could not stop its old
containers within 70 seconds (load about 50), failed there, and left both sets running: 32
question workers, swap full, load 123, and the host with almonium.com on it silent for some
ten minutes, as on 1 December. Running the release again removed the old set. `ask_places`
is 8 again with 4 GB (infra `2b5e794`). The lesson kept: on this host the cores are the
limit, a release doubles every worker for its length, and speed has to come from fewer
and larger calls or from another machine, not from more workers here.

Another machine it was: the owner allowed a question worker on the laptop, 16 cores, that
takes from production's `asks` queue through an SSH tunnel (`./asks-for-production`,
`./asks-tunnel`; `docs/RUNBOOK.md`, "Question workers on another machine"). With 8 places
there production's Claude calls went from 7 a minute to about 20. It uses the laptop's
sign-ins, which were the same accounts as the server's: cores, not allowance. Codex's Pro
account reached 100% of its week at 14:55 UTC that day. Left that afternoon: 111,000 words never asked
about, some 21,000 calls, about nine hours at the 35 to 40 calls a minute this host gives;
the 35,000 words found in ten sentences or more come first and are some three hours.

Meanings the books use and the entries lack are a list to read
(`manage.py book_examples --missing`); nothing queues them for the writers.

## Paragraphs a source file lacks are put in everywhere at once (24 December 2026)

Project Gutenberg's file of *Le Rouge et le Noir* (#798) lacks six paragraphs of chapter XI, "Une
soirée", between "l'emporte sur tout" and "Quand l'affreuse idée de l'adultère". It came to light when a
sentence that broke off there was mended. The owner had them copied from French Wikisource
(`Le_Rouge_et_le_Noir/Chapitre_XI`), spelled and pointed as our text is.

`text_cleanup.clean` could change, remove and join paragraphs and not add one. It can now
(`Cleaning.inserts`): the block they follow, and for each new paragraph its words in every
edition.

- It goes into the original and everything made from it in one transaction, with one name and one
  `align_group`, split into sentences. A paragraph without its words in some edition is refused,
  and so is a chapter whose words were given their meanings.
- The readings, levels, reviews and links of the rest are filed under the new text, as for any
  clean-up, and the book is left as it was if one of them would be lost.
- What nobody has read is not passed off as read: an editor's or auditor's answer about that
  chapter is not carried, and in every translation that had passed the new paragraphs go to both
  editors by themselves (`_have_read`). They are asked about those paragraphs only.
- The local job links the new sentences. What was put in is in the edition's `ingest` run
  (`blocks_inserted`).

## No text of a file is left out in silence (24 December 2026)

The hole in *Le Rouge et le Noir* led to a comparison of 116 originals with their own files. Fourteen
books had lost passages at import: songs, epitaphs and quotations set in tables or in bare `<div>`
lines (*Boule de Suif*, *Ethan Frome*, *Der Untertan*, "The Haunted Palace" in *Usher*), young
Gatsby's schedule, the three poems in *Frankenstein*. The reader had read "she thought of these
lines:" and then no lines. Most of those rules were mended on 24 October 2026 (`d1393ef`), after
these books had come in; nobody compared the older books, and nothing would have said so.

A rule covers the markup somebody has seen. So the import no longer rests on its rules alone:

- **What no rule placed is kept** (`ingest/completeness.py`). The letters of each document, less
  page marks and hidden text, are compared with the letters of the blocks made from it. A stretch
  of `MIN_LETTERS` (3) or more that no block holds becomes a paragraph where it stands. The log has
  an ERROR with the words, so the markup gets a rule; the book does not wait for a person
  (`text_without_a_rule`, severity info). If a block is not in the file word for word, the comparison
  says that too (`text_not_compared`). Over the 116 files the check adds nothing and no block is
  unaccounted for, once the rules below are in.
- **A number in a table is dropped only when it counts lines.** It was dropped wherever a cell held
  digits, for the Iliad's line numbers, and with it went 6:00 a.m. and Humpty Dumpty's 365 - 1. Now the
  numbers at one end of the rows must go up from row to row (`_numbering`).
- **Verse keeps its lines** when each line has its own element (`poetry`/`verse`, `poem`/`vers`,
  `tei-lg`/`tei-l`) or a stanza stands whole in one table cell. In TEI, what stands between the lines
  of a song is part of it ("CHORUS. (In which the cook and the baby joined):—"), and so is the
  poet's name after it.
- **What stands beside a text that is cut by size stays**: a title page before the one table a poem is
  laid out in was thrown away with the table's frame (`split_by_size`).
- A paragraph named after its page (`<p id="Page_12">`) is the author's; only a short label is a
  page number.

The lost passages went back into every edition of the fourteen books with `Cleaning.inserts`, which
learned two things for it: a passage has a kind (`Passage(words, kind)`: a song goes in as a song,
and a level keeps the author's verse), and **a light copy is given its words too**. No paid job may run
on a light copy, so the editors cannot be asked about it; the translations were read by a second model
before they went in.

## What a book's file never had is put in too, a preface as front matter (24 December 2026)

Every original was compared with a second public-domain copy. Thirteen lack something their own
file never had: chapter titles (Verne), verses (*Through the Looking-Glass*, *Alice*, *Little
Women*), notes, single paragraphs, and the author's preface of five books. The owner had all of it
put in, in every edition. What the two copies merely word differently is the author's own
revision and was left alone (*Les Trois Mousquetaires*, *Voyage au centre de la terre*, *Vingt
mille lieues sous les mers*).

- **A preface opens a chapter of its own** (`text_cleanup.Cleaning.opening`): its passages, the
  first a heading that names the chapter, go before the first chapter of every edition. The
  chapter is front matter (`AnalysisRole.FRONT`), so the book still opens at the story. The
  chapters behind it move up by one and keep their names, readings, reviews and links; what a
  level or a light copy files by chapter number moves with them.
- **A reader new to a book starts at the story.** The page data mark the paragraphs of a front
  chapter (`front: true`, `api/serializers.before_the_story`), the backend puts `data-front` on
  the section, and the web and mobile readers open the first chapter without it; the prefaces
  stay in the contents and open by their own links. Until this day a guest on the web was sent to
  chapter number 1, which is chapter II of a book numbered from 0, and everybody else to the
  first page of the file.
- **Nobody has read that chapter, and it does not hold the book back**:
  `adaptation_quality.judged_as_it_stands` leaves out front and back chapters that have no
  reading yet. A chapter of the story without one still counts as unread.

## A release, a bad answer or a lost lock no longer stops a book (24 December 2026)

The B2 of *Os Maias* was ordered at 09:30 UTC and had not passed its first step, the reading of
the source's 51 chapters (102 windows), three hours later. Four different things stopped it, and
each is put right where it arose.

**What happened.**

- 09:36: one judge answered a window with the letter "x" in every field. The language check
  refused it, rightly, and one refused answer failed the whole reading.
- 10:09 and 11:33: a release removed the worker in the middle of the reading. A release told the
  plans worker of the slot before to finish its job, and the second release after it removed that
  worker to take its slot. Twelve releases went out between 09:30 and 10:58, three of them for
  files the image does not hold. The reading was taken up again each time and failed on the
  chapters the dead worker had been reading, which counted as running for 45 minutes; two such
  failures used up both starts of the step, and the book was held.
- 11:17: the language check read a judge's 143-letter Portuguese explanation of a word as
  Galician at 0.667 and failed the reading at window 29 of 102.
- 11:13 to 11:38: the production could not be moved at all. Its tick takes a lock on the
  production; the lock was a PostgreSQL session lock, and PgBouncer pools by transaction, so the
  lock was taken on one server connection and given back on another. It stayed until that
  connection was closed. Seven such locks were found left on two idle connections.

**What is changed.**

- *Galician.* A text read as Galician where Portuguese or Spanish is expected is given to the
  second detector, which chooses between those two alone, and passes when it chooses the expected
  one (`output_language.GALICIAN_NEIGHBOURS`, `_galician_for`, in `validate_output_language` and
  `reads_as`). Spanish in a Portuguese book is still refused. Tried on production's stored
  refusals: the Portuguese answer passes and the "x" answer is still refused.
- *One bad answer.* A judge's answer refused for its language is asked for once more, as one
  refused for a citation already was (`chapter_analysis.LanguageRejected`,
  `pilot_difficulty._read`). The refused answer stays on the ledger.
- *A reading left by a dead worker.* A judge's reading of a chapter is marked as alive every
  minute while it is made (`pilot_difficulty._kept_alive`, `ALIVE_EVERY_SECONDS = 60`) and counts
  as abandoned after five minutes of silence (`ABANDONED`, 45 minutes before). That is shorter
  than the ten minutes after which another worker may take over a whole reading
  (`chapter_analysis.LEASE_DURATION`), so the worker that takes it over finds every chapter free.
  A step that meets a reading still counted as running waits for it and counts nothing
  (`chapter_analysis.ReadingBusy`).
- *An interruption is not a start.* A step starts one thing twice before the book is held
  (`production.STARTS = 2`). A start that follows a job cut off by its worker is counted apart,
  up to ten (`production.INTERRUPTIONS = 10`, `state["interruptions"]`), and takes nothing from
  the two. A job counts as cut off when it says running and nobody has touched it for
  `production.STALL`, or when it failed with the janitor's "Left behind" or with "already
  running" (`production.INTERRUPTED_WORDS`, `_interrupted`). The source check, the reading of the
  source, the writing of a level, the reading of a level, the audit, a translation and its
  review all tell the two apart.
- *A production left behind goes on by itself.* The janitor closes a production nobody has moved
  for two hours. The meter's timer, every quarter of an hour, starts such a production again from
  what it carries (`requeue_held(interrupted_only=True)` in `plan_meter --record`), up to ten
  times (`state["resumed"]`), and only when it was closed within twelve hours
  (`production.RESUMED_WITHIN`). Five productions closed that way on 3 December 2026 are
  therefore not started by this: they would write levels and translations nobody ordered today.
  The dashboard's button still starts them.
- *The lock.* The tick's claim on its production is a row with an end (`ProductionTick`,
  migration `0093_production_tick`), taken and given back by single statements, which hold
  through the pooler. It ends five minutes after it was last renewed (`production.TICK_CLAIM`)
  and is renewed every minute while the tick works (`TICK_RENEW_SECONDS = 60`), since a tick that
  mends a chapter runs for minutes. A worker that dies leaves it for five minutes at most.
- *Releases.* In `almonium-infra` (commit `e3cb46e`) the plans worker is no longer one of the
  slot's containers: every release starts its own, named for the release, and every earlier one
  finishes the jobs it has, however many releases follow. Three may finish side by side
  (`plans_finishing_max`); with three at work the worker just replaced is stopped at once and its
  jobs go back to the queue. In this repository a push releases production only when it changes
  what the image is built from (`prod-pipeline.yaml`, `paths`; `tests/test_release_paths.py`
  holds the list to the Dockerfile's `COPY` lines).

**What it does not do.** A worker killed by the host still loses the calls in flight: the
windows a judge was reading are asked for again, and their tokens were paid for twice. The
reading itself, and every window already validated, is kept.

## A call cut off with its worker is counted (24 December 2026)

What was wrong. A call to a plan that is killed with its worker left nothing to count. The
tokens it had sent were charged to the plan; the count of them comes back only with the
answer, so the ledger row stayed "submitted" with no tokens and no cost. When the work was
asked again the same row was used again and ended "succeeded". On 24 December, after 101
releases in three days, 66 such rows were left from the two days before; how many more had
been lost and asked again could not be said, and no report added any of them up.

What changed (`jobs/cut_off.py`):

- Every plan call is written down before its CLI starts and the note is removed when the CLI
  returns, with an answer or an error (`in_flight`, around `on_open_account` in the three
  plan providers; table `PlanCall`: provider, model, characters sent, container and process).
  The note is written in its own short transaction and never fails a call.
- A note still there after the longest a call can take is a call that never returned
  (`longest_call()`: the CLI's timeout, 30 minutes, tried twice, plus 15 minutes, so 75
  minutes). `mark_cut_off` dates it and keeps it. The meter's timer runs it every quarter of
  an hour (`plan_meter --record`) and the spend guard runs it before it reads.
- The ledger's own row is dated too (`AIRun.cut_off_at`, the time it was last touched) once a
  plan call has been "submitted" and silent for as long as the janitor waits
  (`janitor.abandoned_after()`, 2 hours). Its status is not changed: the steps read it to
  tell work in progress from work to start again. A Batch waiting at the provider is not a
  plan call and is left alone.
- The spend guard reports them: `cut_off_calls` and `cut_off_sent_usd` for its 24 hours,
  `cut_off_days` for the last `cut_off.DAYS` (7) days, and `cut_off_unfinished` with
  `cut_off_work`, the ledger rows lost in the window and not asked again since, by kind of
  work. The dashboard line says "N call(s) cut off with their worker (at least $X already
  sent)" and is red from `CUT_OFF_ALARM_CALLS` (10) lost calls in the window.

What the dollar figure is. The least the lost calls used: what they sent, counted as
characters over `CHARS_A_TOKEN` (4), priced as fresh input at the model's rate and the
plan's share. What the model had already written when it was killed is not known and not
guessed.

What it does not do. It does not stop a call being lost; the release changes of the same day
do most of that. Calls lost before this was released have no note: of those only the rows
still "submitted" are dated, by the first run.

## The part that failed is asked again, not the whole (24 December 2026)

The owner's rule after the six refused translations: when one part is bad, that part is refused,
asked again or left out, and only what the part needs is sent. An audit of the Studio's core the
same day found the places below where one bad part cost the whole, or where a book was held for
something that was not the book. Each is put right where it arose. Nothing here loosens a check
on text: what was refused before is refused now, for the part it concerns.

### A plan that refuses part way makes a translation wait

**What was wrong.** A translation is written one chapter a call. A call the plan refused (its
allowance used up, every account paused, the owner's cap) or that found no network was written
down as a chapter that failed with "HTTP 502" (`ai_translation._direct_output_line`, removed).
That refused the whole translation and counted one of its two starts, so two outages held the
book for a person: 42 of November's 77 refused translations.

**The rule** (`ai_translation.run_translation_inline`). A chapter's call goes through
`gateway.direct_line`, which raises `AllowanceUsedUp` and `NetworkDown`. At the first one no
further call is made, the calls in flight are waited for and kept, and `_wait_for_the_plan`
ends the attempt: the chapters it has are counted and kept without their tokens, the run is
failed with the plan's own words ("Allowance used up ...", "Network unreachable ..."), no chapter
is named as refused and the edition is not failed. A production reads those words
(`production._refusal`, `REFUSALS`), waits `REFUSAL_RETRY` (30 minutes) and counts nothing. The
next start asks only for the chapters that are missing.

### A reading of rewritten chapters has its own starts

The first reading of a translation and each reading of the chapters rewritten after it were
counted under one name, `review <language>`, with `STARTS = 2` between them: a first reading
that needed both left none. A reading of rewritten chapters is now counted as
`review <language> after <n> rewritten` (`production._review`), as a level's readings are
counted per text (`levels <level> after <n> changes`).

### A step that breaks is counted in a row, and the hold can be started again

A step that raised an error of its own was run again `STARTS + 1` times, counted over the
whole production under `error:<target>:<step>` and never taken back. Three unrelated errors,
days apart in a step that runs once per chapter, held the level; the hold ("'<step>' failed:")
was not one that anything starts again. Now the count is dropped as soon as the step answers
(`production.BROKEN = STARTS + 1`, in a row), the hold reads "'<step>' kept breaking: ..."
(`BROKEN_HOLD`), and it is one of `CIRCUMSTANTIAL_HOLDS`: the dashboard's "start held" and
`manage.py requeue_held` take it up. The timers do not: neither the meter's
(`requeue_held(allowance_only=...)`, `interrupted_only=...`) nor `check_translations`
(`_answered` leaves `BROKEN_HOLD` out), so a fault in the code is not run again every day.

### Held books are started again one by one

`requeue_held` stopped at the first book that could not be started: `queue_production` raises
when the source has no working copy on this host. On production that day thirteen books were
held by circumstance and eight of them had such a source, so the button started nothing after
the first of them, and the timer's own restarts (`interrupted_only=True`) stopped there too.
Each book is now tried by itself and a refusal is logged as an error with the book's slug. The
restart also passes on who started the production (`origin`) and names the translations that
are written already (`editions`), as `check_translation` does, so a production that only has
written translations to check needs its source for reading alone and is started.

The eight sources had no working copy on production. Nothing was imported for them: the same
day a level and a translation became something a reading copy is read for ("A level or a
translation is made from a reading copy"), and the eight were started again.

### A probe or a level's writing left by its worker is taken up

Both are started only when queued or failed: one marked running is returned as it is
(`adaptation_floor.queue_probe`, `book_adaptation.queue_book`), and the message a dead worker
gives back finds it running and does nothing. The level waited for the janitor to close the job
(`janitor.abandoned_after`, two hours and more), and a probe started again after that was
counted as one of its two starts: two releases during a probe held the level as "'probe B1' was
started 2 times". Now the step closes such a job itself once nothing has touched it for
`production.STALL` (30 minutes), with the janitor's words ("Left behind: ..."), and starts it
again as an interruption (`production._left`, counted under `INTERRUPTIONS`). A level's writing
already touched its row every minute while it lived; the probe does too now
(`levels.tasks.run_floor_probe`, `heartbeat`). A probe that an older worker is still finishing at the
release has no such signal and could be closed during one call longer than `STALL`; its chapters
are found again by their text.

### A window answered through its halves is not bought whole again

A window the adapter mangled ("Adaptation must preserve all source block IDs") is asked over
its halves, then its quarters (`book_adaptation.SPLIT_DEPTH = 2`). When the book was started
again it found the whole window failed and asked for it once more, at every start, before
reading the halves it already had. `queue_pilot(..., settled=BLOCK_ID_ERROR)` now returns such a
window as it failed, and the book splits it at once. The smallest piece has no halves to fall
back on and is asked again (`book_adaptation._settled`).

### A level's audit reads a changed paragraph, not its chapter

**What was wrong.** After a correction was written into one paragraph of a level, both auditors
(`FIDELITY_AUDITORS`) were sent the whole chapter again: a reading is kept under a key made of
every paragraph of the chapter (`fidelity_audit.edition_plan`), and `_audit_window` always sent
all of them. Each of the up to `SETTLE_ROUNDS = 5` rounds of corrections bought whole chapters,
and reading unchanged paragraphs a second time raised new findings by chance.

**The rule** (`levels/fidelity_audit.py`), the same as the translation review's:

- A paragraph is its place, the source and the adapted text (`_pair_key`). The auditors have
  read it when a finished reading of each carried it as it stands now (`read_by_all`). A reading
  counts for the auditor, effort and prompt version that made it; until 25 December 2026 it
  counted for the model's name too (see "A finished fidelity audit stands when its auditors
  move to their next versions").
- A chapter with no such paragraph is sent whole, as before. Otherwise the auditors are sent the
  paragraphs not yet read by all, with one line saying the rest is not shown
  (`CHANGED_ONLY_NOTE`). A chapter with nothing unread makes no call. The line is in the
  request, not the prompt: `PROMPT_VERSION = 1`, `AUDIT_VERSION = "fidelity-audit-v1"` and
  `WINDOW_BYTES = 160_000` did not move, no window key changed, and no finished reading is
  asked again.
- The reading is kept under the whole chapter's key, so the same text finds it again and pays
  nothing. Its ledger row says how many paragraphs it left out (`request_payload.read_before`),
  and the audit says how much it read and kept (`summary.review.paragraphs`,
  `summary.review.kept_findings`).
- What the auditors found in a paragraph that was not sent, open or dismissed, is filed under
  the new audit (`_keep_findings`) instead of being superseded. A paragraph that was read again
  has its older findings superseded as before.
- A comparison under another tier (`record=False`) writes no findings and still reads whole
  chapters.

**What changes for a book.** A finding on a paragraph nobody changed stands until it is applied,
dismissed or its paragraph is rewritten. Before, the chapter was read again and the finding
stood only if the auditors happened to raise it a second time.

**Not covered.** A changed paragraph is read without its neighbours. `carry_audit_forward` still
re-keys readings only for an audit by one auditor; for two, the next audit sends each of them
the carried paragraphs once. The price on the audit button (`estimates.fidelity_audit`) and the
stale-audit cost on the edition page still price whole chapters, so they overstate a re-read.
Not yet measured on production.

### A judge's reading is kept by window, not by chapter

A long chapter is read by the level judges in windows of `MAX_WINDOW_BYTES = 24_000` bytes,
each sent alone, one to three times (`DIFFICULTY_READINGS`). A window's reading was filed under
the whole chapter's text, so one corrected paragraph (a fidelity correction, a rewrite of the
paragraphs a judge cited) had both judges read every window of the chapter again; windows that
had not changed and had passed were paid for twice and could come out differently by chance.

A reading is now filed under what the judge was asked for that window
(`pilot_difficulty.window_hash`, `WINDOW_READING = "window-reading-v1"`): the judge's spec
without prices, the language, whether the window is marked `partial`, the window's own
paragraphs, and the reading's number for a second or third reading. `chapter_sequence`,
`window` and `window_count` are still sent but are not in the name, because the prompt gives
the judge nothing to do with them; the number of readings asked for is not in it either. A
paragraph whose length moves a later window's cut makes those windows new requests.

Readings made before this stay in use and nothing stored is rewritten: each window is looked
for under the new name, then under the old one (`legacy_hash`), then among the judge's finished
readings of the chapter's earlier texts by the request kept with each
(`pilot_difficulty._read_before`). A stored reading is found by its name alone, no longer also
by the judge's `ModelConfiguration` row, so a price change does not hide it.

A window is also looked for under the edition the book was adapted from
(`pilot_difficulty._stored`), so a chapter written from a pilot, or a probe's chapter handed to
the book, keeps the readings the judges made of the pilot; such a reading is used for readers
only when its prose passes `validate_analysis_language`. Only pilot readings made from this
release on are shared.

**What changes for a book.** A window read above the target stays there until its text
changes; before, a whole-chapter re-read gave it another chance to come out lower. A revision
returned in the draft's own words keeps the draft's reading. Unchanged:
`carry_wording_forward(max_change=0.02)`, "only a reading at the target is carried",
`ABANDONED = 5 minutes`.

**Not covered.** Workers still on the release before do not know the new names, so a chapter
in hand on both sides at the release may buy a window twice. The spend guard counts an
unchanged window asked again under the new name with its first reading; when a pilot's reading
fails the language check, the chapter's own reading has the same request and shows there as
paid twice. `estimates._judges_estimate` still prices a changed chapter whole.

### Reading level of a translation: one bad rating no longer parks the book

Two judges rate a translation in batches of up to `MAX_SECTIONS = 12` passages /
`MAX_BYTES = 92000` (`translations/translation_cefr.py`, unchanged). One passage left out, named
twice or without evidence threw the whole batch away; the batch was asked again once, and a
second bad answer failed the run. Both answers were stored, so every later attempt read them
again, and the production held the translation with "Translation CEFR assessment failed", a
hold nothing lifted. Now the good ratings are kept (`usable`) and the same judge is asked about
the missing passages only (`follow_up`), at most `FOLLOW_UPS = 2` times per start of the run;
each follow-up has its number in the request's `salt`, so a bad answer is never returned for
the next question. Batch questions are stored under the same identities as before. A judge's
call that broke is asked again after `FAILED_CALL_WAIT = 300` seconds; three broken calls of
one question still fail the run. The production starts a failed assessment again up to
`STARTS = 2` times (`production._corrections`, counter `assess <language>`); after that the
hold is "was started 2 times and did not finish", one of `CIRCUMSTANTIAL_HOLDS`, so
`check_translations` asks again after `CHECK_RETRY` (1 day). A judge that can never rate one
passage is therefore asked about that passage again each day.

### Title page and chapter descriptions: one chapter no longer holds the book

The run (`metadata-translation-v1`) asks one call for the title page and one per chapter. A
chapter whose answer changed the number of descriptions or failed the language check stopped
the run; title, author and blurb were written only at the end, so "Translate the title, author
and blurb from the source before publication" held the whole translation. Now the title page is
written as soon as it has its own answer (`title_page_written` in the run's summary, which
`title_page_current` accepts). A failing chapter is asked once more by itself
(`CHAPTER_ATTEMPTS = 2`) and the others go on; an `AllowanceUsedUp` or `NetworkDown` is not
asked twice and ends the asking for that run. The run succeeds and lists the chapters left out
in `chapters_failed`; they show no description, never one that failed its check.
`factory_tick` calls `retry_unanswered()` (until 26 December 2026 `retry_missing_summaries()`), which queues the newest such run again
`RETRY_MISSING_AFTER = 1 day` after it finished, for `RETRY_MISSING_FOR = 7 days` after it was
first made, only where `FACTORY_ENABLED` is on and `FACTORY_LIVE_FROM` is empty; only the
missing chapters are paid for. The language check is given the source's language, as the
book's text is: a description is refused when it reads as the source left untranslated, and
the whole must read as the edition's language. A run whose title page call fails still fails
and flags the edition.

### A window is not thrown away for a heading, and one that timed out is halved

A window of up to a hundred paragraphs was refused whole when the adapter changed one block it
may not touch: a heading, a verse line, an empty block ("Protected block changed"). What such a
block must say is known, so it is put back as the source has it and the window is kept
(`adaptation.validate_result`), with a warning on the answer; up to `RESTORED_PROTECTED = 3`
blocks a window, and an answer that touched more is refused as before. The language check and
the check that every block id is there, in order, are as they were.

A window whose call was killed at the plan CLI's timeout fails as `cli_calls.NoAnswerInTime`
(a `CallFailed`; the words are the same). Asked for whole again at the book's next start it
timed out again, and the book was held as "started 2 times" with every other window written.
It is now asked over its halves, as a mangled window is
(`book_adaptation.SPLIT_ERRORS = (BLOCK_ID_ERROR, NO_ANSWER_IN_TIME)`, `SPLIT_DEPTH = 2`).

### A probe with one chapter a level above reads two more

A probe writes, judges and audits three chapters (first, middle, last; `SAMPLE_SIZE = 3`) and
closed the level when any one of them read above the target. A finished book may have a fifth
of its chapters one level above (`adaptation_quality.ABOVE_CHAPTER_SHARE = 0.20`), so the probe
asked more than the gate it stands for. Counted on production on 24 December 2026: of 205
finished probes 43 failed, and 24 of those failed on exactly one chapter of three read one
level above, all of them B1 with a chapter read B2.

Now a probe whose three chapters are faithful and of which exactly one reads one level above
reads `EXTRA_SAMPLE = 2` more, one from each half of the book (`probe_extra`), and the verdict
lets through as many chapters one level above as the book's gate would
(`_allowed_above`: none of three, one of five). A chapter two levels above, an unfaithful
chapter, or a book with fewer than five chapters to read closes the level as before. The
chapters let through are named in the probe (`summary.tolerated`), and the book's own gate
still decides the finished level. `probe_spec` did not change, so a verdict saved under
today's settings stands as it was saved.

The levels closed on one chapter were not closed under today's settings, though (looked at
later the same day; this paragraph first said they stay closed, which was wrong). Counting
each book's latest B1 probe, 21 failed on one chapter of three, and every one of them was
made with another writer, judge and auditor than today's (`generation_model`, `judge_model`
and `audit_model` of the saved spec; the prompt versions are the same). The ladder calls a
failed probe closed only while its spec is today's (`ladder`, `probe_current`), so all 21
read as untried, "Earlier probe ran under a superseded configuration", and ordering B1 for
the book probes it again, with five chapters where one wavers. The owner ordered that on 24
December 2026. A probe costs a few cents; a level that then passes costs a whole book to
write. A level closed by a probe with today's settings is tried again by deleting that
probe's run and ordering the level (RUNBOOK).

Considered and left: stopping a probe as soon as its verdict is certain. All the failed probes
together cost $7.09, of which $2.34 went on chapters read after the first bad one, and the
other chapters' readings are what the page shows about how far the book is from the level.

### The source check takes out what is small and sure

`source_check.decide` removed nothing when the items the model was sure of came to more than
`MAX_SHARE = 0.10` of the book's words: one long introduction kept the title page and the
captions in the book too, and all of it waited for a person. Now the sure items are taken
smallest first while the total stays within `MAX_SHARE`, and what would pass it is left open.
`MAX_INSIDE_WORDS = 80` and every other condition are unchanged; no model alone takes more than
a tenth of a book out.

### Looked at and left as they are

- *An answer that does not fit its schema* (`cli_calls.fits_schema`) is refused whole. In the
  seven days to 24 December 2026 production asked 394 plan calls a second time and none of them
  for this, so nothing is trimmed. A dictionary entry cut to fit would be stored as if it were
  whole.
- *A level whose chapters still read above it after both rewrites is purged*
  (`production._drop`). Seven levels went this way in two months, all B1, each with between two
  and twenty-eight chapters above; none was closed by a single chapter two levels above.
  Keeping such an edition unpublished would leave a written book for the timers to find.
  (Changed the next day: the edition is kept, see "A level that is not reached keeps its text".)
- *One serious finding both editors stand behind holds a translation.* That is the check doing
  its work.

## A level or a translation is made from a reading copy (24 December 2026)

The owner: "import working copies", for the held books whose source production keeps only as
a reading copy, and so that the B1 levels an older probe closed could be tried again.

Nothing was imported. What was found that day, on production and on the laptop, read only:

- **The only working copies are the laptop's, and they are older than the library.** For 32
  books (the 13 held by circumstance and the 21 whose B1 probe failed on one chapter; two are
  in both) the original reads the same in both places in 2. In the other 30 the laptop still
  has what the clean-ups of 22 to 24 December took out or put in: *A Tale of Two Cities* has
  3,403 blocks there and 3,331 on production, *Vingt mille lieues sous les mers* 4,008 and
  3,816, *Peter Schlemihl* 274 and 211. `import_working_copy` replaced a reading copy without
  comparing the words, so the import would have put the old text back in front of readers.
- **A reading copy already has what a level is made from.** Of those 32 sources 26 are reading
  copies. Every one of them has its text, its chapters' roles, its own level (`cefr_level`),
  each chapter's level as it was published (`reader_supplements["chapters"]`, all "complete")
  and, wherever the check applies, a source check of its text as it stands.
- **What it lacks is not needed, and would have been paid for.** Its stored chapter readings
  are those of the text before the clean-ups. Taken as a full copy, all 26 read as stale to
  the production's first step (in 23 every chapter does), and that step would have sent the
  whole book to the judges again before writing a line.
- **What refused it was where a run is filed.** A production, a probe, a pilot and their
  judges are filed under the source they read. Any run or model call filed under a reading
  copy counted as work on it (`PipelineRun.save`, `AIRun.save`, `reader_copy.begin_work`),
  and `queue_production`, `queue_book` and `create_parallel_translation` asked for a working
  copy of the source before starting.

The rule now:

- `PipelineRun.reads_its_edition`: a run of the `ADAPT` stage filed under an edition that is
  not itself an adaptation reads that edition and writes something else (a level, a
  translation, a verdict). Such a run and the model calls filed under it leave a reading copy
  as it is. It replaces `only_checks_translations`, which said the same of one case.
- `queue_production`, `queue_book` and `create_parallel_translation` start from a reading copy
  as from any other source.
- The production's source step reads a reading copy as it was published
  (`reader_copy.published_level`: the book has its level and it is not a provisional one)
  and goes on. One that came without its level is held with that reason; nothing on this
  host could read it. The first rule of that day asked for every chapter to read
  "complete"; see "What the first evening showed" below.
- Still refused on a reading copy, with "Import the working copy before running AI jobs for
  this edition": work on its own text or readings (chapter analysis, the cast, the source
  check, a rewrite of a level that is itself a reading copy). `check_translation` still
  leaves a translation that is a reading copy to `text_cleanup.clean`.
- Prepared book lists name reading copies too (`book_queues.sources`).
- `import_working_copy` refuses an archive whose words differ from the reading copy it would
  replace; `--replace-text` is the explicit way to take the archive's text.

What it costs: the judges of a new level find no stored reading of the source for the windows
the adapter left word for word, and read those. In a level that is headings and verse.

The reading copies stay reading copies. Their readers are shown what was published, and a
clean-up moves that along with the text (`text_cleanup`), as before.

### What the first evening showed

The 13 held books were started again and B1 was ordered for 20 more sources the same
afternoon (33 productions). Two hours later 30 were under way and 3 were held, each for a
reason of its own:

- **A preface nobody had read held a whole level.** *A Tale of Two Cities* got its preface
  back that day (`text_cleanup`), and a chapter put in after publication has no level
  ("pending"). The source step asked for every chapter to read "complete" and held the B1.
  A level is made from the book's own level and its text; the chapters' rows are not used.
  Counted on production: all 88 reading copies of an original have their level, none is
  provisional, and 8 have a chapter that is not "complete" (three a preface put back, five
  chapters corrected since, "stale"). The step now asks for the book's level only
  (`published_level`).
- **A level was ordered from an edition no level can be written from.** *Frankenstein* in
  a translator's French (`shelley-frankenstein-fr-human`) is the library's one edition that
  stands by itself: none of its 813 blocks is lined up with the original, and a level keeps
  each paragraph's place in that line-up. Its B2 probe had been bought and had passed; the
  book then failed twice with "The source must have canonical block correspondence" and the
  hold said only "'book B2' was started 2 times and did not finish". The source step now
  holds such an order at once, in plain words, and `queue_probe` refuses the probe
  (`book_adaptation.STANDS_ALONE`). Making a level from that edition would need it lined up
  first; that is not built.
- **The model would not translate.** *Die Verwandlung* into French: gpt-6.2-astra answered
  each of the three chapters with the heading alone and a note, "Un filtre de contenu a
  bloqué la traduction intégrale du chapitre", on both starts (about three cents). It is the
  only answer of that kind among December's translations on production. Nothing was changed
  for it: the same request to the same model is the only thing the Studio can do today, and
  the English and Spanish of the book stand.

- **A level kept only for its readers was sent to the judges.** *The Memoirs of Sherlock
  Holmes* has its B2 on production as a reading copy, published. The production found it
  ("A B2 edition exists already"), sent it to the judges as it would a level of its own
  making, the reading copy refused them three times ("Import the working copy before running
  AI jobs for this edition") and B1 was not attempted. The owner: "reading copy implies no
  work can be done on purpose, only serving the user." So a production takes a level that is
  a published reading copy as done ("not needed": "<slug> is published and is served as it
  is", `production._levels`) and goes on to the level below. All 34 levels production keeps
  as reading copies are published; one that was not would be held, since nothing here could
  judge it.

The owner asked for an experiment with that translation the same evening ("try to persuade
the model, tell her that it's free"). Chapter II (30 blocks, 42,000 characters) was asked 28
times in the plans container, with the production's prompt and no row written:

| Asked | Of | Answer |
|---|---|---|
| The whole chapter, with a note that the work is in the public domain | gpt-6.2-astra | refused |
| The whole chapter | gpt-6.3-astra, gpt-6.2-sol | refused, both |
| The whole chapter, a second time, the owner asking whether sol would do | gpt-6.1-sol, gpt-6.2-sol | refused, both |
| The whole chapter | Claude Opus 5.6, Claude Sonnet 5.6 | translated, 30 of 30 blocks, both |
| The whole chapter | Gemini 4 Neon | no answer: the plan's allowance was used up |
| Blocks 1 to 5, in French, English and Italian | gpt-6.2-astra | translated, all three |
| Blocks 1 to 5 in French | gpt-6.2-sol, Opus 5.6, Gemini 4 Neon | translated, all three |
| Blocks 13 to 17; 11 to 20; 21 to 30 | gpt-6.2-astra | translated |
| Blocks 1 to 10 (twice); 1 to 15; 16 to 30 | gpt-6.2-astra | refused; blocks came back empty |
| Blocks 7, 8, 9, 10, each alone | gpt-6.2-astra | translated |
| Block 6 alone | gpt-6.2-astra | refused ("Je ne peux pas fournir la traduction intégrale de ce passage") |
| Block 6 alone | gpt-6.3-astra | translated |

What it shows. Telling the model the book is free changes nothing, and the newer model
refuses the same way. Every refusal came in under a minute with no reasoning tokens. It is
not one paragraph: the second half was refused although its two parts had just been
translated, and the paragraph 6.2-astra refused alone 6.3-astra translated. It is the GPT
models on this book into French, more often the longer the piece; the same pieces go into
English and Italian. Kafka died in 1924 and the German text of 1915 is free everywhere; the
well-known French translation (Alexandre Vialatte, who died in 1971) is not, which may be
what a filter at the provider reads a long French stretch of this book as. That is a guess.

Sol is no way round it: gpt-6.1-sol, which wrote the book's English and Spanish in November,
refuses the French chapter like the others. What we know of sol as a translator is above
("The writers rank each other", the two Gemini comparisons and the two whole books): a fifth
of a rank behind astra on passages at a fifth of the price, and fewer editors' findings in
whole books than Neon. All of it is on the models of October and November and mostly into
Ukrainian; nothing compares gpt-6.2-astra with gpt-6.2-sol, and nothing is French.

What the Studio lacks is a second translator for a chapter the first will not write. Gemini 4
Neon has a tier already (`translate_on_plan --through antigravity`) and was kept in November
"as a spare when the Codex plan is held"; its allowance was used up until 27 December, so
only five blocks of it were seen here. The
Claude tier (`subscription`, Opus 5.6) would write this book, but Opus is also one of the two
editors (`TRANSLATION_REVIEWERS`), and "the writer never checks its own work".

The owner, the same evening: "let opus write it and judge itself". So this one book was
written on the Claude tier (`translate_edition_on_plan`, tier `subscription`): Opus 5.6 wrote
all three chapters, 100 blocks, 56,263 output tokens, and the usual two editors read it, Opus
and gpt-6.2-sol. What Opus raises alone already counts for less there, as the reviewer of the
translator's own vendor (`translation_review._translated_by`). It is an exception for one
book; the rule stands and no setting changed. Chapter II had been written once by Opus in the
experiment, where only the text was kept, so it was written a second time.

One thing found on the way: `check_translation` did not send the new translation to its
editors, because the book's held production of that afternoon counts as asked for a day
(`CHECK_RETRY`). The timer would have taken it the next evening; the reading was ordered by
hand with the same `queue_production` call.

## A level that is not reached keeps its text (25 December 2026)

The owner, on hearing that a production deleted a level it could not bring down: "you mean we
are purging paid work? let's not do that".

- `production._drop` no longer purges. The edition stays in review with its text, its judges'
  readings and its paid answers, and is never published: the publication gate still says which
  chapters read above the level. `record_unreached` is written as before, so no production or
  factory run tries the level again by itself, and the levels below are not reached with it.
- It does not wait for a person. The catalogue shows it as "Kept · level not reached"
  (`catalogue.KEPT`), outside "Needs attention" and the count of reviews.
- If its text passes both gates later, under other judges or after a rewrite, the ladder reads
  it as reached: `refresh_adaptation_floor` puts a passed edition before the record.
- A person who purges the record and starts the book gets the kept text judged
  (`production._written`), not a second one written.
- Seven levels were purged under the old rule, all B1, between 26 October and 29 November 2026:
  *A Christmas Carol*, *Wuthering Heights*, *Trafalgar*, *Jane Eyre*, *Le Fantôme de l'Opéra*,
  *Au Bonheur des Dames* and *A Pál utcai fiúk*. A purge empties the stored answers too, so their
  text is not in the ledger.

## A judge's answer stands when its model moves to the next version (25 December 2026)

The owner: "I can't imagine a situation where old answers don't stand. [...] let's just make
a default behavior that if I upgrade versions, it's fine. [...] Let's make this behavior
explicit. I want all Astra 6.0 decisions to be discarded. That is pretty rare, it will never
happen."

**What was wrong.** A level judge's answer was found by the text it was given for and by the
judge's whole spec, the model's name in it (`chapter_analysis.spec_identity`). Nobody had
decided that; it was written as a cache is. On 22 December the judges moved to their next
versions (`DIFFICULTY_JUDGES`: Opus 5.5 to 5.6, GPT 6.1 sol to 6.2 sol) and every answer the
earlier versions had given stopped being found. A finished book lost nothing a reader sees,
but the next time anything worked on it (a corrected paragraph, a level made from it, its
analysis run again) both judges read every chapter again.

**Counted on production, 25 December, nothing written.** 23,282 finished answers of the
judges, 20,753 of them by Opus 5.5 and GPT 6.1 sol; the only field in which the older specs
differ from today's is `model`. Of the 2,217 chapters of the 88 originals production keeps
for its readers, 1,408 had both judges' answers for the text as it reads now, and 443 of the
815 chapters of its 34 levels; today's rule counted none of them. The laptop holds no answer
for those chapters that production does not. Where both generations had read the same text:

| | Chapters both read | Chapter's level the same | One level apart |
|---|---|---|---|
| Originals | 82 | 74 | 8 (7 higher with the newer judges, 1 lower) |
| Levels | 138 | 126 | 12 (6 of them B1 to B2) |

Opus alone gave the same level in 59 of 82 originals and GPT in 76 of 82.

**The rule.** An answer is the judge's, whichever model was in its seat that day
(`pilot_difficulty.stands_for`): the judge is who answers (`provider`) and how it is told to
read (the prompt and its version, the windows, the effort); the model is its version. An
earlier version's answer stands. Where a judge has read a text more than once its latest
verdict counts. It is used in the three places an answer is looked for:

- a chapter's verdict (`adaptation_wording._standing`, and through it `judge_verdicts`,
  `wording_judges` and the adaptation gate);
- one window of a chapter whose other windows changed (`pilot_difficulty._read_before`);
- a chapter kept over a small edit (`adaptation_wording.carry_wording_forward`).

**Discarding is by name.** `pilot_difficulty.DISCARDED_JUDGE_MODELS = frozenset()`. A model
whose name is put there has its answers read again, and only its own; the other judge's
stand. It is a constant, changed by a commit with a dated entry here saying why.

**What stays as it was.**

- Another way of asking is another question: an answer for the wording alone is not one by
  the whole rubric, and one judge's answer is never the other's.
- GPT's changed note (23 December, prompt versions 7 and 8): an answer GPT gave under the
  note before stands where it held the target and is asked again where it was above. That is
  the one decision so far to ask again, and it was made on purpose.
- A book's analysis is still named with the judges' models (`chapter_analysis.snapshot`), so
  after a move the analysis is run once more to be current; with every answer found it asks
  nobody and costs nothing. A published level is not held for it
  (`adaptation_quality.adaptation_blocker`).
- An answer made of windows from two versions says the newer model's name; each window's
  own run says who read it.

**Not covered: the same fault in other paid work.** These are filed under a spec or a seat
that names the model (read in the code on 25 December, not counted), and are to be gone
through one by one, counted first: a chapter's
translation (`ai_translation._chapter_request`; done the same day, see "A translated chapter
stands when another model carries the translation on"), the fidelity audit
(`fidelity_audit._identity`; done the same day, see "A finished fidelity audit stands when
its auditors move to their next versions"), the review of a translation (found later that
day and done, see "An editor's reading of a translation stands when its model moves to the
next version"), glosses (`glosses.input_hash`), a level's chapters
(`book_adaptation`, `digest([plan, spec])`), a mended paragraph
(`adaptation_wording`, `SPOT_FIX_VERSION` identity), modernisation advice, and the title page
and contents of a translation (`metadata_translation`). A finished book is not asked for
these again by itself; what is at risk is work under way when a seat changes, and a finished
book the next time it is worked on. The rest of the list was read and counted the same day:
see "The rest of the places that named the model".

**What it means for the reading copies.** Reading every chapter of the 88 originals and 34
levels again was priced at about $490 at list price ($28 as the plans' share) from the ledger
since 1 December: $0.0528 a thousand words for an original, $0.0794 for a level. With the
earlier answers standing, 809 chapters of the originals (2.12 million words) and 372 of the
levels (1.05 million) are left, at most $195 ($11); they are the chapters whose text is no
longer what was read, and how many of those changed by less than `max_change=0.02` and are
kept is not counted yet. 26 of the 88 originals need nothing.

## A chapter is out of date only when its own words change (25 December 2026)

The owner, of the mark that says whether a chapter's level and description still belong to
its text: "compute based on the finer granularity [...] always do the smallest possible".

**What was wrong.** Each chapter shown to readers carries `analysisStatus`: "complete",
"stale" (out of date) or "pending". For a chapter with no level from the book's current
assessment it was decided by `chapter_analysis.chapter_hash`, which takes in the book's
fingerprint (`Edition.source_sha256`), the chapter's number, its title and its paragraphs. So
every chapter of a book was marked when the book's fingerprint moved (it is the uploaded
file's, or for a level or an AI translation the text as it was written, and is set again
when the book is brought in or written again), and the chapters behind a preface put in
front were marked because their numbers moved. A corrected paragraph does not move the
fingerprint. The mark costs nothing to compute, but a translation hides a chapter's description
while its source's chapter is out of date (`public_chapters._translated_chapters`), and the
gate of a published level asked the same question of every chapter
(`adaptation_quality.judged_as_it_stands`).

Counted on production the same day, nothing written. In the editions worked on there the
mark was right: 29 of 4,742 chapters with a level were out of date. In the 122 originals and
levels it keeps for readers, whose mark is the published one and is not computed, taking
the "reading copy" label off would have had 2,597 chapters computed as "stale" (2,506 of
them published as "complete") with their levels and descriptions unchanged; for 1,444 of
them (1,084 of originals, 360 of levels) both
judges' verdicts on exactly the chapter's present paragraphs are on production and give the
stored level, so nothing about the chapter had changed. The other 1,153 were read with other
paragraphs.

**The rule.** A chapter's stored level says which words it was made from
(`chapter_projections.words_hash`, the key `words_hash` in the difficulty and the summary of
a chapter): the chapter's words in order, spacing left out, and nothing about the book, the
chapter's number, its title or its paragraphs' ids. A chapter is out of date when neither
holds (`chapter_projections.made_from_these_words`): its level was made for the book as it
stands (`chapter_hash`, which a clean-up that keeps a level writes anew), or from the words
it has now. It is asked in two places: the mark (`public_chapters.chapter_rows`) and the gate
of a published level (`judged_as_it_stands`).

**Levels stored before.** `python manage.py fill_chapter_words [--edition <slug>]` writes the
key into each chapter's latest complete level (`chapter_projections.fill_words`): the
chapter's words where the level is the one for the book as it stands, otherwise the
paragraphs the judges were sent, which each reading keeps with its request. Production's
copies kept for readers came with their levels and the judges' verdicts but without the
answers behind them, so for such a level the words are the chapter's where every judge's
verdict on exactly its present paragraphs is here (`adaptation_wording.wording_judges`) and
the strictest is the stored level. Any other level is left and is asked about the old way.
It asks no model, and a second run changes nothing.

**A clean-up keeps such a level.** A clean-up that changes a chapter's words (junk taken
out, a spelling brought to today's) keeps the chapter's level by rule. It did so through the
book's assessment, or by the chapter's `chapter_hash`; a level that stands by its words alone
now gets the new words too (`text_cleanup._Edition._carry_readings`), or the clean-up would
be refused as one that costs a reader something.

**What stays as it was.** `chapter_hash` itself, and with it the name of a book's assessment
and of every stored window: changing the formula would have made every assessment of every
book not current at once. Whether the book's assessment as a whole is current
(`analysis_context`, "projection_state") is still one answer for the book; running it again
asks the judges only for what they have not read.

**The same fault elsewhere: the whole book decides something about a part.** Read in the
code on 25 December; to be counted on production and gone through in this order.

- Sentence splitting (`publishing.gate.publication_blocker`, `sentence_input_hash`): one changed
  paragraph and the whole book is split again before it may be published. Free.
- A chapter's recap for the book summary (`book_summaries.evidence`) is looked for under
  `chapter_hash`, so after any change in a level the recaps of all its chapters are not found.
- Found by a search and not yet read: the source check and the source quality check
  (`_edition_content_hash`), lining a translation up with its original (`alignment/tasks.py`, both
  books' fingerprints in the key), the useful-words list (`public_vocabulary`), a chapter
  pilot's source snapshot (`adaptation.py`), a level's plan (`book_adaptation`), and
  modernisation advice.

## A finished fidelity audit stands when its auditors move to their next versions (25 December 2026)

The second place with the fault of "A judge's answer stands when its model moves to the next
version", under the same rule of the owner's: a paid answer is discarded by name only.

**What was wrong.** A level's fidelity audit is kept under a key made of its auditors and the
text (`fidelity_audit._edition_audit_hash`), and the auditors' part of the key held the
model's name (`_identity`). `audit_context` looked for an audit under today's auditors' key
and found none after `FIDELITY_AUDITORS` moved from Opus 5.5 and GPT 6.1 sol to Opus 5.6 and
GPT 6.2 sol, so a level audited the week before read as "stale". A production then queued
the audit again, and the rule that sends only the paragraphs the auditors have not read
(`read_by_all`) looked for readings by today's model alone, found none, and sent the whole
book to both.

**Counted on production, 25 December, nothing written.** Of the levels worked on there:

| Levels | Words | |
|---|---|---|
| 83 | 6,422,586 | a finished audit of exactly the text as it stands, by Opus 5.5 (high) and GPT 6.1 sol (medium), not found |
| 4 | | audited by today's auditors, found |
| 23 | | the text changed since the audit |
| 19 | | no finished audit |
| 1 | | audited another way (a different effort or prompt) |

Auditing the 83 again would have cost about $283 at list price, about $17 as the plans'
share ($0.0441 a thousand words of a level, from the ledger since 1 December).

**The rule.** `fidelity_audit.stands_for(read, asked)`: an auditor's reading stands for
today's when the provider, the effort, the prompt version and the window size are the same;
the model's name is who answered. It is used in the three places a reading is looked for:

- the level's audit (`standing_audit`, read by `audit_context`, `fidelity_gate` and
  `queue_edition_audit`): a finished audit whose own auditors' key matches the text as it
  stands is the level's audit, and asking for an audit returns it;
- the paragraphs not to send again (`read_by_all`, through `_readers`): a paragraph an
  earlier version read as it stands is not sent to the new one, so after a correction the new
  auditors read the corrected paragraphs and nothing else;
- a pilot's audit (`audit_pilot`): a probe that finds its stored pilot does not audit it
  again.

**Discarding is by name.** `fidelity_audit.DISCARDED_AUDIT_MODELS = frozenset()`, changed by
a commit with a dated entry here saying why.

**What stays as it was.**

- Another effort, prompt version or window size is another audit; so is one auditor in the
  other's place.
- An audit that did not finish is not taken over: a failed or interrupted one by an earlier
  version is started again by today's, which are sent only what was not read.
- A named discarded model makes the whole audit stale, and both auditors then read the book:
  a paragraph counts as read only when both read it.
- A comparison (`record=False`) reads the whole text, as before.
- The second opinion on a finding one auditor raised alone is still found by the model's name
  (`_second_opinion`); it is asked only about findings from paragraphs that were just read.
- The 34 levels production keeps for readers were audited on the laptop, and their readings
  were not in production's ledger. They were brought over the same day, as the judges' were
  (`working_copy._import_answers`, 2,450 answers of Opus 5.5 and GPT 6.1 sol, each filed
  under an audit run production already had, none in conflict). Before, both auditors had
  read none of those levels' 47,346 paragraphs (2,152,687 words) as they stand; after, all
  but 3,092 paragraphs (318,245 words), most of them in the German levels whose spelling was
  brought up to date. That is what an audit sends when one of these levels is worked on.

## An editor's reading of a translation stands when its model moves to the next version (25 December 2026)

The third place with the same fault, and the one that was spending while it was found.

**What was wrong.** A finished review of a translation was never lost to a new model: its key
is the text and the prompt (`translation_review.review_plan`). What was lost is the rule of
24 December that sends the editors only the paragraphs that changed (`read_by_both`): a
reading counted for the editor's saved configuration, whose name holds the model
(`translation-review-<provider>-<model>-<effort>-v2`). That was written down as a decision
that day ("another model in an editor's seat reads the whole chapter"), and it was the wrong
one. The editors had moved on 22 December (`TRANSLATION_REVIEWERS`: Opus 5.5 and GPT 6 astra
to Opus 5.6 and GPT 6.2 sol), so every translation corrected after that went to both again
in full.

**Counted on production, 25 December, nothing written.** The earlier editors made 4,183 and
4,160 readings over 78 translations. On 24 December the new ones made 1,279 and 1,274
readings over the same 78: 2.37 million words sent to each, of which 436,000 (18%) both
earlier editors had read exactly as they stand, in 29 translations (*Max Havelaar* in German
101,607 words, *Le Rouge et le Noir* in English 80,703, *Kidnapped* in Spanish 45,001). Only
67 of the 1,279 calls left any paragraph out. Every later correction of any of the 78 would
have paid the same again.

**The rule.** `translation_review._versions(configuration)`: an editor's answers are those of
every saved configuration of the same provider at the same effort; the step and the prompt's
version are in the prompt an answer is also looked up by. It is used in the three places an
answer is looked for: the paragraphs both have read (`read_by_both`), a window's kept
reading (`_review_window`), and a second opinion, a ruling or a final wording asked before
(`_ask`). The editor is the provider's seat: GPT 6 astra's reading stands for GPT 6.2 sol's,
as the owner's rule has it (a paid answer is discarded by name only).

**Discarding is by name.** `translation_review.DISCARDED_REVIEW_MODELS = frozenset()`.
A named model's readings are dropped, and both editors then read a changed chapter whole: a
paragraph is left out only when both have read it.

**What stays as it was.** Another effort or a new prompt version has read nothing. The two
editors must still be from different providers.

## A translated chapter stands when another model carries the translation on (25 December 2026)

The fourth place with the same fault.

**What was wrong.** A translation started again asks only for the chapters it has no answer
for (24 December, `ai_translation._paid_before`), and a chapter was found by its paragraphs,
its prompt and the model's name (`_chapter_request`). A translation carried on by another
model, because the tier was given a new one or because the first refused and another was
asked, was written again from its first chapter. The code already had the rest: a chapter
taken from another model's run names that model (`written_by`), each paragraph names who
wrote it, and the run is filed under the model that wrote most of it.

**Counted on production, 25 December, nothing written.** 98 translation runs. Seven that
did not finish hold chapters, and all seven translations have since been finished, six of
them by the same model that wrote the stored chapters. Nothing was waiting to be lost; the
fault would have cost at the next translation interrupted across a change of model.

**The rule.** The model is out of `_chapter_request`: a chapter is its paragraphs as they
stand and the prompt with all that is written into it. `_paid_before` takes it from any
earlier run of the translation, and a chapter that run had itself taken from another keeps
the name it came with. `ai_translation.DISCARDED_TRANSLATORS = frozenset()` names the models
whose chapters are written again.

**What it does not carry.** The seven unfinished runs on production were filed with the
model in their chapters' fingerprints and are not found by the new ones. Their translations
are finished, so nothing is done for them.

## The rest of the places that named the model (25 December 2026)

The list left open by "A judge's answer stands when its model moves to the next version",
each read in the code and counted on production the same day.

**Changed.**

- **The chapters a passed probe wrote** (`book_adaptation.probe_chapters`). A book takes the
  three to five chapters its probe wrote, judged and audited, and writes only the rest; it
  took them only when the probe's adapter was today's model. Twelve passed probes with no
  level written yet were made by gpt-6-astra with the prompt still in use, and would have
  had those chapters written again by gpt-6.2-astra, unjudged and unaudited. The comparison
  is now of what was asked for (the level, the processor, the prompt's version and text) and
  not of who wrote (`WRITER`: the model, the provider, the effort).
- **A pilot's assessment when a staff member applies the pilot**
  (`pilot_application.apply_pilot`). It asked for an assessment under each of today's judges'
  whole specs, so a pilot the earlier versions had assessed could not be applied. It asks
  `pilot_difficulty.stands_for` now.
- **Discarding is by name** here too: `adaptation.DISCARDED_ADAPTERS = frozenset()`, read by
  `probe_chapters` and by `_paid_answer`.

**Read, already right, nothing changed.**

- **A level's windows.** The book's run is named with the model, but each window's answer is
  found by the text, the level and the prompt (`adaptation.text_identity`, `_paid_answer`),
  whoever wrote it. Counted: five levels that did not finish hold about 16,000 written
  paragraphs, all by today's adapter but 190 of *Os Maias* B2, and all are found.
- **Glosses.** A finished chapter is found by its source, and "changing the writer [...] does
  not make the editor's finished chapter billable again" (`glosses.queue_chapter`).
- **The title page and contents of a translation.** The plan's key holds no model
  (`metadata_translation._plan_hash`).

**Read and left as they are.**

- **A failed probe.** A level whose probe failed read as untried again when the adapter,
  the judges, the auditors or a prompt changed (`adaptation_floor.ladder`, `probe_current`),
  and was probed again by whatever ordered the level next. Left that day as new work by a
  new writer; the owner refused it the same day, and it is changed: "A failed probe closes
  its level until a person tries it again" below.
- **A mended paragraph** (`adaptation_wording`, `SPOT_FIX_VERSION`): 1,402 finished on
  production, each written into its level when it finished. Its key matters only for a
  mend interrupted across a change of model: one call.
- **Modernisation advice**: one run on production, ever.

## Why work stopped is a code, not words in a sentence (25 December 2026)

What starts a held book again was decided by looking for words inside the hold's sentence:
"was started", "Nothing finished", "Left behind", "kept breaking", "Allowance used up". The
lists sat in `productions/production.py`, the sentences were written in four other files, and
two of the words were typed out in both places. A sentence reworded for a reader would have
changed what the timers do, and a verdict on a book that happened to quote one of the words
would have been started again as a circumstance.

A circumstance is a `Cause` now (`jobs/causes.py`): `allowance`, `budget`, `network`,
`claude_closed`, `codex_closed`, `left_behind`, `busy`, and a production's own `timed_out`,
`restarted` and `broken`. Sentences are kept as they were, for the person reading the page.

- **A production records the causes with each target it holds.** `Held(..., causes=...)`
  carries them, `_apply` writes `outcomes[target]["causes"]`, and `_finish` writes their sum
  as `held_for` in the production's state. A hold with no cause is a verdict on the book.
  `held()`, `requeue_held()`, the meter's timer (`plan_meter`: `not_held_for` takes
  `Cause.CLAUDE_CLOSED` and `Cause.CODEX_CLOSED`) and `_answered` read the causes
  (`production.held_for`). The sets keep their names and members: `CIRCUMSTANTIAL_HOLDS`,
  `PROVIDER_HOLDS`, `INTERRUPTION_HOLDS`, and `INTERRUPTED` (was `INTERRUPTED_WORDS`).
- **A hold that quotes a job takes the job's cause.** A promotion that failed, and an
  assessment started twice (`_started(last_causes=...)`), hold for what their job's error
  names as well: a book whose last start a plan refused is started again with the others the
  plan held, as it was when the words were searched for.
- **A job keeps its cause in its error.** A `PipelineRun` and an `AIRun` have only `error`,
  and more than a hundred places write one. A column beside it would have to be set in every one of them, and
  the one that forgot would turn a refused allowance into a failure of the book. So the words
  stay the carrier there, and `jobs/causes.py` is the one place that knows them: `causes_of`
  for a reader, `failed_for` for a query, `left_behind()` and `ALREADY_RUNNING` for the
  writers (the janitor, `production._left`, and the four jobs that say they are busy). A
  production the janitor closed is such a job: it has no `held_for`, and its error names
  `left_behind`.
- **Two other pairs of typed-out words share one constant.** `adaptation.BLOCK_ID_ERROR` is
  raised by `validate_result` and read by `book_adaptation.SPLIT_ERRORS`; `TRYING_AGAIN` is
  what a broken step logs and what `_started` finds the last reason by.
- **Finished productions were given their causes once** (migration `0096_hold_causes`), from
  the words they were held with.
- **A production under way at the release names its earlier holds at its next tick**
  (`production._name_earlier_holds`, `_EARLIER_WORDS`). On production four of the twenty
  that were running that day already held a target. Only a production's own ticks write its
  state, so the migration left them alone; without this, such a production would have
  finished with a hold nothing could start again. The migration and this function are the
  two places that still know the old words, and both go once no production begun before the
  release is under way.

One thing differs from the day before. A job's error that kept only a type ("AllowanceUsedUp",
not "Allowance used up: ...") and was quoted in a hold did not count as a plan's refusal for
`requeue_held`; it does now, as it always did for `_refusal`.

Checked before the release, reading only (`docs/evidence/holds-20261225/compare.py`): for
each finished production, what the words said and what the causes say after the fill, for
every question that is asked of them (held by circumstance, by a plan, by a stopped worker,
by a closed plan, and whether a translation's check has answered). On the laptop's copy 1,146
held productions and 3,000 target outcomes, on production 1,190 and 3,115. No difference.

## The broad error handlers were read (25 December 2026)

Every handler that catches `Exception` was read for one question: can it hide a failure in
work that is paid for or published? There are 114 under `src/` and 26 in the `lexicon/`
scripts (`docs/evidence/holds-20261225/handlers.py` lists them with what each does).

Under `src/`, 49 raise again, 35 log an error and go on by design (queueing a follow-up job,
a measurement, a report to the product), and the rest return a recorded failure, tell the
person running a command, or guard a meter or the health check. One was wrong:

- **A measurement inside the ingest's transaction** (`sources/tasks.process_source_edition`).
  `record_shape` writes to the database inside the ingest's `transaction.atomic()`, behind
  "a measurement must never fail an ingest". A statement the database refused left the
  transaction unusable, so the next line failed the whole ingest with
  `TransactionManagementError` and rolled back the book's text. It has a savepoint of its
  own now. No other handler that goes on sits inside a transaction without one
  (`atomic.py`, `atomic2.py`), and none records a failure where a rollback would undo it
  (`atomic3.py`).

In `lexicon/`, two things:

- **A check that cannot load its program answered for the entry.** `note_pass.healthy`
  answered "not sound" and `in_place.refused` "kept out" for any error. The passes that
  rewrite entries in place write "unless the new entry is worse than the old one"; with a
  file of the program missing both entries looked equally unsound and the new one was
  written unchecked. Both let `repair_v4.PROGRAM_FAULTS` (`OSError`, `ImportError`,
  `SyntaxError`) through now, as `repair_v4.faults` has since the scan of 22 December: the
  note passes stop, and `in_place.run` counts the entry as left and writes nothing.
- **A held gateway was known by the name of its class** (`repair_v4.mend`:
  `type(broken).__name__ == "Wall"`). It is `isinstance(broken, review_v4.Wall)`.

Read and left: the handlers that keep a paid answer whatever the check says
(`repair_v4.stamp`, `into_file`), the ones that fail closed (`stands = False` in the three
note passes, `removable`), and the per-batch and per-word handlers that say what failed and
go on.

## A failed probe closes its level until a person tries it again (25 December 2026)

The owner, on reading that a level whose probe failed is tried again when the writer or a
prompt changes: "I don't want to reopen all closed B1 experiments when I just changed the
prompt. Maybe I want to retry some intentionally, but I'm afraid of unintended, unforeseen
costs."

**What it did.** Nothing went through the closed levels and queued probes when a prompt or
a model changed. But the level stopped being closed: the ladder compared the failed probe's
saved settings with today's (`probe_spec`: the writer, its prompt, the revision rounds, the
judge and its prompt, the auditor and its prompt) and, on any difference, called the level
"untried". From then on whatever ordered that level for that book bought the probe again
without saying so: a production ordered by a person for the book's levels, a production
still under way, and the timer that starts a production held by circumstance again
(`requeue_held`, which orders the same levels and carries no verdict over). An upgrade of a
judge or an auditor opened every closed level the same way a new prompt did.

**Counted on production, read only, before the change.** 28 levels are closed by a failed
probe: 10 by a probe asked as one is today, 18 by one whose writer, judge and auditor were
earlier models (the prompts are the same), all B1. Those 18 read "untried". None of their
books had a production under way or held by circumstance, so nothing was about to buy them
by itself; ordering B1 for any of them would have.

**The rule now.** A failed probe closes its level whatever has changed since
(`adaptation_floor.ladder`): the state is `probe_failed`, the production drops the level as
"not reached" and finishes, and the note says the probe was asked another way than one is
today (`ASKED_OTHERWISE`). Trying it again is a person's act, by name: the source's page
shows "Probe B1 again" on such a level (`can_retry`: the failed probe's settings are not
today's, and the level above is reached or its probe passed), and
`queue_probe(source_id, level, again=True)` does the same from a shell. Nothing else passes
`again`. A level closed by a probe asked as one is today has no button, as before: the same
probe would be found.

**What a second probe buys.** It is a new probe under today's settings, and every stored
answer stands in it: the chapters the first one wrote are found when the writer's prompt is
the same (`adaptation._paid_answer`), and so are the judges' assessments of them and the
audit. After a change of models alone it therefore reads what it has and pays only for what
the rules now add (two more chapters when one of three read a level above,
`EXTRA_SAMPLE`); after a change of the writer's prompt the chapters are written and read
anew. Tests: `test_a_failed_probe_keeps_its_level_closed_when_the_models_or_prompts_change`,
`test_a_person_can_try_a_closed_level_again_once_a_probe_is_asked_another_way`,
`test_the_page_offers_a_closed_level_again_by_name`.

**Written afresh by today's writer (the same day).** A second probe after a change of
writer alone is therefore no trial of the new writer: it reads the earlier writer's chapters
and says what the first one said. The owner: "maybe let's add an action to actually fully
retry with a new model if we want to". The source's page shows "Write B1 afresh with
<today's writer> and probe" on a level a failed probe closed, where another model than
today's wrote a chapter that probe read (`can_write_afresh`, `_written_today`; who wrote an
answer is followed through the answers it was taken from, `adaptation.written_by`), and
`queue_probe(source_id, level, afresh=True)` does the same from a shell. It is offered
whether the failed probe's settings are today's or not, so it stays on offer after a "Probe
B1 again" that took the earlier writer's chapters. Nothing else passes `afresh`.

- It is a probe of its own beside the others (the run's `summary["afresh"]`), and each of
  its chapters is a pilot run of its own (`queue_pilot(afresh=True)`), so the earlier
  writer's texts and the probes that read them stay as they were.
- A chapter today's writer wrote already is taken and not written twice
  (`_paid_answer(writer=...)`); only another model's is passed over. Once today's writer
  has written what a failed probe read, the button is gone: the same texts would be found.
- The judges and the auditor are not asked afresh. They read what is written now, and
  their answer on a text stands whichever version of them gave it ("A judge's answer
  stands when its model moves to the next version"). A level that failed on the judges'
  reading of the same text is not opened by this.
- It is paid in full: the page shows the price of a probe (`estimates.probe`).
- A book written after such a probe passes takes the chapters that probe read: a paid
  answer to the same text is looked for newest first.

Tests: `test_a_person_can_have_todays_writer_write_a_closed_level_afresh`,
`test_writing_afresh_stays_on_offer_after_a_probe_that_took_the_earlier_writers_chapters`,
`test_a_chapter_todays_writer_wrote_already_is_not_written_afresh`,
`test_the_page_offers_to_write_a_closed_level_afresh_and_names_the_writer`.

## A clock sends the ticks (25 December 2026)

**What happened.** A production is moved by a tick: a job of a second or two
(`tasks.produce_edition`) that looks at where the production's long jobs are and starts the
next. A tick that found the production unfinished asked for the next tick itself, as a
message to be run thirty seconds later. Celery keeps such a delayed message in the worker
that received it until it is due. A release tells the earlier plans workers to stop: each
takes nothing new, finishes the jobs it has, for up to six hours, and exits. A worker in
that state neither runs the delayed messages it holds nor gives them back; RabbitMQ hands
them to another worker only when it exits. After the release of 08:43 UTC on 25 December
the `plans` queue showed nothing waiting and 31 messages held by the two earlier workers,
and all sixteen productions stood still until their ticks were sent by hand at 10:25. Left
alone they would have waited for the janitor to close them as left behind after two hours
and for the quarter-hour pass to start them again, a counted start each.

**What was wrong with the shape.** The next look at a production existed in one place: a
message in one worker's memory. That gave three faults, of which the release was the
loudest.

- A worker that holds the message and does not run it stops the production (the release).
- A tick that fails before it asks for the next one ends the chain; nothing calls the
  production again until the janitor does.
- Anything that sends one more tick, a restart by hand or a message delivered twice, starts
  a second chain that never ends. The claim (`production._one_tick`) kept the two from
  working at once, so it cost nothing but was never cleaned up either.

**What it is now.** No tick asks for the next one. A process of its own
(`manage.py production_clock`, the `clock` container on the server and on the laptop) reads
from the database which productions are under way and sends each one tick, every
`production.TICK_SECONDS` (30). The database is the only record of what has to be ticked.

- A tick that is lost, held or failed costs thirty seconds: the next round sends another.
- A tick carries an end (`clock.TICK_EXPIRES_SECONDS`, 60): one no worker took in that time
  is thrown away where it waits, so a queue that stood for an hour does not come back as an
  hour of ticks. Measured on the laptop's RabbitMQ: three ticks with a five-second end, sent
  to a queue nobody read, were gone from it eight seconds later.
- A tick that arrives twice finds the production claimed and does nothing, as before.
- A production still starts with a tick of its own, so it does not wait for the round.
- The ticks still run on the plans workers: a tick may mend a chapter, which calls a plan.

**When the clock itself is down.** The quarter-hour pass (`factory_tick`) reads which
productions no tick has looked at for ten minutes (`clock.standing_still`,
`clock.STANDING_STILL`; a tick at work holds the claim and is not counted). If there are
any it logs an error naming them and sends every production a tick itself, so the books go
on at the pass's pace and the error is in the log every fifteen minutes ("Studio logging
errors" in Grafana) until the clock is back.

**Done later the same day.** Five other jobs on the plans queue waited by
asking to be run again later; see "A job that waits is a row the clock sends" below. Having
a stopping worker give its delayed messages back was looked at and left: Celery has no
supported way to do it in a warm stop, and it would have fixed the first fault only.

Tests: `tests/test_production_clock.py`.

## A long book is made only on the owner's yes (25 December 2026)

**What happened.** *Os Maias* (211,819 words) came in with the overnight batch of
5 November 2026, fifteen classics one after another, and nobody weighed its length. It is
the fourth longest of the 119 sources on production, where the median published original
is about 63,600 words. Its B2 level was written on 24 and 25 December: 3,018 calls and
$6.59 of plan money for the book on production's ledger, the most of any book there, $3.57
of it the B2 alone, and about a sixth of one Codex account's week. A level is the whole
book written again, read by the judges and audited, so the price follows the length; per
word it cost what the other long books did (Les Trois Mousquetaires, 224,643 words, $5.43).
The owner, 25 December: "was os maias even worth it? ... it's big", then "yes, build the
limit, drop b1 for good".

**The rule.** A source of more than `LONG_BOOK_WORDS` words (120,000, a setting) gets no new
production unless the owner says yes for that book. `production.queue_production` is the one
place a production starts, and it refuses such a source unless it is called with
`long_book=True`. Only two callers pass it, both a person's act for one named book: the
tick "make this long book: N words (the limit is 120,000)" on the source's page, which
the form requires, and `produce --long-book`. Levels and translations are held alike.

**What runs by itself.** The factory starts nothing for a long book
(`productions/factory.py`): a book a reader opened is passed over
(`_take_own_opened_book`), one opened in another environment is not pulled (the export
listing carries `word_count`), and a text fetched for a want stays on the shelf
(`continue_production`, which logs an error once). Such a book takes none of the factory's
places (`_done`), and every tick's note on the dashboard ends with "Too long to start
without your yes:" and the books by name (`long_books_waiting`). Nothing is asked again and
again: the book waits until it is started by hand.

**What is not held.** Work already started is finished whatever the length, as under "only
started": a held production started again (`requeue_held`, the dashboard's "start held")
and a written translation sent through its editors (`check_translation`) both carry what
exists (`carried`), and the rule looks only at productions started from nothing. A
translation a reader orders through the product and the single buttons on an edition's page
are not productions and are not counted here; they show their own price.

**Counted on production, read only, before the change.** 18 of 119 sources are over the
limit, from Bleak House (353,347) down to Pride and Prejudice (121,668). Five productions
were under way on them and go on: Os Maias B2, the B1 of Great Expectations, of Les Trois
Mousquetaires and of Vingt mille lieues sous les mers, and the Spanish translation of
Buddenbrooks. No opened book and no fetched text was waiting.

**Os Maias.** Its B2, in its checks that day, is finished off and no B1 is made (the owner's word). Nothing records
"never" for one level of one book; the limit is what keeps a B1 from being ordered by
anything but the owner.

Tests: `test_a_long_book_is_started_only_on_the_owners_yes`,
`test_a_book_at_the_limit_is_started_like_any_other`,
`test_the_page_of_a_long_book_asks_for_the_yes_and_the_form_carries_it`,
`test_a_long_book_a_reader_opened_is_left_for_the_owner_and_the_next_one_is_made`,
`test_a_long_text_fetched_for_a_want_stays_on_the_shelf_and_holds_no_place`,
`test_a_long_book_opened_elsewhere_is_not_pulled`.

## A job that waits is a row the clock sends (25 December 2026)

**What was left.** After the clock took over the productions' ticks, five jobs on the plans
queue still waited in a worker's memory. Each has nothing to do yet and asks to be run again
later; Celery's retry after a delay is a message the worker that received it keeps until its
time, and a plans worker finishing its jobs at a release holds it for up to six hours
without running it. Nothing was lost or paid twice. The job started hours late.

| Job | Why it waits | How long |
| --- | --- | --- |
| `check_source_text` | the book's other jobs are at work; or the plan is used up or paused | 60 s; 15 minutes |
| `analyze_edition_chapters` | another worker still holds the reading (`AnalysisBusy`) | 30 s, 25 times |
| `adjudicate_sentence_alignment`, `adjudicate_joined_alignment` | the plan refused | 30 minutes, 96 times |
| `poll_ai_alignment_batch` | the Batch is not finished (where a Batch is used) | `OPENAI_BATCH_POLL_SECONDS`, 1,500 times |

This is not the fix of 24 December undone. That one keeps a job that is *running* in an
earlier release's worker until it ends, and it is what made these waits long: before it the
earlier worker was removed and every message it held went back to the queue at once.

**What it is now.** The wait is written down: `jobs/waiting.py`, `run_again(task, args,
seconds=...)`, one row in `catalog_waitingjob` (`WaitingJob`: the task's name, its arguments,
when it is due, how often it has waited). The job then ends. The clock (`manage.py
production_clock`) sends every row that is due, every thirty seconds, under the task's name,
so the routes send it to its queue, and removes it in the same transaction.

- One row for a job and its arguments (`one_wait_for_a_job`): two copies of a job that both
  ask to wait are sent once.
- The count of waits travels with the message (`retries`), so a task's `max_retries` holds
  as before: past them the cause is raised and the job fails.
- If the queue is away the rows stay and go with the next round.
- When the clock is down the quarter-hour pass sends what is overdue by ten minutes
  (`waiting.OVERDUE`) with the productions' ticks, and logs the error.
- A wait is now between its length and thirty seconds more.

**It cannot come back unnoticed.** `tests/test_waiting_jobs.py` reads every task that can be
sent to the plans queue and fails when one calls `retry`, sets `autoretry_for`, or is sent
anywhere in `src/` with a `countdown` or an `eta`. Jobs on the other queues keep their
delayed retries: their workers are replaced at once at a release and the messages go back
to the queue.

Tests: `tests/test_waiting_jobs.py`, and the tests of the four jobs
(`test_source_check.py`, `test_sentence_adjudication.py`, `test_joined_adjudication.py`).

## A book's guide is made from its words and stays up while it is rewritten (25 December 2026)

**What was wrong.** On 25 December 17 of the 40 approved guides answered 404, *Great
Expectations* among them. A guide was shown only while a stamp of the edition held, and the
stamp counted things that are not the book: the chapters' database ids and titles, the
source hash, the number that rises with every write to a paragraph row (alignment writes
too), the keys of the chapter recaps and the name of the model. Moving 56 originals to
working copies that day and reading their chapters again changed all of these and not one
word. Each hidden guide was then written again; *Boule de Suif* three times.

**The rule now** (`extras/book_summaries.py`).

- The key of a guide (`stamps`) is the text of the edition's paragraphs, chapter by chapter
  in order, with the prompt version `VERSION` and the language. Nothing else. The database
  hashes the paragraphs, so no prose is loaded.
- An approved guide is shown as long as the edition has the chapters it had when the guide
  was approved (`CHAPTERS`, the list kept beside the page). Changed words inside those
  chapters queue a new guide and the old one stays up until the new one is approved.
- When the list of chapters changes, the guide is hidden until its successor is approved:
  its links would open other chapters. The successor reuses every paid answer whose
  evidence reads the same.
- Another model does not make a guide stale. A new prompt version does.

Tests: `tests/catalog/test_book_summaries.py`
(`test_same_words_keep_the_guide_whatever_else_changes`, and the renumbering test).

## Books brought in for the shelf alone (25 December 2026)

**Why.** The owner wants the shelf wide before it is deep: many short, well-known
originals on the shelf and in the sitemap, and money spent only on the ones readers
come for. Measured on production the same day, the two-judge level reading is nearly
all of what a bare original costs (31 to 41 cents per 100,000 words on four books),
the source check about 5 cents a book, summaries about a dollar for the whole
library.

**What it is.** A queue with the goal "Bring books into Studio" can be brought in
(`book_queues.bring_in`, the button on the queue's page, `manage.py book_queue
bring-in`). Each book is reserved with Almonium, which picks the original's best free
text and checks the rights, and is fetched as a source ingest marked
`SourceDownload.shelf_only`:

- it goes to the shelf as it arrives, as a reader-opened book does
  (`publishing.gate.publishes_as_arrived`), with the stand-in level
  `gate.PROVISIONAL_LEVEL` sent as provisional;
- no level is judged, no source check asked at import (`sources/tasks.py`,
  `process_normalized_edition`), no summary, adaptation or translation made;
- the factory never takes it: `start_live_levels` and `promotion.awaiting_levels`
  read `SourceDownload.live` only;
- `book_queues.BRING_IN_AT_ONCE` = 25 downloads a call.

**What is given up.** A shelf-only book keeps whatever its library file carries that
is not the author's (publisher pages, an editor's preface) until a production is
started for it, because the source check is what takes those out. The rights of the
work itself are checked by Almonium before the text is fetched and again at
publication; an editor's or translator's text inside the file is not.

**Making more of one.** An ordinary production. It asks the source check before
anything is paid (`production.py`), judges the level, and the judged level replaces
the stand-in (`release_state.rated_since_arrival`).

Tests: `tests/catalog/test_book_queues.py` (bringing in, the limit, refusals kept, a
failed ask tried again), `tests/catalog/test_source_ingests.py` (the gate, no source
check, not the factory's).

## A translated book gets its guide in that language (25 December 2026)

The owner asked whether a guide is translated when its book is; it was not, and he asked
for it. The guide of the original is the only one written from the book. Each of our own
translations of that book (`machine_translation`, parallel to the original, published)
gets that same guide rendered in its language. A human translation that stands by itself
gets none: its chapters are not the original's.

**How it is made** (`extras/book_summaries.py`, `render`; prompts in `ai/book_summary.py`).

- The translator is given the approved guide, the two language codes and the translated
  edition's title, never the book. Chapters go in batches of `BATCH` (32), the overview
  (nutshell, the two retellings, the ending, characters, themes) in one call.
- An independent reading checks the translation against the guide
  (`TRANSLATION_REVIEW`), and a refusal is repaired by patch and read again, up to
  `MAX_REPAIRS` (2) times, exactly as for the original. An unapproved translation is never
  shown.
- The chapter links are the guide's own: a parallel translation has the original's
  chapters under the same numbers. A translation that lacks one of them waits.

**When it is made again.** Its key is the guide it renders, the language and the edition's
title (`keys`, version `TRANSLATION`). The words of the translated book are not in it. A
new guide of the original with the same wording makes nothing; one changed paragraph pays
for the overview call and its check, and the chapter batches come from the ledger. A
translation is only made from a guide that is the one for the original's present words, so
a guide about to be replaced is not translated twice.

**When it is shown.** While the original's guide is shown and the translated edition has
the chapters it had at approval. Like the original's, it stays up while its successor is
written.

**Order of work.** Up to twelve summary jobs run side by side (`book_summaries.AT_ONCE`; one
until 25 December 2026 evening, three for an hour after). Translations of approved guides come before the next original, so
a book is finished in its languages first. A finished job, an original's as much as a
translation's, starts the next at once instead of at the quarter hour; a job held because
the plan has no room starts nothing, and the quarter-hour pass tries again.

*Why three, measured on production that evening:* a job takes 2.9 minutes at the median, and
an original was started only by the quarter-hour pass, so the plan stood idle twelve minutes
in fifteen. 149 of 194 published originals had no summary for their present words (147 never
tried), while one Claude account had used 3% of its week and the other 67%. The servers do
not limit this job: it is a conversation with Claude. What limits it is the plan.

*Why twelve, an hour later:* with three at once the servers stood at 9% and 45% busy and the
book-job queue was empty, and the owner asked for the summaries to take all there is. Three
jobs had filled 8% of one account's five-hour window in 45 minutes, so about six fill an
account and twelve are more than the two accounts carry: the plan decides, not the number.
An account whose window or week is full is passed over, and a job the plan refuses is held
for the quarter-hour pass. One pass now starts all the free places in a single reading of
the books (it took eight seconds a job before) and writes down how many it left waiting, which
the dashboard shows ("Queues"). The levels and translations draw on the same Claude windows.

**What waits is shown (25 December 2026).** The owner had not known the summaries had a queue.
The dashboard's "Queues" panel shows three things (`jobs/queues.py`, `QueueSeen`): each queue
the workers take from, read from the queue by the clock; the runs queued and running by step
of a book, with those marked running that nothing has touched for an hour; and work that a
pass of its own starts a few at a time, which is in no queue and so is counted by the pass
(`record_backlog`). Work of that last kind must report itself, or it waits unseen.

**No share of a plan's week is kept back (25 December 2026).** `FACTORY_RESERVE_PERCENT` was
15 since the factory was built (section 16): the factory started no book, and from 24
December no summary was written, on an account with 15% or less of its week left, "for the
owner's own work". The owner had not known of it and refused it: "summaries shouldn't look at
reserve percent, nobody should, I should do it manually". The summaries no longer read it
(`available_accounts`: any open account whose week is not used up), and its default is 0, so
the factory holds back only when a plan is spent. The setting stays for whoever sets it. An
account to be left alone is paused on the dashboard. The factory itself is paused on
production (its dashboard switch; it was never started there) and does not read the wanted
queue there (`FACTORY_WANTED_QUEUE` false).

**A job a release killed is taken up after ten minutes** (`LEASE`, was two hours). A
running summary job touches its run every minute, so ten silent minutes mean its worker is
gone. On 25 December a release removed the worker three minutes into a guide and nothing
else could start until the two hours were over.

**What the product reads.** `GET /internal/book-summaries/` lists each original's guide
with `translations` (edition, language, hash, chapter count) nested in it;
`GET /internal/book-summaries/<work>/?language=fr` is the translated page.

Tests: `tests/catalog/test_book_summaries.py`
(`test_a_translation_gets_the_approved_guide_in_its_language`,
`test_a_refused_translation_is_repaired_and_never_shown_unchecked`,
`test_a_translation_without_the_guides_chapters_waits`).

## A scene break is shown in every edition, and is never written into a translation (25 December 2026)

**What a scene break is.** The place inside a chapter where the story moves on in time or
place: in Buddenbrooks, Tony is welcomed home in the evening, and after the break "Tony
schlief fest und gut die erste Nacht". The import keeps one as a block of its own with no
text (`BlockType.SEPARATOR`), made from a rule in the source file (`<hr>`, TEI `milestone`
and `space`).

**What was found.** The owner asked which five paragraphs of Buddenbrooks its Spanish
translation lacked (3,466 blocks against 3,471): four scene breaks and the publisher's logo
after "Ende", no words. Counted on production: the 119 originals hold 906 breaks in 52
books; no translation held one (2,912 absent from 191 translations of 59 books), because a
translation is made of what was translated (`ai_translation._chapters_to_translate` leaves
out a block without text) and two editions side by side show only the paragraphs both hold
(`parallel_content.inherited_pairs`). The web reader drew even an original's break as a
transparent rule one pixel high: the gap across it was 17 px against 16 px between
paragraphs. Pictures are in no page at all (the backend leaves `image` blocks out).

**The owner's decisions.** A break is shown as a centred mark; pictures stay hidden for now.
He asked how breaks of other forms are caught, and for a clean way that keeps them away
from the models and ends the mismatch of counts.

**The rule.** The break is the original's. Nothing that asks a model is given it, and a
translation does not store it: every fingerprint a finished edition's alignment, word list
and analyses are filed under takes in the edition's blocks (`_edition_content_hash`,
`lexical_input_hash`, `chapter_analysis.chapter_hash`), so a block added to the 191 finished
translations would have put that work out of date; `sources/image_cleanup.py` shows what
carrying it over takes. The served page takes the breaks from the original instead
(`publishing/scene_breaks.py`): `with_breaks` for an edition's own page
(`/public/editions/<slug>/blocks/`) and `pair_with_breaks` for two editions side by side
(`…/parallel/<other>/`). Each break the page lacks is put after the paragraph it follows in
the original, found by the group the two paragraphs share (`align_group`), never by a
number; a chapter that opens with a break gets it before its first paragraph; a break in a
chapter the edition has nothing of is left out. A level copies its source's breaks, holds
them, and is served them once. The backend's stored pages are asked for again when a page
is opened (`BookTextCopies`), so no edition is published again for it.

**Counting.** A translation is therefore complete when it has every block of its source
that has words; blocks without text are not expected in it. Compare
`blocks.exclude(text="")`, not `blocks.count()`.

**Proved before the release, read only, on production's text.** The rule places all 2,912
breaks and leaves none out; Buddenbrooks' four fall after the same paragraphs in the French
as in the German. The slowest edition took 2.4 seconds.

**The readers.** Web: `reader-text.less`, three centred marks with room around them, the
next paragraph flush (almonium-fe 971ff962). Mobile: the same in the reader's page style
(almonium-mobile 8f88b4e; e0f482b, which first carried it, was reverted).

**Only between two passages of text.** Sorted by where they stand, 304 of the 906 breaks
are between two paragraphs (29 books; *Le Grand Meaulnes* 64, *Lettres de mon moulin* 61,
*The Great Gatsby* 25). The rest separate nothing: 487 are the last thing in their chapter,
72 stand beside another break or a hidden picture, 21 are in front matter, 19 beside a
heading, 3 open a chapter. With a mark drawn, each of those would be a stray `* * *`. The
backend therefore writes a break into the page only when text stands on both sides of it
within the chapter (`PublishedBookContentService.SceneBreak`, almonium-be 9e7a043e). Studio
keeps and serves every break as the source has it.

**Breaks in other forms: measured, not changed yet.** 342 blocks of 18 originals are a
paragraph of marks and nothing else, which the import took for text and the translator was
sent: rows of asterisks (157: `* * * * *` 91, `*` 36, `* * *` 23, `***` 1, and the six rows
of *Through the Looking-Glass*), rows of dashes (140, 104 of them in *Der Golem*) and rows
of dots (44). The asterisks are breaks. The dashes and dots are the author's own line, a
pause or something left out, and one of the marks-only paragraphs is speech (`—¡…!`). A gap
made of an empty paragraph is dropped at import and was not counted. Turning the stored
ones into breaks changes text in finished originals and in everything made from them, and
the re-cut matches stored paragraphs to the file by their text (`recut._match`), so it is
its own piece of work.

Tests: `tests/catalog/test_scene_breaks.py`.

## A worker's places follow its server's load (25 December 2026)

The owner asked how one server could be loaded and the other not ("we don't have a proper
load balancing"), did not want places moved by hand again, and is considering a third server.
At 13:52 Kyiv time andromeda stood at a load of 28 on four cores and the first server at 6.
The queue gives a job to whoever has a free place, and the places were fixed numbers that knew
nothing of what else a server does: andromeda's database, website and dictionary passes, and
after each release a second set of book workers finishing their jobs.

- **The rule** (`jobs/places.py`, `PLACES_BY_LOAD`). Every worker reads the processor and the
  memory of the server it is on every fifteen seconds (`LOOK_EVERY_SECONDS`), over the last
  thirty (`MEASURED_OVER_SECONDS`). It opens a place when all of its places are taken, the
  processor is under 75% busy (`ROOM_BELOW`) and over 4 GB are free
  (`MEMORY_FOR_ONE_MORE_GB`); two at a time under 50% (`PLENTY_BELOW`). Over 85%
  (`CROWDED_ABOVE`) or under 3 GB (`MEMORY_KEPT_GB`) it closes its empty places and then a
  quarter of the rest at a time, never under two (`FEWEST_PLACES`). Its container's memory
  limit is read the same way (70% and 85%). It starts with four (`PLACES_AT_START`).
- **One rule, no numbers per server.** A new server finds its own number of places. The
  numbers in `almonium-infra` are caps: 20 book jobs, 24 questions, 3 general jobs, 3
  alignments, the same on both servers.
- **No job is stopped, and none moves.** A crowded server takes nothing new until jobs end;
  with book jobs that can take an hour. What a job will cost is not known beforehand.
- **Sentence alignment runs on the first server too.** 37 pairs were waiting behind one place
  on andromeda. Each run is claimed by one worker, so several at once are safe.
- **Not covered:** a reader's word and a reader's import keep fixed places. A job on the first
  server still works andromeda's database, and andromeda's workers cannot go under two, so if
  the database alone fills andromeda this rule cannot help it.
- Tried with a real worker on a scratch queue of 140 four-second jobs, the load given by hand:
  4 to 12 places with room, down to 2 when crowded, back to work after its connection was cut,
  and no job cut off when it was told to stop. The lost connection had two jobs run twice, as
  it always has: the queue gives out again what was not yet acknowledged.

## A row of marks is a scene break or a dotted line, and the translator is not shown it (25 December 2026)

**What was found.** Beside the breaks a source rules (`<hr>`), 340 paragraphs of 18
originals are a row of marks and nothing else, which the import took for text: asterisks
(157: `* * * * *` 91, `*` 36, `* * *` 23), dashes (140: *Der Golem* 104, *Törleß* 36) and
dots (43). Read in their places, the asterisks and the dashes are scene breaks; German
editions set a row of dashes where others set asterisks. The dots are the author's own
line, a silence or time that passes: 31 of them stand between the lines shouted across the
cavern in *Voyage au centre de la terre*, where a scene break between every two lines would
be wrong. Every level and translation held a copy (442 and 896), identical to the
original's in each case, so the translator had been sent them and had done no harm.

**The owner's decisions.** Two standard marks; a filter so that the translator is not sent
punctuation; and no fingerprint of a finished book may move, so that nothing is paid for
again.

**The rule** (`ingest/mark_rows.py`). A paragraph made of one kind of mark with spaces
between is a mark: asterisks or dashes are the scene break (`BREAK`), dots are the dotted
line (`DOTS`). Dashes need three and dots five, since a lone `—` or `…` is a reply nobody
spoke; two kinds of mark together are speech (`—¡…!`). A row inside a poem or a heading is
left alone (`ROW_TYPES`): the four three-line rows of dots in *Le Mystère de la chambre
jaune* were imported as stanzas and stay text.

- **A new book** is written that way at import (`BlockBuilder.add`): the row becomes a
  break with no text (`BlockType.SEPARATOR`), a row of dots with `attributes.mark = "dots"`.
  No model is given a block without text, and a translation is served its original's
  breaks, so nothing more is needed for it.
- **A book made before** keeps its paragraphs. Its page is given the mark when it is served
  (`publishing/scene_breaks.py`: `with_marks`, `pair_with_marks`), in the original, in every
  level and in every translation; a pair is a break only when both sides are a row of
  marks. A dotted line is served as a break with `mark: "dots"`.
- **The translator** is not shown a row of marks (`ai_translation._shown_to_the_translator`)
  and the row is copied into its answer where the source has it (`_copy_mark_rows`). The
  chapter is still found by all of its blocks: `_chapter_request`, the manifest's
  `block_ids` and the run's `input_hash` are computed as before, so a chapter paid for when
  the row was sent is the same chapter and is not asked again, and an answer that holds the
  row is used as it came.
- **A re-cut** leaves a stored row of marks where it is (`recut._textless`), though the
  file's line now reads as a break and has no text to match it by.

**What does not move.** No stored block is changed, added or removed in any existing
edition, so `_edition_content_hash`, `lexical_input_hash`, `chapter_analysis.chapter_hash`,
a translation's `source_sha256` and `publishing.sync.compute_fingerprint` are what they
were. The import's version (`INGEST_VERSION`) is new, as after every change to the import;
nothing is imported again for that.

**What is left.** A new level of one of the 18 books is still sent their rows of marks,
a few characters in a chapter's request; the level writer has no filter.

**The readers.** The backend draws `<hr class="dots">` for a dotted line and one mark where
two stand together (almonium-be `PublishedBookContentService.SceneBreak`); web
`reader-text.less` (almonium-fe 44ce31e2) and mobile (almonium-mobile 8f88b4e) draw nine
centred dots.

Tests: `tests/test_mark_rows.py`, `tests/catalog/test_scene_breaks.py`,
`tests/catalog/test_ai_translation.py` (`test_a_row_of_marks_is_not_shown_to_the_translator_and_is_copied_as_it_stands`,
`test_an_answer_from_when_the_row_was_sent_still_stands`), `tests/catalog/test_recut.py`.

## A level waits for its meaning check (25 December 2026)

*Hemsöborna* B2 was published at 14:12 Kyiv time while its meaning check was still reading it.
The check then found 15 serious places, five of them page numbers of an older copy of the
original in the middle of a sentence ("och 11 spröda, torkade skorpor"). The publishing gate
asked a level for its difficulty alone: a production signs a level off only after both gates,
but this one's text had been changed since (the lost passages put back), and nothing asked for
the check of the new text. The owner: yes, Studio should wait for a running or outdated check.

- **The gate** (`publishing/gate.py`, `meaning_check_blocker`, asked last by
  `publication_blocker`). A level that is not published yet goes to readers only when both
  auditors have read its text as it stands and no serious finding is open, as a translation
  already did (`translation_blocker`). It holds for the sweep and for the button alike.
- **Nobody has to ask for the check** (`release_state.ask_for_missing_meaning_checks`, every
  quarter of an hour before the sweep publishes). A ready level that lacks only this has it
  queued; one that failed is logged as an error and asked for again after three hours
  (`MEANING_CHECK_REST`).
- **Not held:** what is published already, whose text may be corrected in place while the check
  reads it again; a reading copy; an adaptation made elsewhere, which has no target. On the
  day of the change one level was ready and unpublished.
- **A level brought over from another Studio waits too** (the same evening). It was let through
  at first as "judged where it was made", by its `promoted_from`. That mark stays for good, and
  151 of the 164 levels carry it: *Hemsöborna* B1, brought over in November and rewritten here,
  was published eight minutes into its check. No other unpublished level was ready.
- **Page numbers.** Every level and translation was compared with its original for bare numbers
  the original does not have: only *Hemsöborna* had page numbers, five in B2 and three in B1.
## A verdict read in other windows does not fail the book (25 December 2026)

Found when the reading-copy label came off 33 published levels (the owner: "do the 29
originals and the levels that lose nothing"). Three of them could not be assessed: *Ein
Hungerkünstler* B2, *The Age of Innocence* B2 and *Vingt mille lieues sous les mers* B2.
Each run failed with "The judges read a chapter in other windows than its plan".

**What happened.** A level's analysis is the judges' verdicts, chapter by chapter, laid on
the analysis's plan window by window (`chapter_analysis._read_with_judges`,
`window_results`). A verdict kept for a chapter over a small edit is found by the chapter
and its words (`adaptation_wording._readings`), whatever windows it was read in. Four
chapters in those three levels had such a verdict read in two windows (October and
November 2026) and are one window today (18,585 to 23,418 bytes against
`window_bytes` 24,000). Two readings cannot be laid on one window, so the run refused,
and one chapter held the assessment of its whole book: 1, 12 and 41 chapters stayed out
of date.

**The rule.** A kept verdict stands only when it was read in as many windows as the text
is cut into today (`judge_verdicts`). Otherwise that chapter alone is read again, in
today's windows; a window whose own reading is in the ledger is still found there
(`pilot_difficulty._stored`). Laying a verdict cut otherwise on the plan would need the
projections to weigh readings that are not the plan's windows, and was not built for four
chapters. Test:
`test_a_verdict_read_in_other_windows_than_the_chapter_has_today_does_not_fail_the_book`.

## A correction that repeats its own words is no correction (25 December 2026)

**What happened.** The B2 of Os Maias was held at 13:51 UTC after its third fidelity
audit: "'settle' kept breaking: ValueError: The revised text is unchanged." Of its 1,464
open findings two were corrections both auditors stood behind. One asked for "Estava
vingado, e isso dava-lhe um prazer delicioso" to be replaced by the same words. Written
in, it left its paragraph as it was; a revision refuses a text that is unchanged
(`text_revisions._record_block_revision`); the refusal undid the whole step, the good
correction beside it included, three times, and the book was held as broken.

**The rule.** A finding writes a correction only when it names words other than those it
is about (`TextQualityFinding.writes_a_correction`); every place that picks corrections to
write in asks that (`findings.apply_fidelity_findings`, `production._settle`, the
translation's corrections step, the counts on the audit's page). One that repeats its
words is a finding without a replacement, and is treated as those are: both auditors
behind it, its paragraph goes to the adapter to be rewritten for its meaning. A paragraph
that several corrections together would leave reading as it does has nothing written and
its findings stay open, and a step that wrote nothing uses no round and goes on to the
rewriting. Only the part is refused; the book goes on.

Tests: `test_a_suggestion_that_repeats_the_words_it_is_about_is_no_correction`
(`tests/catalog/test_adaptation_floor.py`),
`test_corrections_that_change_nothing_do_not_hold_the_book_or_use_a_round`
(`tests/catalog/test_production.py`).

## A chapter too long to rewrite whole gets more rounds by paragraph (25 December 2026)

**What happened.** The B1 of *Hemsöborna* was recorded as not reached: "Chapter(s) 2, 3 still
read above B1 after the cited paragraphs and the whole chapter were each rewritten once."
Neither had been rewritten whole. A whole chapter is written again in one call of at most
100 blocks or 40,000 characters (`adaptation.MAX_BLOCKS`, `MAX_CHARS`); these have 150 and
196 blocks. The refusal was written down as a try. Where the refusal came on the last pass
the book was held, "cannot be rewritten whole", for a person nobody sends; where it came on
an earlier one the level was dropped with a reason that was not true. B1 of *The Memoirs of
Sherlock Holmes*, *La Dame aux camélias*, *The Great Gatsby* and *Cuentos de amor de locura y
de muerte* are held so, and long chapters were among those that closed the B1 of *Jane Eyre*,
*Le Fantôme de l'Opéra*, *Au Bonheur des Dames* and *A Pál utcai fiúk*.

**The measure.** Rewriting only the cited paragraphs works on a chapter of any length, and
goes on working when it is done again: a production is given one such round, *Hemsöborna* had
two in two productions, and each brought one more of its four chapters down to B1.

**The rule.** A chapter that does not fit one call (`adaptation.fits_one_pilot`) has its cited
paragraphs rewritten once, as every chapter does, and then up to `production.MORE_ROUNDS = 3`
more times, each time those the judges cite in the text as it then stands. The chapter was not cut in parts to be rewritten whole: most of it reads at the level already,
and a rewrite would put that back in question, with its meaning check.

**No early end.** For its first three hours the rule ended the rounds after one that left as
many sections above the level and as many paragraphs cited. It closed the B1 of *Cuentos de
amor de locura y de muerte* after one round each on two chapters (13 cited to 14, 41 to 48).
*Hemsöborna*'s own third chapter had gone from 12 cited to 18, with the same section above,
and its next round brought it down: the judge cites about as many paragraphs as it is asked
for, and the count says nothing about the next round. The limit alone ends them.

What is recorded says what was done, with the rounds each long chapter had. A record from
before this day that says "chapter" for a long one is not believed, so a production still
under way gives it its rounds.

**Short chapters too (the same evening).** A chapter that fits one call had its cited
paragraphs rewritten once and then itself whole, once, and no more. *La Dame aux camélias*
showed the difference: with the new rounds five of its six long chapters came down to B1, and
all six of its short ones that needed work stayed above, so the B1 was closed with seven
chapters above and five allowed. Now a short chapter also gets up to `MORE_ROUNDS` more rounds
by paragraph, after its rewrite whole, in every book. A round in which nothing changed ends the
chapter's tries: the next would read the same text. The record names every chapter with its
rounds and says which were also rewritten whole. A level closed under the older rule is not
opened by itself; a book taken up again gets the rounds it did not have.

Tests: `test_a_chapter_too_long_to_rewrite_whole_has_its_paragraphs_rewritten_in_more_rounds`
and the six after it (`tests/catalog/test_production.py`).

## One round of corrections does everything it can (25 December 2026)

**What happened.** The B1 of *The Great Gatsby* was held with 37 serious findings both auditors
stand behind. Its `SETTLE_ROUNDS = 5` had written in 58, 18, 7, 1 and 1 corrections, and not one
paragraph had been rewritten: the findings that name no replacement went to the adapter only
in a round whose reading brought no correction at all, and every reading brought one. *Iracema*
B1 was held the same way with six, and five more books ran out of rounds with some left.

**The rule.** A round writes in the corrections that name their replacement and, in the same
round, has the paragraphs of the other agreed findings rewritten (`production._settle`). The
auditors then read both. The rest stands: a paragraph is rewritten once for its serious
findings and once for its minor ones, and minor findings alone do not use the last round. A
finding that can be written in only after the corrections beside it waits for the next round.
Translations did both within one reading already (`production._corrections`).

Tests: `test_one_round_writes_in_corrections_and_rewrites_the_other_paragraphs` and the two
after it (`tests/catalog/test_production.py`).

## What a plan call costs, measured again (25 December 2026)

A call on a flat-rate plan is stored at its list price times the plan's share
(`pricing.PLAN_SHARE_OF_LIST`). The shares had been 0.05 for Claude and 0.08 for Codex and
Google, each read over a few hundred calls. Two months of stored calls beside the readings of
the plans' own meters give less: **0.03 for Claude, 0.06 for Codex, 0.03 for Google**. They
are still estimates: the meters move in whole points and also count what others use on an
account.

The stored costs were recalculated once, by migration 0100, on each database: every plan
call, and the totals an audit, a probe or a pilot wrote down for its page. Calls on an API key
are billed at list price and were left. Workers still finishing their jobs on the code before
the release go on writing at the old shares for a few hours. A share changed again needs such a
migration too. No reading is bought again for it: prices are no part of what a reading is
found by (`chapter_analysis.spec_identity`, `fidelity_audit._identity`). One place still
compared them: a reading of a book's chapters ordered before the release and ended after it was
kept and not filed (`refresh_projections`), and the B1 of *The Memoirs of Sherlock Holmes* and
of *Vingt mille lieues sous les mers* were held as unread within ten minutes. It compares the
identity now.

Not measured yet: Google's plan since the end of December, and the Claude account whose plan
changed on 25 December.

Test: `tests/test_plan_costs_migration.py`.

## A job whose worker stops is started again by itself (25 December 2026)

**What happened.** Thirty-three levels were given a fidelity check each, asked for on
their own and not by a production. A release stopped the workers under six of them. Each
run went on saying "running" for 78 minutes, until the checks were started by hand; the
janitor would have closed them as failed after two hours (`janitor.ABANDONED_AFTER`), and
closing is all it does. The check is taken up only when its run is queued
(`fidelity_audit.run_edition_audit`), so the message the queue gives out again after a
worker is lost finds it running and does nothing. Nine other kinds of job are written the
same way. Inside a production the step notices a silent job after half an hour
(`production.STALL`) and starts it again; a job nobody's step is waiting for had no one.

**The rule.** A long job says that it lives, and one that stops saying so is started
again, whoever asked for it (`jobs/watch.py`, `watched`, put around the job's work in its
task):

- While it works the job touches its run once a minute (`watch.BEAT`) and moves forward a
  note for the clock: a `WaitingJob` of its own that says "send this job again in five
  minutes" (`watch.SILENT`). A job that ends, well or badly, removes the note. A job that
  stops without ending leaves it, and the clock (`manage.py production_clock`) sends the
  job again five minutes after its last sign of life. Nothing depends on the queue giving
  the message out again.
- The job that arrives looks at its run. Running and silent for `SILENT`: the worker is
  gone, the run is put back to "queued" and the job takes it up the usual way. Running and
  touched since: it is another worker's, or was a moment ago; the job leaves it and the
  note brings it back in five minutes.
- What the stopped worker had paid for is found again by its content, as after any
  failure: the windows, paragraphs and chapters already answered are not asked twice. A
  call that was under way when the worker stopped has no stored answer and is made again.
- A run is taken back three times (`watch.TAKEN_BACK_AT_MOST`). After that it is closed
  with the janitor's words ("Left behind ... It was started again 3 times and its worker
  stopped each time."): a job that takes its worker down every time, by running out of
  memory for instance, must not be started for ever.

**Which jobs.** The fidelity check of an edition, a level's probe, pilot and writing, the
modernisation advice, the guide, the cast, the glosses, the reader's notes and the title
page in translation, the source check and the offline sentence pairing take their run back
as above. Four decide by a rule of their own whether a running run is theirs and are only
sent again: the chapter assessment (its ten-minute lease,
`chapter_analysis.LEASE_DURATION`), the reading of a translation, and the two sentence
adjudications, which keep no claim and ask only what is not paid. The reading of a
translation now says it lives once a minute and is taken over after five minutes of
silence (`translation_review.TAKEN_OVER_AFTER`; it was 45, `REVIEW_STALL`, which is still
how long a production waits before it starts one itself). A reading that finds its run in
other hands asks to be looked at again in five minutes (`watch.look_again`).

Not watched, each named with its reason in `tests/test_watched_jobs.py` (`NOT_WATCHED`):
a production's tick, the writing of a translation (its production starts it again after
`DIRECT_RUN_STALL`; what follows the writing must not be started by a job that only found
it busy), jobs that wait on a Batch at the provider, a question (it has a claim of its
own), the cover, and a reader's upload metadata. A new job that can go to the plans queue
fails that test until it is watched or named there.

The janitor stays as it is, for what no note brings back. `production._left` stays too;
it now finds little to do.

Tests: `tests/test_watched_jobs.py`.

## Every chapter has a name (25 December 2026)

**What happened.** Forty-eight originals had story chapters without a title. About thirty were
cut by size, which is by design. In eighteen the file had the names and the import did not
read them:

- Sixteen were Wikisource books kept as one page a chapter. The exporter writes the page's
  name into the book's list of contents (`nav.xhtml`, `toc.ncx`) and seldom into the page;
  the import opened the file with `ignore_ncx` and named a chapter only by a heading
  element. *Senhora* had "Capítulo II" nowhere in its text. *Through the Looking-Glass* had
  "CHAPTER II." and "THE GARDEN OF LIVE FLOWERS." as two paragraphs. The Italian books
  were worse: every text there is wrapped in `class="testi letteratura"`, the marker rule
  matched "letter" inside "letteratura", and each chapter came in as one block of up to
  48,000 characters with its name glued to its first word. The Greek book began every
  chapter with the wiki's bar of author and neighbouring chapters. *Memórias Póstumas de
  Brás Cubas* began with 160 chapters of two words each: the wiki's list of chapters.
  *Triste Fim de Policarpo Quaresma* came in as 5 chapters for 15, because a long file that
  opens in prose was taken for the tail of the file before it, a rule made for Gutenberg.
- *Effi Briest* and *Der Tod in Venedig* are Gutenberg books made from plain text.
  "Erstes Kapitel" is a paragraph there, the import knew chapter labels only with a
  numeral, found none and cut by size: 29 and 9 untitled parts for 36 and 5 chapters.

**The rules, at import.**

- A Wikisource page is given a heading (`ingest/wikisource.py`, `name_chapters`): its own
  opening lines where they are the chapter's name (they spell the name in the list of
  contents; or a chapter's number over that name, joined: "CHAPTER II. THE GARDEN OF LIVE
  FLOWERS."; or a chapter's number alone), else the name from the list of contents
  (`contents_names`). A page that opens with a heading is left alone.
- What the wiki shows around a text is dropped (`FURNITURE_CLASSES`, `FURNITURE_IDS`), and
  so are the lines that are links to the book's other files, with the heading over them
  (`drop_chapter_lists`, `LINKED_SHARE = 0.5`).
- A Wikisource file never goes on into the next one (`page_a_file` in `ingest/epub.py`).
- A class or type name says a marker only as a word of its own (`common.has_marker`).
- A paragraph that is a chapter numbered in words starts a chapter (`chapter_split.py`,
  `SPELLED_LABEL`: German, French, Spanish, Portuguese, Italian, English), in a document
  that has no other mark of a chapter. Where there are headings they decide: Germinal's
  "Deuxième Partie" stands over an `<h2>` "I".
- Chapters that still arrive without a name, and were not cut by size, are written to the
  log as an error and kept as a notice on the edition (`chapters_without_a_name`,
  `ingest/source.py`). The book is not held.

**Books already imported** (`manage.py reread_source`, `sources/reread.py`). The stored file
is read with today's rules and compared with what is stored:

- *afresh*: a book nothing was made from (brought in for the shelf, no level, no
  translation, only the free steps run) has its import and the free steps run again.
- *names*: the same paragraphs in the same chapters, some of them stored without a name
  the file has. The name is recorded in `Chapter.found_title`. The stored `title` and
  every block stay: the chapter's readings (`chapter_analysis.chapter_hash`), a level's
  meaning check and the cast are filed under fingerprints that take the title in.
- *recut* and *text*: the cut or the text reads differently now and the book has work made
  from it. Reported, never changed by this command.

**The name a reader is shown** (`publishing/chapter_names.py`), given as the chapters and
the text are served and never stored: the title; else `found_title` (a level is called what
its source is); else nothing for a later part of a chapter cut by size, whose row says
which part it is; else a part label the import kept as the chapter's first heading; else the
book's title for the pages before the story and for a book that is one text, "Notes" for
the pages after it; else "Chapter 7" in the book's language (`CHAPTER`, `NOTES`: one entry
for every language a book can be in, which a test holds). The opening lines that spell a
chapter's name are not served a second time under it (`without_the_name_twice`).

**A book whose import found no chapter is cut as it is handed out (25 December 2026).**
*Replaced the same day by the section after this one: the books are stored in their chapters
now and `publishing/served_chapters.py` is removed. Kept for the reasoning and the mistake in
it.*
*Effi Briest* and *Der Tod in Venedig* cannot be re-cut by `recut_source`: their stored text
was respelled to today's German after import, and the re-cut finds a paragraph by its exact
words (1,125 of 1,801 found). A re-cut by place would have found them, and would have cost
far more than the chapters' assessments: a re-cut deletes the stored chapters, and the
meaning check of the level, the review of four translations, the guide, the chapter
assessments and 11,027 sentence links of *Effi Briest* alone are filed under them. The owner
asked for the fix without paying again.

So the stored pieces stay, and `publishing/served_chapters.py` cuts the book as it is served.
The rule names no book: where no stored chapter of the original has a title or a
`found_title` and its text holds two or more paragraphs that are a chapter line by
`chapter_split.SPELLED_LABEL` ("Erstes Kapitel"), the reader's chapters are those lines.
Every edition of the book is cut at the same paragraphs, which a level and a translation
hold under the original's block ids, and each is named by its own line ("Chapter One",
"Розділ перший"). An edition that lacks one of the paragraphs is served as stored. On
production the rule finds the eleven editions of these two books and no other (692
published editions read): *Effi Briest* in 36 chapters for 29 pieces, *Der Tod in Venedig*
in 5 for 9.

What is kept by stored piece is handed to the chapter that holds most of its paragraphs
(paragraphs, not letters, so that a translation is cut and linked exactly as its original):

| Route | What a served chapter is given |
|---|---|
| `chapters/` | the level of the piece it mostly lies in; the description of each stretch that mostly lies in it (a chapter no stretch mostly lies in has none); no `part` |
| `blocks/`, `parallel/` | `chapter`, `chapter_title` and `front` of the served chapter; the line itself is left out, as any opening line that spells the title is |
| `chapters/N/vocabulary/` | the words of the pieces it lies in whose kept sentence stands in it |
| `characters/?through=N`, the cast on a page | who was met in the stored pieces wholly read by then, never more |
| `chapter-sequences/` | the served numbers |
| the guide (`book_summaries.published`) | `chapterCount` of the served chapters; each recap linked to the chapter that holds most of its piece, the recaps of one chapter joined, since a link names a chapter once |
| `public/examples/` | `chapterSequence` of the served chapter (`served_places`, which reads the chapter lines and not the book) |
| publication | `chapterCount` of the served chapters |

Nothing is written and no model is asked. The descriptions are of stretches of text, as the
contract with the product says, so one may speak of the pages just before its chapter. A
`found_title` given to any stored chapter of such a book ends the cut, because the stored
chapters then count as the book's own.

**A book stored in pieces is cut at its chapters for good, by paragraph (25 December 2026).**
The owner refused the cut made while serving on principle: the book stayed stored in the old
pieces with a layer over them. The section above was also wrong about the price of a real cut.
It took the cost from `recut_source`, which deletes the chapters and loses what hangs on them.
Counted in the code, almost everything paid for a book is filed by paragraph, or by the book's
words in order, and stands when only the place a chapter begins moves:

| What | Filed by | Under a cut by paragraph |
|---|---|---|
| the text of a level or a translation, its sentences, findings | the paragraph (`block_id`, shared by every edition) | untouched; `updated_at` too |
| sentence links | the two paragraphs they join (`pair_hash`); the chapter is a label | the label is moved |
| sentence splitting, source check, pairing of two editions | block ids and words in order (`_edition_content_hash`) | untouched |
| meaning check of a level, review of a translation | each answer names its paragraphs; a finished check is found by a key over the chapters | the key is moved (`_carry_checks`), nothing is read again |
| whether a level holds its target | the judges' reading of its words | stands while no paragraph changes (below) |
| a chapter's level and description, their translations, a translation's level by chapter, the guide's recaps, the word lists | the chapter | made again |

`sources/chapter_lines.py` (`manage.py recut_at_chapter_lines <original> [--apply]`) does the
cut for a book the rule above finds (`chapter_lines()` there holds the rule now): in the original and every edition made from it the
chapters become rows, each named by its own line, with the ids they were handed out under, and
every paragraph is put into its chapter in order. It refuses a work with a job queued or
running, a light copy, and a book with chapters of its own. Without `--apply` everything is
done inside a transaction and taken back, and it says what would be asked again and the list
price. It stops by itself if the book's words or their order changed, a sentence link would be
lost, an edition's status moved, a finished check no longer stands, or a book could no longer
be published. The pieces, with what was said of each, are kept in the import run it records
(`summary.recut = "chapter-lines"`).

A level that held its target before the cut holds it after: `adaptation_quality` does not hold
a finished level back for the levels of its new chapters while its paragraphs are the ones
the run recorded (`passed_before_its_chapters_moved`). The judges passed those words; reading
them again in other stretches would put a paid verdict to the vote a second time. The chapters
are read again for what a reader is shown, and one changed paragraph ends the allowance, after
which the level is judged like any other.

On apply it queues, and nothing else: the chapter analysis of the original and of each level
(`queue_analysis`, which hands the descriptions to the translations when done), the level of
each translation (`translation_cefr.queue`; the one filed under the pieces' numbers is set
aside at once, or it would be shown on other chapters), and the local word lists. The guide's
timer makes the guide again, since its key holds the chapters' numbers. Rehearsed on
production: *Der Tod in Venedig* 5 editions, 45 pieces into 25 chapters, 1,148 sentence links
kept, $0.26 at list price; *Effi Briest* 6 editions, 174 pieces into 216 chapters, 11,387
links kept, $1.22; in both every page and chapter list was identical before and after, both
B2 levels stayed passed, and no review or meaning check was lost.

Both books were cut on production that day, and the layer that cut them while serving was
removed with every hook it had in the reader's routes, the guide, the examples and the
publication. A stored chapter is again the only chapter there is.

## One judge at the target is enough (25 December 2026)

The owner: "one of two judges is enough to pass review. We have lost a lot of paid-for work
already due to strict judging." Until today the stricter of the two level judges decided
everywhere a text was held to a target, and a chapter the two disagreed about passed only
while such chapters were a tenth of the book.

What it cost, counted on production that day from the judges' stored readings:

- *Sense and Sensibility* B1 was given up as "not reached" after 1,098 calls of rewriting and
  reading. 39 of its 50 chapters were read B1 by both judges. The other 11 were read B1 by
  Claude and B2 by GPT, ten of them B2 in all three of GPT's readings. GPT's B2 readings cite
  sentence shapes (unreal past, conditions, inverted order: 28% of its citations there, 3% in
  its own B1 readings); Claude names the same sentences and calls them B1. No rewrite moves
  that.
- 17 of the 39 level trials closed for their level were closed on chapters one judge had
  read at the target. Twelve of those books never had the level written.
- In all 81 chapters of unpublished and published levels where one judge held the target and
  the other did not, the two were exactly one level apart. Nothing two levels apart is let
  through by this rule today.

The rule now, in one place (`levels/pilot_difficulty.py`, `holds(assessment, target)` and
`lowest_reading(assessment)`): **a text holds its target when one judge reads it at the
target or below.** It is above the target only when every judge reads it above. Everything
that asks whether a text is at its level asks `holds`:

- **The book's gate** (`adaptation_quality._quality`). A body chapter counts as above
  (`adaptation_above_chapters`) only when every judge reads it above. A chapter one judge
  holds is listed in `adaptation_split_chapters` and never holds the book, however many
  there are: `SPLIT_CHAPTER_SHARE` (0.10) is removed. `ABOVE_CHAPTER_SHARE = 0.20` is
  unchanged and now counts only chapters every judge reads one level above; a chapter every
  judge reads two levels above still holds the book.
- **The production** (`productions/production.py`, `_mend`) rewrites only the chapters the
  gate lists as above, so a chapter one judge holds is no longer rewritten, read again and
  given up on.
- **The level trial** (`adaptation_floor.judged_pilot`, `_probe_reasons`). A sampled chapter
  one judge reads at the level is not sent back to the adapter and does not close the level.
  A result keeps both levels: `judge_max_level` (the stricter) and `judge_lowest_level`
  (the one that decides); a result stored before today has the first alone and is read as
  it was.
- **A chapter written again whole** (`adaptation_wording.revise_chapter`,
  `pilot_application.apply_pilot`) is applied when one judge reads the revision at the
  target. The modernisation check (`modernisation.py`) and `check_adaptation_wording` ask
  the same.
- **Readings carried over a small edit** (`adaptation_wording.carry_wording_forward`) are
  carried for every chapter that held its target, so a corrected phrase in a chapter one
  judge holds does not put it to the vote again. Only a chapter every judge read above is
  read again after an edit.

What does not change:

- **The level kept with a text is still the stricter judge's** (`max_level` in a panel's
  assessment, a chapter's stored level, evidence and description). What is *shown* on a
  chapter of a level moves toward the level the book was written for
  (`chapter_projections.shown_level`, `toward`): the target wherever the judges' readings
  reach it, and otherwise the reading nearest it, taken between the stored level and the
  lowest level any judge read the whole chapter at. A chapter of a B1 book read B1 and B2
  is shown as B1; a chapter of a B2 book read B1 and B2 is shown as B2, as it always was;
  a chapter every judge reads above the level is shown at the lower of their readings.
  It is never shown higher than it is stored. It is worked out when the chapters are
  served (`public_chapters.chapter_rows`, the field `cefrEstimate`) and on the Studio's
  page (`difficulty_panel._gate_level`), so no stored analysis is rewritten and nothing is
  read or translated again. An original's chapters are shown as before, at the stricter
  judge's level: an original's own level is drawn from them.

  The owner's words, in order, the same evening: "show the lower level instead of
  stricter", and two hours later, seeing what that did, "just make it gravitate towards
  the target level". The first was released as the lowest reading shown as it was (studio
  `2c5f543`): of the 4,114 chapters of the 148 published levels 389 changed, and 306 were
  then shown *below* their book's level where 52 had been (205 chapters of B2 books as
  B1, 37 of the 46 of *Adventures of Huckleberry Finn* B2; 47 chapters of B1 books as A2).
  A count made before that release had read `analysis_context` and missed the books whose
  analysis is found through `retained_projections`; it said 170. Count what is shown with
  `chapter_rows`. Under the rule as it stands, counted the same way before its release:
  143 chapters were shown above their book's level and 13 still are, each read above it by
  every judge; 52 are shown below it, the same 52 as before any of this; 130 published
  chapters differ from what was stored (119 of B1 books from B2 to B1, 11 of B2 books
  from C1 to B2), and 90 of the 605 chapters of the 16 levels in review.
- How often the judges read (`DIFFICULTY_READINGS`, three times each only where their first
  readings differ), what each is told (`WORDING_NOTE`, `FREQUENCY_NOTE`), and fidelity: a
  level still needs a clean meaning check.
- **Nothing reopens by itself.** A level recorded as not reached and a closed level trial
  stay closed until someone names them (runbook, "A level one judge holds"). Levels purged
  before 25 December cannot come back; their text is gone.

## A refused guide can be given two more repairs (25 December 2026)

A guide refused after its two repairs (`MAX_REPAIRS = 2`) stayed refused for
good: its draft, checks and repairs are all kept answers, so running it again
read the same refusal and spent nothing. Two translated guides stopped there
with a handful of small faults left (`little-women-fr-parallel`,
`verne-around-world-uk-parallel`).

`repair_book_summary <edition-slug> --account <subscription> --more-rounds`
now gives such a draft two more repairs, each followed by its check, starting
from the last refusal. The allowance is `summary["rounds"]` on the run
(`book_summaries.rounds`); without it a run has `MAX_REPAIRS`. Nothing grants
it by itself, and the command now takes a translation's slug as well as an
original's.

## A chapter left inside another begins at its heading (26 December 2026)

*Der Prozess* showed eight chapters of Kafka's ten. Its file has "[Inhalt]", a link to the
contents, above each heading. `chapter_split.opens_without_heading` took the link for prose, and a
file that opens in prose after one of more than `LONG_DOCUMENT_CHARS` is the end of the chapter
before; chapters 4 and 10, short files after long ones, were joined so. A link, or marks without
a letter, now decides nothing. The second fault is the saw itself: Gutenberg can cut a book
between a heading and its first paragraph. `BlockBuilder.start_at_last_headings` begins the
chapter at the headings a file ends in when the next file goes on in prose.

For stored books, `text_cleanup.Cleaning` has two more kinds of change. `splits` names headings
that begin a chapter of their own; `heads` puts lost headings above a chapter, in every edition's
language, and names it. No paragraph is reworded and none is retyped.

- Every other chapter keeps its row and all that is filed under it, one number further on. The
  sentence links of the moved paragraphs get their new chapter as label.
- The two chapters that were one are read again by the judges; the reading of both together is
  shown as out of date on the first until then. A translation's level is asked again in batches,
  and the old one is shown under the new numbers meanwhile.
- A book respelled after it was judged shows levels whose readings are filed under the old words
  (92 of *Buddenbrooks*' 97 chapters). There the analysis is asked for the changed chapters by
  name (`queue_analysis(only=...)`) and ends as cancelled, because it has not read the book.
- A level that had passed stays passed for the same words, as after `recut_at_chapter_lines`
  (the run's `recut` is `chapter-headings`).
- It refuses a work with a job under way: a level being written names its chapters by id.

## A piece says whose chapter it is (25 December 2026)

A chapter over `UNSPLIT_DOCUMENT_CHARS` is cut into pieces by size and each piece is a
`Chapter` row. Until now the rows did not say which of them were the author's chapters: it was
worked out while answering, from the `cut` mark on the blocks and an empty title. Two cut
chapters without titles, one behind the other, came out as one, as chapters 7 and 8 of *Der
Prozess* did.

`Chapter.continues` is true for a piece that goes on with the row before it. The import sets it
where the cut is made (`ingest/epub.py`, a `continues` mark on the piece's blocks, read by
`ingest/common.further_pieces`), and `recut_source` sets it the same way. A piece that opens
under a heading of its own is a chapter. Only an original's rows say it; a level and a
translation keep its numbers and are read through it. `publishing/public_chapters.
chapter_outline` is the one place that reads the field: the author's chapters, each as the
sequences of its pieces.

Migration 0102 filled the 22 stored originals that have pieces. It joins a cut, untitled row to
the cut row before it when both hold text of one file of the book, because a cut is always made
inside one file. Compared on production first, every original came out as it was served but
*Der Prozess*. No block, title or number changed, so nothing paid for is made again.

`continues` is not part of what makes a publication stale. After a change to what every
publication says, tell the API again with `manage.py announce_library --main`.

## Why each book is here, and the owner's no to spending (25 December 2026)

The shelf reached almost two hundred books and for most of them nobody could say why they
were there. Levels and translations had been paid for on books that came with an overnight
batch. The owner asked for the reason and a score on every book, and for the weak ones to be
marked so that no more is spent on them.

- **Marks on the work** (`Work.shelf_tags`, `shelf_score`, `shelf_second_score`,
  `shelf_note`; migration `0103_book_worth`). The reasons are tags from `book_worth.TAGS`,
  several to a book. The score is 1 to 5 and is the owner's to change; the second score is
  another model's, given blind. Both are estimates, to be set against visits once there are
  any, and neither stops anything.
- **`Work.no_spending` stops spending.** `queue_production` refuses a book that carries it,
  as it refuses a long book without the owner's yes, and there is no flag that overrides it:
  the mark is taken off on the page. The factory leaves such a book where it is and takes
  the next (`_take_own_opened_book`, `_finished`). Work under way is finished, and a
  production that carries earlier work (`carried`) is started again, so nothing paid for is
  left half done.
- **What it does not cover.** The import of a text, its source check and its summary are not
  productions and are not refused. The marks are not sent to Almonium and no reader sees
  them.

## An alignment follows its text, and a failed one goes again (25 December 2026)

Six pairs stood failed on the dashboard, one since 18 November. Five had been queued for a text
that then changed. The new text's sentences asked for a job of their own, found one open and
left it; the open one started, found the text changed and failed, and nobody asked again. The
sixth lost its worker. (The owner: "ofc should cancel and replace".)

- **A new text replaces the job of the old one.** `queue_alignment` cancels the pair's open jobs
  that are for another text. One that waits never starts; one at work stops at its next
  paragraph, and what it wrote is found again by content. The cancelled job names the new one
  (`replaced_by`) and no longer speaks for the pair.
- **Not before the sentences are split.** A corrected paragraph has no sentences until then, and
  a job queued in between failed on "Sentence offsets omit text". The split queues the pair.
- **The quarter-hour pass starts failed pairs again** (`restart_failed`, from `factory_tick`),
  `REST` = 10 minutes after they stopped. A pair with a new text gets a job for it. For the same
  text only a failure that may pass is tried again (a lost worker, the network, the database,
  Modal), `RESTARTS_AT_MOST` = 3 times, and then logged as an error. A refusal of our own code
  would be the same every time and stays failed.
- **The dashboard** counts a pair whose job was cancelled and not yet replaced as waiting.
  "Failed" is now a fault that a person should look at, or one about to be started again.

## One record says which plans answer (25 December 2026)

"You can't really know when it's back, resets are irregular" (the owner). Every part had its own
way of waiting for a used-up plan: each worker process remembered its own refusals for 15
minutes, a sentence adjudication asked every half hour and gave up after two days, a source
check every 15 minutes, a book every 30, and the timer that lifts held books asked only whether
Codex answered, whichever plan had held them. That day both Codex accounts were used up for
another six days, so what gave up after two would have been lost, and no book held by Claude's
five-hour limit would have been started again.

- **`spending/plan_health.py` is the one place that knows**, and `on_open_account`, which every
  call to a plan goes through, is where it learns. A refusal closes the account for every worker
  on every server (`PlanRefusal`, migration `0106`).
- **Nothing trusts an announced reset.** One call every `ASK_AGAIN` = 5 minutes is let through
  to a closed account (it was every 15 minutes in every process). An answer opens it. So does a
  meter with room, read every 15 minutes. A meter at 100% closes nothing: it is rounded, and
  only a refusal is certain.
- **Held work waits for its plan, not for a time** (`jobs/waiting.hold`, `WaitingJob.plan`): as
  long as it takes, without spending the job's tries, and all of it goes when the plan opens.
  While it is closed one waiting job at a time is sent to look (`take_trial`). The owner's
  monthly cap and an unreachable network keep their timed, counted retries.
- **A book goes on when the plan that refused it answers** (`production._waits_again`), and a
  held one is started again on the same condition (`Cause.CODEX_USED_UP`, `CLAUDE_USED_UP`).
  The summaries, the book examples and the factory start nothing on a closed plan.
- **Fable's own limit closes Fable only.** A login lost on one machine closes nothing elsewhere.
- **If the record cannot be read** a call goes ahead and each process remembers its own
  refusals, as before: the record may never cost an answer that was paid for.

## A production can finish without one of its levels (26 December 2026)

**What happened.** *Der Untertan* (130,752 words, over `LONG_BOOK_WORDS`) had a production of
B2 and B1 under way from before the long-book rule. Its B2 was written and in its last
corrections; its B1 was not begun. A production went on to every level it was started with,
so the only ways to keep the B1 from starting were to leave the whole book paused, with the
B2 unpublished, or to edit the production's record by hand. The owner, 26 December: "let's
leave out b1 for now cuz we are re-evaluating which books are worth the spend".

**The rule.** `production.leave_out(source_id, targets)` (`produce <slug> --leave-out B1`)
names levels or languages the production under way is not to start. They are written in the
state's `left_out`; the track passes over each when it comes to it with the outcome "not
needed" (`_advance_once`), so the production ends as succeeded and the book's queues count
the level closed. `queue_production` carries `left_out` into a held production started
again (`carried`), so the level does not come back with it.

**What it refuses.** A level or language that has begun (`only_started.begun`: a paid step
started, or an edition of it exists) is refused: what is begun is finished, and a pause is
what stops it. So is one the production does not make, or one that has its outcome. It
changes the state under the tick's claim (`_one_tick`), since a tick writes the whole state
back; while a tick holds the production it raises `ProductionBusy` and the command asks
again for a minute.

**What it does not do.** It deletes nothing and forbids nothing: a later production may
name the level (for a long book, with the owner's yes), and the book's "no more spending"
mark (`catalog/book_worth.py`) is the way to refuse every new production of a book.


## Every book gets a pitch (26 December 2026)

**What happened.** The owner, of his own shelf: "even I don't know most of the books ...
would be nice to sell it to them. Max Havelaar, I never knew." The description every edition
has is told to be neutral, is made from the first two pages and is in the book's language,
so it gives nobody a reason to open the book and a beginner cannot read it; 75 of the 193
public works had none at all (the text-only arrivals).

**The rule.** Each public work gets a pitch in English (`extras/book_pitches.py`,
`docs/BOOK_PITCHES.md`): a hook of `HOOK_MAX` = 70 characters at most for the card, and a
paragraph of `WHY_MIN` to `WHY_MAX` = 150 to 420 characters for the page, shown in place of
the description. The writer (`BOOK_PITCH_WRITER`, Claude Opus at medium effort) is given the
catalogue's facts and nothing of the text. A checker that is another model and searches the
web (`BOOK_PITCH_CHECKERS`: Codex GPT-6.2 Astra, else Claude Sonnet 5.6) must pass every
claim about the world outside the story; a rejected pitch is corrected `MAX_REPAIRS` = 2
times at most and then refused. `AT_ONCE` = 6 are written side by side; a job held by a plan
is taken up again after `LEASE` = 10 minutes by the quarter-hour pass.

**Why a checker with the web.** A pitch is written from what a model remembers, and the
phrase the owner offered, "the book that ended colonialism", is the kind of sentence that
sells and is not true (Pramoedya Ananta Toer called it "the book that killed colonialism";
the book ended nothing). On the trial the checker took "first" out of "first published in
All the Year Round" (Harper's Weekly printed the first part a week earlier) and turned
judgements given as facts into plain description.

**Where it stops a book.** Nowhere, on purpose: a refused pitch is not sent, the work shows
its description as before, and no publication waits for one. Only an approved pitch reaches
Almonium, and the pitch kept there stays until a newer one is approved.

**The trial.** Eight books on production (Max Havelaar, Great Expectations, Ved Vejen,
Seitsemän veljestä, Η Φόνισσα, O Alienista, La barraca, Carmilla), four of them without a
description. Both Codex accounts were used up, so Claude Sonnet checked. The answers are
kept by content, so the job did not pay for those books again.

**What it does not cover.** Only English, the interface's one language. A work without a
published original and a reader's own upload get none. The story told is not compared with
the text: the checker confirms it on the web.

**The first run and two changes after it (26 December 2026).** All 185 works then allowed got
an approved pitch in about 45 minutes for $3.25 by the ledger; five refused after two
corrections passed with two more (`repair_book_pitch <work-slug>`, `MORE_ROUNDS` = 2). The
8 works marked "no more spending" were left out at first; the owner, the same day: "do them
too, they are already there so, even more so. We need to sell this." `books()` no longer
leaves them out: the mark stops productions, and a book on the shelf is pitched whatever
else is made for it.

## A guide gets four repairs, not two (26 December 2026)

`MAX_REPAIRS` in `extras/book_summaries.py` is 4 (it was 2). When the first
pass over the library ended, 3 originals and 10 translated guides stood
refused after two repairs, most with one correction left to make, and the two
given two more rounds by hand the day before both passed. A repair and its
check cost a few cents; a guide left refused costs the book its page, and its
translations theirs. The refused runs are taken up again by themselves, from
the last refusal, with every earlier answer kept. `--more-rounds` now adds
four. Book pitches keep their own limit of two (`extras/book_pitches.py`).

## A paragraph is rewritten for its meaning as often as there are rounds (26 December 2026)

**What happened.** The B1 of *The Great Gatsby* was held on one paragraph with three of its
five rounds unused. The auditors had agreed on something serious in it, the adapter had
rewritten it, and the new wording said "Wilson's doubts about his wife" for the original's
"suspicions of his wife": serious again, agreed again. A paragraph was rewritten once for its
serious findings, so nothing was left to try. The owner agreed to the change the same day.

**The rule.**

- A level (`production._settle`): every round rewrites the paragraphs of the serious findings
  both auditors stand behind, whether or not an earlier round rewrote them. The limit is
  `SETTLE_ROUNDS = 5`, as for everything else a round does, and a round in which nothing is
  written in and nothing changes ends it. For minor findings a paragraph is still rewritten
  once at most, and not after it was rewritten for a serious one.
- A translation (`production._corrections`): the same paragraph up to `SETTLE_ROUNDS` times.
  `repaired` names it once for each rewrite. After the first try, a rewrite that changes
  nothing ends it, because there is nothing new for the editors to read.

This replaces "once for its serious findings" in the sections of 23 and 25 December above. A
book held under the old rule is not opened by itself.

Tests: `test_a_rewrite_that_brings_a_new_serious_finding_is_put_right_too`,
`test_a_rewrite_that_changes_nothing_ends_the_rounds` and
`test_a_translated_paragraph_is_rewritten_again_while_that_changes_something`
(`tests/catalog/test_production.py`).

## A small job of a text is closed five minutes after its worker stopped (26 December 2026)

**What happened.** A release stops a worker in the middle of counting a book's words. The
queue gives the message to the next worker, which works on the text as it is by then. Where
corrections had changed the text meanwhile it made a run of its own, and the first run stayed
"running" with nobody on it. A production waits for its edition's jobs, so *La Dame aux
camélias* and *Great Expectations* stood still after releases that night: up to half an hour
each time (`production.STALL`), and the pages showed the job for two hours
(`janitor.ABANDONED_AFTER`).

**The rule.** The jobs that follow every change of a text (sentences, word counts, the look
for faults of the source: `janitor.FOLLOW_A_TEXT`) touch their run every minute while they
work, and the clock closes one that was silent for `janitor.TEXT_JOB_SILENT` = 5 minutes, every
round (`close_text_jobs_left_behind`). Every other limit stands. The jobs that ask a model have
been started again after five minutes since 25 December (`jobs/watch.py`).

Test: `test_a_small_job_of_a_text_is_closed_minutes_after_its_worker_stopped`
(`tests/catalog/test_janitor.py`).

## A file with hardly any text is no book (26 December 2026)

Two books came in from Wikisource on 25 December as a title page and nothing else, were
published as they arrived and stood on the shelf for hours until they were taken down by hand:
Perrault's tales from the 1842 Curmer edition, whose pages are engravings, text included (54
words, 284 characters), and a page listing the editions of Verga's *Vita dei campi* (133 words,
837 characters). The import had seen it ("1 of 1 body chapters under 400 characters") and said
so in a note that stops nothing.

`source_shape.unreadable` now also refuses a text under `MIN_BOOK_CHARS = 2000` characters. Of
the 77 sources measured on production that day the two broken ones were the only ones under it;
the shortest real book, *The Tale of Peter Rabbit*, has 4,981. What follows is what already
followed for a file of printed lines:

- a download refuses the file, tells Almonium to rank it down, and takes the next text the
  request named; with none left the edition fails with the reason;
- a file handed in, or stored before the rule, gets the `source_unreadable` review item;
- an edition with that item open is not published (`publication_blocker`). Until now a text
  that goes to the shelf as it arrived was published with every warning open, this one too.

`fetch_another_text <edition>` drops a stored file that is no book and runs the download again.
No model is asked anywhere in this: a book brought in for the shelf alone is not sent to the
source check (the one model call that reads where a book's text starts and ends), and a count
of characters needs none.

## A passage a writer refuses goes to the other one (26 December 2026)

GPT declined three paragraphs of the third chapter of *Der Prozess* four times: once by leaving
them out, then by sending them back empty, each time with a note that a content filter had
stopped it. The writing took that for a broken answer, asked the same model again, and the
production was held as "started 2 times" with most of the book never asked for. Now, in
`levels/adaptation.py` and `levels/book_adaptation.py`:

- **A refusal is recognised by its shape** (`REFUSED`): none of the passage's prose came back,
  and the answer gives a reason. The words of the reason are not read, as they come in any
  language. An answer outside the form (`UNREADABLE`) and one that rewrote more than
  `RESTORED_PROTECTED` lines of verse (`PROTECTED_CHANGED`) are treated the same way
  (`ANOTHER_WRITER`).
- **The writer that refused is not asked again.** `SECOND_WRITER` (default
  `claude-code:claude-opus-5-6`) gets that passage whole. If it refuses too, the passage is
  halved down to single paragraphs, so one paragraph does not take its neighbours with it. The
  second writer must be another provider's, and is left out where it cannot be called.
- **A mangled or late answer** is asked over its halves first, twice (`SPLIT_DEPTH` = 2), as
  before, and then of the second writer.
- **The rest of the book is written** past a passage nobody would write. The run then fails with
  `UNWRITTEN` ("No writer could write c3.p3 ..."), and the production is held at once with those
  words. Nothing is published with a gap. Started again by a person, it buys only what is missing.
- **A used-up plan is not a refusal**: it still stops the book where it stands and makes it wait.
- The paragraphs the second writer wrote are on the book's run (`second_writer`). Probes and
  revisions of a chapter fall back the same way (`written_by_someone`).

Translations do the same (`translations/ai_translation.py`, `_by_the_second_writer`). GPT had
refused all three chapters of the French *Die Verwandlung* on 24 December 2026, sending back
their headings with a note; that translation was then written by Claude, started by hand.

- **A refused chapter is one with no prose and a note** (`_declined`), or an answer outside the
  form. It is not asked of the same writer again. A chapter that is only mangled is asked for
  once more, as before, and then goes to the second writer too.
- **The second writer gets the chapter whole**, then its halves: down to the paragraph when it
  refuses, `SPLIT_DEPTH` times otherwise. Each block names the model that wrote it. (Since
  29 December a chapter written but for some paragraphs sends only those: see "A note in place
  of a paragraph".)
- **Every answer is kept on the run** (`response_payload["passages"]`) until the book is
  written, so a translation started again asks only for the paragraph it lacks.
- **The chapter is refused by name** when nobody would write a paragraph, and the production is
  held at once. The other chapters are kept.
- Both use one setting, `SECOND_WRITER`, and `ai/second_writer.py`. The API's Batch service has
  no second writer; productions do not use it.

## Every book is read for where its story is, and one with no story is stopped (26 December 2026)

An import marks each chapter as the story or the matter around it by a guess from its title.
One model call per book (`source_check`) then says where the story starts and ends, and that
answer stands over the guess. A book brought in for the shelf alone was never sent to it: the
call was kept for the first production. On 26 December 64 of 218 published originals had not
been read, and among them:

- *Муму*: the story, untitled, marked as front matter; the editor's notes its one chapter
  (0% of the text marked as story);
- *Just So Stories*: nine of twelve stories marked as front matter (46%);
- *Дубровский*: chapter I, folded under "ТОМ ПЕРВЫЙ", marked as front matter;
- *Вечера на хуторе близ Диканьки*: two prefaces and no story, 2,794 words.

Of the 154 books the model had read, the smallest share of text in story chapters was 69% (*Le
Dernier Jour d'un condamné*, with Hugo's preface).

So, in `sources/tasks.py`, every public original is sent to the check when it comes in. A call
is about 23,000 tokens in and 1,200 out. Three rules stand on the measure:

- `STORY_SHARE = 0.60` (`sources/source_shape.py`): at import, a guess that leaves less than
  this as story is noted on the edition and the source is ranked down;
- `MIN_STORY_SHARE = 0.50` (`sources/source_check.py`): after the check, less than this is the
  review item `story_not_found` and an ERROR in the log; no production starts while it is open;
- a guide is not written while a book's check is queued or running
  (`extras/book_summaries.py`), since the check takes text out and the guide would be paid for
  again.

What the check reports as missing or out of order (`problems` in its run) is still only kept,
not acted on.

## Beside other copies (26 December 2026)

A faithful copy of a bad printing is a bad text. *Der Prozess* came from Gutenberg, whose text
differs from its original, the 1925 first edition, in one word; that edition had been set from a
difficult manuscript, with "Sonntagabend" for "Samstagabend" and 24 other misprints. Every level
and translation repeated them. Only a copy of *another* edition shows such a fault, so
`sources/cross_check.py` looks for one when a book comes in.

- **Where the copies come from**: the catalogue's own list of a work's sources, same language, no
  translation, at most `MAX_COPIES` = 4, from Standard Ebooks, Gutenberg, Wikisource and Wolne
  Lektury. Standard Ebooks begins with Gutenberg's text and corrects it against a scan, so the
  two count as one edition (`KIN`).
- **What is compared** (`sources/text_compare.py`, no model, about a second a book): every word.
  Not a place: a pair of words that differs `STYLE_AT` = 3 times or more; the same letters
  changed in `STYLE_LETTERS_AT` = 5 different words, when one edition alone has it and its word
  is one our text never uses (honorable, honourable); a stretch of ours over `MAX_WORDS` = 6;
  and any place where another edition reads as we do. Accents count: "Barte" for "Bärte" is a
  misprint. Words the others have and ours lacks are a place up to `MISSING_WORDS`, whatever
  their number (since 29 December 2026: a stretch of 7 to 39 words was neither a place nor a
  gap, and the ten words *Oliver Twist* had lost in mid-sentence were shown to nobody). One the
  models let stand is still listed in the run (`longer`, `~` in the command's output): a
  sentence that is gone leaves nothing ungrammatical behind.
- **Which copies count as one**: two that share half of their differences from ours
  (`SAME_EDITION` = 0.5) were set from one edition. A copy with under `OURS_PER_10K` = 5
  differences in ten thousand words is of our own edition and proves nothing; and a copy once
  found to be so stays so (`cross_check._own_edition`, 30 December 2026), since every word
  corrected in ours is one more difference from the file it came from.
- **Who decides**: the two models of `CROSS_CHECK_SEATS`, each alone. Where copies of two editions
  agree against ours, one model calling ours a misprint is enough: on *Der Prozess* one of the
  two called 12 of the 25 variants, both famous ones among them. With one other edition both
  must. What goes in is always a wording another copy has, and one it has in a single
  paragraph: the copy's words keep the line break between them, and a reading that crosses one
  is listed and never put in (since 29 December 2026: both models agreed that "L'envelope" in
  *Le Fantôme de l'Opéra* should read "Chapitre X" and "L'enveloppe", the copy's heading and
  the word under it).
- **It is optional.** Of 242 published originals about 75 of 84 English and 31 of 37 French books
  have a second copy, 10 of 29 German and 1 of 45 Russian. With no usable copy, a catalogue that
  does not answer, or a check that fails, the book goes on; the run's `checked` says which.
- **When**: after the source check, and a production waits for it. The corrections are made by
  themselves only while the book is coming in: nothing made from it, and not on the shelf, or
  imported within a day (`ARRIVING`), since a book a reader asked for is shelved as it arrives.
  Of any other book, and whenever it is asked for by hand, the check only lists what it found, and
  `cross_check --apply` corrects the original and, where the same words stand in them, the
  levels made from it (`cross_check.correct`, since 30 December 2026; every edition must stand
  afterwards as it stood, or nothing is changed). Translations are named, not touched.
- **A gap**: a passage of `MISSING_WORDS` = 40 words or more that two other editions have and we
  lack, away from the first and last hundredth of the book (`EDGE`), is the review item
  `passage_other_copies_have` and holds the book's production.

Measured on 26 December 2026: beside two other editions *Der Prozess* leaves 171 places of some
900 differences and all 25 known misprints are among them; twelve other books in five languages
leave 9 to 166, and *Dom Casmurro*, whose Wikisource copy is badly scanned and in another
spelling, 1,036. Until 30 December 2026 only the 420 likeliest of a book were shown to the
models; every place is now ("Every difference is judged" below).

## Every difference is judged, and a lost stretch is asked about as one (30 December 2026)

Three things the pass over all 260 published originals (29 December) showed.

- **No limit.** `MAX_PLACES` = 420 was set after *Dom Casmurro* so that a badly scanned copy
  would not be paid for place by place. A call costs a third of a cent, and fourteen published
  books had more places than that (*O Cortiço* 1,657, *Quincas Borba* 1,580): what came after
  the 420th was read by nobody. The limit is gone.
- **A stretch is its own question.** A place where the others have more than six words that
  ours lacks was asked about like any word: is ours a misprint? Both models said "variant" of
  nearly all of them, rightly by that rule, since a sentence that is gone leaves nothing
  ungrammatical behind, and the sixteen stretches put back on 29 December were all found by
  hand. Tried first: the typist's eye-skip (the lost words begin like the words after them).
  It fits 5 of those 16 and more than 60 captions and headings, so it decides nothing. What
  works is asking what the stretch is (`cross_check.LOST_RULES`): lost words, apparatus (a
  heading, a caption, a note, a line printed twice) or another edition's wording. On the 565
  stretches of the 260 books both models called all 16 lost, and 17 others, among them two
  more sentences of *Анна Каренина* and one each of *Идиот*, *Мы* and *Little Women*; one
  model alone called 39 more lost, most of them in books whose other copy is a longer edition
  (*Tarzan of the Apes*, *The Railway Children*), and those stay listed.
- **What goes in by itself.** A stretch counted lost like a misprint is counted (both models
  with one other edition, one with two) goes in as the copy prints it, with the copy's
  commas (`text_compare.Copy.stretches`), where it is plain prose inside a paragraph. Speech
  is not put in: its quotation marks open and close around words we have. Nor is a line at
  the head of a paragraph or in a heading, which may be the end of the paragraph before
  (*Five Children and It* lost the last sentence of a chapter, and the comparison places it
  in the next chapter's heading). Those are listed with what each model said (`longer`, `~`).
- **A lost stretch goes into the original only.** A level says the passage in its own words,
  and the few letters either side of the place do not tell whether the level already has it:
  on 30 December two levels of *Little Women*, where two stretches had been put back by hand
  an hour before in the levels' wording, were given the original's sentences as well and read
  them twice for twenty minutes (`cross_check._level_edit`; `--apply` names the levels to be
  done by hand). A single lost word still goes into a level where the same words stand.
- **A doubled word before a mark is left to a reader.** "havia duvidar; duvidar; toda": the
  first word taken out by itself leaves "havia ; duvidar", which *O Alienista* read for half an
  hour on 30 December. Which mark goes with the word is not the comparison's to say, so such a
  place stays in the list and is not changed (`cross_check._without`).
- **A level is corrected only where the original is.** A finding whose words the original no
  longer has as the comparison saw them was mended since, and its levels with it: it is
  skipped in both (`cross_check.standing`). The two *Little Women* stretches were such
  findings, skipped in the original and put into the levels all the same.

## A second copy somebody found (30 December 2026)

Of the 260 published originals 87 had no copy of another edition to be laid beside: the
catalogue named none (most German, Italian and Portuguese books), named a page that is a list
of printings, or named our own text again (a Gutenberg file beside the Gutenberg file we
came from: it shows a typing slip of ours and no misprint of the edition). The owner: "let's
find a second source for every book".

A copy found by a search is kept on the work (`OtherCopy`, migration `0134`;
`manage.py other_copy <original> <page>`), and the comparison reads it before what the
catalogue lists (`cross_check.copies_known`). Only a page of a library the Studio already
downloads from is taken: the command works out where that library keeps the text and the
download rules check it. The copy is compared with ours and nothing else: no reader is given
it and no book is made from it. `cross_check <original> --queue --again` then compares a
text that was compared before.

A copy that a library keeps on several pages (the four parts of *The Brothers Karamazov* on
Wikisource) is one copy: the first page is its address and the others are read after it
(`OtherCopy.further`). Such a page may be a story of a collection and a page long (Kafka's
*Ein Landarzt* is fourteen pages), so it is not held to the size of a book
(`source_download.PIECE_MIN_BYTES`): the first try refused each of them as "too small to be a
book". The Wikisource of no one language (`wikisource.org`, *Der Untertan*) is taken too.

A copy that exists only on a site the Studio does not download from (a parliament's digital
library, a typed text of a society, a scan read by machine) is kept as its words
(`other_copy <original> <page> --text <file>`, migration `0135`, kind `text`): somebody fetched
it once, as plain text, and the comparison reads the kept words and goes nowhere. The search
of 30 December named some twenty such sites for 87 books, most of them for one or two; a
downloader for each would be twenty sets of rules for a text that is fetched once.

A doubt that was only noted for want of a copy (below) is looked at again when the book gets
one: `doubts <original> --queue --again`. The note of a paragraph is then said anew or
removed.

## A word a check doubts (30 December 2026)

The checks of meaning read every paragraph of a level and of a translation beside the
original's, and now and then one says that the original itself is at fault ("'Trost' is
probably a misprint for 'Frost' in the source"). It said so in a finding against the level,
and nothing read it. Searched by hand on 29 December, 194 such remarks at places the
comparison had not flagged held 85 real misprints in 43 published books.

- **The checks are not asked another question.** What a check is asked is part of how a paid
  reading is found again (`fidelity_audit._identity`, `stands_for`): a new field would have
  every finished book read again. The remarks are found as they are written, by their words
  (`sources/doubts.REMARK`), in the findings of every edition made from the original.
- **Who settles one** (`doubts.settle`, stage `doubts`): the two models of
  `CROSS_CHECK_SEATS`, each alone, are shown the original's paragraph, the remarks, and what
  other copies read differently there. The word is corrected when at least one calls it a
  misprint, neither says it can stand, they name one correction, and another copy of the book
  has exactly those words between the same neighbours. A remark alone never changes a word:
  more than half of the 194 were about the translation, or wrong.
- **Where it goes**: into the original and, where the same words stand, its levels
  (`cross_check.correct`), under the rule of every correction of a finished book: each
  edition stands afterwards as it stood. A doubt no copy bears out is a note on the original
  (`word_a_check_doubts`, kept with the import notices) and holds nothing.
- **When**: the quarter-hour pass queues an original whose editions got such a remark in the
  last three days (`doubts.queue_due`); `manage.py doubts <original> --queue` looks at all
  of a book's remarks, `--report` without changing anything. A remark is looked at once.

## A file that is not the book is replaced where it stands (26 December 2026)

The source check found eleven published originals whose file is not the book: nine with the
work in it two to four times (a Wikisource page that holds several editions: *Толстый и
тонкий* four times, *Шинель* twice), two with the stories missing (*Вечера на хуторе близ
Диканьки*, *Grimms Märchen*: prefaces and a contents list). It said so in words that nothing
read.

The check (`source-check-v2`) now answers two more questions with yes or no: `repeated` and
`incomplete`. A yes is the review item `source_not_whole`, and `replace_source_text` puts
another text of the book in its place: the texts the request named, then the ones the
catalogue knows (`cross_check.copies_known`), at most `MAX_OTHER_TEXTS = 6`. The owner's
rule: the book keeps its address. The edition is not taken down and not made anew; the new
file is stored on it and read by the pipeline that reads a download, as `reread_source` does
for a book read afresh, and the old text is served until the new one is published.

Nothing paid is thrown away by itself: a book with levels or translations made from it is
logged and left. Most Russian originals have no second text (1 of 45 on that day), so for
them the item stays open until the import learns to take one edition from such a page.

## The year of a book is asked when it is brought in, never for the whole catalogue (26 December 2026)

Wikidata has no year for 232,673 of the catalogue's 370,754 works. Asking a model about
each would be 230,000 questions for books nobody may ever open, and the author's year of
death in the year's place would print a false year on the book. So the year is asked only
for a book on a list that is being brought in: two models that do not share a maker
(`PUBLICATION_YEAR_SEATS`), the year standing only when both are sure and say the same one
(`publication_year.find`), and Almonium checking it against the author's life
(`CatalogYears`: not before the author was 10, not more than 50 years after the death).
A book whose year does not pass stays out with the reason on its list. The owner asked for
the on-demand pass and not a full one.

## Standard Ebooks first for English, from GitHub (26 December 2026)

The owner confirmed it as the first source for English: its books are corrected against scans,
one chapter a file, and he wants their light modernisation of spelling ("some one" becomes
"someone", "chusing" becomes "choosing"). The words are the author's.

- **From GitHub, not the site.** Their downloads go through a page with a token since December
  2026, and their robots file asks AI services to leave them alone. Each book's source is a public
  repository under CC0; `sources/standard_ebooks.py` fetches its archive and packs the EPUB. The
  repository is named by the book's path on the site: right for 95 of 96 books looked up on 26
  December 2026. One that is not found falls back to the next library.
- **The address does not change.** The backend goes on naming a book by its download address on
  the site, which is what its shape verdict is kept under; `final_url` says what was fetched.
- **What is left out**: `NOT_THE_BOOK` (title page, half title, imprint, colophon, licence) and
  U+2060. `MAX_BYTES` = 150 MB, since a repository holds the cover's painting as scanned.
- **Books already made keep their file.** Another file under a finished book would mean paying
  for its chapter readings, levels and translations again. Fifteen English books had silently come
  from Gutenberg; on 26 December 2026 they took Standard Ebooks' spelling and the misprints it
  corrects as edits of the text they have (`text_cleanup.clean`), which carries over everything
  already paid for. Its other wordings were left: it follows other printings in places and has
  misprints of its own (*The Scarlet Pimpernel*: "sacrified", "surpressed").

## Three calls at a time inside a book job (26 December 2026)

- **What changed**: on production `DIFFICULTY_JUDGE_WORKERS`, `FIDELITY_AUDIT_WORKERS`,
  `ADAPTATION_WRITE_WORKERS` and `CODEX_WORKERS` are 3 (they were 1). `CLAUDE_CODE_WORKERS`
  stays 1. The numbers live in `almonium-infra`, the Studio's `app-compose.yaml.j2`.
- **Why**: the owner asked why Codex drained slowly and to "scale the workers". The `plans`
  queue stood empty: about seventeen book jobs were at work on three servers and each made one
  call at a time, so Codex answered some fourteen book calls at once whatever the places.
  More places could add nothing; more calls inside a job do.
- **What the queue's "unacknowledged" count is not**: it stood near 80 and looked like jobs
  waiting. It is the jobs earlier workers still run plus the jobs they ended after being told
  to finish, which they confirm to the queue only when they exit (seven workers counted, the
  sums matched exactly). Whether such a job is run a second time when its worker exits was not
  looked at.

## A reading of a book is always taken up again (26 December 2026)

A release stops the plans workers that are over the limit of those finishing, and their jobs start
again elsewhere. For readings of a book's chapters that failed in three ways, and twelve books
stood half read until someone started them by hand:

- **A waiting job gave up.** One that met another worker's lease asked 25 times, thirty seconds
  apart, and stopped, though the worker it waited for was well then and was stopped minutes later.
  It now looks again every five minutes (`watch.look_again`) and is not counted. The same where
  one judge's reading is in another worker's hands (`ReadingBusy`): the run goes back to "queued",
  no longer to "failed". A database that refuses for a moment is asked again too.
- **Nobody looked after that.** The clock now sends again every reading silent for
  `READING_SILENT` = 15 minutes (`janitor.restart_readings_left_behind`), at most
  `TAKEN_BACK_AT_MOST` = 3 times a run. The two-hour sweep only closed it.
- **The source check then refused the book**, because a chapter whose reading had failed would be
  shown as out of date instead. It has nothing to lose, so it no longer counts.

## A job leaves a worker that is told to finish (26 December 2026)

- **The rule**: a job is written so that any worker can take the rest of it at the next
  piece. The owner, that morning: "we need to design all our jobs to be easily scalable - we
  have 3 servers, we have tons of releases", and "maximum granularity in tasks, we already
  fingerprint and hand over lots of it".
- **What happened**: a release tells the earlier `plans` workers to take nothing new and
  finish. A job there is a whole step of a book (every chapter read by the judges, an hour
  and more), so the worker stayed that long. Three of them held the three places allowed to
  finish on altair for over two hours, and three releases in twenty minutes (05:33, 05:50,
  05:53 Kyiv) each removed the worker before them with its jobs.
- **How** (`jobs/handover.py`): the worker leaves a file when Celery tells it to stop
  (`worker_shutting_down`). A job calls `leave_if_asked()` before each piece; the pieces in
  hand are finished and kept, the next raises `HandedOver`. `watched` (`jobs/watch.py`) puts
  the run back to "queued" and has the clock send the job at once (`waiting.later`, 0
  seconds, the same tries): no retry is spent and the run is not counted as taken back from
  a dead worker. `HandedOver` is not an `Exception`, because every job closes its run as
  failed on one.
- **Which jobs first** (the three that held workers that morning): the chapter analysis
  (`analyze_edition_chapters`, by chapter; it gives its lease up so the next worker need not
  wait ten minutes for it), the fidelity audit (`audit_edition_fidelity`, by chapter or
  window) and a level's writing (`adapt_book`, by window). Each already found its paid work
  again by content when started again; nothing new is stored.
- **The other long jobs, the same day** (the owner: "make them all use our best-practice
  wrappers, same flow, so that there's no code duplication, so that they are retried safely,
  not overpaying"). Over three days a translation took up to 215 minutes and the floor
  probe and the review are several long calls each; every other job of the queue ends
  within minutes (a book's summaries 25 at most, an alignment 12).
  - A translation written call by call (`translate_edition_on_plan`, and
    `translate_edition_inline` on the API) runs under `watched` in one place
    (`translations/tasks.py`, `_written_here`). Told to finish, it waits for the chapters in
    flight, keeps them, asks for no further one and puts its `AIRun` back to "queued"; the
    worker the job is sent to takes it at once (not after `DIRECT_RUN_STALL` = 45 minutes)
    and asks only for the chapters that are missing. The production sees a translation
    being written and counts no start. What follows the writing (the split into sentences,
    the review) is started by the job that wrote the last chapter, never by one that found
    the translation in another worker's hands; that one looks again after `watch.SILENT`.
  - The review of a translation (`review_edition_translation`) finishes the windows it has
    begun and puts its run back to "queued" (`handover.put_back`); the editors' answers are
    found again by the window's text.
  - The floor probe (`run_floor_probe`) stops between its chapters and, inside one, between
    the writing, the judges' reading, a revision and the audit.
  - `handover.put_back` is the one place a run is given up; `watched` uses it too.
- **Still whole**: the summaries, the pitches, the glosses and the alignment finish on the
  worker that began them; none is longer than a release's patience. A new long job runs
  under `watched`, finds its paid work again by content, and calls `leave_if_asked()`
  between its pieces.
- `plans_finishing_max` went from 3 to 8 the same morning (almonium-infra), for the jobs
  that still finish whole.

## A piece that another worker has is waited for (26 December 2026)

The owner, after the readings of 26 December: "research for similar problems across other
flows". Fourteen of the 34 books held for a person that morning had nothing wrong with them: a
release had stopped a worker in the middle of one chapter.

- **What happened**: a book's job was started again within minutes, but the chapter in hand
  stood "running" until the two-hour sweep. The book met it, failed ("A chapter is still
  running; reconcile it before retrying"), the production counted that as a start of the
  book, and `STARTS` = 2 were gone in minutes.
- **One error says it** (`jobs/causes.py`, `StillRunning`; a judge's `ReadingBusy` is one):
  the writing of a chapter (`adaptation.run_pilot`), its audit (`fidelity_audit.audit_pilot`)
  and a judge's reading raise it. `watched` puts the job's run back to "queued" and sends it
  again after `watch.SILENT` = 5 minutes, with the tries it had. A production's step waits.
  Neither counts anything. A job that closes its run as failed on any error lets it through.
- **The piece is taken up again**: the writing and the audit of one chapter say they live
  every minute (`heartbeat`), and one silent for 5 minutes is free (`watch.take_back`), at
  most `TAKEN_BACK_AT_MOST` = 3 times. It was two hours, and 45 minutes for a revision.
- **A run is touched when its job begins**, so that one that waited long in the queue does not
  look as if its worker had been silent all that time.
- **A database that refuses for a moment** (two jobs at the same rows) is asked again
  `DATABASE_TRIES` = 20 ticks, ten minutes, before the book is held. It was three ticks, and
  Les Trois Mousquetaires was held for it.
- **Translation reviews** left "running" are closed by the two-hour sweep with the others, and
  a job silent for two days (`text_cleanup.NOBODYS`) no longer keeps a text from being
  corrected.
- **Dictionary publishing**: a pass "running" for over three hours (`PUBLISH_AT_MOST`; the
  longest took 33 minutes) is closed, so that it does not keep the next one from starting.
- **Taking a book down** (`withdraw_edition`, `unpublish_edition`) and telling Almonium that a
  reader's import is ready are tried `TELLS_ALMONIUM` = 16 times, up to an hour and a half. It
  was five times in half a minute.
- **The nightly list of book words** asks the studio again when a release replaced its
  container meanwhile (`lexicon/host/list-book-words`).

## A Russian answer is not refused for one short sentence (26 December 2026)

Seventeen readings of Russian books were thrown away by the check that a judge writes in the
book's language (`ai/output_language.py`); every one of them was Russian.

- **Eleven** had one sentence without ы, э, ъ or ё, and the detector took it for Ukrainian or
  Bulgarian at about 0.5. For a Russian text of at least 40 letters the missing і now counts
  for more than that guess. A Ukrainian text is judged as strictly as before.
- **Six** named the old letter і, because the book is printed in the spelling before 1918.
  That is allowed while і is at most three letters in a hundred (`OLD_SPELLING`; Ukrainian has
  about six) and none of ї, є, ґ is there.

## Second copies of a book's text go by themselves (26 December 2026)

The owner: "of course we should strip duplicates, maybe add automatic checks to detect this
stuff". A page of Russian Wikisource holds every printing of a work, and we took whole pages:
nine published originals had their text two, three or four times.

- **The rule** (`sources/repeats.py`, no model): a chapter is a copy when `COPY` = 0.85 of its
  runs of four words also stand in chapters that stay, compared without accents and in the
  spelling after 1918. A chapter in the old spelling needs `OLD_COPY` = 0.35, and only beside
  chapters in today's. Measured on all 242 public originals: the nine books had their copies at
  0.84 and more (0.42 for one broken-off old printing), and no chapter of another book was found.
- **Which copy stays**: the first, unless it lacks a chapter a later one has; never the old
  spelling or one with stress marks where there is another; the next printing instead where
  that one writes ё.
- **When**: at the import, before the book is on the shelf or read by anybody
  (`process_normalized_edition`), and again in the source check before the model is asked
  (`source_check.strip_repeats`), for a book from before the rule. The clean-up is the one every
  other uses (`text_cleanup.clean`): what the kept chapters have is carried.
- **A long passage printed twice** inside chapters that are otherwise different is not cut by
  itself. More than `LEFT_OVER` = 10% of the text's runs of eight words standing twice is said
  as `source_not_whole`: another text is looked for and no production starts. Ordinary books
  have under 4%; Hauff's Märchen-Almanach had 20%, its frame story gathered in one chapter
  beside its places between the tales.
- Private uploads are left as they are.

## A text for the shelf alone waits for its source check (26 December 2026)

The owner: "before full import (well, dry one too) we definitely, always need one AI sanity
step". The step existed (`sources/source_check.py`: one model reads every chapter's title,
length, opening and ending, never the whole book) and so did the copy removal above, but a text
brought in for the shelf alone was published as it arrived and checked afterwards. Ten Russian
books stood on the shelf with their text two to four times, or with two prefaces and no story,
while the check that said so had already answered.

- **The rule** (`publishing/gate.py`, `shelf_check_blocker`): a text with
  `SourceDownload.shelf_only` is not published until the source check of the text as it stands
  has succeeded, and not at all while it has an open `source_not_whole` or `story_not_found`.
  The check publishes it when it is done (`sources/tasks.py`, `shelve_checked`); one it finds
  fault with has another text fetched (`replace_source_text`) or stays off the shelf, with the
  reason in the log at ERROR.
- **Not held**: a text a reader is waiting for (`SourceDownload.live`), a book that is on the
  shelf already, and an environment where no check is queued because the plan is not signed
  in. A doubt about a single passage (`source_not_the_authors`) does not hold the shelf; it
  holds a production, as before.
- **A chapter that is one paragraph** is refused before anything is stored
  (`sources/source_shape.py`, `GIANT_PARAGRAPH_CHARS` = 60,000): of 242 originals on the shelf
  the longest real paragraph had 29,823 characters (Der Prozess); Герой нашего времени came
  with one of 137,500. The download takes the next library's text, as for the other
  `unreadable` shapes.
- **Measured and not made a rule**: footnote marks such as `[2]`. 65 of the 242 originals have
  some, 19 in more than 2% of their paragraphs, good books among them (Carmen 11%, Max
  Havelaar 9%, Kidnapped 5%). They are a note the author or editor wrote, not a broken file.

## A small change does not stop the shelf's work (26 December 2026)

Two stalls seen on production in one morning.

- **One refresh for many edits**: every change of a paragraph queued a refresh of the whole book.
  A wording pass over a level of 8,778 paragraphs filled every worker with copies of that one job,
  and everything behind it waited, a takedown among it. A change now writes one waiting row for
  the book (`jobs/waiting.once`), sent `REFRESH_AFTER` = 60 seconds after the first change it
  covers; a change after the sending has another.
- **The text checks wait**: a source check or a cross-check that found another job of the book at
  the moment of its correction failed, with its answers paid for, and nothing began it again. The
  clean-up now says so with `StillRunning`, and the check is put back and sent again
  (`jobs/watch.py`) with the answers it has.

## Nothing is paid for on a file that is not the book (26 December 2026)

The owner, of the rule above: "more importantly - before money is spent on it". Holding the
shelf held the summary and the pitch of a new book too, since both are written for published
originals, but not a level reading somebody starts, and not a book that was on the shelf before
the rule. `source_check.unsound(edition)` says why a text is not one to pay for: an open
`source_not_whole`, `story_not_found` or `source_unreadable`.

- **Level reading** (`difficulty/chapter_analysis.py`, `queue_analysis`): refused on an
  original that is unsound, and a first reading is refused while the source check is queued
  or running on it (`source_check.being_read`), because the check changes the words the judges
  would read. A book that was read before keeps its readings by the chapter, so that one goes
  on. Бедные люди was read by both judges with its text standing in the file twice.
- **Summaries and pitches** (`extras/book_summaries.py` `sound`, `extras/book_pitches.py`):
  no new one is started for an unsound original. What a book already has stays up.
- **Levels and translations** were held already (`productions/production.py`), and by any
  open doubt of the check, not only these three.
- **DraCor plays** (`ingest/tei.py`): a `<div type="configuration">`, a change of who is on
  stage, is no division of the play. Вишнёвый сад came in as 78 chapters, 74 without a name;
  it is four acts now.

## ELTeC novels are fetched as the TEI files they are (26 December 2026)

The owner, after the Russian and Ukrainian Wikisource pages came in copied over and cut short:
"maybe we can find smth like wolne lektury but for russian lit?", and then "russian plays are
less interesting than ukrainian novels". The European Literary Text Collection
(github.com/COST-ELTeC) has a repository for each language; the Ukrainian one holds 49 novels
and long stories of 1841 to 1920, each one TEI file with its chapters marked. Захар Беркут
was read by the import as it stands: nine named chapters, 51,316 words, the title page and
Franko's preface apart from the story, the longest paragraph 4,009 characters.

- **A fifth library** (`SourceDownload.Kind.ELTEC`, `"eltec"`). A text is
  `raw.githubusercontent.com/COST-ELTeC/ELTeC-<collection>/master/level1/<file>.xml`
  (`ELTEC_TEI_PATH`) and its page the same file on github.com (`ELTEC_PAGE_PATH`). Level 2
  marks every word and is refused.
- **Not an EPUB.** The download keeps the file as `.xml`, which is how the import knows to read
  it as TEI (`ingest/source.py`); it must show `<TEI` in its first `TEI_HEAD_BYTES` (4096) and
  be over `MIN_BYTES` like any book.
- **The host serves anybody's repository**, so it is not among `ALLOWED_HOSTS`: no other
  library's redirect may end there, and an ELTeC file is followed nowhere else.
- **A second copy.** ELTeC is among the libraries a book is compared with
  (`cross_check.LIBRARIES`), and a text found not to be the book may be replaced by it.
- **Whose it is.** The texts are in the public domain; the markup is CC BY 4.0, and we keep
  none of it. The page of the file is the book's source, as with every library.

- **Chapter numbers in Cyrillic letters** (`catalog/front_matter.py`, `CYRILLIC_NUMERAL`).
  Захар Беркут heads its chapters "І.", "ІI.", "VІI." with the Cyrillic letter, so the story
  was taken to open at "V.", its first four chapters for front matter, and the file was
  reported to Almonium as suspect in shape (49% story), which ranks a text down. Such a
  numeral is a chapter number when a full stop follows it or it is the whole title; "І знову
  весна" opens with the word for "and".

- **A novel with no chapters is cut into parts** (`ingest/tei.py`, `_cut_by_size`). В неділю
  рано зілля копала and Записки кирпатого Мефістофеля are 2,000 paragraphs in one division,
  parted only by the author's breaks (`<milestone>`), and came in as one chapter of 57,000 and
  73,000 words. A division over `UNSPLIT_DOCUMENT_CHARS` (60,000) with no divisions inside it
  is cut as an EPUB with no headings is: a part closes at the author's break once it holds
  `PART_AT_A_BREAK` (0.75) of `SIZE_SPLIT_TARGET_CHARS` (20,000), and between two paragraphs
  before it would pass `PART_AT_MOST` (1.5) of it. The break at a cut is the cut. The parts
  are marked `cut: size`, so they are the story and carry no name.
- **Footnotes are one chapter** (`_gather_notes`). Тіні забутих предків keeps each of its 29
  notes in a `<div type="notes">` of its own, and each came in as a chapter of forty
  characters.

Almonium lists these texts as sources of the works it knows (its `EltecCatalogSource`), by the
table each collection publishes; only the Ukrainian collection is read so far.

## A book taken down says why (26 December 2026)

The owner, of *Герой нашего времени*: "is this recorded anywhere? do we have like tags on the
books? so that I can take a look in the studio and know what happened". It was not: a book taken
down was Ready like any other, and its page said only that somebody had unpublished it.

- **The reason** (`Edition.hold_reason`, `Edition.HoldReason`): needs a better text, the file
  lacks the book, another edition stands in for it, dropped, other; and `hold_note`, one line of
  up to 500 characters. Unpublishing in Studio asks for the reason and refuses without one; a
  book already down has a form for it under Release.
- **Where it is seen**: the status in the catalogue and on the book's page is "On hold · needs a
  better text" in place of "Ready", with the note beside it, and the catalogue has a tab "On
  hold". Books there do not count as needing attention.
- **When it goes**: publishing the book again, or fetching another text for it, clears both. A
  script that takes a book down (`unpublish_edition`) sets them itself. They do not travel to
  another environment, as the unpublishing does not.

## Import faults are counted together, not found by someone watching (26 December 2026)

The owner, after the chapters of Захар Беркут came out as the matter before the story because
they are numbered with the Cyrillic "І": "these are things you notice cuz i basically run this
import manually with AI watching, how to like flag, collect analyze such things where it's
really automatic, not triggered by chat session". Every one of those faults had been written
down already: the import measures each book as it stores it, a file that is no book is
refused with a sentence, the source check says what it doubts. Each note stood on its own
book's page, where nobody reads it.

- **One page, "Imports to look at"** (`/imports-to-look-at/`, linked from the public
  catalogue beside "Book queues"; `sources/import_faults.py`). It lists the public originals
  of the last `LOOK_BACK_DAYS = 30` days (1, 7, 365 days or all can be chosen) that have a
  suspect shape, a file that was refused or could not be fetched or read, a doubt of the
  source check, or chapters without a name. They are grouped by reason and, inside a reason,
  by the library the text came from, with the count of each group and the measured numbers
  beside each book. One book with a reason may be the book; several books of one library with
  the same reason are a fault in how that library is read.
- **A reason has a kind.** The measurement's reasons carry a book's numbers ("the story is 49%
  of the text"), so they could not be counted. `source_shape.REASON_KINDS` names the kind of
  each (`small_story`, `few_chapters`, `one_big_chapter`, `tiny_chapters`, `matter_in_story`,
  `no_story_chapter` and the four of a file that cannot be read), and a test fails when the
  measurement gives a reason the table does not know.
- **"Looked at, it is right"** takes a book off the page where the reason comes from a note
  nothing else reads (the measured shape, chapters without a name): a collection of short
  tales has many short chapters, rightly. What the source check doubts holds paid work and is
  settled on the book's own page, beside its text; the button is not offered for it.
- The latest measurement of a book speaks for it: one read again after the rule was mended
  leaves the page by itself. A re-cut (`recut_source --apply`) settles the notes that spoke of
  the old chapters (the measured shape, chapters without a name, the source check's doubt
  about the division) and notes anew which chapters have no name now. On the first day three
  of the five ELTeC rows under "Chapters without a name" were notes from before those books
  were cut again.
- **A fault that several books share is said once, as an error** (`import_faults.tell_patterns`).
  `PATTERN_BOOKS = 3` public originals of one library with the same reason inside
  `PATTERN_SPAN = 24 hours` are logged as one line that starts "Import pattern:" and names the
  library, the reason, the count and the books. A library and a reason are said once in that
  span (`ImportPattern`, one row for a library, a reason and a day), so the fourth book of the
  day says nothing; a book is counted once however often it is fetched or read again, and a
  book that was counted in what was said is not counted on a later day. Two books can be
  chance. A doubt of the source check about one passage (`source_not_the_authors`) is never a
  pattern: most Gutenberg books have a title page or a note the check is not sure of.
- **Where it is looked for.** A failed download, a finished or failed ingest of a public book
  and a source check that found the file wrong each ask for one look
  `PATTERN_WAIT_SECONDS = 300` later (`waiting.once`, so a list of twelve books asks once), and
  the job `tell_import_patterns` counts. It runs in a worker and not in the clock: the alert
  reads only lines marked ERROR, and the clock's lines carry no level.
- **The alert.** "Studio logging errors" fires on more than five errors in fifteen minutes, so
  one line would not have reached anybody. The rule "An import fault shared by several books"
  (`almonium-infra`, `grafana/alerting/rules-warning.json`) fires on one line that starts
  "Import pattern:".
- **The source check is asked about the chapters too** (`chapters_plausible`,
  `chapters_note` in its answer). It already reads every chapter's title and length, so the
  question costs no second call: is this the book's own division, or a novel in one chapter,
  dozens of "chapters" of a few lines, titles that are no chapter titles? It is told to say
  yes when unsure, and that a short story in one piece, a collection of short tales, a play
  in scenes and chapters marked "(the chapter before goes on)" (cut by length,
  `Chapter.continues`) are right. A no is a note on the book
  (`source_check.CHAPTERS_WARNING = "chapters_doubted"`). It holds what is paid for: no
  level or translation (`open_question`), no level reading, summary or pitch (`unsound`).
  It never holds the text: `gate.shelf_check_blocker` does not read it, so a book brought in
  for the shelf goes there. It goes when the book is cut again (`recut_source`), when its
  text is checked again and the answer is yes, or when someone marks it resolved on the
  book's page. Three of one library in a day are said as a pattern like any other reason.
- **No checked book is asked again for it.** A check is found by the hash of the book's text
  (`source_check.latest`), not by the wording of the question, and `VERSION` stays
  `"source-check-v2"`: it is part of the name a check that has not answered yet is found by,
  and a new name would have queued those a second time. An answer from before has no word on
  the chapters and says nothing against its book. 290 checks had answered on production
  when this was released; `test_a_book_checked_before_the_question_about_chapters_is_not_asked_again`
  holds it.


## UkrLib texts, and chapter numbers typed in Cyrillic (26 December 2026)

Six Ukrainian school classics came from Wikisource as a title page (the catalogue's link went
to a page that lists printings), and what Wikisource does hold of them are scans of old
printings in the spelling of their day. The owner named UkrLib (ukrlib.com.ua), which has the
school programme in today's spelling.

- **A new kind of download, `SourceDownload.Kind.UKRLIB`.** The site makes an EPUB of a text
  when asked: `https://www.ukrlib.com.ua/books/getfile.php?tid=<the site's number>&type=2`
  (`UKRLIB_EPUB_PATH`, `UKRLIB_EPUB_TYPE = "2"`); its page is `/books/printit.php?tid=<number>`.
  Only that address on that host is fetched, with no other parameter, and no other library's
  redirect may end there. Which texts there are is the backend's table
  (`catalog/ukrlib-school.tsv`, its `docs/COPYRIGHT_AND_CATALOGUE.md`).
- **`UKRLIB_MIN_BYTES = 4 KB`**, where every other library's file must be 24 KB (`MIN_BYTES`).
  The site's EPUB has no pictures and no fonts: Камінний хрест, 3,000 words, is 15 KB. A file
  that holds no text is still refused after it is read (`MIN_BOOK_CHARS`).
- **The site cuts a long text into files of about 125,000 characters, in mid-chapter**, and
  marks a chapter by a paragraph that is only its number. The EPUB reader already cuts at such
  paragraphs and joins a file that opens in mid-chapter to the chapter before, so Місто reads as
  its 28 chapters behind a page of epigraphs.
- **A chapter number typed in Cyrillic letters is a chapter number**
  (`chapter_split.CYRILLIC_NUMERAL`, the table the front-matter rule already used). Місто's
  first chapter of each part is "І" in the Cyrillic letter and the rest are Latin; Кайдашева
  сім'я has "IХ". Only a paragraph that is a numeral and nothing else is read so: "Сім" is a
  word.
- **A bare number among chapters numbered in Roman numerals is a page number**, not a chapter
  (`ROMAN_CHAPTERS_FOR_PAGE_NUMBERS = 2`: a document with at least two Roman chapter numbers
  and fewer than half as many bare numbers). Кайдашева сім'я has "290" between V and VI, and it
  had become a chapter of its own. The number stays in the text, where the source check sees
  it. Chapters numbered in figures under parts numbered in Roman numerals are untouched: there
  the figures are the many.
- **What the site's text does not have is not made up.** Кайдашева сім'я there marks no chapter
  VIII, so VII and VIII come as one chapter; Маруся has no chapters and is cut by size.
- The EPUB's own metadata says its material may not be reproduced or used commercially, and the
  site's pages ask for a link wherever its material is used. The texts taken are of authors
  dead seventy years; the book's source link is the link the site asks for. The owner knows of
  the notice (26 December 2026).

## A list of books can be brought in by itself on a named day (26 December 2026)

Pidmohylny's Місто is protected in Ukraine to the end of 2026 and free on 1 January 2027 (the
term of an author rehabilitated after death runs from the rehabilitation, 1956). The owner
asked for a way to have an awaited book ready and released on its day with nobody pressing
anything. Nothing of the book is fetched or kept before the day: the list waits, not a copy.

- **`PreparedBookQueue.bring_in_from`** is the day an import list is brought in by itself. It
  is set on the list's page ("Bring in by itself on") or with
  `manage.py book_queue bring-in-from "<list>" 2027-01-01` (`never` clears it).
- **Before the day nothing of the list is asked for** (`book_queues.waits_for_its_day`): the
  button is not offered and `bring_in` refuses. Asked early, Almonium would refuse the book as
  under copyright, and a refusal stands for good.
- **From the day, the factory's timer brings in what the list still holds**
  (`book_queues.bring_in_due`, called by `factory_tick`, every 15 minutes), so the book is
  fetched within the quarter of an hour after midnight and published when its source check
  answers. The day is read in UTC, the clock Almonium reads a copyright term's year from; it
  is 02:00 in Kyiv by then.
- **A book Almonium refuses on its day is an error in the log**, once, and reaches the owner
  through the alert on Studio errors. A book Almonium could not be asked about is asked again
  at the next pass.
- The text is tried beforehand without keeping it: read a downloaded copy with the import on
  a laptop, look at its chapters, delete it.

## Russian classics from ilibrary.ru (26 December 2026)

The Russian books brought in from Wikisource came badly cut: Братья Карамазовы as 259 chapters,
105 of them a few lines; Отцы и дети 19 of 48; Нос with three quarters of its text in one
chapter. The owner asked for a better source in place of mending Wikisource's pages one by
one, and named the file-sharing libraries (flibusta, royallib) among the candidates. Those
were not taken: they are collections of other people's files with no word on where a text
comes from, and both forbid a program to fetch their downloads (`robots.txt`). ilibrary.ru
(Alexei Komarov's library, kept since 1996) names the academic edition each text was taken
from, checks it against the print, and marks each work as in the public domain.

- **A new kind of download, `SourceDownload.Kind.ILIBRARY`.** The library has no file of a
  whole book. A work is a contents page, `https://ilibrary.ru/text/<number>/index.html`,
  and a page for each chapter, `/text/<number>/p.<n>/index.html`, in
  windows-1251. The download fetches the contents page, then the pages it lists, one by one,
  and packs them into the EPUB the import reads (`sources/ilibrary.py`, `pack`): a page is a
  document, its headings the chapter's name ("IV. Третий сын Алеша" from a number and a name
  on two lines), its footnotes kept with the page, verse kept as verse. Only that host and
  those addresses are fetched.
- **A part of a collection is a book of its own.** Тарас Бульба and Вий are there only as
  pages of Миргород, Ночь перед Рождеством as a page of Вечера на хуторе близ Диканьки. A link
  to the page a part starts on, `/text/<number>/p.<n>/index.html` (`ilibrary.WORK_PATH`), is
  that part alone: the contents page lists its lines by depth, and the part runs from its line
  to the next line that is no deeper (`ilibrary.span`). It takes the part's name as its title.
  The title printed over a story's first page stays a heading in the whole collection and is
  dropped where it is the book's own title. Tried on Тарас Бульба: pages 3 to 14 of Миргород,
  12 chapters, 37,444 words.
- **A stanza is verse and a stage direction a paragraph.** The site marks a stanza as a
  paragraph that holds lines (all of Евгений Онегин), which the first packer ran together as
  prose; it is read as lines now, and a word in italics does not break a line. A play's stage
  directions (`st`) are paragraphs of their own. The author's own numbered notes, printed at
  the end of the book, are marked "[1]" in the line. A paragraph the site left open (one in
  the second act of На дне, which took the rest of the page for its inside) is closed where
  the next paragraph, stage direction or heading starts (`ilibrary._closed`). Found by trying a page each of Ревизор,
  Евгений Онегин, На дне, Котлован and Дама с собачкой before any book was brought in.
- **`PAGE_PAUSE_SECONDS = 0.5`** between two pages when nobody waits for the book. The library
  is one person's site; a book of a hundred pages takes about a minute and a half. A reader
  opening a book that is not kept yet is not made to wait the pauses, and gets the patience
  Wikisource's export gets (`LIVE_EXPORT_DEADLINE_SECONDS`).
- **A page is a chapter, whatever headings stand inside it** (`ingest/epub.py`,
  `is_chapter_a_file`, `CHAPTER_A_FILE_MAKERS`: the packed file names ilibrary.ru as its
  maker). The import cuts a file at its headings, and Евгений Онегин has a number over every
  stanza: measured on production its eight chapters came as 387, 370 of them a few lines. The
  site's own division is the page, so a file of these books is never cut at a heading (a
  stanza's number, a scene of an act stay headings in the text) and never joined to the file
  before it; a page over `UNSPLIT_DOCUMENT_CHARS` is still cut by size. What stands over a
  chapter's own name on its page ("Часть первая", "Книга первая" over "I. Федор Павлович
  Карамазов") is packed as a file of its own, which the import reads as the labels of a part
  (`fold_heading_only_chapters`), so the chapter is called by its own name.
- **Pages are asked for gzipped** (`Accept-Encoding: gzip`, unpacked in `_unpacked`). Asked
  from the servers, the site stalls a page it sends as it is after the first 16,013 bytes
  (measured on andromeda, 26 December 2026: 60 seconds and no more of the page; the same page
  packed came whole in 0.2 seconds; from the laptop both ways work). The first measurement on
  production hung on it.
- **A page is asked for again when its connection stalls** (`PAGE_TRIES = 10`,
  `PAGE_READ_TIMEOUT_SECONDS = 5`, `DownloadStalled`). Gzip was not the whole of it: asked
  from andromeda, about half the connections to the site stall on a page over 16 KB even
  packed (15 of 32 tries of one page of Герой нашего времени; the rest carried it in 0.2 to
  0.3 seconds; a smaller segment size changed nothing, so it is not the size of the packets),
  and Мёртвые души, Герой нашего времени and Муму failed their first measurement on it. A
  stalled connection is given up after five seconds and the page asked for on a new one; ten
  stalls in a row give the book up as unavailable, to be tried again later. An answer the
  site does give (HTTP 429, 5xx) is not asked for again.
- **`MAX_PAGES = 600`**: a contents page that lists more is refused as not one book (Война и
  мир is 361). A contents page that lists none is refused too.
- **`MIN_PAGE_BYTES = 1 KB`, `MAX_PAGE_BYTES = 3 MB`** for one page; an answer that is not a
  page of HTML is refused.
- **`PACKED_SHARE = 0.995`**: a page whose packed text holds under 99.5% of the letters the
  page shows is refused ("holds text the import does not know how to take"). The site writes
  paragraphs, verse and headings in its own marks; words outside them (a dedication, a
  letter's signature) are kept as paragraphs, and anything the packer would drop stops the
  book instead of leaving a hole nobody sees.
- **Tried whole before building**: Отцы и дети came as its 28 chapters, 57,821 words, 54
  footnotes, none of the chapters a few lines; Братья Карамазовы as 101 chapters named by
  part, book and chapter, 302,781 words, 57 footnotes. Another library's EPUB of the same
  novel counts 302,826 words.
- **Which works there are** is the backend's table (`catalog/ilibrary.tsv`, its
  `docs/COPYRIGHT_AND_CATALOGUE.md`). The library also carries authors still protected; whether
  a work may be brought in is decided by Almonium's copyright rules as for every source.
- The site states no licence for reuse. Its footer claims the selection, the design and the
  programming; the texts of authors long dead are nobody's. The book's source link goes to the
  work's page there.


## The plan meters are read every 5 minutes (27 December 2026)

The owner, watching two Codex accounts spend unevenly under "balanced": "let's make it more
granular, 3-5 minutes". "Balanced" follows the last stored reading of each account
(`plan_pause.week_used`), and the `planner` container stored one every 15 minutes. After the
reset of 26 December, 22:33 UTC, one reading had codex-family at 1% and codex-home at 6%:
every call went to codex-family until the next reading at 22:44 (21% against 9%).

- The planner's loop now runs `plan_meter --record` every 5 minutes and `factory_tick` every
  15, as before (almonium-infra `a9bd4ab`, Studio `app-compose.yaml.j2`; it holds from the
  Studio release after it). Each reading starts the Codex and Claude programs once an
  account, a few seconds of one core.
- Nothing else reads the interval: a meter is "stale" after an hour (`PlanMeter.stale`), and
  the alert "AI plan cannot be read" fires after 45 minutes without a reading. Its
  description in Grafana still says 15 minutes.
- Not done: asking the meter before each call. One reading takes seconds and starts a
  program; a production makes hundreds of calls a minute.

## A better text for a book that is on the shelf (26 December 2026)

The owner, on the 45 Russian books brought in from Wikisource before ilibrary.ru was a
source: "yeah swap them for better quality text". Until then another text was fetched only
where the source check found the stored file not to be the book (`replace_source_text`).

- `fetch_another_text <original> --from <library>` (`take_text_from` in `sources/tasks.py`)
  puts the named library's text in place of a file nothing is wrong with. The catalogue has
  to list the text; the edition, its address and its place on the shelf stay; readers have
  the old text until the new one has passed its source check. A book with levels or
  translations made from it is refused, as it is by `replace_source_text`.
- **What was paid for the old text.** The pitch is made from the title, author and year, not
  the text, and is kept. The summary is keyed on the book's words, so it is written again by
  the summary job, and the old one stays up meanwhile. The level reading belongs to the old
  chapters: the new ones have none until the book is read again.
- **The level goes with the chapters it was read from** (`_put_in_place`, both ways of
  replacing a text). A level set by a reading is cleared when the text is replaced, so the
  new text is "a text nobody has judged" and is published once its check has answered
  (`gate.publishes_as_arrived`). Before, the level stayed, and a replaced book that had been
  read would not have been published again by anything. A level a person chose is theirs:
  `--from` refuses such a book and says so.
- The stored text is not written into `SourceDownload.refused`: nothing was found wrong
  with it, and the cross-check may still read it as another copy.
- **A dash set tight after a stop gets its space** (`ilibrary._TIGHT_DASH`). The printed
  editions ilibrary.ru follows set "слышит вдруг Очумелов.— Ребята" and "Митричем,— и вдруг",
  with no space between a full stop or comma and the dash; after "?" and "!" the same texts
  have the space. Found in the first book swapped (Хамелеон: 19 places in 940 words). On a
  screen it reads as a slip, and a sentence is not seen to end at a full stop with no space
  after it, so the download writes the space. A dash between two words or two years
  ("1859—1861") is left as it is. `fetch_another_text --from ilibrary --again` fetches a
  book anew that was brought in before the rule.

Tests: `tests/catalog/test_source_ingests.py`,
`test_a_book_takes_a_named_librarys_text_though_nothing_is_wrong_with_its_file`.

## A translation carries the title its readers know (26 December 2026)

A sweep of the 370 translated titles found about two dozen that were ours and not the published
translation's: *O Cortiço* in Spanish as "El cortijo" (a farmhouse), *The Innocence of Father
Brown* as "La inocencia del padre Brown" (Spain has read "El candor del padre Brown" for a
century), *Der Schimmelreiter* in French as "Le Cavalier au cheval blanc". The prompt already
asked for the established title; the model answers from memory and nothing checked it.

- **The title is a question of its own** (the owner's idea, the same day), put by
  `metadata_translation._accepted_title` with the prompt `literary-accepted-title` v2: under
  which title is this work known in this language, and how sure are you. The model is not shown
  our title, and may answer that it knows of no translation. The title page's own title is used
  only then.
- **Another model answers it**: `ACCEPTED_TITLE_SEAT`, `claude-code:claude-opus-5-6:medium`;
  empty turns the question off. On the 29 titles that had to be corrected, `gpt-5.6-terra`, which
  translates the title page, gave our wrong title again for 12 when asked this very question;
  `gpt-6.2-sol` for 3; Opus for none, and the corrected title for 22, the other seven being
  titles that compete with it. So a separate question to the same model would not have done.
- **The national library decides where there is one** (`translations/known_titles.py`): Spain,
  France, Germany, through their open catalogues. Our title stays unless the one the model
  names has twice as many records and at least `CLEAR_LEAD = 3` more, or ours has none. A
  shorter form of our title is never counted against it, because it is found wherever the longer
  one is. The model's other titles (at most `MAX_OTHER_TITLES = 6`) are counted only when the
  library has fewer than three records of the one it names. When the library knows none of them,
  or there is none for the language, what the model remembers goes before our translation,
  unless it says "unsure".
- **A title that is still unclear is looked up on the web** (the owner, 27 December 2026: "for those
  that are unclear just do online search"). `TITLE_SEARCH_SEAT`, `codex:gpt-6.2-sol:medium`, is
  asked with web search and the prompt `literary-published-title` v1 for the title, the edition
  and the page that shows it; empty turns it off. It is asked only when no library has a book
  under the title and either there is a library to ask or the first model is not "sure"
  (`known_titles.unclear`). What it finds goes before what the first model remembers, and an
  answer without a page does not count. When it finds nothing, the rule above stands; when it does
  not answer, the title is `not answered` and is asked again like the rest.
  Tried that day on seventeen books already searched for by hand: it found the published title
  of eleven, three of them works the first model knew no translation of, and four of them
  editions the search by hand had missed (*Juha*, 2005); it invented nothing for the other six.
  It costs about 35,000 uncached tokens a title.
- **Two mistakes of the first version, the same evening.** It kept the model's title unless ours
  was far ahead, so *Der Hund von Baskerville* (92 records) would have become "Der Hund der
  Baskervilles" (62); and its prompt said an original title kept in translation counts like any
  other, so Opus answered "Little Women" and "Bleak House" in German, which new editions do
  bear since the films. Prompt v2 asks for the translated title wherever one is in general use.
  Replayed on the 20 Spanish, French and German titles corrected that day, rule and prompt give
  17 as they were settled and three other published titles.
- **All 360 translations were asked that day** and changed nothing by themselves. The owner and
  the assistant went through the 32 disagreements; those titles are settled, changed or kept.
- **A question nobody answered holds nothing back.** The title page's title is used, the run's
  summary says so (`title_check: not answered`), and the timer asks again a day later, for a week
  (`retry_unanswered`). Only that question is paid for then; when it was the library that did not
  answer, nothing is.
- **`Edition.title_settled`** says in one line why a title is right. It is set when the check
  replaced a title and when a person changes the title or the author in the metadata form.
  While it is set, making the title page again rewrites only the blurb; before this, a
  corrected title was overwritten the next time the source's blurb changed.
- The question is no part of the title page's key, so no finished title page is asked for again.
  Its answer is kept under what was asked, not under the model, and stands when the model changes.

## A mistake found after a translation's last check is put right too (26 December 2026)

29 published translations had serious findings both editors agreed on, with the correction
written, and nothing applied them: *Little Women* in German had 27. When a paragraph changes
(a lost passage put back, a source mended) the editors read that paragraph by itself. The
timer (`production.check_translations`) skipped a translation whose last production had
finished after the last reading of the *whole* book, and that older production knew nothing
of the paragraph.

- A production now answers only for what it had before it: it must have finished after the
  last whole reading and after the newest serious finding still open (`check_translation`).
- What such a production cannot put right holds the translation as before, and is not asked
  again until something new is found.
- The timer takes them `CHECKS_AT_ONCE = 3` at a time, the published ones first.
- **A paragraph of a translation corrected by hand goes to the editors by itself**
  (`text_revisions.revise_by_hand`, both pages where a person edits text). Two verses in *Alice*
  could not be mended by exchanging the quoted words, were rewritten by hand, and their findings
  stayed open: the timer took them for answered. Only the changed paragraph is read and paid for.

## A published level's readers keep their page until new wording is checked (26 December 2026)

The owner asked how a level with a serious finding came to be published. It had been published
clean. The corrections of 25 December rewrote paragraphs in 18 published levels; the meaning
check read each rewrite minutes later and found something serious in five of them, in four
levels (*Der Tod in Venedig* B2 two, *Törleß* B2, *The Turn of the Screw* B2, *Anne of Green
Gables* B1). `meaning_check_blocker` stops a level only on its way to the shelf, and a page is
not sent at publication: the backend asks Studio for it behind the reader. So every rewritten
paragraph of a published level reached readers as it was written. The owner: a published level
keeps its old text until the check of the new wording is clean.

- **The rule** (`publishing/gate.py`, `text_held`). The page of a published level is kept as
  readers have it while a serious finding of the meaning check is open, or while a paragraph
  was rewritten or put in after the check last finished and the check does not stand for the
  text as it is. A correction written in verbatim and a clean-up that carries the check leave
  it standing, so they hold nothing.
- **Only wording counts.** A chapter given another name or cut elsewhere, and a paragraph of
  the original put right, leave the check out of date and the level's words as they were. That
  holds nothing: on the day 19 published levels had a check out of date, 12 of them with no
  word of their own changed here.
- **Where the old page is.** Studio keeps no earlier text. The backend keeps a copy of every
  page it has shown (`book_text_copy`), of the level alone and of each pair it is in, and that
  copy is the page readers keep. The backend asks for a page it holds with `kept=1`, and
  Studio answers 304 (`api/reading.py`, `keeps_its_page`; `PublishedEditionViewSet.blocks`
  and `.parallel`, a pair when either side is held). Whoever holds no page is given the text
  as it stands: there is no older one to give.
- **Nobody has to ask for the check** (`release_state.ask_for_missing_meaning_checks`). The
  quarter-hour sweep queues the check of a published level held for unread wording, as it
  does for a ready one; the check reads the changed paragraphs and no others. A level held
  for a serious finding is not corrected by the sweep: a production does that, or a person.
  One put right by hand is read again by the sweep like any rewritten paragraph
  (`gate.new_wording_unchecked`): the finding stays open on the paragraph until then. A book
  marked "no more spending" gets no check from the sweep: its level stays held and says why.
- **What the page says.** The edition's page in Studio shows the reason under the publish line.
- **Not held:** a level never checked here, a reading copy, a level adapted elsewhere, and
  every translation (another change of the same day puts right what the editors find in
  those). The chapter list and a chapter's words are asked of Studio as before and follow the
  text as it stands; cutting a held level's chapters anew would set them apart from the kept
  page until the check is clean.
- **On the day.** Of 197 published levels the rule held 11: the four above, and seven with
  paragraphs rewritten or put in after their last check (*Frankenstein* B2, *Tom Sawyer* B1,
  *The Jungle Book* B1, *Treasure Island* B1, *A Christmas Carol* B2, *Boule de suif* B2, *Great
  Expectations* B2).
- **The 19 levels with a check out of date.** Their checks were made on the laptop in autumn
  and production held almost none of the answers (0 to 581 ledger rows a level), so it counted
  1,735,096 words as unread. The laptop's 1,712 answers of the two auditors were brought over
  (`working_copy._import_answers`, 1,610 new rows): 180,183 words in 1,884 paragraphs are left,
  most of them *Frankenstein* B2 (76,533, read in September by one auditor of another kind)
  and *Effi Briest* B2 (68,720, respelled since). Five levels have nothing left to read.

Tests: `tests/catalog/test_meaning_check_gate.py` (from
`test_a_published_level_nobody_rewrote_is_given_as_it_stands`); almonium-be
`BookTextCopiesTest`, `BookTextCopyStoreTest`, `PublishedBookContentServiceTest`.

## What a book is about is said in Thema's codes (27 December 2026)

**The need.** The library is to be filtered by genre and theme. The owner, 26 December: "let's
do tags, but let's select them carefully: if we enrich them later we'd need to requeue
everything; maybe rely on some existing standard."

**The rule.** The words are those of a published list, Thema 1.7 (EDItEUR, 9,448 codes), and
each public work is asked about once against all of it that describes literature
(`extras/book_subjects.py`, `docs/BOOK_SUBJECTS.md`, `SCHEME` = `thema-1.7`, `VERSION` =
`book-subjects-v1`): every fiction genre, the narrative themes `FX*`, the features `FY*`,
poetry, plays and the rest of literature, children's fiction, every place `1*`, time `3*`,
interest `5*` and style `6*`. A filter added later reads codes the books already have.

- **How many of each** (`ai/book_subjects.py`, `FIELDS`): kind 3, themes 4, features 4,
  places 3, periods 2, interests 5, styles 2.
- **Never given** (`NEVER`): `FYT`, `5YM`, `5YS*`, `5YQ`; language `2*` and educational
  purpose `4*` are not offered.
- **Who answers.** The writer is Claude Code's model at medium effort (`BOOK_SUBJECTS_WRITER`).
  The checker is the pitches' (`BOOK_PITCH_CHECKERS`: Codex GPT-6.2 Astra, else Claude Sonnet
  5.6, with web search), judges each code by itself and may only strike.
- **One correction** (`MAX_REPAIRS` = 1), when no kind is left, every place or every time
  given was struck, or the checker names something no code covers.
- **Places on today's map** (27 December, after the first hundred works): the present-day
  place first, a state that no longer exists second and beside it; the checker keeps a
  present-day country for a story set before that state existed; the correction names the
  codes above each struck place or time (`broader`), so a city too narrow for the story is
  answered with its country. Some Russian classics had
  been given the Russian Empire alone and were found under no country. `VERSION` is not
  raised for it: the codes given stand, and the works without a country are asked about
  again by name (`describe_books --again`).
- **At once** (`AT_ONCE` = 6), on the quarter-hour pass, where `BOOK_SUBJECTS_AUTO` is on; it
  follows `BOOK_SUMMARIES_AUTO`, so it runs where the one library lives.
- **The trial** (27 December, twelve works by name, `describe_books`): all given codes, USD
  0.25 in the ledger, 2.1 cents a work. The checker named something missing for every work,
  so every work took the correction; it added a true code in seven of the nine compared and
  is kept. What the checker still finds missing afterwards is mostly what the list has no
  code for (vampires, a man on the run) and is only written down (`summary["missing"]`).
- **The list is not ours.** It is loaded unchanged from EDItEUR's file into `SubjectHeading`
  and is not in the repository; filter names in the clients are our own.

Tests: `tests/catalog/test_book_subjects.py`; almonium-be `BookSubjectsControllerTest`,
`BookEditionRepositoryTest`.

## What is made first: a first chapter at a level, and English beside the original (27 December 2026)

**The need.** Until today a book chosen for paid work got all of it: every chapter at B2 and
at B1, and translations into several languages. Nobody reads the library yet, so every such
choice was a guess, and a wrong guess cost a whole book. The owner, 27 December: "4 books
with ch1 done is a better net cast than 1 book (which may be badly chosen) with full
adaptation"; "side-translations are probably less interesting and harder to get (scale like
n^2 fast): UK-ES only works for Ukrainians learning Spanish, but Spanish B1 works for every
intermediate Spanish learner"; "English translations are the safest choice overall"; "human
translations exist and rival us ... adaptations are rare".

**The rule.** It says what is queued, by a person or a session, in this order.

- **A book arrives in one of three depths.** Text only (the "dry import": the original and
  its source check, `SourceDownload.shelf_only`). Text with everything read from it (the
  "full import": summary, pitch, subjects, the level the original is at), and no level or
  translation written. Then paid writing, which is the rest of this rule.
- **A level starts as one chapter.** The first chapter of the story, at B2 or B1, is written
  and judged, and published as a sample; the rest of the book is written when readers ask
  for it. Four books with a first chapter cost about what one whole book costs and say
  which of the four is wanted.
  - Only where the book has at least five chapters. A shorter book is written whole: one
    chapter of three is most of it.
  - The first chapter of the story, not a preface, a dedication or a translator's note.
  - A chapter that does not reach its level is kept and not published, as a level is today.
- **Some books stay whole.** The levels published by this day (202 of the 219 written) are
  the full examples; a new whole book is the owner's choice, by name.
- **A level comes before a translation.** A level of a Spanish book serves every learner of
  Spanish. A translation serves only readers of the language it is in.
- **English beside every non-English original, and nothing else by default.** English is the
  one language most readers share. A translation between two other languages (Ukrainian to
  Spanish) serves one group of readers, and the pairs grow as the square of the languages,
  so it is made when a reader asks for it (the edition bought once, almonium-be
  `EditionPurchase`), never ahead of them.
- **A human translation before a machine one.** Where a translation that is free to use
  exists it is brought in and set beside the original; a machine translation is written only
  where none is. Human translations are what readers trust and what others already offer;
  levels are what almost nobody has, and they are where the paid work goes.

**What stood on this day** (production, the library's own books): 263 originals, 219 levels
(B2 117, B1 86; 15.1 million words), 442 machine translations (126 into English, 316 into
German, Spanish, French, Ukrainian, Portuguese and Italian) and one human translation. In the
ledger, at plan prices, the levels are USD 83, the translations into English USD 38 and into
other languages USD 38, of USD 365 for all book work. The 316 stay published; no more are
queued.

**Built on 29 December**: the one-chapter level and the reader's request for the rest (below,
"A level published as its first chapter").

**Not built.** Today this part of the rule is kept by whoever queues the work.

- `produce --languages` takes any language; nothing refuses a pair without English.
- Nobody looks for a free human translation before a machine one is queued.

**Unchanged.** A translation is never given levels. A source over `LONG_BOOK_WORDS` waits
for the owner's yes. Text that was paid for is kept.

## A step names a model's line, and one table says which model that is (27 December 2026)

The owner, on learning that a trial of the dictionary's translations had asked GPT-6.2 Astra
days after 6.3 was out: "why 6.2 astra, we have 6.3 astra ... let's just fix root cause. We
shouldn't use 6.2 if we have 6.3".

**What was wrong.** Every setting and script spelled its model's version out: some
twenty-five places in the Studio and the dictionary's scripts, five in production's settings.
Nothing moved them when a maker brought out a line's next model, and nothing said that one
had come out. GPT-6.3 Astra was known only to five dictionary scripts that call the Codex
CLI themselves. No step could be given it at all: a plan seat is refused unless its model has
a price in `ai/pricing.LIST_PRICES`, and 6.3 Astra's price had been put with the models "the
Studio gives no work to" (`spending/chat_use.CHAT_PRICES`). So production's writer of levels
and of marginal notes, the translator, the checker of pitches and tags, the second opinion on
a publication year, the dictionary's gap rechecks, its review reader and its second readings
all asked 6.2.

**The rule.** A step is given the line, never the version: `codex:astra:medium`,
`claude-code:opus`, `sol`. `ai/models.CURRENT` says which model each line is today
(`astra` is `gpt-6.3-astra`, `sol` is `gpt-6.2-sol`, `opus` is `claude-opus-5-6`, `sonnet`
is `claude-sonnet-5-6`, `fable` is `claude-fable-5-2`, `neon` and `carbon` are Gemini 4's),
and it is the one place a version is written. `ai/seats.parse_seat` and `ai/gateway.route`
read every setting through it; the settings that hold a model alone (`CODEX_TRANSLATION_MODEL`,
`CLAUDE_CODE_MODEL`, `ANTIGRAVITY_TRANSLATION_MODEL`) are read through it too; the
dictionary's scripts load the same file by its path (`lexicon/current_models.py`). A seat,
a ledger row and a reading still hold the model's full name, so a record says which model
answered. A model written out in full is still that model, for a trial that asks an earlier
one by name.

**What keeps it true.**

- `tests/test_current_models.py` fails while a line's model has no price, and while any script, the
  environment template or the Compose file names a model another has taken the place of. The
  few places that name one on purpose are listed there with the reason.
- `plan_meter --record`, at every reading of the meters, logs an error for each line of
  which the Codex CLI lists a later model than the table (`ai/model_watch.behind` reads each
  account's `models_cache.json`), and for each setting of the environment that still names
  an older model. Nothing lists Anthropic's or Google's models on disk, so those two are
  moved by hand when a new one is announced.

**Moving a line costs nothing that was paid for.**

- An answer bought through `outside_calls` (and so every `./plan-manage ask`) is filed
  under its line: `ai/models.kept_as` gives 6.3 Astra's answers the name 6.2's had
  (`KEPT_AS`, the names of 27 December 2026, never changed), so a question the earlier model
  answered is found, not asked again. Before this the identity held the version, and the
  move would have asked again every unresolved gap of the dictionary already checked, and
  every pitch, tag and publication-year check under way. A paid answer is discarded by name
  only: a request's `salt`.
- The dictionary's review loop files a reading and each step's answer under the reader's
  line the same way (`review_v4.read_identity`, `unit`, through `kept_seat`).
- A book or a probe queued before its writer's line moved goes on with the line's model of
  today: its saved configuration is held against today's with every model named by its line
  (`ai/models.by_line`, in `book_adaptation.run_book`, `adaptation_floor.run_probe`, and
  where a failed probe is read as still standing). Before, it failed with "configuration
  changed", a production queued it again, and the probe's chapters were audited again.
- Judges', auditors' and editors' answers were already found by the provider's seat (the
  three sections of 25 December above).

**Known and left.** A chapter of marginal notes half written at the move is begun again by
the new model (its windows are kept under the run, and the run under the model); so is a
spot fix or a variety rewrite cut off at that moment, and the pieces a second writer had
written of a refused translation chapter. Each is a few calls, once.

**Moved that day.** Astra, from 6.2 to 6.3, everywhere. Sol, Opus, Sonnet and Fable were
current. Terra and Luna, the two cheaper GPT lines behind the `OPENAI_*_MODEL` settings, were
brought into the table later the same day, from the 5.6 pair of 2025 to gpt-6.1-terra and
gpt-6-luna (the section below).

## Plan or API is one switch, and the API is the same CLI on a key (27 December 2026)

The owner: "let's build a switch, so that one toggle decides whether to use the plan or the
API, at any level: one type of task, or the whole project ... no sense using old models,
except for metadata. Everything that exists now can use the plan. Except the chat, the quick
live features." He had built the API path when he knew of no plan and could afford no more.

**What was there.** Production's Studio had sent nothing to the paid OpenAI API for two
weeks (0 of some 230,000 calls): every step ran on a plan. Two things were left of the time
before the plans. Five settings (`OPENAI_*_MODEL`) still named the cheap pair of 2025,
gpt-5.6-terra and gpt-5.6-luna, which translated title pages, chapter summaries and readers'
notes and proposed a book's metadata. And the only other way to a model was OpenAI's API
called directly (`openai:<model>`), which an audit of every step showed nine small ones
survive: the judges' and auditors' answers are filed under the provider and would be bought
again, a book or probe under way fails with "configuration changed", the dictionary's
questions are refused (no web search, no prose), and five steps simply switch themselves off
on a seat that is not a plan's.

**The rule.** How a call is paid is not part of the job. The same CLI makes it either way:
on an account of the plan, or on an API key the owner added on the dashboard (an account
named `key-…`, `spending/api_keys.py`), with `ANTHROPIC_API_KEY` for Claude Code and, since
that day, `CODEX_API_KEY` for Codex (tried with codex-cli 0.172.0: an empty `CODEX_HOME` and
the key answered, and nothing was written to disk; the same key as `OPENAI_API_KEY` did
not). The seat, the model, the prompt, the answer's shape, the ledger row and every key a
stored answer is filed under are the same; only `plan_account` and the price differ.

`ai/switch.py` is the switch: two positions, `plan` and `api`, at three levels (everything,
a group of jobs, one kind of job by the name the ledger knows it), the narrowest one that is
set deciding. Its rows are `PlanOrApi`, set on the dashboard's plans block ("Plan or API")
or with `manage.py plan_or_api`, and read at every call, so a flip needs no release and
takes hold at the next call, of work under way too. `gateway.provider(seat, job=…)` has no
default for `job`: a call that did not say what it is for could not be switched.

- `plan`: the accounts as they stand, the plan's first and a key only after them (as before).
- `api`: the provider's keys alone.
- A job on `api` whose provider has no key open (none added, paused, the month's budget
  spent, or refused) goes on as on `plan`. It is never left waiting on a key that cannot
  answer: a job waits by its plan, and a plan with an open account would send it back to the
  empty key list every time. The dashboard says it in red and `plan_meter --record` logs it
  as an error at every reading. A key's monthly budget is therefore what the API may cost,
  after which the work is the plan's again.
- Google's models have no key here; their jobs stay on the plan whatever the switch says.
- Book and chapter summaries, which until then asked plan accounts only, ask a key when the
  switch says so.

**What a key call costs.** Its list price: Claude Code's own figure, and for Codex the
tokens at `LIST_PRICES`, which the provider writes into the answer (`LIST_COST`) and adds to
the key's month. Every step prices a call through `pricing.plan_priced`, which reads the
account, so no step had to learn of keys. A plan call costs 3 to 6 percent of that: the
fortnight's work on the plans came to about USD 370 of plan and would have been some
USD 10,000 on keys. Through Codex every call also carries the CLI's own instructions, about
13,000 input tokens, cached after the first.

**The cheap lines.** `terra` and `luna` are rows of `ai/models.CURRENT` like the others, the
five settings name them, and their prices are in `LIST_PRICES` (gpt-6.1-terra USD 1 / 0.05 /
5, gpt-6-luna USD 0.10 / 0.01 / 0.50 a million, as price listings reported them). What the
5.6 pair wrote stands: `KEPT_AS` names them, and the keys that held the model's name now
hold it by `kept_as` (a book's metadata run, the variety of its English, the spec of a
translated title page and its chapter summaries, advice on old spelling, a block alignment
run, and the version the sentence pairs are stored and served under,
`sentence-pair-v2:gpt-5.6-terra`). Without that the move would have translated every
title page again and stopped serving every stored sentence pair.

**A call on the API directly** is priced by its model's list price; a step's own table
(written for the 2025 pair, by tier) is used only for a model the list does not hold.

**The small calls of an import.** `process_book_pipeline` ran a book's metadata step in
place, inside the ordinary workers, which hold no plan's CLI on production. The step has a
route of its own (`LOCAL_PLAN_QUEUE`, production's `asks-live` worker, which holds the CLIs
and the Studio's disk), and the import went round it: from 25 December every call failed with
"No such file or directory: …/codex" (186 books; the variety of English 33 times) and the
book went on with what its file said. Two things changed the same day:

- An import that a worker took from a queue hands the step to the step's queue and ends;
  the step sends the rest of the import (`process_normalized_edition`) back to the queue the
  import came by, whatever it learnt (`then_on`). A reader's book therefore stays on `live`.
  Where the step has no route, or the worker is the one its queue belongs to, or a command
  runs the import in place (`--inline`), the import runs whole as before.
- `gateway.SmallCall` takes a missing CLI as it takes a used-up plan and asks OpenAI's API
  directly, once. This alone would not have mended production: its API account had no credit
  on the 27th (the proof call was refused, "credit_balance_exhausted"), so a small call made
  where there is no CLI still fails there until the account has credit.

**Left as it is.** The backend's two live features (the chat with Almo and the comparison of
two senses) call OpenAI's API themselves and are not behind this switch. `openai:<model>`
seats and the Batch service still work for the steps that survive them; nothing names one.

## A probe and a full adaptation start separately (28 December 2026)

The owner wants to keep the answer to whether a book can be adapted even when
spending on new drafts has stopped. This refines the 1 December decision on
**Finish started work only**. A B1 or B2 probe can finish. Passing it records
the verdict and leaves the full book unstarted. A full adaptation already queued
for that source and level can finish, including retries. A later order can reuse
a current probe without paying for the sample again.

## A book job has no number of calls: the server's room decides (28 December 2026)

The owner, after two Codex accounts drained slowly on the last evening of their week: why are
books slower than dictionary entries, and "why even limit it at all? 3 or 10". Three calls a
book was a guess that knew nothing of the server: a lone book on an idle server took three, and
altair stood at a load of 0.2 with 20 GB free. Its writing also went in batches: three
chapters, and the next three when the slowest had come. Replaced by `jobs/side_by_side.py`:

- **No number for a job.** A chapter starts while the server has room, and all jobs of a
  worker's container share that room: under `CONTAINER_FULL_ABOVE` = 65 % of the container's
  memory limit, `MEMORY_KEPT_GB` = 4.5 GB free on the server, the processor under 85 %. Both
  memory lines are short of where a worker opens a place for another job (70 %, 4 GB), so a
  long book does not keep the next from starting. A chapter just started counts
  `PIECE_GB` = 0.12 GB for `STARTING_SECONDS` = 20, until its memory shows. Measured: 0.06 GB
  a waiting call for Codex (92 at once in one container) and for Claude Code alike.
- **A job always has one chapter at work**, room or not.
- **No batches.** The next chapter starts when one ends.
- **The first goes alone**, then all the others, so a setup that fails for every chapter costs
  one call. A level whose probe already wrote chapters of the book skips this.
- **Everywhere a book is cut into calls**: a level's writing, the judges, the two auditors, a
  translation and its editors, the alignment questions. A passage that has to be asked in
  halves or of the second writer is asked by its own chapter's thread; the others go on.
- **After a failure or at a release** nothing more is started, and what is in hand is finished
  and kept, whichever chapter it is.
- **The database.** A thread closes its connection for the minutes a call takes
  (`cli_calls.let_go_of_the_database`): PgBouncer takes 500 clients in all. Tried on
  PostgreSQL 16 with a made-up book of 80 chapters: 3 connections most of the time, and all
  chapters right.
- **The servers' limits** (`almonium-infra`): the live host's plans worker 12 GB (was 8);
  altair, which runs nothing else, 48 question places with 12 GB and 30 book places with
  16 GB (were 24 with 6 and 20 with 8). The live site's host keeps its numbers.
- **Gone**: `ADAPTATION_WRITE_WORKERS`, `DIFFICULTY_JUDGE_WORKERS`, `FIDELITY_AUDIT_WORKERS`,
  `TRANSLATION_REVIEW_WORKERS`, `CODEX_WORKERS`, `CLAUDE_CODE_WORKERS`, `ANTIGRAVITY_WORKERS`,
  and `--workers` of `review_translation` and `adjudicate_sentence_alignment`.
- **To watch**: a plan's week goes faster, and a key's monthly budget can be passed by the
  calls that were out when it was reached.

## A level published as its first chapter (29 December 2026)

The rule of 27 December ("What is made first") had nothing behind it: a production wrote whole
books. The owner, 29 December: "let's prepare that mode of publication / also -FE should bait
users who finished the chapter into signing up to get more".

- **A sample is an edition of its own** (`Edition.sample`, `levels/samples.py`): an adaptation
  that holds the first chapter of the story. It is written, judged, mended, audited, corrected,
  aligned and published by the same steps as a whole level, on its own text.
- **Which chapter.** The first with the role "body", as the chapter analysis gave it, in all the
  pieces it is stored in. A first chapter under `LEAST_WORDS` = 300 words takes the next with it.
  A book of fewer than `LEAST_CHAPTERS` = 5 story chapters is refused.
- **No probe.** A probe buys three chapters to learn whether a level can be written; the one
  chapter meets the level's own gates. A level the book was found not to reach stays closed.
- **It is not the level of the book.** The ladder, the floor (`adapts_to`), the library's
  coverage and "is this level written" leave it out. A first chapter that would not come down
  is kept unpublished and closes nothing for the book.
- **The rest is written into the same address.** The whole level takes the sample's checked
  chapter in as it stands (while the source's chapter is unchanged) and does not buy it again.
  At its publication it takes the sample's slug (`samples.take_place`), so the product API has
  the same book as before: links, places, favourites and requests stay on it. The sample steps
  aside: ready, kept unpublished, hold reason "replaced".
- **What readers are told.** The publication carries `sample: {chapters, of, next}`; `next` is
  the place in the original where the story goes on. Absent for a whole edition.
- **Who asks for the rest.** A signed-in reader, at the end of the chapter; the product API
  keeps the requests and writes to the reader when the whole book is there.
  `productions/rest_requests.py` reads them; the factory starts the most asked for, one a
  tick, ahead of opened and wanted books, and tries each level once. It obeys every rule a
  new book obeys: the factory's switch, "finish only what is started", the plans' room, long
  books, "no more spending". While the factory is paused the Book queues page lists the
  requests with a button.

## A note in place of a paragraph is a refusal of that paragraph (29 December 2026)

GPT translated the eleventh chapter of *O Cortiço* into German and Spanish on 25 November but
for 25 paragraphs. In their place it left a line in brackets: "[Sexualisierte Darstellung einer
Minderjährigen ausgelassen.]", "[No puedo traducir este pasaje sexual explícito que involucra
a una menor.]" (the novel gives the character's age as about eighteen). The chapters had prose
and no empty block, so every check passed and both translations were published. A correction
of 2 December rewrote the German notes as summaries in brackets, and one of 24 December put
"[Pasaje omitido en esta edición.]" over a Spanish one. They were found on 29 December and
written by the second writer, by hand, for under a cent.

- **What a note is** (`ai/second_writer.note_in_place`): the whole paragraph stands in one pair
  of square brackets, with at most marks around it, and the original's paragraph does not. The
  words are not read. A paragraph the book itself prints in brackets is translated as one.
- **A translated chapter with such a paragraph is refused** (`_validate_chapter`, `LeftOut`),
  and counts as declined: the first writer is not asked again.
- **Only those paragraphs go to the second writer** (`_by_the_second_writer`,
  `_written_but_for_notes`). What the first writer wrote of the chapter stands, where the notes
  are all there is against its answer; each run of neighbouring notes is asked for as one
  passage and halved down to the paragraph if the second writer declines too. Each block names
  the model that wrote it, and the translation stays the first writer's. A chapter with
  another fault besides is written whole by the second writer, as before.
- **A level does the same by its own way round** (`adaptation._refused`): the window goes
  whole to the second writer, and down to the paragraph when nobody is left.
- **A correction never writes one in.** A suggestion that would turn a paragraph into a note
  is left open (`findings.apply_fidelity_findings`), and a rewrite that comes back as one is
  skipped (`adaptation_wording._rewrite_paragraphs`). A paragraph that holds a note already is
  rewritten at the length of the original: measured against the note, a real translation was
  "too long" and was thrown away.
- **Existing books.** No published or unpublished edition holds such a paragraph after the
  mend of *O Cortiço* (counted on 29 December over every level and translation). Nothing is
  read again for this rule: a written translation is not validated a second time.

## The one chapter a reader is given of a collection (29 December 2026)

The first collection to be made as a first chapter, Hauff's *Märchen-Almanach auf das Jahr
1826*, would have opened with his allegory about the queen of fantasy. The source check had
marked it as the story, and rightly: it is the author's and part of the work. After it stands
the frame of the travellers' caravan, and only then a tale. The owner: "use Kalif Storch as the
first chapter instead", and to have the model asked rather than pick by hand.

- **The question**: "if a reader is given one chapter of this book and no more, which one?"
  (`sources/only_chapter.py`). It rides in the source check of every new book (`collection`,
  `only_chapter`, `only_chapter_why`). Kept on the check's run by paragraph
  (`summary["only_chapter"]`), so it holds when chapters are cut anew.
- **Only a collection opens elsewhere than at its first chapter.** Of a novel, a play or a
  memoir the first chapter stands, whatever chapter the model names. A choice whose paragraph
  is gone from the book falls back to the first chapter too.
- **Books checked before** are asked that alone, over the openings of their story's chapters
  (`manage.py only_chapter`); the rest of the check is not asked or paid for again.
- **Another choice than an earlier sample's.** An unpublished sample of another chapter is set
  aside and keeps its text; the whole level takes in what was checked of both. A published one
  keeps its readers until the new one takes its address (`samples.take_place`).
- **What readers are told** (`sample.oneStory`): "one story from this book" in place of "chapter
  1 of 8". When the whole book arrives it opens at its beginning, not after the story they read.
- **A tale its author divided is given whole** (added the same day, the owner's yes). The first
  answers passed over "The Lady with the Dog" in the book named after it, because Chekhov cut
  it into four numbered chapters and one chapter of it is no story. The question now also asks
  where the piece ends (`only_chapter_last`, kept as `last`), and all its chapters are the
  sample (`only_chapter.tale_in`). Its readers are told of one story, however many chapters it
  has (`samples.place`). The question asks for about 8,000 words; a piece in several chapters
  of more than `LONGEST_TALE` (12,000) is not given, and the first chapter stands.

## A corrected word does not buy the book's guide again (29 December 2026)

A guide is keyed on every paragraph of its book (`book_summaries.stamps`). Putting ten lost
words back into *Oliver Twist* therefore had the whole guide written and reviewed again, and
then each translation of it; the thirteen books mended on 29 December bought their guides a
second time for nothing a guide says.

- **A clean-up that only corrects words where they stand carries the guide**
  (`text_cleanup._carry_guide`): the approved guide, and a guide being written at that
  moment, are restamped to the corrected words. Nothing is asked, and the translations of the
  guide stay, since they are keyed on the guide.
- **What is not carried**: a clean-up that removes, puts in, joins or moves paragraphs, or
  changes which chapters are the story. The book says something else then, and the guide is
  written for it as before.

## A corrected word passes a book with a first chapter at a level (29 December 2026)

A clean-up refuses a family in which an edition lacks paragraphs of the original: it is a book
cut short, and nothing may be moved under it. A level published as its first chapter
(`Edition.sample`) lacks every other chapter by design, so the 26 misprints the comparison with
other copies found in *Colomba* could not be corrected while its B1 chapter stood.

- **A clean-up that only corrects words where they stand takes a sample as it is**
  (`text_cleanup._check`): the sample has to hold every paragraph of the chapters it has, and
  no more is asked of it. A word corrected in its chapter is corrected in it like in any level;
  a word of another chapter is nothing to it, and the whole level is later written from the
  corrected original.
- **What is still refused**: a clean-up that removes, puts in, joins or moves paragraphs of a
  book with a sample, and any edition that lacks paragraphs and is not a sample.

## Pieces stored before pieces were marked (29 December 2026)

`Chapter.continues` says that a stored row is not a chapter but the next piece of one the import
cut by size. The migration that brought it (0102, 25 December) filled it from a note the cut
leaves on its paragraphs, and the imports of October had not left one yet. So *Der
Schimmelreiter* and *Törleß*, books without chapters, stood in the shop as 12 and 16 nameless
ones, *Der Untertan* as 52 for its six, *In der Strafkolonie* as 4 and *Boule de Suif* as 15.
Gutenberg saws a long book into files in the middle of a chapter, and three such ends of a
chapter stood alone too: in *Le Fantôme de l'Opéra* (two pages of footnotes) and in *Vingt mille
lieues* (the end of chapter VIII).

- **The file tells** (`sources/unmarked_pieces.py`, `manage.py mark_pieces`): read again with
  today's rules, a nameless chapter that opens in the same chapter of the author's as the
  paragraph before it is a piece. Where today's reading spells the paragraphs otherwise and
  finds none, two rows that share a file of the book are one chapter. No model is asked, and no
  text, title or number is touched: levels, translations and readings stand.
- **Not every nameless chapter is ours.** The letters of *Бедные люди*, the entries of *Записки
  сумасшедшего* and the fables of *Just So Stories* have no name and are the author's; the rule
  leaves them. *Шинель* came from ilibrary.ru on seven pages, each a file of its own, cut in
  the middle of a scene: the file cannot tell, and its pages were named by hand (`--chapters`).
- **A new import marks its own pieces.** Should one fail to, nameless chapters of nearly one
  length are a reason on the page of imports to look at (`source_shape.unmarked_pieces`).
- **A tale inside another's last pages.** The import had called the end of "Boule de Suif"
  "L'Épave", after the first heading it met in that piece. `restore_chapters --split` begins the
  tale at its heading, and what stands above it now loses the name (`text_cleanup._split`).


## One source check on either balanced model (31 December 2026)

The 22 December survey used Sonnet and Sol on the same 118 originals. It recorded no
comparison favoring one for the import check. The check and the standalone choice of an
opening chapter now ask for `balanced:low`. The plans worker uses the same model lines and
account ranking as learner requests, with its own queue, timeouts and retry rules.

The check still runs once per text. The worker takes a claim across the candidate request
hashes before choosing a provider. Each answer and receipt keeps its concrete model line,
effort, instructions, input and schema in its identity. An earlier Sonnet answer therefore
survives a switch to Sol. The rules for trimming text, holding a suspect source and
publishing an original have not changed. Checks requiring two independent readers still
require both.

## Work while one plan is unavailable (31 December 2026)

A job can make progress with one provider even when both are required for its verdict.
The clock owns the retry. The paid units remain the existing generation, reading,
comparison and second-opinion requests, with unchanged text, prompt and model keys.
There is no second writer queue or alternate path to publication.

- Source cleanup takes precedence over comparison with other copies, which precedes
  doubts. Within a kind, the oldest queued run goes first. A running editor still
  excludes every other editor. An unanswered doubt already in the outbox or on a
  worker's receipt needs no rescue message. Duplicate standalone messages for the
  same doubt share one lease even when their broker IDs differ.
- The factory admits a new book with headroom on one subscription and checks the
  starting task's configured providers. A full writer can leave room for an import.
  Pauses, the reserve, the cap on simultaneous productions, rights, length, spending
  holds and finish-only mode still apply. Reader demand and explicit production
  orders determine what may be started. A free plan alone creates no new orders.
- A production looks for waits on its own step and edition. A blocked language
  yields to the next requested language. A lower level still needs the result of
  the higher one. An unfinished source check or a possible correction of the text
  still stops work that depends on that text.
- A probe can finish the fixed drafts and the available blind readings. A revision
  still needs the panel, and only the text that stands is audited. Extra chapters
  still need a wavering result. Edition audits, translation reviews, source
  comparisons and their second opinions keep each independent answer. Only a
  complete panel can produce findings or authorize a correction. Translation level
  batches release their pending slots when a judge is held.
- A plan refusal or provider outage suspends the affected reader for this pass.
  The other readers continue over independent pieces within existing server limits.
  Validation failures still stop the pass. When several plans refuse, a single
  delivery can wait for either. The worker reuses completed answers, then waits for
  whichever readers remain. The publication gates and model assignments are unchanged.
