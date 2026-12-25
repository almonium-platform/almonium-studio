SRC = "src/almonium_studio/catalog/tasks.py"
OLD = "almonium_studio.catalog.tasks"
PIN = True
SHARED = "logger"
KEEP_STRINGS = ("src/", "tests/test_settings_routes.py")
A = "almonium_studio."
PARTS = {
    A + "catalog.content_hashes": (
        "What a text hashes to: the keys a step's work is found again by.",
        "_text_hash _edition_content_hash _alignment_input_hash",
    ),
    A + "publishing.gate": (
        "Whether an edition may be published, and whether what is published is out of date.",
        "PROVISIONAL_LEVEL publishes_as_arrived publication_blocker publication_input_hash "
        "publication_description_hash publication_stale unpublish_blocker",
    ),
    A + "publishing.tasks": (
        "Background jobs that publish, withdraw and carry editions between environments.",
        "publish_edition promote_edition sync_peers_now publish_ready_editions pull_from_target "
        "withdraw_edition unpublish_edition report_private_import_available",
    ),
    A + "sources.tasks": (
        "Background jobs that fetch a book, cut it into chapters and start its pipeline.",
        "_copy_source_to_temporary_file process_source_edition process_book_pipeline DOWNLOAD_RETRIES "
        "DOWNLOAD_RETRY_SECONDS download_source_edition queue_source_download _queue_book_pipeline "
        "_unreadable _fail_download retry_source_download detect_edition_metadata "
        "process_normalized_edition _finish_normalized_pipeline CHECK_AGAIN_SECONDS PLAN_AGAIN_SECONDS "
        "check_source_text",
    ),
    A + "alignment.tasks": (
        "Background jobs that align one edition's paragraphs and sentences with another's.",
        "align_edition_sentences adjudicate_sentence_alignment adjudicate_joined_alignment "
        "ALIGNMENT_CANDIDATE_MIN_CONFIDENCE CHAPTER_ALIGNMENT_MIN_CONFIDENCE ALIGNMENT_REVIEW_CONFIDENCE "
        "ALIGNMENT_MIN_COVERAGE ALIGNMENT_WARNING_CODES ALIGNMENT_PROCESSOR_VERSION SettledAlignment "
        "_settled_alignment align_edition_to_source prepare_ai_alignment _follow_alignment "
        "poll_ai_alignment_batch",
    ),
    A + "translations.tasks": (
        "Background jobs that write, review and level a machine translation.",
        "assess_translation publish_assessed_translation translate_reader_notes "
        "translate_edition_metadata translate_edition_on_plan review_edition_translation "
        "prepare_translation poll_translation_batch translate_edition_inline",
    ),
    A + "levels.tasks": (
        "Background jobs that write an adapted edition and check it.",
        "adapt_book enrich_adapted_book adapt_chapter_pilot modernisation_advice run_floor_probe "
        "audit_edition_fidelity reassess_applied_pilot",
    ),
    A + "difficulty.tasks": (
        "Background jobs that read how hard each chapter is.",
        "analyze_edition_chapters project_chapter_analysis",
    ),
    A + "extras.tasks": (
        "Background jobs for what a reader gets beside the text: the guide, the cast, notes, the cover.",
        "generate_book_summary generate_character_cast generate_chapter_glosses queue_approved_gloss "
        "queue_published_cast queue_cover_choice choose_work_cover",
    ),
    A + "dictionary.tasks": (
        "Background jobs that resolve a book's words against the dictionary and build its examples.",
        "resolve_passage recheck_book_gaps resolve_book_chapter build_book_examples queue_book_examples",
    ),
    A + "productions.tasks": ("The background job that moves a production one step.", "produce_edition"),
    A + "spending.tasks": (
        "Background jobs for calls made for work outside, and the daily reading of the ledger.",
        "answer_outside_request run_spend_guard",
    ),
}
