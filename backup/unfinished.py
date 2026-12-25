"""Write a restorable PostgreSQL subset of this laptop's unfinished book work."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "almonium_studio.config.settings")
django.setup()

from django.db import connection, transaction  # noqa: E402

from almonium_studio.publishing import sync  # noqa: E402
from almonium_studio.productions.book_queues import Goal, unfinished_sources  # noqa: E402
from almonium_studio.catalog.models import (  # noqa: E402
    AIRun,
    Edition,
    EditionChange,
    EditionFingerprint,
    PipelineRun,
    SyncPeerEdition,
)


def unfinished():
    editions = list(Edition.objects.select_related("work"))
    work_hashes = sync._work_fingerprints(editions)
    fingerprints = dict(EditionFingerprint.objects.values_list("edition_id", "reader_fingerprint"))
    agreed = dict(
        SyncPeerEdition.objects.filter(peer="prod", state="synced").values_list(
            "edition_id", "base"
        )
    )
    roots = set(unfinished_sources(Goal.STARTED))
    roots.update(EditionChange.objects.values_list("edition_id", flat=True))
    roots.update(
        PipelineRun.objects.filter(status__in=["queued", "running"]).values_list(
            "edition_id", flat=True
        )
    )
    roots.update(
        AIRun.objects.filter(status__in=["queued", "submitted"]).values_list(
            "edition_id", flat=True
        )
    )
    for e in editions:
        fp = fingerprints.get(e.pk)
        if (
            e.status != Edition.Status.PUBLISHED
            or not fp
            or sync._combined_fingerprint(fp, work_hashes[str(e.pk)]["fingerprint"])
            != agreed.get(e.pk)
        ):
            roots.add(e.pk)
    sources = {e.pk: e.source_edition_id for e in editions}
    roots.intersection_update(sources)
    selected = roots.copy()
    for pk in roots:
        parent = sources[pk]
        while parent and parent not in selected:
            selected.add(parent)
            parent = sources[parent]
    return roots, selected


def quote(identifier):
    return connection.ops.quote_name(identifier)


def dump_schema(container, snapshot, section, stream):
    subprocess.run(
        [
            "docker",
            "exec",
            container,
            "pg_dump",
            "-U",
            "almonium_studio",
            "-d",
            "almonium_studio",
            "--schema-only",
            "--no-owner",
            "--no-privileges",
            "--snapshot",
            snapshot,
            "--section",
            section,
        ],
        stdout=stream,
        check=True,
    )


def select_rows(cursor, selected):
    # These key sets live only on this connection. No source tables are changed.
    cursor.execute("""SELECT c.relname, a.attname FROM pg_index i
        JOIN pg_class c ON c.oid=i.indrelid
        JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum=i.indkey[0]
        WHERE i.indisprimary AND c.relnamespace='public'::regnamespace AND i.indnkeyatts=1""")
    keys = dict(cursor.fetchall())
    cursor.execute("""SELECT conrelid::regclass::text, f.attname,
               confrelid::regclass::text, p.attname
        FROM pg_constraint k
        JOIN pg_attribute f ON f.attrelid=k.conrelid AND f.attnum=k.conkey[1]
        JOIN pg_attribute p ON p.attrelid=k.confrelid AND p.attnum=k.confkey[1]
        WHERE k.contype='f' AND k.connamespace='public'::regnamespace""")
    relations = cursor.fetchall()
    for table, key in keys.items():
        cursor.execute(
            f"CREATE TEMP TABLE {quote('keep_' + table)} ON COMMIT DROP AS "
            f"SELECT {quote(key)} AS id FROM {quote(table)} WITH NO DATA"
        )
        cursor.execute(f"ALTER TABLE {quote('keep_' + table)} ADD PRIMARY KEY(id)")

    def kept(table):
        return quote("keep_" + table)

    def keep(table, condition, params=()):
        cursor.execute(
            f"INSERT INTO {kept(table)} SELECT t.{quote(keys[table])} "
            f"FROM {quote(table)} t WHERE {condition} ON CONFLICT DO NOTHING",
            params,
        )
        return cursor.rowcount

    keep("catalog_edition", "id=ANY(%s::uuid[])", (list(selected),))
    for child, fk, parent, _ in relations:
        if parent == "catalog_edition" and child != parent:
            keep(child, f"t.{quote(fk)} IN (SELECT id FROM keep_catalog_edition)")
    keep("django_migrations", "true")
    keep("catalog_alignmentjudgment", "ai_run_id IN (SELECT id FROM keep_catalog_airun)")
    keep(
        "catalog_lexicongap_artifacts",
        "editionartifact_id IN (SELECT id FROM keep_catalog_editionartifact)",
    )
    keep(
        "catalog_coverdecision",
        "work_slug IN (SELECT w.slug FROM catalog_work w "
        "JOIN catalog_edition e ON e.work_id=w.id JOIN keep_catalog_edition k ON k.id=e.id)",
    )
    for table in (
        "catalog_preparedbookqueue",
        "catalog_providerbudget",
        "catalog_planaccountpause",
    ):
        keep(table, "true")
    # Reader alignment projections have application-enforced FKs. They are reproducible
    # from the backed-up evidence, and may name a finished sibling outside this subset.
    # Other DB references, including a block on the opposite side of an alignment, must
    # be present for the restored database's constraints to validate.
    changed = True
    while changed:
        changed = 0
        for child, fk, parent, parent_key in relations:
            changed += keep(
                parent,
                f"t.{quote(parent_key)} IN (SELECT c.{quote(fk)} FROM {quote(child)} c "
                f"JOIN {kept(child)} k ON k.id=c.{quote(keys[child])}) "
                f"AND NOT EXISTS (SELECT 1 FROM {kept(parent)} k "
                f"WHERE k.id=t.{quote(keys[parent])})",
            )
    return keys


def write_rows(cursor, directory, keys):
    counts = {}
    data = directory / "data"
    data.mkdir()
    for table, key in sorted(keys.items()):
        cursor.execute(f"SELECT count(*) FROM {quote('keep_' + table)}")
        count = cursor.fetchone()[0]
        if not count:
            continue
        counts[table] = count
        query = (
            f"SELECT t.* FROM {quote(table)} t JOIN {quote('keep_' + table)} k "
            f"ON k.id=t.{quote(key)} ORDER BY t.{quote(key)}"
        )
        with (data / f"{table}.sql").open("wb") as f:
            f.write(f"COPY public.{quote(table)} FROM stdin;\n".encode())
            with cursor.cursor.copy(f"COPY ({query}) TO STDOUT") as copy:
                for block in copy:
                    f.write(block)
            f.write(b"\\.\n")
            cursor.execute("SELECT pg_get_serial_sequence(%s,%s)", (table, key))
            sequence = cursor.fetchone()[0]
            if sequence:
                f.write(
                    (
                        f"SELECT setval('{sequence}', max({quote(key)})) "
                        f"FROM public.{quote(table)};\n"
                    ).encode()
                )
    return counts


def write_sources(cursor, directory, web):
    cursor.execute(
        "SELECT source_file,source_sha256 FROM catalog_edition "
        "JOIN keep_catalog_edition k USING(id) WHERE source_file<>''"
    )
    for name, digest in cursor.fetchall():
        rel = Path(name)
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError("Invalid edition source path.")
        target = directory / "media" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as f:
            subprocess.run(
                ["docker", "exec", web, "cat", "--", str(Path("/app/media") / rel)],
                stdout=f,
                check=True,
            )
        with target.open("rb") as f:
            if digest and hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError(f"Source changed during export: {name}")


def export(directory, postgres, web):
    if any(directory.iterdir()):
        raise ValueError("The export directory must be empty.")
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        cursor.execute("SELECT pg_export_snapshot()")
        snapshot = cursor.fetchone()[0]
        roots, selected = unfinished()
        keys = select_rows(cursor, selected)
        with (directory / "schema.sql").open("wb") as f:
            dump_schema(postgres, snapshot, "pre-data", f)
        with (directory / "constraints.sql").open("wb") as f:
            dump_schema(postgres, snapshot, "post-data", f)
        counts = write_rows(cursor, directory, keys)
        write_sources(cursor, directory, web)
        manifest = {
            "format": 1,
            "unfinished_ids": sorted(map(str, roots)),
            "source_and_unfinished_ids": sorted(map(str, selected)),
            "rows": counts,
        }
        (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        print(
            f"{len(roots)} unfinished or unconfirmed editions, "
            f"{len(selected - roots)} source editions, {sum(counts.values())} rows."
        )


if __name__ == "__main__":
    export(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
