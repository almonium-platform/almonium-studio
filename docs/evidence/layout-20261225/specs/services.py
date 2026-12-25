SRC = "src/almonium_studio/catalog/services.py"
OLD = "almonium_studio.catalog.services"
SHARED = "logger"
A = "almonium_studio."
REST = A + "catalog.review_decisions"
PARTS = {
    A + "catalog.review_decisions": (
        "Closing an edition's review, and settling the warnings its checks raised.",
        "complete_review resolve_review_warning resolve_review_warnings",
    ),
    A + "sources.intake": (
        "Taking a book in: the records for an upload or an ordered source, storing what ingest read.",
        "hash_uploaded_file create_source_edition _create_catalogue_edition create_library_ingest "
        "SourceIngestConflict ABANDONED_LIVE_INGEST_AGE clear_abandoned_live_ingests create_source_ingest "
        "_source_ingest_by_id create_private_import persist_artifact release_private_import",
    ),
    A + "alignment.review": (
        "A person's decisions on an alignment: accepting, repairing, and filling a gap.",
        "review_alignment_group review_alignment_chapter confirm_ai_alignment_groups "
        "repair_alignment_group translate_coverage_gap",
    ),
    A + "catalog.text_revisions": (
        "Changing a paragraph of a finished text: the revision is kept and what read it runs again.",
        "_record_block_revision _finish_text_revision _requeue_analysis_after_commit revise_block_text "
        "remove_block",
    ),
    A + "catalog.findings": (
        "What is done with a finding in a text: applied, dismissed, reopened.",
        "apply_text_quality_finding _after_fidelity_decision _fidelity_findings apply_fidelity_findings "
        "dismiss_fidelity_findings BULK_DETACHED_INITIAL_MIN_CONFIDENCE "
        "apply_high_confidence_detached_initials dismiss_text_quality_finding "
        "reopen_text_quality_finding apply_finding_with_block_text",
    ),
}
