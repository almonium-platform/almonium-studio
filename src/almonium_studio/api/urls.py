from django.urls import include, path
from rest_framework.routers import DefaultRouter

from almonium_studio.api.book_dictionary import BookDictionaryView
from almonium_studio.api.book_enrichment import BookEnrichmentView
from almonium_studio.api.demand import DemandListView
from almonium_studio.api.language_coverage import (
    example_coverage,
    grammar_articles,
    language_coverage,
    library_coverage,
)
from almonium_studio.api.passage_resolution import GrammarTranslationView, PassageResolutionView
from almonium_studio.api.views import (
    AiRequestView,
    EditionViewSet,
    InternalAiSpendView,
    InternalBookSummariesView,
    LibraryIngestDetailView,
    LibraryIngestView,
    PipelineRunViewSet,
    PrivateImportBlocksView,
    PrivateImportChaptersView,
    PrivateImportCoverView,
    PrivateImportDetailView,
    PrivateImportMetadataView,
    PrivateImportSourceView,
    PrivateImportView,
    PrivateImportVocabularyView,
    PromotionCapabilitiesView,
    PromotionCoverDecisionView,
    PromotionExportListView,
    PromotionExportView,
    PromotionImportView,
    PromotionRemovalView,
    PublicExamplesView,
    PublishedEditionViewSet,
    SourceIngestDetailView,
    SourceIngestView,
    TranslationEstimateView,
    TranslationJobCancelView,
    TranslationJobDetailView,
    TranslationJobView,
)

router = DefaultRouter()
router.register("editions", EditionViewSet, basename="edition")
router.register("runs", PipelineRunViewSet, basename="pipeline-run")
router.register("public/editions", PublishedEditionViewSet, basename="published-edition")

urlpatterns = [
    path("public/languages/examples/", example_coverage, name="public-example-coverage"),
    path("public/languages/library/", library_coverage, name="public-library-coverage"),
    path("public/languages/grammar/<str:language>/", grammar_articles),
    path("public/languages/", language_coverage, name="public-languages"),
    path("public/examples/", PublicExamplesView.as_view(), name="public-examples"),
    path("internal/resolve/grammar/", GrammarTranslationView.as_view()),
    path("internal/resolve/cached/", PassageResolutionView.as_view(cache_only=True)),
    path("internal/resolve/", PassageResolutionView.as_view()),
    path("internal/book-dictionary/<int:run_id>/", BookDictionaryView.as_view()),
    path("internal/demand/<str:language>/", DemandListView.as_view()),
    path("internal/book-enrichment/", BookEnrichmentView.as_view()),
    path("", include(router.urls)),
    path(
        "internal/book-summaries/",
        InternalBookSummariesView.as_view(),
        name="internal-book-summaries",
    ),
    path(
        "internal/book-summaries/<slug:slug>/",
        InternalBookSummariesView.as_view(),
        name="internal-book-summary",
    ),
    path("internal/ai-spend/", InternalAiSpendView.as_view(), name="internal-ai-spend"),
    path("internal/ai-requests/", AiRequestView.as_view(), name="ai-request"),
    path(
        "internal/ai-requests/<uuid:request_id>/", AiRequestView.as_view(), name="ai-request-answer"
    ),
    path(
        "internal/promotions/capabilities/",
        PromotionCapabilitiesView.as_view(),
        name="promotion-capabilities",
    ),
    path("internal/promotions/", PromotionImportView.as_view(), name="promotion-import"),
    path(
        "internal/promotions/exports/",
        PromotionExportListView.as_view(),
        name="promotion-exports",
    ),
    path(
        "internal/promotions/removals/",
        PromotionRemovalView.as_view(),
        name="promotion-removals",
    ),
    path(
        "internal/promotions/cover-decisions/",
        PromotionCoverDecisionView.as_view(),
        name="promotion-cover-decisions",
    ),
    path(
        "internal/promotions/exports/<slug:slug>/",
        PromotionExportView.as_view(),
        name="promotion-export",
    ),
    path("internal/imports/", PrivateImportView.as_view(), name="private-import"),
    path(
        "internal/imports/<uuid:import_id>/",
        PrivateImportDetailView.as_view(),
        name="private-import-detail",
    ),
    path(
        "internal/imports/<uuid:import_id>/metadata/",
        PrivateImportMetadataView.as_view(),
        name="private-import-metadata",
    ),
    path(
        "internal/imports/<uuid:import_id>/blocks/",
        PrivateImportBlocksView.as_view(),
        name="private-import-blocks",
    ),
    path(
        "internal/imports/<uuid:import_id>/chapters/",
        PrivateImportChaptersView.as_view(),
        name="private-import-chapters",
    ),
    path(
        "internal/imports/<uuid:import_id>/chapters/<int:sequence>/vocabulary/",
        PrivateImportVocabularyView.as_view(),
        name="private-import-vocabulary",
    ),
    path(
        "internal/imports/<uuid:import_id>/cover/",
        PrivateImportCoverView.as_view(),
        name="private-import-cover",
    ),
    path(
        "internal/imports/<uuid:import_id>/source/",
        PrivateImportSourceView.as_view(),
        name="private-import-source",
    ),
    path(
        "internal/translations/estimate/",
        TranslationEstimateView.as_view(),
        name="translation-estimate",
    ),
    path("internal/translations/", TranslationJobView.as_view(), name="translation-job"),
    path(
        "internal/translations/<uuid:edition_id>/",
        TranslationJobDetailView.as_view(),
        name="translation-job-detail",
    ),
    path(
        "internal/translations/<uuid:edition_id>/cancel/",
        TranslationJobCancelView.as_view(),
        name="translation-job-cancel",
    ),
    path("internal/library-ingests/", LibraryIngestView.as_view(), name="library-ingest"),
    path(
        "internal/library-ingests/<uuid:edition_id>/",
        LibraryIngestDetailView.as_view(),
        name="library-ingest-detail",
    ),
    path("internal/source-ingests/", SourceIngestView.as_view(), name="source-ingest"),
    path(
        "internal/source-ingests/<uuid:edition_id>/",
        SourceIngestDetailView.as_view(),
        name="source-ingest-detail",
    ),
]
