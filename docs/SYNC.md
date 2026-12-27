# Sync between environments

**Switched off on 22 December 2026: production holds the one library.** The owner wants one copy
of the Studio database; the laptop's is for trying migrations. The laptop's timer is disabled
(`systemctl --user disable --now almonium-sync.timer`), so nothing is carried by itself in either
direction any more. That day both held the same 558 published editions, equal in text and status.

- **Work on a published book is done in production's Studio**, not on the laptop: a correction, a
  recount, a new level. A job for the whole library runs there once (`docs/RUNBOOK.md`, "Word
  counts"); nothing is computed on the laptop and carried over.
- Production makes the levels of the books readers open (the factory, on the owner's plans) and
  chooses covers (`COVER_JUDGE` in almonium-infra) itself.
- The 33 unfinished editions only the laptop had (28 in review, 5 ready) went to production the
  same day as working copies of their 27 books (`docs/PROMOTION.md`, "Moving a working copy"): they
  keep their status there, the ready ones are marked "keep unpublished", and the AI answers already
  paid for came along. For the other books the ledger of AI calls is still only on the laptop, so
  its database stays and is backed up daily until that is settled.
- The code below stays for now: "Promote to another environment" uses the same bundles and can
  carry a draft by hand. What follows describes the sync as it ran.

**One deployed library since 3 December 2026.** The owner removed the staging studio:
staging's backend reads books from production's (`https://studio.almonium.com/api/v1`), so
there is one library on the server instead of two copies of everything. The laptop's only peer
is production (`SYNC_PEERS=prod`, promotion target `prod`). What follows describes the sync as
it ran with both; the staging rows no longer apply.

Staging's catalogue is kept full by announcement: production's processor sends every
publication and withdrawal to the URLs in `ALMONIUM_API_MIRROR_URLS` (staging's
backend) after the main API, with the same publisher secret and without the main API's job id.
A mirror that fails is logged and never blocks production. `manage.py announce_library` sends
the whole published library, originals first, to an empty mirror. Questions (rights check,
wanted queue, cover candidates) and readers' import callbacks go to `ALMONIUM_API_URL` alone.

Cover decisions also go only to the main API. The staging web client reads the public cover
index and versioned images directly from production. A crop or replacement is visible on
the next index refresh. No cover announcement or background copy to staging is needed.

**Paused since 3 December 2026.** The laptop's timer is stopped and disabled
(`systemctl --user disable --now almonium-sync.timer`) until the sync is rebuilt. Every pass
since that morning pushed the same ten editions to both peers and nothing else: the stored
fingerprint of an edition goes stale when a row it covers is changed by a bulk update that
leaves `updated_at` alone (an artifact retired at 19:59 while the marker read 19:49), so after
each push the laptop's own stored fingerprint differed from the agreement it had just recorded
and the edition was pushed again. The ten transfers a pass allows went to those ten every time,
and the 17 editions production lacked never had a turn. Each such push also carried the
original's whole family of sentence alignments (40 MB of Dracula's 48 MB bundle). Production
held 533 of the laptop's 549 published editions when it stopped. Turn it back on with
`systemctl --user enable --now almonium-sync.timer` only after the rebuild, which
docs/STORAGE.md describes.

The laptop, staging and production each hold the published library, and each is precious:
the laptop is where books are made and it can die with its disk, production is where readers
open books as they arrive. There is no single source of truth. Every 15 minutes each
environment compares its published library with its peers' and takes over what the other did
since they last agreed (`publishing/sync.py`, `manage.py sync_peers`).

## Publishing what is ready

By default every environment publishes its ready editions by itself, on each pass, and the
sync then carries them to the others. An edition is published only once it passes publication's
own gates (`publishing.gate.publication_blocker`): reviewed, with a level and confirmed metadata, and for
an adaptation its difficulty and fidelity gates. An edition a person unpublishes is marked
`keep_unpublished` and stays down, with every edition generated from it, until a person
publishes it again; migration 0060 marked the ready editions that had been published once.
The dashboard's **Publication and sync** panel has the switch (`PublishSwitch`) to turn it off
in one environment; the sync still carries what is published.

## What travels

The library work the system makes and serves to everyone: the **published** editions of
**public** works, with the editions they were generated from. A reader's own import, cards and
progress never travel, and neither does the AI ledger or an environment's publication runs.
An explicit `keep_unpublished` hold stays in effect on the peer. A ready copy there
without a hold can retry publication on the next pass.

## How a pass decides

Each environment keeps, per peer and edition, the fingerprint both held when they last agreed
(`SyncPeerEdition.base`). The fingerprint is the edition's content as its promotion bundle
carries it, without what each environment keeps for itself: its publication status, its last
save, the name its storage gave the source file, and who reviewed it by username. A copy that
landed unchanged fingerprints the same as its origin. Computing it takes seconds on a long
book (all 549 of the laptop's books: six minutes), so it is kept (`EditionFingerprint`) and
computed again only after the database has noted a change to the edition.
The listing also hashes the shared work metadata, including corrections made by a bulk update.
A successful transfer confirms the fingerprints of the content that actually landed.

The notes are written by the database itself (`EditionChange`, triggers from migration 0066,
`publishing/change_notes.py`): any insert, update or delete on the edition or on a table its
fingerprint covers records the edition's id, bulk updates and deletes included. A pass reads
the notes, computes those editions again and deletes the notes it read; a change landing
meanwhile keeps its note for the next pass. Until 4 December 2026 a change was read from the
newest `updated_at` instead, which a delete or a bulk update never moves: 139 of the laptop's
549 stored fingerprints were stale (the prune of 3 December deleted rows they covered), and
each pass pushed the same ten books, which production already held exactly, because the stale
fingerprint never matched.

| Here | There | The pass |
|---|---|---|
| missing | published | pulls it and publishes it here |
| unchanged since the agreement | changed | pulls the new version |
| changed | unchanged | pushes it (laptop) or waits for the peer to pull it |
| changed | changed | flags a conflict; nothing is overwritten |
| at a first meeting, different | different | the newer content goes; a tie is a conflict |
| has it | removed it a day ago or more | withdraws it from Almonium here, then purges it |

On the laptop (`SYNC_SOURCE`) a book it holds is never replaced by a peer's copy: where the two
differ, the laptop's copy is pushed, whatever the agreement or the dates say (owner, 5 December
2026). Books are made only there, and what production adds to a copy by itself is results it
computed again. Before that rule such a book waited for ever when production's copy looked
newer: 28 did on 5 December, all of them older copies of the laptop's own work. A removal made
on production still waits on the laptop for a person.

Every pass also queues the re-split of a ready or published edition with an edited paragraph
that was never split again (`release_state.resplit_unsplit`): on 2 December 2026 the factory's
review rewrote paragraphs of 29 published translations and none of their re-splits ran, so
readers got those paragraphs without sentences and publication's gate refused them after.

A derived edition can land while its source is waiting if the destination already has the
same published source text, chapters and sentence boundaries. Import preserves the destination's
source rows and verifies the shared work metadata before writing the derived edition.

When production advertises source references, the laptop omits source sections that both
sides already hold at the agreed revision. It sends the source edition IDs and hashes of the
chapter and paragraph data required by the dependent edition. The receiver verifies each
reference before committing the import.

Routine sync uses a reader bundle. It carries public metadata, normalized chapters and
paragraphs, approved glosses, reader chapter analysis, selected vocabulary and the sentence
links needed to display parallel editions. It preserves provenance needed by the reader.
Source uploads, pipeline runs, quality findings, warnings, review decisions and AI answers
stay with the working copy. The sync fingerprint covers this reader data. A staff-only
change can mark an edition for comparison without triggering a transfer.

The receiving Studio offers hashes for matching reader pieces it already holds. It verifies
those pieces and the assembled edition within the import transaction. If a piece changes
after the offer, sync retries once with the complete reader snapshot. Reader-copy imports
preserve local staff records. A reader copy can be published from its reviewed snapshot
and serves the saved results without queuing book generation.

An edition named as an unfinished output of an active production is held back
(`in_production`) until its track moves on. Its published source and completed siblings
can sync while the production continues.
A pass moves at most `SYNC_MAX_TRANSFERS` editions per peer (10), so a first meeting is spread
over several passes. A failed transfer waits 30 minutes before retrying so other editions can
use the transfer slots. A peer on a different bundle schema blocks the pass with the
reason, as promotion does. The two peers can run different catalog migrations.

## Who starts what

Nothing can reach the laptop, so the laptop starts every exchange with both peers: it pulls
what they changed and pushes what they lack (`SYNC_PUSH=true`). Each deployed slot runs a
`sync` service (`manage.py sync_peers --every 900`, almonium-infra's books compose template).

Since 1 December 2026 staging and production have no peers (`sync_peers: []` in almonium-infra's
`ansible/vars/apps/books/vars.yaml`): every book is made on the laptop, and their pulling from
each other carried the laptop's own earlier versions between them, which the laptop then saw as
changed on both sides. Their `sync` service publishes what is ready there and keeps the
fingerprints current, which the laptop reads from their listing. A book a reader
opens on production reaches the laptop on the laptop's next pass while it is on, and staging
from the laptop.

## Removals

A removal waits `SYNC_REMOVAL_HOLD_HOURS` (24) before it reaches the other copies, counted from
the first removal, however many environments it passes through. While it waits, the Removed
books page and the dashboard say when it will spread and offer **Keep the other copies**: the
removal then stays where it was made, and the next pass brings the book back from a peer. A
removal that arrives by sync is recorded with the environment and time of the first removal.
Removals made before the sync existed were each environment's own and do not spread
(migration 0059).

## Conflicts

An edition changed on both sides since they last agreed is listed in the dashboard's
**Sync between environments** panel with two answers: **Keep this copy** (the peer takes it)
or **Take the peer's** (it replaces this one). The answer only moves the point of agreement;
the next pass moves the edition.

## Seeing it

The top bar shows the sync's state on every staff page: green when every peer had a pass in
the last 45 minutes and nothing waits for a person, amber for a conflict, a blocked or failed
pass or a peer not heard from, a pulsing dot while a pass runs. The dashboard's panel shows each
peer's last pass, what it moved, conflicts, failures and held removals, and a **Sync now**
button.

## Spending

A pass calls no model: a bundle is data. Publishing a pulled book asks for its cover where the
judge's plan is signed in (the laptop), once per work.

### Cover decisions travel with the pass

A cover is judged once, on the laptop, and paid for once. The decision (the chosen Commons
file, the focus point, the reason) is kept in `CoverDecision`. The side that pushes (`SYNC_PUSH`)
hands it to its peers the moment it is made (`sync.send_cover_decisions`), so it does not wait
for the paused book sync, and each pass hands over whatever a peer has not taken yet
(`POST /api/v1/internal/promotions/cover-decisions/`). The peer keeps it and tells its own API
and its mirrors, which fetch the file from Commons themselves; no model is asked there. A
decision made again is sent again; one the peer could not take is tried on the next pass and
shows in the pass as "cover decisions not taken". Until 4 December 2026 a decision reached only
the laptop's own backend, so production showed 15 covers of the laptop's 104.

### The laptop is the source

On 2 December 2026 the laptop pulled older copies from staging and production over 52 of its own
books overnight. Two faults met: a change marker that missed some local changes (fixed in
`3bc1d0b`), so the laptop thought its copy unchanged since the last agreement, and peers that
fingerprint the same content differently, so a pushed copy looked changed there. "Unchanged here,
changed there" is a pull. With `SYNC_SOURCE=true` a peer's copy never replaces or removes an
edition the laptop has: those wait. What only the laptop changed is still pushed, and a book only
a peer has is still pulled, so a lost laptop can be filled again from production. Set it on the
laptop only; on staging and production it stays off.

## Configuration

| Setting | Laptop | Staging | Production |
|---|---|---|---|
| `SYNC_PEERS` | `prod` (was `staging,prod`) | removed | none |
| `SYNC_PUSH` | `true` | `false` | `false` |
| `SYNC_SOURCE` | `true` | `false` | `false` |
| promotion targets | prod | removed | none |

The laptop runs the pass on a user timer: `./plan-service install-sync`. The timer runs the
command in Compose so it can read and write the same book media as the web and worker.
Before turning `SYNC_PUSH` on, preview the transfers with
`docker compose run --rm --no-deps -T -e SYNC_PUSH=true web python manage.py sync_peers --dry-run --skip-checks`
and read what it would push: every
edition published on the laptop and missing on a peer goes to that peer and is published there.

## Backups

Production's books database is dumped daily at about 03:20 UTC and kept in Backblaze B2 for
7 days, 4 weeks and 3 months (almonium-infra `README.md`, PostgreSQL backups). Staging's is not
backed up, and neither deployed environment's media directory is: a purged book's source file
comes back only from another environment's copy, which is what the removal hold is for.

Since 6 December 2026, `./laptop-backup` writes unfinished book work to
`b2:oci-db-backup:almonium-books-laptop` with the restic tag
`unfinished-books`. The user timer runs daily at 13:00 or when the laptop
next wakes. Retention is 7 daily, 4 weekly and 12 monthly snapshots.
The server has a separate repository and retention schedule.

The export selects unpublished editions, sources with started targets or active
pipeline/model runs, and editions whose current reader/work fingerprints have
not been confirmed by sync with production. It includes source ancestors, their
uploaded texts, and the database rows needed for the selected work, including
paid answers, queued and running steps, and referenced alignment evidence.
Prepared queues and budget settings are included. Standalone editorial history
for a finished, confirmed book is outside this backup unless the book is a
dependency. It is a recovery database for unfinished books, not a replica of
the whole Studio. The archive is self-contained: restoring it does not depend
on a particular older server snapshot surviving.

One PostgreSQL repeatable-read transaction supplies the rows and the snapshot
for the schema export. Records are written in primary-key order for restic
deduplication. A failed export or upload never runs retention. Credentials
remain in `~/.config/almonium/backup.env`. The size panel can also be refreshed
with `./laptop-backup sizes`.

To restore and check the newest backup on the laptop:

```bash
./laptop-backup restore /path/to/empty-directory
backup/test-restore /path/to/empty-directory/unfinished
```

The drill creates an isolated PostgreSQL container, loads schema, data, then
constraints in one transaction, checks row counts, membership and source file
hashes, and removes its own test container. For recovery into a fresh Studio
database, load the same three parts in that order and copy the archived
`media/` directory to the new Studio media volume. Start disconnected from
workers and peers, inspect production state, and use the normal recovery
controls to resume held work. Broker deliveries and live provider connections
are outside the snapshot. Never point a restore at a running Studio database.
