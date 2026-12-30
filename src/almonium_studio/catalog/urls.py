from django.urls import path

from almonium_studio.alignment import views as alignment_views
from almonium_studio.alignment.sentence_preview_views import (
    queue_sentence_alignment,
    sentence_preview,
)
from almonium_studio.catalog import book_worth_views, reader_views, views
from almonium_studio.dictionary import resolver_views
from almonium_studio.dictionary import views as dictionary_views
from almonium_studio.difficulty import views as difficulty_views
from almonium_studio.extras import character_cast_views, gloss_views
from almonium_studio.jobs.activity import (
    catalogue_activity_view,
    edition_activity,
    removed_activity_view,
)
from almonium_studio.jobs.operations import operations_activity_view, operations_view
from almonium_studio.levels import views as levels_views
from almonium_studio.productions import book_queue_views, demand_list_views
from almonium_studio.productions import views as productions_views
from almonium_studio.productions.demand import demand_view
from almonium_studio.publishing import views as publishing_views
from almonium_studio.sources import import_fault_views
from almonium_studio.sources import views as sources_views
from almonium_studio.spending import views as spending_views
from almonium_studio.translations import views as translations_views

app_name = "catalog"

urlpatterns = [
    path("resolver/", resolver_views.playground, name="resolver"),
    path("resolver/activity/", resolver_views.activity, name="resolver-activity"),
    path("book-worth/", book_worth_views.worth, name="book-worth"),
    path("book-worth/<uuid:work_id>/mark/", book_worth_views.mark, name="book-worth-mark"),
    path("imports-to-look-at/", import_fault_views.imports_to_look_at, name="imports-to-look-at"),
    path(
        "imports-to-look-at/<uuid:edition_id>/looked-at/",
        import_fault_views.looked_at,
        name="import-looked-at",
    ),
    path("book-queues/", book_queue_views.queues, name="book-queues"),
    path("book-queues/search/", book_queue_views.search, name="book-queue-search"),
    path("book-queues/<int:pk>/", book_queue_views.detail, name="book-queue"),
    path("book-queues/<int:pk>/bring-in/", book_queue_views.bring, name="book-queue-bring-in"),
    path("book-queues/<int:pk>/day/", book_queue_views.day, name="book-queue-day"),
    path(
        "editions/<uuid:edition_id>/characters/", character_cast_views.review, name="character-cast"
    ),
    path(
        "editions/<uuid:edition_id>/characters/generate/",
        character_cast_views.generate,
        name="generate-character-cast",
    ),
    path(
        "editions/<uuid:edition_id>/characters/save/",
        character_cast_views.save,
        name="save-character-cast",
    ),
    path("editions/<uuid:edition_id>/glosses/", gloss_views.gloss_review, name="gloss-review"),
    path(
        "editions/<uuid:edition_id>/glosses/queue/",
        gloss_views.queue_glosses,
        name="queue-glosses",
    ),
    path(
        "editions/<uuid:edition_id>/glosses/queue-book/",
        gloss_views.queue_book_glosses,
        name="queue-book-glosses",
    ),
    path("editions/<uuid:edition_id>/glosses/add/", gloss_views.add_gloss, name="add-gloss"),
    path(
        "editions/<uuid:edition_id>/glosses/<uuid:note_id>/review/",
        gloss_views.review_gloss,
        name="review-gloss",
    ),
    path(
        "editions/<uuid:edition_id>/modernisation/advice/",
        levels_views.queue_modernisation_advice_view,
        name="queue-modernisation-advice",
    ),
    path(
        "editions/<uuid:edition_id>/modernisation/pilot/",
        levels_views.queue_modernisation_pilot_view,
        name="queue-modernisation-pilot",
    ),
    path(
        "editions/<uuid:edition_id>/modernisation/book/",
        levels_views.queue_modernisation_book_view,
        name="queue-modernisation-book",
    ),
    path(
        "editions/<uuid:edition_id>/adaptation-pilot/<uuid:run_id>/apply/",
        levels_views.apply_adaptation_pilot,
        name="apply-adaptation-pilot",
    ),
    path(
        "editions/<uuid:edition_id>/sentence-preview/<uuid:other_id>/",
        sentence_preview,
        name="sentence-preview",
    ),
    path(
        "editions/<uuid:edition_id>/sentence-alignment/<uuid:other_id>/queue/",
        queue_sentence_alignment,
        name="queue-sentence-alignment",
    ),
    path(
        "editions/<uuid:edition_id>/adaptation/queue/",
        levels_views.queue_book_adaptation,
        name="queue-book-adaptation",
    ),
    path(
        "editions/<uuid:edition_id>/adaptation-floor/probe/",
        levels_views.queue_floor_probe,
        name="queue-floor-probe",
    ),
    path(
        "editions/<uuid:edition_id>/adaptation-floor/produce/",
        productions_views.queue_production_view,
        name="queue-production",
    ),
    path(
        "editions/<uuid:edition_id>/fidelity-audit/queue/",
        levels_views.queue_fidelity_audit,
        name="queue-fidelity-audit",
    ),
    path(
        "editions/<uuid:edition_id>/fidelity-audit/apply-all/",
        levels_views.apply_fidelity_findings_view,
        name="apply-fidelity-findings",
    ),
    path(
        "editions/<uuid:edition_id>/fidelity-audit/dismiss-all/",
        levels_views.dismiss_fidelity_findings_view,
        name="dismiss-fidelity-findings",
    ),
    path(
        "editions/<uuid:edition_id>/adaptation-pilot/queue/",
        levels_views.queue_adaptation_pilot,
        name="queue-adaptation-pilot",
    ),
    path(
        "editions/<uuid:edition_id>/adaptation-pilot/<uuid:run_id>/",
        levels_views.adaptation_pilot,
        name="adaptation-pilot",
    ),
    path(
        "editions/<uuid:edition_id>/chapter-analysis/project/",
        difficulty_views.refresh_chapter_projections,
        name="refresh-chapter-projections",
    ),
    path(
        "editions/<uuid:edition_id>/chapters/<uuid:chapter_id>/analysis-role/",
        views.update_chapter_role,
        name="update-chapter-role",
    ),
    path("", views.dashboard, name="dashboard"),
    path("library/", views.library_overview, name="library"),
    path("coverage/", views.catalogue_coverage, name="coverage"),
    path("works/", views.catalogue_results, name="catalogue-results"),
    path("servers/", views.servers_now, name="servers"),
    path("queues/", views.queues_now, name="queues"),
    path("plans/", views.plans_now, name="plans"),
    path("activity/", catalogue_activity_view, name="catalogue-activity"),
    path("activity/removed/", removed_activity_view, name="removed-activity"),
    path("editions/<uuid:edition_id>/activity/", edition_activity, name="edition-activity"),
    path("operations/", operations_view, name="operations"),
    path("operations/demand/approve/", demand_list_views.approve_miss, name="demand-approve"),
    path("operations/demand/lists/", demand_list_views.lists, name="demand-lists"),
    path(
        "operations/demand/lists/<int:pk>/remove/", demand_list_views.remove, name="demand-remove"
    ),
    path(
        "operations/demand/lists/<str:language>/download/",
        demand_list_views.download,
        name="demand-download",
    ),
    path("operations/demand/", demand_view, name="demand"),
    path("operations/activity/", operations_activity_view, name="operations-activity"),
    path("imports/private/", views.private_imports, name="private-imports"),
    path("removed/", views.removed_books, name="removed-books"),
    path("upload/", views.upload_source, name="upload"),
    path(
        "editions/<uuid:edition_id>/dictionary-sync/",
        dictionary_views.sync_book_dictionary,
        name="sync-book-dictionary",
    ),
    path("editions/<uuid:edition_id>/", views.edition_detail, name="edition-detail"),
    path("editions/<uuid:edition_id>/reader/", reader_views.edition_reader, name="edition-reader"),
    path(
        "editions/<uuid:edition_id>/chapter-analysis/queue/",
        difficulty_views.queue_chapter_analysis,
        name="queue-chapter-analysis",
    ),
    path(
        "editions/<uuid:edition_id>/metadata/translate/",
        translations_views.queue_metadata_translation_view,
        name="queue-metadata-translation",
    ),
    path(
        "editions/<uuid:edition_id>/metadata/confirm/",
        views.confirm_edition_metadata,
        name="confirm-edition-metadata",
    ),
    path(
        "editions/<uuid:edition_id>/metadata/detect/",
        views.queue_metadata_detection,
        name="queue-metadata-detection",
    ),
    path(
        "editions/<uuid:edition_id>/blocks/<uuid:block_id>/edit/",
        reader_views.edit_block_text,
        name="edit-block-text",
    ),
    path(
        "editions/<uuid:edition_id>/blocks/<uuid:block_id>/remove/",
        reader_views.remove_block_view,
        name="remove-block",
    ),
    path(
        "editions/<uuid:edition_id>/lexical/queue/",
        sources_views.queue_lexical_analysis,
        name="queue-lexical-analysis",
    ),
    path(
        "editions/<uuid:edition_id>/source-qa/queue/",
        sources_views.queue_source_quality_scan,
        name="queue-source-quality-scan",
    ),
    path(
        "editions/<uuid:edition_id>/source-qa/detached-initials/approve/",
        sources_views.approve_detached_initials,
        name="approve-detached-initials",
    ),
    path(
        "editions/<uuid:edition_id>/source-qa/<uuid:finding_id>/apply/",
        sources_views.apply_source_quality_finding,
        name="apply-source-quality-finding",
    ),
    path(
        "editions/<uuid:edition_id>/source-qa/<uuid:finding_id>/reopen/",
        sources_views.reopen_source_quality_finding,
        name="reopen-source-quality-finding",
    ),
    path(
        "editions/<uuid:edition_id>/source-qa/<uuid:finding_id>/edit-block/",
        sources_views.edit_finding_block,
        name="edit-finding-block",
    ),
    path(
        "editions/<uuid:edition_id>/source-qa/<uuid:finding_id>/dismiss/",
        sources_views.dismiss_source_quality_finding,
        name="dismiss-source-quality-finding",
    ),
    path(
        "editions/<uuid:edition_id>/alignment-review/",
        alignment_views.alignment_review,
        name="alignment-review",
    ),
    path(
        "editions/<uuid:edition_id>/alignment/queue/",
        alignment_views.queue_source_alignment,
        name="queue-source-alignment",
    ),
    path(
        "editions/<uuid:edition_id>/translate/queue/",
        translations_views.queue_parallel_translation,
        name="queue-parallel-translation",
    ),
    path(
        "editions/<uuid:edition_id>/alignment-review/ai/queue/",
        alignment_views.queue_ai_alignment_review,
        name="queue-ai-alignment-review",
    ),
    path(
        "editions/<uuid:edition_id>/alignment-review/ai/confirm-safe/",
        alignment_views.confirm_ai_safe_alignments,
        name="confirm-ai-safe-alignments",
    ),
    path(
        "editions/<uuid:edition_id>/alignment-review/groups/<uuid:group_id>/accept/",
        alignment_views.accept_alignment_group,
        name="accept-alignment-group",
    ),
    path(
        "editions/<uuid:edition_id>/alignment-review/chapters/accept/",
        alignment_views.accept_alignment_chapter,
        name="accept-alignment-chapter",
    ),
    path(
        "editions/<uuid:edition_id>/alignment-review/repair/",
        alignment_views.repair_alignment,
        name="repair-alignment",
    ),
    path(
        "editions/<uuid:edition_id>/alignment-review/gaps/<uuid:source_block_id>/translate/",
        alignment_views.translate_alignment_gap,
        name="translate-alignment-gap",
    ),
    path(
        "editions/<uuid:edition_id>/alignment-review/blocks/<uuid:block_id>/edit/",
        alignment_views.edit_alignment_target,
        name="edit-alignment-target",
    ),
    path(
        "editions/<uuid:edition_id>/warnings/<uuid:warning_id>/resolve/",
        views.resolve_warning,
        name="resolve-warning",
    ),
    path(
        "editions/<uuid:edition_id>/warnings/resolve-all/",
        views.resolve_warnings_by_code,
        name="resolve-warnings-by-code",
    ),
    path(
        "editions/<uuid:edition_id>/review/complete/",
        views.complete_edition_review,
        name="complete-edition-review",
    ),
    path(
        "editions/<uuid:edition_id>/publish/",
        publishing_views.publish_edition_to_almonium,
        name="publish-edition",
    ),
    path(
        "editions/<uuid:edition_id>/unpublish/",
        publishing_views.unpublish_edition_view,
        name="unpublish-edition",
    ),
    path(
        "editions/<uuid:edition_id>/hold-reason/",
        publishing_views.hold_reason_view,
        name="hold-reason",
    ),
    path(
        "editions/<uuid:edition_id>/promote/",
        publishing_views.promote_edition_view,
        name="promote-edition",
    ),
    path("promote-behind/", publishing_views.promote_behind_view, name="promote-behind"),
    path("promotions/sync/", publishing_views.promotion_sync_view, name="promotion-sync"),
    path("publish-ready/", publishing_views.publish_ready_view, name="publish-ready"),
    path("spend-guard/run/", spending_views.run_spend_guard_view, name="run-spend-guard"),
    path("spending/", spending_views.spending_view, name="spending"),
    path("spending/caps/", spending_views.set_budgets_view, name="set-budgets"),
    path("plan-accounts/pause/", spending_views.plan_account_pause_view, name="plan-account-pause"),
    path(
        "plan-accounts/details/",
        spending_views.plan_account_details_view,
        name="plan-account-details",
    ),
    path("plan-accounts/api-key/", spending_views.plan_api_key_view, name="plan-api-key"),
    path("plan-accounts/routing/", spending_views.plan_routing_view, name="plan-routing"),
    path("plan-accounts/plan-or-api/", spending_views.plan_or_api_view, name="plan-or-api"),
    path("factory/switch/", productions_views.factory_switch_view, name="factory-switch"),
    path("sync/", publishing_views.sync_action_view, name="sync-action"),
    path("operations/writers/", dictionary_views.lexicon_writer_view, name="lexicon-writer"),
    path(
        "operations/writers/publish/", dictionary_views.lexicon_publish_view, name="lexicon-publish"
    ),
    path("editions/<uuid:edition_id>/pause/", productions_views.book_pause_view, name="book-pause"),
    path(
        "editions/<uuid:edition_id>/purge/",
        publishing_views.purge_edition_view,
        name="purge-edition",
    ),
    path(
        "editions/<uuid:edition_id>/retry/",
        views.retry_failed_edition,
        name="retry-edition",
    ),
    path(
        "editions/<uuid:edition_id>/release-private/",
        publishing_views.release_private_import_to_owner,
        name="release-private-import",
    ),
]
