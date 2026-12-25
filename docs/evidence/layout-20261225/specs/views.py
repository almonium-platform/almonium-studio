SRC = "src/almonium_studio/catalog/views.py"
OLD = "almonium_studio.catalog.views"
A = "almonium_studio."
PARTS = {
    A + "catalog.reader_views": (
        "The staff reader: an edition's text, beside another edition or its notes, and edits to it.",
        "READER_SEARCH_LIMIT _reader_redirect _parallel_options _parallel_rows _mark_word_changes "
        "REWRITTEN_SHARE _changed_word_share _level_label _compare_choices ADAPTATION_VERDICTS "
        "_adaptation_verdict edition_reader edit_block_text remove_block_view",
    ),
    A + "levels.views": (
        "Staff actions on adapted editions: pilots, whole books, the floor probe, the fidelity audit.",
        "queue_book_adaptation queue_floor_probe queue_fidelity_audit _severities "
        "apply_fidelity_findings_view dismiss_fidelity_findings_view queue_adaptation_pilot "
        "queue_modernisation_advice_view queue_modernisation_pilot_view queue_modernisation_book_view "
        "adaptation_pilot apply_adaptation_pilot",
    ),
    A + "productions.views": (
        "Staff actions that start a production, switch the factory, and pause a book.",
        "queue_production_view factory_switch_view book_pause_view",
    ),
    A + "difficulty.views": (
        "Staff actions on the chapter analysis.",
        "queue_chapter_analysis refresh_chapter_projections",
    ),
    A + "translations.views": (
        "Staff actions that order a translation of a book or of its title and description.",
        "queue_metadata_translation_view queue_parallel_translation",
    ),
    A + "sources.views": (
        "Staff actions on a text's own quality: the scans, and what is done with a finding.",
        "queue_lexical_analysis queue_source_quality_scan approve_detached_initials "
        "apply_source_quality_finding reopen_source_quality_finding edit_finding_block "
        "dismiss_source_quality_finding",
    ),
    A + "alignment.views": (
        "The alignment review page and the staff actions on it.",
        "queue_source_alignment _inferred_alignment_edition alignment_review queue_ai_alignment_review "
        "confirm_ai_safe_alignments accept_alignment_group accept_alignment_chapter repair_alignment "
        "translate_alignment_gap edit_alignment_target",
    ),
    A + "publishing.views": (
        "Staff actions that publish, withdraw, promote and sync editions.",
        "promote_edition_view sync_action_view promote_behind_view promotion_sync_view "
        "publish_ready_view publish_edition_to_almonium unpublish_edition_view purge_edition_view "
        "release_private_import_to_owner",
    ),
    A + "spending.views": (
        "The Spending page and the staff actions on plan accounts, API keys, caps and the guard.",
        "plan_account_pause_view plan_routing_view plan_api_key_view plan_account_details_view "
        "run_spend_guard_view spending_view set_budgets_view",
    ),
    A + "dictionary.views": (
        "Staff actions on the dictionary's entry writers and its publishing.",
        "lexicon_writer_view lexicon_publish_view",
    ),
}
