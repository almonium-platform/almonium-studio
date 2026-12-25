"""The one statement of where each catalog module goes. Read by move.py and fp.py."""
PACKAGES = {
    "sources": ("Getting a book's own text in and putting it right: fetching, checking, cutting, cleaning.",
        "source_download source_check source_shape source_marks source_wrapper_cleanup reingest recut chapter_cut "
        "titles text_cleanup page_cleanup image_cleanup paragraph_mend import_events"),
    "levels": ("Adapted editions (B1, B2, …): pilots, whole books, the floor, wording and fidelity checks.",
        "adaptation adaptation_floor adaptation_quality adaptation_wording book_adaptation pilot_application "
        "pilot_difficulty fidelity_audit modernisation"),
    "difficulty": ("How hard a chapter reads: the analysis, what is projected from it, what the pages show.",
        "chapter_analysis chapter_projections difficulty_notes difficulty_panel"),
    "translations": ("Machine translations: writing them, the two editors' review, their level and extras.",
        "ai_translation translation_gate translation_jobs translation_review translation_cefr metadata_translation "
        "reader_translation carried_translation"),
    "alignment": ("Parallel reading: which paragraph and sentence of one edition answers which of another.",
        "ai_alignment alignment_evidence alignment_overview offline_sentence_alignment sentence_adjudication "
        "sentence_alignment sentence_alignment_queue sentence_bridge sentence_preview_views sentence_rows "
        "reader_alignment parallel_content parallel_status"),
    "spellings": ("Which spelling and regional form a text is in, and holding our own writing to one.",
        "spelling spelling_mend variety_rewrite original_variety"),
    "extras": ("What a reader gets beside the text: passage notes, the cast, the study guide, the cover.",
        "glosses gloss_views character_cast character_cast_views character_mentions book_summaries covers"),
    "dictionary": ("Where books meet the dictionary: senses of a book's words, examples, the entry writers.",
        "book_senses book_enrichment book_gap_rechecks sense_candidates passage_resolution passage_provenance "
        "book_examples public_vocabulary lexicon_status lexicon_writers"),
    "productions": ("Books made with nobody reading them: a production, the factory, the lists that feed them.",
        "production factory book_queues book_queue_views demand demand_lists demand_list_views only_started"),
    "publishing": ("What readers are served, and carrying finished editions between environments.",
        "publication release_state promotion promotion_client edition_pieces sync reader_copy working_copy "
        "public_chapters change_notes"),
    "storage": ("What is kept and what is removed: backups, pruning stored results, taking a book out.",
        "artifact_pruning backups purge"),
    "spending": ("Money and plan allowance: caps, the ledger read for waste, prices, plan accounts, API keys.",
        "budgets spend spend_guard spending_report estimates plan_meters plan_pause api_keys outside_calls"),
    "jobs": ("Keeping background jobs alive, visible and closed: what ran, runs, or was left behind.",
        "operations activity heartbeat janitor cut_off"),
}
WHERE = {m: pkg for pkg, (_, mods) in PACKAGES.items() for m in mods.split()}
assert len(WHERE) == sum(len(m.split()) for _, m in PACKAGES.values())
