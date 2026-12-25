"""The triggers that note every change to what an edition's fingerprint covers.

``EditionChange`` explains why. Each table the fingerprint reads (``promotion.EDITION_TABLES``,
and the edition itself) gets triggers that, on any insert, update or delete, record the id of
the edition the touched rows belong to. On PostgreSQL they run once per statement over its
changed rows, so a bulk delete of 400,000 artifacts writes one note per edition, not one per
row; SQLite, which the tests run on, has row triggers only.
"""

from __future__ import annotations

NOTES = "catalog_editionchange"
FUNCTION = "catalog_note_edition_change"

POSTGRES_FUNCTION = f"""
CREATE OR REPLACE FUNCTION {FUNCTION}() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    col text := TG_ARGV[0];
BEGIN
    IF TG_OP = 'INSERT' THEN
        EXECUTE format(
            'INSERT INTO {NOTES} (edition_id) SELECT DISTINCT %1$I FROM new_rows '
            'WHERE %1$I IS NOT NULL', col);
    ELSIF TG_OP = 'DELETE' THEN
        EXECUTE format(
            'INSERT INTO {NOTES} (edition_id) SELECT DISTINCT %1$I FROM old_rows '
            'WHERE %1$I IS NOT NULL', col);
    ELSE
        EXECUTE format(
            'INSERT INTO {NOTES} (edition_id) SELECT %1$I FROM new_rows WHERE %1$I IS NOT NULL '
            'UNION SELECT %1$I FROM old_rows WHERE %1$I IS NOT NULL', col);
    END IF;
    RETURN NULL;
END
$$;
"""

EVENTS = {
    "ins": ("INSERT", "REFERENCING NEW TABLE AS new_rows"),
    "upd": ("UPDATE", "REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows"),
    "del": ("DELETE", "REFERENCING OLD TABLE AS old_rows"),
}


def covered(apps) -> list[tuple[str, str]]:
    """(table, column naming the edition) for the edition and every table its fingerprint
    covers, read from the historical models so the migration stays what it was."""

    pairs = [(apps.get_model("catalog", "Edition")._meta.db_table, "id")]
    for name, column in (
        ("Chapter", "edition_id"),
        ("ContentBlock", "edition_id"),
        ("PipelineRun", "edition_id"),
        ("EditionArtifact", "edition_id"),
        ("GlossNote", "edition_id"),
        ("ContentBlockRevision", "edition_id"),
        ("TextQualityFinding", "edition_id"),
        ("QAWarning", "edition_id"),
        ("ReviewDecision", "edition_id"),
        ("AlignmentGroupReview", "target_edition_id"),
        ("ChapterAlignment", "target_edition_id"),
        ("BlockAlignment", "target_edition_id"),
    ):
        pairs.append((apps.get_model("catalog", name)._meta.db_table, column))
    return pairs


def _name(table: str, event: str) -> str:
    return f"{table}_note_change_{event}"


def install(cursor, vendor: str, pairs: list[tuple[str, str]]) -> None:
    if vendor == "postgresql":
        cursor.execute(POSTGRES_FUNCTION)
        for table, column in pairs:
            for event, (operation, referencing) in EVENTS.items():
                cursor.execute(f'DROP TRIGGER IF EXISTS {_name(table, event)} ON "{table}"')
                cursor.execute(
                    f'CREATE TRIGGER {_name(table, event)} AFTER {operation} ON "{table}" '
                    f"{referencing} FOR EACH STATEMENT EXECUTE FUNCTION {FUNCTION}('{column}')"
                )
        return
    if vendor == "sqlite":
        for table, column in pairs:
            rows = {"ins": ["NEW"], "upd": ["OLD", "NEW"], "del": ["OLD"]}
            for event, (operation, _) in EVENTS.items():
                inserts = " ".join(
                    f'INSERT INTO {NOTES} (edition_id) SELECT {row}."{column}" '
                    f'WHERE {row}."{column}" IS NOT NULL;'
                    for row in rows[event]
                )
                cursor.execute(f"DROP TRIGGER IF EXISTS {_name(table, event)}")
                cursor.execute(
                    f'CREATE TRIGGER {_name(table, event)} AFTER {operation} ON "{table}" '
                    f"FOR EACH ROW BEGIN {inserts} END"
                )
        return
    raise NotImplementedError(f"No change triggers for {vendor}")


def remove(cursor, vendor: str, pairs: list[tuple[str, str]]) -> None:
    for table, _ in pairs:
        for event in EVENTS:
            if vendor == "postgresql":
                cursor.execute(f'DROP TRIGGER IF EXISTS {_name(table, event)} ON "{table}"')
            else:
                cursor.execute(f"DROP TRIGGER IF EXISTS {_name(table, event)}")
    if vendor == "postgresql":
        cursor.execute(f"DROP FUNCTION IF EXISTS {FUNCTION}()")
