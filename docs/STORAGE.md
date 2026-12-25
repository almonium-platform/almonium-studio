# Storage, history and moving the library

Written 3 December 2026, when the laptop's books database had reached 9 GB, the sync between
environments had stopped moving books (docs/SYNC.md), and nothing on the laptop was backed up.
What the data is, what of it anyone reads, how it should be stored and moved, and in which order
the changes land.

## What the database holds

Measured on the laptop on 3 December 2026 (549 published editions, 642 in all):

| Table or part | Size | Read by |
|---|---|---|
| Sentence alignments (`EditionArtifact`, kind `sentence_alignment`) | 1.1 GB of payload, 4 GB with rows and indexes | readers' parallel view, staff alignment page |
| Paragraph text and sentence spans (`ContentBlock`) | 566 MB of the published library, 1.4 GB table | readers |
| Replaced whole-book difficulty projections | 1.1 GB, 80,255 rows | nothing |
| AI ledger (`AIRun`): requests 2 GB, responses 321 MB | 2.9 GB | spend reports, the paid-answer caches |
| Pipeline runs | 406 MB | the judge caches, the edition pages, promotion |
| Chapter difficulty, summaries, vocabulary, translations (current) | ~70 MB | readers |

The sentence alignments are stored one row per paragraph pair, per edition pair, per processor
version: 1,293,347 rows marked current. Of those, 153,604 belong to a paragraph pair that no
longer exists (its text changed), 273,824 paragraph pairs carry two to five versions at once
(offline v4 to v10 and the model's reading), and about 840,000 are what a reader is served. In
each row the reader uses 38% of the payload (which sentences go together and whether that is
confirmed); the rest is evidence: similarities, margins, how a group was accepted, the
model's reading. And the table's own overhead (a UUID, a 64-character hash, a version and two
timestamps per row, three indexes over them) is larger than the payloads.

A promotion bundle carries an edition with every edition it was made from, and the original
holds the alignments of every pair in its family. Pushing a translation of Dracula therefore
sent 48 MB, 40 of it the family's alignments, and every other translation or level of Dracula
sent the same 40 MB again.

## How others store this

- **Parallel corpora** (OPUS, the XCES and TMX formats): each text is stored once with
  numbered sentences, and the alignment of two texts is a short list of links such as
  `3 4;5` (sentences 3 and 4 match sentence 5), one file per document pair. Scores, where kept,
  sit beside it. Pairs between two translations are composed through a pivot, which this
  repository already does through the original (`alignment/sentence_bridge.py`).
- **A read model**: the record the work produces, with its history and evidence, is kept for
  the people who run the system; what users read is a separate, compact, current copy, written
  when the record changes. Readers never pay for history, and history can be pruned or archived
  without touching what they read.
- **Content addressing** (git, restic, rsync): data is cut into pieces named by the hash of
  their bytes. One side asks the other which names it lacks and sends only those, and the
  receiver stores the name it was given instead of computing its own. An unchanged piece never
  travels twice, and two sides cannot disagree about whether they hold the same thing.

PostgreSQL's logical replication was considered for moving the library and set aside: the
server would have to reach the laptop, and production writes its own rows into the same tables
(readers' imports, publication state, and a factory that may run there).

## The design

1. **Clean the history nothing reads.** `manage.py prune_artifacts` (`storage/artifact_pruning.py`)
   deletes artifacts no reader, staff page, pipeline step or paid-answer cache reads again, by
   rules taken from the code that reads them. It keeps every model's reading where several
   models made one, every current result, the newest reading of a chapter readers fall back to,
   and everything in the AI ledger, the pipeline runs, the alignment judgments and the block
   revisions. Run it with `--dry-run` first; `--vacuum` gives the space back to the disk.
2. **Alignments by chapter, reader copy apart from evidence.** One stored alignment per pair of
   editions per chapter, holding each paragraph's groups as index lists and the input hash it
   was computed for, with the evidence and the model readings beside it; and a reader copy per
   pair and chapter holding only the groups and whether they are confirmed. A changed paragraph
   is aligned again on its own and its chapter's documents rewritten. This replaces about a
   million rows with a few tens of thousands.
3. **Move the library as named pieces.** Routine laptop-to-production sync carries
   reader data from published editions: the edition card, chapter content and the served
   alignments for each pair. Production asks for pieces it lacks and applies a complete
   manifest atomically. Adding an edition can reuse its existing source. An explicit
   working-copy transfer carries the evidence and AI history needed to resume work on a
   different machine. Production is the one deployed library: staging's backend reads
   books from it (owner, 3 December 2026).
4. **Back up what was paid for.** Done on 3 December 2026: the laptop's unfinished work and required sources now go
   to B2 daily (scope changed on 6 December) (`laptop-backup`), the server's dumps are uncompressed so restic deduplicates
   them, and the dashboard shows what the bucket holds (docs/SYNC.md, Backups).

## Order

| Step | State |
|---|---|
| Backups of the laptop, the server's dumps deduplicated, the dashboard panel | done, 3 December 2026 |
| Sync paused | done, 3 December 2026 |
| `prune_artifacts`, run on the laptop: 398,898 rows, 1.47 GB of payload; the table from 4.0 to 1.6 GB, the database from 9.1 to 6.7 GB; 140 sampled reader responses identical before and after | done, 3 December 2026 |
| Staging's studio removed; staging's backend reads production's | owner's decision, 3 December 2026; the infra side with the backend URL |
| The same prune on production, after its next deploy | to do |
| Reader alignments by edition pair and chapter | compact reader records, generated from local evidence |
| Pack staff and pipeline evidence by chapter | lossless packs with per-paragraph lookup rows |
| Reuse unchanged source editions, chapters and pair alignments in periodic sync | versioned piece bundles for pushes |
| Reader-only default and explicit working-copy transfer | routine reader bundles and local handoff archives |

## Reader alignment records

Studio selects the published reader's sentence groups using the same rules as
the alignment preview. It keeps the selected mappings in `ReaderAlignmentChapter`,
one document per edition pair and chapter. The documents store sentence indices,
confirmation flags, clause boundaries when needed, and provenance. The staff
preview and pipeline continue to use the detailed artifacts and paid judgments.

The periodic Studio pass refreshes stale reader records from the installed
artifacts. To warm them independently, run `manage.py rebuild_reader_alignments`.
It can be limited with `--work <slug>` or `--budget <seconds>` and calls no models.
Text and alignment writes invalidate the relevant pair revisions in the database,
including bulk writes during promotion. Requests fall back to the latest local
evidence while a reader record is missing or stale. Pairs without a direct
alignment still compose their two alignments through the original.


## Detailed alignment evidence packs

Staff and pipelines can load the original JSON for every persisted sentence alignment.
The packing command compresses the payloads together by edition, chapter and pipeline run.
Each paragraph alignment keeps its existing ID, version, input hash, timestamps and
indexed adjudication base. The stored rows still support per-paragraph lookups and findings
that refer to individual artifacts. The compression reduces payload storage while keeping
the rows and their indexes. Sync exports the same logical data and uses the same fingerprints.

After every web, worker and sync process on a database runs a build that reads packs,
run `manage.py pack_alignment_evidence --work <slug>` for one work or use
`manage.py pack_alignment_evidence --budget <seconds>` for a bounded library pass.
New results can be packed on a later pass. The command reads persisted results and
calls no models. `prune_artifacts` also reclaims entries in packs when artifacts are deleted.
PostgreSQL can reuse the freed space after vacuuming. Returning table space to the filesystem
requires a table rewrite.

Before rolling back to an application version predating pack support, run
`manage.py pack_alignment_evidence --unpack` on each affected database while the
pack-aware release is still running.
