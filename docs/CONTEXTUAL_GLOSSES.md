# Contextual glosses

Staff can open **Contextual glosses** on a public edition, choose a chapter,
generate paid note candidates, edit their wording, and approve or reject them.
They can also write a draft without an AI call. **Generate whole book** queues
every chapter that is not yet generated for its current text; a generated chapter
is never charged again unless an editor clicks **Regenerate**, which starts a
fresh, separately keyed run. Both buttons show the estimated price of the work
still to do, and a chapter's run line shows what it actually cost. Generation uses the edition's
quality model in chapter windows and records the prompt, model, response, usage,
cost and failures in the normal AI ledger. A successful request is idempotent
for its source text, processor version, prompt version and model.

The model supplies an exact short quote and block ID. The worker accepts a
candidate only when that quote occurs exactly once in the block and stays in
one sentence. A candidate that fails a check is dropped and listed with its reason
in the run summary; it never costs the chapter its other notes. Notes are for what
the reader's tap-to-define dictionary cannot give (older senses, idioms, historical
things, allusions), not ordinary hard words. Each chapter's request lists the
phrases already noted in earlier chapters, and a candidate repeating one of them is
dropped, so a term is explained once, where the reader first meets it. Notes contain same-language explanations, not translated text.
All AI candidates begin as drafts; staff approval is required to publish them.
Approval rejects overlapping notes. A changed source block invalidates its
existing anchors automatically, including already approved ones.

Notes live in `GlossNote`, outside normalized block text. Promotion bundles
carry them with the edition. Public block payloads add a `notes` array; each
entry has `id`, `start`, `end`, `quote`, and `body`. Parallel block payloads add
`primary_notes` and `secondary_notes` with the same entry shape. Offsets are
Unicode code point positions in the respective complete block text. Consumers
must check the quote against the offset before showing a note. Empty arrays
mean that a block has no approved current notes.

The backend turns validated anchors into escaped `almonium-gloss` spans in its
shared book HTML. Web opens a margin card from the span; mobile opens a native
sheet. Both readers keep their sentence pairing interactions around the span.

## Reuse in a generated translation

The gloss writer classifies each candidate in the same request that writes it.
Staff can change **Reuse in translations** when approving or editing a gloss,
including a manual one. An updated prompt alone never makes a completed chapter
billable again.

| Scope | What travels |
| --- | --- |
| Reference | A fact or allusion that still applies to the translated passage |
| Language | Nothing. The explanation depends on the source wording |
| Mixed | Only a cultural fact that still makes sense without the original wording |
| Unclassified | Nothing until an editor chooses a scope |

The metadata queue starts a separate reader note job for a public, generated
translation with eligible material. It runs after translation and when chapter
analysis finishes.

Approving a new or revised Who’s Who automatically queues character translations
for aligned generated editions in review, ready or published. The approval
button prices the remaining calls. Draft saves and evidence-only corrections
cost nothing. An edition with its own cast keeps it. Each translation preserves
the original reveal schedule and leaves existing glosses intact.

Approving a Reference or Mixed gloss, or changing its wording or reuse setting
to an eligible one, schedules translation after the review commits. The worker
waits 45 seconds so nearby approvals can share a batch. It checks the current
approval and alignment for each generated edition in review, ready or published.
The approval button estimates uncached work across those editions. The job
refreshes only that chapter’s glosses, leaving character reminders, other
chapters and publication status intact. Rejecting a gloss, keeping it on the
source or saving it unchanged starts no work.

A chapter batch is reused when its model, prompt, schema, languages, items and excerpts match.
There is no additional literary fidelity or difficulty review.

Only approved, current glosses and the published Who’s Who enter the job.
The model can omit any item. Each translated gloss must have a unique quote in
the corresponding paragraph and stay within one sentence. The server keeps
each character’s original reveal schedule. Linked names must occur in aligned
passages up to that chapter. Descriptive labels without a matching passage are
available in Who’s Who only.

Validated translations are served automatically from a separate edition artifact.
A locally approved cast or overlapping gloss takes priority. Changed evidence
hides the affected items. Withdrawing or replacing the source cast invalidates
its translation, and revoking a source gloss removes its translated counterpart.
The standalone and parallel readers use their existing note and cast fields.

On a reading copy with no working copy, **Translate** runs only the reader
note job. It writes its own artifact and usage ledger while keeping the
imported text, title, chapter descriptions and supplements intact. The price
includes the plan CLI’s instructions and an allowance for cached input.
