# Promoting editions between environments

Each environment (a laptop, staging, production) runs its own studio
with its own database and media directory, and each product API reads book
text live from its own processor. A book that was ingested, aligned, analysed
and reviewed locally therefore does not exist on staging until its data is
carried there. Promotion carries it as data: nothing is recomputed on the
target, so no model call is paid twice.

## What travels

A promotion bundle is a zip holding `manifest.json` and any uploaded source
files. The manifest carries the edition, every edition it was generated from
(sources first), their works, and each edition's rows:

- chapters and content blocks, with their primary keys;
- block revisions, text-quality findings, warnings, review decisions and
  alignment-group reviews, with the reviewer recorded by username;
- pipeline runs and current edition artifacts;
- block and chapter alignments whose target is the edition;
- the work's `adapts_to` and the evidence behind it (bundle schema 4).
  A reader copy or a bundle missing the edition behind a verdict keeps that
  verdict. Where the working records travelled too, the target checks the
  current text against both reviews. New probes and full editions can change
  the ladder even when another edition came from elsewhere.

Use `python manage.py refresh_adaptation_floors` to preview differences across
public works, or pass work slugs to limit the check. Add `--apply` to save
the derived values in Studio. This reads stored evidence only. It never
requests a review, generates text or publishes an edition.

Primary keys are preserved, because artifact payloads and alignment groups
refer to blocks and chapters by id. The same edition has the same ids in every
environment.

Three things stay behind on purpose:

- **Retired artifacts.** A text revision retires artifacts that depend on the
  edited edition's text. Translated chapter descriptions depend on the source's
  chapter analysis and survive edits to the translation. Translated reader notes
  also travel with the edition and check their own passages at read time.
  The refresh regenerates
  retired artifacts, so an edited edition piles up lexical profiles and
  sentence alignments that nothing reads. They would dominate the bundle,
  so only current artifacts travel, plus any retired one a text-quality
  finding still points at. Block revisions do travel: they are small and are
  the only record that an editor overrode the source text.
- **The AI run ledger.** It records what this environment paid, and each
  product API sums its own processor's ledger for its spend report. A copied
  ledger would count the same money twice. A promoted edition shows no AI
  calls on the target; the `promoted_from` field says where the work was done.
- **Publication state.** Publish and promote runs describe what an environment
  did with its own product API, not the edition, so they never travel. The
  target's own publication is a separate step.

Private imports never travel.

## How a promotion runs

1. On the source, the edition page's **Promote to another environment** card
   lists the configured targets. It appears once an edition is ready or
   published. Submitting it records a `promote` pipeline run and queues the
   worker task.
2. The worker builds the bundle, asks the target's
   `GET /api/v1/internal/promotions/capabilities/` what it runs, and refuses
   when the bundle schema versions differ. Builds with the same bundle schema
   can exchange editions across different catalog migrations. The latest
   migration is reported for diagnostics. Bump the bundle schema when a change
   alters the bundle's data or the data required to import it.
3. The worker posts the bundle to `POST /api/v1/internal/promotions/`. The
   target lands the whole bundle in one transaction and answers which editions
   it wrote and which were already current.
4. With **Publish there after the copy lands** ticked, the target queues its
   own publication of the carried editions, sources first, skipping any that
   are already live there.

The run's summary line on the source page says what happened, and its error
says why not.

When a target has fallen behind on several editions, the catalogue's heading
offers **Promote N behind to <target>**, one button per target that has
anything behind or last failed. It queues one promotion per such edition,
sources first, repeating whether that edition's last promotion to the target
asked for publication; never-promoted editions are left alone, since sending
a book somewhere for the first time is a decision. The button is absent when
nothing is behind.

## Landing on the target

Import is keyed by primary key and is idempotent:

- An edition whose stored `promotion_fingerprint` and current content both
  match the bundle section is skipped. If its content changed after import,
  sending the same bundle repairs the copy.
- Otherwise the edition is written in place. Its status becomes `ready`, or
  stays `published` if it is already live on the target, and the target's own
  `published_book_id`, publish runs and promote runs survive.
- Rows absent from the bundle are deleted from the imported tables. The
  importer writes new or changed rows and carries their source timestamps.
