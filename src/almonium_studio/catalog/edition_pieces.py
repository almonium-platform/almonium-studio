"""Group the rows of a promotion snapshot into independently transferable pieces."""

from collections import defaultdict

from almonium_studio.catalog.models import EditionArtifact


def split(section, tables):
    """Partition rows by what they describe, keeping the order within each table."""

    block_chapters = {str(row["id"]): row["chapter_id"] for row in section["blocks"]}
    secondary_editions = {
        str(row["id"]): row["summary"].get("secondary_id")
        for row in section["pipeline_runs"]
        if isinstance(row["summary"], dict)
    }
    pieces = defaultdict(lambda: defaultdict(list))
    for table in tables:
        for row in section[table]:
            key = _piece_key(table, row, block_chapters, secondary_editions)
            pieces[key][table].append(row)
    return pieces


def _piece_key(table, row, block_chapters, secondary_editions):
    if table == "chapters":
        return f"chapter/{row['id']}"
    if table in ("blocks", "glosses"):
        return f"chapter/{row['chapter_id']}"
    if table == "artifacts":
        chapter = row["chapter_id"] or "edition"
        if row["kind"] == EditionArtifact.Kind.SENTENCE_ALIGNMENT:
            secondary = secondary_editions.get(str(row["pipeline_run_id"])) or row["payload"].get(
                "reader_pair"
            )
            if secondary:
                return f"sentence_alignment/{secondary}/{chapter}"
            # Older and joined alignments have no recorded pair on the run.
            return f"sentence_alignment/unassigned/{chapter}/{row['input_hash'][:1]}"
        return f"artifact/{row['kind']}/{chapter}"
    if table in ("chapter_alignments", "block_alignments"):
        target_chapter = (
            row["target_chapter_id"]
            if table == "chapter_alignments"
            else block_chapters.get(str(row["target_block_id"]))
        )
        return f"alignment/{row['source_edition_id']}/{target_chapter}"
    return f"table/{table}"


def join(section, tables, pieces):
    """Rebuild an edition section in the primary-key order used on export."""

    rows = {table: [] for table in tables}
    for piece in pieces:
        for table, items in piece.items():
            rows[table].extend(items)
    return {
        **section,
        **{table: sorted(items, key=lambda row: str(row["id"])) for table, items in rows.items()},
    }