- A slug held by a *different* edition on the target refuses the whole bundle.
- Reviewer and editor references are resolved by username on the target and
  become empty when no such account exists.

Alignments incoming from other editions on the target survive as long as the
blocks they point at survive; a re-ingested edition with new block ids drops
them, and the dependent edition has to be promoted again.

## Configuration

Promotion is deployment configuration, like the product API's publisher
secret, so which environments may write to which is decided in the
infrastructure vaults and never on a page:

- `ALMONIUM_STUDIO_PROMOTION_TOKEN` is the token this environment accepts from
  a source that pushes here. An environment deployed without one accepts
  nobody.
- `ALMONIUM_STUDIO_PROMOTION_TARGETS` names where this environment may push, as
  comma-separated `name=https://host` pairs, and
  `ALMONIUM_STUDIO_PROMOTION_TOKEN_<NAME>` holds each target's token. A target
  without its token is not offered.

The tokens live in `almonium-infra` under `books.promotion_secrets` in the
shared vault, one per environment. Since 3 December 2026 production is the only
deployed processor (staging's backend reads books from it), so it has no
target, and a laptop's `.env` names production alone. The promotion token is deliberately not the publisher secret: that
one guards what the product API may do on its processor, and it would
otherwise have to be copied to every machine that promotes.

## Pulling from a higher environment

Direction is configuration, not code: nothing stops production from being
given staging as a target. What the push model cannot do is reach a laptop,
which has no public host. So a laptop pulls instead, with the same token it
already pushes with:

```bash
docker compose exec web python manage.py pull_edition_bundle prod --all
docker compose exec web python manage.py pull_edition_bundle prod <slug> [<slug>...]
```

The command asks `GET /api/v1/internal/promotions/exports/` what the target
offers (every reviewed edition of a public work, each naming the edition it
was generated from) and refuses before fetching anything when the bundle
schema versions differ. `--all` fetches only the editions nothing
else was generated from, because their bundles carry the sources. Each bundle
comes from `GET /api/v1/internal/promotions/exports/<slug>/` and lands
through the same import as a push, so the same rules apply: primary keys are
kept, a local edition with the same id is overwritten, the AI ledger and
publication state stay where they were. `--publish` queues the local product
API's publication afterwards and `--save DIR` keeps the zips.

Production never learns the laptop exists: the token guards reads the way it
guards writes, and both only ever cover public, reviewed editions.

This is also how a laptop is re-seeded after its Docker volumes are lost:
anything that reached production comes back with `--all`; only work that was
never promoted is gone.

## Manual transfer

The same bundle can be moved by hand:

```bash
manage.py export_edition_bundle <edition-slug> bundle.zip
manage.py import_edition_bundle bundle.zip [--origin laptop] [--publish]
```

The import refuses a bundle written at a different bundle schema version,
exactly as the endpoint does.


## Moving a working copy

Use the dedicated commands when handing a book's AI work to another Studio.

```bash
python manage.py export_working_copy <work-slug> <archive.zip>
python manage.py import_working_copy <archive.zip>
```

The source exports the public work's edition family, including settled drafts, normalized
content, uploaded sources, pipeline history and its successful AI answers and alignment
judgments. Finish queued or running jobs for that work before taking the snapshot. Routine
reader sync continues independently for already published editions.

Transfer the archive file explicitly to the destination and import it there. It contains
prompt and answer data. The importer checks the installed model and prompt definitions,
retains answer identities for reuse, and refuses conflicting independently authored
working data. Previously acquired answers do not contribute to destination spend totals.
An import makes the restored editions available for authoring without dispatching jobs
or publishing them. It replaces the reading copies kept at the destination, so it refuses
an archive whose words differ from a reading copy there: since 22 December 2026 the library
is production's, its books have been corrected in place, and an older archive would put the
old text back in front of readers. `--replace-text` takes the archive's text all the same.
A level or a translation does not need the import: it is made from a reading copy as it
stands (pipeline decisions, "A level or a translation is made from a reading copy"). The prompts and models it brings are switched on, as the code's own are:
it finds them by the same names, and one switched off stops that job for every book.
